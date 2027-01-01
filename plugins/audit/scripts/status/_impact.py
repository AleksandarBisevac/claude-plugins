#!/usr/bin/env python3
"""
Who, among a repository's tracked files, reads a file a task is about to change.

WHY THIS IS A MODULE. A task's brief names the task and its files and not the
parts of the system that read those files - a shell heredoc importing a module,
a CI step naming a script's path, a document whose fenced command runs it. A
change that did not account for one of them is the defect a task gate cannot
see, because the reader is not among the task's files. `audit-lookup.py` lists
what this module finds in the executor's brief, the writer's prompt and the
reviewer's brief, so the writer is asked about each reader and the reviewer can
check the answer.

WHAT COUNTS AS A REFERENCE. A tracked file references a declared file when one
of its lines carries, as a whole word, the declared file's module name inside a
Python `import`/`from` statement or its basename passed to one of
`BASENAME_LOADERS` (`import`, `.py` files only), its path (`path`), or its
basename (`basename`); a JS/TS file (`JS_EXTS`) is also
imported by a relative specifier written without its extension, or with the
`.js` an ESM build resolves, or by its directory when it is an index file - each
resolved against the importing file's own directory (`import`). A dependant is
reported under the strongest kind among its lines, in that order, and prose
files come last within a kind, so a cap keeps the callers. A Python file's top-level
`def`/`class` names are searched as whole words too, and a name is reported with
the tracked files that name it - for a name with a leading underscore, only the
files that also reference the module and are not prose (`DOC_EXTS`), since a
private name said elsewhere is nearly always that file's own, and a document
naming the module's internals describes them rather than calls them. The declared file itself is never its own
dependant, and `exclude` drops whole directories (the plan's own state names
every file it indexes and reads none of them).

WHAT COUNTS AS PROSE NAMING IT. A document can describe what a file does by the
names the file defines without naming the file: a decision a driver's table
keys, a config key a module reads. Each declared file's terms - kebab-case dict
keys and, under the caller's `config_roots`, the dotted config keys it spells,
plus its basename for code comments - are searched as backticked spans in
prose files and code comments, and each passage is listed with the name it uses
and its line. The comment above `defined_terms` says how each reading was
chosen and what it leaves out.

WHICH READERS A DISPATCH DEMANDS. `owed` narrows the dependants to the ones an
edit to the declared file can reach - its own suite, a file quoting its text
beside its path, a file parsing it by its path, a document section headed by its
path - bounded by the region
of the file the task edits and by which declared files are edits rather than
answers, plus the importers of a file the task deletes or renames; and
`audit-task.py start` refuses a task until each is declared or waived. The
comment above `owed` says why the rest of the listing is not demanded.

WHAT IT CANNOT SEE. Only `git grep` over TRACKED files is read, so an untracked
or gitignored file is never a dependant - by design, since neither ships. A
reference spelled in pieces (`os.path.join("status", name)`), an aliased or
computed JS/TS import (`@/util`, `import(name)`), or a name reached by `getattr`
is not on any line in a form this reads, and is not found. Nor is a parse
`owed` cannot tie to the path: the path held in a module constant or joined from
pieces, the parse made in another function or through a name like a bare `walk`,
or a reader this interpreter cannot parse; a file nothing names
says what it was searched by, so an empty answer is never wider than the search.
Prose naming a term outside backticks, a term inside a code string or a
docstring (a panel's help string) or in a data file (a JSON schema's
description), and a term the file defines some other way than a dict key or a
dotted config key are not prose passages.
A defined name
that is a common word (`main`) is found in every file that says it; the
rendering lists the names named by the FEWEST files first, so the specific ones
lead, and prints how many were not shown.

THE COST IS BOUNDED. At most two `git grep` calls per declared file - one for
the references and a second for a `.py` file's names or a JS/TS file's import
stems - each with a timeout, whatever the size of the tree, plus one retry per
scan when git was built without PCRE and refused the fast form of the names
call, plus one call per scan for the prose passages of every declared file.
A brief's `section` scans at most `FILE_BUDGET` declared files, in `scan_order`
(those the description names, then source, then documents), and renders at most
`LINE_BUDGET` lines - a file's names and its prose passages take one line
each, or, when `BLOCK_CAPS` would cut either list, one line between them giving
both totals and the command that lists every name and prose file - closing with
how many of the declared files it showed and the command that lists the rest.
`render`, the listing those commands print, is unbounded. A call that fails is reported as
an error on that file, never as an empty list.

This module carries no `--selftest` of its own; its cases live in
`tests/test__impact.py`.

Stdlib only, Python 3.8 compatible.
"""
import ast
import bisect
import fnmatch
import io
import os
import posixpath
import re
import subprocess
import sys
import tokenize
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

# --- the scan -------------------------------------------------------------------
# How many dependants a declared file keeps in its result; the total is kept
# beside it, so a longer list is a counted cut and never a silent one.
CAP = 8
# How many defined names, and how many files per name, the rendering prints.
NAME_CAP = 4
NAME_FILE_CAP = 3
GIT_TIMEOUT = 20
# The strongest kind first: an import is a caller, a path is usually a command
# that runs the file, a bare basename is most often a document mentioning it.
KINDS = ("import", "path", "basename")
# Extensions whose importers usually write the specifier WITHOUT the extension.
JS_EXTS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")
# Prose, read last in a scan and listed last among dependants of one kind.
DOC_EXTS = (".md", ".markdown", ".rst", ".txt", ".adoc")
# A relative JS/TS module specifier in an import, a re-export or a require.
_JS_SPEC = re.compile(r"""(?:\bfrom|\bimport|\brequire)\s*\(?\s*(['"`])(\.\.?/[^'"`\s]*)\1""")
_PRIVATE_NAME = re.compile(r"^__\w+__$")


def run_git(argv, cwd, timeout=None):
    """`(exit, stdout, stderr)` of one git call; `exit` is None when git could
    not be started or did not finish, with the reason in `stderr`. `timeout`
    None is `GIT_TIMEOUT`, read at the call; a caller that asserts what a whole
    checkout holds passes its own bound rather than ride on the shipped one."""
    bound = GIT_TIMEOUT if timeout is None else timeout
    try:
        done = subprocess.run(["git", "-c", "core.quotePath=false"] + list(argv),
                              cwd=cwd, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=bound)
    except subprocess.TimeoutExpired:
        return None, "", "git %s did not finish within %ss" % (argv[0], bound)
    except OSError as exc:
        return None, "", "git could not be started: %s" % (exc,)
    return (done.returncode, done.stdout.decode("utf-8", "replace"),
            done.stderr.decode("utf-8", "replace"))


def _norm(path):
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return posixpath.normpath(path) if path else path


def _module_name(path):
    """The name a Python `import` would use for `path`, or None: a hyphenated
    entry point is loaded by its basename and has no import name."""
    stem, ext = posixpath.splitext(posixpath.basename(path))
    if ext != ".py":
        return None
    if stem == "__init__":
        stem = posixpath.basename(posixpath.dirname(path))
    if not stem.isidentifier() or stem == "__main__":
        return None
    return stem


# The calls this plugin's own code reaches a file through by its BASENAME rather
# than an `import`: a hook's `_config.find_script`, and `_loader.load_script` /
# `_loader.script_path` under `scripts/` - a hyphenated entry point has no
# import name, so these are how other code in this plugin reaches one. A line
# passing the basename as the call's quoted first argument is that file's
# importer. Another project's loader by another name is not read;
# `tools/lints/_deps.py` keeps its own `_LOADER_FUNCS` for a different question
# (which loads are import-graph edges), and `tools/` sits outside the plugin
# directory an install copies, which is why this is a second table rather than
# an import of that one.
BASENAME_LOADERS = ("find_script", "load_script", "script_path")


def _import_pattern(module, basename=None):
    """A line importing `module` by a Python `import`/`from`, or - given a
    `.py` basename - passing it to one of `BASENAME_LOADERS`; None when the
    file has neither form."""
    parts = []
    if module:
        word = re.escape(module)
        parts.append(r"\bfrom\s+(?:\w+\.)*%s\b"
                     r"|\bimport\s+(?:[\w.]+(?:\s+as\s+\w+)?\s*,\s*)*(?:\w+\.)*%s\b"
                     r"|\bfrom\s+[\w.]+\s+import\s+\(?[\w\s,]*\b%s\b"
                     % (word, word, word))
    if basename and basename.endswith(".py"):
        parts.append(r"\b(?:%s)\(\s*(?P<q>['\"])%s(?P=q)"
                     % ("|".join(BASENAME_LOADERS), re.escape(basename)))
    return re.compile("|".join(parts)) if parts else None


def _line_kind(text, path, basename, importer):
    """The strongest kind of reference one line makes, or None."""
    if importer is not None and importer.search(text):
        return "import"
    if path != basename and re.search(r"(?<![\w.-])%s(?![\w-])"
                                      % re.escape(path), text):
        return "path"
    if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(basename), text):
        return "basename"
    return None


def _pathspec(exclude):
    return ["--", "."] + [":(exclude)%s" % _norm(e) for e in exclude]


def _grep_lines(out):
    """`[(file, text)]` from `git grep -z` output, one pair per matching line."""
    pairs = []
    for row in out.split("\n"):
        name, sep, text = row.partition("\0")
        if sep:
            pairs.append((name, text))
    return pairs


def _grep_error(code, err):
    """The error a `git grep` exit means, or None: 1 is git's 'nothing matched'."""
    if code in (0, 1):
        return None
    first = (err.strip().splitlines() or ["exit %s" % (code,)])[0]
    return first


def is_js(path):
    return posixpath.splitext(path)[1] in JS_EXTS


def is_doc(path):
    return posixpath.splitext(path)[1].lower() in DOC_EXTS


def _js_targets(path):
    """What a relative specifier resolves to when it means `path`: the path
    without its extension, and for an index file its directory too."""
    stem = posixpath.splitext(path)[0]
    targets = {stem}
    if posixpath.basename(stem) == "index" and posixpath.dirname(stem):
        targets.add(posixpath.dirname(stem))
    return targets


def _js_resolves(importer, spec, targets):
    """Whether `spec`, written in `importer`, names one of `targets` - with a
    `.js`-family extension or a trailing `/index` taken off, since an ESM build
    of a `.ts` file is imported as `./x.js`."""
    target = posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))
    if posixpath.splitext(target)[1] in JS_EXTS:
        target = posixpath.splitext(target)[0]
    if target in targets:
        return True
    return target.endswith("/index") and target[:-len("/index")] in targets


def _js_importers(root, path, exclude, git):
    """`(files, error)` - the tracked files whose relative import, re-export or
    require resolves to `path`. One `git grep` for `/<stem>` (and `/<dir>` for
    an index file), every specifier on a matching line then resolved against
    the importing file's own directory, so a `./api` beside another `api.ts`
    is not this file's importer. An aliased specifier (`@/x`) is not relative
    and is not resolved."""
    targets = _js_targets(path)
    argv = ["grep", "-z", "-I", "-F"]
    for word in sorted(set("/" + posixpath.basename(t) for t in targets)):
        argv += ["-e", word]
    code, out, err = git(argv + _pathspec(exclude), root)
    error = _grep_error(code, err)
    if error is not None:
        return None, error
    found = set()
    for name, text in _grep_lines(out):
        if _norm(name) != path and any(
                _js_resolves(_norm(name), m.group(2), targets)
                for m in _JS_SPEC.finditer(text)):
            found.add(name)
    return found, None


def _ranked(best):
    """Dependants strongest kind first, prose last within a kind, then by name -
    so a cap keeps the callers and drops the mentions."""
    return sorted(({"file": f, "via": k} for f, k in best.items()),
                  key=lambda r: (KINDS.index(r["via"]), is_doc(r["file"]),
                                 r["file"]))


def _references(root, path, exclude, git):
    basename = posixpath.basename(path)
    module = _module_name(path)
    terms = sorted(set(t for t in (path, basename, module) if t))
    argv = ["grep", "-z", "-I", "-w", "-F"]
    for term in terms:
        argv += ["-e", term]
    code, out, err = git(argv + _pathspec(exclude), root)
    error = _grep_error(code, err)
    if error is not None:
        return None, error
    importer = _import_pattern(module, basename)
    best = {}
    for name, text in _grep_lines(out):
        if _norm(name) == path:
            continue
        kind = _line_kind(text, path, basename, importer)
        if kind is None:
            continue
        held = best.get(name)
        if held is None or KINDS.index(kind) < KINDS.index(held):
            best[name] = kind
    if is_js(path):
        importers, error = _js_importers(root, path, exclude, git)
        if error is not None:
            return None, error
        best.update((name, "import") for name in importers)
    return _ranked(best), None


def defined_names(source):
    """The top-level `def`/`class` names of a Python source, in order; raises
    `SyntaxError` for a source that does not parse."""
    return defined_in(ast.parse(source))


def defined_in(tree):
    """`defined_names` of a module already parsed."""
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [n.name for n in tree.body
            if isinstance(n, kinds) and not _PRIVATE_NAME.match(n.name)]


def _read_names(root, path):
    """`(names, error)` - the file's defined names, or why they were not read.
    A declared file that does not exist yet defines nothing, which is no error."""
    full = os.path.join(root, *path.split("/"))
    if not os.path.isfile(full):
        return [], None
    try:
        with open(full, "r", encoding="utf-8") as fh:
            return defined_names(fh.read()), None
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as exc:
        return [], "%s: %s" % (type(exc).__name__, exc)


_NO_PCRE = re.compile(r"perl|pcre", re.IGNORECASE)


def _names_argv(names, pcre):
    """One `git grep -o` over every name. A PCRE alternation is the fast form -
    over this repository's largest modules it took a twentieth of the time
    `-F -w` with one pattern per name did (measured once, 2026-10-21) - and a
    git built without PCRE refuses it, which `_name_users` answers by asking
    again in the fixed-string form."""
    if pcre:
        return ["grep", "-z", "-o", "-I", "-P", "-e",
                r"\b(?:%s)\b" % "|".join(re.escape(n) for n in names)]
    argv = ["grep", "-z", "-o", "-I", "-w", "-F"]
    for name in names:
        argv += ["-e", name]
    return argv


def _name_users(root, path, names, referrers, exclude, cap, git, pcre):
    """`(symbols, error, pcre)` - per defined name, the tracked files naming it.
    A name with a leading underscore is private by Python's convention, so a
    file naming one counts only when it is in `referrers` - the code files that
    reference the module; any other file saying `_write` has a `_write` of its
    own, and a document beside the module describes the name rather than calls
    it. `pcre` comes back False once
    git has refused the PCRE form, so the caller stops offering it."""
    if not names:
        return [], None, pcre
    code, out, err = git(_names_argv(names, pcre) + _pathspec(exclude), root)
    if pcre and code not in (0, 1) and _NO_PCRE.search(err):
        pcre = False
        code, out, err = git(_names_argv(names, pcre) + _pathspec(exclude), root)
    error = _grep_error(code, err)
    if error is not None:
        return [], error, pcre
    wanted = set(names)
    users = {}
    for name, word in _grep_lines(out):
        if _norm(name) == path or word not in wanted:
            continue
        if word.startswith("_") and name not in referrers:
            continue
        users.setdefault(word, set()).add(name)
    found = [{"name": n, "files": sorted(users[n])[:cap], "total": len(users[n])}
             for n in names if n in users]
    return sorted(found, key=lambda s: (s["total"], s["name"])), None, pcre


def _file_dependants(root, path, cap, exclude, git, pcre):
    path = _norm(path)
    result = {"path": path, "files": [], "total": 0, "symbols": [],
              "defined": 0, "prose": [], "error": None, "namesError": None,
              "proseError": None}
    refs, error = _references(root, path, exclude, git)
    if error is not None:
        result["error"] = error
        return result, pcre
    result["files"], result["total"] = refs[:cap], len(refs)
    if path.endswith(".py"):
        names, names_error = _read_names(root, path)
        result["defined"] = len(names)
        referrers = set(r["file"] for r in refs if not is_doc(r["file"]))
        symbols, grep_error, pcre = _name_users(root, path, names, referrers,
                                                exclude, cap, git, pcre)
        result["symbols"] = symbols
        result["namesError"] = names_error or grep_error
    return result, pcre


# --- prose that names what a file defines ----------------------------------------
# A document describes a module's behaviour by the names the module defines - a
# decision it takes, a key it reads - without naming the module, so a change to
# that behaviour leaves the paragraph stale while no path, basename or import
# points from one to the other. A file's TERMS are read three ways, each chosen
# by measuring which readings stay small over this repository:
#
#   table key  - a string-literal dict key of kebab shape (`gate-red-writer`) in
#                a declared `.py`: the decision and step tables a driver keys;
#   config key - a dotted name (`executor.phaseGateOnly`) the declared `.py`
#                spells as a string or in backticks in its own comments or
#                docstrings, whose first segment is one of `config_roots` - the
#                caller's statement of which blocks are configuration, since a
#                dotted name in general is as often a plan field - and whose
#                last segment is no file extension (`FILE_NAME_EXTS`);
#   basename   - the declared file's own basename, read in code COMMENTS only: a
#                document naming it is already its `basename` dependant, while a
#                code file importing it is listed as `import` and its comment
#                describing the file is otherwise invisible.
#
# A declared test suite (`is_suite`) defines no term: its dict keys and dotted
# strings are fixtures, and a module's comment naming its suite points at the
# cases rather than describing behaviour. A changelog (`_CHANGELOG`) is no
# passage: it records what a name meant on the day, which no change makes stale.
#
# A passage is a line naming a term as a whole backticked span: any line of a
# prose file (`DOC_EXTS`), or the part of a code line after its comment marker
# (`#` for `HASH_COMMENT_EXTS`, `//` for `JS_EXTS`). A string literal in code and
# a docstring are not comments on one line, so neither is a passage. Measured
# once, on 2026-11-05, over the tasks of one phase of this repository's plan:
# reading every kebab or dotted string literal as a term listed more prose files
# than these readings on every task sampled, and a dotted name with no config
# root read plan fields (`meta.buildCommands`) named across the reference
# documents as if the module defined them.
HASH_COMMENT_EXTS = (".py", ".sh", ".bash", ".yml", ".yaml", ".toml")
# A file name whose stem is a config root (`ci.yml`, beside the `ci` block) is
# spelled like a config key, and read as one it lists every document naming the
# workflow as a prose dependant of the module naming it. A last segment that is
# a file extension marks it a file name: measured on 2026-11-05, no key the
# config schema declares ends in one, and the only config-shaped file name a
# module of this repository spelled was that workflow.
FILE_NAME_EXTS = HASH_COMMENT_EXTS + JS_EXTS + DOC_EXTS + (
    ".json", ".jsonl", ".html", ".htm", ".css", ".cfg", ".ini", ".lock", ".csv",
    ".xml", ".svg", ".png", ".gif", ".log")
# How many prose files, and how many names per file, the rendering prints; the
# files naming the MOST of a declared file's terms first - a document naming many
# of what a module defines is the one describing it.
PROSE_CAP = 4
PROSE_NAME_CAP = 3
# The bounds a brief's section passes `_block`; a list any of them would cut
# is replaced by its totals and the command listing it whole.
BLOCK_CAPS = {"names": NAME_CAP, "nameFiles": NAME_FILE_CAP,
              "prose": PROSE_CAP, "proseNames": PROSE_NAME_CAP}
_CHANGELOG = re.compile(r"^(?:changelog|changes|history)(?:\.\w+)?$", re.IGNORECASE)
_KEBAB = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)+$")
_DOTTED = re.compile(r"^([a-z][A-Za-z0-9]*)(?:\.[a-z][A-Za-z0-9]*)+$")
_TICKED = re.compile(r"`([^`\n]+)`")


def _is_str(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _comment_texts(source):
    """The text of every `#` comment in a Python source; [] when it does not
    tokenize, which a source `ast.parse` accepted always does."""
    try:
        return [tok.string for tok in tokenize.generate_tokens(
            io.StringIO(source).readline) if tok.type == tokenize.COMMENT]
    except (tokenize.TokenError, SyntaxError):
        return []


def defined_terms(source, config_roots=()):
    """The table keys and config keys a Python source defines, sorted; raises
    `SyntaxError` for a source that does not parse. A dotted name ending in a
    file extension is a file name (`is_file_name`), never a config key."""
    tree = ast.parse(source)
    strings = [n.value for n in ast.walk(tree) if _is_str(n)]
    keys = set(k.value for n in ast.walk(tree) if isinstance(n, ast.Dict)
               for k in n.keys if k is not None and _is_str(k)
               and _KEBAB.match(k.value))
    roots = set(config_roots)
    spoken = strings + [span for text in strings + _comment_texts(source)
                        for span in _TICKED.findall(text)]
    config = set(word for word in spoken if roots and _DOTTED.match(word)
                 and _DOTTED.match(word).group(1) in roots
                 and not is_file_name(word))
    return sorted(keys | config)


def is_file_name(word):
    """Whether a dotted name ends in a file extension (`FILE_NAME_EXTS`), which
    makes it a file name and no config key."""
    return posixpath.splitext(word)[1].lower() in FILE_NAME_EXTS


def is_suite(path):
    """Whether `path` is named as a test suite in one of `suite_stems`' shapes."""
    stem = posixpath.splitext(posixpath.basename(path))[0]
    return stem.startswith("test_") or stem.endswith(
        ("_test", "_spec", ".test", ".spec"))


def _file_terms(root, path, config_roots):
    """`{term: kind}` for one declared file: its basename, and a `.py` file's
    `defined_terms` too when its source reads - one that does not parse already
    carries its `namesError`, and keeps only its basename here. A suite has
    none."""
    if is_suite(path):
        return {}
    terms = {posixpath.basename(path): "basename"}
    if path.endswith(".py"):
        try:
            terms.update((t, "term") for t in defined_terms(
                _read_text(root, path), config_roots))
        except (SyntaxError, ValueError):
            pass
    return terms


def _code_comment_at(text, ext):
    """Where the comment on one code line starts, or None: the first comment
    marker outside a quoted string, read left to right on the line alone."""
    if ext in HASH_COMMENT_EXTS:
        marker, quotes = "#", "\"'"
    elif ext in JS_EXTS:
        marker, quotes = "//", "\"'`"
    else:
        return None
    quote, escaped = None, False
    for i, ch in enumerate(text):
        if escaped:
            escaped = False
        elif quote:
            escaped = ch == "\\"
            quote = None if ch == quote else quote
        elif ch in quotes:
            quote = ch
        elif text.startswith(marker, i):
            return i
    return None


def _grep_numbered(out):
    """`[(file, line, text)]` from `git grep -z -n` output."""
    rows = []
    for row in out.split("\n"):
        parts = row.split("\0", 2)
        if len(parts) == 3 and parts[1].isdigit():
            rows.append((parts[0], int(parts[1]), parts[2]))
    return rows


def _passage_spans(name, text):
    """The backticked spans on one line that may name a term: every span on a
    prose line, those after the comment marker on a code line, none elsewhere."""
    if is_doc(name):
        return _TICKED.findall(text), True
    start = _code_comment_at(text, posixpath.splitext(name)[1])
    if start is None:
        return [], False
    return _TICKED.findall(text[start:]), False


def prose_sites(root, terms_by_path, exclude=(), git=None):
    """`({path: [{"name", "file", "line"}]}, error)` - per declared path, the
    passages naming one of its terms (`terms_by_path`: `{path: {term: kind}}`),
    from ONE `git grep` over every term at once. A basename counts only in a
    code comment, and a file is never a passage of its own terms."""
    run = git if git is not None else run_git
    every = sorted(set(t for terms in terms_by_path.values() for t in terms))
    found = dict((p, []) for p in terms_by_path)
    if not every:
        return found, None
    argv = ["grep", "-z", "-n", "-I", "-F"]
    for term in every:
        argv += ["-e", "`%s`" % (term,)]
    code, out, err = run(argv + _pathspec(exclude), root)
    error = _grep_error(code, err)
    if error is not None:
        return found, error
    for name, line, text in _grep_numbered(out):
        name = _norm(name)
        if _CHANGELOG.match(posixpath.basename(name)):
            continue
        spans, prose = _passage_spans(name, text)
        for span in sorted(set(spans)):
            for path, terms in terms_by_path.items():
                kind = terms.get(span)
                if kind is None or name == path or (kind == "basename" and prose):
                    continue
                found[path].append({"name": span, "file": name, "line": line})
    return found, None


def prose_files(sites):
    """`[{"file", "names": [(name, line)], "passages"}]` - the passages grouped
    by the file holding them, the file naming the most distinct terms first;
    within a file, each name once at its first line, the names fewest files say
    first, so a cut keeps the specific ones."""
    named_by = {}
    for site in sites:
        named_by.setdefault(site["name"], set()).add(site["file"])
    per = {}
    for site in sorted(sites, key=lambda s: (s["file"], s["line"])):
        row = per.setdefault(site["file"], {"file": site["file"], "names": {},
                                            "passages": 0})
        row["passages"] += 1
        row["names"].setdefault(site["name"], site["line"])
    rows = [{"file": r["file"], "passages": r["passages"],
             "names": sorted(r["names"].items(),
                             key=lambda nl: (len(named_by[nl[0]]), nl[0]))}
            for r in per.values()]
    return sorted(rows, key=lambda r: (-len(r["names"]), r["file"]))


def file_dependants(root, path, cap=CAP, exclude=(), git=None, config_roots=()):
    """One declared file's dependants:
    `{"path", "files": [{"file", "via"}] (at most cap), "total", "symbols":
    [{"name", "files", "total"}], "defined", "prose": [{"name", "file",
    "line"}], "error", "namesError", "proseError"}`.
    `error` is set when the references could not be read, and `files` is then
    empty - an answer `total == 0` never stands in for; `proseError` is the same
    for the passages."""
    return dependants(root, [path], cap, exclude, git, config_roots)[0]


def dependants(root, paths, cap=CAP, exclude=(), git=None, config_roots=()):
    """`file_dependants` for each declared path, in the order given; `cap` None
    keeps every dependant file and every file naming each name. A git that
    refused the PCRE form once is not offered it again for the rest. The
    passages naming each file's terms come from one scan over all of them;
    `config_roots` are the blocks a dotted config key starts with, and with none
    given no dotted name is read as one."""
    run = git if git is not None else run_git
    results, pcre = [], True
    for path in paths:
        result, pcre = _file_dependants(root, path, cap, exclude, run, pcre)
        results.append(result)
    readable = [r["path"] for r in results if r["error"] is None]
    sites, error = prose_sites(
        root, dict((p, _file_terms(root, p, config_roots)) for p in readable),
        exclude, run)
    for result in results:
        if result["path"] in sites:
            result["prose"] = sorted(sites[result["path"]], key=lambda s: (
                s["file"], s["line"], s["name"]))
            result["proseError"] = error
    return results


# --- the readers an edit can reach ------------------------------------------------
# `dependants` answers "who names this file"; a task's dispatch asks a narrower
# question - which of those readers an EDIT to the file can break - because it
# refuses to start until each is declared or waived, and a refusal that demanded
# every name would be routed around inside a day. The kinds demanded
# (`OWED_KINDS`) each read the file's content rather than its name:
#
#   suite    - the file's own test suite by name (`test_<stem>`, `<stem>_test`,
#              `<stem>.test`, `<stem>.spec`, `<stem>_spec`), among its dependants:
#              it asserts on the behaviour the edit changes. A reader a
#              declared pattern covers is never owed of any kind; a literally
#              declared one is listed and `audit-task` subtracts it;
#   text     - a code file quoting, IN CODE (not in a comment of its language), within ANCHOR_WINDOW lines of the file's
#              full path, a passage of the file's own text: a literal of at least
#              ANCHOR_MIN characters holding whitespace and naming no path, found
#              verbatim in the file - the shape of a mutation row or a source pin;
#   parses   - for a Python file, a Python file with one function that holds the
#              full path as a whole string literal AND parses source
#              (`ast.walk`, or a call whose name ends in `parse`, `ast.parse`
#              among them): it asserts on the file's structure, which it quotes
#              no line of. A path joined from pieces and then opened is not
#              read this way: that shape names documents far more than it reads
#              them;
#   section  - a document the project declares as a reader (`section_docs`)
#              with a Markdown heading naming the file's full path: prose that
#              describes this file specifically. A heading in any other
#              Markdown file is not owed;
#   import   - for a file the task DELETES OR RENAMES (`removed`) only: a code
#              file importing it - a Python `import`, a call to one of
#              `BASENAME_LOADERS` with its basename, a relative JS/TS import.
#
# NOT DEMANDED, because an edit that keeps the path cannot break them by being
# made: a file that only runs or names the path, an importer that is not the
# suite, a passing basename mention, and a quoted identifier (no whitespace) or
# path beside the path. A delete or a rename breaks the importers, which is the
# one reach `removed` adds; a CI step running the path and a document naming it
# go stale too, and stay in the brief's listing for the executor to answer
# rather than refused over. A declared file that does not exist yet is a
# creation, and nothing reads it.
#
# BOUNDED BY WHAT THE TASK EDITS, which is two questions, not one:
#
#   WHERE in the file - a `text` pin is owed only when the passage it quotes
#   lies in the declared file's edit region: the lines a `files` entry's
#   `:<range>` suffix names (`regions`), or, for a Markdown document declared
#   whole, the sections whose heading names another declared path - the task
#   names those sections by declaring the files they describe. A document no
#   declared path heads, a file with no suffix, and a path `regions` maps to
#   None are edited anywhere. `suite`, `parses` and `section` read the file as a
#   whole, so no region narrows them.
#
#   WHICH declared files - a file declared to ANSWER a reading (`readers`: what
#   `scope --files +reader` added before the task started) is not an edit seed,
#   so its own readers are not asked. Asking them is how one answer pulled in
#   the reader's readers and the closure grew instead of settling; the caller
#   passes such a file as an edit again once the task names an edit to it.
ANCHOR_WINDOW = 4
ANCHOR_MIN = 12
_QUOTED = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
_PATHISH = re.compile(r"[\w.-]+/[\w.-]|\w\.(?:py|md|json|ya?ml|sh|mjs|cjs|js|"
                      r"ts|tsx|jsx|txt|toml|cfg|ini|html|css)\b")
OWED_KINDS = ("suite", "text", "parses", "section", "import")
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s|$)")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_MARKDOWN_EXTS = (".md", ".markdown")


def suite_stems(path):
    """The names, extension off, a test suite of `path` goes by."""
    stem = posixpath.splitext(posixpath.basename(path))[0]
    snake = stem.replace("-", "_")
    return set(["test_%s" % snake, "%s_test" % snake, "%s.test" % stem,
                "%s.spec" % stem, "%s_spec" % snake])


def _literals(line):
    """The string values quoted on one line; a token Python cannot read as a
    literal (a JS template, an unbalanced escape) is taken between its quotes."""
    found = []
    for match in _QUOTED.finditer(line):
        token = match.group(0)
        # A regex in a reader (`"\d+"`) is an invalid escape to the parser, which
        # newer Pythons report as a SyntaxWarning on stderr - output about the
        # reader's source, not this scan, so it is not let through. The caller
        # holds that filter once around all its lines (`pinned_passage`): set
        # per token, it was most of what reading a long reader cost.
        try:
            value = ast.literal_eval(token)
        except (ValueError, SyntaxError):
            value = token[1:-1]
        if isinstance(value, str):
            found.append(value)
    return found


def _passage_shaped(value):
    """The part of `_is_passage` that does not depend on the path: long
    enough, holding whitespace, and naming no path-shaped word."""
    text = value.strip()
    return (len(text) >= ANCHOR_MIN and re.search(r"\s", text) is not None
            and _PATHISH.search(text) is None)


def _is_passage(value, path):
    """Whether a quoted value is a passage of text rather than a name: long
    enough, holding whitespace, and naming no path - this file's or another's."""
    return (_passage_shaped(value) and path not in value
            and posixpath.basename(path) not in value)


def _occurrences(file_text, value, starts):
    """`[(first, last)]` - the 1-based lines each verbatim occurrence of
    `value` spans in `file_text`, placed through `starts`
    (`_line_starts(file_text)`), which a caller asking of one text many times
    computes once."""
    found, at = [], file_text.find(value)
    while at >= 0:
        first = bisect.bisect_right(starts, at)
        found.append((first, first + value.count("\n")))
        at = file_text.find(value, at + 1)
    return found


def _line_starts(text):
    """The offset each line of `text` starts at, in order: line N (1-based)
    starts at `[N - 1]`, so `bisect_right` of an offset is its line."""
    return [0] + [m.end() for m in re.finditer("\n", text)]


def _within(spans, first, last):
    """Whether lines `first`..`last` meet any `(lo, hi)` of `spans`; None is
    the whole file."""
    return spans is None or any(lo <= last and first <= hi for lo, hi in spans)


def _code_part(line, reader):
    """The part of one line of `reader` that is code: the line up to where a
    comment of the reader's language starts (`_code_comment_at`, which reads
    the language's comment marker outside a quoted string). A quote inside a
    comment pins nothing - the comment says what the code does, and an edit to
    the quoted file cannot break a line nothing runs."""
    ext = posixpath.splitext(reader or "")[1].lower()
    cut = _code_comment_at(line, ext)
    return line if cut is None else line[:cut]


def _reader_lines(reader_text, reader, memo):
    """`(lines, line starts, {line index: its code's passage-shaped
    literals})` of one reader, kept in `memo` (a dict, or None for none kept)
    under the reader and its text: `owed` asks every reader once per declared
    path it names, and neither the literals of a line nor their shape
    (`_passage_shaped`) depends on the path asked about."""
    key = ("lines", reader, reader_text)
    if memo is not None and key in memo:
        return memo[key]
    held = (reader_text.split("\n"), _line_starts(reader_text), {})
    if memo is not None:
        memo[key] = held
    return held


def _text_starts(text, memo):
    """`_line_starts(text)`, kept in `memo` when one is given: `owed` asks one
    declared file's text about each of its readers."""
    key = ("starts", text)
    if memo is None:
        return _line_starts(text)
    if key not in memo:
        memo[key] = _line_starts(text)
    return memo[key]


def pinned_passage(reader_text, path, file_text, spans=None, reader=None,
                   memo=None):
    """The first passage of `file_text` that `reader_text` quotes in CODE within
    ANCHOR_WINDOW lines of a line naming `path` - and, given `spans`, that
    occurs in `file_text` within one of those 1-based line spans - or None.
    `reader` names the reader's file, whose extension says which comment
    syntax `_code_part` reads; a literal inside a comment is not a pin.
    `memo` keeps each reader's lines and literals across calls
    (`_reader_lines`)."""
    if path not in reader_text:
        return None
    lines, line_at, literals = _reader_lines(reader_text, reader, memo)
    # The lines naming `path`, in order, found by offset rather than by
    # asking every line.
    naming, at = [], reader_text.find(path)
    while at >= 0:
        index = bisect.bisect_right(line_at, at) - 1
        if not naming or naming[-1] != index:
            naming.append(index)
        at = reader_text.find(path, at + 1)
    # Each line is read once: windows of neighbouring mentions overlap, and a
    # line that held no passage for one window holds none for the next, so
    # skipping it keeps the first passage found where it was. Each value is
    # looked for in `file_text` once, its lines found by offset.
    read, placed, starts = set(), {}, None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for i in naming:
            for j in range(max(0, i - ANCHOR_WINDOW),
                           min(len(lines), i + ANCHOR_WINDOW + 1)):
                if j in read:
                    continue
                read.add(j)
                if j not in literals:
                    literals[j] = [v for v in _literals(_code_part(lines[j], reader))
                                   if _passage_shaped(v)]
                for value in literals[j]:
                    # Shaped already (`_reader_lines`); what is left of
                    # `_is_passage` is the path's own half.
                    if path in value or posixpath.basename(path) in value:
                        continue
                    if value not in placed:
                        if spans is None:
                            placed[value] = value in file_text
                        else:
                            starts = starts or _text_starts(file_text, memo)
                            placed[value] = any(
                                _within(spans, first, last) for first, last
                                in _occurrences(file_text, value, starts))
                    if placed[value]:
                        return value
    return None


def _parses_source(node):
    """Whether a node is a call that parses source: `ast.walk`, or a call whose
    name ends in `parse`."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id.endswith("parse")
    if not isinstance(func, ast.Attribute):
        return False
    return func.attr.endswith("parse") or (
        func.attr == "walk" and isinstance(func.value, ast.Name)
        and func.value.id == "ast")


def _parsing_functions(reader_text):
    """`[(name, string literals)]` - each function of `reader_text` that parses
    source, in `ast.walk` order, with every whole string literal inside it
    (nested functions' included); [] for a text this interpreter cannot
    parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(reader_text)
    except (SyntaxError, ValueError):
        return []
    found = []
    for func in ast.walk(tree):
        if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        nodes = list(ast.walk(func))
        if any(_parses_source(n) for n in nodes):
            found.append((func.name, set(n.value for n in nodes if _is_str(n))))
    return found


def parsing_function(reader_text, path, memo=None):
    """The name of a function of `reader_text` that both holds `path` as a whole
    string literal and parses source, or None - also for a text that is not
    Python this interpreter can parse. `memo` keeps each reader's parsing
    functions across calls: `owed` asks one reader about every declared path
    it names, and the reader's tree does not depend on the path."""
    if path not in reader_text:
        return None
    key = ("parsing", reader_text)
    if memo is not None and key in memo:
        functions = memo[key]
    else:
        functions = _parsing_functions(reader_text)
        if memo is not None:
            memo[key] = functions
    return next((name for name, held in functions if path in held), None)


def _headings(doc_text):
    """`[(line, level, text)]` - each Markdown ATX heading, 1-based, outside a
    fenced code block: a `#` comment inside a fence is code, not a heading."""
    found, fence = [], None
    for number, line in enumerate(doc_text.split("\n"), 1):
        opened = _FENCE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] \
                    and len(opened.group(1)) >= len(fence):
                fence = None
            continue
        if opened:
            fence = opened.group(1)
            continue
        heading = _HEADING.match(line)
        if heading:
            found.append((number, len(heading.group(1)), line))
    return found


def _path_word(path):
    return re.compile(r"(?<![\w./-])%s(?![\w-]|\.\w)" % re.escape(path))


def heads_section(doc_text, path):
    """Whether a document has a Markdown heading naming `path` in full."""
    if path not in doc_text:
        return False
    word = _path_word(path)
    return any(word.search(text) for _n, _l, text in _headings(doc_text))


def section_spans(doc_text, paths):
    """`[(first, last)]` - the 1-based line span of each section whose heading
    names one of `paths` in full: the heading to the line before the next
    heading of the same or a higher level, or the end of the document."""
    words = [_path_word(p) for p in paths if p and p in doc_text]
    if not words:
        return []
    heads = _headings(doc_text)
    end = doc_text.count("\n") + 1
    spans = []
    for i, (number, level, text) in enumerate(heads):
        if not any(w.search(text) for w in words):
            continue
        after = [n for n, lv, _t in heads[i + 1:] if lv <= level]
        spans.append((number, (after[0] - 1) if after else end))
    return spans


def _read_text(root, path):
    """A tracked file's text off the working tree, or "" when it cannot be read."""
    try:
        with open(os.path.join(root, *path.split("/")), "r", encoding="utf-8",
                  errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _declared_covers(entry, path):
    """Whether a task's `files` entry covers `path`: the entry itself, or
    anything under it as a directory. THE SAME RULE AS `_task_outputs.covers`,
    which the plan gate and the commit scope read, and spelled here because
    this module and `_task_outputs` share a layer and the layer lint refuses a
    same-layer import as it refuses a downward one - the suite holds the two
    to one answer. A `:line-range` suffix is dropped, and no character of an
    entry is a pattern: `app/[id]/page.tsx` is one file."""
    if not entry or not path:
        return False
    e = re.sub(r":[0-9][0-9,-]*\Z", "", str(entry).replace("\\", "/")).rstrip("/")
    p = str(path).replace("\\", "/")
    return bool(e) and (p == e or p.startswith(e + "/"))


def covered_by(entries, path):
    """Whether one of a task's declared `entries` covers `path`, by the rule
    the plan gate reads (`_declared_covers`) - never as a glob, which the task
    cannot edit under."""
    return any(_declared_covers(entry, path) for entry in entries)


def _doc_listed(patterns, path):
    """Whether `path` is one of the documents the project declares as readers,
    each a path or a glob pattern (`docs/*.md`) - a project setting, not a
    task's `files`, so a pattern is meant here."""
    return any(entry == path or (any(c in entry for c in "*?[")
                                 and fnmatch.fnmatchcase(path, entry))
               for entry in patterns)


def _owed_reason(root, path, reader, file_text, read, spans=None,
                 section_docs=(), memo=None):
    """`(kind, basis)` when `reader` is a reader an edit to `path` can reach,
    else None; `spans` bounds the passages a `text` pin may quote, and
    `section_docs` are the documents the project declares as readers - the
    only ones whose heading naming `path` makes them owed. A heading in any
    other Markdown file (an agent's rules, a note) describes, it does not read."""
    stem = posixpath.splitext(posixpath.basename(reader))[0]
    if stem in suite_stems(path):
        return "suite", "its own suite"
    if is_doc(reader):
        if _doc_listed(section_docs, reader) \
                and heads_section(read(root, reader), path):
            return "section", "a section headed by its path"
        return None
    text = read(root, reader)
    passage = pinned_passage(text, path, file_text, spans, reader, memo)
    if passage is not None:
        shown = passage.strip()
        shown = shown if len(shown) <= 60 else shown[:57] + "..."
        return "text", "quotes its text beside its path: %r" % (shown,)
    if path.endswith(".py") and reader.endswith(".py"):
        function = parsing_function(text, path, memo)
        if function is not None:
            return "parses", ("names its path and parses source in `%s()`"
                              % (function,))
    return None


def _edit_spans(path, file_text, declared, regions):
    """The line spans of `path` a task edits, or None for the whole file - the
    rule the comment above `ANCHOR_WINDOW` states."""
    if path in regions:
        return regions[path]
    if posixpath.splitext(path)[1].lower() in _MARKDOWN_EXTS:
        spans = section_spans(file_text, [p for p in declared if p != path])
        return spans or None
    return None


def _unique(paths):
    found = []
    for path in paths:
        if path not in found:
            found.append(path)
    return found


def owed(root, paths, exclude=(), git=None, read=None, regions=None,
         readers=(), removed=(), section_docs=(), memo=None):
    """The readers an edit to the declared `paths` can reach:
    `{"owed": [{"file", "reads", "kind", "basis"}], "errors": [{"path",
    "error"}]}`, one row per reader (the first declared path it reads), in the
    order `dependants` ranks them. `regions` maps a declared path to the
    1-based `(first, last)` line spans the task edits, None meaning all of it;
    `readers` are declared paths that answer a reading and are not scanned;
    `removed` are paths the task deletes or renames, whose importers are owed;
    `section_docs` are the documents (paths or glob patterns) the project
    declares as readers, the only ones a `section` heading makes owed. A reader
    a declared pattern covers is never owed, its own suite included; a
    literally declared one is still listed, for the caller to subtract. A path not on disk is a creation and is skipped unless it is removed; a
    path whose references could not be read is an error, never an empty
    answer. `memo` is the dict each reader's lines, literals and parsing
    functions are kept in; every entry is keyed by the text it was read from,
    so a caller asking again over other paths may hand the same dict in."""
    run = git if git is not None else run_git
    read = read if read is not None else _read_text
    declared = _unique(_norm(p) for p in paths)
    doc_readers = [_norm(p) for p in section_docs or ()]
    # A reader a declared DIRECTORY covers is the task's already. A literally
    # declared reader is still reported: `audit-task` reads these rows to tell
    # which of a task's new entries answer a reading, and drops a declared one
    # from what `start` asks itself. No entry is a glob: a reader a pattern
    # shaped entry would match is one the task cannot edit.
    directories = list(declared)
    answering = set(_norm(p) for p in readers)
    gone = set(_norm(p) for p in removed)
    bounds = dict((_norm(k), v) for k, v in (regions or {}).items())
    seeds = [p for p in declared if p not in answering]
    rows, errors, seen = [], [], set()
    # Each reader's lines, literals and parsing functions, read once for every
    # declared path that asks about it (`pinned_passage`, `parsing_function`).
    memo = {} if memo is None else memo

    def add(reader, path, kind, basis):
        seen.add(reader)
        rows.append({"file": reader, "reads": path, "kind": kind,
                     "basis": basis})

    for path in _unique(seeds + sorted(gone)):
        on_disk = os.path.isfile(os.path.join(root, *path.split("/")))
        if not on_disk and path not in gone:
            continue
        refs, error = _references(root, path, exclude, run)
        if error is not None:
            errors.append({"path": path, "error": error})
            continue
        if path in gone:
            for ref in refs:
                if ref["via"] == "import" and not is_doc(ref["file"]) \
                        and ref["file"] not in seen:
                    add(ref["file"], path, "import",
                        "imports or loads it, and the task deletes or renames it")
        if not on_disk or path not in seeds:
            continue
        file_text = read(root, path)
        spans = _edit_spans(path, file_text, declared, bounds)
        for ref in refs:
            if ref["file"] in seen or any(
                    p != ref["file"] and _declared_covers(p, ref["file"])
                    for p in directories):
                continue
            reason = _owed_reason(root, path, ref["file"], file_text, read,
                                  spans, doc_readers, memo)
            if reason is not None:
                add(ref["file"], path, reason[0], reason[1])
    return {"owed": rows, "errors": errors}


# --- the rendering --------------------------------------------------------------
# What one section of a brief may hold: the declared files it scans and the lines
# it renders. Every brief carries the section, and a task can declare hundreds of
# files, so a cut is counted and the command listing the rest is printed with it.
FILE_BUDGET = 12
LINE_BUDGET = 24
_UNSEEN = "aliased or dynamic imports are not seen"


def _searched(path):
    """How `path` was searched, as the words after `names it`."""
    if path.endswith(".py"):
        return "by path, basename or module import"
    if is_js(path):
        return "by path, basename or import stem; %s" % (_UNSEEN,)
    return "by path or basename"


def none_line(results):
    """The one line for results that found nothing - saying what was searched,
    since an empty answer is only as wide as the search behind it."""
    paths = [r["path"] for r in results]
    ways = ["path", "basename"]
    if any(p.endswith(".py") for p in paths):
        ways.append("Python module import")
    if any(is_js(p) for p in paths):
        ways.append("JS/TS import stem")
    text = "No tracked file names any file searched here, by %s or %s" % (
        ", ".join(ways[:-1]), ways[-1])
    if any(p.endswith(".py") for p in paths):
        text += ", or a top-level name a Python file defines"
    if any(is_js(p) for p in paths):
        text += "; %s" % (_UNSEEN,)
    return text + "."


def _has_any(result):
    return bool(result["error"] or result["total"] or result["symbols"]
                or result["namesError"] or result["prose"]
                or result["proseError"])


def _counted(shown, total, noun):
    plural = noun if total == 1 else noun + "s"
    if len(shown) < total:
        return "%d of %d %s shown" % (len(shown), total, plural)
    return "%d %s" % (total, plural)


def _cap(items, cap):
    return items if cap is None else items[:cap]


def _names_line(result, name_cap=None, file_cap=None):
    symbols = result["symbols"]
    shown = _cap(symbols, name_cap)
    parts = []
    for sym in shown:
        files = _cap(sym["files"], file_cap)
        more = "" if len(files) == sym["total"] else " (%d of %d)" % (
            len(files), sym["total"])
        parts.append("%s in %s%s" % (sym["name"], ", ".join(files), more))
    if result["namesError"]:
        parts.append("names not read: %s" % (result["namesError"],))
    cut = "" if len(shown) == len(symbols) else ", %d shown" % (len(shown),)
    return "  names used elsewhere (%d of %d defined%s): %s" % (
        len(symbols), result["defined"], cut, "; ".join(parts))


def _prose_part(row, name_cap=None):
    names = _cap(row["names"], name_cap)
    more = len(row["names"]) - len(names)
    return "%s (%s%s)" % (row["file"], ", ".join(
        "`%s`:%d" % (n, line) for n, line in names),
        " +%d more" % (more,) if more else "")


def _prose_line(result, file_cap=None, name_cap=None):
    """The files whose prose names the file's terms, with the names they use and
    where - the count beside a cut - or why the passages were not read."""
    rows = prose_files(result["prose"])
    shown = _cap(rows, file_cap)
    parts = [_prose_part(r, name_cap) for r in shown]
    if result["proseError"]:
        parts.append("passages not read: %s" % (result["proseError"],))
    return "  named in prose (%s): %s" % (_counted(shown, len(rows), "file"),
                                          "; ".join(parts))


def _cuts(items, cap, inner, inner_cap):
    """Whether rendering `items` under `cap` items, and `inner_cap` of each
    item's `inner` count, would leave any of them out; None caps cut nothing."""
    if cap is not None and len(items) > cap:
        return True
    return inner_cap is not None and any(inner(i) > inner_cap for i in items)


def _totals_line(result, rest_command):
    """The one line standing in for a names or prose list a bound would cut:
    the totals of both, the errors that kept either unread, and the command
    that prints every name and every prose file - a sample chosen by fewest
    files names neither a caller nor a helper to reuse."""
    parts = []
    if result["symbols"]:
        parts.append("names used elsewhere: %d of %d defined"
                     % (len(result["symbols"]), result["defined"]))
    if result["namesError"]:
        parts.append("names not read: %s" % (result["namesError"],))
    if result["prose"]:
        files = len(prose_files(result["prose"]))
        parts.append("named in prose: %d file%s" % (files, "" if files == 1 else "s"))
    if result["proseError"]:
        parts.append("passages not read: %s" % (result["proseError"],))
    return "  %s - every one: %s" % ("; ".join(parts), rest_command)


def _block(result, caps=None, rest_command=None):
    """One declared file's lines. `caps` (`BLOCK_CAPS` in a brief's section,
    None for the unbounded listing) bounds the names and prose lists; when
    either would be cut, both give way to one `_totals_line` naming
    `rest_command`. The dependant files are cut by the scan's own `cap`."""
    if result["error"]:
        return ["- %s: could not read its dependants: %s"
                % (result["path"], result["error"])]
    if result["total"]:
        listed = ", ".join("%s (%s)" % (f["file"], f["via"])
                           for f in result["files"])
        lines = ["- %s: %s - %s" % (
            result["path"], _counted(result["files"], result["total"], "file"),
            listed)]
    else:
        lines = ["- %s: no tracked file names it %s"
                 % (result["path"], _searched(result["path"]))]
    caps = caps or {}
    rows = prose_files(result["prose"])
    if caps and (
            _cuts(result["symbols"], caps.get("names"), lambda s: s["total"],
                  caps.get("nameFiles"))
            or _cuts(rows, caps.get("prose"), lambda r: len(r["names"]),
                     caps.get("proseNames"))):
        return lines + [_totals_line(result, rest_command)]
    if result["symbols"] or result["namesError"]:
        lines.append(_names_line(result, caps.get("names"), caps.get("nameFiles")))
    if result["prose"] or result["proseError"]:
        lines.append(_prose_line(result, caps.get("prose"), caps.get("proseNames")))
    return lines


def render(results):
    """Every result's lines, unbounded - every name with every file naming it
    and every prose file - and one line in all when nothing names any of the
    files, so the answer is never silently absent. Its files are as many as
    the scan kept, so a full listing scans with `cap=None`."""
    if not any(_has_any(r) for r in results):
        return [none_line(results)]
    return [line for result in results for line in _block(result)]


def _named_in(path, text):
    return bool(text) and (path in text or re.search(
        r"(?<![\w-])%s(?![\w-])" % re.escape(posixpath.basename(path)), text)
        is not None)


def scan_order(paths, description):
    """Which declared files a budgeted section reaches first: the ones the
    task's description names (by path or basename), then source files, then
    documents - each group in the order the task declares them."""
    def rank(path):
        if _named_in(path, description or ""):
            return 0
        return 2 if is_doc(path) else 1
    return [p for _i, p in sorted(enumerate(paths),
                                  key=lambda ip: (rank(ip[1]), ip[0]))]


def section(root, paths, description, rest_command, exclude=(), git=None,
            file_budget=FILE_BUDGET, line_budget=LINE_BUDGET, config_roots=()):
    """A brief's bounded section: `{"lines", "shown", "declared",
    "answerable"}`. At most `file_budget` files are scanned, in `scan_order`,
    and whole files' lines are kept while they fit `line_budget`; when fewer
    files are shown than were declared, the last line says how many of how many
    and gives `rest_command`, which lists them all. `answerable` is whether any
    shown file has something to answer for."""
    order = scan_order([_norm(p) for p in paths], description)
    scanned = order if file_budget is None else order[:file_budget]
    results = dependants(root, scanned, exclude=exclude, git=git,
                         config_roots=config_roots)
    if not any(_has_any(r) for r in results):
        lines, shown = [none_line(results)], results
    else:
        lines, shown = [], []
        for result in results:
            block = _block(result, BLOCK_CAPS, rest_command)
            if line_budget is not None and len(lines) + len(block) > line_budget:
                break
            lines += block
            shown.append(result)
    if len(shown) < len(paths):
        lines.append("dependants of %d of %d declared files shown; the rest: %s"
                     % (len(shown), len(paths), rest_command))
    return {"lines": lines, "shown": len(shown), "declared": len(paths),
            "answerable": any(_has_any(r) for r in shown)}


# --- the callers of what a diff changes -------------------------------------------
# The readers above are of a FILE; these are of a NAME the diff changed. A hunk
# that edits a top-level def, class or module constant can leave a caller in a
# file the task never declared reading the old meaning, and only that caller's
# line says so. The names come from the diff's hunk ranges laid over `ast`'s
# spans on both sides - the base side for a name removed or rewritten, the
# working side for one added - and each caller is a whole-word `git grep` hit in
# a tracked file, outside the changed spans. A word grep over-reports (a comment,
# a same-named local) and misses an alias; both are stated to the reader, and the
# reviewer judges each site rather than trusting the list.
CALLER_NAME_CAP = 6
CALLER_SITE_CAP = 8
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
CALLER_UNSEEN = ("a whole-word git grep over tracked files: an aliased import or "
                 "a call built at run time is not seen, and a comment or a "
                 "same-named local is listed")


def hunk_ranges(diff_text):
    """`{path: (old_lines, new_lines)}` from a `-U0` unified diff: the line
    numbers each side's hunks cover. A pure insertion covers no old line and a
    pure deletion no new one, so the line it sits beside is added on that side,
    which is what puts a deletion inside the function it was cut from."""
    ranges, old_path, path = {}, None, None
    for line in diff_text.split("\n"):
        if line.startswith("--- "):
            old_path = None if line[4:] == "/dev/null" else _norm(line[6:])
        elif line.startswith("+++ "):
            path = old_path if line[4:] == "/dev/null" else _norm(line[6:])
            ranges.setdefault(path, (set(), set()))
        elif path is not None:
            hunk = _HUNK.match(line)
            if not hunk:
                continue
            o_start, o_len, n_start, n_len = (
                int(hunk.group(1)), int(hunk.group(2) or 1),
                int(hunk.group(3)), int(hunk.group(4) or 1))
            old, new = ranges[path]
            old.update(range(o_start, o_start + o_len) if o_len else [o_start])
            new.update(range(n_start, n_start + n_len) if n_len else [n_start])
    return ranges


def _target_names(node):
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    return [t.id for t in targets if isinstance(t, ast.Name)]


def top_level_spans(source):
    """`[(name, kind, first, last)]` for each top-level def, class and module
    constant, decorators included in the span; `None` when the source does not
    parse, which the caller reports rather than reading as 'nothing changed'."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    spans = []
    for node in tree.body:
        last = getattr(node, "end_lineno", node.lineno)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            kind = "class" if isinstance(node, ast.ClassDef) else "def"
            spans.append((node.name, kind, first, last))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            spans += [(n, "constant", node.lineno, last) for n in _target_names(node)]
    return spans


def changed_names(old_source, new_source, old_lines, new_lines):
    """`(names, unparsed)`: `[(name, kind, new_span)]` of the top-level names a
    hunk touches on either side, in source order, and the sides that did not
    parse. `new_span` is `(first, last)` on the working side, or None for a
    name the diff removed."""
    changed, unparsed, new_spans = {}, [], {}
    for side, source, lines in (("base", old_source, old_lines),
                                ("working", new_source, new_lines)):
        spans = top_level_spans(source) if source is not None else []
        if spans is None:
            unparsed.append(side)
            continue
        for name, kind, first, last in spans:
            if side == "working":
                new_spans[name] = (first, last)
            hit = any(first <= n <= last for n in lines)
            if hit and not _PRIVATE_NAME.match(name):
                changed.setdefault(name, (kind, first))
    order = sorted(changed, key=lambda n: changed[n][1])
    return [(n, changed[n][0], new_spans.get(n)) for n in order], unparsed


def _old_source(root, against, path, git):
    code, out, _err = git(["show", "%s:%s" % (against, path)], root)
    return out if code == 0 else None


def _new_source(root, path):
    try:
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def grep_command(names, exclude=()):
    """The command that lists every whole-word site of `names`, unbounded."""
    return "git grep -n -I -w -F %s %s" % (
        " ".join("-e %s" % (n,) for n in names), " ".join(
            "'%s'" % (p,) if p.startswith(":") else p for p in _pathspec(exclude)))


def _sites(root, name, path, skip, exclude, git):
    """`(sites, error)`: `file:line` of each whole-word hit of `name` in a
    tracked file, less the lines `skip` holds for `path`."""
    code, out, err = git(["grep", "-n", "-I", "-w", "-F", "-z", "-e", name]
                         + _pathspec(exclude), root)
    error = _grep_error(code, err)
    if error:
        return [], error
    sites = []
    for row in out.split("\n"):
        parts = row.split("\0")
        if len(parts) < 3 or not parts[1].isdigit():
            continue
        where, number = _norm(parts[0]), int(parts[1])
        if where == path and number in skip:
            continue
        sites.append("%s:%d" % (where, number))
    return sites, None


def python_paths(paths):
    """The `.py` entries of `paths`, normalized - what the caller's diff is
    restricted to and what `changed_callers` names as searched."""
    return [_norm(p) for p in paths if _norm(p).endswith(".py")]


def changed_callers(root, paths, diff, against="HEAD", exclude=(), git=None,
                    name_cap=CALLER_NAME_CAP, site_cap=CALLER_SITE_CAP):
    """The callers of every top-level name the diff of `paths` against
    `against` changes, in `root`. `diff` is `(code, out, err)` of `git diff
    -U0 <against> -- <python_paths(paths)>` run in `root` by the caller: the
    paths a task declares are the plan's, and only a module that reaches
    `_config`'s path pair may turn them into a git listing - this one sits
    below it. Returns `{"error", "python", "unparsed", "names", "cut"}`:
    `python` the changed `.py` files read, `names` one
    `{"path", "name", "kind", "sites", "total"}` per searched name, `cut` the
    `(path, name)` pairs past `name_cap`. A changed file's own changed lines
    and the changed name's own span there are not its callers."""
    git = git or run_git
    py = python_paths(paths)
    result = {"error": None, "python": py, "unparsed": [], "names": [], "cut": []}
    if not py:
        return result
    code, out, err = diff
    if code != 0:
        result["error"] = "git diff -U0 %s exited %s: %s" % (
            against, code, (err.strip().splitlines() or [""])[0])
        return result
    found = []
    for path, (old_lines, new_lines) in sorted(hunk_ranges(out).items()):
        if not path or not path.endswith(".py"):
            continue
        names, unparsed = changed_names(_old_source(root, against, path, git),
                                        _new_source(root, path),
                                        old_lines, new_lines)
        result["unparsed"] += ["%s (%s side)" % (path, s) for s in unparsed]
        for name, kind, span in names:
            skip = set(new_lines) | (set(range(span[0], span[1] + 1)) if span else set())
            found.append((path, name, kind, skip))
    for path, name, kind, skip in found[:name_cap]:
        sites, error = _sites(root, name, path, skip, exclude, git)
        if error:
            result["error"] = "git grep for %s: %s" % (name, error)
            return result
        result["names"].append({"path": path, "name": name, "kind": kind,
                                "sites": sites[:site_cap], "total": len(sites)})
    result["cut"] = [(p, n) for p, n, _k, _s in found[name_cap:]]
    return result


def caller_lines(result, exclude=()):
    """The brief's lines for `changed_callers`. Every outcome names what was
    searched, so an empty list never reads as 'no caller is affected'."""
    if result["error"]:
        return ["The caller scan could not run, so nothing here says the callers "
                "were checked: %s" % (result["error"],)]
    if not result["python"]:
        return ["No `.py` file in the task's diff, so no top-level name was parsed "
                "and no caller was searched; this says nothing about callers of "
                "anything else the task changed."]
    lines = ["Searched: the top-level defs, classes and module constants whose "
             "lines a hunk of %s changes (ast on both sides), each by %s."
             % (", ".join(result["python"]), CALLER_UNSEEN)]
    lines += ["- %s did not parse, so its changed names are not listed" % (u,)
              for u in result["unparsed"]]
    if not result["names"] and not result["cut"]:
        return lines + ["No hunk touches a top-level name, so no caller was "
                        "searched - not a finding that no caller is affected."]
    for row in result["names"]:
        head = "- `%s` (%s in %s): " % (row["name"], row["kind"], row["path"])
        if not row["total"]:
            lines.append(head + "no site outside the changed lines - searched `%s`"
                         % (grep_command([row["name"]], exclude),))
            continue
        cut = (" (%d of %d shown; the rest: `%s`)"
               % (len(row["sites"]), row["total"], grep_command([row["name"]], exclude))
               if len(row["sites"]) < row["total"] else "")
        lines.append(head + ", ".join(row["sites"]) + cut)
    if result["cut"]:
        names = [n for _p, n in result["cut"]]
        lines.append("%d more changed names were not searched (%s); the rest: `%s`"
                     % (len(names), ", ".join(names), grep_command(names, exclude)))
    return lines
