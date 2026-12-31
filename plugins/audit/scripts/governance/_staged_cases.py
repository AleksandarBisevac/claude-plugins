#!/usr/bin/env python3
"""
Which block of a staged suite holds each case, read from the suite's text.

A staged suite is a module-level `STAGES` table of `(label, function name)`
rows run through `_harness.staged_main`. A case is a string literal that is the
first argument of a `check(...)` call. This module reads the table, the calls,
and which rows reach each function (`stage_reach`), statically - it never runs
the suite.

A MODULE OF ITS OWN, AND A LEAF. Two readers need the one answer: the cut a
red-first proof makes (`_suite_command.narrow_command`) and the full run's
check that no case sits outside every block (`_harness.unplaced_cases`). The
harness is imported by every suite, so whatever it imports is reached from
every suite: this module imports nothing but `_output`, so a change below
`_suite_command` does not reach the whole tree through the harness.

Stdlib only, Python 3.8 compatible. The cases are in
`tests/test__staged_cases.py`.
"""
import ast
import os
import sys
import warnings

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


def parse(text):
    """The module ast of `text`, or None; a warning the parse raises (an
    invalid escape in a file this reads) is not printed."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return ast.parse(text or "")
        except (SyntaxError, ValueError):
            return None


STAGES_NAME = "STAGES"
CHECK_NAME = "check"
BUILT_AT_RUN = "(a label built when the case runs)"


def stage_rows(text, tree=None):
    """`[(label, function name)]` of the module-level `STAGES` table `text`
    defines, or None when it does not parse, defines none, or holds a row that
    is not two string literals - a table this cannot read is no table. `tree`,
    when handed in, is `text` already parsed."""
    tree = parse(text) if tree is None else tree
    if tree is None:
        return None
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == STAGES_NAME
                and isinstance(node.value, (ast.Tuple, ast.List))):
            continue
        rows = []
        for row in node.value.elts:
            if not (isinstance(row, (ast.Tuple, ast.List)) and len(row.elts) == 2
                    and all(isinstance(e, ast.Constant) and isinstance(e.value, str)
                            for e in row.elts)):
                return None
            rows.append((row.elts[0].value, row.elts[1].value))
        return rows or None
    return None


def bound_locally(defn):
    """Every name `defn` binds itself - its parameters, those of a function
    nested in it, and every name it assigns - which shadows a top-level def
    of the same name inside it."""
    names = set()
    for node in ast.walk(defn):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            spec = node.args
            names.update(a.arg for a in spec.args + spec.kwonlyargs
                         + getattr(spec, "posonlyargs", []))
            names.update(a.arg for a in (spec.vararg, spec.kwarg) if a)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return names


def handed_names(defn):
    """The names `defn` calls, or hands to a call as an argument - the two
    ways a case function reaches another. A name only read as data (put in a
    list, compared) runs nothing."""
    out = set()
    for node in ast.walk(defn):
        if not isinstance(node, ast.Call):
            continue
        out.update(n.id for n in [node.func] + node.args
                   + [kw.value for kw in node.keywords]
                   if isinstance(n, ast.Name))
    return out


def stage_reach(text, rows, tree=None):
    """`{function name: [label]}` - for each top-level function of the module
    `text`, the labels of the `rows` (`stage_rows`) whose block runs it, in
    table order: a row reaches its own function and every top-level function a
    reached one calls or hands to a call (`handed_names`), unless the name is
    one that function binds itself (`bound_locally`). A function no row
    reaches is absent. None when `text` does not parse.

    THE ONE READING OF "WHICH BLOCK HOLDS THIS CASE", shared by the cut a
    red-first proof makes (`narrow_command`) and the full run's check that no
    case sits outside every block (`_harness.unplaced_cases`), so a suite the
    check passes is one the cut can always place. A case in a helper several
    blocks call is held by each of them. `tree`, when handed in, is `text`
    already parsed; each function's callees are read once however many rows
    reach it."""
    tree = parse(text) if tree is None else tree
    if tree is None:
        return None
    defs = dict((node.name, node) for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
    callees = {}
    reach = {}
    for label, fn in rows or ():
        seen, todo = set(), [fn]
        while todo:
            name = todo.pop()
            if name in seen or name not in defs:
                continue
            seen.add(name)
            if name not in callees:
                callees[name] = ((handed_names(defs[name]) & set(defs))
                                 - bound_locally(defs[name]))
            todo.extend(callees[name])
        for name in seen:
            held = reach.setdefault(name, [])
            if label not in held:
                held.append(label)
    return reach


def unplaced_check_calls(text, rows):
    """`[(function or None, literal or None)]` - every `check(...)` call of the
    module `text` that no row of `rows` reaches (`stage_reach`): one at module
    level (function None) or in a top-level function no block runs. Sorted;
    None when `text` does not parse."""
    reach = stage_reach(text, rows)
    calls = check_calls(text)
    if reach is None or calls is None:
        return None
    return sorted((k for k in calls if k[0] is None or k[0] not in reach),
                  key=lambda k: (k[0] or "", k[1] or ""))


def label_literal(node):
    """The string literal a `check(...)` label starts with - a `%` format or a
    `+` concatenation reads its leftmost operand - or None for a label built
    any other way."""
    while isinstance(node, ast.BinOp):
        node = node.left
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def check_calls(text):
    """`{(top-level function or None, literal or None): count}` of the
    `check(...)` calls of a module's text, or None when it does not parse. The
    function is the top-level `def` the call sits in (None at module level or
    in a class), the literal its label's (`label_literal`)."""
    tree = parse(text)
    if tree is None:
        return None
    found = {}
    for top in tree.body:
        scope = top.name if isinstance(top, (ast.FunctionDef,
                                             ast.AsyncFunctionDef)) else None
        for node in ast.walk(top):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == CHECK_NAME:
                key = (scope, label_literal(node.args[0]) if node.args else None)
                found[key] = found.get(key, 0) + 1
    return found


def new_check_calls(head_text, wt_text):
    """The `(function, literal)` keys whose `check(...)` calls are more in the
    working-tree copy than in HEAD's, sorted, or None when either does not
    parse. A file with no HEAD copy (`head_text` None) has every call new."""
    now = check_calls(wt_text)
    before = {} if head_text is None else check_calls(head_text)
    if now is None or before is None:
        return None
    return sorted((k for k in now if now[k] > before.get(k, 0)),
                  key=lambda k: (k[0] or "", k[1] or ""))


def case_id(literal):
    """The id a `check(...)` label names: its first word."""
    words = (literal or "").split()
    return words[0] if words else BUILT_AT_RUN
