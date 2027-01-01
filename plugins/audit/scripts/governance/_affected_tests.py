#!/usr/bin/env python3
"""
_affected_tests.py -- which suites a task's change can break, and the arm that
says so for each.

A task's own gate runs the tests the task wrote. A change that moves or edits a
file ANOTHER task's test imports breaks that test while the task's own gate
stays green, and the break surfaces at sign-off, after the task has closed.
The phase gate would catch it, but running the phase gate inside every task's
retry loop is the cost a task gate exists to avoid. So the measured run of a
task declaring no `tests.add` file is its own gate plus the suites this module
selects; a task declaring one runs its own gate, and the selection is said as
left to the phase gate (`deferred`). The wide gate runs once, at sign-off.

THE ARMS, IN ORDER: the project's recorded related listing
(`meta.phaseGate.derived.listing.related`, the same version-verified listing
`derive-phase-gate.py` already trusts); a stdlib `ast` import graph from Python
test files to the changed modules; the runners whose cases walk a directory
holding a changed suite (`walk`: a lint reads every file under the directory it
walks, so a suite edited there can turn it red through no import at all); the
e2e runner's changed listing (`listing.e2eChanged`) when one is recorded; and,
when the project has e2e specs that no recorded listing can see, every one of
them.

THE SELECTION IS PURE. Every observation -- a listing's exit and output, the
version answer, the Python sources, the tree's suite files -- arrives in
`facts`, and nothing the selection calls shells out or reads a file. The
gathering that fills `facts` is its own section of this file (`gather_facts`),
held apart from the selection, and the one gathering `run-test-gate.py` asks
for both of its questions - its affected steps and its reading of which
declared files its gate reaches (the last section) - so the two measure one
set of facts the one way.

WIDEN, NEVER EMPTY. A listing that cannot answer, a version that does not
match, a `.py` change with no sources to graph, a changed path no arm reads,
a changed file under a test directory no arm selected (test support), and
suites with no command spelling to run them under all answer `widen` with
the reason: the caller adds the PHASE gate. An empty selection is only ever an
answer every arm gave. The test-support widening alone is settled by the
task's own gate when that gate holds the unscoped call of the spelling
(`steps_for`): that call runs every suite the support file can reach. It is
not raised for a support file whose readers an arm names (`_support_arm`): a
helper whose importers reach a test, a fixture a source names in a string.

A DELETED SUITE IS NOT SELECTED, AND IT IS SAID. A changed path the tree under
test does not hold (`facts["absent"]`, read off the tree by `gather_facts`) is
refused whichever arm names it, with a line naming it and the arm's basis: a
runner handed a missing file refuses it and measures nothing. A suite that
stays is still selected when the module it imports is deleted.

NOT TWICE. A step whose suites a declared entry already runs whole - the
step's own command with its paths taken out (`left_to_run`) - is left out and
said, so a full-sweep key does not run the same suites again beside it.
"""

import ast
import concurrent.futures
import contextvars
import hashlib
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import threading
import time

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

import _manifest_phases as _phases   # noqa: E402  (is_suite_path, gate_entry_paths)
import _manifest_io as _mio          # noqa: E402  (atomic_write_text: a kept selection is never read half-written)
import _gate_derive                  # noqa: E402  (the e2e reading of a path, the
#                                       path-scoped shape and its re-pointing:
#                                       asked, not copied)
import _evidence_io                  # noqa: E402  (DERIVED_STEP_PREFIX: the name a
#                                       row's measured-not-declared steps carry,
#                                       and a plan command's node preamble)
import _loader                       # noqa: E402  (git's paths read as plan paths)
import _proc_group                   # noqa: E402  (a listing's shell, its process
#                                       group, and the teardown of the group)
import _gate_blocks                  # noqa: E402  (imported_names, module_names:
#                                       the one reading of a module's imports,
#                                       which the block cut asks too)
import _impact                       # noqa: E402  (suite_stems: the names a
#                                       module's own suite goes by - asked, not
#                                       copied)

ARMS = ("related", "python", "walk", "e2e-changed", "e2e-widening")
# Prose is not app source: a change to these alone reaches no spec.
_DOC_EXTENSIONS = (".md", ".rst", ".txt")


# --- which paths a change touched -----------------------------------------------
def changed_paths(name_status_z):
    """Every path `git diff --name-status -z -M` names, in order, once each.

    A RENAME COUNTS AS BOTH ITS PATHS and a deletion as its old one: the old
    path is what another task's test still imports, and the break is there. A
    copy counts only its new path - the old one did not change.
    """
    tokens = (name_status_z or "").split("\0")
    out, i = [], 0
    while i < len(tokens):
        status = tokens[i].strip()
        if not status:
            i += 1
            continue
        width = 2 if status[0] in ("R", "C") else 1
        paths = tokens[i + 1:i + 1 + width]
        if status[0] == "C":
            paths = paths[1:]
        for path in paths:
            if path and path not in out:
                out.append(path)
        i += 1 + width
    return out


# --- the Python import graph ------------------------------------------------------
def _is_python_test(path):
    base = path.rsplit("/", 1)[-1]
    return base.endswith(".py") and (base.startswith("test_")
                                     or base.endswith("_test.py"))


# Callee names that load a module from a file. ONLY these: a `.py` name handed
# to any call at all (a path joined for a message, a fixture's file name) made
# one shared helper reach half a tree, and every test reached everything.
_LOADER_WORDS = ("load", "import", "run_path", "spec_from_file_location")


def _is_loader(func):
    name = getattr(func, "attr", None) or getattr(func, "id", None) or ""
    return any(word in name for word in _LOADER_WORDS)


def _parse(path, source):
    """`source`'s syntax tree, or None when it does not parse."""
    try:
        return ast.parse(source, path)
    except (SyntaxError, ValueError):
        return None


def _parsed(sources):
    """`{path: tree or None}` - every source parsed ONCE, for both arms that
    read Python: parsing a large tree is most of what either one costs."""
    return dict((p, _parse(p, s)) for p, s in sources.items()
                if isinstance(s, str))


def _refs(path, source, tree=None):
    """`(names, scripts)` -- the dotted names `source` imports, as
    `_gate_blocks.imported_names` reads them (each with its parent packages,
    which importing it runs; relative imports resolved against `path`; a
    module named by a literal to `importlib.import_module`), and the `*.py`
    file names it hands to a loader call (a script loaded by its file name).
    None when it does not parse. `tree`, when given, is `source` already
    parsed."""
    tree = tree if tree is not None else _parse(path, source)
    if tree is None:
        return None
    names, scripts = _gate_blocks.imported_names(tree, path), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _is_loader(node.func):
            for arg in node.args:
                value = getattr(arg, "value", None)
                if isinstance(arg, ast.Constant) and isinstance(value, str) \
                        and value.endswith(".py"):
                    scripts.add(value.replace("\\", "/").rsplit("/", 1)[-1])
    return names, scripts


def _known(changed, sources):
    """Every node of the import graph: each source, and each changed `.py`
    path, whose source may be gone."""
    return sorted(set(sources) | set(p for p in changed if p.endswith(".py")))


def importer_map(changed, sources, trees=None, refs=None):
    """`{path: set of paths importing it directly}` - THE ONE CONSTRUCTION of
    the import graph, read by the python arm (`_python_arm`, which walks it
    up) and by the near split (`near_suites`, which takes one edge of it).
    A changed path whose source is gone (a deletion, a rename's old side) is
    still a node, so its importers are found. `trees`, when given, is
    `_parsed(sources)`; `refs`, when given, is `{path: (names, scripts) or
    None}` - what `_refs` answers for each source, read from what was kept for
    its content - and then nothing here parses."""
    known = _known(changed, sources)
    by_name, by_file = {}, {}
    for path in known:
        for name in _gate_blocks.module_names(path):
            by_name.setdefault(name, set()).add(path)
        by_file.setdefault(path.rsplit("/", 1)[-1], set()).add(path)
    trees = trees if trees is not None else {}
    if refs is None:
        refs = dict((p, _refs(p, sources[p], trees.get(p))) for p in sources)
    importers = {}
    for path, got in refs.items():
        if got is None:
            continue
        names, scripts = got
        reached = set()
        for name in names:
            reached |= by_name.get(name, set())
        for script in scripts:
            reached |= by_file.get(script, set())
        for imported in reached:
            importers.setdefault(imported, set()).add(path)
    return importers


def _python_arm(changed, sources, trees=None, refs=None, importers=None):
    """`{test: basis}` for every Python test whose import closure reaches a
    changed `.py` path, walked up `importers` (`importer_map`'s answer, built
    here when not handed in). `trees` and `refs` are `importer_map`'s."""
    targets = set(p for p in changed if p.endswith(".py"))
    known = _known(changed, sources)
    trees = trees if trees is not None else {}
    if refs is None:
        refs = dict((p, _refs(p, sources[p], trees.get(p))) for p in sources)
    if importers is None:
        importers = importer_map(changed, sources, refs=refs)
    # ONE WALK UP THE REVERSED GRAPH from the changed modules, in sorted order so
    # each file's basis names the first changed path that reaches it - a walk
    # per test re-crosses the shared core of the graph once per test.
    reached_from = {}
    for target in sorted(targets):
        stack = [target]
        reached_from.setdefault(target, target)
        while stack:
            for up in importers.get(stack.pop(), ()):
                if up not in reached_from:
                    reached_from[up] = target
                    stack.append(up)
    out = {}
    for test in sorted(p for p in known if _is_python_test(p)):
        if test in sources and refs.get(test) is None:
            out[test] = ("python: %s does not parse, so its imports cannot be "
                         "read - selected rather than left out" % (test,))
        elif test in reached_from:
            out[test] = ("python: its import closure reaches %s"
                         % (reached_from[test],))
    return out


# --- the tree walks ---------------------------------------------------------------
# WHICH DIRECTORY A RUNNER'S CASES READ WHOLE, read off the code. A lint walks a
# directory and reads every file under it, so a suite edited there turns the lint
# red through no import - the import graph cannot see that edge, and a gate
# naming only the edited suite went green over it. The walk is found the way a
# reader would: a call that lists a directory, or a project function that makes
# one, followed through modules and parameters; and the directory handed to it is
# evaluated from the literals, `__file__` and the path calls that build it.
#
# WHAT THIS CANNOT SEE: a directory computed at runtime from anything but those
# (an environment variable, a value read from a file, a closure's variable), a
# walk reached through a method on an object, and a recursion's second turn.
# Each is left out rather than guessed: a guessed directory selects runners that
# do not read the suite, and the phase gate still runs every runner the task's
# gate leaves out.
#
# THE PROJECT ROOT COUNTS ONLY WHEN IT IS ANCHORED on a file's own location. A
# bare relative name evaluates to the root too - the directory of `plan.json` is
# `""` - and reads nothing about where a runner walks.
_WALK_CALLS = {"os": ("walk", "listdir", "scandir"), "glob": ("glob", "iglob")}
_WALK_METHODS = ("rglob", "iterdir")
# Calls that hand back the path they were given, or the paths they were given
# joined: a `Path(...)`, an `abspath(...)`, a `str(...)`.
_SAME_PATH = ("abspath", "realpath", "normpath", "expanduser", "fspath", "str",
              "Path", "PurePath", "PurePosixPath")
_SAME_PATH_METHODS = ("resolve", "absolute", "expanduser")
_PATH_MODULES = ("path", "posixpath", "ntpath")
_GLOB_MAGIC = ("*", "?", "[")
# A path expression nested deeper than this is not followed: the answer is
# "unknown", never a guess.
_EVAL_DEPTH = 40
# Joining every value of every piece multiplies; past this many candidates the
# expression is read as unknown rather than enumerated.
_MAX_VALUES = 32


def _function_scope(fdef, parent):
    """A function's own bindings, before its body is read: its parameters,
    each also bound to its default."""
    args = fdef.args
    positional = list(getattr(args, "posonlyargs", [])) + list(args.args)
    assigns = {}
    defaults = list(args.defaults)
    for arg, default in zip(positional[len(positional) - len(defaults):],
                            defaults):
        assigns.setdefault(arg.arg, []).append(default)
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        if default is not None:
            assigns.setdefault(arg.arg, []).append(default)
    return {"params": [a.arg for a in positional + list(args.kwonlyargs)],
            "positional": [a.arg for a in positional], "assigns": assigns,
            "calls": [], "parent": parent, "busy": set()}


def _bind(assigns, node):
    """Record what `node` binds by name in `assigns`: an assignment's value,
    or what a `for` hands its name - the loop's iterable and the position the
    name takes in each element (`for surface, mode in SURFACES`), read when
    the name is."""
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                assigns.setdefault(target.id, []).append(node.value)
    elif isinstance(node, ast.For):
        if isinstance(node.target, ast.Name):
            assigns.setdefault(node.target.id, []).append(
                ("unpack", node.iter, None))
        elif isinstance(node.target, (ast.Tuple, ast.List)):
            for at, target in enumerate(node.target.elts):
                if isinstance(target, ast.Name):
                    assigns.setdefault(target.id, []).append(
                        ("unpack", node.iter, at))


def _module_facts(path, tree):
    """What a module binds - import aliases, names imported from a module,
    assignments outside any function, top-level functions - and every function
    with the calls and bindings that are its OWN, not a nested function's.

    ONE PASS OVER THE TREE: reading each function's body separately re-reads
    every nested function once per enclosing one, which on a large suite whose
    cases are one function holding many is most of what the reading costs."""
    aliases, names, assigns, defs = {}, {}, {}, {}
    scopes, calls = [], []
    top = set(id(n) for n in tree.body)
    stack = [(tree, None)]
    while stack:
        node, owner = stack.pop()
        here = owner
        if isinstance(node, ast.FunctionDef):
            scopes.append(_function_scope(node, owner))
            here = len(scopes) - 1
            if id(node) in top:
                defs[node.name] = here
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name.rsplit(".", 1)[-1]
                else:
                    head = alias.name.split(".")[0]
                    aliases[head] = head
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = (
                    node.module.rsplit(".", 1)[-1], alias.name)
        elif isinstance(node, (ast.Assign, ast.For)):
            _bind(assigns if owner is None else scopes[owner]["assigns"], node)
        elif isinstance(node, ast.Call):
            (calls if owner is None else scopes[owner]["calls"]).append(node)
        for child in ast.iter_child_nodes(node):
            stack.append((child, here))
    return {"path": path, "aliases": aliases, "names": names,
            "assigns": assigns, "defs": defs, "scopes": scopes,
            "calls": calls}


def _walk_index(trees):
    """The modules the walk reading resolves names through, by path and by the
    bare stem `import` reaches them under. A stem two files share resolves to
    neither: which one a runner meant is not something to guess."""
    modules = dict((p, _module_facts(p, t)) for p, t in sorted(trees.items())
                   if t is not None and p.endswith(".py"))
    stems = {}
    for path in modules:
        stems.setdefault(path.rsplit("/", 1)[-1][:-3], []).append(path)
    return {"modules": modules,
            "stems": dict((s, ps[0]) for s, ps in stems.items() if len(ps) == 1),
            "names": {}, "summaries": {}}


def _module_of(index, stem):
    path = index["stems"].get(stem)
    return index["modules"].get(path) if path else None


def _is_path_call(func, mod, word):
    """True for `os.path.<word>`, `posixpath.<word>`, or `<word>` imported from
    one of them - never a string's own `.join`."""
    if isinstance(func, ast.Attribute):
        owner = func.value
        owner_name = getattr(owner, "attr", None) or getattr(owner, "id", None)
        return func.attr == word and owner_name in _PATH_MODULES
    if isinstance(func, ast.Name):
        source = mod["names"].get(func.id)
        return bool(source) and source[1] == word and source[0] in _PATH_MODULES
    return False


# A VALUE is one of three shapes: `("path", text, anchored)` - a path relative to
# the project, anchored when it was built from a file's own location;
# `("param", name)` - a parameter of the function being read, whose value is
# known only at a call; and `("tpl", pieces)` - a join of paths and parameters,
# filled in at a call (`os.path.join(root, surface)` with both handed in).
def _join_one(combo):
    """One join of `combo`'s values, adjacent known paths folded together and
    a template's pieces spliced in; anchored when its first piece is."""
    pieces = []
    for value in combo:
        pieces.extend(value[1] if value[0] == "tpl" else (value,))
    merged = []
    for piece in pieces:
        if piece[0] == "path" and merged and merged[-1][0] == "path":
            head = merged[-1]
            merged[-1] = ("path", _posix_join(head[1], piece[1]), head[2])
        else:
            merged.append(piece)
    return merged[0] if len(merged) == 1 else ("tpl", tuple(merged))


def _joined(pieces):
    """Every join of one value per piece. A piece with no value makes the whole
    join unknown, and so do more candidates than `_MAX_VALUES`."""
    combos = [[]]
    for values in pieces:
        if not values:
            return set()
        combos = [c + [v] for c in combos for v in values]
        if len(combos) > _MAX_VALUES:
            return set()
    return set(_join_one(c) for c in combos)


def _filled(value, handed):
    """`value` with each parameter replaced by every value `handed` holds for
    it; nothing when a parameter it names was not handed."""
    if value[0] == "path":
        return set((value,))
    pieces = (value,) if value[0] == "param" else value[1]
    return _joined([set((p,)) if p[0] == "path" else handed.get(p[1], set())
                    for p in pieces])


def _params_of(value):
    pieces = (value,) if value[0] == "param" else value[1] \
        if value[0] == "tpl" else ()
    return set(p[1] for p in pieces if p[0] == "param")


def _posix_join(head, tail):
    """`head/tail` in the spelling a plan path uses."""
    if not head:
        return tail
    return tail if tail.startswith("/") else head.rstrip("/") + "/" + tail


def _values(node, mod, scope, index, depth=0):
    """Every value `node` can evaluate to, in the shapes the comment above
    `_join_one` names; `scope` is the function whose parameters a `("param",
    name)` is one of. An expression this cannot follow has no value."""
    if depth > _EVAL_DEPTH:
        return set()
    deeper = depth + 1

    def again(child):
        return _values(child, mod, scope, index, deeper)

    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return set((("path", node.value, False),))
    if isinstance(node, ast.Name):
        return _name_values(node.id, mod, scope, index, deeper)
    if isinstance(node, ast.Attribute):
        if node.attr == "parent":
            return set(("path", posixpath.dirname(v[1]), v[2])
                       for v in again(node.value) if v[0] == "path")
        if isinstance(node.value, ast.Name) \
                and node.value.id in mod["aliases"]:
            other = _module_of(index, mod["aliases"][node.value.id])
            if other is not None:
                return _name_values(node.attr, other, None, index, deeper)
        return set()
    if isinstance(node, (ast.IfExp, ast.BoolOp)):
        parts = [node.body, node.orelse] if isinstance(node, ast.IfExp) \
            else node.values
        out = set()
        for part in parts:
            out |= again(part)
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Add)):
        left, right = again(node.left), again(node.right)
        if isinstance(node.op, ast.Div):
            return _joined([left, right])
        return set(("path", a[1] + b[1], a[2]) for a in left for b in right
                   if a[0] == "path" and b[0] == "path")
    if isinstance(node, ast.Call):
        return _call_values(node, mod, again)
    return set()


def _is_separator_swap(node):
    """True for `<path>.replace("/", os.sep)` and its reverse: the same path
    in another spelling of the separator."""
    func = node.func
    return (isinstance(func, ast.Attribute) and func.attr == "replace"
            and len(node.args) == 2
            and any(isinstance(a, ast.Constant) and a.value in ("/", "\\")
                    for a in node.args))


def _call_values(node, mod, again):
    func = node.func
    word = getattr(func, "attr", None) or getattr(func, "id", None)
    if _is_path_call(func, mod, "join") and node.args:
        return _joined([again(a) for a in node.args])
    if _is_path_call(func, mod, "dirname") and node.args:
        return set(("path", posixpath.dirname(v[1]), v[2])
                   for v in again(node.args[0]) if v[0] == "path")
    if _is_separator_swap(node):
        return again(func.value)
    if isinstance(func, ast.Attribute) and word in _SAME_PATH_METHODS \
            and not node.args:
        return again(func.value)
    if word in _SAME_PATH and node.args:
        if len(node.args) == 1:
            return again(node.args[0])
        return _joined([again(a) for a in node.args])
    return set()


def _name_values(name, mod, scope, index, depth):
    """A name's values: the function's own binding of it when `scope` has
    one, else the module's, else the module it was imported from."""
    if name == "__file__":
        return set((("path", mod["path"], True),))
    if scope is not None and (name in scope["assigns"] or name in scope["params"]):
        if name in scope["busy"]:
            return set()
        scope["busy"].add(name)
        try:
            out = set((("param", name),)) if name in scope["params"] else set()
            for bound in scope["assigns"].get(name, ()):
                out |= _bound_values(bound, mod, scope, index, depth)
            return out
        finally:
            scope["busy"].discard(name)
    key = (mod["path"], name)
    memo = index["names"]
    if key in memo:
        return memo[key]
    memo[key] = set()     # read while being computed: a cycle has no value
    out = set()
    if name in mod["assigns"]:
        for bound in mod["assigns"][name]:
            out |= _bound_values(bound, mod, None, index, depth)
    elif name in mod["names"]:
        stem, original = mod["names"][name]
        other = _module_of(index, stem)
        if other is not None:
            out = _name_values(original, other, None, index, depth)
    memo[key] = out
    return out


def _bound_values(bound, mod, scope, index, depth):
    """The values one binding gives its name: an expression's, or - for a loop
    variable - those of the element (or the element's part) at its position."""
    if not isinstance(bound, tuple):
        return _values(bound, mod, scope, index, depth)
    _kind, iterable, at = bound
    out = set()
    for element in _elements(iterable, mod, scope, index, depth):
        if at is None:
            out |= _values(element, mod, scope, index, depth)
        elif isinstance(element, (ast.Tuple, ast.List)) \
                and at < len(element.elts):
            out |= _values(element.elts[at], mod, scope, index, depth)
    return out


def _elements(node, mod, scope, index, depth):
    """The element expressions of a literal tuple or list `node` names - the
    literal itself, or a name bound to one here or in the module it is
    imported from. Anything else has no elements this can read."""
    if depth > _EVAL_DEPTH:
        return []
    if isinstance(node, (ast.Tuple, ast.List)):
        return list(node.elts)
    owner, name = mod, None
    if isinstance(node, ast.Name):
        name = node.id
        if scope is not None and name in scope["assigns"]:
            return [e for b in scope["assigns"][name]
                    if not isinstance(b, tuple)
                    for e in _elements(b, mod, scope, index, depth + 1)]
        if name not in mod["assigns"] and name in mod["names"]:
            stem, name = mod["names"][name]
            owner = _module_of(index, stem)
    elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and node.value.id in mod["aliases"]:
        owner, name = _module_of(index, mod["aliases"][node.value.id]), node.attr
    if owner is None or name not in owner["assigns"]:
        return []
    return [e for b in owner["assigns"][name] if not isinstance(b, tuple)
            for e in _elements(b, owner, None, index, depth + 1)]


def _callee(call, mod, index):
    """`("walk", word)` for a call that lists a directory, `("method", word)`
    for a path method that does, `("def", path, name)` for a project function,
    or None."""
    func = call.func
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name) and func.value.id in mod["aliases"]:
            stem = mod["aliases"][func.value.id]
            if func.attr in _WALK_CALLS.get(stem, ()):
                return ("walk", func.attr)
            other = _module_of(index, stem)
            if other is not None and func.attr in other["defs"]:
                return ("def", other["path"], func.attr)
        if func.attr in _WALK_METHODS:
            return ("method", func.attr)
        return None
    if not isinstance(func, ast.Name):
        return None
    if func.id in mod["names"]:
        stem, original = mod["names"][func.id]
        if original in _WALK_CALLS.get(stem, ()):
            return ("walk", original)
        other = _module_of(index, stem)
        if other is not None and original in other["defs"]:
            return ("def", other["path"], original)
        return None
    if func.id in mod["defs"]:
        return ("def", mod["path"], func.id)
    return None


def _root(value, glob=False):
    """The project-relative directory a walked value names, or None."""
    text = value[1]
    if glob:
        kept = []
        for part in text.split("/"):
            if any(m in part for m in _GLOB_MAGIC):
                break
            kept.append(part)
        text = "/".join(kept)
    text = posixpath.normpath(text) if text else "."
    if text == "." and not value[2]:
        return None
    if text.startswith("/") or text == ".." or text.startswith("../"):
        return None
    return "" if text == "." else text


def _walked_by(call, kind, mod, scope, index):
    """`(roots, templates)` this one call walks: the directories it lists, and
    `(value, glob)` for each walked value still waiting on a parameter of
    `scope`."""
    if kind[0] == "walk":
        handed = [(v, kind[1] in ("glob", "iglob"))
                  for v in _values(call.args[0], mod, scope, index)] \
            if call.args else []
        return _settled(handed)
    if kind[0] == "method":
        return _settled([(v, False)
                         for v in _values(call.func.value, mod, scope, index)])
    roots, templates, positional = _summary(kind[1:], index)
    wanted = set(name for value, _g in templates for name in _params_of(value))
    exprs = dict((positional[i], arg) for i, arg in enumerate(call.args)
                 if i < len(positional) and positional[i] in wanted)
    exprs.update((kw.arg, kw.value) for kw in call.keywords if kw.arg in wanted)
    given = dict((name, _values(expr, mod, scope, index))
                 for name, expr in exprs.items())
    found, waiting = _settled([(filled, glob) for value, glob in templates
                               for filled in _filled(value, given)])
    return found | set(roots), waiting


def _settled(handed):
    """`(roots, templates)` for walked values: a known path is a root, a
    value waiting on a parameter is a template."""
    found, waiting = set(), set()
    for value, glob in handed:
        if value[0] != "path":
            waiting.add((value, glob))
            continue
        root = _root(value, glob)
        if root is not None:
            found.add(root)
    return found, waiting


def _scope_walks(calls, mod, scope, index):
    """`(roots, templates)` - what `calls`, made in `scope`, walk: directories,
    and the walked values waiting on a parameter of `scope` (none at a module's
    top, which has no parameters)."""
    roots, templates = set(), set()
    for node in calls:
        kind = _callee(node, mod, index)
        if kind is None:
            continue
        found, waiting = _walked_by(node, kind, mod, scope, index)
        roots |= found
        templates |= waiting
    own = set(scope["params"]) if scope is not None else set()
    return roots, set(t for t in templates if _params_of(t[0]) <= own)


def _summary(key, index):
    """`(roots, templates, positional params)` for a project function,
    computed once: what it walks whatever it is handed - its own calls and
    those of every function nested in it - and the walked values a call fills
    in from what it hands the function's parameters."""
    memo = index["summaries"]
    if key in memo:
        return memo[key]
    memo[key] = (frozenset(), frozenset(), [])   # a recursion reads nothing
    mod = index["modules"][key[0]]
    own = mod["defs"][key[1]]
    scope = mod["scopes"][own]
    roots, templates = _scope_walks(scope["calls"], mod, scope, index)
    for nested in _nested(mod, own):
        inner = mod["scopes"][nested]
        roots |= _scope_walks(inner["calls"], mod, inner, index)[0]
    memo[key] = (frozenset(roots), frozenset(templates), scope["positional"])
    return memo[key]


def _nested(mod, owner):
    """The indexes of every function defined inside function `owner`."""
    inside = set((owner,))
    out = []
    for i, scope in enumerate(mod["scopes"]):
        if scope["parent"] in inside:
            inside.add(i)
            out.append(i)
    return out


def runner_walks(path, index):
    """Every directory `path`'s own code walks, at its top level or in any
    function it defines - a runner's cases may call any of them."""
    mod = index["modules"].get(path)
    if mod is None:
        return set()
    roots = _scope_walks(mod["calls"], mod, None, index)[0]
    for scope in mod["scopes"]:
        roots |= _scope_walks(scope["calls"], mod, scope, index)[0]
    return roots


def _covers(root, path):
    return root == "" or path == root or path.startswith(root + "/")


def _walk_arm(suites, runners, walks, gone=()):
    """`{runner: basis}` for every runner whose walk holds a changed suite, or
    held one of `gone` - a suite the change deleted, whose absence the walk
    now reads. `walks` is `{runner: sorted roots or None}`, what `runner_walks`
    answers for each runner (`read_python`); a runner it holds None for is no
    module the walk can be read from, and is left out."""
    out = {}
    for runner in sorted(set(runners)):
        roots = walks.get(runner)
        if roots is None:
            continue
        for suite in suites:
            hit = [r for r in roots if _covers(r, suite)]
            if hit and runner not in out:
                out[runner] = ("walk: its cases walk %s, which %s %s"
                               % (hit[-1] or "the project root",
                                  "held, until this change deleted it,"
                                  if suite in gone else "holds", suite))
    return out


# --- a recorded listing, and whether it may be trusted -------------------------
def _derived(meta):
    gate = (meta or {}).get("phaseGate") if isinstance(meta, dict) else None
    derived = gate.get("derived") if isinstance(gate, dict) else None
    return derived if isinstance(derived, dict) else {}


def listing_templates(meta):
    """`{"related": tpl, "e2eChanged": tpl}` for each recorded listing whose
    template carries `{paths}` - the ones a caller runs."""
    listing = _derived(meta).get("listing")
    listing = listing if isinstance(listing, dict) else {}
    return dict((k, listing[k]) for k in ("related", "e2eChanged")
                if isinstance(listing.get(k), str) and "{paths}" in listing[k])


def all_template(meta):
    """The recorded all-runners listing (`listing.all`): every file whose cases
    the project's runner collects, named by nothing it is handed. None when no
    such listing is recorded."""
    listing = _derived(meta).get("listing")
    listing = listing if isinstance(listing, dict) else {}
    found = listing.get("all")
    return found if isinstance(found, str) and found.strip() else None


def changed_suites(changed):
    """The changed paths a runner collects or that sit under a test
    directory - the ones a lint over the tests can read."""
    return [p for p in changed or [] if _phases.is_suite_path(p)]


def _untrusted(meta, facts):
    """Why the related listing's answer may not be read, or None. The verdict
    is `_gate_derive.version_distrust`'s; only the wording is this arm's."""
    distrust = _gate_derive.version_distrust(_derived(meta), facts)
    if distrust is None:
        return None
    if distrust[0] == "failed":
        return "the version command failed"
    return ("the listing was verified on %s and this machine answers %s"
            % (distrust[1], distrust[2]))


def _ran(facts, key):
    """`(paths, why)` for a listing observation: its paths, or why it gave none."""
    seen = facts.get(key)
    if not isinstance(seen, dict):
        return None, "it was recorded but not run"
    if seen.get("exit") != 0:
        return None, "`%s` exited %r" % (seen.get("command"), seen.get("exit"))
    return [p[2:] if p.startswith("./") else p
            for p in (seen.get("paths") or []) if isinstance(p, str)], None


# --- the selection ----------------------------------------------------------------
# The clause every widening ends in; `deferred` replaces it for a task whose
# gate does not widen.
WIDENS = " - the task's gate widens to the phase gate"


def _widened(reason, lines):
    said = "%s%s" % (reason, WIDENS)
    return {"suites": [], "widen": said, "lines": lines + [said]}


def select(changed, meta, facts, exclude=None):
    """`{suites, widen, lines}` -- the suites `changed` can break, each
    `{path, arm, basis}` in arm order, or `widen` naming why the phase gate
    runs instead. `exclude` is what the task's own gate already runs whole
    (`run_whole` over `gate_named_paths`): a suite an entry runs only in part
    is still selected, so the rest of it runs or is owed.
    """
    meta = meta if isinstance(meta, dict) else {}
    facts = facts if isinstance(facts, dict) else {}
    changed = [p for p in (changed or []) if isinstance(p, str) and p]
    skip = set(exclude or ())
    suites, lines = [], []
    # A SUITE THE TREE UNDER TEST DOES NOT HOLD IS NO SUITE TO RUN: the change
    # deleted it, so it answers for nothing, and a runner handed its path
    # refuses the missing file and measures nothing at all. Every arm can
    # name one - the import graph keeps a deleted path as a node, and a
    # listing handed the changed paths may echo it - so it is refused here,
    # once, and said.
    absent = set(p for p in facts.get("absent") or [] if isinstance(p, str))
    left_out = []

    def add(path, arm, basis):
        if path in absent:
            if path not in [p for p, _b in left_out]:
                left_out.append((path, basis))
            return
        if path not in skip and path not in [s["path"] for s in suites]:
            suites.append({"path": path, "arm": arm, "basis": basis})

    if not changed:
        return {"suites": [], "widen": None,
                "lines": ["affected: the task changed no path, so nothing joins "
                          "its gate"]}
    templates = listing_templates(meta)
    related_paths = []
    read = set()
    if "related" in templates:
        why = _untrusted(meta, facts)
        related_paths, ran_why = _ran(facts, "related")
        if why or ran_why:
            return _widened("related: %s" % (why or ran_why,), lines)
        command = facts["related"].get("command") or templates["related"]
        # The listing was handed every changed path, so its answer covers all.
        read.update(changed)
        for path in related_paths:
            add(path, "related", "related: named by the recorded listing `%s`"
                % (command,))
    else:
        lines.append("related: no meta.phaseGate.derived.listing.related is "
                     "recorded")

    sources = facts.get("pySources")
    python = any(p.endswith(".py") for p in changed)
    edited = changed_suites(changed)
    readable = isinstance(sources, dict) and (python or edited)
    # The sources that are text, by path: what the arms below name their files
    # from. `parsed` is the trees a reading made here, so the two arms that
    # read Python parse a file once between them.
    named = dict((p, None) for p, t in sources.items() if isinstance(t, str)) \
        if readable else None
    parsed = {}
    importers = None
    if python:
        if not readable:
            return _widened("python: a .py path changed and no sources were "
                            "read to graph its importers", lines)
        reading = _reading_of(facts, sources, None, True, parsed)
        refs = dict((p, (set(got[0]), set(got[1])) if got is not None else None)
                    for p, got in reading["refs"].items())
        importers = importer_map(changed, sources, refs=refs)
        for path, basis in sorted(
                _python_arm(changed, sources, refs=refs,
                            importers=importers).items()):
            add(path, "python", basis)

    if edited:
        runners, why = _walk_runners(meta, facts, named)
        if why:
            return _widened("walk: %s" % (why,), lines)
        if not readable:
            lines.append("walk: no Python sources were read, so no runner's "
                         "walk over %s was looked for" % (", ".join(edited),))
        else:
            reading = _reading_of(facts, sources, runners, False, parsed)
            for path, basis in sorted(_walk_arm(edited, runners,
                                                reading["walks"],
                                                absent).items()):
                add(path, "walk", basis)

    # A changed file under a test directory no runner collects, that the
    # all-runners listing does not name either: what an arm can name of what
    # leans on it settles it (`_support_arm`).
    listed = set(_ran(facts, "all")[0] or []) if readable \
        and all_template(meta) is not None else set()
    # What a runner collects beyond the files named as tests, when the
    # all-runners listing answers for it; None leaves a helper settled only by
    # importers that are themselves imported or named as tests.
    _paths, all_why = _ran(facts, "all")
    collected = listed if readable and all_template(meta) is not None \
        and all_why is None and not _untrusted(meta, facts) else None
    candidates = [p for p in changed if support_candidate(p) and p not in skip
                  and p not in absent and p not in listed]
    settled = set()
    if candidates and readable:
        def graph():
            refs = _reading_of(facts, sources, None, True, parsed)["refs"]
            return importer_map(changed, sources, refs=dict(
                (p, (set(g[0]), set(g[1])) if g is not None else None)
                for p, g in refs.items()))
        named_by, settled = _support_arm(candidates, sources, parsed,
                                         importers, graph, collected)
        for path, basis in sorted(named_by.items()):
            add(path, "python", basis)

    e2e_paths = []
    if "e2eChanged" in templates:
        e2e_paths, ran_why = _ran(facts, "e2eChanged")
        if ran_why:
            return _widened("e2e-changed: %s" % (ran_why,), lines)
        for path in e2e_paths:
            add(path, "e2e-changed", "e2e-changed: named by the recorded "
                "listing `%s`" % (facts["e2eChanged"].get("command"),))

    specs = [p for p in (facts.get("suites") or [])
             if isinstance(p, str) and _phases.is_suite_path(p)
             and _gate_derive._e2e_like(p)]
    source = [p for p in changed if not _phases.is_suite_path(p)
              and not p.lower().endswith(_DOC_EXTENSIONS)]
    sees_e2e = "e2eChanged" in templates or any(
        _gate_derive._e2e_like(p) for p in related_paths)
    if specs and source and not sees_e2e:
        for path in specs:
            add(path, "e2e-widening", "e2e-widening: %s is app source and no "
                "recorded listing sees the e2e specs, so every spec runs"
                % (source[0],))
    # Over every selected suite, whichever arm named it first: `add` keeps the
    # first namer, so under a recorded listing the python arm adds nothing and
    # a changed module's own suite carries the listing's arm.
    near = near_suites(changed, importers, [s["path"] for s in suites]) \
        if importers is not None else {}
    lines.extend("affected: %s is not in the tree under test - this change "
                 "deletes it, so the deleted suite answers for nothing and is "
                 "not run (%s)" % (path, basis) for path, basis in left_out)
    if "e2eChanged" in templates or (specs and not sees_e2e):
        read.update(source)
    read.update(p for p in changed if p.endswith(".py")
                or p.lower().endswith(_DOC_EXTENSIONS) or p in skip
                or p in settled)
    unread = [p for p in changed if p not in read]
    if unread:
        return _widened("unrecognised: no arm reads %s - no related listing "
                        "answered for it, and it is not Python, prose, a suite "
                        "the task's gate runs, or app source an e2e arm took"
                        % (", ".join(unread),), lines)
    # A changed file under a test directory that no arm selected is test
    # support - a harness, a conftest, a fixture - or a suite nothing listed.
    # Every suite may lean on it, and a listing that answered with its
    # importers still left out its own run, so the whole set runs - unless an
    # arm named what leans on it (`settled`, `_support_arm`).
    # A suite left out above was named by an arm, so it is no unselected
    # support file; a deleted harness no arm names still widens.
    picked = set(s["path"] for s in suites) | set(p for p, _b in left_out)
    support = [p for p in changed if _phases.is_suite_path(p)
               and p not in skip and p not in picked and p not in settled]
    if support:
        # What the arms chose is kept beside the widening: a task gate that
        # already runs every suite settles it (`steps_for`), and those suites
        # are then measured like any other selection.
        return dict(_widened("test support: %s changed and no arm selected "
                             "it - a file under a test directory may be what "
                             "every suite leans on" % (", ".join(support),),
                             lines),
                    support=support, selected=suites)
    answer = {"suites": suites, "widen": None, "lines": lines}
    if near:
        answer["near"] = near
    return answer


def near_suites(changed, importers, selected):
    """`{suite: "own" | "importer"}` - which of the `selected` suites, whichever
    arm named them, sit ONE EDGE from the change: the named suite (`_impact.
    suite_stems`) of a changed module that is not itself a suite (`own`), or
    the named suite of a module importing such a module directly
    (`importer`, one edge of `importer_map`). A suite reached through two
    imports, or matching no name, is not near; a test file importing the
    module is a suite, not an importer with a suite of its own."""
    by_stem = {}
    for path in selected:
        stem = posixpath.splitext(posixpath.basename(path))[0]
        by_stem.setdefault(stem, []).append(path)
    modules = sorted(p for p in changed if p.endswith(".py")
                     and not _phases.is_suite_path(p) and not _is_python_test(p))

    def named(module):
        return sorted(set(p for stem in _impact.suite_stems(module)
                          for p in by_stem.get(stem, ())))
    near = dict((suite, "own") for m in modules for suite in named(m))
    for module in modules:
        for up in sorted(importers.get(module, ())):
            if _phases.is_suite_path(up) or _is_python_test(up):
                continue
            for suite in named(up):
                near.setdefault(suite, "importer")
    return near


# --- the test support the arms can name -------------------------------------------
# A CHANGED FILE UNDER A TEST DIRECTORY THAT NO RUNNER COLLECTS IS SUPPORT - a
# helper module the suites import, a fixture a suite opens - and it widens the
# selection to the phase gate only while no arm can name what leans on it. A
# helper is named by the tests its importers reach, which the python arm has
# already selected; a fixture by the Python files holding its path, or its last
# segments, as a whole string, and by the tests their importers reach, which
# this section selects.
#
# A HELPER IS SETTLED ONLY WHEN EVERY FILE ITS IMPORTERS REACH THAT A RUNNER MAY
# COLLECT IS SELECTED. The python arm selects a file named as a test
# (`_is_python_test`: `test_*.py`, `*_test.py`, pytest's default
# `python_files`), and a project may collect others - a configured pattern, a
# file the all-runners listing names. So a file the upward closure reaches that
# is not named as a test keeps the widening when the all-runners listing names
# it, or - with no listing to ask - when nothing imports it: a file nothing
# imports is run by something, and which runner is not known (`_unselected`).
#
# STILL SUPPORT, AND STILL WIDENING: a `conftest.py`, which its runner loads
# with no import; a file the change deletes; a helper that runs as a program
# (`_gate_blocks.runs_as_program`: a harness answering its own cases) or that
# the all-runners listing names - its own run is one no arm names; a helper
# that does not parse or that no test reaches; a helper a reader above keeps
# unsettled; and a fixture no source names, or only sources no test reaches.
#
# WHAT THIS CANNOT SEE: a file reached through a path computed at runtime - a
# glob over its directory, a name read from another file - by a reader that
# neither imports it nor names it literally. For a fixture some other source
# names literally, the literal settles it; for a helper its importers do. The
# computed reader is left to the phase gate, which runs every suite, and to the
# walk arm when it lists the helper's directory.
CONFTEST = "conftest.py"


def support_candidate(path):
    """True for a path under a test directory that no runner collects by its
    name: neither a Python test (`_is_python_test`) nor a suite its file name
    marks (`_manifest_phases.subject_of`), and no `conftest.py`."""
    base = posixpath.basename(path)
    return (_phases.is_suite_path(path) and not _is_python_test(path)
            and _phases.subject_of(path) is None and base != CONFTEST)


def _names_path(tree, path):
    """True when `tree` holds `path`, or its last segments, as a whole string."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value.replace("\\", "/")
            if value and (value == path or path.endswith("/" + value)):
                return True
    return False


def _closure_above(start, importers):
    """Every file whose import closure reaches `start`, `start` included."""
    seen, stack = set((start,)), [start]
    while stack:
        for up in importers.get(stack.pop(), ()):
            if up not in seen:
                seen.add(up)
                stack.append(up)
    return seen


def _tests_above(start, importers):
    """Every Python test whose import closure reaches `start`, sorted."""
    return sorted(p for p in _closure_above(start, importers)
                  if _is_python_test(p))


def _unselected(start, importers, collected):
    """The files above `start` a runner may collect that the python arm does
    not select, sorted: each not named as a test, and named by the all-runners
    listing `collected` - or, with no listing (`collected` None), imported by
    nothing, so run by something no arm knows."""
    return sorted(p for p in _closure_above(start, importers) - set((start,))
                  if not _is_python_test(p)
                  and (p in collected if collected is not None
                       else not importers.get(p)))


def _support_arm(candidates, sources, trees, importers, graph, collected=None):
    """`(suites, settled)` - `{test: basis}` for every test reading a changed
    fixture of `candidates`, and the candidates an arm named a reader of. A
    `.py` candidate is a helper, named by the tests `importers` reaches from
    it unless it runs as a program or a file above it a runner may collect is
    one the python arm does not select (`_unselected` over `collected`, the
    all-runners listing's paths, None when no listing answers); any other is a
    fixture, named by the sources holding its path (`_names_path`) - each one a
    test, or a module whose importers reach one. `graph` builds
    `importer_map`'s answer when `importers` is None and a module naming a
    fixture needs it; `trees` is the parse cache."""
    suites, settled = {}, set()
    for path in candidates:
        if path.endswith(".py"):
            if path not in trees and isinstance(sources.get(path), str):
                trees[path] = _parse(path, sources[path])
            tree = trees.get(path)
            if tree is not None and not _gate_blocks.runs_as_program(tree) \
                    and importers is not None and _tests_above(path, importers) \
                    and not _unselected(path, importers, collected):
                settled.add(path)
            continue
        base = posixpath.basename(path)
        namers = []
        for source in sorted(sources):
            text = sources[source]
            if not isinstance(text, str) or base not in text:
                continue
            if source not in trees:
                trees[source] = _parse(source, text)
            if trees[source] is not None and _names_path(trees[source], path):
                namers.append(source)
        for namer in namers:
            if _is_python_test(namer):
                suites.setdefault(namer, "python: names %s in a string" % (path,))
                settled.add(path)
                continue
            if importers is None:
                importers = graph()
            for test in _tests_above(namer, importers):
                suites.setdefault(test, "python: its import closure reaches %s, "
                                  "which names %s in a string" % (namer, path))
                settled.add(path)
    return suites, settled


def _walk_runners(meta, facts, trees):
    """`(runners, why)` - the files whose cases a runner collects: every Python
    test named as one, and every `.py` the recorded all-runners listing names
    (a lint carrying its own cases need not be named like a test). `why` names
    a recorded listing that could not answer."""
    named = sorted(p for p in (trees or {}) if _is_python_test(p))
    if all_template(meta) is None:
        return named, None
    why = _untrusted(meta, facts)
    listed, ran_why = _ran(facts, "all")
    if why or ran_why:
        return [], "the all-runners listing `%s` cannot be read: %s" % (
            all_template(meta), why or ran_why)
    return sorted(set(named) | set(p for p in listed if p.endswith(".py"))), None


# --- what the task's gate already is, and the commands the rest run under --------
def gate_named_paths(task_entries):
    """The paths a task's gate entries hand the program they run, in order,
    once each - scoped or not: a node id's or a selector's file
    (`tests/a.py::one`) and a path beside `-k` or `--block` are here as much
    as a suite run whole. So it answers "which files does the gate name",
    read by the gate-reach comparison and by `defers_arms` (the gate runs a
    test of its own), and NEVER "does the gate already run this suite": that
    is `run_whole`'s, asked of these paths, and the one exclusion set
    `select` is handed.

    NOT EVERY PATH AN ENTRY NAMES. `python3 tools/sweep.py tests/test_a.py`
    runs `tools/sweep.py` as a program and hands it the suite: the sweep's own
    cases do not run, and a runner whose cases walk the edited suite must still
    be selected when the gate names it only as that program. A path an entry
    names alone (`python3 tests/test_a.py --selftest`) is what runs, so it
    stays."""
    out = []
    for entry in task_entries or []:
        for words in _phases.gate_entry_commands(entry):
            found = [(i, _phases.shell_word_path(w)) for i, w in enumerate(words)]
            found = [(i, p) for i, p in found if p]
            if len(found) > 1 \
                    and _phases._runs_first_path_as_program(words[:found[0][0]]):
                found = found[1:]
            out.extend(p for _i, p in found if p not in out)
    return out


def already_wide(task_entries, phase_entries):
    """True when the task's gate already carries every entry of a non-empty phase
    gate - the wide gate runs anyway, so nothing selected here adds coverage."""
    phase_entries = [e for e in (phase_entries or []) if e]
    return bool(phase_entries) and set(phase_entries) <= set(task_entries or [])


def entries_for(suites, phase, meta, project, lister=None):
    """`(steps, widen)` -- `[(name, command)]`, one or more per arm, each in the
    project's own path-scoped spelling (`_gate_derive.resolve_shape`:
    `meta.phaseGate.derived.spelling` when it carries a `{paths}` placeholder,
    else a sibling task's path-scoped entry). The name is
    `_evidence_io.DERIVED_STEP_PREFIX` followed by `<arm>: <suites>`, which is
    how a recorded row attributes each suite to its arm - and how
    `_evidence_io.declared_steps` tells it from a declared step. No spelling
    means no command can run them: `widen`."""
    spelling, why = _spelling(phase, meta)
    if why:
        return [], why
    steps = []
    for arm in ARMS:
        paths = [s["path"] for s in suites if s.get("arm") == arm]
        if not paths:
            continue
        for entry in _spell(spelling, paths, project, lister):
            named = [p for p in paths if shlex.quote(p) in entry] or paths
            steps.append(("%s%s: %s" % (_evidence_io.DERIVED_STEP_PREFIX, arm,
                                        ", ".join(named)), entry))
    return steps, None


def _spelling(phase, meta):
    """`((scoped, source, build), why)` - the path-scoped shape the selection's
    commands are spelled in, or why there is none."""
    meta = meta if isinstance(meta, dict) else {}
    build = meta.get("buildCommands")
    build = build if isinstance(build, dict) else None
    shape, source, _lines = _gate_derive.resolve_shape(phase or {}, build,
                                                       _derived(meta))
    if shape is None:
        return None, ("no path-scoped spelling: no task in this phase declares "
                      "a gate entry naming a path and "
                      "meta.phaseGate.derived.spelling is not set, so the "
                      "affected suites have no command to run under" + WIDENS)
    scoped = [e for e in shape if not _gate_derive.is_shared_key(e, build)
              and (source == _gate_derive.SPELLING_SOURCE
                   or _phases.gate_entry_paths(e))]
    return (scoped, source, build), None


def _spell(spelling, paths, project, lister=None):
    """The commands that run `paths` in `spelling`."""
    scoped, source, build = spelling
    if source == _gate_derive.SPELLING_SOURCE:
        return [scoped[0].replace(
            "{paths}", " ".join(shlex.quote(p) for p in paths))]
    entries, _notes = _gate_derive.repointed_by_runner(
        scoped, build, paths, project, lister=lister)
    return entries


# --- one call for the declared entry and the affected steps ------------------
# A declared entry that IS the plan's recorded subset spelling over a list of
# paths, and affected steps that are that spelling over other lists, are the
# same runner handed different paths. Run one after another, the declared
# suites run alone in front of the affected ones; run as one call over the
# union, they share the runner's slots. Only the recorded spelling is read:
# its `{paths}` word says exactly where the paths go, which a spelling borrowed
# from a sibling's entry cannot say.
def union_paths(declared, added):
    """`declared`, then each path of `added` not already there - a suite both
    lists hold is passed once, and the declared order comes first."""
    out = []
    for path in list(declared or []) + list(added or []):
        if path not in out:
            out.append(path)
    return out


def spelled_paths(spelling, command):
    """The paths `command` hands the recorded `spelling` - the words standing
    where its `{paths}` word stands, every one of them a path - or None when
    `command` is not that spelling over a list of paths: another runner, the
    same runner with an option, no path at all, or a spelling whose
    placeholder is not a word of its own."""
    shape, words = _words(spelling), _words(command)
    if not shape or not words or shape.count("{paths}") != 1:
        return None
    at = shape.index("{paths}")
    head, tail = shape[:at], shape[at + 1:]
    middle = words[len(head):len(words) - len(tail)]
    if (len(words) <= len(head) + len(tail) or words[:len(head)] != head
            or words[len(words) - len(tail):] != tail):
        return None
    if not all(_phases.shell_word_path(w) == w and not w.startswith("-")
               for w in middle):
        return None
    return middle


def _recorded_spelling(phase, meta):
    """`_spelling`'s answer when it is the plan's recorded spelling, else None."""
    spelling, why = _spelling(phase, meta)
    if why or spelling[1] != _gate_derive.SPELLING_SOURCE:
        return None
    return spelling


def entry_paths(entry, phase, meta):
    """The paths a gate entry hands the plan's recorded spelling
    (`spelled_paths`), or None when the plan records none or the entry is not
    that spelling over a list of paths."""
    spelling = _recorded_spelling(phase, meta)
    return None if spelling is None else spelled_paths(spelling[0][0], entry)


def spelled_entry(paths, phase, meta):
    """The plan's recorded spelling over `paths`, or None when it records
    none."""
    spelling = _recorded_spelling(phase, meta)
    if spelling is None or not paths:
        return None
    # The recorded spelling fills its placeholder and reads no tree.
    return _spell(spelling, paths, None)[0]


# THE BARE FORM OF THE RECORDED SPELLING is that spelling with its `{paths}`
# word taken out and every other word kept in place: the runner called with no
# path, which runs every suite it would run over any list, so the spelling over
# one red suite (`spelled_entry`) measures that suite as the entry would. The
# same runner with an option, a path or a tail left off is another check. The
# premise is the one `left_to_run` states for an unscoped call, and the evidence
# side reads the same relation back: `_evidence_io.suite_base_step` lets a base
# step recorded under `base_suites_step_name` answer a red step only when its
# command with its listed suites taken out is the red step's own.
def is_bare_spelling(spelling, command):
    """Whether `command`, read as shell words, is `spelling` with its one
    `{paths}` word taken out and nothing else changed. False for a spelling
    with no placeholder word, or more than one, and for a command that does
    not split."""
    shape, words = _words(spelling), _words(command)
    if not shape or words is None or shape.count("{paths}") != 1:
        return False
    return words == [w for w in shape if w != "{paths}"]


def is_bare_entry(entry, phase, meta):
    """Whether the gate entry `entry` - a build key's command, or the entry's
    own words - is the bare form of the plan's RECORDED spelling
    (`is_bare_spelling`). False when the plan records no spelling of its own:
    a spelling borrowed from a sibling's entry says nothing about where the
    paths go."""
    spelling = _recorded_spelling(phase, meta)
    if spelling is None or not isinstance(entry, str):
        return False
    build = spelling[2] if isinstance(spelling[2], dict) else {}
    return is_bare_spelling(spelling[0][0], build.get(entry, entry))


def _joinable(name, command, recorded):
    """The paths of an affected step that may join a declared entry: one of a
    suite arm, spelled in the recorded spelling - or None."""
    arm = name[len(_evidence_io.DERIVED_STEP_PREFIX):].partition(": ")[0]
    if arm == _evidence_io.DERIVED_PHASE_GATE_ARM:
        return None
    return spelled_paths(recorded, command)


def joined_steps(commands, phase, meta):
    """`(commands, lines)` - `commands`, `[(name, command)]` in run order, with
    every affected step spelled in the recorded spelling joined to the FIRST
    declared entry that is that spelling over a list of paths, as one step at
    the entry's place: named `_evidence_io.joined_step_name` of the entry and
    the steps, its command the spelling over `union_paths` of the entry's
    paths and theirs. Every other step stays where it was, and `lines` says
    what was joined.

    NOTHING IS JOINED - the commands come back as they went in, with no line -
    when the plan records no spelling of its own, when no declared entry is
    that spelling (a build key, another runner, the same runner with an
    option), or when no affected step is."""
    spelling = _recorded_spelling(phase, meta)
    if spelling is None:
        return list(commands or []), []
    recorded = spelling[0][0]
    host, host_paths, joined, rest = None, None, [], []
    for name, command in commands or []:
        if _evidence_io.is_derived_step(name):
            paths = _joinable(name, command, recorded)
            if paths:
                joined.append((name, paths))
                continue
        elif host is None and name == command:
            host_paths = spelled_paths(recorded, command)
            if host_paths:
                host = name
                rest.append(None)
                continue
        rest.append((name, command))
    if host is None or not joined:
        return list(commands or []), []
    union = union_paths(host_paths, [p for _n, paths in joined for p in paths])
    step = (_evidence_io.joined_step_name(host, [n for n, _p in joined]),
            _spell(spelling, union, None)[0])
    said = ("affected: %s run in one call with the task's gate entry `%s` - "
            "the plan's recorded spelling over %d path(s), the entry's first"
            % (", ".join(n for n, _p in joined), host, len(union)))
    return [step if entry is None else entry for entry in rest], [said]


def _words(command):
    """`command`'s shell words, or None when it does not split."""
    try:
        return shlex.split(command) if isinstance(command, str) else None
    except ValueError:
        return None


def left_to_run(steps, suites, task_entries, build):
    """`(steps, suites, lines)` - the affected steps the task's own gate does
    not already run, the suites they still carry, and one line per step left
    out.

    A DECLARED ENTRY WHOSE COMMAND IS A STEP'S OWN COMMAND WITH ITS SUITE PATHS
    TAKEN OUT is that runner called unscoped, which runs every suite the step
    would: a spelling of `<runner> {paths}` beside a key whose command is
    `<runner>` alone. So is the same call over a list of paths holding every
    one the step carries - the step's own command, or a wider one - which runs
    each of those suites whole. Adding the step would run those suites a second
    time. Compared word for word, so the same runner with an option, a
    selector on a path (`tests/a.py::one`, `-k one`, `--block b1`), or scoped
    to paths that leave one of the step's out, is not that entry and the step
    stays. A command that does not split is never read as covered.

    THE PREMISE IS THE RUNNER'S: called with no path it runs every suite it
    would run when one is named. A runner configured to skip a path it still
    runs when that path is handed to it (a `testpaths` that leaves the suite
    out) breaks it, and nothing here can see that configuration."""
    build = build if isinstance(build, dict) else {}
    paths = set(s.get("path") for s in suites or [] if isinstance(s, dict))
    declared = _declared_calls(task_entries, build)
    kept, lines, gone, still = [], [], set(), set()
    for name, command in steps:
        entry, inside = _unscoped_entry(command, paths, declared)
        if entry is None:
            kept.append((name, command))
            still |= inside
            continue
        gone |= inside
        lines.append("affected: %s is not added - the task's gate entry `%s` "
                     "runs `%s`, the same call with no path, which runs every "
                     "suite this step would" % (name, entry,
                                                build.get(entry, entry)))
    dropped = gone - still
    left = [s for s in suites or [] if s.get("path") not in dropped]
    return kept, left, lines


def _declared_calls(task_entries, build):
    """`{words: entry}` - each declared entry's command as shell words."""
    declared = {}
    for entry in task_entries or []:
        words = _words(build.get(entry, entry))
        if words:
            declared.setdefault(tuple(words), entry)
    return declared


def _is_path_word(word):
    """Whether a shell word is a path and nothing else - no selector, no
    option - the reading `spelled_paths` gives the words of a path list."""
    return _phases.shell_word_path(word) == word and not word.startswith("-")


def _path_args(words):
    """`(rest, paths)` - a command's shell words with the paths it hands its
    program taken out, and those paths: every path word (`_is_path_word`)
    but a first one the words in front of it make the program, as
    `gate_named_paths` reads a `python3 tools/sweep.py <suites>`."""
    at = [i for i, w in enumerate(words) if _is_path_word(w)]
    if at and _phases._runs_first_path_as_program(words[:at[0]]):
        at = at[1:]
    held = set(at)
    return (tuple(w for i, w in enumerate(words) if i not in held),
            set(words[i] for i in at))


def _unscoped_entry(command, paths, declared):
    """`(entry, inside)` - the declared entry that runs whole every suite of
    `paths` that `command` carries (`left_to_run`): `command` with those paths
    taken out, word for word - the runner called unscoped - or the same call
    over paths holding every path `command` hands its program, both read
    with those paths taken out (`_path_args`). `inside` is the paths `command`
    carried. The entry is None when no declared entry is that call."""
    words = _words(command)
    inside = set(w for w in (words or []) if w in paths)
    bare = tuple(w for w in words if w not in paths) if words else None
    if not inside or not bare:
        return None, inside
    if bare in declared:
        return declared[bare], inside
    rest, handed = _path_args(words)
    for held, entry in declared.items():
        own, named = _path_args(list(held))
        if named and (inside | handed) <= named and own == rest:
            return entry, inside
    return None, inside


def run_whole(paths, phase, meta, project, task_entries):
    """The paths of `paths` an entry of `task_entries` runs whole: each
    spelled alone (`entries_for`), every step that runs it left out by
    `left_to_run` - the same call unscoped, or over paths holding it. Asked a
    suite at a time, since one step over several is kept whole when an entry
    runs only some of them.

    THE ONE ANSWER to "does the task's own gate already run this suite",
    for the selection's exclusion set (`select`'s `exclude`), the suites a
    gate must run (`keep_named`) and the readers it must answer
    (`answer_readers`). `gate_named_paths` is what it is asked of, never an
    answer in its place. None of them when there is no spelling to ask: a
    suite the gate names then is not read as run, so a selected one widens
    the selection to the phase gate, where it runs or is owed."""
    build = meta.get("buildCommands") if isinstance(meta, dict) else None
    build = build if isinstance(build, dict) else {}
    out = set()
    for path in paths or []:
        suite = [{"path": path, "arm": "walk"}]
        steps, why = entries_for(suite, phase, meta, project)
        if why or not steps:
            continue
        kept, _left, _said = left_to_run(steps, suite, task_entries, build)
        if not kept:
            out.add(path)
    return out


def steps_for(info, phase, meta, project, task_entries, lister=None):
    """`(steps, info)` - the affected steps that join a task's run for
    `select`'s answer `info`, and that answer with what joined, what was left
    out and why said in its lines.

    A TEST-SUPPORT WIDENING IS SETTLED BY THE TASK'S OWN GATE when one of its
    entries is the selection's spelling called with no path: spelled for the
    support paths, the command with those paths taken out is a declared entry's
    command, word for word - the comparison `left_to_run` makes for a step. That
    call runs every suite the runner collects, which is every suite the support
    file can reach, so the phase gate would add nothing for it. A path-scoped
    entry, the same runner with an option, or another key is not that call, and
    the widening stands. Every other widening stands whatever the gate holds:
    its reason is not a suite the unscoped call is known to run."""
    meta = meta if isinstance(meta, dict) else {}
    build = meta.get("buildCommands")
    build = build if isinstance(build, dict) else {}
    support = info.get("support") or []
    if info.get("widen") is not None and support:
        said = _support_settled(support, phase, meta, project, task_entries,
                                build, lister)
        if said is None:
            return [], info
        info = {"suites": list(info.get("selected") or []), "widen": None,
                "support": support,
                "lines": [ln for ln in info.get("lines") or []
                          if ln != info["widen"]] + [said]}
    if info.get("widen") is not None or not info.get("suites"):
        return [], info
    steps, why = entries_for(info["suites"], phase, meta, project, lister=lister)
    if why:
        return [], dict(info, widen=why)
    steps, left, said = left_to_run(steps, info["suites"], task_entries, build)
    return steps, dict(info, suites=left, lines=list(info["lines"]) + said)


def _support_settled(support, phase, meta, project, task_entries, build,
                     lister=None):
    """The line saying which declared entry runs every suite the changed
    support files can reach, or None when no entry does."""
    spelling, why = _spelling(phase, meta)
    if why:
        return None
    wanted = set(support)
    declared = _declared_calls(task_entries, build)
    covering, carried = [], set()
    for command in _spell(spelling, support, project, lister):
        entry, inside = _unscoped_entry(command, wanted, declared)
        if entry is None:
            return None
        covering.append(entry)
        carried |= inside
    if not covering or carried != wanted:
        return None
    entry = covering[0]
    return ("affected: test support %s changed and no arm selected it - it "
            "does not widen to the phase gate: the task's gate entry `%s` runs "
            "`%s`, the same call with no path, which runs every suite that "
            "leans on it" % (", ".join(support), entry, build.get(entry, entry)))


# --- what a task declaring tests.add leaves to the phase gate -----------------
# A TASK WHOSE GATE RUNS A SUITE IT DECLARES UNDER `tests.add` LEAVES EVERY SUITE
# ITS CHANGE CAN BREAK TO THE PHASE GATE (`defer_to_signoff`), and its run's
# record names them (`_evidence_io.DEFERRED_KEY`). Whether the phase gate runs
# them is NOT read here: the gate a task sees is not the one sign-off runs -
# under `meta.phaseGate.mode: enforce` sign-off re-derives it - and a command
# naming a path need not run it. So the guarantee lives where the truth is
# known: the phase gate's own run reads every suite its tasks' records
# deferred and runs each its entries do not (`signoff_steps`), and sign-off
# refuses a run that did not, or a sign-off on no run whose reason does not
# name them (`deferred_signoff_refusal`). Running a suite is one rule
# (`_runs`): the plan's recorded spelling called bare, or over a path list
# holding it.
#
# WHAT IS READ AT TASK TIME IS ONLY WHETHER DEFERRING CAN BE HONOURED
# (`defers_everything`): the phase declares a gate entry and the plan records
# the subset spelling - the one command the phase gate's run can run a
# deferred suite under, and whose bare form it runs in place of a widening or
# of a list cut on the record. Without it nothing is deferred, suites or
# widening: the task's run keeps the arms. Measured when this was decided: the
# arms' suites were most of a task gate's wall time. A task whose gate runs no
# `tests.add` suite - a regression or gate-only task - keeps the arms.
#
# THE SUITES NEAREST THE CHANGE ARE NOT DEFERRED (`keep_near`). A suite the
# python arm selected that is a changed module's own suite, or the suite of a
# module importing a changed one directly (`near_suites`), is the one a change
# to that module breaks first - and deferred, it ran only after the task had
# closed and the next had started on top of it. So a deferring task's own run
# still runs those, through the same `steps_for` every selection takes, and
# defers only the rest. A widening is never near and still defers whole. A kept
# own suite that is staged runs cut to the blocks the change reaches
# (`run-test-gate.py`'s `staged_cuts`); the phase gate runs it whole.
DEFERRED_SHOWN = 3
# How many importer suites, over every changed module, a deferring task's run
# still takes; past it they defer with the rest and only the changed modules'
# own suites run. The basis, measured on main 3c8d9f86a: a governance leaf
# module had 2 to 11 direct importers (_clause_coverage 3, _decide 3,
# _scoped_commit 6, _filed_returns 11), a core module 32 (_evidence_io) or 70
# (_manifest_io) - a fan-out only the phase gate's wide run is affordable for.
NEAR_IMPORTER_SUITES_MAX = 8
# The arm the phase gate's run names a step running deferred suites under.
DEFERRED_ARM = "deferred"


def defers_arms(task, commands):
    """True when `task` declares under `tests.add` a suite
    (`_manifest_phases.tests_add_path`, `_manifest_phases.is_suite_path`) that
    one of its gate's resolved `commands` runs (`gate_named_paths`): its gate runs a
    test of its own, so the affected suites may be left to the phase gate
    (`defer_to_signoff`)."""
    tests = task.get("tests") if isinstance(task, dict) else None
    added = tests.get("add") if isinstance(tests, dict) else None
    runs = set(gate_named_paths(commands))
    paths = [_phases.tests_add_path(e) for e in added or []]
    return any(p and p in runs and _phases.is_suite_path(p) for p in paths)


def defers_everything(phase_steps, phase, meta):
    """Whether a task that `defers_arms` leaves every affected suite and every
    widening to the phase gate - nothing joins its run: the phase declares a
    gate entry (`phase_steps`) and the plan records the subset spelling."""
    return bool(phase_steps) and _recorded_spelling(phase, meta) is not None


def keep_near(info):
    """`(info, far)` - `select`'s answer cut to the suites near the change
    (`near_suites`, carried under `near`), and the rest, `far`, for
    `defer_to_signoff`. A changed module's own suite is always kept; the
    importer suites are kept while there are at most
    `NEAR_IMPORTER_SUITES_MAX` of them, and past it a line says how many
    were deferred and why."""
    near = info.get("near") if isinstance(info.get("near"), dict) else {}
    suites = [s for s in info.get("suites") or [] if isinstance(s, dict)]
    importer = [s for s in suites if near.get(s.get("path")) == "importer"]
    lines = list(info.get("lines") or [])
    keep = set(p for p, kind in near.items() if kind == "own")
    if len(importer) > NEAR_IMPORTER_SUITES_MAX:
        lines.append(
            "affected: %d suite(s) of modules importing a changed module "
            "directly are deferred to the phase gate with the rest - more than "
            "NEAR_IMPORTER_SUITES_MAX (%d), a fan-out only the phase gate's "
            "wide run is affordable for; the changed modules' own suites still "
            "run here" % (len(importer), NEAR_IMPORTER_SUITES_MAX))
    else:
        keep.update(s.get("path") for s in importer)
    kept = [s for s in suites if s.get("path") in keep]
    if kept:
        lines.append(
            "affected: %d suite(s) one import from the change - a changed "
            "module's own suite or a direct importer's - run early in this "
            "task's own gate and are still owed to the phase gate, which runs "
            "them over the final tree: %s"
            % (len(kept), ", ".join(s.get("path") for s in kept)))
    return (dict(info, suites=kept, lines=lines),
            [s for s in suites if s.get("path") not in keep])


def task_gate_split(info, always=()):
    """`(kept_info, far)` - the one cut of a deferring task gate's selection,
    read by the gate that runs it and by the brief that tells the writer what
    that gate runs: `keep_near`'s near suites, then every suite of `far` that
    `always` names (`executor.taskGateAlways`) moved back into the kept
    suites, carried under `taskGateAlways` with a line saying so. The rule is
    the same for both callers; what differs is the input `info` was selected
    over - the gate's diff, the brief's declared files, since no diff exists
    before the writer runs. Nothing named: `keep_near`'s answer as it is."""
    info, far = keep_near(info)
    named = set(always)
    hit = [s for s in far if isinstance(s, dict) and s.get("path") in named]
    if not hit:
        return info, far
    paths = sorted(s.get("path") for s in hit)
    line = ("affected: %d suite(s) named by executor.taskGateAlways run in "
            "this task's gate although the selection would defer them to the "
            "phase gate - %s" % (len(paths), ", ".join(paths)))
    suites = [s for s in info.get("suites") or [] if isinstance(s, dict)]
    return (dict(info, suites=suites + hit, taskGateAlways=paths,
                 lines=list(info.get("lines") or []) + [line]),
            [s for s in far if s not in hit])


def keep_named(steps, info, always, required, phase, meta, tree, names,
               edited=()):
    """`(steps, info)` with a step added for every suite this task's gate must
    run that `steps` does not: each `required` path (`executor.taskGateRequired`)
    whether or not the selection picked it, each `edited` path - a suite the
    task's diff changed - and each `always` path
    (`executor.taskGateAlways`) when the selection widened and the widening
    was deferred (`deferredWiden`) - a widening is the selection picking every
    suite, so the deferral would otherwise leave the task's gate running only
    its own entries. A suite the task edited runs in the gate that grades the
    edit whatever the selection did with it: deferred, it would run only after
    the task had closed. The added suites go through the same spelling
    (`_affected_tests.entries_for`, under the `walk` arm) and the same check
    against the task's own entries (`_affected_tests.left_to_run`) as any
    selected suite; their paths are carried under `taskGateRequired`, and a
    line names them. A suite already running is not added twice - one the
    selection kept, or one an entry of the task's own `names` runs whole
    (`run_whole`: the same call unscoped, or over paths holding it). An
    entry running only part of it - a node id, `-k`, a sweep's `--block` -
    does not: the step is added, or the rest of the suite would go unrun. No
    spelling: a line says the named suites cannot run here, and `steps`
    stand. Nothing to add: both come back as handed in."""
    named = list(required) + list(edited)
    if info.get("deferredWiden") is not None:
        named += list(always)
    running = set(s.get("path") for s in info.get("suites") or []
                  if isinstance(s, dict))
    running |= run_whole([p for p in set(named) if p not in running], phase,
                         meta, tree, names)
    want = [p for p in sorted(set(named)) if p not in running]
    if not want:
        return steps, info
    lines = list(info.get("lines") or [])

    def basis(path):
        if path in required:
            return "named by executor.taskGateRequired"
        if path in edited:
            return "edited by this task, and its own entries do not run it"
        return "named by executor.taskGateAlways, on a deferred widening"
    suites = [{"path": p, "arm": "walk", "basis": basis(p)} for p in want]
    more, why = entries_for(suites, phase, meta, tree)
    if why:
        return steps, dict(info, lines=lines + [
            "affected: %d suite(s) this task's gate must run (%s) have no "
            "command here - %s" % (len(want), ", ".join(want), why)])
    build = meta.get("buildCommands") if isinstance(meta, dict) else None
    more, left, said = left_to_run(
        more, suites, names, build if isinstance(build, dict) else {})
    lines.append("affected: %d suite(s) named by executor.taskGateRequired, "
                 "edited by this task or, on a deferred widening, named by "
                 "executor.taskGateAlways run in this task's gate whether or "
                 "not the selection picked them - %s"
                 % (len(want), ", ".join("%s (%s)" % (p, basis(p))
                                         for p in want)))
    return list(steps) + more, dict(
        info, suites=[s for s in info.get("suites") or []
                      if isinstance(s, dict)] + left,
        taskGateRequired=want, lines=lines + said)


def answer_readers(steps, info, readers, phase, meta, tree, names, defer):
    """`(steps, info)` with every suite of `readers` that nothing in this run
    answers either owed to the phase gate or joined to this run, and a line
    naming them.

    `readers` are the suites the task declares to answer a reading
    (`_manifest_phases.reader_suites`), which its derived gate leaves out:
    the affected selection is what runs one. But the selection reads imports
    and recorded listings, and a reader reaching the edited file by path -
    parsing it, reading its text (`_impact.owed`) - is one no import reaches
    and, with no listing reading path references, no arm selects. Left at
    that, it runs in neither gate and nothing owes it. So a reader is
    answered only when the selection kept it here, already deferred it, or
    an entry of `names` runs it whole (`run_whole`).

    The rest go where a selected suite would. With `defer` - the run leaves
    its selection to the phase gate (`defers_everything`) - each is added to
    what the run defers (`deferred`'s `_evidence_io.DEFERRED_KEY`): the phase
    gate's run runs it (`signoff_steps`), and sign-off refuses while none
    has (`deferred_signoff_refusal`). Without it each joins this run as a
    step of its own, spelled and checked against `names` as a selected suite
    is (`entries_for`, `left_to_run`). With no spelling to run one under,
    it is owed all the same, so sign-off still names it. Nothing left:
    `(steps, info)` as handed in."""
    held = list(info.get(_evidence_io.DEFERRED_KEY) or [])
    answered = set(held) | set(s.get("path") for s in info.get("suites") or []
                               if isinstance(s, dict))
    left = [p for p in readers or [] if p not in answered]
    whole = run_whole(left, phase, meta, tree, names)
    left = [p for p in left if p not in whole]
    if not left:
        return steps, info
    lines = list(info.get("lines") or [])
    suites = [{"path": p, "arm": "walk",
               "basis": "declared by this task to answer a reading"}
              for p in left]
    more, why = ([], None) if defer else entries_for(suites, phase, meta, tree)
    if defer or why:
        lines.append(
            "affected: %d suite(s) this task declares to answer a reading are "
            "run by neither its gate nor any arm of the selection, so its "
            "record lists them under deferred, owed to the phase gate, and "
            "sign-off asks for a run of them%s: %s"
            % (len(left), " - %s" % (why,) if why else "", ", ".join(left)))
        return steps, dict(info, lines=lines,
                           **{_evidence_io.DEFERRED_KEY: held + left})
    build = meta.get("buildCommands") if isinstance(meta, dict) else None
    more, kept, said = left_to_run(
        more, suites, names, build if isinstance(build, dict) else {})
    lines.append("affected: %d suite(s) this task declares to answer a reading "
                 "are run by neither its gate nor any arm of the selection, "
                 "and this run does not leave its selection to the phase gate, "
                 "so they join it: %s" % (len(left), ", ".join(left)))
    return list(steps) + more, dict(
        info, suites=[s for s in info.get("suites") or []
                      if isinstance(s, dict)] + kept, lines=lines + said)


def defer_to_signoff(steps, info, phase_steps, phase, meta, far=None):
    """`(steps, info)` for a task that `defers_arms`: every suite and the
    widening `steps_for`'s answer still carries left to the phase gate and
    said (`deferred`), so no step joins - only while that can be honoured
    (`defers_everything`). `far`, when handed in, is `keep_near`'s second
    answer and `info` the near suites' `steps_for` answer: then `steps` stand
    and the near suites run here, yet the record still lists them under
    `deferred` beside `far` - this run measured them over the task's own tree
    only, and a wave member or a later task can change what they read, so the
    phase gate still owes them a run over the final tree - unless `info`
    widened, which defers both. Otherwise, and when nothing is left to defer,
    `(steps, info)` comes back as it was handed in."""
    suites = [s for s in info.get("suites") or [] if isinstance(s, dict)]
    if not defers_everything(phase_steps, phase, meta):
        return steps, info
    if far is not None and info.get("widen") is None:
        if not far and not suites:
            return steps, info
        return steps, deferred(dict(info, suites=suites + list(far)),
                               kept=suites)
    if info.get("widen") is None and not suites:
        return steps, info
    return [], deferred(dict(info, suites=suites + list(far or [])))


def deferred(info, kept=()):
    """`info` with every suite left to the phase gate: `suites` is `kept`, the
    ones this run also runs early, `deferred` names every suite of `info`,
    `kept` included, and `deferredWiden` a widening that was not taken, so
    the run's record carries what the phase gate still owes. The lines say it once
    per arm - the count, the first `DEFERRED_SHOWN` paths, the first suite's
    basis - since a listing can name hundreds of suites, each with the same
    command."""
    widen = info.get("widen")
    left = [s for s in info.get("suites") or [] if isinstance(s, dict)]
    lines = [ln for ln in info.get("lines") or [] if ln != widen]
    early = set(s.get("path") for s in kept if isinstance(s, dict))
    for arm in ARMS:
        mine = [s for s in left
                if s.get("arm") == arm and s.get("path") not in early]
        if not mine:
            continue
        shown = [s.get("path") for s in mine[:DEFERRED_SHOWN]]
        more = len(mine) - len(shown)
        lines.append(
            "affected: %d suite(s) the %s arm selected are deferred to the "
            "phase gate - %s%s; this task's gate runs its own tests.add suite, "
            "its record lists every one under deferred, and the phase gate's "
            "run runs each its entries do not; the first one's basis: %s"
            % (len(mine), arm, ", ".join(shown),
               " and %d more" % (more,) if more else "", mine[0].get("basis")))
    if widen is not None:
        reason = widen[:-len(WIDENS)] if widen.endswith(WIDENS) else widen
        lines.append("%s - deferred to the phase gate: its run runs the plan's "
                     "recorded spelling with no path, which runs every suite, "
                     "unless an entry of it already does; this task's gate runs "
                     "its own tests.add suite" % (reason,))
    return dict(info, suites=list(kept), widen=None, lines=lines,
                deferred=[s.get("path") for s in left], deferredWiden=widen)


# --- what the phase gate owes the suites its tasks deferred -------------------
def deferred_owed(phases):
    """`{suites, by, widen}` - every suite the records of `phases`' tasks say
    their run deferred (`_evidence_io.DEFERRED_KEY`), in plan order, once
    each, read through the records' one projection
    (`_evidence_io.deferred_records`); `by` maps each to the tasks that
    deferred it; `widen` names the tasks whose run deferred a widening, whose
    list was cut (`_evidence_io.DEFERRED_DROPPED_KEY`), or whose record is not
    the record's shape - each answered only by every suite, since what it
    deferred cannot be listed. A cancelled task's work does not land, so its
    record owes nothing."""
    suites, by, widen = [], {}, []
    for tid, record in _evidence_io.deferred_records(phases):
        if record is None or record.get(_evidence_io.DEFERRED_WIDEN_KEY) \
                or record.get(_evidence_io.DEFERRED_DROPPED_KEY):
            if tid not in widen:
                widen.append(tid)
        for path in (record or {}).get(_evidence_io.DEFERRED_KEY) or []:
            if path not in by:
                suites.append(path)
                by[path] = []
            if tid not in by[path]:
                by[path].append(tid)
    return {"suites": suites, "by": by, "widen": widen}


def _runs(shape, name, command):
    """`(every, paths)` - whether the step `(name, command)` runs every suite
    (the recorded spelling `shape` called bare) and the suite paths it runs:
    `shape` over a path list (`spelled_paths`), or the paths a step this
    module's phase-gate run named under `DEFERRED_ARM` ran. A command that
    merely names a path - another runner, the spelling with an option, a node
    id, a linter - runs none of them."""
    every = bool(shape) and is_bare_spelling(shape, command)
    paths = set((spelled_paths(shape, command) or []) if shape else [])
    arm = str(name or "")[len(_evidence_io.DERIVED_STEP_PREFIX):]
    if _evidence_io.is_derived_step(name) \
            and arm.partition(": ")[0] == DEFERRED_ARM:
        paths |= set(_evidence_io.derived_step_suites(name))
    return every, paths


def deferred_uncovered(owed, steps, phase, meta):
    """`{suites, widen}` - what `owed` (`deferred_owed`) holds that no step of
    `steps` (`[(name, command)]`) runs (`_runs`): the suites, and the tasks
    whose widening only a step running every suite answers."""
    spelling = _recorded_spelling(phase, meta)
    shape = spelling[0][0] if spelling is not None else None
    every, ran = False, set()
    for name, command in steps or []:
        whole, paths = _runs(shape, name, command)
        every = every or whole
        ran |= paths
    if every:
        return {"suites": [], "widen": []}
    return {"suites": [p for p in owed.get("suites") or [] if p not in ran],
            "widen": list(owed.get("widen") or [])}


def _bare_command(spelling):
    """The recorded `spelling` with its `{paths}` word taken out - the runner
    called with no path (`is_bare_spelling`) - or None when it does not
    split."""
    words = _words(spelling)
    if not words or words.count("{paths}") != 1:
        return None
    return " ".join(shlex.quote(w) for w in words if w != "{paths}")


def _listed(paths, by):
    """`paths`, each with the tasks that deferred it."""
    return ", ".join("%s (%s)" % (p, ", ".join(by.get(p) or [])) for p in paths)


def signoff_steps(owed, steps, phase, meta, project, lister=None):
    """`(added, lines, why)` - the steps a phase gate's run of `steps` adds so
    it runs every suite its tasks deferred (`owed`): each suite no step runs,
    in the plan's spelling over those paths, named under `DEFERRED_ARM`; a
    widening no step answers, as the recorded spelling called bare, named
    under the phase-gate arm. `why` is the sentence when they cannot be
    spelled: then the run must not pass for them, and nothing is added."""
    left = deferred_uncovered(owed, steps, phase, meta)
    if not left["suites"] and not left["widen"]:
        lines = (["deferred: %d suite(s) the phase's tasks deferred are run by "
                  "this gate's own entries" % (len(owed.get("suites") or []),)]
                 if owed.get("suites") or owed.get("widen") else [])
        return [], lines, None
    by = owed.get("by") or {}
    if left["widen"]:
        spelling = _recorded_spelling(phase, meta)
        bare = _bare_command(spelling[0][0]) if spelling is not None else None
        if bare is None:
            return [], [], (
                "the run of %s deferred a widening to this gate, and the plan "
                "records no subset spelling whose bare form would run every "
                "suite in its place" % (", ".join(left["widen"]),))
        name = "%s%s: %s" % (_evidence_io.DERIVED_STEP_PREFIX,
                             _evidence_io.DERIVED_PHASE_GATE_ARM, bare)
        return [(name, bare)], [
            "deferred: the run of %s deferred a widening to this gate, and no "
            "entry of it runs every suite - `%s` is run as a step of its own"
            % (", ".join(left["widen"]), bare)], None
    spelling, why = _spelling(phase, meta)
    if why:
        return [], [], ("%d suite(s) the phase's tasks deferred to this gate "
                        "have no command to run under - %s: %s"
                        % (len(left["suites"]), why, _listed(left["suites"], by)))
    added = []
    for entry in _spell(spelling, left["suites"], project, lister):
        named = [p for p in left["suites"] if shlex.quote(p) in entry] \
            or left["suites"]
        added.append(("%s%s: %s" % (_evidence_io.DERIVED_STEP_PREFIX,
                                    DEFERRED_ARM, ", ".join(named)), entry))
    return added, ["deferred: %d suite(s) the phase's tasks deferred are run as "
                   "step(s) of their own - no entry of this gate runs them: %s"
                   % (len(left["suites"]), _listed(left["suites"], by))], None


def _named_in(reason):
    """The words of a sign-off's reason, trailing punctuation off."""
    return set(w.rstrip(".") for w in re.split(r"[\s,;:()'\"`]+", reason or "")
               if w)


def deferred_signoff_refusal(owed, meta, phase, reason, steps, dropped=0,
                             said_in="--no-evidence-reason"):
    """The sentence a sign-off is refused with over what its phase's tasks
    deferred (`owed`, `deferred_owed`), or None.

    `steps` is the run backing it, `[(name, command)]`, or None when no run
    does; `dropped` is how many steps its record cut (`MAX_STEPS`), which it
    cannot be read for. A sign-off with a `reason` - the text `said_in` names,
    `--no-evidence-reason` or a skipped verdict's own texts - stands only when
    the reason names each deferred suite, and for a deferred widening the task
    that deferred it, so the person signing sees what never ran. With no
    reason, one standing on no run is refused while anything is owed, and one
    standing on a run while the run did not run each (`deferred_uncovered`).
    Where the plan records no subset spelling no run of the phase gate can run
    them, and the sentence says so rather than sending the reader to one.
    `phase` is the carrier whose run grades a group: `owed` is then every
    member's."""
    if not owed.get("suites") and not owed.get("widen"):
        return None
    by = owed.get("by") or {}
    if (reason or "").strip():
        words = _named_in(reason)
        suites = [p for p in owed.get("suites") or [] if p not in words]
        widen = [t for t in owed.get("widen") or [] if t not in words]
        if not suites and not widen:
            return None
        return ("what the phase's tasks deferred to the phase gate is not "
                "named in %s, and no run behind this sign-off ran it: %s - "
                "name each there, so the sign-off says what never ran"
                % (said_in, _owed_said(suites, widen, by)))
    left = (owed if steps is None
            else deferred_uncovered(owed, steps, phase, meta))
    if not left.get("suites") and not left.get("widen"):
        return None
    what = _owed_said(left.get("suites") or [], left.get("widen") or [], by)
    if _recorded_spelling(phase, meta) is None:
        return ("the phase's tasks deferred to the phase gate %s, and the "
                "plan records no subset spelling (meta.phaseGate.derived."
                "spelling), so no run of the phase gate can run it - name each "
                "in --no-evidence-reason" % (what,))
    if steps is None:
        return ("no gate run backs it, and the phase's tasks deferred to the "
                "phase gate %s - run the phase gate, whose run runs them, or "
                "name each in --no-evidence-reason" % (what,))
    if dropped:
        return ("the record of the run backing it cut %d of its steps, so "
                "whether it ran what the phase's tasks deferred to the phase "
                "gate cannot be read: %s - name each in --no-evidence-reason"
                % (dropped, what))
    return ("the run backing it did not run what the phase's tasks deferred to "
            "the phase gate: %s - run the phase gate again, whose run adds "
            "each as a step of its own" % (what,))


def _owed_said(suites, widen, by):
    """The deferred suites, each with its tasks, and the tasks whose widening
    only a step running every suite answers."""
    return "; ".join((["suite(s) %s" % (_listed(suites, by),)] if suites else [])
                     + (["a widening deferred by %s, which only a run of every "
                         "suite answers" % (", ".join(widen),)] if widen else []))


# --- gathering the facts the selection reads --------------------------------------
# THE ONE PLACE THAT MEASURES. Everything above reads `facts` and nothing else;
# this is what fills it, for both of the questions `run-test-gate.py` asks the
# selection on a task's run: its affected steps, over the task's whole change,
# and its gate-reach reading (`reach_answers`), over one declared file at a
# time. Two hand copies of it had drifted once - one ran a listing with no
# process group, so a timed-out listing's children outlived its caller, and the
# two ran under different bounds. A listing runs the way a plan command runs:
# the plan's node preamble in front, the plan's shell, stderr folded into the
# output, and on timeout its whole tree stopped by `_proc_group.stop_and_drain`.
#
# A STOP SIGNAL TEARS A LISTING DOWN ONLY AS AN EXCEPTION. A listing runs in a
# session of its own, so a signal reaches this process and not its group, and
# the group goes when the signal surfaces here as `KeyboardInterrupt`. SIGINT
# always does; SIGTERM does only where the caller armed it, which
# `run-test-gate.py` does around its affected gathering and its reach reading
# (`_proc_group.arm_interrupt`). A caller that arms none and is sent SIGTERM
# dies with its listing still running.
LISTING_TIMEOUT_SECONDS = 120
GIT_TIMEOUT_SECONDS = 30
# How many listing commands `prefetch_listings` runs at once; each is a process.
PREFETCH_WORKERS = 8
# The exits a listing that gave no verdict carries, kept apart from any exit a
# listing answers with: the shell's own words for "not run" and "timed out".
_COULD_NOT_RUN_EXIT = 127
_TIMED_OUT_EXIT = 124
# The shell's own exit for a command an interrupt stopped (128 + SIGINT).
_INTERRUPTED_EXIT = 130
# How often a listing run under a stop, and the prefetch waiting on its
# listings, look up from the wait to read the stop and any interrupt.
_STOP_POLL_SECONDS = 0.1
# The stop a listing runs under, set by `prefetch_listings` inside each of its
# worker calls. A worker thread never receives an interrupt - only the main
# thread does - and a listing runs in a session of its own, so the terminal's
# interrupt never reaches its group either: this is how the prefetch reaches a
# listing it started. A context variable rather than an argument because
# `run_listing`'s four arguments are the seam every caller's recorder replaces.
_LISTING_STOP = contextvars.ContextVar("audit_listing_stop", default=None)


def _stopped(stop):
    return stop is not None and stop.is_set()


def _interrupted(text):
    return {"exit": _INTERRUPTED_EXIT,
            "output": "%sstopped: the run asking this listing was interrupted"
                      % ("%s\n" % (text,) if text else "",)}


def run_listing(project, meta, command, timeout):
    """`{exit, output}` for one listing (or version) command run in `project`
    under `timeout` seconds. A command that could not start answers exit 127
    and one that outlived its bound exit 124 (or the exit its stopped root
    gave), each with the output saying so, so no reader takes either for an
    answer: `_ran` and `_gate_derive.version_facts` read anything but 0 as no
    answer. Run under a stop (`_LISTING_STOP`), the wait looks up at the stop
    every `_STOP_POLL_SECONDS`, and a stop seen is the group torn down and
    exit 130 - or no start at all, when the stop came first."""
    meta = meta if isinstance(meta, dict) else {}
    stop = _LISTING_STOP.get()
    wrapped = _evidence_io.resolved_commands(
        {"meta": {"nodePreamble": meta.get("nodePreamble")}}, [command])[0][1]
    argv, env, refusal = _proc_group.shell_invocation(wrapped)
    if argv is None:
        return {"exit": _COULD_NOT_RUN_EXIT,
                "output": "could not run: %s" % (refusal,)}
    if _stopped(stop):
        return _interrupted("")
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    kwargs.update(_proc_group.group_kwargs())
    try:
        proc = subprocess.Popen(argv, cwd=project, env=env, **kwargs)
    except Exception as exc:
        return {"exit": _COULD_NOT_RUN_EXIT, "output": "could not run: %s" % (exc,)}
    deadline = time.monotonic() + timeout
    try:
        while True:
            left = deadline - time.monotonic()
            try:
                # Retrying `communicate` after its timeout loses no output.
                out, _err = proc.communicate(timeout=max(0, left) if stop is None
                                             else max(0, min(left, _STOP_POLL_SECONDS)))
                return {"exit": proc.returncode,
                        "output": (out or b"").decode("utf-8", "replace")}
            except subprocess.TimeoutExpired:
                if _stopped(stop):
                    # Torn down in the thread that reads the pipe, so the
                    # drain never races a second reader of it.
                    return _interrupted(_proc_group.stop_and_drain(proc)[0])
                if time.monotonic() < deadline:
                    continue
                raise
    except subprocess.TimeoutExpired:
        text, _confirmed = _proc_group.stop_and_drain(proc)
        code = proc.returncode if proc.returncode not in (None, 0) \
            else _TIMED_OUT_EXIT
        return {"exit": code,
                "output": "%s\ndid not finish within %ss" % (text, timeout)}
    except BaseException:
        # An interrupt that surfaced as an exception lands here too, and the
        # group goes before it leaves (the section comment says which signals
        # surface so, and where).
        _proc_group.stop_and_drain(proc)
        raise


def tree_files(project):
    """The project's files, tracked and untracked-but-not-ignored, as plan
    paths; None when git cannot list them."""
    try:
        done = subprocess.run(["git", "-C", project, "ls-files", "-z", "--cached",
                               "--others", "--exclude-standard"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=GIT_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    # `ls-files` prints from its cwd, the project, which is where the plan's
    # paths are spelled from: said so to the pair.
    hc = _loader.load_hooks_config(modname="audit__config")
    found = [hc.git_to_plan(p, project, project, cwd=project)
             for p in done.stdout.decode("utf-8", "replace").split("\0") if p]
    return [p for p in found if p]


def _python_sources(project, files):
    """`{path: text}` for every `.py` of `files` that can be read."""
    sources = {}
    for path in files:
        if not path.endswith(".py"):
            continue
        try:
            with open(os.path.join(project, *path.split("/")), encoding="utf-8",
                      errors="replace") as fh:
                sources[path] = fh.read()
        except OSError:
            continue
    return sources


def _listing_into(ran, project, meta, command):
    if command not in ran:
        ran[command] = dict(_gate_derive.listing_fact(
            run_listing(project, meta, command, LISTING_TIMEOUT_SECONDS)),
            command=command)
    return ran[command]


def prefetch_listings(project, meta, paths, seen, workers=PREFETCH_WORKERS):
    """Run each recorded listing for each of `paths` ALONE, side by side, into
    `seen` - the answers a later `gather_facts([path], seen=seen)` reads
    instead of running. A project's listing can take seconds a path, and the
    paths do not wait on one another.

    AN INTERRUPT STOPS THEM ALL. It reaches the main thread alone, and each
    listing runs in a session of its own, so on its way out the prefetch sets
    the stop every listing runs under (`_LISTING_STOP`): each started group is
    torn down by `_proc_group.stop_and_drain` in the worker reading it, a
    listing not yet started never starts, and the pool is shut down before the
    interrupt goes on. The wait looks up every `_STOP_POLL_SECONDS` because a
    signal the kernel hands a worker thread wakes no blocked main thread."""
    ran = seen.setdefault("listings", {})
    commands = sorted(set(
        _gate_derive.listing_command(template, [path])
        for template in listing_templates(meta).values()
        for path in paths) - set(ran))
    if not commands:
        return
    stop, pool, futures = _started_listings(project, meta, commands, workers)
    try:
        _awaited_listings(stop, pool, futures)
        answers = [(cmd, fut.result()) for cmd, fut in zip(commands, futures)]
    except BaseException:
        _stopped_listings(stop, pool, futures)
        raise
    for command, res in answers:
        ran[command] = dict(_gate_derive.listing_fact(res), command=command)


def _started_listings(project, meta, commands, workers):
    """`(stop, pool, futures)` - each of `commands` submitted to a pool of
    threads, every one run under the one `stop` (`_LISTING_STOP`)."""
    stop = threading.Event()

    def under_stop(cmd):
        token = _LISTING_STOP.set(stop)
        try:
            return run_listing(project, meta, cmd, LISTING_TIMEOUT_SECONDS)
        finally:
            _LISTING_STOP.reset(token)
    pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=max(1, min(workers, len(commands))))
    futures = []
    try:
        futures = [pool.submit(under_stop, cmd) for cmd in commands]
    except BaseException:
        _stopped_listings(stop, pool, futures)
        raise
    return stop, pool, futures


def _awaited_listings(stop, pool, futures):
    """Wait for every one of `futures`, then shut `pool` down. The wait looks
    up every `_STOP_POLL_SECONDS` (`prefetch_listings` says why); an
    interrupt on the way is every listing stopped before it goes on."""
    try:
        pending = set(futures)
        while pending:
            _done, pending = concurrent.futures.wait(
                pending, timeout=_STOP_POLL_SECONDS)
    except BaseException:
        _stopped_listings(stop, pool, futures)
        raise
    pool.shutdown(wait=True)


def _stopped_listings(stop, pool, futures):
    """Every started listing torn down, those not yet started never started,
    and the pool shut down once its threads are out."""
    stop.set()
    for fut in futures:
        fut.cancel()
    pool.shutdown(wait=True)


def listings_in_background(project, meta, changed, seen, workers=PREFETCH_WORKERS):
    """Start every listing `gather_facts(project, meta, changed, seen=seen)`
    will ask (`listing_asks`) side by side, and answer `join`: `join()` waits
    for them and puts each answer into `seen`, where that gathering reads it
    instead of running the command; `join(stop=True)` tears them down and
    keeps none. The caller does its other work between the two, so a listing
    that takes seconds costs it the longer of the two rather than their sum.
    A listing whose thread raised is left out of `seen`, so the gathering
    runs it itself, exactly as it would have with no head start. An interrupt
    reaches the caller's thread alone, so a caller stopped before it joins
    calls `join(stop=True)` on its way out (`prefetch_listings` says why)."""
    ran = seen.setdefault("listings", {})
    commands = sorted(set(command for _key, command in listing_asks(meta, changed))
                      - set(ran))
    if not commands:
        return lambda stop=False: None
    stop_event, pool, futures = _started_listings(project, meta, commands, workers)

    def join(stop=False):
        if stop:
            _stopped_listings(stop_event, pool, futures)
            return
        _awaited_listings(stop_event, pool, futures)
        for command, fut in zip(commands, futures):
            if fut.cancelled() or fut.exception() is not None:
                continue
            ran[command] = dict(_gate_derive.listing_fact(fut.result()),
                                command=command)
    return join


def listing_asks(meta, changed):
    """`[(fact key, command)]` - every listing `gather_facts(changed)` runs,
    in its order: each recorded `{paths}` listing over `changed`, then the
    all-runners listing under `all`, asked only when a suite changed - it is
    what the walk arm reads its runners from, and nothing else here reads it."""
    asks = [(key, _gate_derive.listing_command(template, changed))
            for key, template in sorted(listing_templates(meta).items())]
    every = all_template(meta) if changed_suites(changed) else None
    return asks + ([("all", every)] if every else [])


def gather_facts(project, meta, changed, seen=None, sources=True):
    """Every observation `select` reads about `changed`, measured in `project`.

    `seen` carries what several gatherings over one tree ask once: the version
    answer, each listing command's answer, the tree's files and its Python
    sources. A caller with its own reading of the tree's files - a project that
    is no checkout - hands it in as `seen["files"]`; otherwise git's answer is
    read, and a tree git cannot list has no suites and no sources. `sources`
    False leaves the Python sources out, for a caller asking first whether the
    listing alone settles the question."""
    meta = meta if isinstance(meta, dict) else {}
    seen = {} if seen is None else seen
    derived = _derived(meta)
    edited = changed_suites(changed)
    asks = listing_asks(meta, changed)
    facts = {}
    if any(key in ("related", "all") for key, _command in asks):
        if "version" not in seen:
            seen["version"] = _gate_derive.version_facts(
                derived, lambda cmd: run_listing(project, meta, cmd,
                                                 GIT_TIMEOUT_SECONDS))
        facts.update(seen["version"])
    ran = seen.setdefault("listings", {})
    for key, command in asks:
        facts[key] = _listing_into(ran, project, meta, command)
    if "files" not in seen:
        seen["files"] = tree_files(project)
    files = seen["files"]
    facts["suites"] = [p for p in files or [] if _phases.is_suite_path(p)]
    # Read off the tree, not git's list: a deletion not yet staged is still
    # in the index, and the runner is handed the tree.
    facts["absent"] = sorted(
        p for p in changed or [] if isinstance(p, str) and p
        and not os.path.lexists(os.path.join(project, *p.split("/"))))
    # A changed suite is read for the walk arm whatever its language: the
    # lints that walk it are Python whether or not it is.
    if sources and files is not None \
            and (edited or any(p.endswith(".py") for p in changed or [])):
        if "sources" not in seen:
            seen["sources"] = _python_sources(project, files)
        facts["pySources"] = seen["sources"]
        facts["pyReading"] = _gathered_reading(
            project, meta, facts, seen, any(p.endswith(".py")
                                            for p in changed or []), edited)
    return facts


# --- the selection kept per tree identity ----------------------------------------
# THE ANSWER IS KEPT UNDER GIT'S OWN DIRECTORY, NOT IN THE TREE IT JUDGES. A file
# written beside the work is untracked in a project that does not ignore it, so
# keeping one would move the content identity the next ask is keyed on - and the
# recorder paths that identity leaves out are the recorder's, not a directory
# this module may invent. `<common git dir>/audit-selection` is in no tree, no
# ignore list and no record, and is shared by every worktree of one clone, as
# `_locks.lock_dir`'s directory is. THE KEY IS THE CALLER'S: this section holds
# what was measured under it, and reads one back only when the file names that
# very key. `run-test-gate.py` keeps two answers per task run here - the
# affected selection and the gate reach - each under a key of its own label
# (`run-test-gate.kept_key`), so a read-back over the launch's content reads
# both.
SELECTION_DIR = "audit-selection"
# Entries kept: the newest by write time, so a long-lived clone's directory
# holds the asks of its recent trees and no more. Doubled when a task run
# began keeping its reach beside its selection, so as many runs fit as
# before; a bound that evicted a launch's answers before its read-back costs
# the read-back its measurement again, never a wrong answer.
SELECTION_KEEP = 16
# A temp file this old is a killed writer's: `_mio.atomic_write_text` names one
# per call and removes it on every ordinary exit, so only a writer that never
# got to its `finally` leaves one, and a live writer's is seconds old at most.
SELECTION_TMP_STALE_SECONDS = 600
# 3: `near` is read over every selected suite, not only the python arm's, so an
# answer kept at 2 under a recorded listing lacks the `near` `keep_near` reads.
_SELECTION_VERSION = 3


def selection_store(project):
    """The directory the kept selections live in, or None when `project` is not
    a repository git can place."""
    try:
        got, _why = _loader.load_hooks_config(modname="audit__config").git_place(
            project, ["--git-common-dir"], timeout=GIT_TIMEOUT_SECONDS)
        common = (got or [""])[0]
        if not common:
            return None
        if not os.path.isabs(common):
            common = os.path.join(project, common)
        return os.path.join(os.path.realpath(common), SELECTION_DIR)
    except Exception:
        return None


def _selection_file(store, key):
    return os.path.join(
        store, hashlib.sha256(key.encode("utf-8")).hexdigest()[:40] + ".json")


def read_selection(project, key):
    """The answer kept under `key`, or None: no key, no store, no file, a file
    that does not parse, or one that names another key. A None is only ever
    the caller measuring, which is the direction that cannot be wrong."""
    store = selection_store(project) if key else None
    if store is None:
        return None
    try:
        with open(_selection_file(store, key), encoding="utf-8") as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        return None
    if (isinstance(kept, dict) and kept.get("version") == _SELECTION_VERSION
            and kept.get("key") == key and isinstance(kept.get("answer"), dict)):
        return kept["answer"]
    return None


def _prune_stale_temps(store):
    """Remove the temp files in `store` a killed writer left behind: a `.tmp`
    older than `SELECTION_TMP_STALE_SECONDS`. A younger one may be another
    process's write in flight, and is left. Never raises: a file that is gone
    already, or that cannot be removed, costs only the next write the try."""
    cutoff = time.time() - SELECTION_TMP_STALE_SECONDS
    for name in os.listdir(store):
        if not name.endswith(".tmp"):
            continue
        path = os.path.join(store, name)
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
        except OSError:
            continue


def write_selection(project, key, answer):
    """True when `answer` is kept under `key`. An answer JSON would not give
    back as it went in (a tuple reads back a list) is not kept, so what a later
    ask is served is exactly what this one was; any failure to write is False
    and costs only the next ask its measurement."""
    store = selection_store(project) if key else None
    if store is None:
        return False
    try:
        if json.loads(json.dumps(answer)) != answer:
            return False
        _mio.atomic_write_text(
            _selection_file(store, key),
            json.dumps({"version": _SELECTION_VERSION, "key": key,
                        "answer": answer}, sort_keys=True))
        held = sorted((os.path.getmtime(os.path.join(store, n)), n)
                      for n in os.listdir(store) if n.endswith(".json"))
        for _when, name in held[:max(0, len(held) - SELECTION_KEEP)]:
            os.remove(os.path.join(store, name))
        _prune_stale_temps(store)
        return True
    except (OSError, ValueError, TypeError):
        return False


# --- what is read of each Python file, kept by its content -------------------------
# THE WHOLE-ANSWER KEY ABOVE IS THE CALLER'S AND MOVES WITH EVERY BYTE OF THE
# TREE, so a task's second gate - the writer changed a file between the two -
# asks again, and nearly all of what it asks is per-file work over files that did
# not change: parsing every Python source, its imports, and what each runner's
# cases walk. That work is kept here, per file, under the file's own CONTENT: a
# path alone is not an identity (an edited file keeps its path), so every entry
# is under `(path, sha256 of the text read, digest of this module's code)`.
#
# TWO KINDS OF ENTRY. A file's own reading (`ok`: whether it parses, and its
# imports) depends on that file's text alone. A RUNNER'S WALK does not: it is
# followed through the modules the runner calls and imports, so its entry names
# every module and every stem the reading touched, with the content each had, and
# holds only while all of them still read the same. A module's parsed facts are
# not kept themselves - measured once on this repository, loading a serialized
# form of their syntax nodes took about as long as building them.
#
# THE KEPT READING IS NEVER TRUSTED OVER THE SOURCES: `select` takes a reading
# from `facts` only when its per-file digests are the sources' own, and measures
# otherwise, so a stale reading can slow a selection and cannot change one. The
# file sits beside the kept selections under a suffix their bound does not
# count, and is dropped as a whole when this module's code changes.
FACTS_PREFIX = "reading-"
FACTS_SUFFIX = ".facts"
# Reading files kept in the store: this code's, and the newest of other code's -
# two plugin copies asking one clone do not erase each other's.
FACTS_KEEP = 3
_FACTS_VERSION = 1


class _Tracked(object):
    """A lookup that remembers every key it was asked, with what it answered.
    The walk reading resolves modules and stems through two of them, so that
    what a runner's walk touched is known when it is kept: a class because the
    reading's own functions take their index as a mapping and reach it with
    `.get`, `[]` and `in`."""

    def __init__(self, lookup):
        self.lookup = lookup
        self.seen = {}

    def get(self, key, default=None):
        value = self.lookup(key)
        self.seen[key] = value
        return default if value is None else value

    def __getitem__(self, key):
        value = self.get(key)
        if value is None:
            raise KeyError(key)
        return value

    def __contains__(self, key):
        return self.get(key) is not None


def _kept_key(path, sha):
    return "%s\0%s" % (path, sha)


def _shas(sources):
    """`{path: sha256 of its text}` for every source that is text."""
    return dict((p, hashlib.sha256(t.encode("utf-8", "replace")).hexdigest())
                for p, t in sources.items() if isinstance(t, str))


def _pairs(value):
    return isinstance(value, list) and all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p)
        for p in value)


def _strings(value):
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def _usable_file(entry, want_refs):
    """True when a kept per-file entry is well formed and holds what is
    wanted: its imports, when asked for and when the file parses."""
    if not isinstance(entry, dict) or not isinstance(entry.get("ok"), bool):
        return False
    if "refs" in entry:
        refs = entry["refs"]
        if not (isinstance(refs, list) and len(refs) == 2
                and all(_strings(r) for r in refs)):
            return False
    return not want_refs or not entry["ok"] or "refs" in entry


def _file_entry(path, source, want_refs, trees):
    """The reading of one file: whether it parses and, asked for, its imports.
    `trees` is the parse cache of the call, which this fills."""
    if path not in trees:
        trees[path] = _parse(path, source)
    tree = trees[path]
    entry = {"ok": tree is not None}
    if want_refs and tree is not None:
        names, scripts = _refs(path, source, tree)
        entry["refs"] = [sorted(names), sorted(scripts)]
    return entry


def _walk_entry_holds(entry, status, stems):
    """True when a kept walk is well formed and every module and stem it
    touched reads as it did: `status(path)` is a module's content digest, or ""
    for none, and `stems` is the stem-to-module map of this tree."""
    return (isinstance(entry, dict) and _strings(entry.get("roots"))
            and _pairs(entry.get("deps")) and _pairs(entry.get("stems"))
            and all(status(path) == sha for path, sha in entry["deps"])
            and all((stems.get(stem) or "") == path
                    for stem, path in entry["stems"]))


def _read_walk(runner, load, stems, status):
    """What `runner` walks and everything the reading touched to know it. Each
    runner is read over caches of its own: a shared cache would answer one
    runner from what another's reading touched, and the touched set kept would
    then be short of what the answer depends on."""
    modules, stem_map = _Tracked(load), _Tracked(stems.get)
    index = {"modules": modules, "stems": stem_map, "names": {}, "summaries": {}}
    roots = sorted(runner_walks(runner, index))
    return {"roots": roots,
            "deps": [[p, status(p)] for p in sorted(modules.seen)],
            "stems": [[s, stem_map.seen[s] or ""] for s in sorted(stem_map.seen)]}


def _walk_readings(sources, shas, entries, runners, held, trees):
    """`({runner: roots or None}, kept)` - what each of `runners` walks, from a
    kept entry that still holds or by reading it; None for a runner that is no
    parsed `.py` module. A module's facts are built when a reading first asks
    for it, and once for all the runners."""
    ok = set(p for p, e in entries.items() if e["ok"] and p.endswith(".py"))
    by_stem = {}
    for path in sorted(ok):
        by_stem.setdefault(path.rsplit("/", 1)[-1][:-3], []).append(path)
    stems = dict((s, ps[0]) for s, ps in by_stem.items() if len(ps) == 1)
    built = {}

    def load(path):
        if path not in ok:
            return None
        if path not in built:
            if path not in trees:
                trees[path] = _parse(path, sources[path])
            built[path] = (_module_facts(path, trees[path])
                           if trees[path] is not None else None)
        return built[path]

    def status(path):
        return shas[path] if path in ok else ""

    walks, kept = {}, {}
    for runner in sorted(set(runners)):
        if runner not in ok:
            walks[runner] = None
            continue
        key = _kept_key(runner, shas[runner])
        entry = held.get(key)
        if not _walk_entry_holds(entry, status, stems):
            entry = _read_walk(runner, load, stems, status)
        walks[runner] = entry["roots"]
        kept[key] = entry
    return walks, kept


def read_python(sources, runners=None, want_refs=False, held=None, trees=None):
    """`(reading, kept)` - what the selection reads of `sources`: `shas`, the
    digest of each text; `refs`, `{path: [names, scripts] or None}` when
    `want_refs`; `walks`, `{runner: sorted roots or None}` when `runners` is
    given. `held` is what an earlier reading kept (`read_facts`): an entry is
    used only when its path AND its content digest are this source's, and
    otherwise the file is read again. `kept` is every entry this reading holds,
    for `write_facts`. `trees` is a parse cache the caller shares between
    readings."""
    held = held if isinstance(held, dict) else {}
    held_files = held.get("files") if isinstance(held.get("files"), dict) else {}
    held_walks = held.get("walks") if isinstance(held.get("walks"), dict) else {}
    trees = trees if trees is not None else {}
    shas = _shas(sources)
    entries, kept_files = {}, {}
    for path in sorted(shas):
        key = _kept_key(path, shas[path])
        entry = held_files.get(key)
        if not _usable_file(entry, want_refs):
            entry = _file_entry(path, sources[path], want_refs, trees)
        entries[path] = entry
        kept_files[key] = entry
    walks, kept_walks = None, {}
    if runners is not None:
        walks, kept_walks = _walk_readings(sources, shas, entries, runners,
                                           held_walks, trees)
    reading = {"shas": shas,
               "refs": dict((p, e.get("refs")) for p, e in entries.items())
               if want_refs else None,
               "walks": walks}
    return reading, {"files": kept_files, "walks": kept_walks}


def _reading_of(facts, sources, runners, want_refs, trees):
    """The reading `select` judges from: the one `gather_facts` made, when its
    digests are exactly these sources' and it holds what is asked, else one
    measured here. Never a reading of other sources."""
    held = facts.get("pyReading")
    if (isinstance(held, dict) and held.get("shas") == _shas(sources)
            and (not want_refs or isinstance(held.get("refs"), dict))
            and (runners is None or (isinstance(held.get("walks"), dict)
                                     and all(r in held["walks"]
                                             for r in runners)))):
        return held
    return read_python(sources, runners, want_refs, None, trees)[0]


def _code_digest():
    """A digest of what this module's readings are made by - its own bytes,
    those of the one reading of a module's imports it asks
    (`_gate_blocks.imported_names`), and the interpreter's syntax-tree version
    - or None when either file cannot be read, and then nothing is kept or
    read."""
    try:
        paths = (_loader.script_path("_affected_tests.py"),
                 _loader.script_path("_gate_blocks.py"))
        body = b""
        for path in paths:
            with open(path, "rb") as fh:
                body += fh.read() + b"\0"
    except (OSError, ImportError, ValueError):
        return None
    return hashlib.sha256(b"%d.%d\0" % sys.version_info[:2] + body).hexdigest()


def _facts_file(store, code):
    return os.path.join(store, FACTS_PREFIX + code[:32] + FACTS_SUFFIX)


def read_facts(project, code):
    """`{files, walks}` kept under `code`, or an empty one: no code, no store,
    no file, one that does not parse or names other code. An empty answer is
    only ever the caller measuring."""
    empty = {"files": {}, "walks": {}}
    store = selection_store(project) if code else None
    if store is None:
        return empty
    try:
        with open(_facts_file(store, code), encoding="utf-8") as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        return empty
    if (isinstance(kept, dict) and kept.get("version") == _FACTS_VERSION
            and kept.get("code") == code and isinstance(kept.get("files"), dict)
            and isinstance(kept.get("walks"), dict)):
        return {"files": kept["files"], "walks": kept["walks"]}
    return empty


def _merged_facts(held, kept):
    """`held` and `kept` as one: every entry `kept` holds, after the entries of
    `held` it does not - the newest of those, no more than `kept` holds, so a
    tree's edits leave history bounded by the tree's own size."""
    merged = {}
    for section in ("files", "walks"):
        current = kept.get(section) or {}
        stale = [(k, v) for k, v in (held.get(section) or {}).items()
                 if k not in current]
        merged[section] = dict(stale[max(0, len(stale) - len(current)):]
                               + list(current.items()))
    return merged


def write_facts(project, code, held, kept):
    """True when the reading is written, False when there is nothing new to
    keep or it could not be: no code, no store, a failed write. A False costs
    only the next ask its measurement."""
    store = selection_store(project) if code else None
    if store is None:
        return False
    merged = _merged_facts(held, kept)
    if merged == {"files": held.get("files"), "walks": held.get("walks")}:
        return False
    try:
        _mio.atomic_write_text(
            _facts_file(store, code),
            json.dumps({"version": _FACTS_VERSION, "code": code,
                        "files": merged["files"], "walks": merged["walks"]}))
        mine = _facts_file(store, code)
        others = sorted(
            (os.path.getmtime(os.path.join(store, n)), n)
            for n in os.listdir(store)
            if n.startswith(FACTS_PREFIX) and n.endswith(FACTS_SUFFIX)
            and os.path.join(store, n) != mine)
        for _when, name in others[:max(0, len(others) - (FACTS_KEEP - 1))]:
            os.remove(os.path.join(store, name))
        _prune_stale_temps(store)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _gathered_reading(project, meta, facts, seen, python, edited):
    """The reading `gather_facts` hands `select`: the Python sources' imports
    when a `.py` changed, and the walks of the runners when a suite did, each
    from what an earlier ask kept for the same content, and then kept. Asked
    twice over one `seen` with the same needs, it is read once."""
    sources = seen["sources"]
    runners = None
    if edited:
        runners, why = _walk_runners(
            meta, facts, dict((p, None) for p, t in sources.items()
                              if isinstance(t, str)))
        runners = None if why else runners
    need = (bool(python), tuple(runners) if runners is not None else None)
    if seen.get("reading", (None, None))[0] == need:
        return seen["reading"][1]
    code = _code_digest()
    held = read_facts(project, code)
    reading, kept = read_python(sources, runners, bool(python), held)
    write_facts(project, code, held, kept)
    seen["reading"] = (need, reading)
    return reading


# --- which declared files a gate's suites reach -----------------------------------
# A PASSED GATE RUN IS EVIDENCE ONLY FOR THE FILES ITS SUITES READ. A gate whose
# suites never open a document the task edits, or never import a tool it edits,
# stays green whatever that file now says. So `run-test-gate.py` asks, on a
# task's measured run, which of the task's declared files no suite of that run
# reaches. Each file goes through `select` ALONE, over the gathering above
# shared with the run's affected steps (`seen`): a listing handed every changed
# path at once cannot say which of them each suite it names is for.
def related_reach(meta, facts, runs):
    """The suites of `runs` among the recorded related listing's answer for one
    path, when that listing may be read (`_untrusted`); else []. `select` adds
    every one of them to its answer and no later arm takes one away, so the
    path is reached whatever the rest say."""
    if "related" not in listing_templates(meta) or _untrusted(meta, facts):
        return []
    listed, why = _ran(facts, "related")
    return [] if why else [p for p in listed if p in set(runs)]


def path_reach(project, meta, phase, entries, runs, path, seen):
    """`{suites, widen, settled}` - the selection's answer for `path` alone, in
    the shape `_manifest_phases.gate_reach_gaps` compares: the suites it
    selects, the widening it could not answer past, and whether one of
    `entries` is the unscoped call that runs every suite of the selection.

    THE IMPORT GRAPH IS READ ONLY WHEN THE LISTING LEAVES THE QUESTION OPEN.
    Walking every Python source of a large tree costs seconds a path, and a
    path the trusted related listing already reaches a suite of `runs` for is
    reached whatever the graph adds; only the rest pay for `select` whole."""
    early = gather_facts(project, meta, [path], seen=seen, sources=False)
    listed = related_reach(meta, early, runs)
    if listed:
        return {"suites": listed, "widen": None, "settled": False}
    info = select([path], meta,
                  gather_facts(project, meta, [path], seen=seen)
                  if path.endswith(".py") or changed_suites([path]) else early)
    picked = [s.get("path") for s in (info.get("suites") or info.get("selected")
                                      or []) if isinstance(s, dict)]
    _steps, after = steps_for(info, phase, meta, project, entries)
    widen = info.get("widen")
    if widen and info.get("support") and after.get("widen") is None:
        # The test-support widening a declared unscoped call settles.
        widen = None
    settled = (after.get("widen") is None
               and bool(picked or info.get("support"))
               and not after.get("suites"))
    return {"suites": picked, "widen": widen, "settled": settled}


def reach_answers(project, meta, phase, entries, runs, paths, seen):
    """`{path: path_reach(...)}` for each of `paths`, their listings run side by
    side first (`prefetch_listings`) into the `seen` the run's affected
    gathering already filled, so a command it ran is not run again."""
    prefetch_listings(project, meta, paths, seen)
    return dict((path, path_reach(project, meta, phase, entries, runs, path,
                                  seen)) for path in paths)


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
