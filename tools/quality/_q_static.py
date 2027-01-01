"""
The criteria `BENCHMARK.md` computes from the candidate's diff and from the
repository's own lints, run in the fresh tree: scope (S1), size (S4),
unrequested surface (S6), unneeded prose (D2), house prose rules (D3), the
changelog fragment (D4), house lints (R1) and the claims block (R3).

Every tool a criterion runs is the FRESH TREE's copy - its lints, its release
check, its claims hook - never this checkout's, because the candidate is judged
by the rules of the repository it was written for, at the commit it started
from. A tool the case's repository does not carry makes the criterion that
needs it not computed, naming the path that is missing. A tool that crashes, or
answers in a shape the criterion cannot read, is not computed either: a
scorer that read a broken lint as a clean one would be the silent pass this
directory exists to rule out.

The tree is only read. Children run with bytecode writes off and `ruff` runs
without its cache, so the tree a later module measures holds nothing this one
left behind; scratch files go to a directory of their own, removed before
`score` returns.
"""
import ast
import json
import os
import re
import shutil
import sys
import tempfile

import _qcase

# The criteria this module returns, in the order it returns them.
OWNED = ("S1", "S4", "S6", "D2", "D3", "D4", "R1", "R3")

_LINTS_REL = os.path.join("tools", "lints")
_DEPS_REL = os.path.join(_LINTS_REL, "_deps.py")
_OUTPUT_LINTS_REL = os.path.join(_LINTS_REL, "_output_lints.py")
_RELEASE_REL = os.path.join("tools", "release.py")
_CLAIMS_HOOK_REL = os.path.join(".claude", "hooks", "require-claim-block.py")
_FRAGMENTS_DIR = "changelog.d"

# A public module constant: an upper-case name with no leading underscore.
_PUBLIC_CONSTANT = re.compile(r"^[A-Z][A-Z0-9_]*$")

# The prose lints D3 runs, each `(label, flag)` of the tree's `_deps.py`.
_PROSE_LINTS = (("register-citations", "--register-citations"),
                ("prose-numbers", "--prose-numbers"))


# --- reading the two diffs ----------------------------------------------------
def _kind(criteria, mid):
    return criteria["criteria"][mid]["kind"]


def _live(files):
    """The paths a parsed patch changed and did not delete, sorted."""
    return sorted(p for p, f in files.items() if f["status"] != "D")


def _is_doc(path):
    return path.endswith(".md")


def _is_code(path):
    return not _qcase.is_test_path(path) and not _is_doc(path)


def _child_env():
    """The environment every child runs in: bytecode writes off, so a lint
    imported out of the tree leaves no `__pycache__` in it."""
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run(argv, cwd, timeout=600):
    return _qcase.run(argv, cwd, timeout=timeout, env=_child_env())


def _lines(text):
    return [ln.rstrip() for ln in text.splitlines() if ln.strip()]


# --- S1 scope -----------------------------------------------------------------
def scope(ctx, criteria):
    """S1: changed files neither declared by the task nor changed by the
    reference, and binary files the candidate changed."""
    allowed = set(ctx["case"]["files"]) | set(ctx["ref"])
    outside = sorted(p for p in ctx["cand"] if p not in allowed)
    binary = sorted(p for p, f in ctx["cand"].items() if f["binary"])
    items = (["outside the declared and reference files: %s" % p for p in outside]
             + ["binary: %s" % p for p in binary])
    basis = ("%d file(s) changed, against %d declared by the task and %d changed "
             "by the reference" % (len(ctx["cand"]), len(ctx["case"]["files"]),
                                   len(ctx["ref"])))
    return _qcase.metric("S1", 0 if items else 1, _kind(criteria, "S1"), basis,
                         items)


# --- S4 size ------------------------------------------------------------------
def _code_lines_added(files):
    return sum(len(f["added"]) for p, f in files.items()
               if _is_code(p) and not f["binary"])


def size(ctx, criteria):
    """S4: non-test, non-document lines the candidate added over the ones the
    reference added; a ratio past the threshold is listed as a flag."""
    kind = _kind(criteria, "S4")
    cand, ref = _code_lines_added(ctx["cand"]), _code_lines_added(ctx["ref"])
    if ref == 0:
        return _qcase.not_applicable(
            "S4", kind, "the reference adds no non-test, non-document line, so "
                        "there is no ratio to take")
    ratio = round(float(cand) / ref, 4)
    limit = criteria["thresholds"]["S4_size_ratio_flag"]
    items = (["ratio %s is past S4_size_ratio_flag %s" % (ratio, limit)]
             if ratio > limit else [])
    basis = ("%d non-test, non-document line(s) added by the candidate over %d "
             "by the reference" % (cand, ref))
    return _qcase.metric("S4", ratio, kind, basis, items)


# --- S6 unrequested surface ---------------------------------------------------
def _call_name(func):
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return None


def _assigned_names(node):
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    names = []
    for target in targets:
        elts = target.elts if isinstance(target, (ast.Tuple, ast.List)) else [target]
        names.extend(e.id for e in elts if isinstance(e, ast.Name))
    return names


def surface_of(source):
    """`{("flag", "--name"), ("constant", "NAME")}` a module's text declares:
    every dashed string handed to an `add_argument` call, and every public
    upper-case name assigned at module level. Raises SyntaxError."""
    tree = ast.parse(source)
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node.func) == "add_argument":
            out.update(("flag", a.value) for a in node.args
                       if isinstance(a, ast.Constant) and isinstance(a.value, str)
                       and a.value.startswith("-"))
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            out.update(("constant", n) for n in _assigned_names(node)
                       if _PUBLIC_CONSTANT.match(n))
    return out


def _base_text(tree, base, path):
    """The file's text at the base, or "" when the base does not hold it."""
    code, out = _qcase.run(["git", "show", "%s:%s" % (base, path)], tree)
    return out if code == 0 else ""


def _added_surface(tree, base, files):
    """`(surface, unreadable)`: what the changed non-test `.py` files of
    `files` declare in `tree` that they did not at the base."""
    surface, unreadable = set(), []
    for path in _live(files):
        if not path.endswith(".py") or _qcase.is_test_path(path):
            continue
        try:
            now = surface_of(_qcase.read_text(os.path.join(tree, path)))
            before = surface_of(_base_text(tree, base, path))
        except SyntaxError as exc:
            unreadable.append("%s does not parse: line %s" % (path, exc.lineno))
            continue
        surface |= now - before
    return surface, unreadable


def _reference_tree(ctx):
    """The fresh tree holding the reference, built on first use: S6 needs the
    reference's files only when the candidate added some surface to compare."""
    if "ref_tree" not in ctx:
        scratch = tempfile.mkdtemp(prefix="quality-ref-")
        patch = os.path.join(scratch, "reference.patch")
        with open(patch, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(ctx["ref_text"])
        ctx["cleanup"].append(scratch)
        ctx["ref_tree"] = _qcase.fresh_tree(ctx["case"], patch, scratch=scratch)
    return ctx["ref_tree"]


def unrequested_surface(ctx, criteria):
    """S6: new `add_argument` options and new public module constants the
    reference does not add, read from the AST of each changed non-test `.py`."""
    kind = _kind(criteria, "S6")
    base = ctx["case"]["base"]
    cand, unreadable = _added_surface(ctx["tree"], base, ctx["cand"])
    if unreadable:
        return _qcase.not_applicable("S6", kind, "; ".join(unreadable))
    if not cand:
        return _qcase.metric("S6", 1, kind, "no add_argument option or public "
                             "module constant added in a changed non-test .py")
    ref_tree, problem = _reference_tree(ctx)
    if problem:
        return _qcase.not_applicable("S6", kind, "the reference tree could not "
                                     "be built: %s" % (problem,))
    ref, unreadable = _added_surface(ref_tree, base, ctx["ref"])
    if unreadable:
        return _qcase.not_applicable("S6", kind, "reference: %s"
                                     % ("; ".join(unreadable),))
    extra = sorted(cand - ref)
    basis = ("%d option(s) and constant(s) added by the candidate, %d by the "
             "reference" % (len(cand), len(ref)))
    return _qcase.metric("S6", 0 if extra else 1, kind, basis,
                         ["%s %s" % pair for pair in extra])


# --- D2 unneeded prose --------------------------------------------------------
def unneeded_prose(ctx, criteria):
    """D2: hunks in `.md` files the reference left untouched, as a count."""
    hits = [(p, f["hunks"]) for p, f in sorted(ctx["cand"].items())
            if _is_doc(p) and p not in ctx["ref"]]
    count = sum(n for _p, n in hits)
    docs = sorted(p for p in ctx["cand"] if _is_doc(p))
    basis = ("%d .md file(s) changed by the candidate, %d of them untouched by "
             "the reference" % (len(docs), len(hits)))
    return _qcase.metric("D2", count, _kind(criteria, "D2"), basis,
                         ["%s: %d hunk(s)" % (p, n) for p, n in hits])


# --- D3 house prose rules -----------------------------------------------------
def prose_rules(ctx, criteria):
    """D3: the tree's own prose lints (`_deps.py --register-citations` and
    `--prose-numbers`) over the changed `.md` and `.py` files."""
    kind = _kind(criteria, "D3")
    tree = ctx["tree"]
    if not os.path.isfile(os.path.join(tree, _DEPS_REL)):
        return _qcase.not_applicable("D3", kind, "the case's repository carries "
                                     "no %s" % (_DEPS_REL.replace(os.sep, "/"),))
    named = [p for p in _live(ctx["cand"]) if p.endswith((".md", ".py"))]
    if not named:
        return _qcase.not_applicable("D3", kind, "the candidate changed no .md or "
                                     ".py file for the prose lints to read")
    items, failed, ran = [], False, []
    for label, flag in _PROSE_LINTS:
        code, out = _run([sys.executable, _DEPS_REL, flag, "--root", tree] + named,
                         tree)
        if code not in (0, 1):
            return _qcase.not_applicable("D3", kind, "%s exited %s: %s"
                                         % (label, code, " | ".join(_lines(out)[-3:])))
        ran.append("%s exit %d" % (label, code))
        failed = failed or code == 1
        items.extend("%s: %s" % (label, ln) for ln in _lines(out))
    basis = ("%s over %d changed .md/.py file(s); comments narrating history "
             "are not read by any lint here" % (", ".join(ran), len(named)))
    return _qcase.metric("D3", 0 if failed else 1, kind, basis, items)


# --- D4 changelog fragment ----------------------------------------------------
def _reference_fragments(files):
    return [p for p in _live(files) if p.startswith(_FRAGMENTS_DIR + "/")]


def changelog_fragment(ctx, criteria):
    """D4: a `changelog.d/<task_id>.<kind>.md` among the changed files, and the
    tree's `tools/release.py changelog-check` accepting it when the tree has
    that tool. A case whose reference adds no fragment asks for none."""
    kind = _kind(criteria, "D4")
    task_id = ctx["case"].get("task_id")
    if not task_id:
        return _qcase.not_applicable("D4", kind, "case.json names no task_id")
    if not _reference_fragments(ctx["ref"]):
        return _qcase.not_applicable("D4", kind, "the reference adds no %s/ "
                                     "fragment, so the case asks for none"
                                     % (_FRAGMENTS_DIR,))
    named = re.compile(r"^%s/%s\.[a-z]+\.md$" % (re.escape(_FRAGMENTS_DIR),
                                                 re.escape(task_id)))
    found = [p for p in _live(ctx["cand"]) if named.match(p)]
    items = ([] if found else ["no %s/%s.<kind>.md among the changed files"
                               % (_FRAGMENTS_DIR, task_id)])
    tree = ctx["tree"]
    if os.path.isfile(os.path.join(tree, _RELEASE_REL)):
        code, out = _run([sys.executable, _RELEASE_REL, "changelog-check"], tree)
        if code not in (0, 1):
            return _qcase.not_applicable("D4", kind, "changelog-check exited %s: %s"
                                         % (code, " | ".join(_lines(out)[-3:])))
        check = "changelog-check exit %d" % (code,)
        if code == 1:
            items.extend("changelog-check: %s" % ln for ln in _lines(out))
    else:
        check = "changelog-check not run: the tree carries no %s" % (
            _RELEASE_REL.replace(os.sep, "/"),)
    basis = "fragment(s) named for %s: %s; %s" % (
        task_id, ", ".join(found) if found else "none", check)
    return _qcase.metric("D4", 0 if items else 1, kind, basis, items)


# --- R1 house lints -----------------------------------------------------------
# Run inside the fresh tree so `_output_lints` is the tree's own copy; the
# changed files are copied under one scratch directory because the lint's
# public entry walks directories, and walking the tree's own would report
# files the candidate never touched.
_HOUSE_STYLE_CHILD = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import _output_lints\n"
    "found = _output_lints.house_style_violations([sys.argv[2]])\n"
    "print(json.dumps(sorted([list(v) for v in found])))\n")


def _last_json(out):
    for line in reversed(out.splitlines()):
        if line.strip():
            return json.loads(line)
    raise ValueError("no output")


def _house_style(tree, named, scratch):
    """`(outcome, detail, items)`: outcome "pass", "fail", "absent" (the tree
    holds no such lint) or "broken"."""
    if not os.path.isfile(os.path.join(tree, _OUTPUT_LINTS_REL)):
        return "absent", "house style: the tree carries no %s" % (
            _OUTPUT_LINTS_REL.replace(os.sep, "/"),), []
    copy = os.path.join(scratch, "house-style")
    for path in named:
        dest = os.path.join(copy, path)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(os.path.join(tree, path), dest)
    code, out = _run([sys.executable, "-c", _HOUSE_STYLE_CHILD,
                      os.path.join(tree, _LINTS_REL), copy], tree)
    try:
        found = _last_json(out) if code == 0 else None
    except ValueError:
        found = None
    if found is None:
        return "broken", "house style exited %s: %s" % (
            code, " | ".join(_lines(out)[-3:])), []
    items = ["house style: %s:%s: %s" % tuple(v) for v in found]
    return ("fail" if found else "pass"), "house style %d finding(s)" % (
        len(found),), items


def _external(tool, argv, tree, named):
    """`(outcome, detail, items)` for an installed tool run over `named`:
    "absent" when it is not on PATH, else "pass" on exit 0 and "fail" on
    anything else, with its output as the items."""
    exe = shutil.which(tool)
    if exe is None:
        return "absent", "%s is not installed" % (tool,), []
    code, out = _run([exe] + argv + named, tree)
    outcome = "pass" if code == 0 else "fail"
    items = [] if code == 0 else ["%s: %s" % (tool, ln) for ln in _lines(out)]
    return outcome, "%s exit %s" % (tool, code), items


def house_lints(ctx, criteria):
    """R1: the tree's house-style lint, `vermin` at the floor version and
    `ruff check` over the changed `.py` files. A failure in any is 0; all
    passing is 1; a machine without `vermin` or `ruff` leaves it not computed
    unless another check already failed. A tree without the house-style lint
    does not hold that rule, and the basis says so."""
    kind = _kind(criteria, "R1")
    tree = ctx["tree"]
    named = [p for p in _live(ctx["cand"]) if p.endswith(".py")]
    if not named:
        return _qcase.not_applicable("R1", kind, "the candidate changed no .py "
                                     "file")
    scratch = tempfile.mkdtemp(prefix="quality-r1-")
    ctx["cleanup"].append(scratch)
    house = _house_style(tree, named, scratch)
    if house[0] == "broken":
        return _qcase.not_applicable("R1", kind, house[1])
    vermin = _external("vermin", ["-t=3.8-", "--no-tips", "--violations"], tree,
                       named)
    ruff = _external("ruff", ["check", "--no-cache"], tree, named)
    results = [house, vermin, ruff]
    items = [i for _o, _d, its in results for i in its]
    basis = "%s over %d changed .py file(s)" % (
        "; ".join(d for _o, d, _i in results), len(named))
    if any(o == "fail" for o, _d, _i in results):
        return _qcase.metric("R1", 0, kind, basis, items)
    if vermin[0] == "absent" or ruff[0] == "absent":
        return _qcase.metric("R1", None, kind, "not computed: %s" % (basis,),
                             items)
    return _qcase.metric("R1", 1, kind, basis, items)


# --- R3 claims block ----------------------------------------------------------
_CLAIMS_CHILD = (
    "import importlib.util, io, json, sys\n"
    "spec = importlib.util.spec_from_file_location('require_claim_block', sys.argv[1])\n"
    "mod = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(mod)\n"
    "with io.open(sys.argv[2], encoding='utf-8') as fh:\n"
    "    messages = json.load(fh)\n"
    "print(json.dumps([mod.block_verdict(m) for m in messages]))\n")


def claims_block(ctx, criteria):
    """R3: commits whose message the tree's claims hook accepts
    (`block_verdict(message)` is None) over the commits the run made."""
    kind = _kind(criteria, "R3")
    cand, tree = ctx["candidate"], ctx["tree"]
    if not cand.get("commits"):
        return _qcase.not_applicable("R3", kind, "candidate.json names no commits")
    hook = os.path.join(tree, _CLAIMS_HOOK_REL)
    if not os.path.isfile(hook):
        return _qcase.not_applicable("R3", kind, "the case's repository carries "
                                     "no %s" % (_CLAIMS_HOOK_REL.replace(os.sep, "/"),))
    commits = json.loads(_qcase.read_text(_qcase.case_path(cand, cand["commits"])))
    if not commits:
        return _qcase.not_applicable("R3", kind, "commits.json lists no commit")
    scratch = tempfile.mkdtemp(prefix="quality-r3-")
    ctx["cleanup"].append(scratch)
    messages = os.path.join(scratch, "messages.json")
    with open(messages, "w", encoding="utf-8") as fh:
        json.dump([c.get("message", "") for c in commits], fh)
    code, out = _run([sys.executable, "-c", _CLAIMS_CHILD, hook, messages], tree)
    try:
        verdicts = _last_json(out) if code == 0 else None
    except ValueError:
        verdicts = None
    if not isinstance(verdicts, list) or len(verdicts) != len(commits):
        return _qcase.not_applicable("R3", kind, "the claims hook exited %s: %s"
                                     % (code, " | ".join(_lines(out)[-3:])))
    refused = ["%s: %s" % (c.get("sha", "?"), v)
               for c, v in zip(commits, verdicts) if v is not None]
    accepted = len(commits) - len(refused)
    basis = "%d of %d commit message(s) accepted by %s" % (
        accepted, len(commits), _CLAIMS_HOOK_REL.replace(os.sep, "/"))
    return _qcase.metric("R3", round(float(accepted) / len(commits), 4), kind,
                         basis, refused)


# --- the module interface -----------------------------------------------------
_SCORERS = (scope, size, unrequested_surface, unneeded_prose, prose_rules,
            changelog_fragment, house_lints, claims_block)


def context(case, candidate, tree):
    """What every criterion here reads: the two parsed diffs, the tree, and a
    list of scratch directories `release` removes."""
    ref_text = _qcase.reference_patch(case)
    return {"case": case, "candidate": candidate, "tree": tree,
            "cand": _qcase.parse_patch(_qcase.candidate_patch(candidate)),
            "ref": _qcase.parse_patch(ref_text), "ref_text": ref_text,
            "cleanup": []}


def release(ctx):
    """Remove every scratch directory a criterion made while reading `ctx`."""
    for path in ctx["cleanup"]:
        # `remove_tree` removes the directory holding the path it is given,
        # read-only git objects included.
        _qcase.remove_tree(os.path.join(path, "tree"))
    del ctx["cleanup"][:]
    ctx.pop("ref_tree", None)


def score(case, candidate, tree, criteria):
    """The metrics this module owns, in `OWNED` order, for a candidate whose
    fresh tree is `tree`."""
    ctx = context(case, candidate, tree)
    try:
        return [fn(ctx, criteria) for fn in _SCORERS]
    finally:
        release(ctx)
