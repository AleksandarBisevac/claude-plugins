#!/usr/bin/env python3
"""
The cases for `_suite_command.py` - which command runs the suites a task adds.

These call the functions directly. What the writer's prompt does with the
answers is held by the `ws` and `wp` cases in `test_audit_lookup.py`.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import os
import shutil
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


def _red_of(manifest, phase, task):
    """`(command, basis)` - the red half of `suite_plan`, the one answer the
    drive's red-first and the writer's prompt both read."""
    command, _how, basis = M.suite_plan(manifest, phase, task)["red"]
    return command, basis


def _first_naming(task, steps):
    """The first of `steps` (`[(name, raw)]`) `naming_steps` reads as naming a
    `tests.add` file of `task` - the steps `suite_plan`'s `binding` and its red
    command are made from - or None."""
    names = M.naming_steps(steps, task)
    return next((raw for name, raw in steps if name in names), None)


def _naming_cases(check):
    """`naming_steps`, the steps `suite_plan` reads its red command and its
    `binding` from: a gate step naming a `tests.add` file as a path of its own
    - never one holding the name inside a longer one, and never on an entry
    naming no file, whose empty name is inside every command."""
    reader = _first_naming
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
    """`suite_plan`'s red half: past the gate command naming the file, the command the
    writer's prompt derives for the task's suites, and the drive's
    `writer_test_text` answering with it byte for byte."""
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    drive = _loader.load_script("drive-phase.py", modname="drive_phase")
    manifest, phase, task = _tdd_plan()
    want = "%s %s" % (_BARE_RUNNER, _ADDED)
    got = _red_of(manifest, phase, task)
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
    first = _red_of(*named)
    check("sc15 a gate command naming the file is still the answer before any "
          "derived one: %r" % (first,),
          first == ("%s %s -q" % (_BARE_RUNNER, _ADDED), None))
    unspelled = _tdd_plan(spelling=None)
    refused = _red_of(*unspelled)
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
    """`suite_plan`'s red command runs exactly the suites tests.add names, and the
    writer's prompt lists that string, from the same call."""
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    whole = "%s tests/test_a.py tests/test_b.py" % (_BARE_RUNNER,)
    own = "%s tests/test_a.py" % (_BARE_RUNNER,)
    plan = _own_plan([whole], ["tests/test_a.py"])
    got = _red_of(*plan)
    prompt = lookup.compose_writer_prompt(*plan)
    line = "- %s (%s)" % (own, lookup.OWN_SUITES_NOTE)
    check("sc18 a gate entry naming the task's tests.add file among other "
          "suites is cut to the task's own: %r" % (got,), got == (own, None))
    check("sc19 the writer prompt lists that same string once, the whole "
          "entry still listed: %r" % (prompt,),
          prompt.count(line) == 1 and prompt.count("- %s" % (whole,)) == 1)
    alone = _own_plan([own], ["tests/test_a.py"])
    kept = _red_of(*alone)
    told = lookup.compose_writer_prompt(*alone)
    check("sc20 THE TWIN: a gate entry naming only the task's suite is "
          "returned unchanged, and the prompt names it on one line: %r"
          % ((kept, [x for x in told if x.startswith("- python3")]),),
          kept == (own, None)
          and [x for x in told if x.startswith("- python3")] == ["- %s" % (own,)])
    compound = "ruff check . && %s" % (whole,)
    uncut = _red_of(*_own_plan([compound], ["tests/test_a.py"]))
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
    refused = _red_of(*two)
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
    both = _red_of(*_own_plan([
        "%s %s tests/test_x.py" % (_BARE_RUNNER, a),
        "%s %s tests/test_y.py" % (_BARE_RUNNER, b)], [a, b]))
    check("sc24 added suites named by two entries of one runner are run by one "
          "command over both, and by no suite the task did not add: %r" % (both,),
          both == ("%s %s %s" % (_BARE_RUNNER, a, b), None))
    split = _red_of(*_own_plan([
        "%s %s" % (_BARE_RUNNER, a), "python3 -m pytest %s" % (b,)], [a, b]))
    check("sc25 added suites named by entries of two runners are no one "
          "command, and the basis names every suite left unrun: %r" % (split,),
          split[0] is None and split[1] is not None
          and a in split[1] and b in split[1])
    unnamed = _red_of(*_own_plan(
        ["%s %s tests/test_x.py" % (_BARE_RUNNER, a)], [a, b]))
    check("sc26 an added suite no entry names is run beside the cut, by the "
          "same runner the plan spells with that kind of suite: %r" % (unnamed,),
          unnamed == ("%s %s %s" % (_BARE_RUNNER, a, b), None))
    bare = _red_of(*_own_plan(
        ["%s %s tests/test_x.py" % (_BARE_RUNNER, a)], ["test_a.py"]))
    check("sc27 a bare-basename tests.add entry is cut to the one path the "
          "gate names for it: %r" % (bare,),
          bare == ("%s %s" % (_BARE_RUNNER, a), None))
    lead = "export PATH=/opt/node/bin:$PATH"
    plan = _own_plan(["%s %s tests/test_x.py" % (_BARE_RUNNER, a)], [a])
    plan[0]["meta"]["nodePreamble"] = lead
    pre = _red_of(*plan)
    check("sc28 a command behind meta.nodePreamble is cut, the preamble kept "
          "in front: %r" % (pre,),
          pre == ("%s && %s %s" % (lead, _BARE_RUNNER, a), None))
    redirected = "%s %s tests/test_x.py > out.txt" % (_BARE_RUNNER, a)
    plan = _own_plan([redirected], [a])
    plan[0]["meta"]["nodePreamble"] = lead
    told = _red_of(*plan)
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
    block = drive.writer_prove({"gitRoot": ".", "manifest": "m", "project": None}, *plan)[0]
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
    alone = _red_of(*_own_plan([gate], [a]))
    check("sc33 a gate entry naming only the task's suite after an option's "
          "value is returned unchanged: %r" % (alone,), alone == (gate, None))
    ambiguous = "python3 -m pytest -x %s %s" % (a, b)
    kept = cut(ambiguous, [a])
    uncut = _red_of(*_own_plan([ambiguous], [a]))
    check("sc34 a task suite standing only where an option's value may is not "
          "cut - the command runs uncut, with a basis saying why: %r"
          % ((kept, uncut),),
          kept is None and uncut[0] == ambiguous and uncut[1] is not None
          and "option's value" in uncut[1])
    quiet = cut("python3 -m pytest -q %s %s" % (a, b), [a])
    check("sc35 an output-only option takes no value, so the path after it is "
          "still cut: %r" % (quiet,), quiet == "python3 -m pytest -q %s" % (a,))


# --- suite_plan: who runs each added suite --------------------------------------
_SLOW = 400000                                     # a mean past the foreground bound


def _sp_plan(gate, add, mode="tdd", meta=None):
    """A task gating on `gate` whose tests.add is `add`; the phase gate holds
    the same steps, so `executor.phaseGateOnly` may leave one to it. `mode`
    "regression" owes no red-first."""
    task = {"id": "P1.1", "title": "t", "files": ["a.py"],
            "tests": {"mode": mode, "expectRedFirst": mode == "tdd",
                      "add": ["%s: a case" % (a,) for a in add], "gate": list(gate)}}
    phase = {"id": "P1", "testGate": list(gate), "tasks": [task]}
    m = {"buildCommands": {}}
    m.update(meta or {})
    return {"meta": m, "phases": [phase]}, phase, task


def _sp_fixtures():
    """`(name, plan, phase_gate_only, slow)` - one per shape the writer's
    prompt once got wrong, and the twins that must stay as they are."""
    sweep = _BARE_RUNNER
    a, b = "tests/test_a.py", "tests/test_b.py"
    exact = "%s %s" % (sweep, a)
    both = "%s %s tests/test_other.py" % (sweep, a)
    pick = "python3 -m pytest -k smoke %s" % (a,)
    return (
        ("given beside a listed whole run",
         _sp_plan([sweep], [a], meta={"phaseGate": {"derived": {
             "spelling": sweep + " {paths}"}}}), (), ()),
        ("slow step naming exactly the suite, tdd",
         _sp_plan([exact], [a]), (), ((exact, _SLOW, 3),)),
        ("slow step naming exactly the suite, regression",
         _sp_plan([exact], [a], mode="regression"), (), ((exact, _SLOW, 3),)),
        ("phaseGateOnly step, regression",
         _sp_plan([both], [a], mode="regression"), ("tests/test_other.py",), ()),
        ("phaseGateOnly step, tdd",
         _sp_plan([both], [a]), ("tests/test_other.py",), ()),
        ("every step left, none derivable",
         _sp_plan(["python3 -m pytest -k smoke"], [a]), ("-k smoke",), ()),
        ("case-selecting entry and an unnamed suite",
         _sp_plan([pick], [a, b]), (), ()),
        ("bare basename", _sp_plan([exact], ["test_a.py"]), (), ()),
        ("preamble, one listed entry per suite",
         _sp_plan(["%s %s" % (sweep, a), "%s %s" % (sweep, b)], [a, b],
                  meta={"nodePreamble": "export X=1"}), (), ()),
        ("cut listed beside its whole entry", _sp_plan([both], [a]), (), ()),
    )


def _sp_items(lines):
    at = lines.index("Before you finish, check that everything passes:")
    out = []
    for ln in lines[at + 1:]:
        if not ln.startswith("- "):
            break
        out.append(ln)
    return out


def _sp_shown(line, command):
    return line == "- %s" % (command,) or line.startswith("- %s (" % (command,))


def _sp_render_gaps(lookup, name, plan, left, slow, drive_line):
    """Every way the prompt for `plan` departs from `suite_plan`'s entries: a
    writer entry with no line carrying its command, a drive entry without its
    drive line - `drive_line`, the sentence template the caller expects, never
    one computed by the function the prompt is built with - a red command
    differing from the drive entry's, a run line
    carrying a command the "Do not run" sentence names, or a red that moves
    with phaseGateOnly or the slow readings."""
    got = M.suite_plan(plan[0], plan[1], plan[2], left, slow)
    lines = lookup.compose_writer_prompt(*plan, phase_gate_only=left, slow=slow)
    items = _sp_items(lines)
    held = [s["command"] for s in got["steps"] if s["held"]]
    gaps = []
    for e in got["entries"]:
        if e["who"] == M.WHO_WRITER and not any(_sp_shown(i, e["command"]) for i in items):
            gaps.append((name, "writer line", e))
        if e["who"] == M.WHO_DRIVE and (
                lines.count(drive_line % (e["command"],)) != 1
                or got["red"][0] != e["command"]):
            gaps.append((name, "drive", e, got["red"]))
        if e["who"] in (M.WHO_PHASE, M.WHO_NONE) and any(
                e["suite"] in i.split() for i in items if not i.startswith(
                    "- %s: " % (e["suite"],))):
            gaps.append((name, "run line for a %s entry" % (e["who"],), e))
    gaps += [(name, "run and do-not-run", i) for i in items
             if any(_sp_shown(i, c) for c in held)]
    if not [e for e in got["entries"] if e["who"] == M.WHO_DRIVE] and any(
            ln.startswith("The drive runs") for ln in lines):
        gaps.append((name, "drive line with no drive entry"))
    for other_left, other_slow in (((), ()), (("tests/",), ()),
                                   ((), tuple((s["name"], _SLOW, 2) for s in got["steps"]))):
        moved = M.suite_plan(plan[0], plan[1], plan[2], other_left, other_slow)["red"]
        if moved != got["red"]:
            gaps.append((name, "red moved", got["red"], moved))
    return gaps


def _suite_plan_cases(check):
    """`suite_plan`: one entry per added suite, saying who runs which command,
    and the writer's prompt a rendering of those entries and nothing else."""
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    fx = dict((name, (plan, left, slow)) for name, plan, left, slow in _sp_fixtures())

    def run(name):
        plan, left, slow = fx[name]
        ok, got = _harness.attempt(M.suite_plan, plan[0], plan[1], plan[2], left, slow)
        lines = lookup.compose_writer_prompt(*plan, phase_gate_only=left, slow=slow)
        return (got if ok else {"entries": [], "red": (None,), "error": got}), lines

    got, lines = run("given beside a listed whole run")
    e = got["entries"][:1]
    check("sp1 a derived command beside a listed whole run: the writer's entry "
          "is the listed run, its reason records red-first's own command, and "
          "the prompt carries no second run of the suite: %r" % ((e, got["red"]),),
          len(e) == 1 and e[0]["who"] == M.WHO_WRITER
          and e[0]["command"] == _BARE_RUNNER
          and got["red"][0] == "%s tests/test_a.py" % (_BARE_RUNNER,)
          and ("`%s`" % (got["red"][0],)) in e[0]["reason"]
          and _sp_items(lines) == ["- %s" % (_BARE_RUNNER,)])
    exact = "%s tests/test_a.py" % (_BARE_RUNNER,)
    for name, who, case in (("slow step naming exactly the suite, tdd", M.WHO_DRIVE, "sp2"),
                            ("slow step naming exactly the suite, regression",
                             M.WHO_PHASE, "sp3")):
        got, lines = run(name)
        e = got["entries"]
        check("%s a slow step naming exactly the added suite (%s) is no run "
              "line; the entry is %s with the slow basis: entries=%r items=%r"
              % (case, name.rsplit(", ", 1)[1], who, e, _sp_items(lines)),
              [x["who"] for x in e] == [who] and "outlives the foreground" in e[0]["reason"]
              and not [i for i in _sp_items(lines) if exact in i]
              and lines.count(lookup.DRIVE_RUNS_LINE % (exact,))
              == (1 if who == M.WHO_DRIVE else 0))
    got, lines = run("phaseGateOnly step, regression")
    check("sp4 (the regression twin, green before suite_plan's prompt) a task "
          "owing no red-first whose suite-naming step phaseGateOnly holds: a "
          "phase-gate entry and no drive line: %r" % (got["entries"],),
          [x["who"] for x in got["entries"]] == [M.WHO_PHASE]
          and not [ln for ln in lines if ln.startswith("The drive runs")])
    got, lines = run("every step left, none derivable")
    said = [i for i in _sp_items(lines) if "tests/test_a.py" in i]
    check("sp5 every step left to the phase gate and none derivable: the "
          "suite's reason never says the task declares no gate command, while "
          "the prompt names its command under 'Do not run': %r" % (said,),
          [x["who"] for x in got["entries"]] == [M.WHO_NONE]
          and len(said) == 1 and "declares no gate command" not in said[0]
          and "Do not run python3 -m pytest -k smoke: left to the phase gate." in lines)
    got, lines = run("case-selecting entry and an unnamed suite")
    red = got["red"]
    check("sp6 a case-selecting entry and a suite no step names: the join is "
          "refused, red's basis names the unrun suite, and the prompt says that "
          "suite has no command: red=%r items=%r" % (red, _sp_items(lines)),
          red[0] is None and "tests/test_b.py" in (red[2] or "")
          and [x["who"] for x in got["entries"]] == [M.WHO_WRITER, M.WHO_NONE]
          and [i for i in _sp_items(lines) if i.startswith("- tests/test_b.py: ")]
          and not [i for i in _sp_items(lines) if "-k smoke" in i and "test_b" in i])
    got, lines = run("bare basename")
    carry = [i for i in _sp_items(lines) if "test_a.py" in i]
    check("sp7 a bare-basename tests.add entry with one gate path ending in "
          "it: one prompt line carries the suite, the same string as red's "
          "command: red=%r lines=%r" % (got["red"][:1], carry),
          carry == ["- %s" % (exact,)] and got["red"][0] == exact
          and [x["suite"] for x in got["entries"]] == ["tests/test_a.py"])
    got, lines = run("preamble, one listed entry per suite")
    twice = [s for s in ("tests/test_a.py", "tests/test_b.py")
             if len([i for i in _sp_items(lines) if s in i.split()]) != 1]
    check("sp8 with meta.nodePreamble set and one listed entry per added suite, "
          "no suite is run twice: twice=%r items=%r" % (twice, _sp_items(lines)),
          twice == [] and len(_sp_items(lines)) == 2)
    gaps = []
    for name, plan, left, slow in _sp_fixtures():
        # Every drive entry in these fixtures is made from a held gate step, so
        # the sentence expected is the gate-command one, stated here and not
        # derived from `drive_runs_line`.
        ok, found = _harness.attempt(_sp_render_gaps, lookup, name, plan, left, slow,
                                     M.DRIVE_RUNS_LINE)
        gaps += found if ok else [(name, "raised", found)]
    check("sp9 THE PROPERTY over every fixture: each writer entry's command is a "
          "prompt line, each drive entry is its drive line and red's command, "
          "no run line is also held back, and red is the same whatever "
          "phaseGateOnly and the slow readings say: gaps=%r" % (gaps,), gaps == [])


def _binding_cases(check):
    """`suite_plan`'s `binding`: every gate step naming an added suite, as the
    RESOLVED command a recorded run keeps (the preamble in front, a build
    command's name read through to its spelling), in the gate's order, and no
    step naming none - the strings `drive-phase.py`'s `gate_binding` looks for
    among a run's steps when the proof's own joined command is not one."""
    a, b = "tests/test_a.py", "tests/test_b.py"
    lead = "export PATH=/opt/node/bin:$PATH"
    plan = _own_plan(["sel_b", "lint", "sel_a"], [a, b])
    plan[0]["meta"].update({"nodePreamble": lead, "buildCommands": {
        "sel_a": "%s %s" % (_BARE_RUNNER, a), "sel_b": "%s %s" % (_BARE_RUNNER, b),
        "lint": "ruff check ."}})
    got = M.suite_plan(*plan)
    want = ["%s && %s %s" % (lead, _BARE_RUNNER, b),
            "%s && %s %s" % (lead, _BARE_RUNNER, a)]
    check("sb1 with two gate entries each naming one added suite, `binding` is "
          "exactly their two resolved commands, in gate order, the entry "
          "naming no added suite left out: %r" % (got["binding"],),
          got["binding"] == want)
    check("sb2 the same plan's red command joins both entries' cuts, so it is "
          "no string `binding` holds and a recorded run can only stand for it "
          "through the binding steps: %r" % (got["red"],),
          got["red"][0] is not None and got["red"][0] not in got["binding"]
          and a in got["red"][0] and b in got["red"][0])


# --- a suite that runs itself: red-first's command and the prompt's --------------
# A suite that runs its own cases when started as a program, the way this
# repository's suites do: the main block hands the command line on, naming no
# option itself, so only the sweep's own argv says what it needs.
SR_HANDS_ON = ('import sys\n\n\ndef main(argv):\n    return 0\n\n\n'
               'if __name__ == "__main__":\n'
               '    raise SystemExit(main(sys.argv[1:]))\n')
# One that names the option it needs, read when no sweep is in the gate.
SR_NAMES_OPTION = ('import sys\n\n\nif __name__ == "__main__":\n'
                   '    if "--run" in sys.argv[1:]:\n'
                   '        raise SystemExit(0)\n'
                   '    raise SystemExit(2)\n')
# A suite with no main block: started as a program it runs nothing.
SR_NO_MAIN = "def test_split():\n    assert True\n"
# A staged suite's main block, the shape `_harness.staged_main` takes: it
# hands the command line on and names no option, yet answers only
# `--selftest` and prints usage, exit 2, to anything else.
SR_STAGED = ('import sys\n\nimport _harness\n\nSTAGES = ()\n\n\n'
             'if __name__ == "__main__":\n'
             '    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, '
             'globals(), "x"))\n')


def sr_project(files):
    """A scratch project holding `files` (`{path: text}`); the caller removes
    it, and `_harness.fixture_root` removes it at exit if the caller cannot."""
    root = _harness.fixture_root("suite-command-sr-")
    for rel, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8") as fh:
            fh.write(text)
    return root


def _sr_plan(steps, add=(_SUITE,), mode="tdd"):
    """A task whose own gate is `steps` (`[(name, command)]`, spelled in
    `meta.buildCommands`) and whose tests.add is `add`; no command of the plan
    hands the sweep a suite, so the sweep is not known to take suite paths -
    the shape of a repository whose gate is the sweep."""
    task = {"id": "P1.1", "title": "t", "files": ["a.py"],
            "tests": {"mode": mode, "expectRedFirst": mode == "tdd",
                      "add": ["%s: a case" % (a,) for a in add],
                      "gate": [name for name, _c in steps]}}
    phase = {"id": "P1", "testGate": [name for name, _c in steps], "tasks": [task]}
    return ({"meta": {"buildCommands": dict(steps)}, "phases": [phase]},
            phase, task)


_SR_SWEEP = ("selftests", _SWEEP)
_SR_LINT = ("lint", "ruff check plugins")


def _sr_red(plan, files, **kw):
    """`(ok, red)` - `suite_plan`'s red over `plan` with `files` on disk in a
    scratch project; `ok` False carries the exception, so a `suite_plan`
    that takes no project is a red case and not a crash."""
    root = sr_project(files)
    try:
        return _harness.attempt(
            lambda: M.suite_plan(plan[0], plan[1], plan[2], project=root, **kw)["red"])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _self_running_red_cases(check):
    """`suite_plan`'s red for a suite no plan command reaches but that runs
    itself: the suite as its own program, with the interpreter prefix the
    gate starts and the options its cases need - the one string red-first
    runs and the driven writer prompt lists."""
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    want = "python3 %s --selftest" % (_SUITE,)
    plan = _sr_plan([_SR_SWEEP, _SR_LINT])
    root = sr_project({_SUITE: SR_HANDS_ON})
    try:
        ok, red = _harness.attempt(
            lambda: M.suite_plan(plan[0], plan[1], plan[2], project=root)["red"])
        prompt = lookup.compose_writer_prompt(plan[0], plan[1], plan[2],
                                              driven=True, project=root)
        plain_read = lookup.compose_writer_prompt(plan[0], plan[1], plan[2],
                                                  project=root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    bullets = _sp_items(prompt)
    check("sr1 a task adding a self-running suite on a gate whose sweep takes "
          "no suite paths gets red-first's command from suite_plan's red - the "
          "suite as its own program with the sweep's option - and the driven "
          "prompt lists that same string, once: %r" % ((ok, red, bullets),),
          ok and red == (want, M.OWN_SELF, None) and bullets == ["- %s" % (want,)])
    # The plain composition is the measured baseline: a project handed to it
    # reads no suite file, so its bytes are those of the call with none.
    plain = lookup.compose_writer_prompt(plan[0], plan[1], plan[2])
    check("sr1c the plain prompt handed the same project is byte for byte the "
          "plain prompt handed none - no suite run as its own program in it: %r"
          % ([ln for ln in plain_read if _SUITE in ln],),
          plain_read == plain and not any(want in ln for ln in plain_read))
    # THE OTHER DIRECTION: with no project to read, nothing is known of what
    # the file does when run, so red-first is given no command and says why.
    bare = M.suite_plan(plan[0], plan[1], plan[2])["red"]
    check("sr1b THE OTHER DIRECTION: with no project read the same task's red "
          "is no command, with the reason that none is given: %r" % (bare,),
          bare[0] is None and "no command to run it is given" in str(bare[2]))
    # A staged suite: no sweep in the gate, so the option is the one
    # `staged_main` answers, and the interpreter prefix is the gate's own,
    # options included.
    staged = _sr_plan([_SR_LINT, ("py311", "python3.11 -X utf8 tools/check.py")])
    ok, red = _sr_red(staged, {_SUITE: SR_STAGED})
    check("sr2 a staged suite's red-first command carries --selftest and the "
          "gate's interpreter prefix, -X utf8 included: %r" % ((ok, red),),
          ok and red[0] == "python3.11 -X utf8 %s --selftest" % (_SUITE,))
    # THE OTHER DIRECTION: the same gate over a suite naming its own option
    # gets that option, not the staged one - so sr2's flag is read, not fixed.
    ok, red = _sr_red(staged, {_SUITE: SR_NAMES_OPTION})
    check("sr2b THE OTHER DIRECTION: a suite whose main block names --run gets "
          "--run and no --selftest under the same gate: %r" % ((ok, red),),
          ok and red[0] == "python3.11 -X utf8 %s --run" % (_SUITE,))
    # The suite is not on disk: the task creates it. The gate's sweep runs
    # every suite as its own program, so that is how this one will run.
    ok, red = _sr_red(plan, {"README.md": "x\n"})
    check("sr3 a suite not yet on disk, on a gate running the project's sweep, "
          "is red-first's command as its own program: %r" % ((ok, red),),
          ok and red[0] == want)
    # THE OTHER DIRECTION: no sweep runs it and there are no bytes to read.
    ok, red = _sr_red(staged, {"README.md": "x\n"})
    check("sr3b THE OTHER DIRECTION: a suite not on disk that no sweep runs has "
          "no red-first command, and the reason stays: %r" % ((ok, red),),
          ok and red[0] is None and "no command to run it is given" in str(red[2]))
    ok, red = _sr_red(plan, {_SUITE: SR_NO_MAIN})
    check("sr3c a suite on disk with no main block is no command of its own, "
          "even under the sweep: %r" % ((ok, red),), ok and red[0] is None)
    # The interpreter prefix is the gate's own, up to the script: the `py`
    # launcher's version selector and Python's `-X utf8` both stay.
    for label, command, expect in (
            ("sr4", "py -3 tools/sweep-selftests.py",
             "py -3 %s --selftest" % (_SUITE,)),
            ("sr4b", "python3 -X utf8 -u tools/sweep-selftests.py",
             "python3 -X utf8 -u %s --selftest" % (_SUITE,))):
        ok, red = _sr_red(_sr_plan([("selftests", command), _SR_LINT]),
                          {_SUITE: SR_HANDS_ON})
        check("%s a gate spelled %r keeps its interpreter prefix in red-first's "
              "command, and the sweep's option: %r" % (label, command, red),
              ok and red[0] == expect)
    # A gate run through a wrapper names no sweep, yet the project's sweep
    # reads the suite as one of its files: that is the convention it runs by.
    verify = _sr_plan([("verify", "sh tools/verify.sh"), _SR_LINT])
    sweep = {"tools/sweep-selftests.py": "SWEEP_DIRS = ['tests']\n",
             _SUITE: SR_HANDS_ON}
    ok, red = _sr_red(verify, sweep)
    check("sr5 a gate run through 'sh tools/verify.sh' gives the suite the "
          "option the project's own sweep runs it with: %r" % ((ok, red),),
          ok and red[0] == want)
    # THE OTHER DIRECTION: a sweep whose roots hold no such suite gives no
    # option, and the main block names none.
    sweep["tools/sweep-selftests.py"] = "SWEEP_DIRS = ['tools']\n"
    ok, red = _sr_red(verify, sweep)
    check("sr5b THE OTHER DIRECTION: a sweep that does not read the suite adds "
          "no option: %r" % ((ok, red),),
          ok and red[0] == "python3 %s" % (_SUITE,))
    # Two suites are two programs, and red-first grades one run: no command.
    two = _sr_plan([_SR_SWEEP, _SR_LINT], add=(_SUITE, "tests/test_other.py"))
    ok, red = _sr_red(two, {_SUITE: SR_HANDS_ON, "tests/test_other.py": SR_HANDS_ON})
    check("sr6 a task adding two self-running suites gets no red-first command, "
          "since one run cannot start two programs: %r" % ((ok, red),),
          ok and red[0] is None)
    _self_held_line_cases(check, lookup, plan, want)


# --- a file whose cases are its own --selftest mode ------------------------------
# A file whose tests are its own `--selftest` mode, the shape of this
# repository's `tools/*.py`: no test mark in its name, no test directory, and a
# main block that runs its cases on `--selftest` and does something else - a
# `--list` here - on any other command line. `_ST_EXIT` is what its cases exit.
_ST_EXIT = "_CASES_EXIT"
SS_SELFTEST_MODE = ('import sys\n\n' + _ST_EXIT + ' = %d\n\n\n'
                    'def main(argv):\n    return 0\n\n\n'
                    'if __name__ == "__main__":\n'
                    '    if "--selftest" in sys.argv[1:]:\n'
                    '        raise SystemExit(' + _ST_EXIT + ')\n'
                    '    if "--list" in sys.argv[1:]:\n'
                    '        raise SystemExit(0)\n'
                    '    raise SystemExit(main(sys.argv[1:]))\n')
# A module beside it with a main block that accepts no `--selftest`.
SS_NO_MODE = ('import sys\n\n\ndef main(argv):\n    return 0\n\n\n'
              'if __name__ == "__main__":\n'
              '    if "--list" in sys.argv[1:]:\n'
              '        raise SystemExit(0)\n'
              '    raise SystemExit(main(sys.argv[1:]))\n')
_SS_TOOL = "tools/check-thing.py"
_SS_PLAIN = "tools/plain-thing.py"
# A module where this repository ships its own, joined from its parts so the
# reference lint does not read the fixture as a script that is missing.
_SS_SHIPPED = "/".join(("plugins", "audit", "scripts", "_thing.py"))
# The project's own sweep: it starts every `.py` under these roots with
# `--selftest`, and no file outside them.
_SS_SWEEP = {"tools/sweep-selftests.py": "SWEEP_DIRS = ('tests', 'tools')\n"}


def _ss_plan(path, case="a case"):
    """A tdd task adding `path` with `case` as the entry's words, on a gate
    whose steps name no file of it."""
    plan = _sr_plan([_SR_SWEEP, _SR_LINT], add=(path,))
    plan[2]["tests"]["add"] = ["%s: %s" % (path, case)]
    return plan


def _ss_run(command, root):
    """The exit code of `command` (a derived red-first command) run in `root`,
    its interpreter word swapped for this one so the fixture runs anywhere."""
    import shlex
    import subprocess
    words = shlex.split(command)
    return subprocess.run([sys.executable] + words[1:], cwd=root,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT).returncode


def _selftest_mode_cases(check, lookup):
    """(ss) A `tests.add` file whose cases are its own `--selftest` mode is a
    suite red-first and the writer can run: read from its source, or, for a
    file not on disk yet, from the entry naming the mode."""
    want = "python3 %s --selftest" % (_SS_TOOL,)
    plan = _ss_plan(_SS_TOOL)
    bare = M.suite_plan(plan[0], plan[1], plan[2])["red"]
    check("ss0 with no project to read, a file run by its own --selftest mode "
          "is no command and keeps the reason that no tests.add file is read "
          "as a suite: %r" % (bare,),
          bare[0] is None and "is read as a suite" in str(bare[2]))
    files = dict(_SS_SWEEP, **{_SS_TOOL: SS_SELFTEST_MODE % (1,),
                               _SS_PLAIN: SS_NO_MODE})
    root = sr_project(files)
    try:
        ok, got = _harness.attempt(
            lambda: M.suite_plan(plan[0], plan[1], plan[2], project=root))
        prompt = lookup.compose_writer_prompt(plan[0], plan[1], plan[2],
                                              driven=True, project=root)
        red_exit = _ss_run(want, root) if ok and got["red"][0] == want else None
        with open(os.path.join(root, _SS_TOOL), "w", encoding="utf-8") as fh:
            fh.write(SS_SELFTEST_MODE % (0,))
        green_exit = _ss_run(want, root) if red_exit is not None else None
        plain = _ss_plan(_SS_PLAIN)
        ok_p, plain_red = _harness.attempt(
            lambda: M.suite_plan(plain[0], plain[1], plain[2], project=root)["red"])
    finally:
        shutil.rmtree(root, ignore_errors=True)
    red = got["red"] if ok else got
    check("ss1 a tests.add file whose main block accepts --selftest derives "
          "'<python> <file> --selftest' as red-first's command, --selftest "
          "alone though the block reads --list too: %r" % (red,),
          ok and red == (want, M.OWN_SELF, None))
    entries = got["entries"] if ok else []
    check("ss1b the writer's own-suite command is that same string, once, in "
          "suite_plan's entries and in the driven prompt: %r"
          % ((entries, _sp_items(prompt)),),
          [(e["suite"], e["command"], e["who"]) for e in entries]
          == [(_SS_TOOL, want, M.WHO_WRITER)]
          and _sp_items(prompt) == ["- %s" % (want,)])
    check("ss1c the derived command proves red then green: the file's cases "
          "failing exit 1, the same command over them passing exits 0: %r"
          % ((red_exit, green_exit),), (red_exit, green_exit) == (1, 0))
    # THE ALLOW CASE: a module in the same directory whose main block accepts
    # no --selftest is no suite, so the reading is the source, not the folder.
    check("ss2 a module beside it whose main block accepts no --selftest "
          "derives no command and keeps the could-not-prove reason: %r"
          % ((ok_p, plain_red),),
          ok_p and plain_red[0] is None and "is read as a suite" in str(plain_red[2]))
    _selftest_entry_cases(check, want)


def _selftest_entry_cases(check, want):
    """(ss3-ss5) A file not on disk yet is decided by its entry; a file the
    project's sweep does not start never is one; and a file run by its own
    mode beside another suite still has its entry."""
    named = _ss_plan(_SS_TOOL, "a --selftest case for the new check")
    ok, red = _sr_red(named, dict(_SS_SWEEP))
    check("ss3 a file not on disk yet whose tests.add entry names the --selftest "
          "mode derives '<python> <file> --selftest': %r" % ((ok, red),),
          ok and red[0] == want)
    ok, red = _sr_red(_ss_plan(_SS_TOOL), dict(_SS_SWEEP))
    check("ss3b THE OTHER DIRECTION: the same absent file with an entry naming "
          "no mode derives nothing: %r" % ((ok, red),),
          ok and red[0] is None and "is read as a suite" in str(red[2]))
    shipped = _ss_plan(_SS_SHIPPED, "a --selftest case")
    for label, files in (
            ("ss4", dict(_SS_SWEEP, **{_SS_SHIPPED: SS_SELFTEST_MODE % (0,)})),
            ("ss4b", dict(_SS_SWEEP))):
        ok, red = _sr_red(shipped, files)
        check("%s a module the project's sweep does not start (%s, %s) is never "
              "run as --selftest, even with an entry naming the mode: %r"
              % (label, _SS_SHIPPED, "on disk" if files.get(_SS_SHIPPED)
                 else "absent", (ok, red)),
              ok and red[0] is None)
    # THE OTHER DIRECTION of ss4: the same file and entry under a sweep whose
    # roots hold it are run - so ss4 is refused by the sweep, not the path.
    ok, red = _sr_red(shipped, {"tools/sweep-selftests.py":
                                "SWEEP_DIRS = ('plugins',)\n",
                                _SS_SHIPPED: SS_SELFTEST_MODE % (0,)})
    check("ss4c THE OTHER DIRECTION: under a sweep that starts it, that file is "
          "run by its --selftest mode: %r" % ((ok, red),),
          ok and red[0] == "python3 %s --selftest" % (_SS_SHIPPED,))
    two = _sr_plan([_SR_SWEEP, _SR_LINT], add=(_SS_TOOL, _SUITE))
    root = sr_project(dict(_SS_SWEEP, **{_SS_TOOL: SS_SELFTEST_MODE % (0,),
                                         _SUITE: SR_HANDS_ON}))
    try:
        ok, got = _harness.attempt(
            lambda: M.suite_plan(two[0], two[1], two[2], project=root))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    mine = [e for e in got["entries"] if e["suite"] == _SS_TOOL] if ok else got
    check("ss5 a file run by its own --selftest mode added beside another suite "
          "has one entry, naming no command and saying why: %r" % (mine,),
          ok and len(mine) == 1 and mine[0]["command"] is None
          and "--selftest mode" in str(mine[0]["reason"]))
    _selftest_beside_suite_cases(check)


def _selftest_beside_suite_cases(check):
    """(ss6) One ordinary suite and a file run by its own `--selftest` mode, no
    command of the plan running either: the ordinary suite keeps the command it
    had before the second file counted as a suite, and the file is named as
    not run."""
    new = "tests/test_newthing.py"
    want = "python3 %s --selftest" % (new,)
    files = dict(_SS_SWEEP, **{_SS_TOOL: SS_SELFTEST_MODE % (0,)})
    ok, red = _sr_red(_ss_plan_two(new, _SS_TOOL), files)
    check("ss6 own_suites over an ordinary suite and a --selftest file, with no "
          "plan command, still runs the ordinary suite, and the basis names the "
          "file as not run: %r" % ((ok, red),),
          ok and red[0] == want and red[1] == M.OWN_SELF
          and _SS_TOOL in str(red[2]) and new not in str(red[2]))
    # THE OTHER DIRECTION: the cut must not turn two ordinary suites into one -
    # red-first grades one run, so two programs stay no command.
    ok, red = _sr_red(_ss_plan_two(new, _SUITE), files)
    check("ss6b two ordinary suites and no plan command still derive no command: "
          "%r" % ((ok, red),), ok and red[0] is None)
    ok, red = _sr_red(_ss_plan_two(_SS_TOOL, _SS_PLAIN),
                      dict(files, **{_SS_PLAIN: SS_SELFTEST_MODE % (0,)}))
    check("ss6c two files run by their own --selftest modes and no ordinary suite "
          "still derive no command: %r" % ((ok, red),), ok and red[0] is None)


def _ss_plan_two(first, second):
    """A tdd task adding `first` and `second`, on a gate whose steps name no
    file of either."""
    return _sr_plan([_SR_SWEEP, _SR_LINT], add=(first, second))


def _self_held_line_cases(check, lookup, plan, want):
    """(sr7) The drive line for a suite run as its own program that
    `executor.phaseGateOnly` names: no gate step carries that command, so the
    line never says it comes from one."""
    root = sr_project({_SUITE: SR_HANDS_ON})
    try:
        got = M.suite_plan(plan[0], plan[1], plan[2], phase_gate_only=(_SUITE,),
                           project=root)
        prompt = lookup.compose_writer_prompt(plan[0], plan[1], plan[2], driven=True,
                                              project=root, phase_gate_only=(_SUITE,))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    drive = [e for e in got["entries"] if e["who"] == M.WHO_DRIVE]
    lines = [M.drive_runs_line(got, e) for e in drive]
    check("sr7 an OWN_SELF entry held for the phase gate is the drive's run, and "
          "its line names the suite's own program and phaseGateOnly, never a gate "
          "command it came from; the driven prompt says it once: %r"
          % ((got["red"], drive, lines),),
          got["red"][:2] == (want, M.OWN_SELF) and len(drive) == 1
          and lines == [M.DRIVE_RUNS_SELF_LINE % (want,)]
          and not any("comes from a gate command" in ln for ln in lines + prompt)
          and prompt.count(M.DRIVE_RUNS_SELF_LINE % (want,)) == 1)
    # THE OTHER DIRECTION: a drive entry made from a held gate step keeps the
    # gate sentence - the same function, a red not reached OWN_SELF.
    held = dict(got, red=(want, M.OWN_CUT, None))
    check("sr7b THE OTHER DIRECTION: the same entry under a red cut from a gate "
          "step is said as coming from a gate command: %r"
          % (M.drive_runs_line(held, drive[0]) if drive else None,),
          bool(drive) and M.drive_runs_line(held, drive[0])
          == M.DRIVE_RUNS_LINE % (want,))


def _gate_line_cases(check, lookup):
    """(dg) The driven prompt names the gate steps the drive runs after the
    session and asks the writer not to run them - never one the drive does not
    run, and never one the prompt itself lists to run."""
    suite_run = "%s %s" % (_SWEEP, _SUITE)
    said = "After your session the drive runs `%s` itself, so do not run it here."
    plan = _sr_plan([("selftests", _SWEEP)])

    def prompt(p, **kw):
        return lookup.compose_writer_prompt(p[0], p[1], p[2], driven=True, **kw)

    def gate_lines(lines):
        return [ln for ln in lines if ln.startswith("After your session the drive runs")]

    got = gate_lines(prompt(plan))
    check("dg1 the driven prompt for a task with a full-sweep gate says the "
          "drive runs that sweep after the session and asks the writer not to "
          "run it, once: %r" % (got,), got == [said % (_SWEEP,)])
    # A slow sweep is still the drive's run: only the writer is spared the wait.
    got = gate_lines(prompt(plan, slow=(("selftests", _SLOW, 3),)))
    check("dg2 a sweep past the foreground bound is still said as the drive's "
          "run: %r" % (got,), got == [said % (_SWEEP,)])
    # THE OTHER DIRECTION: executor.phaseGateOnly takes the step out of the
    # drive's task gate, so no sentence may say the drive runs it.
    lines = prompt(plan, phase_gate_only=("tools/sweep-selftests.py",))
    check("dg3 THE OTHER DIRECTION: a sweep executor.phaseGateOnly leaves to "
          "the phase gate is not said as the drive's run: %r" % (gate_lines(lines),),
          gate_lines(lines) == []
          and "Do not run %s: left to the phase gate." % (_SWEEP,) in lines)
    # A step the prompt lists as the writer's own check is not also refused.
    exact = prompt(_sr_plan([("own", suite_run), _SR_LINT]))
    check("dg4 a gate step listed as the writer's own check is left out of the "
          "sentence, the other step stays in it: %r" % (gate_lines(exact),),
          _sp_items(exact) == ["- %s" % (suite_run,)]
          and gate_lines(exact) == [said % ("ruff check plugins",)])
    # The runner says a review-only entry and never runs it.
    got = gate_lines(prompt(_sr_plan([("selftests", _SWEEP),
                                      ("docs", "review-only: read the docs")])))
    check("dg5 a review-only entry is not said as the drive's run: %r" % (got,),
          got == [said % (_SWEEP,)])
    # The pre-gate is a check the prompt asks for, so it is not also refused.
    pre = _sr_plan([("selftests", _SWEEP), ("preGate", "ruff check plugins")])
    got = gate_lines(prompt(pre))
    check("dg6 a gate step the prompt asks for as its pre-gate is not said as "
          "one to leave alone: %r" % (got,), got == [said % (_SWEEP,)])


# A staged suite holding two blocks.
SR_BLOCKS = SR_STAGED.replace(
    "STAGES = ()", 'STAGES = (("aa-block", "_a"), ("bb-block", "_b"))')


def _stage_cases(check, lookup):
    """(st) A staged suite is handed to the writer narrowed to the blocks the
    task's `tests.add` entries name, and whole when any entry names none."""
    base = "python3 %s --selftest" % (_SUITE,)

    def handed(cases, text=SR_BLOCKS, **kw):
        plan = _sr_plan([_SR_SWEEP, _SR_LINT])
        plan[2]["tests"]["add"] = ["%s: %s" % (_SUITE, c) for c in cases]
        root = sr_project({_SUITE: text})
        try:
            lines = lookup.compose_writer_prompt(plan[0], plan[1], plan[2],
                                                 driven=True, project=root, **kw)
            red = M.suite_plan(plan[0], plan[1], plan[2], project=root)["red"]
        finally:
            shutil.rmtree(root, ignore_errors=True)
        return _sp_items(lines), red

    items, red = handed(["a case in bb-block"])
    check("st1 a staged suite whose new cases sit in a named block is handed "
          "with --stage <block>, while red-first's command stays the whole "
          "suite: %r" % ((items, red),),
          items == ["- %s --stage bb-block" % (base,)] and red[0] == base)
    items, _red = handed(["in bb-block, one", "in aa-block, two", "bb-block again"])
    check("st2 two named blocks are each handed once, in the table's order: %r"
          % (items,),
          items == ["- %s --stage aa-block --stage bb-block" % (base,)])
    items, _red = handed(["in bb-block, one", "a case with no block"])
    check("st3 one entry naming no block hands the whole suite, since where its "
          "case sits is unknown: %r" % (items,), items == ["- %s" % (base,)])
    items, _red = handed(["a case in bb-blocks and zz-block"])
    check("st4 a word that only contains a label, or a label the table lacks, "
          "narrows nothing: %r" % (items,), items == ["- %s" % (base,)])
    items, _red = handed(["a case in bb-block"],
                         text='STAGES = (("bb-block", "_b"),)\n' + SR_HANDS_ON)
    check("st5 THE OTHER DIRECTION: a suite whose main block is not staged_main's "
          "is never handed --stage, table or not: %r" % (items,),
          items == ["- %s" % (base,)])
    items, _red = handed(["a case in bb-block"],
                         affected=("%s %s" % (_SWEEP, _SUITE),
                                   "%s %s tests/test_other.py" % (_SWEEP, _SUITE)))
    check("st6 an affected command running only the narrowed suite is not listed "
          "beside it, one running another suite too still is: %r" % (items,),
          items == ["- %s --stage bb-block" % (base,),
                    "- %s %s tests/test_other.py (%s)"
                    % (_SWEEP, _SUITE, lookup.AFFECTED_NOTE)])


def _helper_cut_cases(check):
    """`narrow_command`: the red-first helper's cut of a staged suite to the
    blocks holding a task's new cases, which the drive asks before it lets
    that proof run beside a task gate."""
    import _loader
    helper = _loader.load_script("stamp-verification.py",
                                 modname="stamp_verification_nc")
    shared = ("narrow_command", "split_scope", "stage_rows", "new_check_calls",
              "check_calls", "SuiteRuns", "suite_argvs", "sweep_suites",
              "project_offset", "checkout_task", "expand_declared", "red_split")
    copies = [n for n in shared if getattr(helper, n, None) is not getattr(M, n)]
    check("nc1 the helper names this module's cut rather than copying it - each "
          "shared name is the same object in both: %r" % (copies,), copies == [])
    rel = "tests/test_staged.py"
    head = ("STAGES = [('a-block', 'f'), ('b-block', 'g')]\n\n\n"
            "def f(check):\n    check('old1 a', True)\n\n\n"
            "def g(check):\n    check('old2 b', True)\n")
    now = head.replace("    check('old2 b', True)\n",
                       "    check('old2 b', True)\n    check('new1 c', True)\n")
    sweep = ["python3", "tools/sweep-selftests.py"]
    got = M.narrow_command(sweep + [rel], {rel: head}, {rel: now})
    check("nc2 a sweep naming one staged suite whose new case sits in one block "
          "is cut to that block alone, one argv: %r" % (got,),
          got["narrowed"] is True and got["blocks"] == ["b-block"]
          and getattr(got["cmd"], "parts", None) == [
              ["python3", rel, "--selftest", "--stage", "b-block"]])
    # The twin the drive's cap would make: `--jobs 1` is an option, and a sweep
    # naming anything but suites runs whole.
    capped = M.narrow_command(sweep + ["--jobs", "1", rel], {rel: head},
                              {rel: now})
    check("nc2t THE TWIN: the same sweep capped with --jobs 1 runs whole, and "
          "says the sweep names options: %r" % (capped,),
          capped["narrowed"] is False and "options (--jobs, 1)" in capped["clause"])


def _reach_cases(check):
    """`stage_reach` and `unplaced_check_calls`: which blocks run each case of a
    staged suite, read through the functions a block calls or hands on."""
    text = ("STAGES = [('a-block', 'f'), ('b-block', 'g')]\n\n\n"
            "def f(check):\n    check('a1 x', True)\n    shared(check)\n\n\n"
            "def g(check, lone=None):\n    shared(check)\n    lone(check)\n"
            "    stage(check, 'x', handed)\n    kept = [listed]\n\n\n"
            "def shared(check):\n    check('s1 y', True)\n\n\n"
            "def handed(check):\n    check('h1 z', True)\n\n\n"
            "def lone(check):\n    check('l1 w', True)\n\n\n"
            "def listed(check):\n    check('t1 v', True)\n")
    rows = M.stage_rows(text)
    reach = M.stage_reach(text, rows)
    check("rc1 a helper two blocks call is held by both, in table order; one "
          "handed to a call is reached; one a block binds as its own parameter, "
          "or only lists, is not: %r" % (reach,),
          reach.get("shared") == ["a-block", "b-block"]
          and reach.get("handed") == ["b-block"]
          and "lone" not in reach and "listed" not in reach)
    unplaced = M.unplaced_check_calls(text, rows)
    fixed = text.replace("    lone(check)\n",
                         "    lone(check)\n    listed(check)\n").replace(
        "def g(check, lone=None):", "def g(check):")
    check("rc2 the cases no block reaches are exactly those two helpers', and "
          "the twin - every helper called - has none: %r %r"
          % (unplaced, M.unplaced_check_calls(fixed, rows)),
          [fn for fn, _lit in unplaced] == ["listed", "lone"]
          and M.unplaced_check_calls(fixed, rows) == [])


def _cases(check):
    _cut_cases(check)
    _helper_cut_cases(check)
    _reach_cases(check)
    _option_value_cases(check)
    _coverage_cases(check)
    _naming_cases(check)
    _derived_cases(check)
    _own_cases(check)
    _all_suites_cases(check)
    _suite_plan_cases(check)
    _binding_cases(check)
    _self_running_red_cases(check)
    import _loader
    lookup = _loader.load_script("audit-lookup.py", modname="audit_lookup")
    _gate_line_cases(check, lookup)
    _stage_cases(check, lookup)
    _selftest_mode_cases(check, lookup)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__suite_command.py --selftest\n")
    raise SystemExit(2)
