#!/usr/bin/env python3
"""
Which command runs the suites a task adds, derived from the commands the plan
already spells.

A module of its own, below the entry points: `audit-lookup.py` composes the
writer's prompt from these answers, and an entry point cannot import another
one, so a second reader of the same question could only have copied them.

Nothing here runs a command: the answers come from the plan and the strings
handed in. A command that cannot be derived word for word is not guessed at -
`own_suite_command` answers None, and `suite_coverage` names the suite with the
reason.
"""
import ast
import os
import re
import shlex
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

import _manifest_io as _mio  # noqa: E402  (iter_tasks: every task's own gate)
import _manifest_phases as _phases  # noqa: E402  (the one reading of a command's words)
import _evidence_io as _evio  # noqa: E402  (resolved_commands: `meta.nodePreamble`)
import _filed_returns as _fr  # noqa: E402  (names_path: whether a command names a file)
import _runner_collects as _collects  # noqa: E402  (which language a runner reads)
import _config_rules  # noqa: E402  (phase_gate_only_split: which steps the writer may run)


# --- one command, read word by word ----------------------------------------------
def _runner_at(values):
    """`(runner, at)` for one simple command's word values, or None: `runner`
    is `("script", path)` or `("module", name)` for an interpreter's program,
    `("program", word)` for a command no interpreter starts, and `at` the
    index of the first word after it.

    `_manifest_phases`' reading of an interpreter's words: options come first,
    `-m` runs a module, which is no path, and the first path after them is the
    program. An option is read as one before its path is, so `--x=a/b.py`
    ahead of the program is not taken for it. A word before the program that
    is neither (`python3 -W ignore x.py`) leaves the program unknown."""
    if not values:
        return None
    if not _phases._is_script_runner(values[0]):
        return ("program", values[0]), 1
    at = 1
    while at < len(values):
        word = values[at]
        if word == "-m" and at + 1 < len(values):
            return ("module", values[at + 1]), at + 2
        if not word.startswith("-"):
            path = _phases.shell_word_path(word)
            return (("script", path), at + 1) if path is not None else None
        at += 1
    return None


def _option_values(values, at):
    """The indexes, from `at` on, of the words that may be an option's value: a
    word not starting with `-` directly after an option written without `=`
    (`-c pytest.ini`, `--config vitest.config.ts`, `--ignore tests/old.py`).
    Which options take a value is the runner's reading, so every such word is
    read as one; only `_OUTPUT_ONLY_OPTION`s are known to take none, and
    nothing after `--` is an option's."""
    found = set()
    for i in range(at, len(values) - 1):
        word = values[i]
        if word == "--":
            break
        if (word.startswith("-") and "=" not in word
                and not _OUTPUT_ONLY_OPTION.match(word)
                and not values[i + 1].startswith("-")):
            found.add(i + 1)
    return found


def _slots(values, at):
    """The indexes, from `at` on, of the words that hand the runner a path. An
    option is the runner's own word and stays whole even when it carries a
    path (`--only=tests/a.py`), and so does a word that may be its value
    (`_option_values`): which paths a flag selects is the runner's reading,
    not this one's, and a cut or a rewrite that moved or dropped such a word
    would hand the option the next word instead."""
    values_of = _option_values(values, at)
    return [i for i in range(at, len(values))
            if i not in values_of and not values[i].startswith("-")
            and _phases.shell_word_path(values[i]) is not None]


def _simple_command(command):
    """`(words, values, runner, at)` for a command that is one simple command
    whose every word `shell_words` reads as `gate_entry_commands` does, else
    None - the only shape a derived command can be written from word for word.
    A redirection or an attached operator is a word one reading keeps and the
    other drops, and such a command is not rewritten at all."""
    commands = _phases.gate_entry_commands(command)
    if len(commands) != 1 or not commands[0]:
        return None
    words = _phases.shell_words(command)
    if [value for _raw, value in words] != commands[0]:
        return None
    read = _runner_at(commands[0])
    if read is None:
        return None
    return words, commands[0], read[0], read[1]


def _rewritten(command, words, drop, insert):
    """`command`'s own text with the words at the indexes of `drop` taken out
    and `insert` (shell words) put where the first of them stood, or after the
    last word when `drop` is empty.

    THE ONE DERIVATION of a command from a gate step, shared by the cut and by
    the command handed suites: every byte outside the dropped words is the
    step's own, so `$ROOT/x.py` and `~/x.py` stay words the shell expands, and
    a word re-quoted from its value would have made them literals."""
    pieces, cursor, placed = [], 0, False
    for i, (raw, _value) in enumerate(words):
        start = command.index(raw, cursor)
        gap, cursor = command[cursor:start], start + len(raw)
        if i not in drop:
            pieces.append(gap + raw)
        elif insert and not placed:
            pieces.append(gap + " ".join(insert))
            placed = True
    if insert and not placed:
        pieces.append(" " + " ".join(insert))
    return "".join(pieces) + command[cursor:]


def own_suite_command(command, added):
    """`command` cut down to the suites of `added` (`tests.add` files) it names,
    or None when it names none of them or cannot be rewritten word for word
    (`_simple_command`).

    A slow gate step left to the phase gate still runs the task's own tests,
    and a writer told to run nothing verifies nothing it wrote. The cut keeps
    the step's own runner and flags and drops every path it hands the runner
    that is not one of `added` (`_slots`): the program an interpreter runs is
    the runner, not a suite (`python3 tools/sweep-selftests.py tests/a.py`
    keeps the script), an interpreter running a module (`python3 -m pytest`)
    runs no script, so its first path is a suite like the rest, and a command
    no interpreter starts keeps its first word. A compound command (`a && b`)
    is not cut: which half a path belongs to is a guess the writer would pay
    for. A word that may be an option's value (`_option_values`) is never a
    suite here: it stays where it is, and a command whose added suites stand
    only there is not cut (`_suite_in_slot`), so that cut is None too."""
    if not added or not any(_fr.names_path(command, f) for f in added):
        return None
    simple = _simple_command(command)
    if simple is None:
        return None
    words, values, _runner, at = simple
    drop = [i for i in _slots(values, at)
            if _phases.shell_word_path(values[i]) not in added]
    if drop and not _suite_in_slot(values, at, added):
        return None
    return _rewritten(command, words, drop, [])


def _suite_in_slot(values, at, added):
    """Whether a suite of `added` stands where the runner is handed a path
    (`_slots`), not only where an option's value may (`-x tests/a.py`). A cut
    keeping only such a word could leave a command running none of the
    task's suites, so it is not made: the command runs uncut, which
    over-runs and corrupts nothing."""
    return any(_phases.shell_word_path(values[i]) in added
               for i in _slots(values, at))


# What a command derived for suites no declared command names says beside itself.
GIVEN_SUITES_NOTE = "the tests this task adds, given to a declared command's runner"


def _suite_runner(words):
    """`(runner, at, suites)` for one simple command that runs suites through an
    interpreter, else None: `runner` is `("script", path)` or `("module",
    name)`, `at` the index of the first word after it, `suites` the paths the
    command hands it.

    The runner is `_runner_at`'s and the paths are `_slots`'. Such a command
    is a suite runner only when every path it hands over is a suite - one
    handed a plan or an output directory is a tool, not a runner - and when
    the program it runs is not itself a suite, since a suite run as a program
    takes the paths behind it as its own arguments."""
    if not words or not _phases._is_script_runner(words[0]):
        return None
    read = _runner_at(words)
    if read is None:
        return None
    runner, at = read
    if runner[0] == "script" and _phases.is_suite_path(runner[1]):
        return None
    paths = [_phases.shell_word_path(words[i]) for i in _slots(words, at)]
    if not all(_phases.is_suite_path(p) for p in paths):
        return None
    return runner, at, paths


# --- the suites a plan's commands run -------------------------------------------
# The slot a recorded runner spelling (`meta.phaseGate.derived.spelling`) is
# filled at. The spelling names no kind of suite of its own, so the kinds a
# runner spelled with it takes are the ones its collection rule reads
# (`_collected_kinds`), never every kind.
_PATHS_SLOT = "{paths}"


def _plan_commands(manifest):
    """Every command the plan spells, in document order: each
    `meta.buildCommands` value, the recorded runner spelling when it carries
    its `{paths}` slot (the only spelling the derivation uses,
    `_gate_derive.resolve_shape`), then each literal entry of `meta.fullGate`,
    of a phase's `testGate` and of a task's `tests.gate` - an entry naming a
    `buildCommands` key is already its value."""
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    build = meta.get("buildCommands") if isinstance(meta.get("buildCommands"), dict) else {}
    spelled = [v for v in build.values() if isinstance(v, str)]
    gate = meta.get("phaseGate") if isinstance(meta.get("phaseGate"), dict) else {}
    derived = gate.get("derived") if isinstance(gate.get("derived"), dict) else {}
    spelling = derived.get("spelling")
    if isinstance(spelling, str) and spelling.strip() and _PATHS_SLOT in spelling:
        spelled.append(spelling.strip())
    lists = [meta.get("fullGate")]
    lists += [p.get("testGate") for p in manifest.get("phases") or []
              if isinstance(p, dict)]
    lists += [(t.get("tests") or {}).get("gate") for _p, t in _mio.iter_tasks(manifest)
              if isinstance(t.get("tests") or {}, dict)]
    for entries in lists:
        spelled += [e for e in (entries if isinstance(entries, list) else [])
                    if isinstance(e, str) and e not in build]
    return spelled


def _suite_kind(path):
    """The extension a suite's basename ends in (`.py` for `test_a.py`, `.js`
    for `ui.test.js`), or "" for none: the kind of suite a runner is handed."""
    base = str(path).replace("\\", "/").rsplit("/", 1)[-1]
    return base[base.rindex("."):] if "." in base else ""


def _collected_kinds(runner):
    """The `_suite_kind`s the collection rule of `runner` (`_suite_runner`'s
    first answer) reads, from `_runner_collects.LANGUAGE_RUNNERS`: the project's
    sweep script and `pytest` read `.py`, `vitest` and `jest` the JavaScript and
    TypeScript extensions. A runner that table does not name has no kind, which
    is the answer "not known" - a spelling taking `{paths}` says a runner takes
    suite paths, and says nothing about which suites."""
    name = runner[1].replace("\\", "/").rsplit("/", 1)[-1]
    if runner[0] == "script":
        name = ("sweep" if name == _collects.SWEEP_SCRIPT.rsplit("/", 1)[-1]
                else name.rsplit(".", 1)[0])
    return set("." + ext for exts, takers in _collects.LANGUAGE_RUNNERS
               if name in takers for ext in exts)


def suite_taking_runners(manifest):
    """`{runner: kinds}`: each runner (`_suite_runner`'s first answer) the plan
    spells handed at least one suite path, in any simple command of any command
    it spells, with the `_suite_kind`s of the suites it is handed there and,
    where a command hands it the recorded spelling's `{paths}` slot, the kinds
    its collection rule reads (`_collected_kinds`) - an empty set when that rule
    is not known, which makes the runner known to take suites and no kind of
    them.

    A runner is known to take suite paths only from that: a script run with no
    path (`python3 tools/measure-context.py --gate`) has the same shape as a
    whole-tree test run, and handing it a suite would be a command nobody
    wrote, so the plan's own spelling of the runner with a suite is the basis -
    and only for the kinds it is spelled with, since a runner handed `.py`
    suites says nothing about whether it runs `ui.test.js`."""
    known = {}
    for command in _plan_commands(manifest):
        for words in _phases.gate_entry_commands(command):
            read = _suite_runner(words)
            if read is None:
                continue
            if any(_PATHS_SLOT in word for word in words):
                known.setdefault(read[0], set()).update(_collected_kinds(read[0]))
            for path in read[2]:
                known.setdefault(read[0], set()).add(_suite_kind(path))
    return known


def _takes_kind(kinds, suite):
    """Whether a runner spelled with `kinds` (`suite_taking_runners`) takes
    `suite`: its kind is among them."""
    return _suite_kind(suite) in kinds


# The options that change only what a run prints. Any other word after the
# runner may select cases (`-k smoke`, `--lf`, `--only=a.py`) and nothing here
# can tell which do, so a run carrying one is read as partial.
_OUTPUT_ONLY_OPTION = re.compile(r"^(?:-q+|-v+|--quiet|--verbose)$")


def _selects_cases(values, at):
    """Whether a command's words after its runner (`at` on) hold anything but
    the paths it hands over and `_OUTPUT_ONLY_OPTION`s."""
    slots = set(_slots(values, at))
    return any(i not in slots and not _OUTPUT_ONLY_OPTION.match(values[i])
               for i in range(at, len(values)))


def _runs_whole_tree(command, known, suite):
    """Whether a listed command is a whole run that runs `suite`: one simple
    command of a runner `known` takes `suite`'s kind with, handed no path and
    no option that may select cases (`_selects_cases`). A script with no path
    that the plan never spells with a suite has the same shape and runs none,
    and `-m pytest -k smoke` names no path and runs some."""
    words = _phases.gate_entry_commands(command)
    read = _suite_runner(words[0]) if len(words) == 1 else None
    return (read is not None and not read[2]
            and _takes_kind(known.get(read[0], ()), suite)
            and not _selects_cases(words[0], read[1]))


# Why a declared step was handed no suite: the clauses of a reason line.
_NOT_KNOWN = "none is a single command known to take suite paths"
_COMPOUND = "a compound command cannot be handed a suite"
_SELECTS = ("a command carrying an option other than -q or -v may select "
            "cases, so it is not handed a suite")
_UNREWRITABLE = ("a command whose words cannot be rewritten as written (a "
                 "redirection, or a quote the shell reads as several words) "
                 "is not handed a suite")


def _step_offer(raw, known):
    """`(simple, why)` for one declared step: `simple` `_simple_command`'s
    answer when the step may be handed suites of its runner's kinds, else None
    with `why` the clause saying why not."""
    commands = _phases.gate_entry_commands(raw)
    if len(commands) > 1:
        return None, _COMPOUND
    read = _suite_runner(commands[0]) if commands else None
    if read is None or read[0] not in known:
        return None, _NOT_KNOWN
    if _selects_cases(commands[0], read[1]):
        return None, _SELECTS
    simple = _simple_command(raw)
    return (simple, None) if simple is not None else (None, _UNREWRITABLE)


def _runner_label(runner):
    return runner[1] if runner[0] == "script" else "-m %s" % (runner[1],)


def _unrun_line(suite, offers, known):
    """The line naming `suite` with the reason no step was handed it."""
    if not offers:
        return "%s: no command to run it is given - the task declares no gate command" % (suite,)
    clauses = []
    for simple, why in offers:
        kinds = known[simple[2]] if simple is not None else ()
        clause = why if simple is None else (
            "the plan hands %s only %s suite paths"
            % (_runner_label(simple[2]), "/".join(sorted(kinds)) or "extensionless")
            if kinds else
            "the kind of suite %s takes is not known - the plan's spelling "
            "takes suite paths and names no kind" % (_runner_label(simple[2]),))
        if clause not in clauses:
            clauses.append(clause)
    if [c for c in clauses if c not in (_NOT_KNOWN, _COMPOUND)]:
        clauses = [c for c in clauses if c != _NOT_KNOWN] + (
            ["the rest are not known to take suite paths"]
            if _NOT_KNOWN in clauses else [])
    elif _NOT_KNOWN not in clauses:
        clauses.insert(0, _NOT_KNOWN)
    return ("%s: no command to run it is given - no declared command names it, "
            "and %s" % (suite, "; ".join(clauses)))


def suite_coverage(manifest, steps, listed, suites):
    """`(derived, unrun)` for the suites among `suites` no command in `listed`
    runs: `derived` the commands that run them, `unrun` the lines naming each
    suite left with the reason no command could be given for it.

    Only a `suites` file `_manifest_phases.is_suite_path` reads as a suite is
    asked about; a fixture or a source file the task adds is no test to run.
    `steps` is `[(name, raw)]`, every declared gate step before
    `meta.nodePreamble`. A listed command runs a suite when it names it or is
    a whole run of a runner the plan spells with that kind of suite
    (`_runs_whole_tree`). Each step that is one simple command whose runner
    the plan spells with a suite (`suite_taking_runners`), carrying no option
    that may select cases, is given every suite still unrun of the kinds the
    plan hands that runner, in place of its own path arguments
    (`_rewritten`); a compound step is never given one, since which of its
    commands a path belongs to is a guess the writer would pay for."""
    given, rest, offers, known = _coverage(manifest, steps, listed, suites)
    return ([command for command, _suites, _name in given],
            [_unrun_line(f, offers, known) for f in rest])


def _coverage(manifest, steps, listed, suites):
    """`suite_coverage`'s reading before it is worded: `(given, rest, offers,
    known)` - `given` `[(command, suites, step name)]`, one per step handed
    suites, `rest` the suites no listed command runs and no step was handed,
    `offers` `_step_offer`'s answer per step and `known` the plan's runners."""
    wanted = [f for i, f in enumerate(suites)
              if f not in suites[:i] and _phases.is_suite_path(f)]
    known = suite_taking_runners(manifest) if wanted else {}
    unrun = [f for f in wanted
             if not any(_fr.names_path(c, f) or _runs_whole_tree(c, known, f)
                        for c in listed)]
    if not unrun:
        return [], [], [], known
    offers = [_step_offer(raw, known) for _name, raw in steps]
    given, taken = [], []
    for (simple, _why), (name, raw) in zip(offers, steps):
        if simple is None:
            continue
        words, values, runner, at = simple
        mine = [f for f in unrun if f not in taken and _takes_kind(known[runner], f)]
        if mine:
            command = _rewritten(raw, words, _slots(values, at),
                                 [shlex.quote(f) for f in mine])
            given.append((_evio.resolved_commands(manifest, [command])[0][1], mine, name))
            taken += mine
    return given, [f for f in unrun if f not in taken], offers, known


# --- a suite that runs itself: its own program as its command --------------------
# A Python file that runs itself: a top-level `__main__` guard, the `if`
# comparing `__name__` with that string.
_MAIN_GUARD = re.compile(r"""^if\s+__name__\s*==\s*(['"])__main__\1\s*:[^\n]*\n""", re.M)
# An option the main block compares with the command line - `"--selftest" in
# sys.argv[1:]` - which the file then needs to run its cases at all.
_ARGV_OPTION = re.compile(r"""(['"])(--[A-Za-z0-9][\w-]*)\1\s+in\s+sys\.argv""")
# What the project's own sweep (`_runner_collects.SWEEP_SCRIPT`) hands every
# suite it runs - its `run_one` starts `[interpreter, file, "--selftest"]` - so
# a suite that sweep runs is run here the way the sweep runs it.
SWEEP_SUITE_ARGS = ("--selftest",)
# A main block handing its command line to `_harness.staged_main`, the staged
# suites' entry point: it answers `--selftest` and prints usage, exit 2, to
# anything else, so the option is the block's requirement though the block
# names it nowhere.
_STAGED_MAIN = re.compile(r"\bstaged_main\s*\(")
# The `py` launcher's own version selector (`-3`, `-3.11`, `-3.11-64`,
# `-V:3.11`), taken before Python's options; it leaves the next word the
# program.
_PY_LAUNCHER_VERSION = re.compile(r"^-(?:[0-9]+(?:\.[0-9]+)?(?:-(?:32|64))?|V:\S+)$")


def _main_block(text):
    """The text of `text`'s top-level `__main__` block - the guard's indented
    body - or None when the file has no such guard."""
    found = _MAIN_GUARD.search(text)
    if found is None:
        return None
    body = []
    for line in text[found.end():].split("\n"):
        if line.strip() and not line[:1].isspace():
            break
        body.append(line)
    return "\n".join(body)


def _gate_words(steps):
    """Every simple command of `steps` (`[(name, raw)]`, each before
    `meta.nodePreamble`), as word values."""
    return [words for _name, raw in steps
            for words in _phases.gate_entry_commands(raw) if words]


def _interpreter_prefix(words):
    """The words of one simple command that start Python - the interpreter and
    every option in front of the program it runs (`py -3`, `python3 -X utf8
    -u`) - or None when the command does not start a Python interpreter. The
    prefix stops at the first word that is not such an option, so `-m` and
    `-c`, which make the next word something other than a program, end it."""
    if not words or not _phases._is_python_runner(words[0]):
        return None
    launcher = _phases._runner_name(words[0]) == "py"
    at = 1
    while at < len(words):
        word = words[at] or ""
        if launcher and at == 1 and _PY_LAUNCHER_VERSION.match(word):
            at += 1
        elif _phases._PLAIN_INTERPRETER_FLAGS.match(word):
            at += 1
        elif word in _phases._ARGUMENT_FLAGS and at + 1 < len(words):
            at += 2
        elif word[:2] in _phases._ARGUMENT_FLAGS and len(word) > 2:
            at += 1
        else:
            break
    return list(words[:at])


def _runs_sweep(words):
    """Whether one simple command is an interpreter running the project's own
    sweep (`_runner_collects.SWEEP_SCRIPT`) as its program - the word after
    `_interpreter_prefix`, whatever options the interpreter carries."""
    prefix = _interpreter_prefix(words)
    if prefix is None or len(words) <= len(prefix):
        return False
    program = (words[len(prefix)] or "").replace("\\", "/")
    sweep = _collects.SWEEP_SCRIPT
    return program in (sweep, "./" + sweep) or program.endswith("/" + sweep)


def _sweep_runs(project, suite, gate):
    """Whether the project's own sweep runs `suite`: the gate starts it, or
    the project's sweep reads `suite` as one of its files
    (`_runner_collects.collects`, from its `SWEEP_DIRS`) - the convention a
    gate run through a wrapper (`sh tools/verify.sh`) leaves unspelled."""
    if any(_runs_sweep(w) for w in gate):
        return True
    answer = _collects.collects(suite, _collects.SWEEP, project)
    return answer["answer"] == _collects.COLLECTED


def _accepts_selftest(block):
    """Whether a main block (`_main_block`'s text) runs a `--selftest` mode:
    it compares `--selftest` with the command line, or hands the command line
    to `staged_main`, which answers that option alone."""
    options = [found.group(2) for found in _ARGV_OPTION.finditer(block)]
    return SWEEP_SUITE_ARGS[0] in options or bool(_STAGED_MAIN.search(block))


def _entry_names_selftest(task, path):
    """Whether a `tests.add` entry of `task` for `path` - its file half the
    path, or the path's basename - names the `--selftest` mode in its words."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    base = path.rsplit("/", 1)[-1]
    for entry in tests.get("add") or []:
        if not isinstance(entry, str):
            continue
        head = entry.split(":", 1)[0].strip()
        if head in (path, base) and SWEEP_SUITE_ARGS[0] in entry.split():
            return True
    return False


def is_selftest_file(task, project, path):
    """Whether `path`, a `tests.add` file of `task`, is a file whose cases are
    its own `--selftest` mode - a suite red-first and the writer may run as
    `<python> <path> --selftest` though `_manifest_phases.is_suite_path`
    reads no test in its name or directory (`tools/gate-parity.py`).

    THE SOURCE DECIDES, NOT THE DIRECTORY. A file on disk under `project` is
    one when its top-level `__main__` block accepts `--selftest`
    (`_accepts_selftest`); a file there whose block accepts no such option, or
    that has no block or cannot be read, is not one, whatever the entry says.
    A file not on disk yet - the task creates it - has no source to read, so
    the `tests.add` entry naming the `--selftest` mode decides
    (`_entry_names_selftest`).

    A FILE THE PROJECT'S OWN SWEEP DOES NOT START IS NEVER ONE. Where the
    project has a sweep (`_runner_collects.SWEEP_SCRIPT`) its roots are where
    `--selftest` files live, so a Python file the sweep definitely does not
    collect is refused under both readings. In this repository that is what
    keeps a shipped module under `plugins/audit/{hooks,scripts}/` - which
    answers no `--selftest`, its cases being a suite in `tests/` - from ever
    being run as one, even when an entry names the mode for it; its source
    naming no `--selftest` refuses it a second time. `project` None reads
    nothing and answers False. This reading is the suite command's alone: a
    path a runner printed is classified by `is_suite_path`, which has neither
    the source nor the entry to read."""
    if not project or not path.endswith(".py") or _phases.is_suite_path(path):
        return False
    swept = _collects.collects(path, _collects.SWEEP, project)
    if swept["answer"] == _collects.NOT_COLLECTED:
        return False
    full = os.path.join(project, path)
    if not os.path.exists(full):
        return _entry_names_selftest(task, path)
    try:
        with open(full, encoding="utf-8", errors="replace") as fh:
            block = _main_block(fh.read())
    except OSError:
        return False
    return block is not None and _accepts_selftest(block)


def added_suites(task, added, project=None):
    """The files of `added` (`tests.add` files, read as `_added_paths` reads
    them) that a suite command is derived for: each `is_suite_path` reads as
    a suite, and each `is_selftest_file` reads as a file run by its own
    `--selftest` mode, in `added`'s order."""
    return [f for f in added if _phases.is_suite_path(f)
            or is_selftest_file(task, project, f)]


def self_running_command(manifest, steps, project, suite, selftest=False):
    """The command that runs `suite` as its own program, or None.

    `steps` is `[(name, raw)]`, the task's gate steps before
    `meta.nodePreamble`. Only a Python file `_manifest_phases.is_suite_path`
    reads as a suite is asked about - or, with `selftest` True, one the
    caller has read with `is_selftest_file`, whose command is the
    interpreter prefix, `suite` and `--selftest`, nothing else - and only
    with a `project` to read; None reads nothing and claims nothing. Read
    from `project`, the file runs
    itself when it holds a top-level `__main__` guard (`_MAIN_GUARD`). A
    file not on disk yet - the suite the task adds - has no bytes to read, so
    it is decided from the convention instead: it runs itself when the
    project's own sweep runs it (`_sweep_runs`), since that sweep starts every
    suite as its own program. A file that is there with no such block, or
    cannot be read, or an absent one no sweep runs, is None: what it would do
    when run is not known.

    The command starts with the interpreter prefix the gate itself uses
    (`_interpreter_prefix` of the step running the sweep, else of the first
    step starting Python; `python3` when none does), then the suite, then
    the options its cases need: `SWEEP_SUITE_ARGS` when the sweep runs it or
    its main block hands its command line to `staged_main`, else each option
    the main block compares with `sys.argv`, and `meta.nodePreamble` goes in
    front. Whether the block runs CASES is not read - a `__main__` is taken
    as the file's own way of running. Whether `executor.phaseGateOnly` holds
    the command is the caller's question, not this reading's."""
    if not project or not suite.endswith(".py"):
        return None
    gate = _gate_words(steps)
    if not _phases.is_suite_path(suite):
        if not selftest:
            return None
        return _own_program(manifest, gate, suite, list(SWEEP_SUITE_ARGS))
    full = os.path.join(project, suite)
    if os.path.exists(full):
        try:
            with open(full, encoding="utf-8", errors="replace") as fh:
                block = _main_block(fh.read())
        except OSError:
            return None
        if block is None:
            return None
        swept = _sweep_runs(project, suite, gate)
    else:
        block, swept = None, _sweep_runs(project, suite, gate)
        if not swept:
            return None
    if swept or _STAGED_MAIN.search(block or ""):
        options = list(SWEEP_SUITE_ARGS)
    else:
        options = []
        for found in _ARGV_OPTION.finditer(block):
            if found.group(2) not in options:
                options.append(found.group(2))
    return _own_program(manifest, gate, suite, options)


def _own_program(manifest, gate, suite, options):
    """`suite` started as its own program with `options`, behind the
    interpreter prefix `gate` (`_gate_words`) uses - the step running the
    sweep's, else the first step starting Python's, else `python3` - with
    `meta.nodePreamble` in front."""
    prefixes = [_interpreter_prefix(w) for w in gate if _runs_sweep(w)]
    prefixes += [p for p in (_interpreter_prefix(w) for w in gate) if p]
    interpreter = prefixes[0] if prefixes else ["python3"]
    command = " ".join(shlex.quote(w) for w in interpreter + [suite] + options)
    return _evio.resolved_commands(manifest, [command])[0][1]


# --- the blocks of a staged suite a task's new cases sit in -----------------------
def _stage_labels(text):
    """The labels of the literal `STAGES` table `text` assigns at module level,
    in order; `[]` when there is none to read."""
    try:
        for node in ast.parse(text).body:
            if isinstance(node, ast.Assign) and any(
                    getattr(t, "id", None) == "STAGES" for t in node.targets):
                return [str(row[0]) for row in ast.literal_eval(node.value)]
    except (SyntaxError, ValueError, TypeError, IndexError, KeyError):
        return []
    return []


def _says_label(case, label):
    """Whether `case` names `label` as a whole word. Only a hyphenated label is
    looked for: a plain word would be found in ordinary prose."""
    return "-" in label and re.search(
        r"(?<![\w-])%s(?![\w-])" % re.escape(label), case) is not None


def named_stages(task, project, suite):
    """The blocks of staged `suite` (read from `project`) that `task`'s
    `tests.add` entries for it name, in the table's order. `[]` - run the suite
    whole - when the suite is not staged or cannot be read, or when ANY of those
    entries names no block of the table, since where its case will sit is then
    unknown."""
    if not project:
        return []
    try:
        with open(os.path.join(project, suite), encoding="utf-8",
                  errors="replace") as fh:
            text = fh.read()
    except OSError:
        return []
    if not _STAGED_MAIN.search(_main_block(text) or ""):
        return []
    labels = _stage_labels(text)
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    named = set()
    for entry in tests.get("add") or []:
        path, _sep, case = str(entry).partition(":")
        path = path.strip()
        if path != suite and not ("/" not in path and suite.endswith("/" + path)):
            continue
        hits = [label for label in labels if _says_label(case, label)]
        if not hits:
            return []
        named.update(hits)
    return [label for label in labels if label in named]


def runs_only(command, suites):
    """Whether every path `command` hands its runner is one of `suites`; False
    for a command that cannot be read word by word."""
    simple = _simple_command(command)
    if simple is None:
        return False
    _words, values, _runner, at = simple
    paths = [values[i] for i in _slots(values, at)]
    return bool(paths) and all(path in suites for path in paths)


# --- the one command that runs a task's added suites ------------------------------
def _paths_ending(command, basename):
    """The paths `command`'s words name that end in `/<basename>`, a word's
    `--flag=` head and `::case` tail left off."""
    try:
        words = shlex.split(command)
    except ValueError:
        return set()
    found = set()
    for word in words:
        for part in re.split(r"[,;]", word.split("=", 1)[-1]):
            part = part.split("::", 1)[0]
            if part.endswith("/" + basename):
                found.add(part)
    return found


def _added_paths(added, commands):
    """`added` with each bare basename read as the one path `commands` name
    ending in `/<basename>` (`_paths_ending`), and kept bare when none or
    several do - two such paths are two files it might mean."""
    out = []
    for name in added:
        if "/" not in name:
            paths = set().union(*[_paths_ending(c, name) for c in commands]) \
                if commands else set()
            name = next(iter(paths)) if len(paths) == 1 else name
        if name not in out:
            out.append(name)
    return out


# How `own_suites` reached its command: the gate command naming a `tests.add`
# file cut to the task's own suites, that command uncut because no cut is
# possible, the one command derived from a declared step, or the one suite the
# task adds run as its own program (`self_running_command`).
OWN_CUT, OWN_NAMED, OWN_GIVEN, OWN_SELF = "cut", "named", "given", "self"
SELF_SUITE_NOTE = "the suite this task adds, run as its own program"
# The reason an entry carries for a file run by its own `--selftest` mode that
# red-first's one command does not start: no gate step hands it to a runner,
# and only the one suite a task adds is started as its own program.
SELFTEST_UNRUN = ("%s: no command to run it is given - its cases are its own "
                  "--selftest mode, which no gate step runs, and red-first "
                  "starts a file as its own program only when it is the one "
                  "suite the task adds")


def _why_uncut(raw, added):
    """The clause saying why `own_suite_command` could not cut `raw`, a step
    as the plan spells it, before `meta.nodePreamble` is put in front."""
    commands = _phases.gate_entry_commands(raw)
    if len(commands) > 1:
        return ("it is a compound command, and which of its commands a path "
                "belongs to is a guess")
    if commands and commands[0] and _runner_at(commands[0]) is None:
        return "the program its interpreter runs cannot be told from its options"
    simple = _simple_command(raw)
    if simple is not None and not _suite_in_slot(simple[1], simple[3], added):
        return ("the task's suites stand only where an option's value may, and "
                "cutting the paths beside them could leave a command running "
                "none of them")
    return ("its words cannot be rewritten as written (a redirection, or a "
            "quote the shell reads as several words)")


def _frame(simple):
    """What a cut runs its suites with: its runner and every word that hands
    the runner no path - two cuts of one frame differ only in their suites."""
    _words, values, runner, at = simple
    slots = set(_slots(values, at))
    return runner, [v for i, v in enumerate(values) if i not in slots]


def _from_naming(manifest, naming, added):
    """`own_suites`' answer when steps of the gate name `added` suites:
    `naming` is `[(name, raw)]`, each step naming one, before the preamble.

    One step naming every added suite is cut to them (`own_suite_command`) or,
    when it cannot be, kept whole with a basis saying why. Otherwise ONE
    COMMAND OVER ALL OF THEM or none: the cuts are joined when they share a
    frame (`_frame`, the same runner and options), with each suite no step
    names given to that runner when the plan spells it with that kind of
    suite (`suite_taking_runners`); anything else is None with a basis naming
    every suite the red leg would leave unrun, since red-first grades one
    run, and cutting the first step alone would leave the rest silently
    unproved."""
    def resolve(command):
        return _evio.resolved_commands(manifest, [command])[0][1]

    wanted = [f for f in added if _phases.is_suite_path(f)]
    named = [f for f in added if any(_fr.names_path(r, f) for _n, r in naming)]
    rest = [f for f in wanted if f not in named]
    if len(naming) == 1 and not rest:
        raw = naming[0][1]
        cut = own_suite_command(raw, added)
        if cut is not None:
            return resolve(cut), OWN_CUT, None
        return resolve(raw), OWN_NAMED, (
            "`%s` names the task's suites but is not cut to them - %s - so it "
            "runs uncut, with every suite it names" % (resolve(raw), _why_uncut(raw, added)))
    cuts = [own_suite_command(raw, added) for _n, raw in naming]
    simples = [_simple_command(c) if c is not None else None for c in cuts]
    frames = [_frame(x) for x in simples if x is not None]
    runner = frames[0][0] if frames else None
    kinds = suite_taking_runners(manifest).get(runner, set()) if runner else set()
    # A frame carrying an option that may select cases (`-k smoke`) would
    # select among the suites joined to it too, so a suite no step names is
    # never handed to one.
    joinable = (None not in simples and all(f == frames[0] for f in frames)
                and all(_takes_kind(kinds, f) for f in rest)
                and not (rest and _selects_cases(simples[0][1], simples[0][3])))
    if joinable:
        words, values, _r, at = simples[0]
        suites = [f for f in added if f in named or f in rest]
        return resolve(_rewritten(cuts[0], words, _slots(values, at),
                                  [shlex.quote(f) for f in suites])), OWN_CUT, None
    said = ["`%s` names %s%s" % (raw, ", ".join(
        f for f in added if _fr.names_path(raw, f)),
        "" if cut is not None else " and cannot be cut (%s)" % (_why_uncut(raw, added),))
        for (_n, raw), cut in zip(naming, cuts)]
    said += ["no gate step names %s" % (f,) for f in rest]
    return None, None, (
        "no one command runs every suite the task adds (%s), and red-first "
        "grades one run, so %s would go unrun: %s"
        % (", ".join(wanted or added), ", ".join(wanted or added), "; ".join(said)))


def naming_steps(steps, task):
    """The names, among `steps` (`[(name, raw)]`, each step before
    `meta.nodePreamble`), of the steps naming a `tests.add` file of `task` - a
    bare basename read as `_added_paths` reads it. The steps `own_suites` cuts
    its command from, and `suite_plan`'s `binding`."""
    added = _added_paths(_fr.tests_add_files(task), [raw for _n, raw in steps])
    return [name for name, raw in steps
            if any(_fr.names_path(raw, f) for f in added)]


def own_suites(manifest, phase, task, project=None):
    """`(command, how, basis)` - the one command that runs the suites `task`
    adds, `how` it was reached (`OWN_CUT`, `OWN_NAMED`, `OWN_GIVEN`,
    `OWN_SELF`) and a basis when the answer needs one - or `(None, None,
    basis)` saying why there is none: `suite_plan`'s `red`, the command
    red-first runs and the one the writer's prompt takes the same string from,
    unless `_alone` cuts a staged suite to its named blocks.

    First the gate steps naming a `tests.add` file - a bare basename read as
    the one path the steps name for it (`_added_paths`) - each step read
    before `meta.nodePreamble`, which goes back in front of the answer, so a
    preamble never makes a step compound. They are cut to the task's own
    suites and, when several steps name them or a suite is named by none,
    joined into one command or refused (`_from_naming`): a gate entry naming
    every suite of the gate is a red graded over suites the task never
    touched, and a run of all of them can outlive any bound red-first sets.
    Otherwise the command `suite_coverage` derives from a declared step whose
    runner the plan spells with that kind of suite, over the same steps the
    prompt reads. No listed command is passed: a whole run covers the suite
    for the writer, but a red over it would be graded against every test HEAD
    carries.

    SEVERAL DERIVED COMMANDS ARE NO ANSWER. Suites of different kinds go to
    different runners, and red-first grades one run against one runner's
    printed count: joining them would need a shell, and would read one exit
    for runs whose counts are separate claims. So the answer is None with a
    basis naming every derived command; the prompt still lists each of them.
    Otherwise None, with `suite_coverage`'s reason line (`_unrun_line`).

    A SUITE THAT RUNS ITSELF IS ITS OWN COMMAND. When the plan gives none,
    no gate step names the suite, and the task adds exactly one suite, that
    suite started as its own program (`self_running_command`, read from
    `project`) is the answer, `how` `OWN_SELF`. That suite may be a file
    whose cases are its own `--selftest` mode (`is_selftest_file`), which no
    name or directory marks as a test, and its command is then
    `<python> <file> --selftest`. Two such suites are two programs, and
    red-first grades one run, so they stay None. `project` None reads no
    file and leaves the plan's answer as it is."""
    steps = [(s["name"], s["raw"]) for s in gate_steps(manifest, phase, task)]
    return _red(manifest, steps, task, project)[:3]


def _red(manifest, steps, task, project=None):
    """`own_suites`' answer over `steps` (`[(name, raw)]`), with the names of
    the steps its command was made from as a fourth item: the plan's own
    (`_plan_red`), else the one added suite run as its own program."""
    answer = _plan_red(manifest, steps, task)
    if answer[0] is not None or answer[3] or not project:
        return answer
    added = _added_paths(_fr.tests_add_files(task), [raw for _n, raw in steps])
    wanted = added_suites(task, added, project)
    own = (self_running_command(manifest, steps, project, wanted[0],
                                is_selftest_file(task, project, wanted[0]))
           if len(wanted) == 1 else None)
    return (own, OWN_SELF, None, []) if own else answer


def _plan_red(manifest, steps, task):
    """`_red`'s answer from the plan's commands alone - no file is read."""
    added = _added_paths(_fr.tests_add_files(task), [raw for _n, raw in steps])
    naming = [(name, raw) for name, raw in steps if name in naming_steps(steps, task)]
    if naming:
        command, how, basis = _from_naming(manifest, naming, added)
        return command, how, basis, [name for name, _raw in naming]
    given, rest, offers, known = _coverage(manifest, steps, [], added)
    if len(given) > 1:
        return None, None, (
            "the suites %s adds go to more than one runner (%s), and red-first "
            "grades one runner's run, so no one command runs them"
            % (task.get("id"), "; ".join("`%s`" % (c,) for c, _s, _n in given))), []
    if given:
        return given[0][0], OWN_GIVEN, None, [given[0][2]]
    if rest:
        return None, None, "; ".join(_unrun_line(f, offers, known) for f in rest), []
    return None, None, ("no tests.add file of %s (%s) is read as a suite, so no "
                        "command to run it could be derived"
                        % (task.get("id"), ", ".join(added))), []


# --- who runs each suite a task adds: the one plan --------------------------------
# Who runs an entry of `suite_plan`: the writer (a command it is told to run),
# the drive (red-first's run after the session), the phase gate (its only
# command is held there), or nobody (no command could be given).
WHO_WRITER, WHO_DRIVE, WHO_PHASE, WHO_NONE = "writer", "drive", "phase-gate", "none"
OWN_SUITES_NOTE = "the tests this task adds, from the gate command naming them"
LISTED_NOTE = "run by the listed gate command `%s`"


def gate_steps(manifest, phase, task, phase_gate_only=(), slow=()):
    """The task's gate steps in order, each `{"name", "raw", "command", "left",
    "held", "unheld", "mean_ms", "runs", "read"}`: `raw` the step before
    `meta.nodePreamble`, `command` after it; `left` when
    `executor.phaseGateOnly` takes it out of the task's run; `held` "slow" when its recorded
    mean outlives the foreground bound, else "phase" when
    `executor.phaseGateOnly` leaves it to the phase gate, else None; `unheld`
    when phaseGateOnly names it but the phase gate does not hold it; `read`
    whether `slow` (`[(name, mean_ms, runs)]`) carries a reading for it."""
    entries, _whose = _fr.task_gate_entries(phase, task)
    resolved = _evio.resolved_commands(manifest, entries)
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    build = meta.get("buildCommands") if isinstance(meta.get("buildCommands"), dict) else {}
    split = _config_rules.phase_gate_only_split(
        resolved, _evio.phase_gate_steps(manifest, phase), phase_gate_only)
    to_phase = set(name for name, _command, _matched in split["left"])
    unheld = set(name for name, _command, _matched in split["unheld"])
    readings = dict((r[0], (r[1], r[2])) for r in slow)
    out = []
    for name, command in resolved:
        mean_ms, runs = readings.get(name, (None, None))
        held = ("slow" if _evio.outlives_foreground(mean_ms)
                else "phase" if name in to_phase else None)
        out.append({"name": name, "raw": build.get(name, name), "command": command,
                    "held": held, "unheld": name in unheld, "left": name in to_phase, "mean_ms": mean_ms,
                    "runs": runs, "read": name in readings})
    return out


def _held_reason(step):
    if step["held"] == "slow":
        return ("its only command is left to the phase gate: `%s` outlives the "
                "foreground bound (a recorded mean of %d ms over %d runs)"
                % (step["command"], step["mean_ms"], step["runs"]))
    return ("its only command is left to the phase gate by "
            "executor.phaseGateOnly (`%s`)" % (step["command"],))


def _entry(suite, command, who, reason):
    return {"suite": suite, "command": command, "who": who, "reason": reason}


# What the driven prompt says of a command red-first runs after the session and
# the writer may not: made from a gate step held for the phase gate, or the
# suite the task adds run as its own program, which no gate step carries and
# `executor.phaseGateOnly` names (`_self_held`).
DRIVE_RUNS_LINE = ("The drive runs %s itself after your session, for the "
                   "red-first proof: it comes from a gate command left to the "
                   "phase gate, so it is not yours to run.")
DRIVE_RUNS_SELF_LINE = ("The drive runs %s itself after your session, for the "
                        "red-first proof: it is the suite this task adds run as "
                        "its own program, and executor.phaseGateOnly leaves that "
                        "command to the phase gate, so it is not yours to run.")


def drive_runs_line(plan, entry):
    """The driven prompt's sentence for `entry`, a `WHO_DRIVE` entry of
    `plan` (`suite_plan`'s answer). A drive entry's command is always
    red-first's (`_red_entries`, `_self_held`), so it is the suite run as its
    own program exactly when `plan`'s red was reached `OWN_SELF`; every
    other drive entry is a command made from a held gate step."""
    mine, how, _basis = plan["red"]
    self_run = how == OWN_SELF and entry["command"] == mine
    return (DRIVE_RUNS_SELF_LINE if self_run else DRIVE_RUNS_LINE) % (entry["command"],)


# What the driven prompt says of the gate steps the drive runs once the session
# ends, so the writer does not spend the session running them first.
DRIVE_GATE_LINE = ("After your session the drive runs %s itself, so do not run "
                   "%s here.")


def drive_gate_line(manifest, steps, listed):
    """`DRIVE_GATE_LINE` over the `steps` (`gate_steps`' answer) the drive's
    task gate runs and the prompt does not itself list in `listed`, or None
    when there is no such step. A step `executor.phaseGateOnly` leaves out and
    a review-only entry are not run by that gate, so neither is named; a step
    past the foreground bound is run by it, and is."""
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    build = meta.get("buildCommands")
    runs = []
    for step in steps:
        command = step["command"]
        if (step["left"] or command in listed or command in runs
                or _phases.review_only_entry(step["name"], build)):
            continue
        runs.append(command)
    if not runs:
        return None
    return DRIVE_GATE_LINE % (" and ".join("`%s`" % (c,) for c in runs),
                              "it" if len(runs) == 1 else "them")


def _red_entries(task, steps, wanted, red, sources, covering):
    """`(entries, rest)` when red-first has one command: `entries` a dict, by
    suite, for every suite that command names, and `rest` the suites left for
    `_suite_entries`. Who runs red-first's command decides who runs each suite
    it names, so the prompt and red-first never name two commands that
    disagree about one suite."""
    mine, how, _basis = red
    named = [f for f in wanted if _fr.names_path(mine, f)]
    rest = [f for f in wanted if f not in named]
    holder = next((s for s in steps if s["held"] and (
        s["command"] == mine or (s["held"] == "phase" and s["name"] in sources))), None)
    if holder is not None:
        who = WHO_DRIVE if _fr.owes_red_first(task) else WHO_PHASE
        return dict((f, _entry(f, mine, who, _held_reason(holder))) for f in named), rest
    run = [s for s in steps if s["held"] is None]
    if mine in [s["command"] for s in run]:
        return dict((f, _entry(f, mine, WHO_WRITER, LISTED_NOTE % (mine,)))
                    for f in named), rest
    # A step whose own cut is itself, listed, already runs its suites, and a
    # derived command beside a listed whole run would run them twice: the
    # listed command runs each suite it covers, with red-first's own command on
    # the entry's reason, and the rest are given on their own. The cut is read
    # on the raw step, before the preamble makes it compound.
    listed = [s["raw"] for s in run]
    cut_listed = any(own_suite_command(s["raw"], wanted) in listed
                     for s in run if s["name"] in sources)
    cover = dict((f, covering(f)) for f in named)
    if (cut_listed or how == OWN_GIVEN) and any(cover.values()):
        return dict((f, _entry(f, c, WHO_WRITER, "%s; red-first runs `%s`"
                               % (LISTED_NOTE % (c,), mine)))
                    for f, c in cover.items() if c), rest + [
                        f for f in named if not cover[f]]
    note = {OWN_CUT: OWN_SUITES_NOTE, OWN_SELF: SELF_SUITE_NOTE}.get(how, GIVEN_SUITES_NOTE)
    return dict((f, _entry(f, mine, WHO_WRITER, note)) for f in named), rest


def _suite_entries(manifest, steps, wanted, covering):
    """The entries, by suite, for `wanted` suites red-first's command does not
    settle: each on its own -
    a listed command running it, a command derived from a step the writer may
    run, one derived from a step left to the phase gate, or the reason none can
    be given, read against every DECLARED step."""
    entries = dict((f, _entry(f, covering(f), WHO_WRITER, LISTED_NOTE % (covering(f),)))
                   for f in wanted if covering(f))
    rest = [f for f in wanted if f not in entries]
    listed = [s["raw"] for s in steps if s["held"] is None]
    by_command = dict((s["command"], s) for s in steps if s["held"])
    by_name = dict((s["name"], s) for s in steps)
    offered = [(s["name"], s["raw"]) for s in steps if s["held"] != "phase"]
    given, rest, _offers, _known = _coverage(manifest, offered, listed, rest)
    for command, suites, _name in given:
        holder = by_command.get(command)
        for f in suites:
            entries[f] = (_entry(f, command, WHO_PHASE, _held_reason(holder)) if holder
                          else _entry(f, command, WHO_WRITER, GIVEN_SUITES_NOTE))
    declared = [(s["name"], s["raw"]) for s in steps]
    given, rest, offers, known = _coverage(manifest, declared, listed, rest)
    for command, suites, name in given:
        for f in suites:
            entries[f] = _entry(f, command, WHO_PHASE, _held_reason(by_name[name]))
    for f in rest:
        entries[f] = _entry(f, None, WHO_NONE, _unrun_line(f, offers, known))
    # A file run by its own `--selftest` mode (`is_selftest_file`) is no path
    # `_coverage` hands a runner, so it reaches here only uncovered.
    for f in wanted:
        if f not in entries:
            entries[f] = _entry(f, None, WHO_NONE, SELFTEST_UNRUN % (f,))
    return entries


def _alone(manifest, steps, task, suite, project, phase_gate_only):
    """`{"suite", "command", "basis", "stages"}` - the narrowest command that
    runs `suite` alone. A staged suite whose new cases sit in named blocks
    (`named_stages`) is its own program with one `--stage` per block, `stages`
    naming them. Otherwise `_plan_red` asked of `task` with that one file added, so a cut or a
    derived spelling is the plan's own reading and a whole-tree step is never
    it; else, read from `project`, the suite run as its own program
    (`self_running_command`) unless `executor.phaseGateOnly`
    (`phase_gate_only`) names that command, by the setting's own matcher.
    `command` None carries the plan's reason as `basis`."""
    stages = named_stages(task, project, suite)
    own = self_running_command(manifest, steps, project, suite) if stages else None
    if own:
        narrowed = own + "".join(" --stage %s" % (shlex.quote(s),) for s in stages)
        if not _config_rules.phase_gate_only_match(narrowed, phase_gate_only):
            return {"suite": suite, "command": narrowed, "basis": None,
                    "stages": stages}
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    command, _how, basis, _src = _plan_red(
        manifest, steps, dict(task, tests=dict(tests, add=[suite])))
    if command is None:
        own = self_running_command(manifest, steps, project, suite,
                                   is_selftest_file(task, project, suite))
        if own and not _config_rules.phase_gate_only_match(own, phase_gate_only):
            command = own
    return {"suite": suite, "command": command,
            "basis": None if command is not None else basis, "stages": []}


def _self_held(task, wanted, red, phase_gate_only):
    """The entries, by suite, when red-first's command is the suite run as its
    own program and `executor.phaseGateOnly` names it: the drive's run for a
    task owing red-first; for one that owes none, nothing - no step carries
    the command, so no "Do not run" sentence could stand for it, and the suite
    falls to `_suite_entries` with every other. None when the setting does not
    name the command."""
    mine, how, _basis = red
    if how != OWN_SELF or not _config_rules.phase_gate_only_match(mine, phase_gate_only):
        return None
    if not _fr.owes_red_first(task):
        return {}
    reason = _held_reason({"held": "phase", "command": mine})
    return dict((f, _entry(f, mine, WHO_DRIVE, reason))
                for f in wanted if _fr.names_path(mine, f))


def suite_plan(manifest, phase, task, phase_gate_only=(), slow=(), project=None):
    """THE ONE ANSWER to which command runs each suite `task` adds and who runs
    it: `{"steps", "entries", "red", "binding", "alone"}`.

    `steps` is `gate_steps`' reading of the gate. `entries` holds one
    `{"suite", "command", "who", "reason"}` per `tests.add` file read as a
    suite (a bare basename read as `_added_paths` reads it, once) - by
    `is_suite_path`, or, read from `project`, as a file run by its own
    `--selftest` mode (`added_suites`): `who` is
    `WHO_WRITER` (the writer runs `command`; `reason` its note), `WHO_DRIVE`
    (red-first runs it after the session - only for a task
    `_filed_returns.owes_red_first` names), `WHO_PHASE` (its only command is
    held for the phase gate, by `executor.phaseGateOnly` or by the foreground
    bound) or `WHO_NONE` (`command` None, `reason` `_unrun_line`'s sentence
    against the declared steps). `red` is `own_suites`' `(command, how,
    basis)`, read from the plan and `project` alone, so `phase_gate_only` and
    `slow` cannot move it. `binding` is the resolved command of every step
    naming an added suite, whose recorded run may stand for red-first's fix
    leg. `alone` holds, for each `WHO_WRITER` and `WHO_NONE` entry in order,
    the narrowest command that runs that suite alone - cut to a staged suite's
    named blocks - or the reason there is none (`_alone`): the lines the driven
    prompt hands.

    `project` is where a suite's file is read to decide whether it runs as its
    own program (`self_running_command`): `red` is then that command when the
    plan gives none (`own_suites`), and `alone` falls back to it per suite.
    None reads no file, and the answer is the plan's alone.

    The writer's prompt takes WHO runs each suite from `entries` alone: it
    hands no command for a `WHO_DRIVE` or `WHO_PHASE` entry, so it cannot
    tell the writer to run a command red-first runs, or one it also says is
    left to the phase gate. A suite run as its own program that
    `executor.phaseGateOnly` names is the drive's run for a task owing
    red-first (`_self_held`), said as that suite's own program and not as a
    command made from a gate step (`drive_runs_line`), and never an `alone`
    command."""
    steps = gate_steps(manifest, phase, task, phase_gate_only, slow)
    pairs = [(s["name"], s["raw"]) for s in steps]
    mine, how, basis, sources = _red(manifest, pairs, task, project)
    added = _added_paths(_fr.tests_add_files(task), [raw for _n, raw in pairs])
    wanted = added_suites(task, added, project)
    naming = naming_steps(pairs, task)
    binding = [s["command"] for s in steps if s["name"] in naming]
    known = suite_taking_runners(manifest) if wanted else {}
    run = [s for s in steps if s["held"] is None]

    def covering(f):
        return next((s["command"] for s in run if _fr.names_path(s["raw"], f)
                     or _runs_whole_tree(s["raw"], known, f)), None)

    held = _self_held(task, wanted, (mine, how, basis), phase_gate_only)
    if held is not None:
        by_suite, rest = held, [f for f in wanted if f not in held]
    elif mine is None:
        by_suite, rest = {}, wanted
    else:
        by_suite, rest = _red_entries(task, steps, wanted, (mine, how, basis),
                                      sources, covering)
    if rest:
        by_suite.update(_suite_entries(manifest, steps, rest, covering))
    entries = [by_suite[f] for f in wanted]
    mine_or_none = (WHO_WRITER, WHO_NONE)
    alone = [_alone(manifest, pairs, task, f, project, phase_gate_only)
             for f in wanted if by_suite[f]["who"] in mine_or_none]
    return {"steps": steps, "entries": entries, "red": (mine, how, basis),
            "binding": binding, "alone": alone}
