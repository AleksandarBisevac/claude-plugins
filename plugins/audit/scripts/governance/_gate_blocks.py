#!/usr/bin/env python3
"""
Which blocks of a staged suite a task's change can turn red, read from the
suite's text and the changed module's - the cut a task gate runs a changed
module's own suite under.

A staged suite is a module-level `STAGES` table of `(label, function name)`
rows run through `_harness.staged_main`; `_staged_cases.stage_reach` says which
rows run each top-level function. A task's gate used to run a changed module's
own suite whole, so a one-function change to a large module paid for every
block of its suite on every round. This module names the blocks that change can
reach, and the phase gate still runs the suite whole over the final tree: a
narrow presubmit, a full postsubmit.

TWO HALVES, BOTH OVER-APPROXIMATING NAME READINGS, NEVER A RUN:

- the test file's own change (`test_blocks`): every block that runs a
  top-level function the task added, removed or edited in the suite, or that
  names a top-level non-function binding (a fixture constant, a helper class)
  the task changed;
- the module's change (`module_blocks`): every block whose functions name a
  top-level name the task changed in the module under test - as a name, an
  attribute or a string. A change to the module's entry point also selects
  every block naming the module's file, which is how a case running it as a
  program is found. A call inside the module is not followed: the reason is
  `module_blocks`' docstring.

A changed top-level statement that binds no name (a main guard, a bare call)
cannot be placed in any block, so the suite runs whole and that is said. A
selection is never silently empty: with no block named by the module's change
the test file's blocks run alone, said; with neither naming one, the cheapest
block that names the module runs, said (`select_blocks`).

A LEAF. It imports `_output` and `_staged_cases` and nothing else, so the
reader that rewrites a gate's commands (`run-test-gate.py`) and its cases can
ask it without the selection's import graph.

Stdlib only, Python 3.8 compatible. The cases are in
`tests/test__gate_blocks.py`.
"""
import ast
import os
import posixpath
import re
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

import _staged_cases  # noqa: E402  (stage_rows, stage_reach: the one reading of a block)

# A string constant read as a name a case may hand to `getattr` or a table.
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# The names a module's entry point goes by: a change to one of these is a
# change every case running the module as a program can see.
ENTRY_NAMES = ("main",)
# What a block's names carry when one of its functions names the module's file.
FILE_TOKEN = "<the module's file>"


# --- one reading of a text ----------------------------------------------------------
def reading(text):
    """`{"tree", "named", "loose", "defs"}` of a module's text - its ast, each
    top-level name with the dump of every statement binding it, the dumps of
    the statements binding none (the module docstring left out), and its
    top-level functions and classes by name - or None when it does not
    parse. Read once and handed to every question below, since a suite this
    cuts can run to tens of thousands of lines. A dump carries no line
    numbers, so code that only moved reads the same."""
    tree = _staged_cases.parse(text)
    if tree is None:
        return None
    named, loose = {}, []
    for at, node in enumerate(tree.body):
        if at == 0 and _is_docstring(node):
            continue
        dump = ast.dump(node, include_attributes=False)
        names = _bound(node)
        if not names:
            loose.append(dump)
        for name in names:
            named.setdefault(name, []).append(dump)
    defs = dict((n.name, n) for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)))
    return {"tree": tree, "named": named, "loose": loose, "defs": defs}


def _bound(node):
    """The names one top-level statement binds, in order, or [] for one that
    binds none (a main guard, a bare call, a docstring)."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".")[0] for a in node.names]
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        targets = [node.target]
    else:
        targets = [node]
    names = []
    for target in targets:
        names.extend(n.id for n in ast.walk(target)
                     if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                     and n.id not in names)
    return names


def _is_docstring(node):
    return (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str))


def _methods(read, name):
    """The method names of the top-level class `name` in a `reading`."""
    node = (read or {}).get("defs", {}).get(name)
    if not isinstance(node, ast.ClassDef):
        return set()
    return set(n.name for n in node.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))


def changed_names(head, now):
    """`(names, why)` - the top-level names whose binding statements differ
    between two `reading`s, HEAD's and the working tree's (added, removed or
    edited), a changed class's methods with it, and None; or `(None, why)`
    when a copy does not parse or a top-level statement binding no name
    changed, which no name can place. A HEAD reading of `NEW` is a file new
    at HEAD: every name in it changed."""
    if now is None:
        return None, "the working copy does not parse"
    if head is None:
        return None, "HEAD's copy does not parse"
    before = {"named": {}, "loose": [], "defs": {}} if head is NEW else head
    if sorted(now["loose"]) != sorted(before["loose"]):
        return None, ("a top-level statement that binds no name changed (a "
                      "main guard, a bare call), so no block can be named "
                      "for it")
    names = set()
    for name in set(now["named"]) | set(before["named"]):
        if now["named"].get(name) != before["named"].get(name):
            names.add(name)
            names |= _methods(now, name) | _methods(before, name)
    return names, None


# A HEAD reading standing for a file HEAD does not hold.
NEW = {"new": True}


# --- who names what --------------------------------------------------------------
def mentions(node):
    """Every name `node` reads or hands on: a bare name, an attribute's name,
    and an identifier-shaped string (a `getattr`, a dispatch table) - each
    the same to a reader that over-approximates."""
    out = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            out.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            out.add(sub.attr)
        elif isinstance(sub, ast.Constant) and isinstance(sub.value, str) \
                and _IDENT.match(sub.value):
            out.add(sub.value)
    return out


def _string_values(tree):
    """`{name: [str]}` - the string constants each top-level assignment of the
    suite holds, for a case naming a module's file through a constant."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            texts = [n.value for n in ast.walk(node.value)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str)]
            for target in node.targets:
                if isinstance(target, ast.Name) and texts:
                    out.setdefault(target.id, []).extend(texts)
    return out


def block_mentions(text, read, rows, file_names=()):
    """`{label: set(names)}` - for each row of `rows`, every name its block's
    functions read (`mentions` over each function `stage_reach` places in it),
    plus `FILE_TOKEN` when one of them holds a string naming one of
    `file_names` - directly, or through a top-level constant of the suite
    that does. `read` is the suite's `reading`."""
    reach = _staged_cases.stage_reach(text, rows, tree=read["tree"]) or {}
    values = _string_values(read["tree"])
    naming = set(k for k, texts in values.items()
                 if any(f in t for t in texts for f in file_names))
    said_by = {}
    out = dict((label, set()) for label, _fn in rows)
    for fn, labels in reach.items():
        node = read["defs"].get(fn)
        if node is None:
            continue
        if fn not in said_by:
            said = mentions(node)
            strings = [n.value for n in ast.walk(node)
                       if isinstance(n, ast.Constant) and isinstance(n.value, str)]
            if file_names and (said & naming or any(
                    f in s for s in strings for f in file_names)):
                said = said | set([FILE_TOKEN])
            said_by[fn] = said
        for label in labels:
            out[label] |= said_by[fn]
    return out


# --- the two halves -----------------------------------------------------------------
def test_blocks(text, head, now, rows):
    """`(labels, why)` - the labels of `rows`, in table order, whose block runs
    a top-level function the suite's change touched (`stage_reach`), or names
    a non-function binding it touched; `(None, why)` when the change cannot
    be placed (`changed_names`). `head` and `now` are the suite's readings."""
    names, why = changed_names(head, now)
    if names is None:
        return None, why
    if not names:
        return [], None
    reach = _staged_cases.stage_reach(text, rows, tree=now["tree"]) or {}
    funcs = set(n for n, node in now["defs"].items()
                if not isinstance(node, ast.ClassDef))
    data = names - funcs
    hit = set()
    for name in names & funcs:
        hit.update(reach.get(name) or [])
    if data:
        for label, said in block_mentions(text, now, rows).items():
            if said & data:
                hit.add(label)
    return [label for label, _fn in rows if label in hit], None


def module_blocks(head, now, named, rows):
    """`(labels, why)` - the labels of `rows`, in table order, whose block
    names a top-level name the module's change touched, read by the same
    name reach a block's cases are placed by (`named`, `block_mentions` with
    the module's file): a name, an attribute or a string, never a run. A
    change to one of `ENTRY_NAMES` also selects every block naming the
    module's file - a case that runs the module as a program names no
    function of it. `(None, why)` when the change cannot be placed.

    WHAT IT DOES NOT FOLLOW: a call inside the module. A block driving the
    module's entry function reaches nearly every function in it, so closing
    the changed names over the module's own calls selected all but a few
    blocks of a large suite on every change measured - which is the whole
    suite under another name. The task gate is the narrow run; the phase gate
    runs the suite whole over the final tree, and a block red there is
    traced to the task that turned it red (`_block_culprit`)."""
    names, why = changed_names(head, now)
    if names is None:
        return None, why
    if not names:
        return [], None
    if names & set(ENTRY_NAMES):
        names = names | set([FILE_TOKEN])
    return [label for label, _fn in rows if named.get(label, set()) & names], None


def block_sizes(text, read, rows):
    """`{label: lines}` - the source lines of every function each row's block
    runs (`stage_reach`), the stand-in for its cost where no recorded figure
    is handed in."""
    reach = _staged_cases.stage_reach(text, rows, tree=read["tree"]) or {}
    out = dict((label, 0) for label, _fn in rows)
    for fn, labels in reach.items():
        node = read["defs"].get(fn)
        span = ((getattr(node, "end_lineno", None) or node.lineno)
                - node.lineno + 1) if node is not None else 0
        for label in labels:
            out[label] += span
    return out


def _cheapest(rows, reads, costs):
    """The label of the cheapest block by `costs` (`{label: figure}`, a block
    with no figure costing more than any with one), among those `reads` says
    read a name of the module when there are any, ties by table order."""
    pool = [label for label, _fn in rows if reads.get(label)] or \
        [label for label, _fn in rows]
    if not pool:
        return None
    return min(pool, key=lambda lab: (
        costs.get(lab) if isinstance(costs.get(lab), (int, float))
        else float("inf"), pool.index(lab)))


def select_blocks(suite, suite_head, suite_wt, modules, costs=None, share=None):
    """`{suite, total, blocks, whole, lines}` - the blocks of the staged suite
    `suite` a task's gate runs for this change. `suite_head` and `suite_wt` are
    the suite's text at HEAD (None when it is new) and in the working tree;
    `modules` is `[(path, head_text, wt_text)]` for each changed module whose
    own suite it is, a HEAD text of None for a module new at HEAD; `costs` a
    recorded `{label: seconds}` for the suite, the blocks' source lines
    (`block_sizes`) standing in when none is handed in; `share` the fraction of the
    suite's blocks past which the narrowed run is said to be most of the suite.

    `whole` is the reason the suite runs whole, else None and `blocks` names
    the labels to run in table order. A suite whose table cannot be read, a
    suite new at HEAD, or a change that cannot be placed runs whole - said.
    An empty selection is never returned: the test file's blocks alone, or the
    cheapest block naming the module, each said."""
    now = reading(suite_wt)
    rows = _staged_cases.stage_rows(suite_wt, tree=now["tree"]) \
        if now is not None else None

    def whole(reason):
        return {"suite": suite, "total": len(rows or []), "blocks": None,
                "whole": reason,
                "lines": ["blocks: %s runs whole - %s" % (suite, reason)]}
    if rows is None:
        return whole("its STAGES table cannot be read")
    if suite_head is None:
        return whole("it is new at HEAD, so every case in it is the task's")
    from_test, why = (test_blocks(suite_wt, reading(suite_head), now, rows)
                      if suite_head != suite_wt else ([], None))
    if from_test is None:
        return whole("its own change: %s" % (why,))
    files = tuple(posixpath.basename(p) for p, _h, _w in modules)
    named = block_mentions(suite_wt, now, rows, file_names=files)
    from_module, module_names = [], set()
    for path, head, wt in modules:
        mod_now = reading(wt)
        got, why = module_blocks(NEW if head is None else reading(head),
                                 mod_now, named, rows)
        if got is None:
            return whole("%s: %s" % (path, why))
        from_module += [g for g in got if g not in from_module]
        module_names |= set(mod_now["named"])
    chosen = set(from_test) | set(from_module)
    picked = [label for label, _fn in rows if label in chosen]
    shown = ", ".join(p for p, _h, _w in modules)
    basis = []
    if from_test:
        basis.append("%d whose cases the task added or edited in the suite"
                     % (len(from_test),))
    if from_module:
        basis.append("%d naming what the task changed in %s"
                     % (len(from_module), shown))
    if not picked:
        reads = dict((label, said & (module_names | set([FILE_TOKEN])))
                     for label, said in named.items())
        cheapest = _cheapest(rows, reads,
                             costs or block_sizes(suite_wt, now, rows))
        if cheapest is None:
            return whole("its STAGES table holds no row")
        picked = [cheapest]
        basis.append("no block names what the task changed, so the cheapest "
                     "block that reads the module (%s) runs, to show the suite "
                     "still imports and runs it"
                     % ("by its recorded seconds" if costs
                        else "by its functions' source lines",))
    elif modules and not from_module:
        basis.append("no block names what the task changed in %s, so the "
                     "suite's own changed blocks run alone" % (shown,))
    lines = ["blocks: %s runs %d of its %d blocks (%s): %s"
             % (suite, len(picked), len(rows), "; ".join(basis),
                ", ".join(picked))]
    if share is not None and len(picked) > share * len(rows):
        lines.append("blocks: %s's cut is %d of %d blocks, past the %.0f%% "
                     "executor.taskGateBlockShare names - it still runs "
                     "narrowed, and the phase gate runs the suite whole"
                     % (suite, len(picked), len(rows), share * 100))
    return {"suite": suite, "total": len(rows), "blocks": picked,
            "whole": None, "lines": lines}
