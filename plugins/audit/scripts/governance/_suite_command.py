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
    wanted = [f for i, f in enumerate(suites)
              if f not in suites[:i] and _phases.is_suite_path(f)]
    known = suite_taking_runners(manifest) if wanted else {}
    unrun = [f for f in wanted
             if not any(_fr.names_path(c, f) or _runs_whole_tree(c, known, f)
                        for c in listed)]
    if not unrun:
        return [], []
    offers = [_step_offer(raw, known) for _name, raw in steps]
    derived, given = [], []
    for (simple, _why), (_name, raw) in zip(offers, steps):
        if simple is None:
            continue
        words, values, runner, at = simple
        mine = [f for f in unrun if f not in given and _takes_kind(known[runner], f)]
        if mine:
            command = _rewritten(raw, words, _slots(values, at),
                                 [shlex.quote(f) for f in mine])
            derived.append(_evio.resolved_commands(manifest, [command])[0][1])
            given += mine
    return derived, [_unrun_line(f, offers, known) for f in unrun if f not in given]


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


def naming_command(task, resolved):
    """The resolved gate command that names one of the task's `tests.add` files
    (`_filed_returns.names_path`), or None. `resolved` is
    `_evidence_io.resolved_commands`' `[(entry, command)]` over the task's
    gate. Only a command naming the file is taken: a whole-project gate is a
    red the helper would grade against every test HEAD carries, and an entry
    naming no file names nothing. An entry spelled as a bare basename is the
    file only when exactly one path the gate's commands name ends in
    `/<basename>` - two such paths are two files it might mean."""
    commands = [c for _e, c in resolved or [] if isinstance(c, str)]
    added = _added_paths(_fr.tests_add_files(task), commands)
    return next((cmd for cmd in commands
                 if any(_fr.names_path(cmd, f) for f in added)), None)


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
# possible, or the one command derived from a declared step.
OWN_CUT, OWN_NAMED, OWN_GIVEN = "cut", "named", "given"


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
    joinable = (None not in simples and all(f == frames[0] for f in frames)
                and all(_takes_kind(kinds, f) for f in rest))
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
    its command from, which the writer's prompt asks after: a command cut from
    a step left to the phase gate is the drive's to run, not the writer's."""
    added = _added_paths(_fr.tests_add_files(task), [raw for _n, raw in steps])
    return [name for name, raw in steps
            if any(_fr.names_path(raw, f) for f in added)]


def own_suites(manifest, phase, task):
    """`(command, how, basis)` - the one command that runs the suites `task`
    adds, `how` it was reached (`OWN_CUT`, `OWN_NAMED`, `OWN_GIVEN`) and a
    basis when the answer needs one - or `(None, None, basis)` saying why there
    is none. THE ONE ANSWER both readers take: red-first runs `command`
    (`suite_command`), and the writer's prompt lists the same string under the
    note `how` selects, so the two cannot differ.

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
    Otherwise None, with `suite_coverage`'s reason line (`_unrun_line`)."""
    entries, _whose = _fr.task_gate_entries(phase, task)
    resolved = _evio.resolved_commands(manifest, entries)
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    build = meta.get("buildCommands") if isinstance(meta.get("buildCommands"), dict) else {}
    steps = [(name, build.get(name, name)) for name, _c in resolved]
    added = _added_paths(_fr.tests_add_files(task), [raw for _n, raw in steps])
    naming = [(name, raw) for name, raw in steps if name in naming_steps(steps, task)]
    if naming:
        return _from_naming(manifest, naming, added)
    derived, unrun = suite_coverage(manifest, steps, [], added)
    if len(derived) > 1:
        return None, None, (
            "the suites %s adds go to more than one runner (%s), and red-first "
            "grades one runner's run, so no one command runs them"
            % (task.get("id"), "; ".join("`%s`" % (c,) for c in derived)))
    if derived:
        return derived[0], OWN_GIVEN, None
    if unrun:
        return None, None, "; ".join(unrun)
    return None, None, ("no tests.add file of %s (%s) is read as a suite, so no "
                        "command to run it could be derived"
                        % (task.get("id"), ", ".join(added)))


def suite_command(manifest, phase, task):
    """`(command, basis)` - `own_suites`' command and basis, `command` None
    when there is none. Red-first runs it, after `--` in the executor's brief
    and in the step driver after a writer session; `basis` is set beside a
    command only when the command runs uncut (`OWN_NAMED`)."""
    command, _how, basis = own_suites(manifest, phase, task)
    return command, basis


def named_gate_command(manifest, phase, task):
    """The resolved gate command naming a `tests.add` file, uncut
    (`naming_command`), or None: the spelling a recorded gate run's step keeps,
    which `suite_command`'s cut no longer is."""
    entries, _whose = _fr.task_gate_entries(phase, task)
    return naming_command(task, _evio.resolved_commands(manifest, entries))
