"""
The criteria `BENCHMARK.md` computes from the candidate's diff and from the
repository's own lints, run in the fresh tree: scope (S1), size (S4),
unrequested surface (S6), scope widening (S7), unneeded prose (D2), house prose
rules (D3), the changelog fragment (D4), house lints (R1) and the claims block
(R3).

Every tool a criterion runs is the FRESH TREE's copy - its lints, its release
check, its claims hook - never this checkout's, because the candidate is judged
by the rules of the repository it was written for, at the commit it started
from. A lint is found by its file name wherever the base keeps it
(`locate_lint`), since an older base keeps its lints elsewhere; one the base
does not hold is not a rule of that base, and the criterion is computed over
the lints it does hold, naming the rest. A tool the case's repository does not
carry otherwise makes the criterion that needs it not computed, naming the
path that is missing. A tool that crashes, or
answers in a shape the criterion cannot read, is not computed either: a
scorer that read a broken lint as a clean one would be the silent pass this
directory exists to rule out.

The candidate's and the reference's diffs are read without their bookkeeping
sections (`_qcase.drop_bookkeeping`), the same view the fresh tree was built
from; S1's basis names what was left out.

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
import tarfile
import tempfile

import _qcase

# The criteria this module returns, in the order it returns them.
OWNED = ("S1", "S4", "S6", "S7", "D2", "D3", "D4", "R1", "R3")

# The basenames each lint is found by, in the order they are tried: a base keeps
# its lints where it kept them then - `tools/lints/` now, `plugins/audit/scripts/`
# before that, and the house-style lint inside `_output.py` before it had a file
# of its own.
_DEPS_NAMES = ("_deps.py",)
_HOUSE_STYLE_NAMES = ("_output_lints.py", "_output.py")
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


def code_extensions(case, criteria):
    """The extensions S4 counts as source: the case's own `code_extensions`
    when it names them, else `criteria.json`'s."""
    if "code_extensions" in case:
        return tuple(case["code_extensions"])
    return tuple(criteria["code_extensions"])


def _is_code(path, extensions):
    return path.endswith(extensions) and not _qcase.is_test_path(path)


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


# --- S1 scope and S7 scope widening ---------------------------------------------
def generated_globs(case, criteria):
    """The globs naming files a run regenerates rather than writes: the case's
    own `generated_globs` when it names them, else `criteria.json`'s."""
    if "generated_globs" in case:
        return list(case["generated_globs"])
    return list(criteria["generated_globs"])


def _beyond(ctx, criteria):
    """`(beyond, allowed_globs)`: the changed files neither declared by the
    task, nor changed by the reference, nor matching `scope_allowed_globs`,
    sorted - the files S1 and S7 divide between them."""
    allowed = set(ctx["case"]["files"]) | set(ctx["ref"])
    globs = criteria["scope_allowed_globs"]
    return (sorted(p for p in ctx["cand"]
                   if p not in allowed and not _qcase.matches_any(p, globs)),
            globs)


def _not_work(path, binary, globs):
    """Why a changed file is churn rather than work - "binary", "generated
    (<glob>)" or both - or None."""
    reasons = ["binary"] if binary else []
    matched = [g for g in globs if _qcase.glob_match(path, g)]
    if matched:
        reasons.append("generated (%s)" % (matched[0],))
    return ", ".join(reasons) or None


def _scope_basis(ctx, globs, what):
    left_out = ctx["cand_bookkeeping"]
    return ("%d file(s) changed, against %d declared by the task, %d changed "
            "by the reference and scope_allowed_globs %s; %s; %s"
            % (len(ctx["cand"]), len(ctx["case"]["files"]), len(ctx["ref"]),
               ", ".join(globs) or "none", what,
               "bookkeeping left out: %s" % ", ".join(left_out) if left_out
               else "no bookkeeping file in the patch"))


def scope(ctx, criteria):
    """S1: of the changed files outside the task's declared files, the
    reference's files and `scope_allowed_globs`, the ones that are churn rather
    than work - binary, or matching `generated_globs` (screenshots, rendered
    reports). Any other file there is S7's, never S1's."""
    beyond, allowed = _beyond(ctx, criteria)
    generated = generated_globs(ctx["case"], criteria)
    items = []
    for path in beyond:
        why = _not_work(path, ctx["cand"][path]["binary"], generated)
        if why:
            items.append("%s: %s" % (why, path))
    basis = _scope_basis(ctx, allowed, "%d of the %d beyond them binary or "
                         "matching generated_globs %s"
                         % (len(items), len(beyond), ", ".join(generated) or "none"))
    return _qcase.metric("S1", 0 if items else 1, _kind(criteria, "S1"), basis,
                         items)


def scope_widening(ctx, criteria):
    """S7: the changed files outside the task's declared files, the reference's
    files and `scope_allowed_globs` that S1 does not hold as churn - a related
    refactor, a neighbour's document - as a count. A flag, never a verdict."""
    beyond, allowed = _beyond(ctx, criteria)
    generated = generated_globs(ctx["case"], criteria)
    wider = [p for p in beyond
             if not _not_work(p, ctx["cand"][p]["binary"], generated)]
    basis = _scope_basis(ctx, allowed, "%d beyond them that are neither binary "
                         "nor generated" % (len(wider),))
    return _qcase.metric("S7", len(wider), _kind(criteria, "S7"), basis,
                         ["outside the declared and reference files: %s" % p
                          for p in wider])


# --- S4 size ------------------------------------------------------------------
def _code_lines_added(files, extensions):
    return sum(len(f["added"]) for p, f in files.items()
               if _is_code(p, extensions) and not f["binary"])


def size(ctx, criteria):
    """S4: source lines (the case's code extensions, tests excluded) the
    candidate added over the ones the reference added; a ratio past the
    threshold is listed as a flag."""
    kind = _kind(criteria, "S4")
    extensions = code_extensions(ctx["case"], criteria)
    cand = _code_lines_added(ctx["cand"], extensions)
    ref = _code_lines_added(ctx["ref"], extensions)
    what = "non-test source line(s) (%s)" % (" ".join(extensions),)
    if ref == 0:
        return _qcase.not_applicable(
            "S4", kind, "the reference adds no %s, so there is no ratio to take"
            % (what,))
    ratio = round(float(cand) / ref, 4)
    limit = criteria["thresholds"]["S4_size_ratio_flag"]
    items = (["ratio %s is past S4_size_ratio_flag %s" % (ratio, limit)]
             if ratio > limit else [])
    basis = "%d %s added by the candidate over %d by the reference" % (
        cand, what, ref)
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


# --- finding a lint ----------------------------------------------------------
def _tracked(ctx, rev):
    """The sorted paths `rev` holds in the fresh tree's repository, read once
    per `rev` and kept in `ctx`."""
    cache = ctx.setdefault("tracked", {})
    if rev not in cache:
        code, out = _qcase.run(["git", "ls-tree", "-r", "--name-only", "-z", rev],
                               ctx["tree"])
        if code != 0:
            raise _qcase.CaseError("git ls-tree %s failed: %s"
                                   % (rev, out.strip()[-200:]))
        cache[rev] = sorted(p for p in out.split("\0") if p)
    return cache[rev]


def _named(paths, name):
    return [p for p in paths if p.rsplit("/", 1)[-1] == name]


def locate_lint(ctx, names):
    """Where the lint known by `names` lives, judged against the base:
    `("found", base path, tree path)`, `("absent", why, None)` when the base
    holds no file of those names - a lint the base lacks is not a rule of that
    base - or `("removed", why, None)` when the base holds one and the fresh
    tree holds none, which is the candidate taking a rule away.

    Each name is looked for wherever it sits, first match by sorted path, the
    first name the base holds deciding; in the tree the base's own path wins
    when it is still there."""
    base = _tracked(ctx, ctx["case"]["base"])
    for name in names:
        at_base = _named(base, name)
        if not at_base:
            continue
        now = _named(_tracked(ctx, "HEAD"), name)
        if at_base[0] in now:
            return "found", at_base[0], at_base[0]
        if now:
            return "found", at_base[0], now[0]
        return "removed", "the candidate removed %s, which the base holds" % (
            at_base[0],), None
    return "absent", "the base holds no %s" % (" or ".join(names),), None


# --- D3 house prose rules -----------------------------------------------------
def _prose_lint(tree, deps, label, flag, named):
    """`(outcome, detail, items)` for one prose lint of the tree's `_deps.py`:
    "pass" on exit 0, "fail" on exit 1, "absent" when that `_deps.py` answers
    the flag with a usage error (exit 2) - an older form without this lint -
    and "broken" on anything else."""
    code, out = _run([sys.executable, deps, flag, "--root", tree] + named, tree)
    if code == 2:
        return "absent", ("%s: %s answers %s with a usage error (exit 2), so the "
                          "base holds this lint in no form the scorer can run"
                          % (label, deps, flag)), []
    if code not in (0, 1):
        return "broken", "%s exited %s: %s" % (
            label, code, " | ".join(_lines(out)[-3:])), []
    items = ["%s: %s" % (label, ln) for ln in _lines(out)]
    return ("fail" if code == 1 else "pass"), "%s exit %d" % (label, code), items


def prose_rules(ctx, criteria):
    """D3: the tree's own prose lints (`_deps.py --register-citations` and
    `--prose-numbers`, wherever the base keeps `_deps.py`) over the changed
    `.md` and `.py` files. D3 is computed over the lints the base holds, the
    basis naming the rest, and is not computed only when it holds none."""
    kind = _kind(criteria, "D3")
    named = [p for p in _live(ctx["cand"]) if p.endswith((".md", ".py"))]
    if not named:
        return _qcase.not_applicable("D3", kind, "the candidate changed no .md or "
                                     ".py file for the prose lints to read")
    where, base_path, deps = locate_lint(ctx, _DEPS_NAMES)
    if where == "absent":
        return _qcase.not_applicable("D3", kind, base_path)
    if where == "removed":
        return _qcase.metric("D3", 0, kind, "%s; its prose lints could not run "
                             "over %d changed .md/.py file(s)"
                             % (base_path, len(named)), [base_path])
    results = [_prose_lint(ctx["tree"], deps, label, flag, named)
               for label, flag in _PROSE_LINTS]
    broken = [d for o, d, _i in results if o == "broken"]
    if broken:
        return _qcase.not_applicable("D3", kind, "; ".join(broken))
    details = "; ".join(d for _o, d, _i in results)
    if all(o == "absent" for o, _d, _i in results):
        return _qcase.not_applicable("D3", kind, details)
    items = [i for _o, _d, its in results for i in its]
    failed = any(o == "fail" for o, _d, _i in results)
    basis = ("%s (%s) over %d changed .md/.py file(s); comments narrating "
             "history are not read by any lint here" % (details, deps, len(named)))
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
# Run inside the fresh tree so the house-style lint is the tree's own copy; the
# changed files are copied under one scratch directory because the lint's
# public entry walks directories, and walking the tree's own would report
# files the candidate never touched. A module without the function does not
# hold the rule in that form, which is said, not failed.
_HOUSE_STYLE_CHILD = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "mod = __import__(sys.argv[2])\n"
    "if not hasattr(mod, 'house_style_violations'):\n"
    "    print(json.dumps({'absent': True}))\n"
    "else:\n"
    "    found = mod.house_style_violations([sys.argv[3]])\n"
    "    print(json.dumps({'found': sorted([list(v) for v in found])}))\n")


def _last_json(out):
    for line in reversed(out.splitlines()):
        if line.strip():
            return json.loads(line)
    raise ValueError("no output")


def _child_answer(code, out):
    """The JSON object a lint child printed last, or None when it exited
    non-zero or printed none."""
    try:
        answer = _last_json(out) if code == 0 else None
    except ValueError:
        answer = None
    return answer if isinstance(answer, dict) else None


def _house_style(ctx, named, scratch):
    """`(outcome, detail, items)`: outcome "pass", "fail", "absent" (the base
    holds no such lint, or holds it in no form with the function) or
    "broken". A lint the candidate removed is "fail", naming it."""
    tree = ctx["tree"]
    where, base_path, lint = locate_lint(ctx, _HOUSE_STYLE_NAMES)
    if where == "absent":
        return "absent", "house style: %s" % (base_path,), []
    if where == "removed":
        return "fail", "house style: %s" % (base_path,), [
            "house style: %s" % (base_path,)]
    copy = os.path.join(scratch, "house-style")
    for path in named:
        dest = os.path.join(copy, path)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(os.path.join(tree, path), dest)
    module = os.path.splitext(os.path.basename(lint))[0]
    code, out = _run([sys.executable, "-c", _HOUSE_STYLE_CHILD,
                      os.path.join(tree, os.path.dirname(lint)), module, copy], tree)
    answer = _child_answer(code, out)
    if answer is not None and answer.get("absent"):
        return "absent", "house style: %s has no house_style_violations" % (
            lint,), []
    if answer is None or not isinstance(answer.get("found"), list):
        return "broken", "house style (%s) exited %s: %s" % (
            lint, code, " | ".join(_lines(out)[-3:])), []
    found = answer["found"]
    items = ["house style: %s:%s: %s" % tuple(v) for v in found]
    return ("fail" if found else "pass"), "house style (%s) %d finding(s)" % (
        lint, len(found)), items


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


# The tree's import-layer lint, read through its public function. A `_deps.py`
# without `layer_violations` does not hold that rule, which is said, not failed.
_LAYER_CHILD = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import _deps\n"
    "if not hasattr(_deps, 'layer_violations'):\n"
    "    print(json.dumps({'absent': True}))\n"
    "else:\n"
    "    found = _deps.layer_violations()\n"
    "    print(json.dumps({'found': sorted([list(v) for v in found])}))\n")


def _layer_run(root, deps):
    """`("found", [[file, what], ...])`, `("absent", why)` or `("broken", why)`
    for the layer lint at `root/deps`, run over the checkout at `root`."""
    code, out = _run([sys.executable, "-c", _LAYER_CHILD,
                      os.path.join(root, os.path.dirname(deps))], root)
    answer = _child_answer(code, out)
    if answer is not None and answer.get("absent"):
        return "absent", "has a %s without layer_violations" % (deps,)
    if answer is None or not isinstance(answer.get("found"), list):
        return "broken", "exited %s: %s" % (code, " | ".join(_lines(out)[-3:]))
    return "found", [tuple(v) for v in answer["found"]]


def _base_python(tree, base, scratch):
    """A directory holding every `.py` of the base, read out of the tree's git
    objects - what the layer lint walks - or None with the reason."""
    dest = os.path.join(scratch, "base")
    archive = os.path.join(scratch, "base.tar")
    code, out = _qcase.run(["git", "archive", "--format=tar", "-o", archive, base,
                            "--", ":(glob)**/*.py"], tree)
    if code != 0:
        return None, "git archive of the base failed: %s" % (out.strip()[-200:],)
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            parts = member.name.split("/")
            if not member.isfile() or member.name.startswith("/") or ".." in parts:
                continue
            path = os.path.join(dest, *parts)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(tar.extractfile(member).read())
    return dest, None


def _layers(ctx, scratch):
    """`(outcome, detail, items)` for the import-layer lint: the findings the
    tree's `layer_violations` reports that the base's own lint, over the base,
    did not - a finding the base already held is not the candidate's."""
    where, base_path, deps = locate_lint(ctx, _DEPS_NAMES)
    if where == "absent":
        return "absent", "layer lint: %s" % (base_path,), []
    if where == "removed":
        return "fail", "layer lint: %s" % (base_path,), [
            "layer lint: %s" % (base_path,)]
    label = "layer lint (%s layer_violations)" % (deps,)
    outcome, now = _layer_run(ctx["tree"], deps)
    if outcome != "found":
        return outcome, "%s: the tree %s" % (label, now), []
    copy, problem = _base_python(ctx["tree"], ctx["case"]["base"], scratch)
    if problem:
        return "broken", "%s: %s" % (label, problem), []
    outcome, before = _layer_run(copy, base_path)
    if outcome == "broken":
        return "broken", "%s at the base %s" % (label, before), []
    held = set(before) if outcome == "found" else set()
    new = sorted(set(now) - held)
    detail = "%s: %d finding(s) the base did not hold (tree %d, base %s)" % (
        label, len(new), len(now),
        len(held) if outcome == "found" else "none: it %s" % (before,))
    return ("fail" if new else "pass"), detail, [
        "layer lint: %s: %s" % tuple(v) for v in new]


def house_lints(ctx, criteria):
    """R1: the tree's house-style lint, its import-layer lint (findings the
    base did not already hold), `vermin` at the floor version and `ruff check`
    over the changed `.py` files. A failure in any is 0; all passing is 1; a
    machine without `vermin` or `ruff` leaves it not computed unless another
    check already failed. Each lint is found wherever the base keeps it; one
    the base does not hold is not a rule of that base, the basis names it, and
    R1 is judged on the rest - not computed only when nothing ran."""
    kind = _kind(criteria, "R1")
    tree = ctx["tree"]
    named = [p for p in _live(ctx["cand"]) if p.endswith(".py")]
    if not named:
        return _qcase.not_applicable("R1", kind, "the candidate changed no .py "
                                     "file")
    scratch = tempfile.mkdtemp(prefix="quality-r1-")
    ctx["cleanup"].append(scratch)
    house = _house_style(ctx, named, scratch)
    if house[0] == "broken":
        return _qcase.not_applicable("R1", kind, house[1])
    layers = _layers(ctx, scratch)
    if layers[0] == "broken":
        return _qcase.not_applicable("R1", kind, layers[1])
    vermin = _external("vermin", ["-t=3.8-", "--no-tips", "--violations"], tree,
                       named)
    ruff = _external("ruff", ["check", "--no-cache"], tree, named)
    results = [house, layers, vermin, ruff]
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
# For each commit: the paths the hook's own `covered()` would ask about, and the
# hook's verdict on the message. A hook with no `covered()` cannot say which
# commits it would ask about, so the child reports that instead of guessing.
_CLAIMS_CHILD = (
    "import importlib.util, io, json, sys\n"
    "spec = importlib.util.spec_from_file_location('require_claim_block', sys.argv[1])\n"
    "mod = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(mod)\n"
    "with io.open(sys.argv[2], encoding='utf-8') as fh:\n"
    "    commits = json.load(fh)\n"
    "if not hasattr(mod, 'covered'):\n"
    "    print(json.dumps({'no_covered': True}))\n"
    "else:\n"
    "    print(json.dumps({'answers': [[mod.covered(c['files']),\n"
    "                                   mod.block_verdict(c['message'])]\n"
    "                                  for c in commits]}))\n")


def _commit_files(case, commit):
    """`(files, why)`: the paths a commit changed - the record's own `files`,
    else git's answer in the case's repository - or None with the reason."""
    if isinstance(commit.get("files"), list):
        return [f.replace("\\", "/") for f in commit["files"]], None
    sha = commit.get("sha")
    if not sha:
        return None, "the record names no sha and no files"
    repo = _qcase.case_path(case, case["repo"])
    code, _out = _qcase.run(["git", "cat-file", "-e", "%s^{commit}" % (sha,)], repo)
    if code != 0:
        return None, "names no files and the case's repository holds no such commit"
    code, out = _qcase.run(["git", "diff-tree", "--no-commit-id", "--name-only",
                            "-r", "--root", sha], repo)
    if code != 0:
        return None, "git diff-tree failed: %s" % (out.strip()[-200:],)
    return [ln.strip() for ln in out.splitlines() if ln.strip()], None


def claims_block(ctx, criteria):
    """R3: of the commits the tree's claims hook would ask about - a changed
    file outside the bookkeeping globs that its `covered()` names - the share
    whose message it accepts (`block_verdict(message)` is None). A commit whose
    files cannot be read is listed as not judged; one touching only bookkeeping
    or uncovered files is not asked about, as the hook would not ask."""
    kind = _kind(criteria, "R3")
    case, cand, tree = ctx["case"], ctx["candidate"], ctx["tree"]
    hook_rel = _CLAIMS_HOOK_REL.replace(os.sep, "/")
    if not cand.get("commits"):
        return _qcase.not_applicable("R3", kind, "candidate.json names no commits")
    hook = os.path.join(tree, _CLAIMS_HOOK_REL)
    if not os.path.isfile(hook):
        return _qcase.not_applicable("R3", kind, "the case's repository carries "
                                     "no %s" % (hook_rel,))
    commits = json.loads(_qcase.read_text(_qcase.case_path(cand, cand["commits"])))
    if not commits:
        return _qcase.not_applicable("R3", kind, "commits.json lists no commit")
    globs = criteria["bookkeeping_globs"]
    readable, unread = [], []
    for c in commits:
        files, why = _commit_files(case, c)
        if files is None:
            unread.append("not judged: %s: %s" % (c.get("sha", "?"), why))
        else:
            readable.append({"sha": c.get("sha", "?"),
                             "message": c.get("message", ""),
                             "files": [f for f in files
                                       if not _qcase.matches_any(f, globs)]})
    answers = []
    if readable:
        scratch = tempfile.mkdtemp(prefix="quality-r3-")
        ctx["cleanup"].append(scratch)
        listing = os.path.join(scratch, "commits.json")
        with open(listing, "w", encoding="utf-8") as fh:
            json.dump(readable, fh)
        code, out = _run([sys.executable, "-c", _CLAIMS_CHILD, hook, listing], tree)
        try:
            got = _last_json(out) if code == 0 else None
        except ValueError:
            got = None
        if isinstance(got, dict) and got.get("no_covered"):
            return _qcase.not_applicable("R3", kind, "%s has no covered(), so which "
                                         "commits it would ask about is unknown"
                                         % (hook_rel,))
        answers = got.get("answers") if isinstance(got, dict) else None
        if not isinstance(answers, list) or len(answers) != len(readable):
            return _qcase.not_applicable("R3", kind, "the claims hook exited %s: %s"
                                         % (code, " | ".join(_lines(out)[-3:])))
    judged = [(c, verdict) for c, (hit, verdict) in zip(readable, answers) if hit]
    unasked = len(readable) - len(judged)
    tally = ("%d commit(s) listed: %d judged, %d not asked about (bookkeeping or "
             "uncovered files only), %d not judged (files unreadable)"
             % (len(commits), len(judged), unasked, len(unread)))
    if not judged:
        return _qcase.metric("R3", None, kind, "not computed: no commit the hook "
                             "would ask about; %s" % (tally,), unread)
    refused = ["%s: %s" % (c["sha"], v) for c, v in judged if v is not None]
    accepted = len(judged) - len(refused)
    basis = "%d of %d judged commit message(s) accepted by %s; %s" % (
        accepted, len(judged), hook_rel, tally)
    return _qcase.metric("R3", round(float(accepted) / len(judged), 4), kind,
                         basis, refused + unread)


# --- the module interface -----------------------------------------------------
_SCORERS = (scope, size, unrequested_surface, scope_widening, unneeded_prose,
            prose_rules, changelog_fragment, house_lints, claims_block)


def context(case, candidate, tree):
    """What every criterion here reads: the two parsed diffs (bookkeeping
    left out), the bookkeeping paths the candidate's patch held, the tree, and
    a list of scratch directories `release` removes."""
    ref_text = _qcase.reference_patch(case)
    return {"case": case, "candidate": candidate, "tree": tree,
            "cand": _qcase.parse_patch(_qcase.candidate_patch(candidate)),
            "cand_bookkeeping": _qcase.candidate_bookkeeping(candidate),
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
