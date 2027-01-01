#!/usr/bin/env python3
"""
Which existing code already answers the question a task's code is about.

WHY THIS IS A MODULE. A writer handed a task re-derives a reading that already
exists - a second workflow-job parser beside the first, a duplicate include
parser, a third copy of a list a shared helper holds - because the brief names
who READS the declared files (`_impact`) and never who already ANSWERS the same
question. `candidates()` lists the second: the tracked code whose names share a
word with what the task is about.

THE SUBJECT TERMS. The identifier words of the task's title and description -
its backticked spans (`text_names`) and every other identifier-shaped word -
split at `_` and at a camelCase hump, lowercased, plural folded (`plural_fold`),
dropping the words in `STOPLIST` and those shorter than `MIN_TERM`; plus the
top-level def names of the declared `.py` files that the description names.

A CANDIDATE is either
  - `already-called`: a function a declared file imports (`from m import f`) or
    calls (`m.f(...)` after `import m`) from another tracked module, the module
    resolved by basename, whose name shares a subject term; or
  - `same-name`: a top-level def, class or UPPER_CASE module constant in a
    tracked `.py` outside the declared files whose name shares a subject term.
A declared file is never searched for a same-name reader and a helper living in
one is never listed, so a task's own code is never its own candidate. Each
candidate carries its kind, `file:line` and the first line of its docstring.

RANKING: more shared terms first, then `already-called` before `same-name`,
then the fewest tracked files naming it (a name few files spell is a specific
answer; one spelled everywhere is a vocabulary word), then `file:line`.

BOUNDS. Every scan is `git grep` / `git ls-files` over TRACKED files, each call
under `_impact.GIT_TIMEOUT`; the files-naming count is asked only for the best
`COUNT_CAP` candidates, and the result keeps `CAP`. A cut keeps `shown` and
`total` beside the list, and a failed git call is `error` on the result, never
an empty list - an empty list carries `note`, naming the terms and the files it
searched, so it cannot read as "nothing to reuse".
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

import _impact  # noqa: E402  (run_git, _pathspec, _grep_lines, _grep_error, defined_names, GIT_TIMEOUT)
import _manifest_vocab as _vocab  # noqa: E402  (`_strip_line_suffix`, the one reading of a `path:line` suffix)

# --- the subject terms -----------------------------------------------------------
# A fenced block quotes code or output rather than naming anything, and an odd
# backtick inside one would shift the pairing of every span after it.
_FENCED = re.compile(r"```.*?```", re.S)
_CODE_SPAN = re.compile(r"`+([^`]+)`+")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_HUMP = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
# A word shorter than this is an article or an abbreviation, not a subject;
# three keeps `job`, `tag`, `row`.
MIN_TERM = 3
# Words that name no subject: English function words, and the verbs and nouns
# every task description and every helper name uses whatever it is about.
STOPLIST = frozenset("""
    the and for not but nor yet all any are was were has had have its it's this
    that these those than then there their them they what when where which who
    whom why how with without within from into onto over under about above
    below after before between each every other another same such only also
    just more most less least many much some one two three own new old one's
    can could may might must shall should will would does did done doing being
    been use used uses using add adds added set sets get gets make makes made
    let lets per via out off yes else never always ever here now still both
    either neither whose whatever file files line lines code task tasks name
    names value values thing things way ways case cases test tests already
    existing exist exists helper rather instead second third first last list lists
    true false none self cls return returns read reads reading readers reader
    write writes written call calls called kind kinds def class py md
""".split())
# How many candidates the result keeps; `total` is kept beside it.
CAP = 8
# How many of the best-ranked candidates get the files-naming count, the one
# git call that grows with the candidate list.
COUNT_CAP = 64
KINDS = ("already-called", "same-name")
# A top-level def/class or a module constant: what a same-name reader is.
_DEFINITION = re.compile(r"^(?:(async\s+def|def|class)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*(.)")
_UPPER = re.compile(r"^_*[A-Z][A-Z0-9_]*$")


def text_names(text):
    """The backticked identifiers and paths `text` spells, once each, in order.
    A span holding whitespace is a command or a phrase, not a name; a call's
    `()` and a path's `:line` are not part of the name."""
    names = []
    for span in _CODE_SPAN.findall(_FENCED.sub(" ", text or "")):
        if span.split() != [span]:
            continue
        name = _vocab._strip_line_suffix(span[:-2] if span.endswith("()")
                                         else span)
        if re.search(r"[A-Za-z_]", name) and name not in names:
            names.append(name)
    return names


def plural_fold(word):
    """`jobs` -> `job`, `entries` -> `entry`, `classes` -> `class`; a word
    ending in `ss`, `us` or `is` is not a plural."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def name_terms(name):
    """The subject terms one identifier holds, in order, once each."""
    terms = []
    for part in re.split(r"[^A-Za-z0-9]+", name):
        for hump in _HUMP.findall(part):
            term = plural_fold(hump.lower())
            if (len(term) >= MIN_TERM and term not in STOPLIST
                    and not term.isdigit() and term not in terms):
                terms.append(term)
    return terms


def subject_terms(title, description, declared_names=()):
    """The terms of the task text: its backticked names first, then every other
    identifier-shaped word, then the declared defs the description names."""
    text = "%s\n%s" % (title or "", description or "")
    words = text_names(text) + _IDENT.findall(_FENCED.sub(" ", text))
    named = [n for n in declared_names
             if re.search(r"(?<!\w)%s(?!\w)" % re.escape(n), description or "")]
    terms = []
    for word in words + named:
        terms += [t for t in name_terms(word) if t not in terms]
    return terms


# --- the scan --------------------------------------------------------------------
def _read(root, path):
    try:
        with open(os.path.join(root, *path.split("/")), "r", encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


def _tree(source):
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError):
        return None


def _parsed(root, path, trees):
    """The tree of the declared file `path` - an empty module for one that
    does not read, None for one that does not parse - parsed once per
    `candidates` call: `trees` keeps each answer, as a declared file is read
    for its defs and again for its calls, and a suite of tens of thousands of
    lines costs a second to parse."""
    if path not in trees:
        trees[path] = _tree(_read(root, path) or "")
    return trees[path]


def _top_level(tree):
    """`{name: (line, doc first line)}` of a module's top-level defs, classes
    and assigned names."""
    found = {}
    for node in tree.body if tree else ():
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            doc = (ast.get_docstring(node) or "").strip().splitlines()
            found.setdefault(node.name, (node.lineno, doc[0] if doc else ""))
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found.setdefault(target.id, (node.lineno, ""))
    return found


def _called(tree):
    """`[(module, name)]` a module reaches in another module: each
    `from module import name`, and each `alias.name(...)` call through an
    `import module [as alias]`."""
    pairs, aliases, calls = [], {}, []
    # One walk: the calls are kept as they come and matched against every
    # import once the walk is done, so an import below its first call still
    # counts, as it did when the imports had a walk of their own.
    for node in ast.walk(tree) if tree else ():
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            pairs += [(node.module.split(".")[-1], a.name) for a in node.names
                      if a.name != "*"]
        elif isinstance(node, ast.Import):
            for a in node.names:
                aliases[a.asname or a.name.split(".")[0]] = a.name.split(".")[-1]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)):
            calls.append((node.func.value.id, node.func.attr))
    pairs += [(aliases[alias], name) for alias, name in calls if alias in aliases]
    return list(dict.fromkeys(pairs))


def _shared(name, terms):
    return [t for t in name_terms(name) if t in terms]


def _same_name_argv(pattern, declared, pcre):
    """One `git grep` for `pattern` over the tracked `.py` files outside
    `declared`. Only a `.py` hit is kept, so the search is bounded to them
    rather than filtered after reading every tracked file. The PCRE form is
    the fast one - git's POSIX matcher is far slower on a case-folded
    alternation of every term - and reads the pattern alike, POSIX classes
    included; git built without PCRE refuses it, and `_same_name` then asks
    again in the extended form."""
    return (["grep", "-n", "-I", "-i", "-z", "-P" if pcre else "-E", "-e", pattern,
             "--", "*.py"] + [":(exclude)%s" % _impact._norm(p) for p in declared])


def _same_name(root, terms, declared, git):
    """`(hits, error)`: `[(file, line, name)]` of the top-level definitions in
    tracked `.py` files outside `declared` whose name holds a subject term."""
    pattern = (r"^((async[[:space:]]+)?def[[:space:]]+|class[[:space:]]+)?"
               r"[A-Za-z0-9_]*(%s)[A-Za-z0-9_]*[[:space:]]*[(:=]"
               % "|".join(re.escape(t) for t in terms))
    code, out, err = git(_same_name_argv(pattern, declared, True), root)
    if code not in (0, 1) and _impact._NO_PCRE.search(err or ""):
        code, out, err = git(_same_name_argv(pattern, declared, False), root)
    error = _impact._grep_error(code, err)
    if code is None or error:
        return [], error or err or "git grep did not run"
    hits = []
    for path, text in _impact._grep_lines(out):
        number, _, body = text.partition("\0")
        match = _DEFINITION.match(body)
        if not path.endswith(".py") or not match:
            continue
        kind, name, after = match.groups()
        if kind is None and (after != "=" or not _UPPER.match(name)):
            continue
        if _shared(name, terms):
            hits.append((path, int(number), name))
    return hits, None


def _already_called(root, terms, declared, modules, trees):
    """`[(file, name)]` of the helpers a declared file reaches in another
    tracked module whose name holds a subject term, with the files read."""
    hits, read = [], []
    for path in declared:
        source = _read(root, path) if path.endswith(".py") else None
        if source is None:
            continue
        read.append(path)
        for module, name in _called(_parsed(root, path, trees)):
            for target in modules.get(module, ()):
                if target not in declared and _shared(name, terms):
                    hits.append((target, name))
    return list(dict.fromkeys(hits)), read


def _naming_counts(root, names, git):
    """`({name: tracked files naming it}, error)`, in one `git grep` - the
    PCRE alternation `_impact._names_argv` spells, the fast form, asked again
    in its fixed-string form by a git built without PCRE."""
    if not names:
        return {}, None
    code, out, err = git(_impact._names_argv(names, True) + _impact._pathspec(()),
                         root)
    if code not in (0, 1) and _impact._NO_PCRE.search(err or ""):
        code, out, err = git(_impact._names_argv(names, False)
                             + _impact._pathspec(()), root)
    error = _impact._grep_error(code, err)
    if code is None or error:
        return {}, error or err or "git grep did not run"
    files = {}
    for path, match in _impact._grep_lines(out):
        files.setdefault(match, set()).add(path)
    return {n: len(files.get(n, ())) for n in names}, None


def _result(terms, declared, read, scanned, error=None, rows=(), cap=CAP):
    rows = list(rows)
    shown = rows[:cap]
    note = None
    if error is None and not rows:
        note = ("no existing definition shares a subject term - searched the "
                "terms %s in %d tracked .py file(s) outside the declared %s, "
                "and the imports and calls of %s"
                % (", ".join(terms) or "(none: the task text spells no subject "
                   "term)", scanned, ", ".join(declared) or "(none)",
                   ", ".join(read) or "(no declared .py file exists yet)"))
    return {"candidates": shown, "shown": len(shown), "total": len(rows),
            "terms": list(terms), "declared": list(declared), "read": list(read),
            "scanned": scanned, "error": error, "note": note}


def candidates(root, paths, title, description, cap=None, git=None):
    """The existing code a task's code may reuse - see the module docstring.
    `{"candidates": [{kind, name, file, line, doc, shared, files}], "shown",
    "total", "terms", "declared", "read", "scanned", "error", "note"}`."""
    git = git or _impact.run_git
    cap = CAP if cap is None else cap
    declared = list(dict.fromkeys(_impact._norm(_vocab._strip_line_suffix(p))
                                  for p in paths or ()))
    declared_defs, trees = [], {}
    for path in declared:
        source = _read(root, path) if path.endswith(".py") else None
        tree = _parsed(root, path, trees) if source is not None else None
        if tree is not None:
            declared_defs += _impact.defined_in(tree)
    terms = subject_terms(title, description, declared_defs)
    code, out, err = git(["ls-files", "-z", "--", "*.py"], root)
    if code != 0:
        return _result(terms, declared, [], 0, error=(err.strip() or "git ls-files exit %s" % (code,)))
    tracked = [p for p in out.split("\0") if p]
    scanned = len([p for p in tracked if p not in declared])
    modules = {}
    for path in tracked:
        modules.setdefault(posixpath.splitext(posixpath.basename(path))[0], []).append(path)
    if not terms:
        return _result(terms, declared, [], scanned)
    same, error = _same_name(root, terms, declared, git)
    if error:
        return _result(terms, declared, [], scanned, error=error)
    called, read = _already_called(root, terms, declared, modules, trees)
    # The declared trees have answered all they are asked; let them go before
    # every candidate module is parsed in turn.
    trees.clear()
    found, tops = {}, {}
    for path, name in called:
        found[(path, name)] = "already-called"
    for path, _, name in same:
        found.setdefault((path, name), "same-name")
    rows = []
    for (path, name), kind in found.items():
        if path not in tops:
            # Not kept in `trees`: a candidate's tree is read for its top
            # level once, and holding every tracked module's tree at once
            # makes each garbage collection walk all of them.
            tops[path] = _top_level(_tree(_read(root, path) or ""))
        line, doc = tops[path].get(name, (None, ""))
        if line is None:
            continue
        rows.append({"kind": kind, "name": name, "file": path, "line": line,
                     "doc": doc, "shared": _shared(name, terms), "files": None})
    rows.sort(key=lambda r: (-len(r["shared"]), KINDS.index(r["kind"]),
                             r["file"], r["line"]))
    counts, error = _naming_counts(
        root, list(dict.fromkeys(r["name"] for r in rows[:COUNT_CAP])), git)
    if error:
        return _result(terms, declared, read, scanned, error=error)
    for row in rows[:COUNT_CAP]:
        row["files"] = counts.get(row["name"])
    rows.sort(key=lambda r: (-len(r["shared"]), KINDS.index(r["kind"]),
                             r["files"] if r["files"] is not None else sys.maxsize,
                             r["file"], r["line"]))
    return _result(terms, declared, read, scanned, rows=rows, cap=cap)
