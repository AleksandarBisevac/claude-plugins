#!/usr/bin/env python3
"""
Which checks a change actually needs — and, when it cannot tell, all of them.

    tools/affected.py                 # what the working tree changed
    tools/affected.py --base HEAD~3   # ...against another commit
    tools/affected.py <path> <path>   # ...or an explicit list
    tools/affected.py --json          # machine-readable, for verify.sh
    tools/affected.py --list-related <path> <path>   # one suite, tool or
                                       # hook path per line, each a file the
                                       # sweep runs the cases of, nothing
                                       # executed -- the shape
                                       # meta.phaseGate.derived.listing.related
                                       # records, {paths} filled in
    tools/affected.py --list-all      # every suite, tool and hook file
                                       # the sweep runs the cases of, one per
                                       # line, nothing executed -- .listing.all
    tools/affected.py --list-scanners # every suite and tool that walks the
                                       # whole tree, one per line
    tools/affected.py --why-related <path> <path>    # each path --list-related
                                       # prints, then the chain of imports,
                                       # runs or the one rule that put it
                                       # there; exit 1 and a NO CHAIN line
                                       # for a listed path nothing explains

HOW OFTEN THIS SELECTION IS WRONG is not decided here: `tools/measure-affected-miss.py` plants
a fault in the files of recent commits and counts the red suites this file did not select.

WHY THE BROWSER GATES ARE THE POINT. The whole Python selftest sweep now runs in
parallel and the panel browser gate is by far the longest leg, so narrowing the
Python side saves seconds and narrowing the BROWSER side saves minutes. Re-derive
both rather than trusting a figure written here:

    python3 tools/sweep-selftests.py
    node tools/capture-screenshots.mjs --check --only panel

A change that touches only the report's parts does not need the panel driven at
all, and that single decision is most of what this is for.

WHEN IN DOUBT, EVERYTHING. A selector that under-selects is worse than no
selector: it turns "I ran the tests" into a sentence that is no longer true, and
the failure surfaces in CI wearing somebody else's commit. So every rule here is
written to widen rather than narrow, an unrecognised path selects the full set, and
the reason is always printed next to the selection.

THE CROSS-FILE TRAP. Suites here lint OTHER files' source - `_output_lints` reads
every file's AST for house style, `_deps` walks the import graph, `_refs` checks
paths and version pins. Editing one file can turn those red without touching them,
so any `.py` change selects every suite and tool that calls one of the shared tree
walks (`reach_graph()` reads which do). That is not caution, it is a measured fact:
this repo has gone red exactly that way.

...AND WHERE THEY RUN. That widening holds for the narrowed run this file prints for
`verify.sh --affected`, and as `--json` for the miss measurement. It does NOT hold for
`--list-related`, which is the listing a task's gate reads: there a scanner is
selected only when it imports or runs a changed file, like any other suite - or
when it proves a lint whose subject is a whole directory the changed `.py` sits in
(`directory_lint_runners()`, derived by `prove-gates.py`), because that lint turns
red over a file no edge reaches and its suites are cheap beside a sweep, or when the
suite's own cases walk every script's source (`SCRIPT_WALKERS`) - and the
rest are left to the gates that run every one of them - the phase gate, whose
`selftests` is the unscoped sweep in this plan, and verify.sh's per-run tier, which
CI runs on a push to `main`, a pull request and a dispatched run. A task pays for the
files it can reach; a whole-tree scan is paid once per phase and once per CI run. The
cost of that is a scanner a task turned red surfacing at sign-off instead of in the
task. That every phase still to sign off carries the unscoped sweep is read off the
plan by `tests/test__affected_tests.py`, and that the per-run tier does by this
file's own cases.

WHAT A SUITE REACHES is read the same way, off the code rather than a list: what it
imports, what it loads or resolves through `_loader` or the hooks' resolver - except a
script path only spelled into text, a command printed for a reader (`TEXT_RESOLVERS`
says why and carries the measurement that let it narrow) - what a
suite, a tool or one of the repository's own hooks names inside a call (the
subprocess it starts, the source it reads), and onward through each of those,
however many files away. A path assembled from literal pieces - a join, a `+`, a
module-level constant holding either - is read as the literal it spells, and a
document read that way reaches what the commands it records run. What that reading
cannot see: a target computed at runtime in the product's own code, and a file loaded
through `importlib` by a computed path - neither shows up here, and the miss
measurement is what finds them.

WHERE A LISTING'S SECONDS GO. Nearly all of a `--list-related` call is `reach_graph()`:
parsing every `.py` the sweep can reach and one walk of each tree (`_scan`); importing
this file and selecting over the built graph are noise beside it, and `--list-all`
builds no graph at all. Re-derive the split rather than trusting this sentence:

    python3 -m cProfile -s cumulative tools/affected.py --list-related <path> | head -30

A task's gate asks the related listing once per declared path, side by side, and once
for the whole change (`_affected_tests.prefetch_listings`, in the plugin), so it pays
for that one graph once per process. ONE SCAN CAN SERVE THEM ALL only from outside
this file: the graph depends on the tree and not on the paths, but each listing is
its own process with its own `{paths}`, so sharing it means the plugin asking one
process for every path's answer at once - with each answer still printed in the shape
the plan records - or a cache keyed by the tree's bytes, which `reach_graph()` refuses
for the reason it gives. Neither is this file's to decide; the answer is recorded
here so the next measurement starts from it.
"""
import ast
import contextlib
import io
import json
import os
import posixpath
import re
import subprocess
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
        _anchor_dir = None
        break
    _anchor_dir = _anchor_up
if _anchor_dir is None:
    # tools/ is outside scripts/, so find the anchor by the known layout instead.
    _anchor_dir = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "plugins", "audit", "scripts")
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402

_output.install_path()
# `_deps` and `_refs` live outside the plugin, and `install_path()` never adds them.
if _output.LINTS_DIR not in sys.path:
    sys.path.insert(0, _output.LINTS_DIR)

import _deps  # noqa: E402  (the loader's module and call names the graph reads)
import _gate_blocks  # noqa: E402  (import_call_name: the calls importing a module by a literal name)
import _loader  # noqa: E402  (loads prove-gates.py, whose name is no identifier)
import _output_lints  # noqa: E402  (which development modules have their cases in tests/)
import _refs  # noqa: E402  (the surfaces and sweep documents it reads)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = "tests"
LINTS = "tools/lints/"

PANEL_GATE = "node tools/capture-screenshots.mjs --check --only panel"
REPORT_GATE = "node tools/check-report-interactive.mjs %s"
# The committed reports verify.sh's report slice drives. docs/index.html is not one:
# it is a byte copy of the acme report, which the manifests slice proves by `cmp`.
REPORT_DOCS = ("examples/acme-store/acme-store-audit.html", "docs/demo-large.html")
# `--before-commit` because a narrowed run happens before the commit: the tool's
# other arm asks what HEAD carries, and that is red for every change that re-renders
# a page until the change is committed. verify.sh's release slice asks it.
ARTIFACTS = "python3 tools/check-rendered-artifacts.py --before-commit"

# The JavaScript unit tests under `tools/ui-tests/`. They were selectable by nothing
# and runnable only in CI, so a change to a `scripts/ui/` part reached a push with
# none of the suites covering it having run - the same forgotten-step class
# `verify.sh` exists to close, one directory over. Cheap enough that widening to it
# is never the expensive decision.
VITEST = "npx vitest run"

# The meta-gate. The workflow runs slices of the runner, and `gate-parity.py` holds
# the workflow to the runner's `--list` - so editing either is what makes them
# disagree. The documents that describe the sweep select it too (the sweep-document
# branch), which is a widening this file is allowed.
PARITY_TOOL = "tools/gate-parity.py"
PARITY = "python3 %s" % (PARITY_TOOL,)

# The sweep with no path: what the phase gate's `selftests` and verify.sh's per-run
# tier run, and so what runs the tree scanners a task's listing leaves out.
SWEEP = "python3 tools/sweep-selftests.py"

# The workflow, and the tools whose OWN cases read it: the slice rule (gate-parity),
# the sweep's deadline against the selftests job's bound (tt5), the rendered-artifact
# tool's pin that the workflow carries no call of its own (ra29), and the release
# dispatch's tier input (rt2). Listed because each reads it by path, which no import
# graph shows; a reader added later and missed here under-selects, so a new one
# belongs on this list in the same change.
WORKFLOW = ".github/workflows/ci.yml"
WORKFLOW_READERS = ("tools/gate-parity.py", "tools/sweep-selftests.py",
                    "tools/check-rendered-artifacts.py", "tools/release.py")

# A tool's OWN cases. Every `.py` under `tools/` carries an inline suite, and until
# this existed nothing here selected one: a change to a tool was classified "a tool
# no suite covers" and the narrowed run skipped exactly the cases that change owed.
# The classification was the worse half - it reads as a fact about the file when it
# was a fact about this selector, which is the one thing a reader must never be told
# wrong by a tool whose whole subject is what a narrowed run leaves out.
#
# DERIVED, not a list. `sweep-selftests.py` walks `tools/` and demands the
# `N/M cases passed` contract from every file except the development modules whose
# cases live in `tests/`, so a `.py` outside that set HAS a suite by construction - and
# the set is read off the same function the sweep asks rather than name-transformed
# here. The path is substituted whole: a format string spelling a module basename is
# what `_refs.tool_basename_drift()` reads as a reference to a file that does not exist.
TOOL_SELFTEST = "python3 %s --selftest"
MIGRATED = frozenset(_output_lints.suite_elsewhere_paths(REPO))

# The documents `_refs.sweep_glob_drift()` pins, READ OFF `_refs` rather than listed
# again here. Two of them start with a dot and were unreachable by every rule below;
# a third copy of the list is also how the two would come to disagree.
SWEEP_DOCS = frozenset(d.replace(os.sep, "/") for d in _refs.SWEEP_DOCS)

# ...and `_refs.raw_url_pin_drift()` reads every document of the formats it holds a
# runnable-region rule for, anywhere the repo keeps files, not only the listed ones.
# So the selector owes the refs pins for any of them, which is a WIDENING - the
# direction this file is allowed to be wrong in. Read off the same constant the scan
# derives its own extension set from, so the two cannot disagree about what a
# document is.
FETCH_DOC_EXT = tuple(_refs._FETCH_DOC_EXT)

# ...and the pages `_refs.artifact_version_drift()` reads, derived the same way. A
# committed report carries the plugin version that rendered it, and that rule is the
# only thing comparing the stamp with `plugin.json` - so a narrowed run that edited a
# published page and skipped this suite would be the under-selection this whole file
# exists to prevent. The other direction is already covered: a `plugin.json` change
# selects the full set.
STAMP_EXT = tuple(_refs.STAMP_EXT)

# THREE NON-CODE PATHS NO EDGE IN THE GRAPH JOINS, each selecting the runners that
# read it instead of the whole tree. Every reader below is a recorded read:
# `python3 tools/suite-reads.py` over every suite, a reader being a suite whose
# `reads` holds a path under the prefix (or, for the config, the `.claude/` tree).
# A widening is the direction these may be wrong in, so a runner the record names
# stays listed even where its read is a walk that only lists the directory; a
# runner deleted from the tree turns this file's own cases red (rd5).
#
# `changelog.d/`: `release.py` lists every entry of the folder (`_fragments()`)
# and its own case `rl32e` lints this checkout's folder; the rest walk the tree
# through it. `verify.sh` runs `CHANGELOG_GATE` over the same folder.
CHANGELOG_DIR = "changelog.d/"
CHANGELOG_GATE = "python3 tools/release.py changelog-check"
CHANGELOG_READERS = (
    "tests/test__affected_tests.py", "tests/test__deps.py", "tests/test__output.py",
    "tests/test__output_lints.py", "tests/test__panel_settings.py",
    "tests/test__refs.py", "tests/test_derive_phase_gate.py", "tools/affected.py",
    "tools/check-committed-pii.py", "tools/gate-parity.py", "tools/release.py")
# `.claude/audit.config.json`: the runners that open the file, then the ones that
# list `.claude/` and so read whatever it holds. `check-committed-pii.py` reads it
# as `_CONFIG_REL`. The suites of the config's own readers (`test_validate_config`,
# `test_run_test_gate`) build their config in a fixture and are absent from the
# record, so they are not listed here.
PROJECT_CONFIG = ".claude/audit.config.json"
CONFIG_READERS = (
    "tests/test__evidence_io.py", "tests/test__output.py", "tests/test_audit_task.py",
    "tools/check-committed-pii.py", "tools/check-prohibitions.py",
    "tools/gate-parity.py",
    "tests/test__output_lints.py", "tests/test__refs.py", "tools/sweep-selftests.py")
# `.claude/hooks/*.py` takes the reach graph (its own `--selftest`, and every suite
# and tool importing or running it) plus these, which list `.claude/hooks/` - the
# sweep runner and the scanners that walk the hooks beside the plugin's code.
# `test__config.py` is recorded there too, but its read is `_hl_guards()` loading
# `guard-uncommitted.py` by name - an edge `reach()` already selects - so it is
# not a reader of the directory.
HOOKS_TREE_READERS = (
    "tests/test__affected_tests.py", "tests/test__deps.py",
    "tests/test__evidence_io.py", "tests/test__output.py",
    "tests/test__output_lints.py", "tests/test__refs.py",
    "tests/test_derive_phase_gate.py", "tests/test_detect_plan_skip.py",
    "tools/affected.py", "tools/gate-parity.py", "tools/release.py",
    "tools/sweep-selftests.py")


def refs_reads(posix):
    """True when `_refs` scans this path, so `test__refs.py` can go red for it.

    Derived from `_refs.SURFACES`, `_refs.SWEEP_DOCS`, `_refs._FETCH_DOC_EXT` and
    `_refs.STAMP_EXT` for the
    same reason `reach_graph()` is derived from the real tree: a hand-kept
    copy of somebody else's list is a copy that stops agreeing. Editing
    `CONTRIBUTING.md` selected `test__deps.py` and not this - and `CONTRIBUTING.md` is a
    `_refs` surface, so a path rotting in it went unchecked by the narrowed run.

    The extension arm needs no ignored-directory test to go with it: the paths this
    file judges come from git, and git never hands over a file the repo ignores. The
    scan's own prune list exists for a WALK, which sees files git does not.
    """
    if posix in SWEEP_DOCS or posix.endswith(FETCH_DOC_EXT + STAMP_EXT):
        return True
    for surface, _mode in _refs.SURFACES:
        rel = surface.replace(os.sep, "/")
        if posix == rel or posix.startswith(rel + "/"):
            return True
    return False


# THE SURFACES THE COMMITTED SCREENSHOTS CAPTURE. Each picture records the digest of the
# page its surface sends (`_surface_digest.py` takes it over the report's and the
# panel's assembled text), so a change to anything that shapes either page turns
# `test__refs.py` red until the pictures are re-shot. Those are the `scripts/ui/`
# parts, the two assemblers and the token layer - the three things the digest module
# imports or walks. Without this rule the ui arm and the plugin `.py` arm named the
# surfaces' own suites and not this one, so a task closed green and the stale digest
# turned the NEXT task red.
UI_PARTS = "plugins/audit/scripts/ui/"
CAPTURED_ASSEMBLERS = frozenset(("plugins/audit/scripts/panel/_panel_page.py",
                                 "plugins/audit/scripts/report/_report_ui.py",
                                 "plugins/audit/scripts/_ui_theme.py"))
CAPTURE_REMEDY = "node tools/capture-screenshots.mjs"


def captured_surface(posix):
    """True when a change to this path moves a page the screenshots are pictures of.

    A documentation file under `ui/` is no part of any page - `ui_surface_sources()`
    skips the same extensions - so it does not move a digest.
    """
    if posix in CAPTURED_ASSEMBLERS:
        return True
    return posix.startswith(UI_PARTS) and not posix.endswith(_output.UI_DOC_EXT)


def _repo_relative(path):
    """One repo-relative POSIX spelling of `path`.

    `lstrip("./")` was here, and `lstrip` strips CHARACTERS, not a prefix: it turned
    `.github/workflows/ci.yml` into `github/...` and
    `.claude/skills/.../SKILL.md` into `claude/...`, so every rule below missed and
    both fell through to "UNRECOGNISED, select everything". Safe, because that
    branch widens - and silent, because a widened run looks like a careful one.
    """
    posix = path.replace(os.sep, "/")
    if posix.startswith("./"):
        posix = posix[2:]
    return posix


def changed_files(base, explicit):
    """The paths this run is about, as repo-relative POSIX strings."""
    if explicit:
        return sorted(set(_repo_relative(p) for p in explicit))
    out = set()
    for args in (["diff", "--name-only", base],
                 ["diff", "--name-only", "--cached", base],
                 ["ls-files", "--others", "--exclude-standard"]):
        try:
            proc = subprocess.run(["git"] + args, cwd=REPO, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE)
        except Exception:
            return None
        if proc.returncode != 0:
            return None
        for line in proc.stdout.decode("utf-8", "replace").splitlines():
            if line.strip():
                out.add(line.strip())
    return sorted(out)


# --- the reach graph ------------------------------------------------------------
# WHICH SUITE GOES RED WHEN A FILE BREAKS is a question about what each suite RUNS,
# and the import graph `_deps` keeps answers a narrower one: what the SHIPPED tree
# imports, for the layer rule. Read alone it missed every suite that reaches a module
# through something else - a suite loading an entry script, that script running a
# second one by path, a suite importing another suite's fixtures - and the measured
# misses were exactly those. So the graph below is read off every `.py` the sweep can
# run or load - imports read as `_deps` reads them, loads through the loader names
# `_deps` keeps - and widened by the ways this repo runs a file it does not import.
#
# The directories a red-turning `.py` can sit in. `.claude/hooks/` is one: the sweep
# runs every hook there for its own cases, and those hooks import plugin modules
# off a `sys.path` entry they assemble themselves, so a plugin change turns them red
# exactly as it turns a suite red. A path IN that directory still matches no branch
# of `select()` and widens to the full set; this is about what reaches the plugin.
REPO_HOOKS = ".claude/hooks/"
REACH_DIRS = (_output.SCRIPTS_DIR, _output.HOOKS_DIR, _output.TESTS_DIR,
              os.path.join(REPO, "tools"), os.path.join(REPO, *REPO_HOOKS.split("/")))

# The calls that run or load a file named in their arguments, by the module that
# holds them - read through that module, never by a bare name, because `json.load`
# is a `load` too. `_deps` reads only the loading pair, and leaves `script_path` out
# ON PURPOSE: for the layer rule a path handed to a subprocess is no dependency. For
# this question it is the whole of one - the subprocess is what turns the suite red -
# so the resolver joins them, and so does the hooks' resolver
# (`hooks/_config.find_script`), which is how a hook reaches a script.
RESOLVERS = {_deps._LOADER_MODULE: tuple(_deps._LOADER_FUNCS) + ("script_path",),
             "_config": ("find_script",)}

# ...BUT A PATH SPELLED INTO TEXT IS NOT RUN. A resolver named here only answers
# where a script is; when its answer is quoted with `shlex.quote` or formatted into
# a string with `%` - a command a stop prints for the reader, a prompt an agent is
# handed - nothing in that process starts the script. Read as a run, the one
# `restore_command()` in `_worktrees.py` made every importer of `_worktrees` - most
# of the tree, through `_evidence_io` - a reacher of `drive-phase.py`, and the
# related listing for a governance script was the whole tree. `--why-related`
# prints that chain on a tree where this tuple is empty. The value handed to a
# list, to a call other than `shlex.quote`, or bound to a name unquoted is still a
# run; `_spells` says which is which. Both sides of that edge are cases: `a21e` the
# spelled text, `a21f` a percent operand wrapped in another call, `a21g` an operator
# other than percent - so widening the reading turns one of them red.
#
# MEASURED BEFORE IT BECAME THE DEFAULT, on 2026-11-18: one replay of the task commits
# fb61b6b8..c56ea741, judging the selector as it stood (this tuple empty) and this
# reading against the same planted faults and the same sweeps -
#
#     python3 tools/measure-affected-miss.py --rev c56ea741 --commits 5 \
#         --budget-minutes 100 --no-ci --selector <the old copy> \
#         --compare-selector tools/affected.py
#
# - and neither missed a suite on any commit it measured. The reading changed the
# selection on two of them, c56ea741 and fb61b6b8, and every suite the import-time
# raise turned red there sat inside the narrower one. A window of a handful of commits
# is a floor, not a proof: re-run it after changing what counts as spelled.
TEXT_RESOLVERS = ("script_path",)
# The call that quotes a value for a shell line, by module and name: its argument
# is text from there on.
QUOTE_CALL = ("shlex", "quote")

# Where the shared tree walks live: `_output.py` holds the walk the sweep and the
# lints share, and the lint modules hold every walk built on it. A function here
# that reaches `os.walk` - directly or through another function here - walks the
# tree, and a suite calling one is a tree scanner.
WALK_HOMES = (os.path.join(_output.SCRIPTS_DIR, "_output.py"),)
OS_WALK = "os.walk"


def _rel(path):
    return os.path.relpath(path, REPO).replace(os.sep, "/")


def _stem(rel):
    return os.path.basename(rel)[:-3]


def _is_suite(rel):
    """A file the sweep runs as a suite under `tests/` - never a helper beside one."""
    return rel.startswith(TESTS + "/") and os.path.basename(rel).startswith("test")


def _is_dev(rel):
    """Development code: a suite, a suite helper, a tool. Its `.py` literals inside a
    call are what it runs; the product's are mostly text - a brief naming the next
    command, a table of areas - and reading them as runs made every suite reach every
    other one through a sentence. The repository's own hooks are development code
    too: they ship nowhere, and the sweep runs each one's cases."""
    return (rel.startswith(TESTS + "/") or rel.startswith("tools/")
            or rel.startswith(REPO_HOOKS))


def _call_name(call):
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


# The joins that assemble a path, read by the module they are reached through - a
# bare `join` is `str.join` as often as not.
PATH_JOIN_MODULES = ("posixpath", "ntpath")

# What a document a file reads can make it run: a command it records. The listing
# commands a phase gate spells are read out of `CONTRIBUTING.md` by a suite and run,
# so a document read by development code is an edge like an import.
DOC_EXT = (".md",)
DOC_COMMAND = re.compile(r"\bpython3?(?:\s+-\S+)*\s+((?:[\w.-]+/)*[\w.-]+\.py)\b")


def _is_path_join(call):
    """`os.path.join(...)` or `posixpath.join(...)` - the call that assembles a path."""
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == "join"):
        return False
    owner = func.value
    if isinstance(owner, ast.Name):
        return owner.id in PATH_JOIN_MODULES
    return (isinstance(owner, ast.Attribute) and owner.attr == "path"
            and isinstance(owner.value, ast.Name) and owner.value.id == "os")


def _assembled(node, strings):
    """The POSIX path an expression spells out of literal pieces, or None.

    A literal; a name bound to an assembled module-level string; a `+` of two of
    those; or a path join of them, where LEADING pieces that are not literal - the
    repository root, a temp directory - are where the path is anchored rather than
    part of it. A non-literal piece after the first literal one is a path computed at
    runtime, and that is None: what this cannot spell it does not guess."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.replace("\\", "/")
    if isinstance(node, ast.Name):
        return strings.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _assembled(node.left, strings)
        right = _assembled(node.right, strings)
        return left + right if left is not None and right is not None else None
    if isinstance(node, ast.Call) and _is_path_join(node) and not node.keywords:
        pieces = [_assembled(arg, strings) for arg in node.args]
        while pieces and pieces[0] is None:
            pieces.pop(0)
        if not pieces or None in pieces:
            return None
        return "/".join(piece.strip("/") for piece in pieces if piece.strip("/"))
    return None


def _py_constants(tree):
    """Every module-level string binding this can assemble, by name:
    `DRIVER = "drive-phase.py"` and `load_script(DRIVER)` are one target spelled in
    two places, and so are `CLOSE_REL = os.path.join("plugins", ..., "close-phase.py")`
    and the call that uses it. Read in order, so a constant assembled from an earlier
    one resolves; a name rebound to something unspellable is dropped, never kept at
    its earlier value. Which of them name a module or a document is the reader's
    question (`_note_path`), not this one's - a directory constant is a piece of a
    later path."""
    strings = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            value = _assembled(node.value, strings)
            if value is None:
                strings.pop(node.targets[0].id, None)
            else:
                strings[node.targets[0].id] = value
    return strings


# A string that can name a file: no whitespace, and an extension after its last
# dot. What `_named_selection()` looks a fixture up by.
FILE_LITERAL = re.compile(r"^\S*[^\s/]\.[A-Za-z0-9]+$")


def _note_path(found, open_calls, path):
    """Record a path named inside a call: a module by its stem, against every call
    open around it; a document by its repository-relative spelling; and any other
    file-shaped string (`FILE_LITERAL`) as spelled, for a fixture's readers."""
    if path is None or not open_calls:
        return
    if path.endswith(".py"):
        stem = _stem(path)
        found["in_call"].add(stem)
        for row in open_calls:
            row[2].add(stem)
    elif path.endswith(DOC_EXT):
        found["docs"].add(path)
    if not path.endswith(".py") and FILE_LITERAL.match(path):
        found["named"].add(path)


def _doc_command_stems(posix):
    """The module stems the commands in a document this repository keeps name, or
    None when it keeps no such document - a fixture's file under a temp root spells
    the same pieces and is not this one. The name is matched as spelled: a
    case-insensitive filesystem opens `docs/readme.md` for `docs/README.md`, and a
    selection must not depend on which filesystem it was taken on."""
    path = os.path.join(REPO, *posix.split("/"))
    try:
        if os.path.basename(path) not in os.listdir(os.path.dirname(path)):
            return None
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, ValueError):
        return None
    return set(_stem(m.group(1)) for m in DOC_COMMAND.finditer(text))


def _scan(tree, consts):
    """Everything the graph reads from one file, in ONE walk of its tree.

    `imports` holds the first component of every import, read the way
    `_deps._imported_sibling_names()` reads one - a relative one by its module,
    or by each name when it names none, since the name-space is flat; `loads`
    the first component of every module an `importlib.import_module` or
    `__import__` call names by a literal (`_gate_blocks.import_call_name`) - a
    load at run time, read as a run as the loader's calls are, so a test runner
    stops it (`TEST_RUNNERS`); `in_call` every module stem a `.py`
    literal or bound constant names inside a call - a path assembled from literal
    pieces (`_assembled`) read as the literal it spells; `docs` every document path
    named inside a call the same way; `calls` one row per call that
    names a target or could resolve one - `(name, qualifier, targets, forwards,
    has_args, function, spelled)`, where `forwards` says the call passes on a
    parameter of the function it sits in and `spelled` that its value is spelled
    into text: an argument of `shlex.quote`, or an operand of a `%` format, reached
    through nothing but tuples, lists and dicts (`TEXT_RESOLVERS` says why that
    matters); `named` every other file-shaped string named inside a call the
    same way (`_note_path`); `fn_calls` the call names inside each function; `aliases` and
    `from_names` how its imports are bound.

    One walk because the graph parses every `.py` the sweep can reach on every
    selection, and the first version, walking each tree once per question, spent
    more on the walks than on the parse."""
    found = {"imports": set(), "in_call": set(), "calls": [], "fn_calls": {},
             "aliases": {}, "from_names": {}, "docs": set(), "named": set(),
             "loads": set()}
    frames, open_calls = [], []
    # The third field says the node is a PIECE of a path being assembled - an
    # argument of a join, an operand of a `+` - and is read through the whole it
    # belongs to: `os.path.join(tmp, "docs", "README.md")` names `docs/README.md`,
    # never the repository's own `README.md`.
    # The fourth says the node's value is spelled into text (the docstring's
    # `spelled`).
    stack = [(tree, True, False, False)]
    while stack:
        node, entering, piece, spelled = stack.pop()
        if not entering:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                frames.pop()
            elif isinstance(node, ast.Call):
                row = open_calls.pop()
                if row[0] is not None:
                    found["calls"].append(tuple(row))
            continue
        if isinstance(node, _CLOSES):
            stack.append((node, False, piece, spelled))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            params = set(a.arg for a in ast.walk(node.args) if isinstance(a, ast.arg))
            frames.append((node.name, params))
            found["fn_calls"].setdefault(node.name, set())
        elif isinstance(node, ast.Call):
            name = _call_name(node)
            func = node.func
            qualifier = (func.value.id if isinstance(func, ast.Attribute)
                         and isinstance(func.value, ast.Name) else None)
            if frames:
                # `os.walk` kept apart from every other `walk`: the lint modules
                # call `ast.walk` everywhere, and it walks a tree of nodes.
                found["fn_calls"][frames[-1][0]].add(
                    OS_WALK if (qualifier, name) == ("os", "walk") else name)
            open_calls.append([name, qualifier, set(), False, bool(node.args),
                               frames[-1][0] if frames else None, spelled])
            dotted = _gate_blocks.import_call_name(node)
            if dotted is not None:
                found["loads"].add(dotted.lstrip(".").split(".")[0])
            if not piece and _is_path_join(node):
                _note_path(found, open_calls, _assembled(node, consts))
        elif isinstance(node, ast.BinOp):
            if not piece:
                _note_path(found, open_calls, _assembled(node, consts))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and open_calls:
            # A `.py` literal is a module wherever it sits, a piece included - the
            # name alone is the stem. A document is a path only when whole.
            if node.value.endswith(".py") or not piece:
                _note_path(found, open_calls, node.value.replace("\\", "/"))
        elif isinstance(node, ast.Name) and open_calls:
            bound = consts.get(node.id)
            if bound is not None and (bound.endswith(".py") or not piece):
                _note_path(found, open_calls, bound)
            if frames and node.id in frames[-1][1]:
                for row in open_calls:
                    row[3] = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                base = alias.name.split(".")[0]
                found["imports"].add(base)
                found["aliases"][alias.asname or base] = base
        elif isinstance(node, ast.ImportFrom) and node.module:
            # Relative or not: the name-space is flat, so `from .m import y` is m.
            base = node.module.split(".")[0]
            found["imports"].add(base)
            for alias in node.names:
                found["from_names"][alias.asname or alias.name] = (base, alias.name)
        elif isinstance(node, ast.ImportFrom):
            # `from . import x`: each name it imports is a module.
            for alias in node.names:
                found["imports"].add(alias.name)
                found["aliases"][alias.asname or alias.name] = alias.name
        children = _children(node)
        if not children:
            continue
        pieces = isinstance(node, ast.BinOp) or (isinstance(node, ast.Call)
                                                 and _is_path_join(node))
        quoted = _spells(node, spelled) if isinstance(node, SPELL_NODES) else False
        if quoted is True or quoted is False:
            stack.extend([(child, True, pieces, quoted) for child in children])
        else:
            stack.extend([(child, True, pieces, child in quoted)
                          for child in children])
    return found


# The nodes `_scan` has work for on the way back out of: a function's frame
# closes, and so does a call's row. Every other node is done once entered, so
# its exit is never put on the stack.
_CLOSES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Call)
# Nodes with no children that no branch of `_scan` reads: an expression's load
# or store context and an operator. One sits under nearly every name and every
# operation, so leaving them out of the walk is a large share of its nodes.
_LEAVES = (ast.expr_context, ast.operator, ast.unaryop, ast.cmpop, ast.boolop)


def _children(node):
    """`ast.iter_child_nodes(node)` as a list, in its order, less `_LEAVES`:
    the same reading of `_fields` without a generator per node, which is what
    the walk of every file a listing parses spent most of its time in."""
    out = []
    for field in node._fields:
        value = getattr(node, field, None)
        if isinstance(value, ast.AST):
            if not isinstance(value, _LEAVES):
                out.append(value)
        elif isinstance(value, list):
            out.extend([item for item in value if isinstance(item, ast.AST)
                        and not isinstance(item, _LEAVES)])
    return out


# The only nodes whose children `_spells` can call spelled.
SPELL_NODES = (ast.BinOp, ast.Call, ast.Tuple, ast.List, ast.Dict)


def _spells(node, spelled):
    """Which children of `node` are spelled into text: True for every one (the
    operands of a `%` format, the elements of a tuple, list or dict that already
    is), the argument list of a `shlex.quote` call, or False. Any other call or
    name in between ends it - what a call does with a value this does not guess.
    Asked once per node rather than once per child: the walk is most of what a
    listing costs."""
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, ast.Mod)
    if isinstance(node, ast.Call):
        func = node.func
        return node.args if (isinstance(func, ast.Attribute)
                             and isinstance(func.value, ast.Name)
                             and (func.value.id, func.attr) == QUOTE_CALL) else False
    return spelled and isinstance(node, (ast.Tuple, ast.List, ast.Dict))


def _walk_names(scans, homes):
    """Function names in `homes` that reach `os.walk`, grown to a fixpoint - a walk
    built on a walk is a walk."""
    defs = [(fn, calls) for rel in homes for fn, calls in scans[rel]["fn_calls"].items()]
    names = set((OS_WALK,))
    grew = True
    while grew:
        grew = False
        for fn, calls in defs:
            if fn not in names and calls & names:
                names.add(fn)
                grew = True
    names.discard(OS_WALK)
    return names


def _scans_tree(scan, walks, home_stems):
    """True when this file calls a shared walk through the module that holds it -
    `_output.py_files(...)`, `L.kept_files(...)`, or a walk imported by name. Read
    through the module, never by a bare name alone: a suite's own `render` is not
    the lint module's."""
    via = set(local for local, mod in scan["aliases"].items() if mod in home_stems)
    bare = set(local for local, (mod, name) in scan["from_names"].items()
               if mod in home_stems and name in walks)
    for name, qualifier, _t, _f, _a, _fn, _s in scan["calls"]:
        if (qualifier in via and name in walks) or (qualifier is None and name in bare):
            return True
    return False


def _is_resolver(scan, name, qualifier):
    """True for a call that reaches a `RESOLVERS` function through its module - an
    `import _loader [as X]` alias, or the name imported from it."""
    if qualifier is not None:
        return name in RESOLVERS.get(scan["aliases"].get(qualifier), ())
    mod, original = scan["from_names"].get(name, (None, None))
    return original in RESOLVERS.get(mod, ())


def _resolves_a_run(scan, name, qualifier, spelled):
    """True for a resolver call whose answer is a run - every one, except a
    `TEXT_RESOLVERS` call whose value is spelled into text."""
    return _is_resolver(scan, name, qualifier) and not (
        spelled and _resolver_name(scan, name, qualifier) in TEXT_RESOLVERS)


def _resolver_name(scan, name, qualifier):
    """The resolver's own name: the attribute through a module alias, or the name
    a `from` import bound locally to it."""
    if qualifier is not None:
        return name
    return scan["from_names"].get(name, (None, None))[1]


def _file_edges(rel, scan, known, wrappers, doc_stems=None):
    """`(imports, runs, unknown)` for one file.

    `imports` is what it imports by bare name; `runs` what it loads - through a
    loader call or an import call naming the module (`loads`) - resolves or -
    for development code - names inside a call, plus what the commands of each
    document it names inside a call run (`doc_stems`, by document path); `unknown`
    is True when a resolver call's target is computed at runtime (a name read out of
    a document, say), which this graph cannot follow and so reads as every module
    under `scripts/`."""
    stem = _stem(rel)
    runs = set(scan["loads"])
    if _is_dev(rel):
        runs |= scan["in_call"]
        for doc in scan["docs"]:
            runs |= (doc_stems or {}).get(doc) or set()
    unknown = False
    for name, qualifier, targets, forwards, has_args, _fn, spelled in scan["calls"]:
        if _is_resolver(scan, name, qualifier):
            resolver = _resolves_a_run(scan, name, qualifier, spelled)
            if not resolver:
                continue                    # spelled into text: no run, no guess
        elif name in wrappers:
            resolver = False
        else:
            continue
        runs |= targets
        if resolver and not targets and has_args and not forwards:
            unknown = True
    self_only = set((stem,))
    return (scan["imports"] & known) - self_only, (runs & known) - self_only, unknown


def reach_graph():
    """The graph `select()` reads: who imports and who runs each module, every
    suite and tool that scans the tree, the files nothing could parse, and
    which development files name each file-shaped string inside a call
    (`named_by`, by its basename: `[(as spelled, file)]`).

    Built once per selection and handed in, never cached in the module: a cache here
    is a second copy of the tree that stops agreeing with it."""
    files = []
    for directory in REACH_DIRS:
        files.extend(_rel(path) for _r, path in _output.lint_py_files(directory))
    scans, broken = {}, []
    for rel in sorted(set(files)):
        try:
            with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError, ValueError):
            broken.append(rel)
            continue
        scans[rel] = _scan(tree, _py_constants(tree))
    known = set(_stem(rel) for rel in files)
    scripts = set(_stem(rel) for rel in files
                  if rel.startswith(_rel(_output.SCRIPTS_DIR) + "/"))
    wrappers = set(fn for scan in scans.values()
                   for name, qualifier, _t, forwards, _a, fn, spelled in scan["calls"]
                   if forwards and fn and _resolves_a_run(scan, name, qualifier,
                                                          spelled))
    doc_stems = {}
    for rel, scan in scans.items():
        for doc in scan["docs"] if _is_dev(rel) else ():
            if doc not in doc_stems:
                doc_stems[doc] = _doc_command_stems(doc)
    imported_by, run_by = {}, {}
    for rel, scan in scans.items():
        imports, runs, unknown = _file_edges(rel, scan, known, wrappers, doc_stems)
        if unknown:
            runs = runs | (scripts - set((_stem(rel),)))
        for stem in imports:
            imported_by.setdefault(stem, set()).add(rel)
        for stem in runs:
            run_by.setdefault(stem, set()).add(rel)
    homes = [rel for rel in scans
             if rel.startswith(LINTS) or rel in set(_rel(p) for p in WALK_HOMES)]
    walks = _walk_names(scans, homes)
    home_stems = set(_stem(rel) for rel in homes)
    scanners = sorted(rel for rel, scan in scans.items()
                      if _is_runner(rel) and _scans_tree(scan, walks, home_stems))
    # Development code only, as with `in_call`: the product's strings are text.
    named_by = {}
    for rel, scan in sorted(scans.items()):
        for literal in sorted(scan["named"]) if _is_dev(rel) else ():
            named_by.setdefault(posixpath.basename(literal), []).append(
                (literal, rel))
    return {"imported_by": imported_by, "run_by": run_by, "scanners": scanners,
            "broken": sorted(broken), "named_by": named_by}


# The files that run suites rather than being read by them: the sweep, the suites'
# harness and the tools' one. Every suite imports the harness and the harness runs
# the sweep, which imports the whole-tree lints, so following a run edge into one
# of these made every `.py` a lint names select every suite.
HARNESS = TESTS + "/_harness.py"
TEST_RUNNERS = frozenset(("tools/sweep-selftests.py", HARNESS, "tools/_suite.py"))


def _is_runner(rel):
    """A file whose own cases the sweep runs: a suite, a tool carrying them, one of
    the repository's own hooks, or the suites' harness, which sits beside the
    suites but answers `--selftest` - `SWEEP_DIRS` in the runner holds all four."""
    return (_is_suite(rel) or rel == HARNESS
            or (rel.startswith("tools/") and rel not in MIGRATED)
            or rel.startswith(REPO_HOOKS))


def reach_chains(graph, rel):
    """Every file that imports or runs `rel`, transitively, each with the chain of
    hops that reaches it: `[("changed", rel), ("imported by", a), ("run by", b),
    ...]`, ending at that file. Breadth first over sorted neighbours, so a chain is
    a shortest one and the same tree always prints the same chain.

    A suite is where a red STOPS: a file naming a suite's path does not run its cases.
    The one way past one is an import - a suite borrowing another suite's fixture
    goes red with it - so from a suite only the importers are followed.

    A TEST RUNNER STOPS A RUN EDGE (`TEST_RUNNERS`): a runner names a file to run
    its cases, not to read it as code, so what it runs reaches the runner - a
    runnable target, since `_is_runner` holds each of them - but not the suites
    importing the runner. Reached by an import, a runner is followed like any
    module."""
    chains = {rel: [("changed", rel)]}
    queue = [rel]
    queued = set(queue)
    for cur in queue:                       # grows while it is read: breadth first
        stem = _stem(cur)
        steps = [("imported by", nxt) for nxt in sorted(graph["imported_by"].get(stem, ()))]
        if not _is_suite(cur):
            steps.extend(("run by", nxt) for nxt in sorted(graph["run_by"].get(stem, ())))
        for label, nxt in steps:
            stops = label == "run by" and nxt in TEST_RUNNERS
            if nxt in queued or (stops and nxt in chains):
                continue
            chains[nxt] = chains[cur] + [(label, nxt)]
            if not stops:
                queue.append(nxt)
                queued.add(nxt)
    del chains[rel]
    return chains


def reached_by(graph, rel):
    """Every file that imports or runs `rel`, transitively - `reach_chains()`
    without the chains, so the set and the explanation cannot disagree."""
    return set(reach_chains(graph, rel))


def _suite_for(module_basename):
    """The test file that holds this module's cases, if it exists."""
    # Assembled from a prefix and the basename rather than written as one format
    # string. `_refs` scans tools/ for anything shaped like a module filename and
    # checks it exists, and a percent-substitution reads to it as a real file that
    # is missing. Writing the trap into the comment tripped it a second time, so
    # the explanation avoids the shape too.
    for prefix in ("test_", "test"):
        candidate = prefix + module_basename + ".py"
        if os.path.isfile(os.path.join(REPO, TESTS, candidate)):
            return candidate
    return None


def _reached_selection(graph, rel):
    """`(suites, tool gates, chains)` that `rel` can turn red: its own suite, and
    every suite and tool whose cases import or run it, however many files away -
    with the chain that names each, by the path a listing prints it as."""
    suites, gates, chains = set(), [], {}
    reached = reach_chains(graph, rel)
    own = _suite_for(_stem(rel))
    if own:
        suites.add(own)
        chains[_suite_path(own)] = [("changed", rel),
                                    ("rule: its own suite", _suite_path(own))]
    for other in sorted(set(reached) | set((rel,))):
        chain = reached.get(other) or [("changed", rel),
                                       ("rule: the changed file itself", other)]
        if _is_suite(other):
            suites.add(other[len(TESTS) + 1:])
        elif _is_runner(other):
            gates.append(TOOL_SELFTEST % (other,))
        else:
            continue
        chains.setdefault(other, chain)
    return suites, gates, chains


def _named_selection(graph, posix):
    """`(suites, tool gates, chains)` for a file under `tests/` that is no module:
    every file naming it as a whole string inside a call (`_scan`'s `named`) - its
    path, or its last segments - and whatever imports or runs that file, as
    `_reached_selection()` reads it. A chain leads with the changed path and the
    file naming it. Nothing naming it: nothing, for the caller to widen over."""
    readers = sorted(set(
        rel for literal, rel in graph["named_by"].get(posixpath.basename(posix), ())
        if posix == literal or posix.endswith("/" + literal)))
    suites, gates, chains = set(), [], {}
    for reader in readers:
        found, tool_gates, found_chains = _reached_selection(graph, reader)
        suites.update(found)
        gates.extend(tool_gates)
        lead = [("changed", posix), ("named by", reader)]
        for target, chain in sorted(found_chains.items()):
            chains.setdefault(target, lead if target == reader else lead + chain[1:])
    return suites, gates, chains


# --- the directory-wide lints ---------------------------------------------------
# A LINT WHOSE SUBJECT IS EVERY `.py` OF A DIRECTORY goes red over a file no edge
# joins to it: a task adds a function the git-path-base rule refuses, its own gate is
# green, it lands, and the red surfaces as "red at base" in an unrelated task's gate,
# stopping that task. So a changed `.py` the lints walk lists the suites proving
# them, in the task's listing too - unlike the other tree scanners, which stay with
# the phase gate's sweep.
#
# WHICH LINTS, AND WHICH SUITES, IS `prove-gates.py`'S ANSWER, never a list kept
# here: a lint is what its `_derived_gates()` derives, its subject is a whole
# directory when its `walks_the_tree()` says so (no required argument, a call to one
# of the shared walks), and the runner that goes red over it is the suite or tool
# its own `TABLE` rows name. A lint added with a row joins the listing by itself,
# and prove-gates' coverage rule refuses a lint with no row.
PROVE_GATES = os.path.join(REPO, "tools", "prove-gates.py")
# The shared walks list `.py` files under a root each lint is handed at runtime,
# which this file cannot evaluate - so the subject is read as every `.py` the reach
# graph reads, a superset of every root those lints default to. A widening, which
# is the direction this file is allowed to be wrong in.
LINT_SUBJECT_DIRS = tuple(_rel(d) + "/" for d in REACH_DIRS)


def in_lint_subject(posix):
    """True for a `.py` under a directory the directory-wide lints walk."""
    return posix.endswith(".py") and posix.startswith(LINT_SUBJECT_DIRS)


# A SUITE WHOSE OWN CASES WALK EVERY SCRIPT'S SOURCE for a rule that is not one of
# `prove-gates.py`'s lints, so nothing derives it and no edge is promised to reach
# it. `tests/test__config.py`'s files-half walk (`_files_half_cases`) convicts any
# function in a script that reads a task's `files` half alone, and it went red only
# at the phase's deferred run, twice, because a task's gate came from import edges.
# Read by the path a listing prints, with the walk each one is for - the reason a
# listing prints. A row whose file is gone, or whose walk the suite no longer
# holds, is refused by `tests/test__affected_tests.py`, so the table cannot go
# stale without a case turning red.
SCRIPT_WALKERS = (
    ("tests/test__config.py", "_files_half_cases",
     "its files-half walk reads every script's source"),
    ("tests/test__manifest_merge.py", "_co_writes",
     "its co-write scan reads every script's source"),
    ("tests/test__locks.py", "_private_reaches",
     "its private-name scan reads every script's and hook's source"),
)
SCRIPTS_PREFIX = _rel(_output.SCRIPTS_DIR) + "/"


def script_walk_suites(posix):
    """`[(suite path, walk), ...]` for a changed path: every `SCRIPT_WALKERS` suite
    when `posix` is a `.py` under the scripts directory, else none. A suite whose
    file is gone is left out, since the sweep refuses a path it does not hold."""
    if not (posix.endswith(".py") and posix.startswith(SCRIPTS_PREFIX)):
        return []
    return [(rel, walk) for rel, _fn, walk in SCRIPT_WALKERS
            if os.path.isfile(os.path.join(REPO, *rel.split("/")))]


def directory_lint_runners():
    """`{runner path: (lint, ...)}` - every suite or tool whose cases prove a lint
    that walks a whole directory, by the path a listing prints it as, each with the
    lints it proves. Derived by `prove-gates.py` (the comment above says how); a
    runner whose file is gone is left out, since the sweep refuses a path it does
    not hold. Loading the prover raising is not caught: a listing that cannot
    answer exits non-zero, and a task's gate widens on that rather than narrowing."""
    prover = _loader.load(PROVE_GATES)
    excused = set(name for name, _why in prover.NOT_A_GATE)
    walking = set()
    for rel, _path, tree in prover._gate_sources():
        walking.update((rel, node.name) for node in tree.body
                       if isinstance(node, ast.FunctionDef)
                       and node.name not in excused
                       and prover.walks_the_tree(node))
    lints = set(name for rel, name in prover._derived_gates()
                if (rel, name) in walking)
    runners = {}
    for row in prover.TABLE:
        if row[0] in lints and os.path.isfile(os.path.join(REPO, *row[5].split("/"))):
            runners.setdefault(row[5], set()).add(row[0])
    return dict((path, tuple(sorted(names))) for path, names in runners.items())


# --- the selection rules ------------------------------------------------------
def _suite_path(name):
    """A suite's repo-relative POSIX path -- what a listing mode prints,
    rather than the bare basename `select()` works in internally."""
    return TESTS.replace(os.sep, "/") + "/" + name


def _all_suite_paths():
    """Every file the runner would collect the cases of, one per line and never
    executed -- the FULL listing `meta.phaseGate.derived.listing.all` records:
    each suite under `tests`, and each tool, repository hook and the harness
    whose own cases the sweep runs (`_is_runner`). Read off `_output.py_files`
    (the same recursive walk `sweep-selftests.py` trusts) rather than a second,
    hand-kept glob; a helper beside the suites is listed only when `_is_runner`
    holds it, and the harness is the one that does.

    THE RELATED LISTING IS A SUBSET OF THIS ONE: it names the tools and hooks a
    change reaches, and the phase gate narrows only to a related listing that is
    strictly smaller than the full one, so a full listing of `tests` alone would
    stop every phase that touched a hook or a tool from narrowing at all."""
    names = sorted(relname for relname, _path in
                   _output.py_files(os.path.join(REPO, TESTS))
                   if os.path.basename(relname).startswith("test"))
    runners = []
    for top in (TESTS, "tools", REPO_HOOKS.rstrip("/")):
        runners.extend(rel for rel in (
            "%s/%s" % (top, relname.replace(os.sep, "/")) for relname, _path in
            _output.py_files(os.path.join(REPO, *top.split("/"))))
            if _is_runner(rel) and not _is_suite(rel))
    return sorted([_suite_path(name) for name in names] + runners)


def _selftest_path(gate):
    """The file a `TOOL_SELFTEST` gate runs the cases of, or None for any other
    gate. Read by splitting the one template rather than by a second pattern, so
    the two cannot come to disagree about the shape."""
    head, tail = TOOL_SELFTEST.split("%s")
    if gate.startswith(head) and gate.endswith(tail) \
            and len(gate) > len(head) + len(tail):
        return gate[len(head):len(gate) - len(tail)]
    return None


def _related_suite_paths(paths, graph=None):
    """The paths `--list-related` prints for `paths` -- the SAME selection
    `select()` already derives: the suites that import or run each path, AND
    every tool or repository hook whose own cases do, which `select()` names as
    a `TOOL_SELFTEST` gate. Widened to the full listing the moment `select()`
    cannot narrow (an unrecognised path, or any other `full` trigger). One path
    per line, never executed -- the contract
    `meta.phaseGate.derived.listing.related` holds, filled into the sweep's
    `{paths}`, which runs a hook or a tool by path the same as a suite.

    A gate of any other shape (the parity check, vitest, a browser gate, plugin
    validation) is a command rather than a file whose cases the sweep runs, so a
    path listing cannot carry it; a task's gate does not get those from here.

    WITHOUT THE TREE SCANNERS but the directory-wide lints' runners: this is the
    listing a task's gate reads, and the gates that run every scanner are the
    phase gate and the per-run sweep."""
    return _related(paths, graph)[0]


def _related(paths, graph):
    """`(listed, chains)`: the related listing, and the chain naming each listed
    path - `related_chains()` without the filter, so a listed path the selection
    names without a chain is absent from `chains` rather than invented."""
    got = _select(paths, graph, False)
    if got["full"]:
        listed = _all_suite_paths()
        posix, why = got["full_why"][0] if got["full_why"] else (None, None)
        if posix is None:
            return listed, {}
        return listed, dict((p, [("changed", posix), ("full set: " + why, p)])
                            for p in listed)
    # A deleted tool still selects its own gate in `--json`, but it has no cases
    # left to run and the sweep refuses a path it does not hold, by name.
    runners = set(p for p in (_selftest_path(g) for g in got["gates"])
                  if p and os.path.isfile(os.path.join(REPO, p)))
    listed = sorted(set(_suite_path(s) for s in got["suites"]) | runners)
    return listed, dict((p, got["chains"][p]) for p in listed if p in got["chains"])


def related_chains(paths, graph=None):
    """For each path `--list-related` prints, the chain from a changed path that
    put it there (`reach_chains()`'s shape) - absent where none is known, which
    `render_why()` reports as an error rather than leaving the line out."""
    return _related(paths, graph)[1]


def render_why(listed, chains):
    """`(exit code, lines)`: one line per listed path, led by that path, then its
    chain - and, for a listed path no chain reaches, a `NO CHAIN` line and exit 1.
    A listing whose reason is unknown is a defect of this file, never a quiet
    line short."""
    lines, missing = [], []
    for path in listed:
        chain = chains.get(path)
        if not chain:
            missing.append(path)
            continue
        hops = [chain[0][1]] + ["%s %s" % (label, rel) for label, rel in chain[1:]]
        lines.append("%s  <=  %s" % (path, " > ".join(hops)))
    for path in missing:
        lines.append("affected: NO CHAIN reaches %s - it is listed and nothing "
                     "here says why" % (path,))
    return (1 if missing else 0), lines


def _once(gates):
    """`gates` with repeats removed, first occurrence kept.

    ORDER-PRESERVING AND APPLIED ONCE AT THE END, rather than a membership test at
    each append. The parity check is reachable from several branches - a sweep
    document, the runner, the comparison itself - so a change touching two of them
    named it twice and `verify.sh` ran it twice, which is a narrowed run paying more
    than it saved. Order is kept because the runner reads this list as its steps and
    a reordered list is a diff nobody asked for.
    """
    seen = set()
    out = []
    for gate in gates:
        if gate not in seen:
            seen.add(gate)
            out.append(gate)
    return out


def select(paths, graph=None, scanners=True):
    """What to run, and why. Returns (suites, gates, reasons, full).

    `graph` is `reach_graph()`'s answer, for a caller asking many questions of one
    tree; absent, it is built here when a `.py` is among the paths. `scanners`
    False leaves out the suites and tools that walk the whole tree unless an edge
    reaches them or they prove a directory-wide lint over a changed `.py`
    (`directory_lint_runners()`) - the task's listing; the reason says where the
    rest run instead."""
    got = _select(paths, graph, scanners)
    return got["suites"], got["gates"], got["reasons"], got["full"]


def _select(paths, graph, scanners):
    """`select()`'s answer as a dict, plus what only `--why-related` reads:
    `chains`, by the path a listing prints, the chain that named each suite and
    tool (`reach_chains()`'s shape; a rule's chain is the changed path and one
    `rule: ...` hop), and `full_why`, the changed path and reason that widened to
    the full set. Recorded at the line that names a suite, so a branch that names
    one without saying why leaves it chainless, and `render_why()` refuses that."""
    suites = set()
    gates = []
    reasons = []
    chains = {}
    full_why = []
    full = False
    touched_py = False
    panel = report = artifacts = vitest = False
    if graph is None and any(_repo_relative(p).endswith(".py")
                             or _repo_relative(p).startswith(TESTS + "/")
                             for p in paths):
        graph = reach_graph()

    def note(target, chain):
        if target not in chains:
            chains[target] = chain

    def by_rule(posix, rule, *names):
        for name in names:
            suites.add(name)
            note(_suite_path(name), [("changed", posix),
                                     ("rule: " + rule, _suite_path(name))])

    def gate_rule(posix, rule, rel):
        gates.append(TOOL_SELFTEST % (rel,))
        note(rel, [("changed", posix), ("rule: " + rule, rel)])

    def by_readers(posix, rule, readers):
        for rel in readers:
            if _is_suite(rel):
                by_rule(posix, rule, rel[len(TESTS) + 1:])
            else:
                gate_rule(posix, rule, rel)

    def widen(posix, why):
        full_why.append((posix, why))

    def reach(posix):
        found, tool_gates, found_chains = _reached_selection(graph, posix)
        suites.update(found)
        gates.extend(tool_gates)
        for target, chain in sorted(found_chains.items()):
            note(target, chain)

    for path in paths:
        posix = _repo_relative(path)
        if refs_reads(posix):
            # Applied to EVERY path rather than added inside four branches by hand,
            # which is how three of them came to disagree about it.
            by_rule(posix, "_refs reads this path", "test__refs.py")
        if captured_surface(posix):
            by_rule(posix, "the screenshots record this surface's source digest",
                    "test__refs.py")
            reasons.append("%s - the committed screenshots record each surface's "
                           "source digest, so test__refs.py goes red until they are "
                           "re-captured (`%s`)" % (posix, CAPTURE_REMEDY))
        # THE PROSE SCANS, and they are applied to every path for the same reason.
        # Their sets are derived now - every `.py` this repo keeps for
        # `prose_number_claims()`, every `.md` for `doc_prose_numbers()` - so the
        # extension decides which suite reads the file, and NOTHING about which
        # directory it sits in does. Written as a branch on the directory (the
        # root-prose rule below used to be the whole of it), this file would
        # under-select for exactly the files the widening was for: a count added to
        # a `commands/*.md` or to a `tests/` docstring selected neither suite.
        #
        # THE `.py` HALF IS THE TREE SCANNERS, added once after the loop. It named one
        # suite here by hand, and the scan had moved to another module with its own
        # suite, so a style fault in any `.py` turned a suite red that no narrowed run
        # selected. The scanners are now read off the shared walks (`reach_graph()`).
        if posix.endswith(".py"):
            touched_py = True
        if posix.endswith(".md"):
            by_rule(posix, "_deps reads every .md", "test__deps.py")
        if posix == WORKFLOW:
            # THE WORKFLOW IS NO SWEEP DOCUMENT any more - every job is one verify.sh
            # call - but it is what the slice rule holds against `verify.sh --list`,
            # and the tools whose own cases read it go red when it moves.
            gates.append(PARITY)
            for rel in WORKFLOW_READERS:
                gate_rule(posix, "its own cases read the workflow", rel)
            reasons.append("%s - the workflow, so the slice rule and the cases "
                           "that read it are re-checked" % (posix,))
            continue
        if posix in SWEEP_DOCS:
            by_rule(posix, "a sweep document, read by _deps", "test__deps.py")
            # EVERY sweep document, not only the workflow. Some of them are parity
            # SIDES and the workflow was the only one selecting the check, so editing
            # `CONTRIBUTING.md` - a side long before this - narrowed to a run that
            # skipped the comparison while the reason line below said the gate set had
            # been re-checked. The parity sides are a subset of these documents plus
            # `verify.sh`, which the tools/ branch already covers, so selecting on the
            # whole set is a WIDENING - the direction this file is allowed to be wrong
            # in - and it buys not keeping a copy of which documents are sides.
            gates.append(PARITY)
            reasons.append("%s - a sweep document, so the sweep-shape rule and the "
                           "gate set are re-checked" % (posix,))
            continue
        if posix.startswith("docs/screenshots/"):
            reasons.append("%s - a committed PNG, checked by eye and never by a "
                           "gate" % (posix,))
            continue
        if posix.endswith((".md", ".txt")) and "/" not in posix:
            # Root prose. The `.md` half is already selected above, along with
            # every other `.md` in the tree; what this branch still owns is `.txt`
            # and the `continue` that says a root document needs nothing else.
            by_rule(posix, "root prose, linted by _deps", "test__deps.py")
            reasons.append("%s - root prose, linted by _deps" % (posix,))
            continue
        if posix.startswith(TESTS.replace(os.sep, "/") + "/"):
            if posix.endswith(".py"):
                # A suite is its own selection; a helper beside the suites (the
                # harness, a shared fixture) is no suite at all, and was named as
                # one here. Either way what imports or runs it goes red with it.
                if _is_suite(posix):
                    by_rule(posix, "the changed suite itself", posix[len(TESTS) + 1:])
                reach(posix)
                reasons.append("%s - its own cases, plus every suite and tool that "
                               "imports or runs it" % (posix,))
                continue
            # A fixture: what names it inside a call, and whatever imports or
            # runs that. Named by nothing, it is read through a path this graph
            # cannot spell - a glob, a name read at runtime - so everything.
            found, tool_gates, found_chains = _named_selection(graph, posix)
            if not found and not tool_gates:
                full = True
                widen(posix, "a file under tests/ no call names")
                reasons.append("%s - a file under tests/ that no suite, tool or "
                               "hook names inside a call, so what reads it is "
                               "unknown and the full set is selected" % (posix,))
                continue
            suites.update(found)
            gates.extend(tool_gates)
            for target, chain in sorted(found_chains.items()):
                note(target, chain)
            reasons.append("%s - a fixture: every suite and tool naming it inside a "
                           "call, plus every one that imports or runs those"
                           % (posix,))
            continue
        if posix.startswith("plugins/audit/scripts/ui/"):
            # Assembled surfaces: the part belongs to a page, not to a module.
            # EVERY ui part selects vitest, whichever surface it belongs to: those
            # suites test the shared helpers and the per-surface logic alike, they
            # cost about as much as starting node, and under-selecting here is the
            # failure this whole file is written to avoid.
            vitest = True
            if "/panel" in posix:
                panel = True
                by_rule(posix, "a panel part", "test__panel_page.py",
                        "test__panel_ui.py", "test_panel_server.py")
                reasons.append("%s - a panel part, so the panel is reassembled"
                               % (posix,))
            if "/report" in posix:
                report = artifacts = True
                by_rule(posix, "a report part", "test_render_report.py",
                        "test__report_page.py")
                reasons.append("%s - a report part, so the report is reassembled"
                               % (posix,))
            if "/shared" in posix:
                panel = report = artifacts = True
                by_rule(posix, "a part both surfaces share", "test__panel_page.py",
                        "test_render_report.py")
                reasons.append("%s - shared by BOTH surfaces" % (posix,))
            continue
        if posix.endswith(".py") and posix.startswith("plugins/audit/"):
            touched_py = True
            base = os.path.basename(posix)[:-3]
            reach(posix)
            reasons.append("%s - its suite plus every suite and tool that imports "
                           "or runs it, however many files away" % (posix,))
            if base in ("_ui_theme", "_output"):
                panel = report = artifacts = True
                reasons.append("%s - both surfaces read it" % (posix,))
            if base.startswith("_report") or base.startswith("_usage"):
                report = artifacts = True
            if base.startswith("_panel"):
                panel = True
            continue
        if posix == "plugins/audit/.claude-plugin/plugin.json":
            full = True
            widen(posix, "the version is in every rendered artifact")
            reasons.append("%s - the version is embedded in every rendered "
                           "artifact, so nothing here is unaffected" % (posix,))
            continue
        if posix.startswith("plugins/audit/commands/") or \
                posix.startswith("plugins/audit/skills/") or \
                posix.startswith("plugins/audit/agents/"):
            # The plugin's PRODUCT prose. No browser gate renders it, but `_refs`
            # checks every path it names still exists and `plugin validate` checks
            # its frontmatter, so those two are the whole answer. Left unrecognised
            # this selected the full set - correct but expensive, and these are
            # among the most frequently edited files in the tree.
            by_rule(posix, "plugin prose, read by _refs and _deps", "test__refs.py",
                    "test__deps.py")
            # `tools/measure-context.py` holds the bytes of each of these against
            # a ceiling, so a sentence added here is a breach no suite above sees.
            gate_rule(posix, "its bytes are measured against a context ceiling",
                      "tools/measure-context.py")
            gates.append("claude plugin validate plugins/audit")
            reasons.append("%s - plugin prose: path references and frontmatter, "
                           "no rendered surface" % (posix,))
            continue
        if posix.startswith("plugins/audit/README.md"):
            by_rule(posix, "the plugin README, read by _refs and _deps",
                    "test__refs.py", "test__deps.py")
            reasons.append("%s - the plugin README, read by _refs and _deps"
                           % (posix,))
            continue
        if posix.startswith(LINTS) and posix.endswith(".py"):
            # A LINT MODULE IS NO TOOL, though it sits under `tools/`: its cases are
            # a suite beside the rest and it is `MIGRATED`, so the tool arm below
            # answered "no rule matches" for the two files that used to take the
            # plugin `.py` arm. Same selection as that arm: its own suite, every
            # suite and tool that imports or runs it, and the tree scanners.
            reach(posix)
            reasons.append("%s - a lint module: its suite plus every suite and tool "
                           "that imports or runs it" % (posix,))
            continue
        if posix.startswith("tools/"):
            # THE TOOL'S OWN CASES FIRST, and outside the chain below rather than as
            # another arm of it: what a tool is a gate FOR and whether it has a suite
            # are two questions, and answering them in one chain is what left the
            # sweep runner - the one file every other suite is run BY - selectable
            # only through an arm written for it by name.
            own = posix.endswith(".py") and posix not in MIGRATED
            # Whether this file already has its own answer above the chain below:
            # its own cases, or the suite its cases moved to. The gap line at the
            # end of the chain is for a file with neither.
            answered = own
            if posix in MIGRATED:
                # A DEVELOPMENT MODULE UNDER `tools/` THAT ISN'T A LINT (a demo
                # generator, a benchmark): its cases are a suite in `tests/`, named
                # for it with the hyphens read as underscores, and the sweep never
                # runs the file itself.
                suite = _suite_for(os.path.basename(posix)[:-3].replace("-", "_"))
                if suite:
                    by_rule(posix, "the suite its cases moved to", suite)
                    answered = True
                    reasons.append("%s - a development module: its suite %s"
                                   % (posix, suite))
            if own:
                gate_rule(posix, "a tool, so its own cases run", posix)
                reasons.append("%s - a tool, so its own cases run" % (posix,))
            if posix.endswith(".py"):
                # ...and every suite and tool that imports or runs it: a tool is a
                # module to whatever loads it, and a suite driving the runner or the
                # selector goes red with them.
                reach(posix)
            if "capture-screenshots" in posix or posix.startswith("tools/ui-checks/"):
                # `ui-checks/` holds the concerns that moved OUT of the panel gate
                # and are imported back into it, so editing one edits the gate. They
                # matched nothing here and fell to the line below, which said no
                # suite covered them while the panel gate ran them on every full run.
                panel = True
                reasons.append("%s - the panel gate, or a part it imports"
                               % (posix,))
            elif "check-report-interactive" in posix:
                report = True
                reasons.append("%s - the report gate itself" % (posix,))
            elif posix.startswith("tools/ui-tests/"):
                vitest = True
                reasons.append("%s - a vitest suite, so vitest runs" % (posix,))
            elif posix.endswith(("verify.sh", "gate-parity.py")):
                # Editing either side of the gate set is exactly the change that
                # breaks parity between them, so the check that compares them runs.
                gates.append(PARITY)
                reasons.append("%s - part of the gate set, so gate parity is "
                               "re-checked" % (posix,))
                if not own:
                    # The parity tool's OWN cases cut shell functions out of the
                    # runner by name and run them under a POSIX sh - an edge by path
                    # no import graph shows, and one the parity check above, which
                    # is not `--selftest`, never exercises. The tool itself takes
                    # its own cases through `own`.
                    gate_rule(posix, "the parity tool's cases run functions cut "
                              "out of it", PARITY_TOOL)
                    reasons.append("%s - the parity tool's own cases run functions "
                                   "cut out of it, so they run" % (posix,))
            elif not answered:
                # SAID AS A PROPERTY OF THIS FILE, not of the tool. It read "a tool
                # no suite covers", which is a claim about the tool - and it was
                # false for every `.py` here and for `ui-checks/` besides. What is
                # true is that nothing above matched, and a reader deciding whether
                # to trust a narrowed run needs to be told which of the two they got.
                reasons.append("%s - NO RULE HERE MATCHES IT, so nothing was "
                               "selected for it. That is this selector's gap and "
                               "not a statement that the file is uncovered"
                               % (posix,))
            continue
        if posix.startswith("examples/") or posix.startswith("docs/"):
            artifacts = True
            reasons.append("%s - a rendered artifact" % (posix,))
            continue
        if posix.startswith(CHANGELOG_DIR):
            by_readers(posix, "a recorded reader of changelog.d/", CHANGELOG_READERS)
            gates.append(CHANGELOG_GATE)
            reasons.append("%s - a changelog fragment: the runners recorded reading "
                           "changelog.d/ and the fragment lint" % (posix,))
            continue
        if posix == PROJECT_CONFIG:
            by_readers(posix, "a recorded reader of the project config",
                       CONFIG_READERS)
            reasons.append("%s - the project config: the runners recorded reading "
                           "it or the .claude/ tree" % (posix,))
            continue
        if posix.startswith(REPO_HOOKS) and posix.endswith(".py"):
            reach(posix)
            by_readers(posix, "a recorded reader of .claude/hooks/",
                       HOOKS_TREE_READERS)
            reasons.append("%s - a repository hook: its own cases, every suite and "
                           "tool that imports or runs it, and the runners recorded "
                           "listing .claude/hooks/" % (posix,))
            continue
        full = True
        widen(posix, "no rule here recognises it")
        reasons.append("%s - UNRECOGNISED, so the full set is selected rather "
                       "than a guess" % (posix,))

    first_py = next((_repo_relative(p) for p in paths
                     if _repo_relative(p).endswith(".py")), None)
    linted = next((_repo_relative(p) for p in paths
                   if in_lint_subject(_repo_relative(p))), None)
    if linted is not None:
        # Whatever `scanners` says: the task's listing owes these as well.
        for rel, lints in sorted(directory_lint_runners().items()):
            rule = "a directory-wide lint walks it (%s)" % (", ".join(lints),)
            if _is_suite(rel):
                by_rule(linted, rule, rel[len(TESTS) + 1:])
            else:
                gate_rule(linted, rule, rel)
        reasons.append("%s - a .py the directory-wide lints walk, so the suites "
                       "proving those lints are included (`prove-gates.py` "
                       "derives them)" % (linted,))
    walked = next((_repo_relative(p) for p in paths
                   if script_walk_suites(_repo_relative(p))), None)
    if walked is not None:
        # Whatever `scanners` says, as with the lints above: the walk goes red over
        # a function in a script no import edge joins to the suite.
        for rel, walk in script_walk_suites(walked):
            by_rule(walked, walk, rel[len(TESTS) + 1:])
            reasons.append("%s - a script, and %s: %s walks it, so that suite is "
                           "included whether or not an edge reaches it"
                           % (walked, walk, rel))
    if touched_py and scanners:
        for rel in graph["scanners"]:
            if _is_suite(rel):
                by_rule(first_py, "walks the whole tree", rel[len(TESTS) + 1:])
            else:
                gate_rule(first_py, "walks the whole tree", rel)
        reasons.append("a .py changed, so every suite and tool that walks the tree "
                       "through a shared walk is included - editing one file turns "
                       "those red without touching them")
    elif touched_py:
        reasons.append("a .py changed; the other suites and tools that walk the "
                       "whole tree are left out unless they reach it by an edge - `%s`, "
                       "the phase gate's sweep and verify.sh's per-run tier, runs "
                       "every one of them (`--list-scanners` prints them)" % (SWEEP,))
    if touched_py:
        if graph["broken"]:
            # A file the graph could not parse is a file whose edges it does not
            # know, so what reaches through it is unknown too.
            full = True
            widen(first_py, "%s would not parse" % (", ".join(graph["broken"]),))
            reasons.append("%s - would not parse, so what it reaches is unknown "
                           "and the full set is selected" % (", ".join(graph["broken"]),))
    if vitest:
        gates.append(VITEST)
    if artifacts:
        gates.append(ARTIFACTS)
    if report:
        for doc in REPORT_DOCS:
            gates.append(REPORT_GATE % (doc,))
    if panel:
        gates.append(PANEL_GATE)
    return {"suites": sorted(suites), "gates": _once(gates), "reasons": reasons,
            "full": full, "chains": chains, "full_why": full_why}


# --- the CLI entry point -------------------------------------------------------
def main(argv):
    # THE LISTING MODES FIRST, and returned from before anything below
    # touches git or the `--json`/`--base` flags: two are the contract
    # `derive-phase-gate.py`'s `meta.phaseGate.derived.listing` reads --
    # one path per line, nothing executed -- the third prints the tree
    # scanners the same way, and none asks what changed, so none needs
    # `changed_files()` or a git repo at all.
    if "--list-all" in argv:
        for path in _all_suite_paths():
            print(path)
        return 0
    if "--list-related" in argv:
        i = argv.index("--list-related")
        for path in _related_suite_paths(argv[i + 1:]):
            print(path)
        return 0
    if "--list-scanners" in argv:
        for path in reach_graph()["scanners"]:
            print(path)
        return 0
    if "--why-related" in argv:
        i = argv.index("--why-related")
        listed, chains = _related(argv[i + 1:], None)
        rc, lines = render_why(listed, chains)
        for line in lines:
            print(line)
        return rc

    base = "HEAD"
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    if "--base" in argv:
        i = argv.index("--base")
        base = argv[i + 1] if len(argv) > i + 1 else "HEAD"
        argv = argv[:i] + argv[i + 2:]
    explicit = [a for a in argv if not a.startswith("-")]

    paths = changed_files(base, explicit)
    if paths is None:
        print("affected: cannot read git, so the full set is the only honest answer")
        return 2
    if not paths:
        print("affected: nothing changed against %s" % (base,))
        return 0

    suites, gates, reasons, full = select(paths)
    if full:
        if as_json:
            print(json.dumps({"full": True, "reasons": reasons}, indent=1))
        else:
            print("affected: FULL SET required")
            for r in reasons:
                print("  " + r)
        return 2

    if as_json:
        print(json.dumps({"full": False, "suites": suites, "gates": gates,
                          "reasons": reasons, "changed": paths}, indent=1))
        return 0
    print("affected: %d changed path(s) against %s" % (len(paths), base))
    for r in reasons:
        print("  " + r)
    print("")
    print("run:")
    for s in suites:
        print("  python3 %s/%s --selftest" % (TESTS.replace(os.sep, "/"), s))
    for g in gates:
        print("  " + g)
    if not suites and not gates:
        print("  (nothing - no check covers what changed)")
    return 0


# What `measure-affected-miss.py` recorded over a run of recent task commits: per
# commit, the label of the case that holds it, the commit, the files it changed, and
# every suite a planted fault in those files turned red while this selection left it
# out. Copied from the measurement's JSON, so the case reads no file outside the tree.
#
# THE LATEST MEASUREMENT ADDED NO ROW. The replay recorded at `TEXT_RESOLVERS`, on
# 2026-11-18 over fb61b6b8..c56ea741 (its command is there), found no miss for this
# selection as it stood nor for the narrowed reading, so there was nothing to copy in.
# The rows below stay: each is a suite this selection once left out, and the case
# reading them is what keeps it selected. A measurement that finds misses adds its
# rows here, with its date and command.
MEASURED_MISSES = (
    ("a18a", "4805f994",
     ("plugins/audit/scripts/governance/_runner_output.py",
      "plugins/audit/scripts/governance/stamp-verification.py",
      "tests/test__runner_output.py",
      "tests/test_stamp_verification.py",),
     ("tests/test__claude_home.py",
      "tests/test__filed_returns.py",
      "tests/test__output_lints.py",
      "tests/test__panel_composition.py",
      "tests/test__proc_group.py",
      "tests/test_audit_lookup.py",
      "tests/test_audit_task.py",
      "tests/test_commit_task_work.py",
      "tests/test_derive_phase_gate.py",
      "tests/test_drive_phase.py",
      "tests/test_full_gate.py",
      "tests/test_gen_demo_manifest.py",
      "tests/test_run_test_gate.py",)),
    ("a18b", "d33730d6",
     ("tests/test_drive_phase.py",),
     ("tests/test__output_lints.py",)),
    ("a18c", "5536cf07",
     ("plugins/audit/scripts/governance/drive-phase.py",
      "tests/test_drive_phase.py",),
     ("tests/test__filed_returns.py",
      "tests/test__invariants.py",
      "tests/test__output_lints.py",
      "tests/test_detect_plan_skip.py",
      "tests/test_stamp_verification.py",
      "tools/stream-cost.py",)),
    ("a18d", "e4bd0447",
     ("plugins/audit/scripts/governance/drive-phase.py",
      "tests/test_drive_phase.py",),
     ("tests/test__filed_returns.py",
      "tests/test__invariants.py",
      "tests/test__output_lints.py",
      "tests/test_detect_plan_skip.py",
      "tests/test_stamp_verification.py",
      "tools/stream-cost.py",)),
    ("a18e", "67d0e3dc",
     ("plugins/audit/scripts/governance/drive-phase.py",
      "tests/test_drive_phase.py",
      "tools/check-committed-pii.py",),
     ("tests/test__filed_returns.py",
      "tests/test__invariants.py",
      "tests/test__journal_io.py",
      "tests/test__output_lints.py",
      "tests/test_detect_plan_skip.py",
      "tests/test_stamp_verification.py",
      "tools/stream-cost.py",)),
    ("a18f", "d1e8d994",
     ("plugins/audit/scripts/status/_doctor_policy.py",
      "plugins/audit/scripts/status/_skill_places.py",
      "tests/test__doctor_policy.py",
      "tests/test__skill_places.py",),
     ("tests/test__doctor_report.py",
      "tests/test__help_lints.py",
      "tests/test__output_lints.py",
      "tests/test_audit_doctor.py",
      "tests/test_drive_phase.py",
      "tests/test_run_agent_session.py",)),
    ("a18g", "c3ebab8a",
     ("plugins/audit/scripts/governance/run-agent-session.py",
      "plugins/audit/scripts/status/_doctor_policy.py",
      "plugins/audit/scripts/status/_skill_places.py",
      "tests/test__doctor_policy.py",
      "tests/test__skill_places.py",
      "tests/test_run_agent_session.py",
      "tools/lints/_deps.py",),
     ("tests/test__doctor_report.py",
      "tests/test__help_lints.py",
      "tests/test__output_lints.py",
      "tests/test_audit_doctor.py",
      "tests/test_commit_task_work.py",
      "tests/test_derive_phase_gate.py",
      "tools/affected.py",
      "tools/gate-parity.py",
      "tools/prove-gates.py",)),
    ("a18h", "587e2871",
     ("plugins/audit/scripts/governance/drive-phase.py",
      "plugins/audit/scripts/governance/run-agent-session.py",
      "tests/test_drive_phase.py",
      "tests/test_run_agent_session.py",),
     ("tests/test__filed_returns.py",
      "tests/test__invariants.py",
      "tests/test__output_lints.py",
      "tests/test_detect_plan_skip.py",
      "tests/test_stamp_verification.py",
      "tools/stream-cost.py",)),
    ("a18i", "88892397",
     ("plugins/audit/scripts/governance/_scoped_commit.py",
      "plugins/audit/scripts/governance/drive-phase.py",
      "tests/test__scoped_commit.py",
      "tests/test_drive_phase.py",),
     ("tests/test__doctor_hygiene.py",
      "tests/test__doctor_trail.py",
      "tests/test__evidence_io.py",
      "tests/test__evidence_view.py",
      "tests/test__filed_returns.py",
      "tests/test__help_lints.py",
      "tests/test__invariants.py",
      "tests/test__output_lints.py",
      "tests/test__status_facts.py",
      "tests/test_audit_doctor.py",
      "tests/test_audit_status.py",
      "tests/test_audit_task.py",
      "tests/test_bench_report.py",
      "tests/test_close_phase.py",
      "tests/test_commit_task_work.py",
      "tests/test_detect_plan_skip.py",
      "tests/test_full_gate.py",
      "tests/test_gen_demo_manifest.py",
      "tests/test_gen_demo_usage.py",
      "tests/test_guard_bash_writes.py",
      "tests/test_panel_server.py",
      "tests/test_render_report.py",
      "tests/test_run_test_gate.py",
      "tests/test_stamp_verification.py",
      "tests/test_verify_invariants.py",
      "tools/check-git-pipeline.py",
      "tools/check-rendered-artifacts.py",
      "tools/stream-cost.py",)),
    ("a18j", "794aa0d8",
     ("plugins/audit/scripts/governance/_scoped_commit.py",
      "plugins/audit/scripts/manifest/_manifest_io.py",
      "tests/test__scoped_commit.py",
      "tests/test_audit_task.py",
      "tests/test_commit_task_work.py",
      "tests/test_drive_phase.py",),
     ("tests/test__output_lints.py",)),
    ("a18k", "990bfa8c",
     ("tests/_harness.py",
      "tools/gate-parity.py",
      "tools/sweep-selftests.py",),
     ("tests/test__output_lints.py",)),
    ("a18l", "5101bd4d",
     ("plugins/audit/scripts/governance/drive-phase.py",
      "tests/test_drive_phase.py",),
     ("tests/test__filed_returns.py",
      "tests/test__invariants.py",
      "tests/test__output_lints.py",
      "tests/test_detect_plan_skip.py",
      "tests/test_stamp_verification.py",
      "tools/stream-cost.py",)),
    ("a18m", "17563b1b",
     ("plugins/audit/scripts/governance/run-agent-session.py",
      "tests/test_run_agent_session.py",),
     ("tests/test__output_lints.py",
      "tests/test_drive_phase.py",)),
    # The release hooks reach `_manifest_io` and its siblings through a directory
    # assembled from literal pieces and put on `sys.path`, and name plugin files
    # through joins of literal pieces held in module constants.
    ("a18n", "d36d84e8",
     ("plugins/audit/scripts/governance/drive-phase.py",
      "plugins/audit/scripts/manifest/_manifest_phases.py",
      "plugins/audit/scripts/manifest/_manifest_vocab.py",
      "plugins/audit/scripts/manifest/audit-task.py",
      "tests/test__manifest_phases.py",
      "tests/test__manifest_vocab.py",
      "tests/test_drive_phase.py",),
     (".claude/hooks/arm-release-bypass.py",
      ".claude/hooks/guard-release.py",)),
    ("a18o", "0b856d0c",
     ("plugins/audit/scripts/git/_worktrees.py",
      "plugins/audit/scripts/governance/drive-phase.py",
      "tests/test__worktrees.py",
      "tests/test_drive_phase.py",
      "tools/lints/_deps.py",),
     (".claude/hooks/arm-release-bypass.py",
      ".claude/hooks/guard-release.py",)),
    ("a18p", "862b4941",
     ("plugins/audit/scripts/git/_worktrees.py",
      "plugins/audit/scripts/git/manage-worktrees.py",
      "plugins/audit/scripts/governance/drive-phase.py",
      "tests/test__worktrees.py",
      "tests/test_drive_phase.py",
      "tests/test_manage_worktrees.py",
      "tools/lints/_deps.py",),
     (".claude/hooks/arm-release-bypass.py",
      ".claude/hooks/guard-release.py",)),
    # A suite reaching this file through a join of a non-literal root and literal
    # pieces, and through the commands a document it reads that way records.
    ("a18q", "a1891691",
     ("tools/affected.py",
      "tools/measure-affected-miss.py",),
     ("tests/test_derive_phase_gate.py",)),
)
# Suites that measurement named which the tree has since retired. Built rather than
# written, because a `.py` path under `tools/` that names no file is what
# `_refs.tool_basename_drift()` reports.
RETIRED_MISSES = tuple("tests/%s.%s" % (stem, "py") for stem in (
    "test_commit_audit_state", "test_commit_manifest_index"))


# --- selftest -----------------------------------------------------------------
# THIS FILE USED TO SAY IT NEEDED NONE: "its answers are checked by running the full
# set it defers to". That is false in the one direction that matters. A selector that
# UNDER-selects is invisible to the full set, because nobody runs the full set to
# check the selector - they run the narrowed set and believe it. The docstring above
# says under-selection is worse than no selector at all; these are what hold it.
#
# LABELS READ DOWN IN ORDER, and a case added beside its topic takes a LETTER
# suffix rather than the next free number - `a3b` next to `a3`, not `a14` at the
# bottom of the file's numbering. The label set was `a0 a1 a2 a3 a14 a4 a5 a12 a6
# ... a10 a13 a11` and the next free label was therefore not discoverable by
# reading, which is how the first attempt at fixing this collided with `a5`. `_harness.run()`
# now catches a collision by name, so this is about a reader's next label rather
# than about a proof - and it is a convention on purpose, not a lint: a suite
# that groups its cases by topic is right to, and a rule demanding one global
# ascending sequence would forbid exactly that.
def _cases(check):
    # ONE GRAPH FOR EVERY QUESTION BELOW: building it parses every `.py` the sweep
    # can reach, and each case asks about the same tree.
    graph = reach_graph()

    def sel(*paths):
        suites, gates, _why, full = select(list(paths), graph)
        return {"suites": suites, "gates": gates, "full": full}

    def why(*paths):
        """The reason lines alone, joined - what a reader of a narrowed run gets."""
        _suites, _gates, reasons, _full = select(list(paths), graph)
        return " | ".join(reasons)

    yml = ".github/workflows/ci.yml"
    dotted = sel(yml)
    undotted = sel("github/workflows/ci.yml")
    check("a0 the workflow is what the slice rule holds against the runner, so it "
          "narrows to the refs pins, the parity check and the cases of every tool "
          "that reads it by path, instead of demanding everything: %r" % (dotted,),
          (not dotted["full"])
          and "test__refs.py" in dotted["suites"]
          and PARITY in dotted["gates"]
          and all(TOOL_SELFTEST % (rel,) in dotted["gates"]
                  for rel in WORKFLOW_READERS))

    check("a1 THE PAIR: the same path with and without its leading dot give "
          "OPPOSITE answers. `lstrip(\"./\")` strips CHARACTERS, so it ate the "
          "dot and BOTH were the full set - asserting the dotted one alone "
          "would pass on the broken version too (%r vs %r)"
          % (dotted["full"], undotted["full"]),
          dotted["full"] is False and undotted["full"] is True)

    check("a2 ...while a leading `./` IS a prefix and is stripped, so the two "
          "spellings of one path select the same thing",
          sel("./tools/verify.sh") == sel("tools/verify.sh"))

    contributing = sel("CONTRIBUTING.md")
    check("a3 a root document that is a `_refs` SURFACE selects the refs pins. "
          "It selected only test__deps.py before, so a path rotting inside it "
          "went unchecked by every narrowed run: %r" % (contributing,),
          "test__refs.py" in contributing["suites"])

    claude = sel("CLAUDE.md")
    png = sel("docs/screenshots/panel.png")
    check("a3b THE PAIR: a root document that describes the gate set selects the "
          "parity check, and a path that does not describe it does not. Only "
          "the workflow selected it, so editing either document narrowed to a "
          "run that skipped the comparison - while the reason line claimed the "
          "gate set had been re-checked: %r / %r / %r"
          % (claude["gates"], contributing["gates"], png["gates"]),
          PARITY in claude["gates"]
          and PARITY in contributing["gates"]
          and PARITY not in png["gates"])

    both = sel("CLAUDE.md", "CONTRIBUTING.md", "tools/gate-parity.py")
    check("a3c ...and a gate three of those branches all reach is named ONCE. "
          "COUNTED rather than found: every sweep document appends the parity "
          "check and so does the comparison itself, so a change touching two of "
          "them made the narrowed run pay for it twice and `in` could not see "
          "it: %r" % (both["gates"],),
          both["gates"].count(PARITY) == 1)

    report_part = sel("plugins/audit/scripts/ui/report/areas.js")
    check("a3d THE SECOND DIRECTION, and it looks vacuous on purpose: a dedup "
          "that collapsed DIFFERENT gates is the other way to be wrong, and the "
          "report documents are separate runs. One gate per document, and the "
          "count comes from the list rather than from a number typed here: %r"
          % (report_part["gates"],),
          len([g for g in report_part["gates"]
               if g.startswith("node tools/check-report")]) == len(REPORT_DOCS))

    # THE PARITY TOOL'S OWN CASES cut shell functions out of the runner by name
    # and run them, so a change to the runner alone owes them - and the parity
    # check by itself (no `--selftest`) runs none of them. Asked of the CLI as
    # well as of the function, because the printed listing is what a derived
    # task or phase gate reads.
    parity_cases = TOOL_SELFTEST % (PARITY_TOOL,)
    runner = sel("tools/verify.sh")
    listed = subprocess.run(
        [sys.executable, os.path.join(REPO, "tools", "affected.py"),
         "--list-related", "tools/verify.sh"],
        cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    printed = listed.stdout.decode("utf-8", "replace").splitlines()
    check("a3e a change to the runner alone selects the parity tool's own cases, "
          "beside the parity check, and `--list-related` prints the tool's path: "
          "gates %r, listing exit %r %r"
          % (runner["gates"], listed.returncode, printed),
          (not runner["full"]) and PARITY in runner["gates"]
          and parity_cases in runner["gates"]
          and listed.returncode == 0 and PARITY_TOOL in printed)

    # THE SECOND DIRECTION: the over-fire mutation is the cases riding on every
    # path that selects the parity check. A sweep document selects that check
    # through another branch, and a shell tool beside the runner falls to the
    # same tools/ branch; neither runs a function of the runner.
    doc = sel("CLAUDE.md")
    shell_tool = sel("tools/redfirst.sh")
    check("a3f THE PAIR: a path that is not the runner does not pull the parity "
          "tool's cases in - a document that selects the parity check, and a "
          "shell tool beside the runner: %r / %r"
          % (doc["gates"], shell_tool["gates"]),
          PARITY in doc["gates"]
          and parity_cases not in doc["gates"]
          and parity_cases not in shell_tool["gates"]
          and PARITY_TOOL not in _related_suite_paths(
              ["CLAUDE.md", "tools/redfirst.sh"], graph))

    surfaces = [sfc for sfc, _m in _refs.SURFACES]
    reached = [sfc for sfc in surfaces if refs_reads(sfc.replace(os.sep, "/"))]
    check("a4 the surface rule is DERIVED from _refs, not copied: every one of "
          "its %d entries answers True. A hand-kept copy is what let three "
          "branches disagree about this" % (len(surfaces),),
          len(reached) == len(surfaces) and len(surfaces) > 8)

    check("a5 ...and it says False for a path _refs does not read, so a4 is a "
          "rule rather than a function that returns True",
          refs_reads("node_modules/vitest/index.js") is False)

    # Both paths are under `docs/`, which is NOT a `_refs` surface, so the extension
    # is the whole difference between them. A pair inside a surface would prove
    # nothing: everything there already answered True. The False half was
    # `docs/index.html` until the version-stamp rule started reading that page, which
    # is exactly the way a pair like this is supposed to go stale: loudly, in the
    # case, and not in the selector.
    check("a5b a document nowhere near the pinned list selects the refs pins now, "
          "because the published-fetch rule reads every document of its formats "
          "the repo keeps - and a non-document beside it still does not, so this is "
          "an extension rule and not a widening to everything",
          refs_reads("docs/design/audit-concurrency-report.md") is True
          and refs_reads("docs/screenshots/panel-blocks.png") is False)

    check("a6 AN UNRECOGNISED PATH SELECTS EVERYTHING. This is the safety the "
          "whole file rests on; if it ever narrowed, every other case here "
          "would still pass and the selector would quietly be wrong",
          sel("some/unknown/place.xyz")["full"] is True)

    every = _all_suite_paths()

    def listed(path):
        return _related_suite_paths([path], graph)

    frag = "changelog.d/P1.1-x.fixed.md"
    frag_sel, frag_listed = sel(frag), listed(frag)
    near_frag = sel("changelog.dx/P1.1-x.fixed.md")
    check("rd1 a changelog fragment lists exactly the runners recorded reading "
          "changelog.d/ and selects the fragment lint, not the whole tree (%d of "
          "%d listed) - and a sibling directory one letter off still selects "
          "everything: %r" % (len(frag_listed), len(every), frag_listed),
          frag_listed == sorted(CHANGELOG_READERS)
          and "tools/release.py" in frag_listed
          and CHANGELOG_GATE in frag_sel["gates"] and not frag_sel["full"]
          and near_frag["full"] is True
          and CHANGELOG_GATE not in near_frag["gates"])

    cfg_listed = listed(PROJECT_CONFIG)
    near_cfg = sel(PROJECT_CONFIG + ".bak")
    check("rd2 the project config lists exactly the runners recorded reading it "
          "or the .claude/ tree, not the whole tree - and a backup beside it "
          "still selects everything: %r" % (cfg_listed,),
          cfg_listed == sorted(CONFIG_READERS)
          and "tools/gate-parity.py" in cfg_listed
          and not sel(PROJECT_CONFIG)["full"] and near_cfg["full"] is True)

    hook = ".claude/hooks/guard-release.py"
    hook_listed = listed(hook)
    near_hook = sel(REPO_HOOKS + "notes" + ".txt")
    check("rd3 a repository hook lists its own cases, the sweep runner and the "
          "hooks-tree readers, not the whole tree (%d of %d) - and a text file "
          "beside it still selects everything: %r"
          % (len(hook_listed), len(every), hook_listed),
          not sel(hook)["full"]
          and hook_listed.count(hook) == 1
          and "tools/sweep-selftests.py" in hook_listed
          and set(HOOKS_TREE_READERS) <= set(hook_listed)
          and len(hook_listed) < len(every)
          and near_hook["full"] is True)

    unknown_listed = listed("some/unknown/place.xyz")
    check("rd4 a path no rule matches still lists every suite and runner: %d of %d"
          % (len(unknown_listed), len(every)),
          unknown_listed == every and len(every) > len(frag_listed))

    tables = CHANGELOG_READERS + CONFIG_READERS + HOOKS_TREE_READERS
    gone = sorted(set(r for r in tables if not os.path.isfile(os.path.join(REPO, r))))
    check("rd5 every runner the recorded-reader tables name exists, so a deleted "
          "one goes red here rather than being listed to a sweep that refuses it: "
          "%r" % (gone,),
          gone == [] and len(set(tables)) > 0)

    ui = sel("plugins/audit/scripts/ui/panel/core.js")
    check("a7 a panel part selects the JavaScript unit tests AND the panel "
          "browser gate - vitest ran only in CI before, so a ui change could "
          "reach a push with none of its suites having run: %r" % (ui["gates"],),
          VITEST in ui["gates"] and PANEL_GATE in ui["gates"]
          and not ui["full"])

    tests = sel("tools/ui-tests/parse.test.mjs")
    check("a8 a vitest suite selects vitest and nothing else: %r" % (tests,),
          tests["gates"] == [VITEST])

    runner = sel("tools/sweep-selftests.py")
    check("a9 the runner every other suite is run BY selects its own cases - "
          "nothing else can vouch for it: %r" % (runner["gates"],),
          any("sweep-selftests.py --selftest" in g
              for g in runner["gates"]))

    # THE FIXTURE IS A TOOL THE OLD BRANCH HAD NO ARM FOR, which is what tells the
    # two versions apart: the runner above was selectable by a rule written for it
    # BY NAME, so a case pointed at it passes on the version that covers one file
    # and on the version that covers the directory alike.
    bench = sel("tools/bench-hooks.py")
    check("a9b THE PAIR: every other tool selects its own cases too. A change to "
          "one was classified 'a tool no suite covers' and the narrowed run "
          "skipped exactly the cases that change owed - so `verify.sh --affected` "
          "on any tool change ran none of them: %r" % (bench["gates"],),
          TOOL_SELFTEST % ("tools/bench-hooks.py",) in bench["gates"]
          and not bench["full"])

    check("a9c ...and the line a reader gets when nothing matches is a statement "
          "about THIS FILE, not about the file it was handed. The pair is what "
          "makes it a rule rather than a rewording: a shell script no arm matches "
          "still says so, and a tool that IS covered never reaches that line - "
          "which is the case that fails if it becomes unconditional: %r"
          % (why("tools/redfirst.sh"),),
          "selector's gap" in why("tools/redfirst.sh")
          and "selector's gap" not in why("tools/bench-hooks.py"))

    imported = sel("tools/ui-checks/responsive.mjs")
    check("a9d a part the panel gate IMPORTS selects the panel gate. These moved "
          "out of `capture-screenshots.mjs` and are imported back into it, so the "
          "full run drives them on every panel screenshot while the narrowed run "
          "reported them as covered by nothing: %r" % (imported["gates"],),
          PANEL_GATE in imported["gates"] and not imported["full"])

    py = sel("plugins/audit/scripts/_output.py")
    check("a10 a .py selects its own suite plus every suite that lints the whole "
          "tree, because editing one file turns those red without touching "
          "them (%d suites)" % (len(py["suites"]),),
          "test__output.py" in py["suites"]
          and "test__deps.py" in py["suites"] and not py["full"])

    lint = sel("tools/lints/_deps.py")
    lint_why = why("tools/lints/_deps.py")
    check("a10a a lint module under tools/lints is selected like the plugin `.py` "
          "it used to be - its own suite, the suites that import it by name, and "
          "the suites that lint the whole tree - and is NOT left in the tool arm's "
          "'no rule here matches it' gap, which is where a migrated file under "
          "tools/ fell: %r" % (lint["suites"],),
          "test__deps.py" in lint["suites"]
          and "test__panel_paths.py" in lint["suites"]
          and "test__output.py" in lint["suites"]
          and "NO RULE HERE MATCHES" not in lint_why and not lint["full"]
          and "test__refs.py" in sel("tools/lints/_refs.py")["suites"])

    # Read off the table the sweep and the coverage rule read, so a tool added
    # to it is asked about here without a row in this file.
    dev_tools = sorted(_output_lints.posix_rel(p, REPO)
                       for _k, p in _output_lints.DEV_FILES)
    dev_wrong = []
    for rel in dev_tools:
        own_suite = _suite_for(os.path.basename(rel)[:-3].replace("-", "_"))
        text = why(rel)
        if ("NO RULE HERE MATCHES" in text or own_suite is None
                or own_suite not in sel(rel)["suites"]):
            dev_wrong.append((rel, own_suite, text))
    check("a10e a top-level tool whose cases live in tests/ is answered by its "
          "own suite, and is never ALSO told no rule here matches it - the two "
          "lines would contradict each other: %d tool(s), wrong %r"
          % (len(dev_tools), dev_wrong),
          dev_tools != [] and dev_wrong == [])
    # THE TWIN, for the mutation that silences the gap line everywhere: a file
    # under tools/ that no arm reads is still told so.
    gap = why("tools/redfirst.sh")
    check("a10f ...and a file under tools/ no arm reads is still told no rule "
          "here matches it: %r" % (gap,),
          "NO RULE HERE MATCHES" in gap)

    page = sel("docs/demo-large.html")
    check("a10b a published report selects the version-stamp rule as well as the "
          "byte comparison. The stamp is the claim the page makes about which "
          "release it came from, and until it was read by a suite the only "
          "thing that could notice a stale one was a re-render: %r" % (page,),
          "test__refs.py" in page["suites"]
          and ARTIFACTS in page["gates"] and not page["full"])

    # A NARROWED RUN IS A BEFORE-COMMIT RUN, so the byte comparison it selects must
    # not ask what HEAD carries: before the commit exists that arm is red for every
    # change that re-renders a page, the correct one included. The no-flag spelling
    # asks both arms, which is the shape this case exists to refuse.
    _art = [g.split() for g in page["gates"]
            if "tools/check-rendered-artifacts.py" in g]
    check("a10c ...and the byte comparison it selects asks the fresh render ONLY "
          "(`--before-commit`), never what HEAD carries - a narrowed run happens "
          "before the commit it would be comparing against: %r" % (_art,),
          len(_art) == 1
          and _art[0][:2] == ["python3", "tools/check-rendered-artifacts.py"]
          and _art[0][2:] == ["--before-commit"])

    shot = sel("docs/screenshots/panel-blocks.png")
    check("a11 a committed PNG selects no gate and does NOT widen - 'nothing "
          "covers this' is a real answer here, and it is not spelled the same "
          "way as 'I could not tell': %r" % (shot,),
          shot["gates"] == [] and not shot["full"])

    # THE PROSE SCANS ARE DERIVED, so what selects them is the EXTENSION and never
    # the directory. Both paths below are ones whose OWN branch answered
    # completely and correctly for everything except this, which is why the rule
    # had to be applied to every path rather than added inside those branches -
    # the same reasoning the `refs_reads()` line at the top of `select()` carries.
    #
    # Measured, not guessed: these are the two files where each half of this bug
    # was found, and they were also the two that selected the wrong side of this. Anything under
    # `plugins/audit/commands/` or `tests/` was already covered by another branch.
    doc = sel("plugins/audit/scripts/ui/report-css/README.md")
    check("a14 a `.md` whose branch answers about a RENDERED surface still "
          "selects the document scan - this one carries a part count per "
          "assembled surface, and reassembling the report says nothing about "
          "whether the count is still true: %r" % (doc,),
          "test__deps.py" in doc["suites"] and not doc["full"])

    tool = sel("tools/prove-gates.py")
    check("a15 ...and a `.py` under tools/ selects the `.py` scan, whatever its "
          "own branch decided. `tools/` holds the sweep runner, the parity check "
          "and the mutation table, every one of which talks about counts, and "
          "its branch used to end in 'a tool no suite covers': %r" % (tool,),
          "test__output.py" in tool["suites"] and not tool["full"])

    def _run_lines(argv):
        """stdout from `main(argv)`, split into non-blank lines -- what a
        caller of `--list-related`/`--list-all` actually reads, captured
        rather than read off an internal return value."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exit_code = main(argv)
        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        return lines, exit_code

    # A module nothing else imports or runs, so the listing is narrower than the
    # full one and a17's comparison means something: `_output.py` is reached by
    # every suite through the harness, and its listing IS the full one.
    narrow = "plugins/audit/scripts/manifest/migrate-json-encoding.py"
    related_lines, related_exit = _run_lines(["--list-related", narrow])
    scanner_suites = [_suite_path(rel[len(TESTS) + 1:])
                      for rel in graph["scanners"] if _is_suite(rel)]
    scanner_tools = [rel for rel in graph["scanners"] if not _is_suite(rel)]
    reached_suites = set(_suite_path(s) for s in _reached_selection(graph, narrow)[0])
    pushed = select([narrow], graph)
    pushed_paths = set(_suite_path(s) for s in pushed[0]) | (
        set(_selftest_path(g) for g in pushed[1]) - set((None,)))
    # The directory-wide lints' runners join a task's listing for any `.py` they
    # walk, so they are no blanket scanner here (the dogfood case in
    # `tests/test__affected_tests.py` holds that they are listed), and so do the
    # suites walking every script's source.
    lint_runners = set(directory_lint_runners()) | set(
        rel for rel, _walk in script_walk_suites(narrow))
    blanket_all = set(graph["scanners"]) - reached_by(graph, narrow) - lint_runners
    check("a16 `--list-related` with a scripts/ module prints the suites and the "
          "tool and hook selftests the narrowed run selects for it, less the "
          "tree scanners nothing reaches it through and no directory-wide lint "
          "proves, one path per line, and runs "
          "no suite -- the EXIT CODE is 0 and nothing but paths came out: %r"
          % (related_lines,),
          related_exit == 0
          and set(related_lines) == pushed_paths - blanket_all
          and _suite_path("test_migrate_json_encoding.py") in related_lines)
    # Assembled, because `_refs` reads a module filename written under `tools/`
    # as a reference to a file that must exist.
    fixture = "tools/x." + "py"
    probe = (TOOL_SELFTEST % (fixture,), PARITY, VITEST, TOOL_SELFTEST % ("",))
    check("a16a a `TOOL_SELFTEST` gate reads back as the file it runs, and a "
          "command gate - the parity check, vitest, an empty path - as none: %r"
          % ([_selftest_path(g) for g in probe],),
          [_selftest_path(g) for g in probe] == [fixture, None, None, None])
    gone = "tools/no-such-tool-here." + "py"
    gone_lines, gone_exit = _run_lines(["--list-related", gone])
    check("a16e a deleted tool selects its own gate in the narrowed run, but the "
          "listing a task's gate hands the sweep leaves it out - it has no cases "
          "left and the sweep refuses a path it does not hold: gate %r, listed %r"
          % (TOOL_SELFTEST % (gone,) in select([gone], graph)[1],
             [p for p in gone_lines if p == gone]),
          gone_exit == 0 and TOOL_SELFTEST % (gone,) in select([gone], graph)[1]
          and gone not in gone_lines)

    # --- the tree scanners: once per phase and on push, in a task's gate only
    # --- by an edge or as a directory-wide lint's runner ---
    # The listing above is what a task's gate reads; the narrowed run below is what
    # `verify.sh --affected` and the miss measurement read, and it keeps every
    # scanner. A scanner that imports or runs the module by an edge is selected
    # for that edge like any other suite, so only the rest - the ones the blanket
    # rule alone brought in - must be gone, and there have to be some.
    reaching = reached_suites & set(scanner_suites)
    blanket = sorted(set(scanner_suites) - reaching - lint_runners)
    in_listing = sorted(s for s in blanket if s in related_lines)
    pushed_gates = set(pushed[1])
    check("a16b A TASK CHANGING ONE .py SELECTS NO TREE SCANNER for being one: the "
          "listing a task's gate reads names none that reach the module by no "
          "edge, while the narrowed run `verify.sh --affected` takes still names "
          "every one - so the two readings are told apart, and dropping the "
          "scanners everywhere is red here too. Blanket scanners in the listing "
          "%r; scanners reaching the fixture by an edge %r; suites %d and tools %d "
          "derived" % (in_listing, sorted(reaching), len(scanner_suites),
                       len(scanner_tools)),
          blanket and scanner_tools and not in_listing
          and set(scanner_suites) <= pushed_paths
          and all(TOOL_SELFTEST % (t,) in pushed_gates for t in scanner_tools))

    def _tool_module(name, filename):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(REPO, "tools", filename))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    swept = set(_tool_module("affected_sweep", "sweep-selftests.py").sweep_files(REPO))
    tiers, tier_problem = _tool_module("affected_parity",
                                       "gate-parity.py").verify_list(REPO)
    per_run = [step for name in (tiers or {}).get("order", ())
               if tiers["tiers"][name] == "per-run"
               for step in tiers["commands"][name]]
    scanner_lines, scanner_exit = _run_lines(["--list-scanners"])
    check("a16c ...AND EVERY SCANNER STILL RUNS: the phase listing (`--list-all`) "
          "carries every scanner suite, the unscoped sweep - the phase gate's "
          "`selftests` and verify.sh's per-run tier - runs every scanner, suite "
          "or tool, and `--list-scanners` prints exactly the derived set. Missing "
          "from the full listing %r; not swept %r; per-run unscoped sweep %r (%s); "
          "--list-scanners exit %r"
          % (sorted(set(scanner_suites) - set(_all_suite_paths())),
             sorted(set(graph["scanners"]) - swept), SWEEP in per_run,
             tier_problem or "listed", scanner_exit),
          set(scanner_suites) <= set(_all_suite_paths())
          and set(graph["scanners"]) <= swept
          and tiers is not None and SWEEP in per_run
          and scanner_exit == 0 and scanner_lines == graph["scanners"])
    full_lines, full_exit = _run_lines(["--list-all"])
    runners_swept = set(p for p in swept if _is_runner(p))
    check("a16d THE FULL LISTING IS EVERY FILE THE SWEEP RUNS THE CASES OF - "
          "suites, tools and repository hooks - so a related listing naming a "
          "hook or a tool stays a subset of it, which is the only shape the "
          "phase gate narrows to. Swept runners missing %r; listed but not "
          "swept %r; hooks listed %d; exit %r"
          % (sorted(runners_swept - set(full_lines)),
             sorted(set(full_lines) - swept),
             len([p for p in full_lines if p.startswith(REPO_HOOKS)]), full_exit),
          full_exit == 0 and set(full_lines) == runners_swept
          and any(p.startswith(REPO_HOOKS) for p in full_lines)
          and any(p.startswith("tools/") for p in full_lines))

    unknown_lines, unknown_exit = _run_lines(
        ["--list-related", "some/unknown/place.xyz"])
    check("a17 `--list-related` with a path it does not recognise prints the "
          "FULL suite list -- the same widening `select()` already carries "
          "for an unrecognised path, never an empty or a narrowed one: %r"
          % (unknown_lines,),
          unknown_exit == 0
          and sorted(unknown_lines) == _all_suite_paths()
          and len(unknown_lines) > len(related_lines))

    # THE HISTORY, NOT A RULE. Each row is a commit `measure-affected-miss.py` planted
    # a fault in, the files it changed, and the suites that went red under the fault
    # while this file's selection for those files left them out. The rows are the
    # measurement's own data, carried inline so the case needs no file outside the
    # tree; a rule written to pass them would be a list of instances, so the fix is
    # judged by the rows rather than shaped by them.
    def covers(paths, suite):
        """Read the selection the way the measurement does: the full set covers
        everything, a suite under `tests/` is named by basename, any other suite only
        by the gate that asks for its own cases."""
        suites, gates, _why, full = select(list(paths), graph)
        if full:
            return True
        if suite.startswith(TESTS + "/"):
            return os.path.basename(suite) in suites
        return TOOL_SELFTEST % (suite,) in gates

    for label, sha, changed, missed in MEASURED_MISSES:
        left = [s for s in missed if not covers(changed, s)]
        check("%s the selection for commit %s's changed files names every suite the "
              "measurement saw go red without being selected; left out: %r"
              % (label, sha, left),
              not left)

    retired = [s for s in RETIRED_MISSES if os.path.exists(os.path.join(REPO, s))]
    check("a18z a missed suite left out of the rows above is one the tree no longer "
          "holds - and if it comes back it belongs in a row, so its return is red "
          "here rather than silently unchecked: %r" % (retired,),
          not retired and len(RETIRED_MISSES) > 0)

    leaf = "plugins/audit/scripts/manifest/migrate-json-encoding.py"
    leaf_sel = sel(leaf)
    every = _all_suite_paths()
    check("a19 THE OTHER DIRECTION: a module nothing imports, runs or reads by name "
          "outside its own suite still narrows - widening every row above to the "
          "full set would pass them all and select nothing. Selected %d suites of "
          "the %d the full set runs" % (len(leaf_sel["suites"]), len(every)),
          not leaf_sel["full"]
          and "test_migrate_json_encoding.py" in leaf_sel["suites"]
          and len(leaf_sel["suites"]) < len(every))

    # --- a path assembled from literal pieces is read as the literal it spells ---
    # Each shape is run through the graph's own per-file reading in every directory
    # whose `.py` is development code, so a reading added for one directory and
    # not the others is red here. The target is a stem the fixture names; `known`
    # holds it, the way the real graph's set of files would.
    # Assembled, because `_refs` reads every module filename written under `tools/`
    # as a reference to a file that must exist, and these name none.
    probe = "probe." + "py"
    dev_homes = ("tests/test_" + probe, "tools/" + probe, REPO_HOOKS + probe)
    target = "close-phase"

    def edges_of(rel, source):
        tree = ast.parse(source)
        imports, runs, unknown = _file_edges(rel, _scan(tree, _py_constants(tree)),
                                             set((target, "_config")), set())
        return {"runs": runs, "unknown": unknown}

    def reads_in_every_home(source):
        return dict((rel, target in edges_of(rel, source)["runs"]) for rel in dev_homes)

    joined = reads_in_every_home(
        "import os, subprocess, sys\n"
        "def go(root):\n"
        "    subprocess.run([sys.executable, os.path.join(\n"
        "        root, 'plugins', 'audit', 'scripts', 'git', 'close-phase' + '.py')])\n")
    check("a20 a script reached through `os.path.join` of literal pieces - a "
          "non-literal root first, the name itself assembled - is read as the path "
          "it spells, in a hook exactly as in a suite and a tool: %r" % (joined,),
          all(joined.values()))

    held = reads_in_every_home(
        "import os, subprocess, sys\n"
        "CLOSE_REL = 'plugins/audit/scripts/git/' + 'close-phase' + '.py'\n"
        "def go(root):\n"
        "    subprocess.run([sys.executable, os.path.join(root, CLOSE_REL)])\n")
    check("a20b ...and the same path held in a module-level constant, assembled "
          "where no call is open, is read where the constant is used: %r" % (held,),
          all(held.values()))

    # Built with `+` where no call is open, so nothing reads the path where it is
    # defined: only a constant resolved through the earlier ones names it at all.
    chained = reads_in_every_home(
        "import os, subprocess, sys\n"
        "GIT_REL = 'plugins/audit/scripts/' + 'git/'\n"
        "STEM = 'close-phase'\n"
        "CLOSE_REL = GIT_REL + STEM + '.py'\n"
        "def go(root):\n"
        "    subprocess.run([sys.executable, os.path.join(root, CLOSE_REL)])\n")
    check("a20c ...and a constant built out of earlier constants: %r" % (chained,),
          all(chained.values()))

    unused = reads_in_every_home(
        "CLOSE_REL = 'plugins/audit/scripts/git/' + 'close-phase' + '.py'\n")
    check("a20d THE OTHER DIRECTION: a constant no call ever uses names nothing - "
          "reading every assembled string as a reach would select through a "
          "sentence, which is what the development-code rule exists to refuse: %r"
          % (unused,),
          not any(unused.values()))

    shipped = edges_of(
        "plugins/audit/hooks/" + probe,
        "import os\nimport _config\n"
        "SCRIPT_REL = os.path.join('git', 'close-phase' + '.py')\n"
        "def go():\n    return _config.find_script(SCRIPT_REL)\n")
    check("a20e a shipped hook resolving a script through a constant assembled "
          "from pieces names that script, rather than reading as a target computed "
          "at runtime (which widens to every module under scripts/): %r"
          % (shipped,),
          target in shipped["runs"] and shipped["unknown"] is False)

    # A document a suite reads by an assembled path is a node too: the commands it
    # records are what the suite can run - `test_derive_phase_gate.py` runs the
    # listing commands `CONTRIBUTING.md` records, which name this file.
    doc_read = _scan(ast.parse(
        "import os\ndef go(root):\n"
        "    return open(os.path.join(root, 'CONTRIBUTING' + '.md')).read()\n"), {})
    doc_piece = _scan(ast.parse(
        "import os\ndef go(tmp):\n"
        "    return os.path.join(tmp, 'docs', 'CONTRIBUTING' + '.md')\n"), {})
    doc_plus = _scan(ast.parse(
        "def go():\n    return open('CONTRIBUTING' + '.md').read()\n"), {})
    check("a20f a document read through a join of literal pieces, or a bare `+` of "
          "them, is recorded by the path they spell, and a piece of a join is never "
          "read on its own as a path from the repository root: %r / %r / %r"
          % (sorted(doc_read.get("docs", ())), sorted(doc_plus.get("docs", ())),
             sorted(doc_piece.get("docs", ()))),
          sorted(doc_read.get("docs", ())) == ["CONTRIBUTING.md"]
          and sorted(doc_plus.get("docs", ())) == ["CONTRIBUTING.md"]
          and sorted(doc_piece.get("docs", ())) == ["docs/CONTRIBUTING.md"])

    # The edge itself, through the graph's per-file reading with the document's
    # commands handed in, and the two ways it must NOT fire: a shipped module naming
    # a document (text, not a run), and a document spelled in another case than the
    # one the repository keeps.
    listed = _doc_command_stems("CONTRIBUTING.md") or set()
    doc_src = ("import os, subprocess\n"
               "def go(root):\n"
               "    return open(os.path.join(root, 'CONTRIBUTING.md')).read()\n")
    doc_tree = ast.parse(doc_src)
    doc_scan = _scan(doc_tree, _py_constants(doc_tree))
    by_doc = {"CONTRIBUTING.md": listed}
    suite_runs = _file_edges("tests/test_" + probe, doc_scan, set(("affected",)),
                             set(), by_doc)[1]
    product_runs = _file_edges("plugins/audit/scripts/" + probe, doc_scan,
                               set(("affected",)), set(), by_doc)[1]
    check("a20g a suite reading a document by an assembled path reaches the scripts "
          "the document's commands run - `CONTRIBUTING.md` records this file's "
          "listing commands - while shipped code naming the same document reaches "
          "nothing, and a case-folded spelling of a kept document is not that "
          "document: suite %r, shipped %r" % (sorted(suite_runs), sorted(product_runs)),
          "affected" in listed and suite_runs == set(("affected",))
          and product_runs == set()
          and _doc_command_stems("contributing.md") is None)

    # --- why a listed file is listed --------------------------------------------
    # A chain is the list of hops from a changed path to the listed file: it opens
    # with `("changed", <path>)`, every graph hop is an edge the graph holds (an
    # import, or a run from a file that is not a suite), and a rule hop - a listing
    # that comes from a rule rather than from the graph - is the last hop and comes
    # straight after the changed path. Checked against `graph` here, not against
    # the explainer's own reading, so a chain that names an edge nobody holds fails.
    def _hop_real(prev, label, nxt):
        if label == "imported by":
            return nxt in graph["imported_by"].get(_stem(prev), ())
        if label == "run by":
            return not _is_suite(prev) and nxt in graph["run_by"].get(_stem(prev), ())
        return False

    def _chain_problems(paths, listed, chains):
        bad = sorted(set(listed) ^ set(chains))
        for target, chain in sorted(chains.items()):
            if not chain or chain[0][0] != "changed" or chain[0][1] not in paths \
                    or chain[-1][1] != target:
                bad.append(target)
                continue
            for at in range(1, len(chain)):
                label, nxt = chain[at]
                if label in ("imported by", "run by"):
                    ok = _hop_real(chain[at - 1][1], label, nxt)
                else:
                    ok = label.startswith(("rule: ", "full set: ")) \
                        and at == 1 and at == len(chain) - 1
                if not ok:
                    bad.append(target)
                    break
        return bad

    why_sets = (("plugins/audit/scripts/governance/drive-phase.py",),
                ("plugins/audit/scripts/status/_doctor_policy.py",),
                ("tests/test_drive_phase.py",),
                ("plugins/audit/hooks/guard-secrets-read.py", "CONTRIBUTING.md"))
    why_bad, deep = {}, 0
    for paths in why_sets:
        listed = _related_suite_paths(list(paths), graph)
        chains = related_chains(list(paths), graph)
        deep += sum(1 for chain in chains.values() if len(chain) > 2)
        problems = _chain_problems(paths, listed, chains)
        if problems:
            why_bad[paths[0]] = problems[:5]
    check("a21 every file the related listing names has a chain from a changed path, "
          "each graph hop an import or a run the graph holds and each rule hop the "
          "single step after the changed path - and some chain is longer than one "
          "hop, so the graph half is read at all: bad %r, multi-hop chains %d"
          % (why_bad, deep), not why_bad and deep > 0)

    def _fx(stem):
        # Assembled: `_refs` requires every `.py` name written under tools/ to exist.
        return stem + "." + "py"

    fx_x, fx_y = "tests/" + _fx("test_x"), "tests/" + _fx("test_y")
    one = [("changed", _fx("x")), ("rule: its own cases", fx_x)]
    rc_gap, gap_lines = render_why([fx_x, fx_y], {fx_x: one})
    rc_all, all_lines = render_why([fx_x], {fx_x: one})
    check("a21b a listed file no chain reaches is an error, named, never an "
          "omission: exit %r over %r - and, the other direction, a listing every "
          "chain covers exits 0 with one line per listed file: exit %r over %r"
          % (rc_gap, gap_lines, rc_all, all_lines),
          rc_gap == 1 and any("NO CHAIN" in line and fx_y in line
                              for line in gap_lines)
          and not any(line.startswith(fx_y + " ") for line in gap_lines)
          and rc_all == 0 and len(all_lines) == 1
          and all_lines[0].startswith(fx_x + " "))

    unknown = ["Makefile"]
    full_listed = _related_suite_paths(unknown, graph)
    full_chains = related_chains(unknown, graph)
    check("a21c a full-set widening is a chain too: every file of the full listing "
          "is reached by the one rule that widened, said as such - %d listed, %d "
          "chained, %r" % (len(full_listed), len(full_chains),
                           _chain_problems(tuple(unknown), full_listed,
                                           full_chains)[:3]),
          full_listed == _all_suite_paths()
          and not _chain_problems(tuple(unknown), full_listed, full_chains)
          and all(c[-1][0].startswith("full set: ") for c in full_chains.values()))

    # A product file spelling a script's path into text does not run it; one handing
    # the same path to an argv list does. Both halves, because a reading that drops
    # every resolver call passes the first alone and the old reading the second.
    names = dict(("@%s@" % (k,), repr(_fx("sp_" + k))) for k in ("a", "b", "c"))

    def _src(text):
        for token, name in names.items():
            text = text.replace(token, name)
        return text

    spelled_src = _src(
        "import shlex\nimport _loader\n"
        "def hint():\n"
        "    return 'python3 %s restore' % (shlex.quote(_loader.script_path(@a@)),)\n"
        "def prompt():\n"
        "    return PROMPT % {'script': _loader.script_path(@b@)}\n"
        "def quoted():\n"
        "    script = shlex.quote(_loader.script_path(@c@))\n"
        "    return script\n"
        "def computed():\n"
        "    return 'python3 %s' % (shlex.quote(_loader.script_path(NAMES[KEY])),)\n")
    run_src = _src("import subprocess, sys\nimport _loader\n"
                   "def go():\n"
                   "    subprocess.run([sys.executable, _loader.script_path(@a@)])\n")
    known = set(("sp_a", "sp_b", "sp_c", "_loader"))
    product = "plugins/audit/scripts/governance/" + _fx("sp_probe")
    sp_tree, run_tree = ast.parse(spelled_src), ast.parse(run_src)
    _i, sp_runs, sp_unknown = _file_edges(
        product, _scan(sp_tree, _py_constants(sp_tree)), known, set())
    _i, run_runs, run_unknown = _file_edges(
        product, _scan(run_tree, _py_constants(run_tree)), known, set())
    check("a21e a script path quoted or formatted into text - a printed command, a "
          "prompt - is no run, and neither is a computed one spelled that way, while "
          "the same path in an argv list still is: spelled %r unknown %r, argv %r "
          "unknown %r" % (sorted(sp_runs), sp_unknown, sorted(run_runs), run_unknown),
          sp_runs == set() and sp_unknown is False
          and run_runs == set(("sp_a",)) and run_unknown is False)

    # THE EDGE OF THE SPELLED READING, one side per case, so a widening of either
    # turns its own case red. Only `shlex.quote` and a `%` operand make text: a `%`
    # operand that is another call wrapping the resolver hands the path to that
    # call, and a `+` joins it to a string some caller may still run.
    def _runs_of(text):
        tree = ast.parse(_src(text))
        _i, runs, unknown = _file_edges(
            product, _scan(tree, _py_constants(tree)), known | set(("sp_d", "sp_e")),
            set())
        return runs, unknown

    names["@d@"], names["@e@"] = repr(_fx("sp_d")), repr(_fx("sp_e"))
    wrapped_runs, wrapped_unknown = _runs_of(
        "import os\nimport _loader\n"
        "def wrapped():\n"
        "    return 'python3 %s' % (os.path.realpath(_loader.script_path(@d@)),)\n")
    check("a21f a percent-format operand that is another call wrapping the resolver is still a "
          "run - the call, not the format, receives the path: runs %r unknown %r"
          % (sorted(wrapped_runs), wrapped_unknown),
          wrapped_runs == set(("sp_d",)) and wrapped_unknown is False)
    joined_runs, joined_unknown = _runs_of(
        "import _loader\n"
        "def joined():\n"
        "    return 'python3 ' + _loader.script_path(@e@)\n")
    check("a21g an operator other than percent is still a run - only a percent format "
          "spells the path into text: runs %r unknown %r"
          % (sorted(joined_runs), joined_unknown),
          joined_runs == set(("sp_e",)) and joined_unknown is False)

    def _cli(*argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(list(argv))
        return rc, buf.getvalue().splitlines()

    doc = "CONTRIBUTING.md"
    rc_list, list_lines = _cli("--list-related", doc)
    rc_why, why_lines = _cli("--why-related", doc)
    check("a21d `--why-related` prints one line per file `--list-related` prints, "
          "led by that file, and the listing itself keeps its shape - one existing "
          "path per line and nothing else: list %r, why %r"
          % (list_lines, why_lines),
          rc_list == 0 and rc_why == 0 and list_lines
          and all(os.path.isfile(os.path.join(REPO, p)) for p in list_lines)
          and len(why_lines) == len(list_lines)
          and [w.split(" ", 1)[0] for w in why_lines] == list_lines)

    # A TEST RUNNER STOPS A RUN EDGE. A plugin module a lint names reached the
    # sweep, the harness that runs the sweep, and so every suite importing the
    # harness; the listing of one module was the whole tree.
    every = _all_suite_paths()
    every_suite = [p for p in every if _is_suite(p)]
    decide = "plugins/audit/scripts/governance/_decide.py"
    decide_listed = _related_suite_paths([decide], graph)
    check("a22 a plugin module lists its own suite and its importers' suites and "
          "not the whole tree: %d listed of %d, own %r, importer's %r"
          % (len(decide_listed), len(every), "tests/test__decide.py" in decide_listed,
             "tests/test__trail_audit.py" in decide_listed),
          "tests/test__decide.py" in decide_listed
          and "tests/test__trail_audit.py" in decide_listed
          and len(decide_listed) * 4 < len(every) * 3)

    PY = "." + "py"           # assembled: `_refs` reads a written basename as a file
    toy = {"imported_by": {"m": set([('lib/a' + PY)]), "a": set([('tests/test_a' + PY)]),
                           "lint": set(["tools/sweep-selftests.py"]),
                           "_harness": set([('tests/test_x' + PY)])},
           "run_by": {"m": set([('tools/lint' + PY)]),
                      "sweep-selftests": set(["tests/_harness.py"])}}
    toy_chains = reach_chains(toy, ('lib/m' + PY))
    toy_direct = dict(toy, imported_by=dict(toy["imported_by"],
                                            m=set([('lib/a' + PY), "tests/_harness.py"])))
    direct_chains = reach_chains(toy_direct, ('lib/m' + PY))
    check("a22b a suite importing the changed module through code under test is "
          "reached, a suite importing only the harness that runs the sweep is not, "
          "and the same suite is reached once the harness imports the module: "
          "through a run %r, through an import %r"
          % (sorted(toy_chains), sorted(direct_chains)),
          ('tests/test_a' + PY) in toy_chains and ('tests/test_x' + PY) not in toy_chains
          and "tools/sweep-selftests.py" in toy_chains
          and "tests/_harness.py" in toy_chains
          and ('tests/test_x' + PY) in direct_chains
          and direct_chains[('tests/test_x' + PY)][-2] == ("imported by",
                                                       "tests/_harness.py"))

    through = {}
    for changed in (decide, "plugins/audit/scripts/_fmt.py",
                    "plugins/audit/scripts/governance/_locks.py"):
        chains = related_chains([changed], graph)
        through[changed] = sorted(
            target for target, chain in chains.items() if _is_suite(target)
            and any(label == "run by" and hop in TEST_RUNNERS
                    for label, hop in chain[1:]))
    check("a22c no suite listed for a plugin module is reached by a run edge into "
          "a test runner: %r" % (dict((k, v[:3]) for k, v in through.items()),),
          len(through) == 3 and not any(through.values()))

    sweep_listed = set(_related_suite_paths(["tools/sweep-selftests.py"], graph))
    sweep_chain = reach_chains(graph, "tools/sweep-selftests.py").get(HARNESS)
    apart = "tools/count-ui-pins.py"
    apart_listed = _related_suite_paths([apart], graph)
    check("a22e a change to the sweep lists the harness's own selftest among the "
          "runnable targets, and `reach_chains` reaches it by the run edge into the "
          "runner; a tool the sweep neither imports nor runs lists neither: sweep "
          "listed %r, chain %r, %s listed %r"
          % (HARNESS in sweep_listed, sweep_chain, apart, HARNESS in apart_listed),
          _is_runner(HARNESS) and HARNESS in sweep_listed
          and sweep_chain is not None and sweep_chain[-1] == ("run by", HARNESS)
          and HARNESS not in apart_listed
          and HARNESS not in reach_chains(graph, apart))

    harness_listed = set(_related_suite_paths(["tests/_harness.py"], graph))
    check("a22d a change to the harness every suite imports still lists every "
          "suite: %d of %d, missing %r"
          % (len(harness_listed & set(every_suite)), len(every_suite),
             sorted(set(every_suite) - harness_listed)[:5]),
          len(every_suite) > 50 and set(every_suite) <= harness_listed)

    dyn_tree = ast.parse(
        "import importlib\nfrom . import sib\nfrom .near import thing\n"
        "importlib.import_module('dyn.part')\n__import__('dun')\n"
        "importlib.import_module(computed)\n")
    dyn_scan = _scan(dyn_tree, _py_constants(dyn_tree))
    dyn = (dyn_scan["imports"], dyn_scan["loads"])
    check("a22f a relative import - by its module, or by each name when it names "
          "none - is an import, and a module `importlib.import_module` or "
          "`__import__` names by a literal is a load, each read by its first "
          "component; a name computed at runtime is not guessed: %r" % (dyn,),
          dyn == (set(("importlib", "sib", "near")), set(("dyn", "dun"))))

    # The fixture paths are assembled from a local, which the graph cannot spell:
    # written whole, this file would name them inside a call and read as one more
    # reader of each.
    ext = ".txt"
    fixture = "tests/fixtures/maestro/console-failed" + ext
    opened = sel(fixture)
    check("a22g a fixture selects the suite naming it inside a call - "
          "test__runner_output.py hands `console-failed.txt` to the helper that "
          "opens it - and does not widen: %r" % (opened,),
          "test__runner_output.py" in opened["suites"] and not opened["full"]
          and related_chains([fixture], graph).get(
              "tests/test__runner_output.py", [None, None])[1]
          == ("named by", "tests/test__runner_output.py"))
    unnamed = sel("tests/fixtures/nothing-names-this" + ext)
    tail = sel("tests/fixtures/maestro/failed" + ext)
    check("a22h THE PAIR: a file under tests/ no call names widens to the full "
          "set, and a string ending in its name without a separator before it "
          "(`console-failed.txt` for `failed.txt`) does not name it - %r / %r"
          % (unnamed["full"], tail["full"]),
          unnamed["full"] is True and tail["full"] is True)

    # `_scan` walks `_children`, not `ast.iter_child_nodes`. Over every node of
    # this file: the same children in the same order but for the leaves, and a
    # left-out leaf has no fields, so it carries nothing any branch reads.
    with open(os.path.abspath(__file__), encoding="utf-8") as fh:
        nodes = list(ast.walk(ast.parse(fh.read())))
    reordered = sorted(set(
        type(n).__name__ for n in nodes if _children(n) != [
            c for c in ast.iter_child_nodes(n) if not isinstance(c, _LEAVES)]))
    left = set(type(c) for n in nodes for c in ast.iter_child_nodes(n)
               if not any(c is k for k in _children(n)))
    check("a22i `_children` names each node's children as `ast.iter_child_nodes` "
          "does, in its order, less the leaves - over %d nodes, differing at %r"
          % (len(nodes), reordered), len(nodes) > 1000 and not reordered)
    check("a22j every node the walk leaves out has no fields, so no branch of "
          "`_scan` can read one; and some are left out: %r"
          % (sorted(c.__name__ for c in left),),
          left and all(not c._fields for c in left))


def _selftest():
    from _suite import run          # the house runner; tools/_suite.py says why here
    return run(_cases)


if __name__ == "__main__":
    from _output import safe_stdio
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    sys.exit(main(sys.argv[1:]))
