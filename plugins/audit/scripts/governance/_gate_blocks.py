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

EVERY SELECTED BLOCK HAS A STATED RELATION TO THE CHANGE, read from names,
never a run, and over-approximating:

- the test file's own change (`test_blocks`): every block that runs a
  top-level function the task added, removed or edited in the suite, or that
  names a top-level non-function binding (a fixture constant, a helper class)
  the task changed;
- a changed module's change (`select_blocks`): every block whose functions
  name a top-level name the task changed - as a name, an attribute or a
  string. A change to the entry point of the suite's own module also selects
  every block naming that module's file, which is how a case running it as a
  program is found. The changed modules are the suite's own module and any
  changed module it or the suite imports, a test-support module included;
- a changed name no block names (`reverse_reach`): the blocks naming the
  first caller each path up from it meets.

A FILE NEW AT HEAD HAS NO CALLER AT HEAD, so it is read by its names alone
(`changed_names`): the names only an import binds reach a block only through a
module importing the file, whose import is that module's own changed name, and
its main guard and the pinned path preamble's statements (`pinned_preamble`)
act on nothing outside it, so they reach a block only through a module
importing the file or a block naming it (`new_file_token`). Any other of its
statements binding no name - a registration into another module's table, a
`sys.path` or environment write - acts on code that never names the file, and
runs the suite whole. Its blocks are those reaching its names plus those
reaching the changed names of the modules that import it.

A FILE THE CHANGE DELETES is read as changed in every name and statement it
held, and is never set aside as imported by neither side: what read it did so
at HEAD, where this reading does not walk, so a statement of it binding no
name, or a name of it no block names, runs the suite whole.

A change the cut cannot relate runs the suite whole, said: a changed top-level
statement of a file HEAD holds binding no name, a new file's statement binding
no name that is neither its main guard nor the pinned preamble, a name of a
deleted file nothing relates, a changed name the suite's
driver reads, a walk reaching an entry point, a changed name of the suite's
own module nothing relates, an empty selection, and a cut past
`executor.taskGateBlockShare`.
Whatever a cut leaves out is owed to the phase gate, which runs the suite
whole over the final tree (`run-test-gate.staged_cuts` records it so).

A LEAF. It imports `_output` and `_staged_cases` and nothing else, so the
reader that rewrites a gate's commands (`run-test-gate.py`) and its cases can
ask it without the selection's import graph. The reading of what a module
imports (`imported_names`, `module_names`) lives here for that reason, and the
selection's import graph (`_affected_tests._refs`) asks it, so a block cut and
a suite selection relate a module through the same imports. The pinned
preamble is read from the lints directory as text, never imported.

Stdlib only, Python 3.8 compatible. The cases are in
`tests/test__gate_blocks.py`.
"""
import ast
import functools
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
    """`{"tree", "named", "loose", "loud", "defs", "imported"}` of a
    module's text - its ast, each top-level name with the dump of every
    statement binding it, the dumps of the statements binding none (the module
    docstring left out), those of them that are not a main guard
    (`_is_main_guard`), its top-level functions and classes by name, and the
    names only an
    import binds - or None when it does not parse. Read once and handed to
    every question below, since a suite this cuts can run to tens of
    thousands of lines. A dump carries no line numbers, so code that only
    moved reads the same."""
    tree = _staged_cases.parse(text)
    if tree is None:
        return None
    named, loose, loud, other = {}, [], [], set()
    for at, node in enumerate(tree.body):
        if at == 0 and _is_docstring(node):
            continue
        dump = ast.dump(node, include_attributes=False)
        names = _bound(node)
        if not names:
            loose.append(dump)
            if not _is_main_guard(node):
                loud.append(dump)
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            other.update(names)
        for name in names:
            named.setdefault(name, []).append(dump)
    defs = dict((n.name, n) for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)))
    return {"tree": tree, "named": named, "loose": loose, "loud": loud,
            "defs": defs, "imported": set(named) - other}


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


def _is_main_guard(node):
    """Whether a top-level statement is a main guard - an `if` comparing
    `__name__` equal to `"__main__"` - with no `else`: a body that runs only
    when the file is started as a program."""
    test = getattr(node, "test", None)
    return (isinstance(node, ast.If) and not node.orelse
            and isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and isinstance(test.left, ast.Name) and test.left.id == "__name__"
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__")


def runs_as_program(tree):
    """Whether a module's tree holds a top-level main guard (`_is_main_guard`):
    code it runs only when started as a program, a run of its own no import of
    it makes."""
    return any(_is_main_guard(node) for node in tree.body)


# Where the pinned path preamble is held: `PATH_PREAMBLE`, a triple-quoted
# string assigned at the start of a line of the lints' output module.
PREAMBLE_FILE = "_output_lints.py"
PREAMBLE_NAME = "PATH_PREAMBLE = "


@functools.lru_cache(maxsize=None)
def pinned_preamble(lints_dir=None):
    """The text of the pinned path preamble (`PATH_PREAMBLE` in
    `PREAMBLE_FILE` under `lints_dir`, `_output.LINTS_DIR` when None), read as
    text and never imported, or "" when no such file or assignment is there:
    an installed plugin carries no lints, and then no statement of a new file
    is taken for the preamble, so such a statement runs the suite whole."""
    path = os.path.join(lints_dir or _output.LINTS_DIR, PREAMBLE_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
    except (IOError, OSError, UnicodeDecodeError):
        return ""
    quote = "'" * 3
    start = src.find("\n" + PREAMBLE_NAME + quote)
    if start < 0:
        return ""
    start += 1 + len(PREAMBLE_NAME)
    end = src.find(quote, start + len(quote))
    if end < 0:
        return ""
    try:
        text = ast.literal_eval(src[start:end + len(quote)])
    except (SyntaxError, ValueError):
        return ""
    return text if isinstance(text, str) else ""


def _methods(read, name):
    """The method names of the top-level class `name` in a `reading`."""
    node = (read or {}).get("defs", {}).get(name)
    if not isinstance(node, ast.ClassDef):
        return set()
    return set(n.name for n in node.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))


def changed_names(head, now, preamble=""):
    """`(names, why)` - the top-level names whose binding statements differ
    between two `reading`s, HEAD's and the working tree's (added, removed or
    edited), a changed class's methods with it, and None; or `(None, why)`
    when a copy does not parse or a top-level statement binding no name
    changed, which no name can place.

    A HEAD reading of `NEW` is a file new at HEAD: every name in it changed,
    but a name only an import binds (`os`, the path preamble's `_output`):
    that name is another module, every reader of it inside the file is a
    changed name already, and a reader outside reaches it only through a
    module importing the file - whose import of it is that module's own
    changed name. Its main guard and the statements of the pinned preamble
    (`preamble`, the text `pinned_preamble` reads) are no change a name must
    place either: neither acts on anything outside the file, nothing at HEAD
    runs them, and what reaches them is a module importing the file or a
    block naming it, which `select_blocks` selects by `new_file_token`. Any
    other statement of it binding no name can act on code that never names
    the file, so it cannot be placed. An existing file's changed statement
    binding no name still cannot be placed, and its changed import is still a
    changed name."""
    if now is None:
        return None, "the working copy does not parse"
    if head is None:
        return None, "HEAD's copy does not parse"
    before = {"named": {}, "loose": [], "defs": {}} if head is NEW else head
    if head is NEW:
        quiet = (reading(preamble) or {}).get("loose") or []
        if any(dump not in quiet for dump in now["loud"]):
            return None, ("a top-level statement of the new file binds no "
                          "name and is neither its main guard nor the pinned "
                          "path preamble (a registration, a sys.path or "
                          "environment write), so it can act on code that "
                          "never names the file and no block can be named "
                          "for it")
    elif sorted(now["loose"]) != sorted(before["loose"]):
        return None, ("a top-level statement that binds no name changed (a "
                      "main guard, a bare call), so no block can be named "
                      "for it")
    names = set()
    for name in set(now["named"]) | set(before["named"]):
        if now["named"].get(name) != before["named"].get(name):
            names.add(name)
            names |= _methods(now, name) | _methods(before, name)
    if head is NEW:
        names -= now["imported"]
    return names, None


# A HEAD reading standing for a file HEAD does not hold.
NEW = {"new": True}


def new_file_token(path):
    """What a block's names carry when one of its functions names the file
    `path` new at HEAD (`block_mentions`' `new_files`): the one way a block
    reaches that file's statements binding no name other than through a
    module importing it."""
    return "<the new file %s>" % (posixpath.basename(path),)


# --- who names what --------------------------------------------------------------
def mentions(node, strings=True, bare=True):
    """Every name `node` reads or hands on: a bare name (unless `bare` is
    false), an attribute's name, and - unless `strings` is false - an
    identifier-shaped string (a `getattr`, a dispatch table), each the same to
    a reader that over-approximates."""
    out = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            if bare:
                out.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            out.add(sub.attr)
        elif strings and isinstance(sub, ast.Constant) \
                and isinstance(sub.value, str) and _IDENT.match(sub.value):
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


def block_mentions(text, read, rows, file_names=(), new_files=()):
    """`{label: set(names)}` - for each row of `rows`, every name its block's
    functions read (`mentions` over each function `stage_reach` places in it),
    plus `FILE_TOKEN` when one of them holds a string naming one of
    `file_names` - directly, or through a top-level constant of the suite
    that does - and `new_file_token(f)` for each file `f` of `new_files` it
    names the same way. `read` is the suite's `reading`."""
    reach = _staged_cases.stage_reach(text, rows, tree=read["tree"]) or {}
    values = _string_values(read["tree"])
    tokens = [(FILE_TOKEN, tuple(file_names))] + [
        (new_file_token(f), (posixpath.basename(f),)) for f in new_files]
    tokens = [(token, names) for token, names in tokens if names]
    naming = dict((token, set(k for k, texts in values.items()
                              if any(f in t for t in texts for f in names)))
                  for token, names in tokens)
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
            said = said | set(token for token, names in tokens
                              if said & naming[token] or any(
                                  f in s for s in strings for f in names))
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


# --- which modules a text imports -------------------------------------------------
# THE ONE READING OF WHAT A MODULE IMPORTS, asked by the block cut here
# (`imports_module`) and by the selection's import graph
# (`_affected_tests._refs`), so a suite reaching a module through a dotted, a
# relative or a literal-named dynamic import is related by both or by neither.
# The calls that import a module named by their first argument: a literal there
# is read as the import it performs.
IMPORT_CALLS = ("import_module", "__import__")


def module_names(path):
    """Every dotted name `path` can be imported under: the whole path's and each
    shorter suffix's. A project that puts several directories on `sys.path` and
    imports by bare basename is read as correctly as one with packages, at the
    price of selecting MORE when two files share a basename - the safe side."""
    if not path.endswith(".py"):
        return []
    parts = path[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return [".".join(parts[i:]) for i in range(len(parts))]


def _prefixes(dotted):
    parts = dotted.split(".")
    return [".".join(parts[:i + 1]) for i in range(len(parts))]


def _relative_base(path, level):
    """The package parts a relative import `level` dots deep starts from, in
    the module at `path`. With no path, none: the import is read by its own
    names, which `module_names`' suffixes still match."""
    if not path or not level:
        return []
    package = path.split("/")[:-1]
    return package[:max(len(package) - level + 1, 0)]


def import_call_name(call):
    """The dotted module name a call importing by a literal (`IMPORT_CALLS`:
    `importlib.import_module("a.b")`, `__import__("a.b")`) imports, its
    leading dots kept for a relative one - or None for any other call, and
    for a name computed at runtime, which is not guessed."""
    func = call.func
    name = getattr(func, "attr", None) or getattr(func, "id", None)
    if name not in IMPORT_CALLS or not call.args:
        return None
    first = call.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str) \
            and first.value.strip("."):
        return first.value
    return None


def _call_package(call):
    """The literal `package` argument of an `import_module(name, package)`
    call, as parts, or None."""
    given = call.args[1] if len(call.args) > 1 else next(
        (k.value for k in call.keywords if k.arg == "package"), None)
    if isinstance(given, ast.Constant) and isinstance(given.value, str) \
            and given.value:
        return given.value.split(".")
    return None


def imported_names(tree, path=None):
    """Every dotted module name `tree` imports, each with its parent packages
    (importing one runs them): `import a.b`; `from a.b import c` - and
    `a.b.c`, since `c` may be a module; a relative `from . import x` or
    `from .m import y`, resolved against the package of `path` when it is
    given; and a module an `IMPORT_CALLS` call names by a literal
    (`import_call_name`), a relative one resolved against its literal
    `package` argument or, without one, like a relative `from`."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.update(_prefixes(alias.name))
        elif isinstance(node, ast.ImportFrom):
            base = _relative_base(path, node.level)
            stem = ".".join(base + ([node.module] if node.module else []))
            if stem:
                names.update(_prefixes(stem))
            names.update("%s.%s" % (stem, a.name) if stem else a.name
                         for a in node.names if a.name != "*")
        elif isinstance(node, ast.Call):
            dotted = import_call_name(node)
            if dotted is None:
                continue
            level = len(dotted) - len(dotted.lstrip("."))
            anchor = _call_package(node) if level else None
            if anchor is not None:
                base = anchor[:max(len(anchor) - level + 1, 0)]
            else:
                base = _relative_base(path, level)
            names.update(_prefixes(".".join(base + [dotted.lstrip(".")])))
    return names


def imports_module(read, path):
    """Whether a module `reading` imports the module at `path` - by any name
    `module_names` gives it, through any import `imported_names` reads (a
    dotted, a relative, or a literal-named `importlib.import_module`) - or
    names its file in a string (a loader called with the file's name)."""
    base = posixpath.basename(path)
    stem = posixpath.splitext(base)[0]
    if set(module_names(path)) & imported_names(read["tree"]):
        return True
    for node in ast.walk(read["tree"]):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and node.value in (base, stem):
            return True
    return False


# --- a changed name no block names, related through its callers -------------
# A CHANGED NAME NO BLOCK NAMES IS WALKED UP TO ITS CALLERS (`reverse_reach`),
# inside its own module and from a module the suite's own module imports into
# it, until each path meets a name some block names: those blocks are what the
# change reaches, each with the caller it reaches it through. A path stops at
# the first named caller, so a block reaching the change only past that caller
# is not selected - it is the phase gate's, which runs every block a task gate
# cut away (`run-test-gate.staged_cuts` records the suite as owed to it). A
# walk that meets the suite's own driver (code no block runs, such as its main
# guard or a module-level fixture), or reaches an entry point of the suite's
# own module, runs the suite whole: past either the change reaches every
# block. One that relates nothing runs the suite whole too: a change no block
# can be shown to read is never stood for by an unrelated block.


def callers(read):
    """`{name: set(names)}` - for each top-level name of a module `reading`,
    the top-level names whose binding statements mention it (`mentions`)."""
    out = {}
    own = set(read["named"])
    for node in read["tree"].body:
        bound = _bound(node)
        if not bound:
            continue
        for name in mentions(node) & own:
            for caller in bound:
                if caller != name:
                    out.setdefault(name, set()).add(caller)
    return out


def entry_names(read):
    """The names a module `reading` is started by: `ENTRY_NAMES` it binds and
    every top-level name a statement binding none (its main guard) reads."""
    own = set(read["named"])
    out = set(ENTRY_NAMES) & own
    for node in read["tree"].body:
        if not _bound(node) and not _is_docstring(node):
            out |= mentions(node) & own
    return out


def driver_names(text, read, rows):
    """Every name the suite's driver reads: the top-level statements that are
    not a function or a class, and the functions no row of `rows` reaches
    (`stage_reach`) - the code that runs whatever block is chosen."""
    reach = _staged_cases.stage_reach(text, rows, tree=read["tree"]) or {}
    out = set()
    for at, node in enumerate(read["tree"].body):
        if at == 0 and _is_docstring(node):
            continue
        if isinstance(node, ast.ClassDef):
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name in reach:
            continue
        # Strings left out: a suite's fixture constants are text, and a word
        # in one is not code the driver runs.
        out |= mentions(node, strings=False)
    return out


def reverse_reach(seeds, modules, named, driver):
    """`{"hits", "whole", "loose"}` - where the changed names `seeds`
    (`[(module path, name)]`) that no block names lead. `modules` is
    `{path: {"read", "owner"}}`: each changed module's `reading` and whether
    the suite is its own suite; `named` is `block_mentions`' answer; `driver`
    `driver_names`'.

    `hits` is `{label: [(name, via)]}` - each block naming a caller `via` that
    a path from the changed `name` met first; `whole` the sentence for a path
    that met the driver or an owner's entry point (`entry_names`), else None;
    `loose` the seeds whose every path met nothing, by module."""
    graph = dict((path, callers(m["read"])) for path, m in modules.items())
    entries = dict((path, entry_names(m["read"])) for path, m in modules.items()
                   if m["owner"])
    into = {}
    for path, m in modules.items():
        into[path] = [other for other, o in modules.items()
                      if other != path and imports_module(o["read"], path)]
    said_by = {}
    for label, said in named.items():
        for name in said:
            said_by.setdefault(name, []).append(label)
    hits, loose = {}, {}
    for path, seed in seeds:
        met, seen, todo = False, set([(path, seed)]), [(path, seed)]
        while todo:
            where, name = todo.pop(0)
            if (where, name) != (path, seed) and name in driver:
                return {"hits": hits, "whole": (
                    "%s reaches %s, which the suite's driver reads (code no "
                    "block runs), so every block runs past it" % (seed, name)),
                    "loose": loose}
            if (where, name) != (path, seed) and name in entries.get(where, ()):
                return {"hits": hits, "whole": (
                    "%s reaches %s, an entry point of %s, so every block that "
                    "starts it runs past it" % (seed, name, where)),
                    "loose": loose}
            if (where, name) != (path, seed) and name in said_by:
                met = True
                for label in said_by[name]:
                    if (seed, name) not in hits.setdefault(label, []):
                        hits[label].append((seed, name))
                continue
            ups = [(where, c) for c in graph[where].get(name, ())]
            for other in into[where]:
                ups += [(other, n) for n in _users(modules[other]["read"],
                                                   name, where)]
            for up in sorted(ups):
                if up not in seen:
                    seen.add(up)
                    todo.append(up)
        if not met:
            loose.setdefault(path, []).append(seed)
    return {"hits": hits, "whole": None, "loose": loose}


def _users(read, name, path):
    """The top-level names of a module `reading` whose binding statements read
    `name` of the module at `path` it imports - how a module that imports
    another reaches one of its names: as an attribute (`alias.name`), as an
    identifier-shaped string (a `getattr`), or as the bare name a
    `from x import name [as y]` or `from x import *` of that module binds. A
    bare name it binds any other way is its own, the same word only, and no
    path to `path`."""
    bare = _bare_names(read, path, name)
    out = set()
    for node in read["tree"].body:
        bound = _bound(node)
        if bound and (name in mentions(node, bare=False) or bare & set(
                n.id for n in ast.walk(node) if isinstance(n, ast.Name))):
            out.update(bound)
    return out


def _bare_names(read, path, name):
    """The bare names under which a module `reading` holds `name` of the
    module at `path`: each `from x import name [as y]` of it, and `name`
    itself under `from x import *`."""
    stem = posixpath.splitext(posixpath.basename(path))[0]
    out = set()
    for node in ast.walk(read["tree"]):
        if not isinstance(node, ast.ImportFrom) or not node.module \
                or node.module.split(".")[-1] != stem:
            continue
        for alias in node.names:
            if alias.name in (name, "*"):
                out.add(alias.asname or name)
    return out


def _shown(names):
    """At most two names of a block's relation, and how many more."""
    names = sorted(set(names))
    more = len(names) - 2
    return ", ".join(names[:2]) + (" and %d more" % (more,) if more > 0 else "")


def _reason(own, direct, reached):
    """The relation one selected block has to the change, in words."""
    parts = []
    if own:
        parts.append("the task's own case")
    if direct:
        parts.append("names %s" % (_shown(direct),))
    for name, via in reached:
        parts.append("reaches %s via caller %s" % (name, via))
    if len(parts) > 3:
        parts = parts[:3] + ["%d more" % (len(parts) - 3,)]
    return "; ".join(parts)


def select_blocks(suite, suite_head, suite_wt, modules, share=None,
                  owners=None, preamble=None):
    """`{suite, total, blocks, whole, lines}` - the blocks of the staged suite
    `suite` a task's gate runs for this change. `suite_head` and `suite_wt` are
    the suite's text at HEAD (None when it is new) and in the working tree;
    `modules` is `[(path, head_text, wt_text)]` for each changed module the cut
    relates to the suite, a HEAD text of None for a module new at HEAD and a
    working text of None or blank for a module the change deletes;
    `owners` the paths among them whose own suite it is (every one when None)
    - the others are modules the suite or an owner imports, a test-support
    module among them; `share` the fraction of the suite's blocks past which
    the suite runs whole; `preamble` the pinned preamble's text
    (`pinned_preamble` when None).

    `whole` is the reason the suite runs whole, else None and `blocks` names
    the labels to run in table order, each with its relation to the change on
    the cut line: the task's own case (`test_blocks`), a changed name it names
    (the direct half), or a changed name it reaches through a caller it names
    (`reverse_reach`). A module new at HEAD is related by its names and by a
    block naming its file (`changed_names`, `new_file_token`); a module the
    change deletes is never set aside, and a name of it nothing relates runs
    whole, since what read it did so at HEAD. A suite whose
    table cannot be read, a suite new at HEAD, a change that cannot be
    placed, a change the suite's driver reads, a walk reaching an entry
    point, a changed name of the suite's own module nothing relates, an empty
    selection and a cut past `share` each run whole - said. No block is ever selected without a relation."""
    now = reading(suite_wt)
    rows = _staged_cases.stage_rows(suite_wt, tree=now["tree"]) \
        if now is not None else None
    owners = set(p for p, _h, _w in modules) if owners is None else set(owners)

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
    files = tuple(posixpath.basename(p) for p in owners)
    fresh = [path for path, head, _wt in modules if head is None]
    gone = set(path for path, head, wt in modules
               if head is not None and not (wt or "").strip())
    preamble = pinned_preamble() if preamble is None else preamble
    named = block_mentions(suite_wt, now, rows, file_names=files,
                           new_files=fresh)
    driver = driver_names(suite_wt, now, rows)
    direct, seeds, reads, apart = {}, [], {}, []
    parsed = [(path, NEW if head is None else reading(head), reading(wt))
              for path, head, wt in modules]
    held = [now] + [r for p, _h, r in parsed if p in owners and r is not None]
    for path, mod_head, mod_now in parsed:
        if path not in owners and path not in gone and not any(
                imports_module(r, path) for r in held):
            apart.append(path)
            continue
        names, why = changed_names(mod_head, mod_now, preamble)
        if names is None:
            return whole("%s: %s" % (path, why))
        read_by_driver = sorted(names & driver)
        if read_by_driver:
            return whole("%s changed %s, which the suite's driver reads (code "
                         "no block runs), so every block runs past it"
                         % (path, _shown(read_by_driver)))
        reads[path] = {"read": mod_now, "owner": path in owners}
        looked = set(names)
        if path in owners and names & set(ENTRY_NAMES):
            looked.add(FILE_TOKEN)
        if mod_head is NEW:
            # Its statements binding no name run for a block naming it.
            looked.add(new_file_token(path))
        for label, said in named.items():
            if said & looked:
                direct.setdefault(label, set()).update(said & looked)
        told = set().union(*named.values()) if named else set()
        if FILE_TOKEN in looked and FILE_TOKEN in told:
            # A block running the module as a program reaches its entry.
            told = told | set(ENTRY_NAMES)
        seeds += [(path, n) for n in sorted(names) if n not in told]
    walked = reverse_reach(seeds, reads, named, driver)
    if walked["whole"]:
        return whole(walked["whole"])
    loose_gone = dict((p, n) for p, n in walked["loose"].items() if p in gone)
    if loose_gone:
        path = sorted(loose_gone)[0]
        return whole("%s is deleted by the change and held %s, which no block "
                     "names - what read it did so at HEAD, which this reading "
                     "does not walk" % (path, _shown(loose_gone[path])))
    loose_own = dict((p, n) for p, n in walked["loose"].items() if p in owners)
    if loose_own:
        path = sorted(loose_own)[0]
        return whole("%s changed %s, which no block names and no caller a "
                     "block names reaches, so nothing relates it to a block"
                     % (path, _shown(loose_own[path])))
    chosen = set(from_test) | set(direct) | set(walked["hits"])
    picked = [label for label, _fn in rows if label in chosen]
    if not picked:
        return whole("no block reads what the task changed, so no block can "
                     "stand for it")
    if share is not None and len(picked) > share * len(rows):
        return whole("the cut would be %d of %d blocks, past the %.0f%% "
                     "executor.taskGateBlockShare names" % (
                         len(picked), len(rows), share * 100))
    shown = ["%s (%s)" % (label, _reason(label in from_test,
                                         direct.get(label) or (),
                                         walked["hits"].get(label) or ()))
             for label in picked]
    lines = ["blocks: %s runs %d of its %d blocks, each for its relation to "
             "the change: %s" % (suite, len(picked), len(rows), ", ".join(shown))]
    for path, names in sorted(walked["loose"].items()):
        lines.append("blocks: %s changed %s, which nothing the suite or its "
                     "own module reads reaches - no block runs for it"
                     % (path, _shown(names)))
    for path in apart:
        lines.append("blocks: %s is imported by neither %s nor its own module, "
                     "so this cut does not relate it - what it reaches through "
                     "another module is owed to the phase gate with the rest "
                     "of the suite" % (path, suite))
    return {"suite": suite, "total": len(rows), "blocks": picked,
            "whole": None, "lines": lines}
