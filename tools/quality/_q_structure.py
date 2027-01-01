"""
The structural criteria of the quality benchmark - S2 one source of truth, S3
invasive change, S5 complexity, D1 stale prose and P1 process calls - read from
the syntax tree of the base and of the candidate rather than from the diff's
text, because what they judge (a copied function, a changed return shape, a new
branch) survives any reformatting a text diff would count as change.

`score(case, candidate, tree, criteria)` reads `tree`, the fresh copy
`_qcase.fresh_tree` built with the candidate committed on top of the case's
base, and never writes it: P1, the one criterion here that runs code, builds a
base tree and a candidate tree of its own, so a command that writes files
cannot change what another scorer reads out of the caller's tree.

Both revisions are read out of git (`base` and `HEAD` in `tree`), never out of
the working directory, so an untracked file the tree happens to hold is not
part of either side.

What each criterion can and cannot see is stated beside the function that
computes it. The ones that matter to a reader of a score:

  * a clone is a function the candidate ADDED whose normalised body matches a
    base function that still exists in the candidate; a function that moved
    (its original gone) is not a clone;
  * a parallel reader is only the checkable half of "a second reader of the
    same fact": a git or subprocess argv prefix, or a read-mode `open` of a
    path literal, that another function of the same file already held at base;
  * callers are found by name, so a method is matched on its attribute name in
    every file and the count is an upper bound;
  * P1 counts `subprocess.Popen` calls made inside Python processes, through a
    `sitecustomize` the entry's interpreters load from `PYTHONPATH`; an entry
    that starts Python with `-I` or `-S` loads no probe, and that is reported
    as not computed rather than as zero calls.

A case's entry command may name `{fixture}`: it is replaced by the path of a
scratch copy of the case's fixture directory, made afresh for each run so the
base run cannot leave state the candidate run reads. The same path is in the
environment as `QUALITY_FIXTURE`.
"""
import ast
import difflib
import io
import json
import os
import shlex
import shutil
import subprocess
import tempfile

import _qcase

# The callees that start a process from an argv list. Matched on the callee's
# own name whatever it is reached through, so `subprocess.run` and a module that
# imported `run` read the same.
SUBPROCESS_CALLS = ("run", "Popen", "check_output", "check_call", "call")

# How many leading string constants of an argv name the fact it reads:
# `git status` is a fact, `git` alone is every git call in the file.
ARGV_PREFIX = 2

# The mode characters that make an `open` a write rather than a read.
WRITE_MODES = ("w", "a", "x", "+")

# The node kinds that each add one branch to a function. Matched by name so a
# kind newer than the running interpreter (`match_case`, `TryStar`) costs
# nothing to list and is counted wherever it parses.
BRANCH_NODES = ("If", "IfExp", "For", "AsyncFor", "While", "Try", "TryStar",
                "ExceptHandler", "match_case")

# AST fields that carry no structure a reader would call a change: load/store
# context, the 3.8 `kind` of a string constant, and type comments.
SKIPPED_FIELDS = ("ctx", "kind", "type_comment")

PROBE_LOG_ENV = "QUALITY_P1_LOG_DIR"
FIXTURE_ENV = "QUALITY_FIXTURE"

# The `sitecustomize` every Python the entry starts loads from PYTHONPATH. It
# creates one log per process when it loads, so a run in which no file appears
# is a run the probe never saw, and appends each Popen's first two argv words.
# A failure inside the wrapper is written to an `.err` file of its own, so an
# undercount is reported instead of read as fewer calls.
PROBE_SOURCE = '''\
import json as _qjson
import os as _qos
import subprocess as _qsubprocess

_QDIR = _qos.environ.get("%(env)s")
if _QDIR:
    _QLOG = _qos.path.join(_QDIR, "%%d.log" %% _qos.getpid())
    open(_QLOG, "a").close()
    _qoriginal = _qsubprocess.Popen.__init__

    def _qinit(self, *args, **kwargs):
        try:
            argv = args[0] if args else kwargs.get("args")
            if isinstance(argv, bytes):
                argv = argv.decode("utf-8", "replace")
            if isinstance(argv, str):
                words = argv.split()[:2]
            else:
                words = [_qos.fsdecode(w) if isinstance(w, bytes) else str(w)
                         for w in list(argv)[:2]]
            with open(_qos.path.join(_QDIR, "%%d.log" %% _qos.getpid()), "a") as fh:
                fh.write(_qjson.dumps(words) + "\\n")
        except Exception as exc:
            with open(_qos.path.join(_QDIR, "%%d.err" %% _qos.getpid()), "a") as fh:
                fh.write("%%s: %%s\\n" %% (type(exc).__name__, exc))
        _qoriginal(self, *args, **kwargs)

    _qsubprocess.Popen.__init__ = _qinit
''' % {"env": PROBE_LOG_ENV}


# --- reading the two revisions -------------------------------------------------
def _git_bytes(tree, args, data=None):
    """git's stdout as bytes; a non-zero exit raises `CaseError` with git's own
    message, because a revision that cannot be read is not an empty one."""
    proc = subprocess.run(["git"] + list(args), cwd=tree, input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise _qcase.CaseError("git %s exited %d: %s" % (
            " ".join(args[:2]), proc.returncode,
            proc.stderr.decode("utf-8", "replace").strip()[-300:]))
    return proc.stdout


def _paths_at(tree, rev):
    raw = _git_bytes(tree, ["ls-tree", "-r", "-z", "--name-only", rev])
    return sorted(p for p in raw.decode("utf-8", "replace").split("\0") if p)


def _blobs(tree, rev, paths):
    """`{path: text}` for each of `paths` at `rev`, in one `cat-file --batch`;
    a path the revision does not hold as a file is absent from the answer."""
    if not paths:
        return {}
    data = "".join("%s:%s\n" % (rev, p) for p in paths).encode("utf-8")
    raw = _git_bytes(tree, ["cat-file", "--batch"], data)
    out = {}
    pos = 0
    for path in paths:
        end = raw.index(b"\n", pos)
        header = raw[pos:end].split()
        pos = end + 1
        if len(header) != 3:
            continue
        size = int(header[2])
        if header[1] == b"blob":
            out[path] = raw[pos:pos + size].decode("utf-8", "replace")
        pos += size + 1
    return out


def _changed_paths(tree, base):
    """`{path: status letter}` between the base and the candidate commit, with
    renames read as a deletion and an addition: a moved function is then gone
    from its old file, which is what keeps a move from reading as a clone."""
    raw = _git_bytes(tree, ["diff", "--name-status", "--no-renames", "-z",
                            base, "HEAD"]).decode("utf-8", "replace")
    parts = [p for p in raw.split("\0") if p]
    return dict(zip(parts[1::2], parts[0::2]))


def _is_source(path):
    return path.endswith(".py") and not _qcase.is_test_path(path)


def _parse(text):
    if text is None:
        return None
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):
        return None


# --- functions as the criteria read them -----------------------------------------
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def functions(module):
    """`{qualname: node}` for every function and method in `module`, nested ones
    under their outer name (`Outer.method`, `outer.inner`). A name defined twice
    keeps the later definition, the one Python binds."""
    found = []
    stack = [(module, "")]
    while stack:
        node, prefix = stack.pop()
        for child in ast.iter_child_nodes(node):
            if isinstance(child, _DEFS):
                found.append((child.lineno, prefix + child.name, child))
                stack.append((child, prefix + child.name + "."))
            elif isinstance(child, ast.ClassDef):
                stack.append((child, prefix + child.name + "."))
            else:
                stack.append((child, prefix))
    return dict((name, node) for _line, name, node in sorted(found, key=lambda f: f[0]))


def _body(fn):
    """The function's statements with a leading docstring left out: a
    docstring is prose, and two functions differing only there are the same
    code."""
    body = list(fn.body)
    if (body and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        body = body[1:]
    return body


def own_nodes(fn):
    """Every node of `fn`'s arguments and body, not descending into a nested
    function or class - that is a function of its own in `functions()`, and
    counting it twice would charge the outer one for the inner's branches."""
    stack = [fn.args] + _body(fn)
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, _SCOPES):
            continue
        stack.extend(ast.iter_child_nodes(node))


def tokens(fn, rename):
    """The function's arguments and body as a preorder token list. With
    `rename`, every identifier and every constant is replaced by its position
    of first appearance (`n0`, `c0`), so a copy with its names changed reads
    the same; without it the tokens are exact, and two lists differing means
    the code differs."""
    names = {}
    consts = {}
    out = []

    def _slot(table, prefix, value):
        key = repr(value)
        if key not in table:
            table[key] = "%s%d" % (prefix, len(table))
        return table[key]

    def _leaf(node, value):
        if not rename:
            return repr(value)
        if isinstance(node, ast.Constant):
            return _slot(consts, "c", value)
        if isinstance(value, str):
            return _slot(names, "n", value)
        return repr(value)

    def _emit(node):
        out.append(type(node).__name__)
        if isinstance(node, _SCOPES):
            out.append(_leaf(None, node.name))
            return
        for field, value in ast.iter_fields(node):
            if field in SKIPPED_FIELDS:
                continue
            for item in (value if isinstance(value, list) else [value]):
                if isinstance(item, ast.AST):
                    _emit(item)
                elif item is not None:
                    out.append(_leaf(node, item))

    _emit(fn.args)
    for stmt in _body(fn):
        _emit(stmt)
    return out


def statements(fn):
    """Statements in the function's own body, the docstring left out and a
    nested definition counted as the one statement that defines it."""
    return sum(1 for node in own_nodes(fn) if isinstance(node, ast.stmt))


def branches(fn):
    """Branch points in the function's own body: each `BRANCH_NODES` node, each
    extra operand of a boolean operator, each `if` of a comprehension."""
    count = 0
    for node in own_nodes(fn):
        kind = type(node).__name__
        if kind in BRANCH_NODES:
            count += 1
        elif isinstance(node, ast.BoolOp):
            count += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            count += len(node.ifs)
    return count


def _similarity(a, b, floor):
    """SequenceMatcher's ratio of two token lists, or None when an upper bound
    already rules out reaching `floor` - the bounds are exact, so skipping on
    them never drops a pair that would have matched."""
    total = len(a) + len(b)
    if not total or 2.0 * min(len(a), len(b)) / total < floor:
        return None
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if matcher.real_quick_ratio() < floor or matcher.quick_ratio() < floor:
        return None
    return matcher.ratio()


# --- readers of a fact ---------------------------------------------------------
def _callee(call):
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _string_prefix(node):
    """The leading string constants of a list or tuple literal."""
    if not isinstance(node, (ast.List, ast.Tuple)):
        return []
    words = []
    for elt in node.elts:
        if not (isinstance(elt, ast.Constant) and isinstance(elt.value, str)):
            break
        words.append(elt.value)
    return words


def _path_literal(node):
    """A path an `open` names in literals: the string itself, or an
    `os.path.join` whose literal parts are kept and whose computed parts read
    `*`. None when no part of it is a literal."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Call) and _callee(node) == "join" and node.args:
        parts = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str)
                 else "*" for a in node.args]
        if any(p != "*" for p in parts):
            return "/".join(parts)
    return None


def _open_mode(call):
    if len(call.args) > 1:
        node = call.args[1]
    else:
        node = next((k.value for k in call.keywords if k.arg == "mode"), None)
    if node is None:
        return "r"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def reader_key(call):
    """The fact a call reads, as a string, or None when the call is not a
    reader this criterion can check. `git status` for an argv whose first
    words are those (a callee named for git may leave `git` out of its argv,
    and it is put back so both spellings meet); `open <path>` for a read-mode
    open of a path literal."""
    name = _callee(call)
    if name is None or not call.args:
        return None
    if name in SUBPROCESS_CALLS or "git" in name.lower():
        words = _string_prefix(call.args[0])
        if "git" in name.lower() and words and os.path.basename(words[0]) != "git":
            words = ["git"] + words
        if len(words) >= ARGV_PREFIX:
            return " ".join([os.path.basename(words[0])] + words[1:ARGV_PREFIX])
        return None
    if name == "open":
        mode = _open_mode(call)
        path = _path_literal(call.args[0])
        if path is None or mode is None or any(m in mode for m in WRITE_MODES):
            return None
        return "open %s" % (path,)
    return None


def reader_keys(fn):
    """`{fact: count}` of the checkable reads in the function's own body."""
    out = {}
    for node in own_nodes(fn):
        if isinstance(node, ast.Call):
            key = reader_key(node)
            if key is not None:
                out[key] = out.get(key, 0) + 1
    return out


# --- signature and return shape ------------------------------------------------
def _param(name, default, source):
    if default is None:
        return name
    text = ast.get_source_segment(source, default) if source else None
    return "%s=%s" % (name, text if text is not None else ast.dump(default))


def signature(fn, source):
    """`(key, text)`: an exact comparable key of the parameters - names, kinds
    and default expressions - and the same signature as a reader would write it."""
    args = fn.args
    posonly = list(getattr(args, "posonlyargs", []))
    positional = posonly + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    key = []
    text = []
    for index, (arg, default) in enumerate(zip(positional, defaults)):
        key.append(("pos", arg.arg, ast.dump(default) if default is not None else None))
        text.append(_param(arg.arg, default, source))
        if posonly and index == len(posonly) - 1:
            key.append(("/",))
            text.append("/")
    if args.vararg:
        key.append(("*", args.vararg.arg))
        text.append("*" + args.vararg.arg)
    elif args.kwonlyargs:
        key.append(("*",))
        text.append("*")
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        key.append(("kw", arg.arg, ast.dump(default) if default is not None else None))
        text.append(_param(arg.arg, default, source))
    if args.kwarg:
        key.append(("**", args.kwarg.arg))
        text.append("**" + args.kwarg.arg)
    return tuple(key), "(%s)" % ", ".join(text)


def _shape(value):
    if value is None or (isinstance(value, ast.Constant) and value.value is None):
        return "None"
    if isinstance(value, ast.Tuple):
        return "tuple(%d)" % len(value.elts)
    if isinstance(value, ast.Dict):
        keys = value.keys
        if keys and all(isinstance(k, ast.Constant) and isinstance(k.value, str)
                        for k in keys):
            return "dict{%s}" % ",".join(sorted(k.value for k in keys))
        return "dict"
    if isinstance(value, ast.Name):
        return "name"
    return "expr"


def return_shapes(fn):
    """The sorted set of shapes the function's own `return`s produce - `None`,
    `tuple(N)`, `dict{keys}`, `name`, `expr` - plus `generator` when it yields.
    A function with no `return` at all returns `None`."""
    shapes = set()
    for node in own_nodes(fn):
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            shapes.add("generator")
        elif isinstance(node, ast.Return):
            shapes.add(_shape(node.value))
    return sorted(shapes or {"None"})


def call_sites(sources):
    """`{name: ["path:line", ...]}` over every call in `sources` (`{path:
    text}`), keyed by the bare name the call reaches - the function name, or
    the attribute name of a method call. Files that do not parse are skipped
    and returned second, so the caller can say how much it did not read."""
    sites = {}
    unparsed = []
    for path in sorted(sources):
        module = _parse(sources[path])
        if module is None:
            unparsed.append(path)
            continue
        for node in ast.walk(module):
            if isinstance(node, ast.Call):
                name = _callee(node)
                if name is not None:
                    sites.setdefault(name, []).append("%s:%d" % (path, node.lineno))
    return dict((k, sorted(v, key=_site_order)) for k, v in sites.items()), unparsed


def _site_order(site):
    path, _sep, line = site.rpartition(":")
    return path, int(line)


# --- the change, read once ------------------------------------------------------
def read_change(tree, base):
    """Both revisions of every changed non-test `.py` file, parsed:
    `{"files": {path: {"status", "base", "candidate", "base_fns",
    "candidate_fns"}}, "unparsed": [path]}` where `unparsed` names a candidate
    file that does not parse - S2, S3 and S5 are not computed over a file whose
    functions cannot be read."""
    changed = _changed_paths(tree, base)
    paths = sorted(p for p in changed if _is_source(p))
    before = _blobs(tree, base, paths)
    after = _blobs(tree, "HEAD", paths)
    files = {}
    unparsed = []
    for path in paths:
        base_mod = _parse(before.get(path))
        cand_mod = _parse(after.get(path))
        if path in after and cand_mod is None:
            unparsed.append(path)
        files[path] = {
            "status": changed[path],
            "base": before.get(path),
            "candidate": after.get(path),
            "base_fns": functions(base_mod) if base_mod is not None else {},
            "candidate_fns": functions(cand_mod) if cand_mod is not None else {},
        }
    return {"files": files, "unparsed": unparsed}


def _touched(entry):
    """`(added, changed, removed)` qualnames of one file: present only in the
    candidate, present in both with different exact tokens, present only at
    base."""
    base_fns = entry["base_fns"]
    cand_fns = entry["candidate_fns"]
    added = sorted(set(cand_fns) - set(base_fns))
    removed = sorted(set(base_fns) - set(cand_fns))
    changed = sorted(q for q in set(base_fns) & set(cand_fns)
                     if tokens(base_fns[q], False) != tokens(cand_fns[q], False))
    return added, changed, removed


def _kind(criteria, mid):
    return criteria["criteria"][mid]["kind"]


def _threshold(criteria, key):
    """A threshold from `criteria.json`, or None when it holds none - the
    caller then reports the criterion as not computed rather than invent one."""
    return criteria.get("thresholds", {}).get(key)


# --- S2 one source of truth -----------------------------------------------------
def _base_index(tree, base, floor_statements):
    """Every function at base in a non-test `.py` file, with its renamed
    tokens, for functions of at least `floor_statements` statements.
    `(rows, files read, files unparsed)`, rows as `(path, qualname, tokens)`."""
    paths = [p for p in _paths_at(tree, base) if _is_source(p)]
    texts = _blobs(tree, base, paths)
    rows = []
    unparsed = []
    for path in paths:
        module = _parse(texts.get(path))
        if module is None:
            unparsed.append(path)
            continue
        for name, node in sorted(functions(module).items()):
            if statements(node) >= floor_statements:
                rows.append((path, name, tokens(node, True)))
    return rows, len(paths), unparsed


def _still_there(change, path, name):
    """The base function `path::name` exists in the candidate - unchanged files
    are identical, so only a changed file needs asking."""
    entry = change["files"].get(path)
    return entry is None or name in entry["candidate_fns"]


def score_s2(tree, base, change, criteria):
    mid = "S2"
    kind = _kind(criteria, mid)
    floor = _threshold(criteria, "S2_clone_similarity")
    least = _threshold(criteria, "S2_min_statements")
    if floor is None or least is None:
        return _qcase.not_applicable(mid, kind, "criteria.json lacks S2_clone_similarity "
                                     "or S2_min_statements")
    if change["unparsed"]:
        return _qcase.not_applicable(mid, kind, "candidate file(s) do not parse: %s"
                                     % ", ".join(change["unparsed"]))
    added = []
    readers = []
    for path in sorted(change["files"]):
        entry = change["files"][path]
        new, changed, _removed = _touched(entry)
        added.extend((path, q) for q in new)
        readers.extend(_new_readers(path, entry, new, changed))
    clones, searched = _clones(tree, base, change, added, floor, least)
    items = ([dict(c, kind="clone") for c in clones]
             + [dict(r, kind="reader") for r in readers])
    basis = ("clones: %s; similarity >= S2_clone_similarity=%s over renamed AST "
             "tokens, bodies of at least S2_min_statements=%s statements. readers: "
             "git/subprocess argv prefixes and read-mode open() path literals of added "
             "or changed functions that another function of the same file held at "
             "base. %d clone(s), %d parallel reader(s)"
             % (searched, floor, least, len(clones), len(readers)))
    return _qcase.metric(mid, 0 if items else 1, kind, basis, items)


def _clones(tree, base, change, added, floor, least):
    """`(items, searched)`: one item per added function that copies a base
    function still present in the candidate - the best match, ties broken by
    the copied function's name - and a sentence saying what was compared, so a
    search over nothing says it was one."""
    candidates = []
    for path, name in added:
        node = change["files"][path]["candidate_fns"][name]
        if statements(node) >= least:
            candidates.append((path, name, tokens(node, True)))
    if not candidates:
        return [], ("%d function(s) added in non-test .py files, none large enough "
                    "to compare" % len(added))
    rows, read, unparsed = _base_index(tree, base, least)
    found = []
    for path, name, toks in candidates:
        matches = []
        for bpath, bname, btoks in rows:
            if not _still_there(change, bpath, bname):
                continue
            ratio = _similarity(toks, btoks, floor)
            if ratio is not None and ratio >= floor:
                matches.append((-ratio, "%s::%s" % (bpath, bname)))
        if matches:
            ratio, copied = min(matches)
            found.append({"function": "%s::%s" % (path, name), "copies": copied,
                          "similarity": round(-ratio, 4)})
    searched = ("%d added function(s) compared with %d base function(s) from %d "
                "non-test .py file(s)%s"
                % (len(candidates), len(rows), read - len(unparsed),
                   "; %d base file(s) did not parse: %s" % (len(unparsed), ", ".join(unparsed))
                   if unparsed else ""))
    return found, searched


def _new_readers(path, entry, added, changed):
    """The reads an added or changed function makes that it did not make at
    base, where another function of the same file already made them at base."""
    held = {}
    for name, node in entry["base_fns"].items():
        for key in reader_keys(node):
            held.setdefault(key, set()).add(name)
    out = []
    for name in sorted(added + changed):
        now = reader_keys(entry["candidate_fns"][name])
        before = reader_keys(entry["base_fns"][name]) if name in entry["base_fns"] else {}
        for key in sorted(now):
            others = sorted(held.get(key, set()) - {name})
            if now[key] > before.get(key, 0) and others:
                out.append({"function": "%s::%s" % (path, name), "reads": key,
                            "already_read_by": ["%s::%s" % (path, o) for o in others]})
    return out


# --- S3 invasive change ---------------------------------------------------------
def score_s3(tree, change, criteria):
    """Existing non-test definitions whose signature or return shape the
    candidate changed, or which it removed, each with the call sites in the
    candidate tree that reach it by name."""
    mid = "S3"
    kind = _kind(criteria, mid)
    if change["unparsed"]:
        return _qcase.not_applicable(mid, kind, "candidate file(s) do not parse: %s"
                                     % ", ".join(change["unparsed"]))
    found = []
    for path in sorted(change["files"]):
        entry = change["files"][path]
        _added, changed, removed = _touched(entry)
        for name in changed:
            item = _definition_change(entry, name)
            if item is not None:
                found.append((path, name, item))
        for name in removed:
            found.append((path, name, {"candidate": "removed"}))
    if not found:
        return _qcase.metric(mid, 0, kind, "%d changed non-test .py file(s): no existing "
                             "definition changed its signature or return shape, and "
                             "none was removed" % len(change["files"]), [])
    sources = _blobs(tree, "HEAD", [p for p in _paths_at(tree, "HEAD")
                                    if p.endswith(".py")])
    sites, unparsed = call_sites(sources)
    items = []
    for path, name, item in found:
        callers = sites.get(name.rsplit(".", 1)[-1], [])
        items.append(dict(item, function="%s::%s" % (path, name), callers=callers))
    total = sum(len(i["callers"]) for i in items)
    basis = ("%d existing definition(s) changed signature or return shape or were "
             "removed, reaching %d call site(s) by name over %d .py file(s) of the "
             "candidate tree%s"
             % (len(items), total, len(sources) - len(unparsed),
                "; %d file(s) did not parse and were not read: %s"
                % (len(unparsed), ", ".join(unparsed)) if unparsed else ""))
    return _qcase.metric(mid, len(items), kind, basis, items)


def _definition_change(entry, name):
    base_fn = entry["base_fns"][name]
    cand_fn = entry["candidate_fns"][name]
    base_key, base_text = signature(base_fn, entry["base"])
    cand_key, cand_text = signature(cand_fn, entry["candidate"])
    base_ret = return_shapes(base_fn)
    cand_ret = return_shapes(cand_fn)
    item = {}
    if base_key != cand_key:
        item["signature"] = {"base": base_text, "candidate": cand_text}
    if base_ret != cand_ret:
        item["returns"] = {"base": base_ret, "candidate": cand_ret}
    return item or None


# --- S5 complexity --------------------------------------------------------------
def score_s5(change, criteria):
    """The branch count of every non-test function the candidate added,
    changed or removed, base against candidate; the value is the net change."""
    mid = "S5"
    kind = _kind(criteria, mid)
    if change["unparsed"]:
        return _qcase.not_applicable(mid, kind, "candidate file(s) do not parse: %s"
                                     % ", ".join(change["unparsed"]))
    items = []
    for path in sorted(change["files"]):
        entry = change["files"][path]
        added, changed, removed = _touched(entry)
        for name in sorted(added + changed + removed):
            before = (branches(entry["base_fns"][name])
                      if name in entry["base_fns"] else None)
            after = (branches(entry["candidate_fns"][name])
                     if name in entry["candidate_fns"] else None)
            items.append({"function": "%s::%s" % (path, name), "base": before,
                          "candidate": after,
                          "delta": (after or 0) - (before or 0)})
    net = sum(i["delta"] for i in items)
    basis = ("branches (%s, each extra boolean operand, each comprehension if) of "
             "%d touched function(s) in %d changed non-test .py file(s); value is "
             "the net change" % ("/".join(BRANCH_NODES), len(items), len(change["files"])))
    return _qcase.metric(mid, net, kind, basis, items)


# --- D1 stale prose -------------------------------------------------------------
def _diff_paths(line):
    rest = line[len("diff --git "):]
    left, sep, right = rest.partition(" b/")
    old = left[2:] if left.startswith("a/") else left
    return old, (right if sep else old)


def _normal(text):
    return " ".join(text.split())


def removed_doc_lines(patch_text):
    """`{(old path, new path): [normalised line]}` for every line a patch
    removes from a `.md` file, blank lines left out. Only lines inside a hunk
    count, so a removed line that itself begins `--` is not read as a header."""
    files = {}
    current = None
    in_hunk = False
    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            paths = _diff_paths(line)
            current = [] if any(p.endswith(".md") for p in paths) else None
            if current is not None:
                files[paths] = current
            in_hunk = False
        elif current is None:
            continue
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("-") and _normal(line[1:]):
            current.append(_normal(line[1:]))
    return dict((k, v) for k, v in files.items() if v)


def _line_counts(text):
    counts = {}
    for line in (text or "").splitlines():
        norm = _normal(line)
        if norm:
            counts[norm] = counts.get(norm, 0) + 1
    return counts


def score_d1(case, tree, criteria):
    """Lines the reference removed or rewrote in a document, and how many of
    them the candidate also removed: a line the reference took out `k` times
    from a file holding it `b` times is changed by the candidate as often as
    the candidate's copy holds fewer than `b`, up to `k`."""
    mid = "D1"
    kind = _kind(criteria, mid)
    removed = removed_doc_lines(_qcase.reference_patch(case))
    if not removed:
        return _qcase.not_applicable(mid, kind, "the reference removes or rewrites "
                                     "no line in a .md file")
    olds = sorted(set(old for old, _new in removed))
    news = sorted(set(p for pair in removed for p in pair))
    before = _blobs(tree, case["base"], olds)
    after = _blobs(tree, "HEAD", news)
    total = 0
    changed = 0
    items = []
    for old, new in sorted(removed):
        wanted = {}
        for text in removed[(old, new)]:
            wanted[text] = wanted.get(text, 0) + 1
        base_counts = _line_counts(before.get(old))
        cand_text = after.get(new, after.get(old))
        cand_counts = _line_counts(cand_text)
        for text in sorted(wanted):
            k = wanted[text]
            gone = min(k, max(0, base_counts.get(text, 0) - cand_counts.get(text, 0)))
            total += k
            changed += gone
            if gone < k:
                items.append({"file": new, "line": text, "survived": k - gone})
    basis = ("%d line(s) the reference removed or rewrote in %d .md file(s); the "
             "candidate also changed %d; whitespace-normalised line match against "
             "the candidate commit" % (total, len(removed), changed))
    return _qcase.metric(mid, round(float(changed) / total, 4), kind, basis, items)


# --- P1 process calls -----------------------------------------------------------
def _run_entry(case, entry, patch_path):
    """One run of the entry command in a tree of its own, under the probe.
    `(record, problem)`: the counts, or the reason there are none."""
    root = tempfile.mkdtemp(prefix="quality-p1-")
    tree = os.path.join(root, "tree")
    try:
        tree, problem = _qcase.fresh_tree(case, patch_path, scratch=root)
        if problem:
            return None, problem
        probe = os.path.join(root, "probe")
        logs = os.path.join(root, "log")
        os.mkdir(probe)
        os.mkdir(logs)
        with io.open(os.path.join(probe, "sitecustomize" + ".py"), "w", encoding="utf-8") as fh:
            fh.write(PROBE_SOURCE)
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [probe] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        env[PROBE_LOG_ENV] = logs
        command = entry["command"]
        if entry.get("fixture"):
            source = _qcase.case_path(case, entry["fixture"])
            if not os.path.isdir(source):
                return None, "the entry's fixture %s is not a directory" % (source,)
            fixture = os.path.join(root, "fixture")
            shutil.copytree(source, fixture)
            env[FIXTURE_ENV] = fixture
            command = command.replace("{fixture}", shlex.quote(fixture))
        try:
            code, output = _qcase.run(shlex.split(command), tree, env=env)
        except OSError as exc:
            return None, "the entry could not start: %s" % (exc,)
        if code is None:
            return None, "the entry timed out"
        return _read_probe(logs, code), None
    finally:
        if os.path.isdir(root):
            _qcase.remove_tree(tree)


def _read_probe(logs, code):
    names = sorted(os.listdir(logs))
    errors = [n for n in names if n.endswith(".err")]
    calls = []
    for name in names:
        if name.endswith(".log"):
            with io.open(os.path.join(logs, name), encoding="utf-8") as fh:
                calls.extend(json.loads(line) for line in fh if line.strip())
    by_argv = {}
    for words in calls:
        label = " ".join(words)
        by_argv[label] = by_argv.get(label, 0) + 1
    return {"exit": code,
            "processes": sum(1 for n in names if n.endswith(".log")),
            "probe_errors": len(errors),
            "calls": len(calls),
            "git_calls": sum(1 for w in calls
                             if w and os.path.basename(w[0]) in ("git", "git.exe")),
            "by_argv": dict(sorted(by_argv.items()))}


def score_p1(case, candidate, criteria):
    mid = "P1"
    kind = _kind(criteria, mid)
    entry = case.get("entry")
    if not entry or not entry.get("command"):
        return _qcase.not_applicable(mid, kind, "the case declares no entry command")
    limit = _threshold(criteria, "P1_call_growth_flag")
    if limit is None:
        return _qcase.not_applicable(mid, kind, "criteria.json lacks P1_call_growth_flag")
    runs = []
    for label, patch in (("base", None),
                         ("candidate", _qcase.case_path(candidate, candidate["patch"]))):
        record, problem = _run_entry(case, entry, patch)
        if problem:
            return _qcase.not_applicable(mid, kind, "%s run: %s" % (label, problem))
        if record["processes"] == 0:
            return _qcase.not_applicable(mid, kind, "%s run: the probe loaded in no "
                                         "Python process (the entry started none, or "
                                         "ran it with -I or -S)" % label)
        if record["probe_errors"]:
            return _qcase.not_applicable(mid, kind, "%s run: the probe failed to record "
                                         "in %d process(es)" % (label, record["probe_errors"]))
        runs.append(dict(record, run=label))
    growth = runs[1]["calls"] - runs[0]["calls"]
    basis = ("subprocess.Popen calls in the Python processes of `%s`%s: base %d (git %d), "
             "candidate %d (git %d); growth %d %s P1_call_growth_flag=%s"
             % (entry["command"], " on the case fixture" if entry.get("fixture") else "",
                runs[0]["calls"], runs[0]["git_calls"], runs[1]["calls"],
                runs[1]["git_calls"], growth,
                "exceeds, flagged," if growth > limit else "within", limit))
    return _qcase.metric(mid, growth, kind, basis, runs)


# --- the module's answer --------------------------------------------------------
def score(case, candidate, tree, criteria):
    """The structural metrics of one candidate, in criterion order."""
    change = read_change(tree, case["base"])
    return [score_s2(tree, case["base"], change, criteria),
            score_s3(tree, change, criteria),
            score_s5(change, criteria),
            score_d1(case, tree, criteria),
            score_p1(case, candidate, criteria)]
