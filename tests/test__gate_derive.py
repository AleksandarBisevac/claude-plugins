#!/usr/bin/env python3
"""
The cases for `_gate_derive.py` -- the gate helpers' one home, and `derive()`.

`is_shared_key`/`path_scoped_sibling`/`repointed` moved here from
`audit-task.py` unchanged; `test_audit_task.py`'s own `tg`-prefixed cases still
drive them end to end through `add`/`scope`, so this file's cases for the three
are narrow: they exist to pin the identity `audit-task.py`'s aliases hold, not
to re-litigate behaviour a sibling suite already proves.

The bulk of this file is `derive()`: a phase's sign-off gate, computed from a
manifest, a phase and a `facts` dict this suite builds BY HAND -- no
subprocess, no git, no listing ever really run. `dg`-prefixed cases.
"""

import ast
import os
import shlex
import subprocess
import sys
import tempfile

import _harness                                   # sets sys.path for scripts/ + hooks/
from _output import safe_stdio, SCRIPTS_DIR, HOOKS_DIR  # noqa: E402
import _gate_derive as M                           # noqa: E402


def _phase(**kw):
    p = {"id": "P1", "title": "P", "status": "pending", "tasks": []}
    p.update(kw)
    return p


def _task(tid, **kw):
    t = {"id": tid, "title": tid, "status": "pending"}
    t.update(kw)
    return t


def _manifest(meta=None, phase=None):
    m = {"meta": meta or {}, "phases": [phase] if phase else []}
    return m


# A sibling task whose OWN gate is path-scoped: every phase below needs one of
# these before `derive()` has any spelling to narrow through at all.
def _sibling(gate):
    return _task("P1.1", tests={"gate": gate, "gateBasis": "tests.add"})


# --- re-pointed paths are quoted for the shell the gate runs in ---------------
# `run-test-gate.py` hands every gate entry to a POSIX shell, so a path the
# re-point substitutes is one shell word only if it is quoted as one. Each
# fixture path below is chosen so the unquoted join and the quoted one differ.
def _shell_words(command):
    """The words a POSIX shell reads out of `command`, or None when an
    unbalanced quote leaves it unreadable -- an entry the shell would refuse
    must fail its case, not end the suite before the cases after it run."""
    try:
        return shlex.split(command)
    except ValueError:
        return None


def _quoting_cases(check, build):
    spaced = M.repointed(["python3 tests/test_a.py"], build,
                         ["backend/tests/test old.py"])
    check("q1 a path with a SPACE is substituted as ONE shell word: %r"
          % (spaced,),
          spaced == ["python3 'backend/tests/test old.py'"]
          and _shell_words(spaced[0]) == ["python3", "backend/tests/test old.py"])

    apostrophe = "tests/it" + "'" + "s.py"
    quoted = M.repointed(["python3 tests/test_a.py -v"], build, [apostrophe])
    check("q2 a path with a SINGLE QUOTE survives the shell's own reading: %r"
          % (quoted,),
          len(quoted) == 1
          and _shell_words(quoted[0]) == ["python3", apostrophe, "-v"])

    # The allow case: the direction a quote-everything mutation breaks. An
    # ordinary path, a flag, a `--` separator and a shared key all come back
    # byte for byte as the unquoted join has always written them.
    plain = M.repointed(["npm test -- --runInBand ph.test.ts", "lint",
                         "cd web && npx vitest run a.test.ts"], build,
                        ["src/a.test.ts", "src/b-c_d.test.ts"])
    check("q3 an ordinary path, its flags and a shared key are unchanged "
          "byte for byte: %r" % (plain,),
          plain == ["npm test -- --runInBand src/a.test.ts src/b-c_d.test.ts",
                    "lint",
                    "cd web && npx vitest run src/a.test.ts src/b-c_d.test.ts"])

    single = M.repointed(["python3 'tests/test old.py' -v"], build,
                         ["tests/b.py"])
    double = M.repointed(['pytest -k "a or b" "tests/x y.py"'], build,
                         ["tests/z w.py"])
    check("q4 a sibling that already QUOTES its path is re-pointed, never "
          "quoted twice, and its other quoted words keep their spelling: "
          "%r %r" % (single, double),
          single == ["python3 tests/b.py -v"]
          and double == ['pytest -k "a or b" \'tests/z w.py\''])

    quoted_only = ["python3 'tests/test old.py' -v"]
    picked = M.path_scoped_sibling(
        _phase(tasks=[_task("P0.1", tests={"gate": ["lint"]}),
                      _sibling(quoted_only)]), build)
    moved = M.repointed(picked[0] or [], build, ["tests/b c.py"])
    check("q6 a sibling whose ONLY path is quoted is picked as the shape, and "
          "re-points to a quoted path: %r -> %r" % (picked, moved),
          picked == (quoted_only, "P1.1")
          and moved == ["python3 'tests/b c.py' -v"])

    if not os.path.exists("/bin/sh"):
        _harness.skip(check, "q5", "no POSIX `/bin/sh` here, which is the "
                      "shell run-test-gate spawns elsewhere", True)
        return
    root = tempfile.mkdtemp(prefix="gate-derive-quote-")
    try:
        suite_dir = os.path.join(root, "backend", "tests")
        os.makedirs(suite_dir)
        marker = os.path.join(root, "ran.txt")
        with open(os.path.join(suite_dir, "test old.py"), "w") as fh:
            fh.write("open(%r, 'w').write('ran')\n" % (marker,))
        # The interpreter arrives through the environment rather than as a
        # literal: its own absolute path can end in a dotted version, which
        # reads as a file token and would itself be re-pointed.
        entry = M.repointed(['"$GATE_DERIVE_PY" tests/test_a.py'], build,
                            ["backend/tests/test old.py"])[0]
        env = dict(os.environ, GATE_DERIVE_PY=sys.executable)
        proc = subprocess.run(["/bin/sh", "-c", entry], cwd=root, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        ran = os.path.isfile(marker)
        output = proc.stdout.decode("utf-8", "replace")
    finally:
        _harness.remove_tree(root)
    check("q5 the re-pointed entry RUNS from the project root through "
          "`/bin/sh -c`: exit %s, ran %s, output %r"
          % (proc.returncode, ran, output),
          proc.returncode == 0 and ran)


# --- cases --------------------------------------------------------------------
# --- the runner each path is gated by --------------------------------------------
# The testbed's shape: a pnpm Next.js repo whose gate names vitest AND playwright.
# A re-point that hands every path to every entry runs vitest on an e2e spec and
# playwright on a unit test - both find no tests - so each path goes to the runner
# that collects it, asked of `_runner_collects`.
VITEST_NARROW = "export default defineConfig({ test: { include: ['tests/unit/**/*.test.ts'] } });\n"
VITEST_WIDE = ("export default defineConfig({ test: { include: "
               "['tests/unit/**/*.test.ts', 'e2e/**/*.spec.ts'] } });\n")
TESTBED_SHAPE = ["lint", "pnpm vitest run tests/unit/a.test.ts",
                 "pnpm playwright test e2e/a.spec.ts"]
TESTBED_BUILD = {"lint": "pnpm lint"}


def _vitest_repo(config=VITEST_NARROW):
    root = tempfile.mkdtemp(prefix="gate-derive-rg-")
    with open(os.path.join(root, "vitest.config.ts"), "w") as fh:
        fh.write(config)
    return root


def _runner_cases(check):
    import shutil
    check("rg1 `entry_runner` names the runner a gate entry invokes, through a "
          "package runner or a module flag, and None for an entry that names none: %r"
          % ([M.entry_runner(e) for e in (
              "pnpm vitest run a.test.ts", "pnpm exec playwright test x.spec.ts",
              "python3 -m pytest tests/test_a.py", "npx jest a.test.js",
              "npm test -- a.ts", "pnpm lint")],),
          [M.entry_runner(e) for e in (
              "pnpm vitest run a.test.ts", "pnpm exec playwright test x.spec.ts",
              "python3 -m pytest tests/test_a.py", "npx jest a.test.js",
              "npm test -- a.ts", "pnpm lint")]
          == ["vitest", "playwright", "pytest", "jest", None, None])
    root = _vitest_repo()
    try:
        got, notes = M.repointed_by_runner(
            TESTBED_SHAPE, TESTBED_BUILD,
            ["tests/unit/b.test.ts", "e2e/b.spec.ts"], root)
        check("rg2 a unit test goes to vitest alone and an e2e spec to playwright "
              "alone, the shared key carried through: %r" % (got,),
              got == ["lint", "pnpm vitest run tests/unit/b.test.ts",
                      "pnpm playwright test e2e/b.spec.ts"])
        got, notes = M.repointed_by_runner(
            TESTBED_SHAPE, TESTBED_BUILD, ["e2e/b.spec.ts"], root)
        check("rg3 only an e2e spec: the vitest entry is DROPPED, not left naming "
              "no path (which would run the whole suite), and a note says so: %r"
              % ((got, notes),),
              got == ["lint", "pnpm playwright test e2e/b.spec.ts"]
              and any("vitest" in n and "e2e/b.spec.ts" in n for n in notes))
        got, notes = M.repointed_by_runner(
            TESTBED_SHAPE, TESTBED_BUILD,
            ["src/x.ts", "e2e/b.spec.ts", "e2e/helpers/design-parity.ts"], root)
        check("rg4 a source file goes to the unit runner only, and an e2e helper "
              "(a file playwright cannot run) to none, said in a note: %r"
              % ((got, notes),),
              got == ["lint", "pnpm vitest run src/x.ts",
                      "pnpm playwright test e2e/b.spec.ts"]
              and any("design-parity.ts" in n for n in notes))
        got, notes = M.repointed_by_runner(
            ["pnpm vitest run tests/unit/a.test.ts"], TESTBED_BUILD,
            ["e2e/b.spec.ts"], root)
        check("rg5 ALLOW: one runner in the shape is the old re-point, every path "
              "to it and no note - there is nothing to tell apart: %r" % ((got, notes),),
              got == ["pnpm vitest run e2e/b.spec.ts"] and notes == [])
        got, notes = M.repointed_by_runner(
            ["npm test -- tests/unit/a.test.ts"], TESTBED_BUILD,
            ["e2e/b.spec.ts"], root)
        check("rg6 ALLOW: an entry naming no known runner keeps every path: %r"
              % ((got, notes),), got == ["npm test -- e2e/b.spec.ts"])
    finally:
        shutil.rmtree(root, ignore_errors=True)
    wide = _vitest_repo(VITEST_WIDE)
    try:
        got, notes = M.repointed_by_runner(
            TESTBED_SHAPE, TESTBED_BUILD, ["e2e/b.spec.ts"], wide)
        check("rg7 a config that includes e2e/ makes vitest collect the spec, so "
              "vitest gets it and playwright does not: %r" % ((got, notes),),
              "pnpm vitest run e2e/b.spec.ts" in got
              and not any("playwright" in e for e in got))
    finally:
        shutil.rmtree(wide, ignore_errors=True)
    bare = tempfile.mkdtemp(prefix="gate-derive-rg-")
    try:
        got, notes = M.repointed_by_runner(
            TESTBED_SHAPE, TESTBED_BUILD,
            ["tests/unit/b.test.ts", "e2e/b.spec.ts"], bare)
        check("rg8 vitest's default include collects both spellings when no config "
              "narrows it, and an e2e spec is still playwright's too - the "
              "unit runner's COLLECTED answer wins, so the spec runs under vitest "
              "alone: %r" % ((got, notes),),
              got == ["lint", "pnpm vitest run tests/unit/b.test.ts e2e/b.spec.ts"])
    finally:
        shutil.rmtree(bare, ignore_errors=True)


# --- which declared paths a slot takes ----------------------------------------
def _slot_cases(check):
    """The word in front of a slot decides whether it takes sources, read the
    same way off a recorded template and a sibling's entry; a re-point keeps
    the program and an always entry where they stand."""
    rec = M.SPELLING_SOURCE
    reads = (
        (["npx jest --findRelatedTests {paths}"], rec, True),
        (["npx vitest related {paths} --run"], rec, True),
        (["pytest -k related {paths}"], rec, False),
        (["pytest {paths}"], rec, False),
        (["npx jest --findRelatedTests src/a.tsx"], "P1.1", True),
        (["npm test -- --findRelatedTests src/a.tsx"], "P1.1", True),
        (["npx jest --config jest.config.js src/a.test.tsx"], "P1.1", False),
        (["pytest -c setup.cfg tests/test_o.py"], "P1.1", False),
        (["npx jest src/a.tsx"], "P1.1", False),
        (["python3 tools/run.py tests/test_a.py"], "P1.1", False),
    )
    wrong = [(shape, M.slot_takes_sources(shape, src, {}))
             for shape, src, want in reads
             if M.slot_takes_sources(shape, src, {}) is not want]
    check("gdk1 `slot_takes_sources` reads the related-tests word in a "
          "slot-holding command, the recorded `{paths}` and a sibling's slot "
          "alike: "
          "--findRelatedTests anywhere, `related` only after vitest, and never "
          "an option's argument or what the slot holds; wrong: %r" % (wrong,),
          not wrong)
    kept = M.repointed(["pytest tests/test_smoke.py",
                        "python3 tools/run.py tests/a.py",
                        "python3 tests/test_a.py"], {}, ["tests/test_b.py"],
                       keep=["pytest tests/test_smoke.py"])
    check("gdk2 `repointed` carries an always entry (`keep`) through whole, keeps "
          "the program an interpreter runs where it stands, and still replaces "
          "a suite run as the program: %r" % (kept,),
          kept == ["pytest tests/test_smoke.py",
                   "python3 tools/run.py tests/test_b.py",
                   "python3 tests/test_b.py"])
    tpl = ["python3 tools/run.py {paths}"]
    named = (
        M.untaken_slot_paths(["python3 tools/run.py tests/test_a.py"],
                             ["tools/run.py", "tests/test_a.py"], tpl, rec, {}),
        M.untaken_slot_paths(["python3 tools/run.py tools/run.py"],
                             ["tools/run.py"], tpl, rec, {}),
        M.untaken_slot_paths(["sh tools/check.sh", "pytest tools/check.sh"],
                             ["tools/check.sh"], ["pytest {paths}"], rec, {},
                             keep=["sh tools/check.sh"]),
        M.untaken_slot_paths(["npx jest --findRelatedTests src/a.tsx docs/g.md"],
                             ["src/a.tsx", "docs/g.md"],
                             ["npx jest --findRelatedTests src/o.tsx"], "P1.1",
                             {}))
    check("gdk3 `untaken_slot_paths` reads by position: a path the template or "
          "an always entry names is exempt where it names it and named where "
          "it is written into the slot, and a source-taking slot still has a "
          "document named: %r" % (named,),
          named == ([], ["tools/run.py"], ["tools/check.sh"], ["docs/g.md"]))
    _command_mode_cases(check)
    _command_slot_cases(check)


# --- one command, one slot, one mode -----------------------------------------
def _reading(entry):
    """`[(slot paths, takes sources)]` per command of `entry`, or the reason
    the module cannot answer (no per-command reading at all)."""
    read = getattr(M, "slot_reading", None)
    if read is None:
        return "no slot_reading"
    return [(paths, bool(sources)) for paths, sources in read(entry)]


def _call(fn, *args, **kwargs):
    """`fn(*args, **kwargs)`, or the TypeError a module without the keyword
    raises, as a value the case prints rather than a crash."""
    try:
        return fn(*args, **kwargs)
    except TypeError as exc:
        return "TypeError: %s" % exc


def _command_mode_cases(check):
    """Whether a slot takes sources is its OWN command's question: a related
    word in one command of an entry, or in one entry of a gate, says nothing
    about the next one's slot."""
    reads = (
        ("npx vitest related src/O.ts --run && npx playwright test e2e/o.spec.ts",
         [(["src/O.ts"], True), (["e2e/o.spec.ts"], False)]),
        ("npx jest --findRelatedTests src/O.ts && pytest tests/test_o.py",
         [(["src/O.ts"], True), (["tests/test_o.py"], False)]),
        ("npx jest --config jest.config.js --findRelatedTests src/O.tsx",
         [(["src/O.tsx"], True)]),
        ("npm test -- --findRelatedTests src/O.ts", [(["src/O.ts"], True)]),
        # the over-fire direction: a word that only looks like the mode
        ("pytest -k related tests/test_o.py", [(["tests/test_o.py"], False)]),
        ("npx related src/O.ts", [(["src/O.ts"], False)]),
    )
    wrong = [(e, _reading(e)) for e, want in reads if _reading(e) != want]
    pair = ["npx vitest related src/O.ts --run", "npx playwright test e2e/o.spec.ts"]
    chained = ["npx jest --findRelatedTests src/O.ts && pytest tests/test_o.py"]
    named = (
        M.untaken_slot_paths(["npx vitest related src/y.ts --run",
                              "npx playwright test src/y.ts"],
                             ["src/y.ts"], pair, "P1.1", {}),
        M.untaken_slot_paths(["npx vitest related src/y.ts --run"],
                             ["src/y.ts"], pair, "P1.1", {}),
        M.untaken_slot_paths(
            ["npx jest --findRelatedTests src/y.ts && pytest src/y.ts tests/test_y.py"],
            ["src/y.ts", "tests/test_y.py"], chained, "P1.1", {}),
        M.untaken_slot_paths(
            ["npx jest --findRelatedTests src/y.ts && pytest tests/test_y.py"],
            ["src/y.ts", "tests/test_y.py"], chained, "P1.1", {}),
        # a related slot relates modules of its runner's language: a Python
        # source or suite handed to jest's is a run of nothing
        M.untaken_slot_paths(["npx jest --findRelatedTests src/y.py tests/test_y.py"],
                             ["src/y.py", "tests/test_y.py"], chained, "P1.1", {}),
        # a template whose `{paths}` is no word of its own is read back by
        # its text around the placeholder, under the template's one mode
        M.untaken_slot_paths(["sh -c 'pytest tests/test_y.py docs/y.md'"],
                             ["tests/test_y.py", "docs/y.md"],
                             ["sh -c 'pytest {paths}'"], M.SPELLING_SOURCE, {}),
        M.untaken_slot_paths(["pytest --files=tests/test_y.py src/y.py"],
                             ["tests/test_y.py", "src/y.py"],
                             ["pytest --files={paths}"], M.SPELLING_SOURCE, {}))
    check("gdk4 a slot takes sources by its own command's words - a related "
          "word in one command or one entry leaves the next one's slot taking "
          "suites alone - and the refusal names, per command, what that "
          "command's slot does not take (allow rows: the same paths where "
          "each command takes them); wrong readings: %r, named: %r"
          % (wrong, named),
          not wrong and named == (["src/y.ts"], [], ["src/y.ts"], [],
                                  ["src/y.py", "tests/test_y.py"],
                                  ["docs/y.md"], ["src/y.py"]))
    spelling = ["npx jest --findRelatedTests {paths} && pytest {paths}"]
    handed = (
        _call(M.repointed, chained, {}, ["src/a.ts", "tests/test_a.py"],
              by_kind=True),
        _call(M.repointed, chained, {}, ["src/a.ts"], by_kind=True),
        _call(M.repointed, pair, {}, ["src/y.ts"], by_kind=True),
        _call(M.repointed, pair, {}, ["src/y.ts", "e2e/y.spec.ts"], by_kind=True),
        _call(M.point_shape, spelling, M.SPELLING_SOURCE, {},
              ["src/a.ts", "tests/test_a.py"], by_kind=True),
        # a template whose one command takes every path is filled byte for byte
        _call(M.point_shape, ["pytest  -q {paths}"], M.SPELLING_SOURCE, {},
              ["tests/test_a.py"], by_kind=True),
        # NO COMMAND HOLDS `{paths}` AS A WORD OF ITS OWN (inside `sh -c`
        # quoting, or `--x={paths}`): the template is filled by literal
        # substitution, every path without `by_kind` and those the template's
        # one mode takes with it - read inside the quoting where it sits
        _call(M.point_shape, ["sh -c 'pytest {paths}'"], M.SPELLING_SOURCE,
              {}, ["tests/test_a.py", "src/a.ts"]),
        _call(M.point_shape, ["sh -c 'pytest {paths}'"], M.SPELLING_SOURCE,
              {}, ["tests/test_a.py", "src/a.ts"], by_kind=True),
        _call(M.point_shape, ["pytest --files={paths}"], M.SPELLING_SOURCE,
              {}, ["tests/test_a.py", "src/a.ts"], by_kind=True),
        _call(M.point_shape,
              ["bash -c 'cd web && npx jest --findRelatedTests {paths}'"],
              M.SPELLING_SOURCE, {}, ["src/a.ts", "docs/a.md"], by_kind=True),
        _call(M.taken_paths, ["pytest --files={paths}"], M.SPELLING_SOURCE,
              {}, ["tests/test_a.py", "src/a.ts", "docs/a.md"]),
        # ...and so does the phase-level derivation, which hands it every path
        _literal_derived("bash -c 'cd api && pytest {paths}'"),
        _literal_derived("pytest --files={paths}"))
    check("gdk6 each command of an entry receives only the declared paths its "
          "own slot takes, a command left with none is dropped with its "
          "separator and an entry left with none is dropped, recorded "
          "spelling and sibling alike; a template with no `{paths}` word of "
          "its own is filled literally, at derive() and point_shape alike, "
          "never answered with no entry: %r" % (handed,),
          handed == (
              ["npx jest --findRelatedTests src/a.ts && pytest tests/test_a.py"],
              ["npx jest --findRelatedTests src/a.ts"],
              ["npx vitest related src/y.ts --run"],
              ["npx vitest related src/y.ts e2e/y.spec.ts --run",
               "npx playwright test e2e/y.spec.ts"],
              ["npx jest --findRelatedTests src/a.ts && pytest tests/test_a.py"],
              ["pytest  -q tests/test_a.py"],
              ["sh -c 'pytest tests/test_a.py src/a.ts'"],
              ["sh -c 'pytest tests/test_a.py'"],
              ["pytest --files=tests/test_a.py"],
              ["bash -c 'cd web && npx jest --findRelatedTests src/a.ts'"],
              ["tests/test_a.py"],
              ["bash -c 'cd api && pytest tests/test_new.py'"],
              ["pytest --files=tests/test_new.py"]))


def _literal_derived(spelling):
    """`derive()`'s entries for a phase whose recorded spelling is `spelling`
    and whose one changed path is a new suite."""
    man = _manifest(
        meta={"buildCommands": {"unit": "pytest"},
              "phaseGate": {"mode": "shadow", "derived": {"spelling": spelling}}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["unit"]})]))
    return M.derive(man, man["phases"][0],
                    {"changedSince": ["tests/test_new.py"]})["entries"]


def _command_slot_cases(check):
    """The slot is located per command: the path words that are neither the
    program nor an option or its argument. Only those are replaced; an
    option's argument stays where it stands, before the slot or after it."""
    rows = (
        ("npx jest --config jest.config.js src/Other.test.tsx",
         ["src/Card.test.tsx"],
         "npx jest --config jest.config.js src/Card.test.tsx"),
        ("npx jest src/Other.test.tsx --config jest.config.js",
         ["src/Card.test.tsx"],
         "npx jest src/Card.test.tsx --config jest.config.js"),
        ("npx jest --config=jest.config.js src/Other.test.tsx",
         ["src/Card.test.tsx"],
         "npx jest --config=jest.config.js src/Card.test.tsx"),
        ("pytest -c setup.cfg tests/test_o.py", ["tests/test_a.py"],
         "pytest -c setup.cfg tests/test_a.py"),
        ("pytest tests/test_o.py -c setup.cfg", ["tests/test_a.py"],
         "pytest tests/test_a.py -c setup.cfg"),
        ("pytest --cov-config .coveragerc --rootdir sub/root.d tests/test_o.py",
         ["tests/test_a.py"],
         "pytest --cov-config .coveragerc --rootdir sub/root.d tests/test_a.py"),
        ("npx jest --findRelatedTests src/O.tsx --config jest.config.js",
         ["src/Card.tsx"],
         "npx jest --findRelatedTests src/Card.tsx --config jest.config.js"),
        ("python3 tools/a.py tests/test_o.py && python3 tools/b.py tests/test_p.py",
         ["tests/test_x.py"],
         "python3 tools/a.py tests/test_x.py && python3 tools/b.py tests/test_x.py"),
        # no command has a slot: the entry is the spelling's own, copied whole
        ("python3 tools/a.py t && python3 tools/b.py u", ["tests/test_x.py"],
         "python3 tools/a.py t && python3 tools/b.py u"),
        # the program stays; a suite run as the program is the slot
        ("python3 tools/run.py tests/test_o.py", ["tests/test_a.py"],
         "python3 tools/run.py tests/test_a.py"),
        ("python3 tests/test_o.py", ["tests/test_a.py"], "python3 tests/test_a.py"),
        # a short flag one runner reads bare (vitest's -w watch, jest's -o
        # onlyChanged and -e expand) takes no argument, so the suite behind
        # it is still the slot, whichever runner spells it with one
        ("npx vitest -w src/o.test.ts", ["src/a.test.ts"],
         "npx vitest -w src/a.test.ts"),
        ("npx jest -o src/O.test.tsx", ["src/Card.test.tsx"],
         "npx jest -o src/Card.test.tsx"),
        ("npx jest -e src/O.test.tsx", ["src/Card.test.tsx"],
         "npx jest -e src/Card.test.tsx"),
    )
    wrong = [(entry, M.repointed([entry], {}, paths), want)
             for entry, paths, want in rows
             if M.repointed([entry], {}, paths) != [want]]
    located = [(e, _reading(e)) for e in (
        "npx jest --config jest.config.js src/a.test.tsx",
        "pytest tests/test_o.py -c setup.cfg",
        "python3 tools/run.py tests/test_a.py",
        "python3 tests/test_a.py",
        "npx vitest -w src/a.test.ts")]
    # A recorded template's own positional path is the spelling's, not the
    # slot: read by the template's words around `{paths}`, it is exempt where
    # the template names it and named where it is written into the slot. A
    # reading of the words alone would call it the slot and refuse the gate
    # the derivation itself wrote.
    tpl = ["pytest tools/plugin_hooks.py {paths}"]
    rec = M.SPELLING_SOURCE
    own = (M.untaken_slot_paths(["pytest tools/plugin_hooks.py tests/test_a.py"],
                                ["tools/plugin_hooks.py", "tests/test_a.py"],
                                tpl, rec, {}),
           M.untaken_slot_paths(
               ["pytest tools/plugin_hooks.py tools/plugin_hooks.py tests/test_a.py"],
               ["tools/plugin_hooks.py", "tests/test_a.py"], tpl, rec, {}))
    check("gdk7 a path the recorded template names in its own words is not in "
          "the slot, and the same path written into the slot is: %r" % (own,),
          own == ([], ["tools/plugin_hooks.py"]))
    check("gdk5 the slot of each command is its path words less the program "
          "and every option's argument (`--config`, `-c`, `--cov-config`, "
          "`--rootdir` and the `=` forms), and only those are replaced; "
          "wrong re-points: %r; readings: %r" % (wrong, located),
          not wrong and [r for _e, r in located] == [
              [(["src/a.test.tsx"], False)], [(["tests/test_o.py"], False)],
              [(["tests/test_a.py"], False)], [(["tests/test_a.py"], False)],
              [(["src/a.test.ts"], False)]])


def _cases(check):
    build = {"unit": "npm test -- ph.test.ts", "lint": "eslint ."}

    # --- the moved functions, pinned by identity rather than re-tested --------
    check("m1 `is_shared_key` reads the DECLARATION, not the shape",
          M.is_shared_key("unit", build) is True
          and M.is_shared_key("npm test -- x", build) is False)
    check("m2 `path_scoped_sibling` finds the first task carrying a "
          "path-scoped entry",
          M.path_scoped_sibling(
              _phase(tasks=[_task("P0.1", tests={"gate": ["lint"]}),
                            _sibling(["npm test -- ph.test.ts"])]),
              build)
          == (["npm test -- ph.test.ts"], "P1.1"))
    check("m3 `repointed` swaps the path and keeps the flags",
          M.repointed(["npm test -- ph.test.ts"], build, ["src/a.test.ts"])
          == ["npm test -- src/a.test.ts"])
    _quoting_cases(check, build)
    _runner_cases(check)
    _slot_cases(check)

    # --- mode absent: no derivation at all ------------------------------------
    no_mode = _manifest(meta={"buildCommands": build},
                        phase=_phase(tasks=[_sibling(["npm test -- ph.test.ts"])]))
    result = M.derive(no_mode, no_mode["phases"][0], {})
    check("dg0 `meta.phaseGate.mode` absent -> no derivation at all, the wide "
          "default is the whole answer: %r" % (result,),
          result["derived"] is False and result["narrowed"] is False
          and result["entries"] == ["unit", "lint"])

    # --- dg1: importers arm, DERIVED = FULL vs. a strict subset ---------------
    def _importers_manifest():
        return _manifest(
            meta={"buildCommands": build,
                 "phaseGate": {"mode": "shadow",
                               "derived": {"listing": {},
                                          "verifiedOn": {"command": "node -v",
                                                        "answer": "v20"}}}},
            phase=_phase(tasks=[_sibling(["npm test -- ph.test.ts"])]))

    full_manifest = _importers_manifest()
    full_facts = {"versionAnswer": "v20",
                 "listing": {"exit": 0, "paths": ["a.test.ts", "b.test.ts"]},
                 "fullListing": {"exit": 0, "paths": ["a.test.ts", "b.test.ts"]}}
    full_result = M.derive(full_manifest, full_manifest["phases"][0], full_facts)
    check("dg1 an importer listing EQUAL to the full listing means the wide "
          "gate IS the answer - 'DERIVED = FULL' is printed and nothing is "
          "narrowed (mutation: drop the subset comparison -> red): %r"
          % (full_result,),
          full_result["narrowed"] is False
          and "DERIVED = FULL" in full_result["lines"]
          and full_result["basis"] == "wide: importers resolved to the full suite"
          and full_result["entries"] == ["unit", "lint"])

    subset_manifest = _importers_manifest()
    subset_facts = {"versionAnswer": "v20",
                    "listing": {"exit": 0, "paths": ["a.test.ts"]},
                    "fullListing": {"exit": 0,
                                   "paths": ["a.test.ts", "b.test.ts"]}}
    subset_result = M.derive(subset_manifest, subset_manifest["phases"][0],
                             subset_facts)
    check("dg1-allow a STRICT subset keeps narrowed true and prints no "
          "'DERIVED = FULL' line - the union also carries the sibling's own "
          "narrowed path, `ph.test.ts`: %r" % (subset_result,),
          subset_result["narrowed"] is True
          and "DERIVED = FULL" not in subset_result["lines"]
          and subset_result["entries"]
          == ["npm test -- ph.test.ts a.test.ts"])

    # --- dg2: NEITHER fallback (no spelling, or nothing to narrow to) ever ---
    # returns an empty gate, and both respect `meta.phaseGate.exclude` the same
    # way `phase_gate_default` already does for a NEW phase's wide gate.
    no_spelling_exclude = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow", "exclude": ["lint"]}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": []})]))
    empty_result = M.derive(no_spelling_exclude, no_spelling_exclude["phases"][0], {})
    check("dg2 no path-scoped sibling AND `exclude` in play - falls back to "
          "the DEFAULT's non-always part (exclude respected), never an empty "
          "gate (mutation: return [] -> red; mutation: fall back to every "
          "buildCommands key, ignoring exclude -> red): %r" % (empty_result,),
          empty_result["entries"] == ["unit"]
          and empty_result["narrowed"] is False
          and empty_result["basis"] == "phase-no-spelling")

    always_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow", "always": ["lint"],
                          "exclude": ["lint"]}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": []})]))
    always_result = M.derive(always_manifest, always_manifest["phases"][0], {})
    check("dg2b ALWAYS IS ALWAYS even inside that fallback: a key in both "
          "`always` and `exclude` stays in, first (it is a declared always) "
          "with `unit` following as the default's other buildCommands key: "
          "%r" % (always_result,),
          always_result["entries"] == ["lint", "unit"])

    # --- dg4: the pinned boundary sentence -------------------------------------
    coupling_manifest = _manifest(
        meta={"buildCommands": build, "phaseGate": {"mode": "shadow"},
             "coupling": [{"test": "coupled.test.ts",
                          "sources": ["src/shared.ts"],
                          "basis": {"runId": "r1"}}]},
        phase=_phase(tasks=[
            _task("P1.1", files=["src/shared.ts"],
                 tests={"gate": ["npm test -- ph.test.ts"],
                       "gateBasis": "tests.add"})]))
    coupled_result = M.derive(coupling_manifest, coupling_manifest["phases"][0], {})
    check("dg4 a NARROWED basis always carries the pinned sentence naming its "
          "own ceiling - widen-only pin, so an over-claiming basis is caught: "
          "%r" % (coupled_result["basis"],),
          coupled_result["basis"] == "selected by import graph and recorded "
                                     "couplings only")
    miss_manifest = _manifest(
        meta={"buildCommands": build, "phaseGate": {"mode": "shadow"},
             "coupling": [{"test": "coupled.test.ts",
                          "sources": ["src/unrelated.ts"],
                          "basis": {"runId": "r1"}}]},
        phase=_phase(tasks=[
            _task("P1.1", files=["src/shared.ts"],
                 tests={"gate": ["npm test -- ph.test.ts"],
                       "gateBasis": "tests.add"})]))
    miss_result = M.derive(miss_manifest, miss_manifest["phases"][0], {})
    check("dg4b ...and a coupling whose sources MISS the phase's files adds "
          "nothing - a SUBSTRING check, not list membership: `repointed` "
          "joins every narrowed path into ONE entry, so 'coupled.test.ts' "
          "would never be a whole list ELEMENT even if the arm wrongly added "
          "it (mutation: drop the overlap check -> red): %r"
          % (miss_result["entries"],),
          not any("coupled.test.ts" in e for e in miss_result["entries"]))

    # --- dg10: smoke is never decided by appRootPath ---------------------------
    def _smoke_manifest(touched, exempt):
        return _manifest(
            meta={"buildCommands": build,
                 "phaseGate": {"mode": "shadow", "smoke": "e2e"},
                 "runtimeBoot": {"appRootPath": "apps/web"}},
            phase=_phase(tasks=[
                _task("P1.1", files=touched,
                     tests={"gate": ["npm test -- ph.test.ts"],
                           "gateBasis": "tests.add"})])), exempt

    outside_manifest, outside_exempt = _smoke_manifest(
        ["packages/ui/Button.tsx"], {})
    outside_result = M.derive(outside_manifest, outside_manifest["phases"][0],
                              {"exempt": outside_exempt})
    check("dg10 a real source file OUTSIDE the declared appRootPath still "
          "gets the smoke suite added - nothing here reads the prefix "
          "(mutation: decide by the prefix -> red): %r" % (outside_result,),
          "e2e" in outside_result["entries"]
          and not any("smoke: skipped" in l for l in outside_result["lines"]))

    docs_manifest, docs_exempt = _smoke_manifest(
        ["docs/readme.md"], {"docs/readme.md": True})
    docs_result = M.derive(docs_manifest, docs_manifest["phases"][0],
                           {"exempt": docs_exempt})
    check("dg10-allow a docs-and-tests-only phase skips the smoke suite with "
          "the line: %r" % (docs_result,),
          "e2e" not in docs_result["entries"]
          and any("smoke: skipped" in l for l in docs_result["lines"]))

    # dg10 alone only catches a prefix rule that skips smoke for files OUTSIDE
    # appRootPath; a rule that (wrongly) skips smoke for files INSIDE it reads
    # the SAME fixture as "not outside" and would slip past dg10 unnoticed.
    # This fixture is inside `apps/web` and is neither exempt nor a test file,
    # so the correct answer is still to ADD the smoke suite - catching the
    # OTHER prefix direction.
    inside_manifest, inside_exempt = _smoke_manifest(
        ["apps/web/pages/index.tsx"], {})
    inside_result = M.derive(inside_manifest, inside_manifest["phases"][0],
                             {"exempt": inside_exempt})
    check("dg10b ...and a real source file INSIDE the declared appRootPath "
          "still gets the smoke suite added, for the SAME reason - not "
          "exempt and not a test - catching the prefix rule's OTHER "
          "direction (mutation: skip smoke when every touched file is "
          "inside appRootPath -> red): %r" % (inside_result,),
          "e2e" in inside_result["entries"]
          and not any("smoke: skipped" in l for l in inside_result["lines"]))

    # --- dg23: the importer listing's version must match this machine's ------
    stale_manifest = _importers_manifest()
    stale_facts = {"versionAnswer": "v21",
                  "listing": {"exit": 0, "paths": ["a.test.ts"]},
                  "fullListing": {"exit": 0,
                                 "paths": ["a.test.ts", "b.test.ts"]}}
    stale_result = M.derive(stale_manifest, stale_manifest["phases"][0],
                            stale_facts)
    check("dg23 a version answer that does NOT match `verifiedOn.answer` "
          "skips the importers arm with the reason, and the OTHER arms still "
          "narrow around the sibling's own path (mutation: ignore the "
          "version -> red): %r" % (stale_result,),
          any("listing verified on v20, this machine answers v21" in l
              for l in stale_result["lines"])
          and stale_result["entries"] == ["npm test -- ph.test.ts"])

    match_manifest = _importers_manifest()
    match_facts = {"versionAnswer": "v20",
                  "listing": {"exit": 0, "paths": ["a.test.ts"]},
                  "fullListing": {"exit": 0,
                                 "paths": ["a.test.ts", "b.test.ts"]}}
    match_result = M.derive(match_manifest, match_manifest["phases"][0],
                            match_facts)
    check("dg23-allow a MATCHING version answer uses the arm, adding the "
          "importer path beside the sibling's own: %r" % (match_result,),
          match_result["entries"] == ["npm test -- ph.test.ts a.test.ts"])

    # --- dg-empty (tests.add repro): an ALL listing that ran, exited 0 and --
    # named no suite turns the WHOLE derivation wide with basis derived-empty
    # and a printed reason, before any other arm runs - red at HEAD, where
    # `derive()`'s own docstring calls this basis unreachable and no branch
    # tests `facts["fullListing"]` at all.
    empty_manifest = _importers_manifest()
    empty_facts = {"versionAnswer": "v20",
                  "listing": {"exit": 0, "paths": []},
                  "fullListing": {"exit": 0, "paths": []}}
    empty_result = M.derive(empty_manifest, empty_manifest["phases"][0],
                            empty_facts)
    check("dg-empty an ALL listing that ran, exited 0 and named no suite "
          "widens with basis derived-empty and a printed reason (mutation: "
          "let it narrow instead -> red): %r" % (empty_result,),
          empty_result["narrowed"] is False
          and empty_result["basis"] == "derived-empty"
          and empty_result["entries"] == ["unit", "lint"]
          and any("derived-empty" in l for l in empty_result["lines"]))

    # --- dg-changed: changedSince adds only suite paths, drops non-suite -----
    changed_manifest = _manifest(
        meta={"buildCommands": build, "phaseGate": {"mode": "shadow"}},
        phase=_phase(tasks=[_sibling(["npm test -- ph.test.ts"])]))
    changed_facts = {"changedSince": ["src/other.test.ts", "src/plain.ts"]}
    changed_result = M.derive(changed_manifest, changed_manifest["phases"][0],
                              changed_facts)
    check("dg-changed a changedSince path that IS a suite file is added, one "
          "that is NOT is dropped (mutation: drop the is_suite_path filter -> "
          "red): %r" % (changed_result["entries"],),
          changed_result["entries"]
          == ["npm test -- ph.test.ts src/other.test.ts"])

    # --- dg-lastfailed: lastFailedSuites paths are added and DEDUPED ---------
    # against a path another arm already added.
    lastfailed_manifest = _manifest(
        meta={"buildCommands": build, "phaseGate": {"mode": "shadow"}},
        phase=_phase(tasks=[_sibling(["npm test -- ph.test.ts"])]))
    lastfailed_facts = {"changedSince": ["src/dup.test.ts"],
                       "lastFailedSuites": ["src/dup.test.ts", "src/new.test.ts"]}
    lastfailed_result = M.derive(lastfailed_manifest,
                                 lastfailed_manifest["phases"][0],
                                 lastfailed_facts)
    check("dg-lastfailed lastFailedSuites paths are added, deduped against an "
          "already-added changedSince path (mutation: drop the dedupe check "
          "-> red, `src/dup.test.ts` appearing twice): %r"
          % (lastfailed_result["entries"],),
          lastfailed_result["entries"]
          == ["npm test -- ph.test.ts src/dup.test.ts src/new.test.ts"])

    # --- dg-red: the newest FAILED phase-scope row by ts, never a green ------
    # row, another phase or another scope.
    row_failed_old = {"scope": "phase", "phaseId": "P1", "status": "failed",
                      "ts": "2026-01-01T00:00:00Z", "steps": []}
    row_failed_new = {"scope": "phase", "phaseId": "P1", "status": "failed",
                      "ts": "2026-01-02T00:00:00Z", "steps": []}
    row_green_newest = {"scope": "phase", "phaseId": "P1", "status": "passed",
                        "ts": "2026-01-03T00:00:00Z", "steps": []}
    row_other_phase = {"scope": "phase", "phaseId": "P2", "status": "failed",
                       "ts": "2026-01-04T00:00:00Z", "steps": []}
    row_task_scope = {"scope": "task", "taskId": "P1.1", "status": "failed",
                      "ts": "2026-01-05T00:00:00Z", "steps": []}
    rows = [row_failed_old, row_failed_new, row_green_newest, row_other_phase,
           row_task_scope]
    check("dg-red picks the newest FAILED phase-scope row by ts, ignoring a "
          "later GREEN row and rows for another phase/scope (mutation: pick "
          "the oldest row instead -> red): %r"
          % (M.newest_red_phase_row(rows, "P1"),),
          M.newest_red_phase_row(rows, "P1") == row_failed_new)
    # A green run AFTER the only failure does not retire it: the reader returns the
    # failed row whatever came later, because the gate that consumes it only widens.
    row_only_red = {"scope": "phase", "phaseId": "P7", "status": "failed",
                    "ts": "2026-02-01T00:00:00Z", "steps": []}
    row_then_green = {"scope": "phase", "phaseId": "P7", "status": "passed",
                      "ts": "2026-02-02T00:00:00Z", "steps": []}
    check("dg-red-superseded rows [failed t1, passed t2] return the t1 row - a newer "
          "green does not retire the failure (mutation: return None when a newer "
          "green exists -> red): %r"
          % (M.newest_red_phase_row([row_only_red, row_then_green], "P7"),),
          M.newest_red_phase_row([row_only_red, row_then_green], "P7") is row_only_red
          and M.newest_red_phase_row([row_then_green, row_only_red], "P7")
          is row_only_red
          and M.newest_red_phase_row([row_then_green], "P7") is None)
    # An offset puts the LATER moment at the smaller spelling: 10:30+02:00 is
    # 08:30Z, so the Z row an hour later is newest while it sorts first as text.
    row_red_offset = {"scope": "phase", "phaseId": "P1", "status": "failed",
                      "ts": "2026-01-06T10:30:00+02:00", "steps": []}
    row_red_later = {"scope": "phase", "phaseId": "P1", "status": "failed",
                     "ts": "2026-01-06T09:30:00Z", "steps": []}
    check("dg-red-moment the newest red row is the newest MOMENT, not the "
          "greatest spelling - an offset stamp an hour earlier must not win: "
          "%r" % (M.newest_red_phase_row([row_red_later, row_red_offset],
                                         "P1"),),
          M.newest_red_phase_row([row_red_later, row_red_offset], "P1")
          is row_red_later
          and M.newest_red_phase_row([row_red_offset, row_red_later], "P1")
          is row_red_later)
    row_red_frac = {"scope": "phase", "phaseId": "P1", "status": "failed",
                    "ts": "2026-01-06T09:30:00.900Z", "steps": []}
    check("dg-red-fraction ...and a fractional second is later than the whole "
          "second it falls in, which text also orders the other way ('.' sorts "
          "before 'Z'): %r"
          % (M.newest_red_phase_row([row_red_frac, row_red_later], "P1"),),
          M.newest_red_phase_row([row_red_frac, row_red_later], "P1")
          is row_red_frac)

    # --- dg-nonerelated: the RELATED listing named NONE while the ALL --------
    # listing named SOME - the arm contributes nothing, with a printed reason
    # rather than a silent fallthrough (`_importers_arm`'s final `return [],
    # False, None` used to answer this with no reason at all).
    nonerelated_manifest = _importers_manifest()
    nonerelated_facts = {"versionAnswer": "v20",
                        "listing": {"exit": 0, "paths": []},
                        "fullListing": {"exit": 0,
                                       "paths": ["a.test.ts", "b.test.ts"]}}
    nonerelated_result = M.derive(nonerelated_manifest,
                                  nonerelated_manifest["phases"][0],
                                  nonerelated_facts)
    check("dg-nonerelated a related listing naming no suite while the full "
          "listing named some prints its own reason, contributing nothing "
          "(mutation: fall through with no reason -> red): %r"
          % (nonerelated_result["lines"],),
          any("named no suite while the full listing named" in l
              for l in nonerelated_result["lines"])
          and nonerelated_result["entries"] == ["npm test -- ph.test.ts"])

    # --- dg-vfail: a version command that FAILED is its own printed reason, --
    # never folded into "this machine answers None" (a mismatch reading).
    vfail_manifest = _importers_manifest()
    vfail_facts = {"versionCheckFailed": True,
                  "listing": {"exit": 0, "paths": ["a.test.ts"]},
                  "fullListing": {"exit": 0,
                                 "paths": ["a.test.ts", "b.test.ts"]}}
    vfail_result = M.derive(vfail_manifest, vfail_manifest["phases"][0],
                            vfail_facts)
    check("dg-vfail a version command that failed skips the importers arm "
          "with its OWN reason, never 'this machine answers None' (mutation: "
          "treat it as a mismatch -> red): %r" % (vfail_result["lines"],),
          any(l == "importers: skipped - the version command failed"
              for l in vfail_result["lines"])
          and not any("answers None" in l for l in vfail_result["lines"]))

    # --- dg-spelling (tests.add repro): no sibling path-scoped gate, but a --
    # declared meta.phaseGate.derived.spelling narrows onto IT instead, with
    # {paths} filled by the resolved test paths and the source named.
    spelling_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling": "pytest {paths}"}}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["lint"]})]))
    spelling_facts = {"changedSince": ["tests/test_new.py"]}
    spelling_result = M.derive(spelling_manifest,
                               spelling_manifest["phases"][0], spelling_facts)
    check("dg-spelling no path-scoped sibling but a declared spelling narrows "
          "onto it, {paths} filled with the resolved test paths, and the "
          "source is named (mutation: drop the spelling fallback -> red): %r"
          % (spelling_result,),
          spelling_result["narrowed"] is True
          and spelling_result["entries"] == ["pytest tests/test_new.py"]
          and spelling_result["shapeSource"] == "meta.phaseGate.derived.spelling")

    # --- dg-spelling-empty (tests.add repro): a declared spelling, no -------
    # sibling, and NO arm naming a test path - the wide gate runs, with the
    # reason printed and basis derived-empty (the most accurate EXISTING
    # word: it already means "this run computed nothing to narrow to", and a
    # spelling with nothing to substitute is exactly that, one shape source
    # over).
    spelling_empty_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling": "pytest {paths}"}}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["lint"]})]))
    spelling_empty_result = M.derive(spelling_empty_manifest,
                                     spelling_empty_manifest["phases"][0], {})
    check("dg-spelling-empty a spelling-sourced shape with NO arm naming a "
          "test path widens to the wide gate, the reason printed and basis "
          "derived-empty, never an entry with nothing substituted "
          "(mutation: drop the guard -> red, `pytest ` with an empty "
          "substitution): %r" % (spelling_empty_result,),
          spelling_empty_result["narrowed"] is False
          and spelling_empty_result["basis"] == "derived-empty"
          and spelling_empty_result["entries"] == ["unit", "lint"]
          and any("nothing to substitute" in l
                 for l in spelling_empty_result["lines"])
          and not any("pytest" in e for e in spelling_empty_result["entries"]))

    # --- dg-spelling-empty-allow: the SAME phase, but ONE tests.add path ----
    # exists - the spelling-sourced shape narrows onto it as usual.
    spelling_onepath_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling": "pytest {paths}"}}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["lint"]})]))
    spelling_onepath_facts = {"changedSince": ["tests/test_new.py"]}
    spelling_onepath_result = M.derive(spelling_onepath_manifest,
                                       spelling_onepath_manifest["phases"][0],
                                       spelling_onepath_facts)
    check("dg-spelling-empty-allow the same phase, but ONE arm-named path, "
          "narrows onto the spelling as usual: %r"
          % (spelling_onepath_result,),
          spelling_onepath_result["narrowed"] is True
          and spelling_onepath_result["entries"] == ["pytest tests/test_new.py"]
          and spelling_onepath_result["shapeSource"]
          == "meta.phaseGate.derived.spelling")

    # --- dg-neither: no sibling AND no usable spelling - phase-no-spelling, --
    # UNCHANGED from before the spelling fallback existed.
    neither_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"listing": {},
                                     "verifiedOn": {"command": "node -v",
                                                   "answer": "v20"}}}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["lint"]})]))
    neither_result = M.derive(neither_manifest, neither_manifest["phases"][0], {})
    check("dg-neither no sibling and no usable spelling - phase-no-spelling, "
          "unchanged: %r" % (neither_result,),
          neither_result["basis"] == "phase-no-spelling"
          and neither_result["narrowed"] is False
          and neither_result["shapeSource"] is None)

    # --- dg-both: a sibling AND a declared spelling both exist - the SPELLING -
    # wins (it is the recorded record of how the gate narrows).
    both_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling": "pytest {paths}"}}},
        phase=_phase(tasks=[_sibling(["npm test -- ph.test.ts"])]))
    both_result = M.derive(both_manifest, both_manifest["phases"][0], {})
    check("dg-both a sibling's own path-scoped gate AND a declared spelling "
          "both exist - the spelling wins (mutation: prefer the sibling over "
          "the spelling -> red): %r" % (both_result,),
          both_result["shapeSource"] == M.SPELLING_SOURCE
          and both_result["entries"] == ["pytest ph.test.ts"]
          and "npm" not in " ".join(both_result["entries"]))

    # --- dg-both-nopaths: the spelling has no {paths}, so the sibling is read -
    # and the reason for skipping the spelling is still printed.
    bn_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling": "pytest tests/"}}},
        phase=_phase(tasks=[_sibling(["npm test -- ph.test.ts"])]))
    bn_result = M.derive(bn_manifest, bn_manifest["phases"][0], {})
    check("dg-both-nopaths an unusable spelling falls through to the sibling, "
          "with the reason printed: %r" % (bn_result,),
          bn_result["shapeSource"] == "P1.1"
          and bn_result["entries"] == ["npm test -- ph.test.ts"]
          and any("carries no {paths} placeholder" in l
                  for l in bn_result["lines"]))

    # --- dg-recorded: the RECORDED spelling wins over a sibling's entry, and -
    # only its {paths} slot is substituted. The sibling's gate is spelled with
    # another runner, so a re-point of it would hand the task a gate that is
    # not the recorded one.
    rec_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling":
                                      "python3 tools/sweep-selftests.py {paths}"}}},
        phase=_phase(tasks=[_task(
            "P1.1", files=["tools/affected.py"],
            tests={"gate": ["python3 tests/test__affected_tests.py"],
                   "gateBasis": "tests.add"})]))
    rec_result = M.derive(rec_manifest, rec_manifest["phases"][0], {})
    check("with a recorded spelling and a sibling path-scoped entry, a task "
          "touching tools/affected.py derives 'python3 tools/sweep-selftests.py "
          "<its suites>', the runner path untouched: %r" % (rec_result,),
          rec_result["narrowed"] is True
          and rec_result["shapeSource"] == M.SPELLING_SOURCE
          and rec_result["entries"] == [
              "python3 tools/sweep-selftests.py "
              "tests/test__affected_tests.py"])

    # --- dg-spelling-nopaths: a spelling with no {paths} placeholder is -------
    # ignored, with a printed reason.
    nopaths_manifest = _manifest(
        meta={"buildCommands": build,
             "phaseGate": {"mode": "shadow",
                          "derived": {"spelling": "pytest tests/"}}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["lint"]})]))
    nopaths_result = M.derive(nopaths_manifest, nopaths_manifest["phases"][0], {})
    check("dg-spelling-nopaths a spelling with no {paths} placeholder is "
          "ignored, with a printed reason, and the basis stays "
          "phase-no-spelling: %r" % (nopaths_result,),
          nopaths_result["basis"] == "phase-no-spelling"
          and nopaths_result["shapeSource"] is None
          and any("carries no {paths} placeholder" in l
                 for l in nopaths_result["lines"]))

    # --- no path-scoped sibling at all -----------------------------------------
    no_spelling = _manifest(
        meta={"buildCommands": build, "phaseGate": {"mode": "shadow"}},
        phase=_phase(tasks=[_task("P1.1", tests={"gate": ["lint"]})]))
    no_spelling_result = M.derive(no_spelling, no_spelling["phases"][0], {})
    check("dg6 no sibling task declares a path-scoped gate entry - always "
          "plus the default's non-always part, basis phase-no-spelling: %r"
          % (no_spelling_result,),
          no_spelling_result["basis"] == "phase-no-spelling"
          and no_spelling_result["entries"] == ["unit", "lint"]
          and no_spelling_result["narrowed"] is False)


def _version_trust_cases(check):
    import _affected_tests as at

    derived = {"listing": {"all": "ls", "related": "rel {paths}"},
               "verifiedOn": {"command": "v", "answer": "1.0"}}
    meta = {"phaseGate": {"derived": derived}}
    listing = {"exit": 0, "paths": ["a.test.ts"]}
    full = {"exit": 0, "paths": ["a.test.ts", "b.test.ts"]}

    def both(facts):
        facts = dict(facts, listing=listing, fullListing=full)
        return (M._importers_arm(meta, facts)[2], at._untrusted(meta, facts))

    trusted = both({"versionAnswer": "1.0"})
    other = both({"versionAnswer": "2.0"})
    failed = both({"versionCheckFailed": True})
    # The mutation: a helper that distrusts everything flips BOTH callers,
    # which only holds if neither keeps a private copy of the checks. The
    # trusted fixture is the other direction: a helper that always distrusts
    # fails the first clause, one that never does fails the second.
    real = M.version_distrust
    M.version_distrust = lambda _d, _f: ("failed", None, None)
    try:
        mutated = both({"versionAnswer": "1.0"})
    finally:
        M.version_distrust = real
    check("the version-trust verdict _affected_tests uses and the one "
          "_importers_arm uses are the same function's answer (a mutation of "
          "the helper changes both): trusted %r, other %r, failed %r, "
          "mutated %r" % (trusted, other, failed, mutated),
          trusted[1] is None and trusted[0] != failed[0]
          and other[0] is not None and other[1] is not None
          and "1.0" in other[0] and "2.0" in other[0]
          and "1.0" in other[1] and "2.0" in other[1]
          and failed[0] is not None and failed[1] == "the version command failed"
          and mutated[0] == failed[0] and mutated[1] == failed[1])
    ran = M.version_facts(derived, lambda c: {"exit": 0, "output": " 1.0\n"})
    bad = M.version_facts(derived, lambda c: {"exit": 1, "output": "x"})
    none = M.version_facts({}, lambda c: 1 / 0)
    check("vt3 version_facts: an answer, a failure as its own fact, and no "
          "command run when none is recorded: %r %r %r" % (ran, bad, none),
          ran == {"versionAnswer": "1.0"}
          and bad == {"versionCheckFailed": True} and none == {})
    check("vt4 listing_command quotes each path and listing_fact strips "
          "blank lines",
          M.listing_command("t {paths}", ["a b", "c"]) == "t 'a b' c"
          and M.listing_fact({"exit": 0, "output": " x \n\n y\n"})
          == {"exit": 0, "paths": ["x", "y"]})


# --- one resolver for the shape ----------------------------------------------------
# `resolve_shape` is the one place that decides where a path-scoped shape comes
# from and in which order. `path_scoped_sibling` is one of its two sources, so a
# caller outside this module reaching for it takes the sibling source on its own
# and skips the recorded spelling that outranks it.
SHAPE_SOURCES = ("path_scoped_sibling", "_path_scoped_sibling")


def shape_source_uses(source):
    """Line numbers in `source` where a shape source is named: a call or
    attribute read, an import, a bare name, or a string that would be handed to
    `getattr`. Read off the AST, so a comment or docstring that merely mentions
    the name is not a use."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name) and node.id in SHAPE_SOURCES:
            lines.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr in SHAPE_SOURCES:
            lines.append(node.lineno)
        elif (isinstance(node, (ast.Import, ast.ImportFrom))
              and any(a.name in SHAPE_SOURCES for a in node.names)):
            # `alias` carries no line number before 3.10; its statement does.
            lines.append(node.lineno)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and node.value in SHAPE_SOURCES):
            lines.append(node.lineno)
    return sorted(set(lines))


def shape_source_users(roots, own):
    """`(scanned, [(path, lines)])` -- every `.py` under `roots`, `own` (the
    module that owns the resolver) excluded, and the ones that name a shape
    source. `scanned` is returned so a walk that found nothing to read is not
    mistaken for a clean tree."""
    scanned, users = [], []
    for root in roots:
        for here, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if not name.endswith(".py") or name == own:
                    continue
                path = os.path.join(here, name)
                with open(path, encoding="utf-8") as fh:
                    found = shape_source_uses(fh.read())
                scanned.append(path)
                if found:
                    users.append((path, found))
    return scanned, users


def _one_resolver_cases(check):
    check("os1 a call to the sibling source from outside the resolver is "
          "named, by its line",
          shape_source_uses("import _gate_derive\n"
                            "shape, owner = _gate_derive.path_scoped_sibling("
                            "phase, build)\n") == [2]
          and shape_source_uses("_path_scoped_sibling = 1\n"
                                "_path_scoped_sibling(p, b)\n") == [1, 2]
          and shape_source_uses("from _gate_derive import "
                                "path_scoped_sibling\n") == [1]
          and shape_source_uses("getattr(M, 'path_scoped_sibling')\n") == [1])
    # ALLOW CASES, the direction that fails if the lint is widened until it
    # fires on honest code: the resolver itself, and prose about the source.
    check("os2 ALLOW CASE: asking `resolve_shape`, or writing the name in a "
          "comment or a docstring, is not a use of the source",
          shape_source_uses("x = _gate_derive.resolve_shape(p, b, d)\n") == []
          and shape_source_uses("# path_scoped_sibling is read by "
                                "resolve_shape\n") == []
          and shape_source_uses('"""path_scoped_sibling in prose"""\n'
                                "pass\n") == [])
    scanned, users = shape_source_users([SCRIPTS_DIR, HOOKS_DIR],
                                        "_gate_derive.py")
    names = [os.path.basename(p) for p in scanned]
    check("os3 no caller outside _gate_derive picks a shape source on its own: "
          "every script and hook was read (the walk reached audit-task.py and "
          "derive-phase-gate.py, and did not count _gate_derive.py), and none "
          "names `path_scoped_sibling`: %r" % (users,),
          "audit-task.py" in names and "derive-phase-gate.py" in names
          and "_gate_derive.py" not in names and users == [])


# --- a repeated path reaches each slot once ----------------------------------------
# A caller's list may name one suite several times (one `tests.add` entry per
# case, each naming the same file). The fixture repeats two suites in the order
# b, a, b, a, so a fill that keeps the repeats, and one that de-duplicates by
# sorting, both differ from the wanted `b a`.
_ONCE_PATHS = ["tests/test_b.py", "tests/test_a.py", "tests/test_b.py",
               "tests/test_a.py"]
_ONCE_BA = "tests/test_b.py tests/test_a.py"


def _once_rows():
    """`[(spelling shape, what the fill wrote, what it must write)]` - every
    shape the slot model reads, each handed `_ONCE_PATHS`."""
    rec = M.SPELLING_SOURCE
    rows = []
    for template, want in (
            # `{paths}` a word of its own: one command, filled literally
            ("python3 tools/sweep-selftests.py {paths}",
             "python3 tools/sweep-selftests.py " + _ONCE_BA),
            # `{paths}` inside quoting, and glued to an option: no word of its own
            ("sh -c 'pytest {paths}'", "sh -c 'pytest " + _ONCE_BA + "'"),
            ("pytest --files={paths}", "pytest --files=" + _ONCE_BA)):
        for by_kind in (False, True):
            rows.append(("spelling %r by_kind=%s" % (template, by_kind),
                         M.point_shape([template], rec, {}, list(_ONCE_PATHS),
                                       by_kind), [want]))
    # Two `{paths}` commands of different modes, each handed only what its
    # slot takes, are rebuilt command by command: a source repeated for the
    # related-tests command and a suite repeated for pytest.
    mixed = ["src/b.ts", "tests/test_b.py", "src/a.ts", "src/b.ts",
             "tests/test_a.py", "tests/test_b.py", "src/a.ts"]
    rows.append(("spelling of two commands, rebuilt",
                 M.point_shape(["npx jest --findRelatedTests {paths} && "
                                "pytest {paths}"], rec, {}, mixed, True),
                 ["npx jest --findRelatedTests src/b.ts src/a.ts && pytest "
                  + _ONCE_BA]))
    # a sibling's own entries: one runner, a chain whose every command holds a
    # slot (one command per program), and a suite run as the program
    for entry, want in (
            ("pytest -q tests/test_o.py", "pytest -q " + _ONCE_BA),
            ("python3 tools/a.py tests/test_o.py && python3 tools/b.py "
             "tests/test_p.py",
             "python3 tools/a.py " + _ONCE_BA + " && python3 tools/b.py "
             + _ONCE_BA),
            ("python3 tests/test_o.py", "python3 " + _ONCE_BA)):
        rows.append(("sibling %r via point_shape" % entry,
                     M.point_shape([entry], "P1.1", {}, list(_ONCE_PATHS)),
                     [want]))
        rows.append(("sibling %r via repointed by_kind" % entry,
                     M.repointed([entry], {}, list(_ONCE_PATHS), by_kind=True),
                     [want]))
    return rows


def _once_cases(check):
    """Each slot is handed each path once, in the order first given, whatever
    shape the spelling takes - so the derivation never writes the entry
    `_manifest_phases.gate_entry_shape_problem` refuses as naming a suite
    more than once."""
    import _manifest_phases as P
    rows = _once_rows()
    wrong = [(label, got, want) for label, got, want in rows if got != want]
    # Only the repeat is this case's question: a suite run as its program with
    # a second suite behind it is a different shape problem the same check
    # reports, and the sibling row that spells one is here for its repeat.
    refused = [(label, e, P.gate_entry_shape_problem(e))
               for label, got, _w in rows for e in got
               if "more than once" in (P.gate_entry_shape_problem(e) or "")]
    check("gdo1 every spelling shape - a recorded template with `{paths}` a "
          "word of its own, one rebuilt command by command, one with `{paths}` "
          "inside quoting or glued to an option, and a sibling's entry of one "
          "command, of a chain, or a suite run as its program - fills its slot "
          "with each path once, in first-given order; wrong: %r; refused by "
          "the shape check: %r" % (wrong, refused),
          len(rows) == 13 and not wrong and not refused)
    # The two-runner re-point routes each path to its runner before the slot
    # fill, so a repeat must not survive that routing either, nor be named
    # twice in the note for a path no runner takes.
    root = _vitest_repo()
    try:
        got, notes = M.repointed_by_runner(
            TESTBED_SHAPE, TESTBED_BUILD,
            ["e2e/b.spec.ts", "tests/unit/b.test.ts", "e2e/b.spec.ts",
             "tests/unit/b.test.ts"], root)
        check("gdo2 the two-runner re-point hands each runner's entry each of "
              "its paths once, the shared key carried through: %r"
              % ((got, notes),),
              got == ["lint", "pnpm vitest run tests/unit/b.test.ts",
                      "pnpm playwright test e2e/b.spec.ts"])
        only = ["e2e/b.spec.ts", "e2e/b.spec.ts"]
        got, notes = M.repointed_by_runner(TESTBED_SHAPE, TESTBED_BUILD, only,
                                           root)
        dropped = [n for n in notes if "vitest" in n]
        check("gdo3 an entry dropped for want of a path is named in one note "
              "that names the repeated path once: %r" % ((got, notes),),
              got == ["lint", "pnpm playwright test e2e/b.spec.ts"]
              and len(dropped) == 1
              and dropped[0].count("e2e/b.spec.ts") == 1)
    finally:
        _harness.remove_tree(root)


def _route_cases(check):
    """`route_task_paths`: each `tests.add` path to the command that runs it,
    against a project whose sweep's `SWEEP_DIRS` are read from its source -
    and `sweep_roots` read off this repository's own sweep is exactly the
    tuple the sweep holds, so a reader and the sweep cannot drift apart."""
    import importlib.util
    from _output import REPO_ROOT
    spec = importlib.util.spec_from_file_location(
        "_sweep_for_pin", os.path.join(REPO_ROOT, "tools", "sweep-selftests.py"))
    sweep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sweep)
    real = [d.replace(os.sep, "/") for d in sweep.SWEEP_DIRS]
    check("rt1 sweep_roots read off this repository's sweep equals its "
          "SWEEP_DIRS (%r vs %r)" % (M.sweep_roots(REPO_ROOT), real),
          M.sweep_roots(REPO_ROOT) == real and real)

    root = tempfile.mkdtemp(prefix="gate-derive-route-")
    try:
        os.makedirs(os.path.join(root, "tools"))
        with open(os.path.join(root, "tools", "sweep-selftests.py"), "w") as fh:
            fh.write('SWEEP_DIRS = ("tests", "tools")\n')
        spelling = ["python3 tools/sweep-selftests.py {paths}"]
        build = {"vitest": "npx vitest run"}
        paths = ["tests/test_x.py", "tools/ui-tests/x.test.mjs",
                 "docs/style.css", "tools/gate-parity.py", "tests/test_x.py"]
        slot, extra, left = M.route_task_paths(
            spelling, M.SPELLING_SOURCE, build, paths, root)
        check("rt2 a sweep spelling takes the sweep's suites and a --selftest "
              "tool file, the .test.mjs goes to meta.buildCommands.vitest, and "
              "the stylesheet to none, with why: %r" % ((slot, extra, left),),
              slot == ["tests/test_x.py", "tools/gate-parity.py"]
              and extra == ["npx vitest run tools/ui-tests/x.test.mjs"]
              and [p for p, _w in left] == ["docs/style.css"]
              and "no runner of this plan runs" in left[0][1])
        slot_n, extra_n, left_n = M.route_task_paths(
            spelling, M.SPELLING_SOURCE, {}, paths, root)
        check("rt3 ...with no vitest key the .test.mjs is left out, said, "
              "and never handed to the sweep: %r" % ((slot_n, extra_n, left_n),),
              slot_n == ["tests/test_x.py", "tools/gate-parity.py"]
              and extra_n == []
              and [p for p, _w in left_n] == ["tools/ui-tests/x.test.mjs",
                                               "docs/style.css"]
              and "no vitest key" in left_n[0][1])
        bare = tempfile.mkdtemp(prefix="gate-derive-route-nosweep-")
        try:
            slot_b, extra_b, left_b = M.route_task_paths(
                spelling, M.SPELLING_SOURCE, build, paths, bare)
        finally:
            _harness.remove_tree(bare)
        check("rt4 a project with no sweep to read keeps every suite and "
              "source in the slot, as before, and still leaves the "
              "stylesheet out: %r" % ((slot_b, extra_b, left_b),),
              slot_b == ["tests/test_x.py", "tools/ui-tests/x.test.mjs",
                         "tools/gate-parity.py"]
              and extra_b == [] and [p for p, _w in left_b] == ["docs/style.css"])
    finally:
        _harness.remove_tree(root)


def _ci_hint_cases(check):
    """(ci) The CI `run:` steps a derived gate does not contain are named by
    `ci_step_hints`; the shapes of a workflow it reads are pinned one by one."""
    workflow = (
        "jobs:\n"
        "  lint:\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - name: install\n"
        "        run: npm ci\n"
        "      - run: npm run deps:check\n"
        "      - name: many\n"
        "        run: |\n"
        "          npm run lint\n"
        "          python3 tools/a.py \\\n"
        "            --strict\n"
        "          # a comment\n"
        "          echo done\n"
        "      - run: >-\n"
        "          npm run folded\n"
        "          --flag\n"
        "      - run: ${{ steps.ask.outputs.verified }}\n"
        "      - run: \"npm run quoted\"\n"
        "      - run: npm test && npm run chained\n"
        "  other:\n"
        "    steps:\n"
        "      - run: npm run deps:check\n"
        "      - run: npm run last\n")
    got = M.workflow_run_commands(workflow)
    check("ci1 every run: shape is read in file order (inline, block, "
          "continuation joined, folded, quoted, chain split; an expression "
          "alone is skipped): %r" % (got,),
          got == ["npm ci", "npm run deps:check", "npm run lint",
                  "python3 tools/a.py --strict", "echo done",
                  "npm run folded --flag", "npm run quoted", "npm test",
                  "npm run chained", "npm run deps:check", "npm run last"])
    lines = M.ci_step_hints({".github/workflows/ci.yml": workflow},
                            ["lint", "unit"],
                            {"lint": "npm run lint && npm test",
                             "unit": "python3 tools/a.py --strict"})
    named = [line.split("`")[1] for line in lines if "`" in line]
    check("ci2 a step no gate command contains is named once, setup steps "
          "and covered steps are not: %r" % (lines,),
          named == ["npm run deps:check", "npm run folded --flag",
                    "npm run quoted", "npm run chained", "npm run last"]
          and all(line.startswith("hint:") for line in lines)
          and "ci.yml" in lines[0])
    twin = M.ci_step_hints({"w.yml": "steps:\n  - run: npm run deps:check\n"},
                           ["npm run deps:check:fast"], {})
    check("ci3 (twin) a gate command that only STARTS with the step's words "
          "does not cover it: %r" % (twin,), len(twin) == 1)
    wrapped = M.ci_step_hints({"w.yml": "steps:\n  - run: cd app && npm run deps:check\n"},
                              ["npm run deps:check"], {})
    check("ci4 (twin) a step that wraps the gate's command in a cd is "
          "covered, and an empty gate or no workflow says nothing: %r"
          % ((wrapped, M.ci_step_hints({}, ["x"], {})),),
          wrapped == [] and M.ci_step_hints({}, ["x"], {}) == [])
    many = "steps:\n" + "".join("  - run: npm run s%d\n" % n
                                for n in range(M.CI_HINT_LIMIT + 3))
    cut = M.ci_step_hints({"w.yml": many}, [], {})
    check("ci5 the list is cut at the limit and says how many were left "
          "out: %r" % (cut[-1],),
          len(cut) == M.CI_HINT_LIMIT + 1 and "3 more" in cut[-1])
    unread = M.ci_step_hints({}, [], {}, not_read=[".gitlab-ci.yml"],
                             unreadable=[".github/workflows/x.yml"])
    check("ci6 a CI file that exists and is not parsed is named, so a quiet "
          "run is not read as 'nothing more runs': %r" % (unread,),
          len(unread) == 2 and ".gitlab-ci.yml" in unread[0]
          and "x.yml" in unread[1])


def _selftest():
    def body(check):
        _cases(check)
        _route_cases(check)
        _once_cases(check)
        _one_resolver_cases(check)
        _version_trust_cases(check)
        _ci_hint_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__gate_derive.py --selftest\n")
    raise SystemExit(2)
