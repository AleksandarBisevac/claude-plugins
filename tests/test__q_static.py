#!/usr/bin/env python3
"""
The cases for `tools/quality/_q_static.py` - the criteria read from the diff
and from the case repository's own lints.

EVERY CRITERION HAS A CANDIDATE THAT PASSES IT AND ONE THAT FAILS IT, over one
synthetic repository built in a scratch directory: a base commit, a reference
fix on top of it, and candidate patches taken as `git diff` against the base.
A criterion no candidate fails is a criterion nobody has shown can fail, which
is the rule `BENCHMARK.md` holds the case set to.

THE REPOSITORY CARRIES STUB COPIES OF THE TOOLS THE CRITERIA RUN - a house-style
lint, a prose lint command with an import-layer lint beside it, a changelog check
and a claims hook - each answering on a marker word the candidates plant. Each stub's answer carries the words
`[fresh tree]`, so a case reading them proves the criterion ran the TREE's copy
and not this checkout's. `vermin` and `ruff` are stubbed the same way on a PATH
directory the suite owns, because whether the host has them installed is not
something a case may depend on. One block (`rt`) runs the REAL tools of this
checkout over a clone of it, so the argument shapes the stubs accept are also
the ones the real tools accept.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import contextlib
import json
import os
import shutil
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402

sys.path.insert(0, os.path.join(_harness.TOOLS_DIR, "quality"))
import _qcase                                      # noqa: E402
import _q_static as M                              # noqa: E402

CRITERIA = _qcase.load_criteria()

# --- the stub tools the synthetic repository carries ---------------------------
_STUB_OUTPUT_LINTS = '''import ast
import os


def house_style_violations(dirs):
    out = []
    for d in dirs:
        for root, _subdirs, files in os.walk(d):
            for name in sorted(files):
                if not name.endswith(".py"):
                    continue
                path = os.path.join(root, name)
                rel = os.path.relpath(path, d).replace(os.sep, "/")
                with open(path) as fh:
                    tree = ast.parse(fh.read())
                for node in ast.walk(tree):
                    if type(node).__name__ == "NamedExpr":
                        out.append((rel, node.lineno, "walrus [fresh tree]"))
    return out
'''

_STUB_DEPS = '''import os
import sys


def _root():
    """The checkout this file sits in: the nearest directory above it holding
    src/, wherever the base keeps its lints."""
    here = os.path.dirname(os.path.abspath(__file__))
    while not os.path.isdir(os.path.join(here, "src")):
        parent = os.path.dirname(here)
        if parent == here:
            raise SystemExit("no src/ above %s" % (__file__,))
        here = parent
    return here


HERE = _root()


def layer_violations():
    """Every .py outside tools/ carrying the layer marker, relative to the
    checkout this file sits in."""
    out = []
    for root, dirs, files in os.walk(HERE):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "tools"))
        for name in sorted(files):
            path = os.path.join(root, name)
            if name.endswith(".py"):
                with open(path) as fh:
                    if "LAYER" + "-MARK" in fh.read():
                        rel = os.path.relpath(path, HERE).replace(os.sep, "/")
                        out.append((rel, "layer mark [fresh tree]"))
    return out


def main():
    args = sys.argv[1:]
    flag = args.pop(0)
    root = "."
    if "--root" in args:
        at = args.index("--root")
        root = args[at + 1]
        del args[at:at + 2]
    tokens = {"--register-citations": "CITE-MARK",
              "--prose-numbers": "NUMBER-MARK"}
    if flag not in tokens:
        sys.stderr.write("usage: _deps.py %s [--root DIR] [PATH ...]\\n"
                         % " | ".join(sorted(tokens)))
        sys.exit(2)
    token = tokens[flag]
    hits = []
    for rel in args:
        with open(os.path.join(root, rel)) as fh:
            text = fh.read()
        if "CRASH-MARK" in text:
            sys.exit(3)
        for n, line in enumerate(text.splitlines(), 1):
            if token in line:
                hits.append("%s:%d: %s [fresh tree]" % (rel, n, token))
    for h in hits:
        print(h)
    sys.exit(1 if hits else 0)


if __name__ == "__main__":
    main()
'''

_STUB_RELEASE = '''import os
import sys

assert sys.argv[1:] == ["changelog-check"], sys.argv
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
folder = os.path.join(root, "changelog.d")
bad = []
for name in sorted(os.listdir(folder)):
    if name.startswith("."):
        continue
    with open(os.path.join(folder, name)) as fh:
        if not fh.read().strip():
            bad.append("changelog.d/%s is empty [fresh tree]" % name)
for b in bad:
    print(b)
sys.exit(1 if bad else 0)
'''

_STUB_CLAIMS = '''def covered(paths):
    return [p for p in paths if p.endswith((".py", ".md"))]


def block_verdict(message):
    if "claims:" in (message or ""):
        return None
    return "no claims block [fresh tree]"
'''

# `vermin` and `ruff`: exit 1 naming each file that carries the tool's marker.
_STUB_TOOL = '''import sys

tool, marker = sys.argv[1], sys.argv[2]
files = [a for a in sys.argv[3:] if not a.startswith("-") and a != "check"]
bad = []
for path in files:
    with open(path) as fh:
        if marker in fh.read():
            bad.append("%s: %s" % (path, marker))
for b in bad:
    print(b)
sys.exit(1 if bad else 0)
'''

_TOOL_BASE = '''import argparse

LIMIT = 3


def build():
    parser = argparse.ArgumentParser()
    parser.add_argument("--x")
    return parser
'''

_TOOL_REF = '''import argparse

LIMIT = 3
MAX_Y = 9


def build():
    parser = argparse.ArgumentParser()
    parser.add_argument("--x")
    parser.add_argument("--y", type=int)
    return parser
'''

_TEST_BASE = "def test_x():\n    assert True\n"
_TEST_REF = _TEST_BASE + "\n\ndef test_y():\n    assert True\n"
_README = "".join("readme line %d\n" % i for i in range(1, 31))
_GUIDE = "# Guide\n\nUse --x.\n"
_GUIDE_REF = "# Guide\n\nUse --x or --y.\n"

_BASE_FILES = {
    "src/tool.py": _TOOL_BASE,
    "src/other.py": "VALUE = 1\n",
    # A layer finding the base already holds: it is nobody's candidate's.
    "src/legacy.py": "# LAYER-MARK held since the base\n",
    "tests/test_tool.py": _TEST_BASE,
    "README.md": _README,
    "docs/guide.md": _GUIDE,
    "changelog.d/.keep": "",
    "tools/lints/_output_lints.py": _STUB_OUTPUT_LINTS,
    "tools/lints/_deps.py": _STUB_DEPS,
    "tools/release.py": _STUB_RELEASE,
    ".claude/hooks/require-claim-block.py": _STUB_CLAIMS,
}

# An older layout of the same repository: the lints kept under
# plugins/audit/scripts/, the house-style lint inside `_output.py`, and a
# `_deps.py` without the prose-numbers lint, which answers that flag with a
# usage error the way an older `_deps.py` does.
# Each path is assembled, because a whole literal naming a file under the
# plugin's scripts reads, to the tools reference lint, as a reference to a
# script that is not there.
_OLD_DIR = "/".join(("plugins", "audit", "scripts"))
_OLD_OUTPUT = "%s/%s" % (_OLD_DIR, "_output" + ".py")
_OLD_DEPS = "%s/%s" % (_OLD_DIR, "_deps" + ".py")
_OLD_LAYOUT = {
    "tools/lints/_output_lints.py": None,
    "tools/lints/_deps.py": None,
    _OLD_OUTPUT: _STUB_OUTPUT_LINTS,
    _OLD_DEPS: _STUB_DEPS.replace(
        '"--prose-numbers": "NUMBER-MARK"', ""),
}
# A layout holding neither lint anywhere.
_NO_LINTS = {"tools/lints/_output_lints.py": None, "tools/lints/_deps.py": None}

_REF_EDITS = {
    "src/tool.py": _TOOL_REF,
    "tests/test_tool.py": _TEST_REF,
    "docs/guide.md": _GUIDE_REF,
    "changelog.d/T-1.fixed.md": "- y is read\n",
}


def _with(extra=None):
    """The reference's edits with `extra` laid over them: most candidates are
    the reference plus the one thing their criterion is about."""
    edits = dict(_REF_EDITS)
    edits.update(extra or {})
    return edits


def _tool_plus(lines):
    return _TOOL_REF + "".join(lines)


# Each candidate's edits over the base: a path mapped to its text, to bytes for a
# binary file, or to None for a deletion.
CANDIDATES = {
    "good": _with(),
    "scope": _with({"src/other.py": "VALUE = 2\n",
                    "img.png": b"\x89PNG\r\n\x1a\n\x00\x00\x01binary"}),
    "big": _with({"src/tool.py": _tool_plus(
        ["\n\ndef extra_%d():\n    return %d\n" % (i, i) for i in range(4)])}),
    "surface": _with({"src/tool.py": _TOOL_REF.replace(
        "MAX_Y = 9\n", "MAX_Y = 9\nNEW_KNOB = 1\n").replace(
        "    return parser", "    parser.add_argument(\"--z\", \"-z\")\n    return parser")}),
    "surface_quiet": _with({"src/tool.py": _TOOL_REF.replace(
        "MAX_Y = 9\n", "MAX_Y = 9\n_PRIVATE = 1\nhelper = 2\n").replace(
        "    return parser", "    parser.add_argument(\"name\")\n    return parser")}),
    "broken": _with({"src/tool.py": _TOOL_REF + "\ndef oops(:\n"}),
    "prose": _with({"README.md": _README.replace("readme line 1\n", "readme one\n")
                    .replace("readme line 30\n", "readme thirty\n")}),
    "cite": _with({"docs/guide.md": _GUIDE_REF + "See CITE-MARK.\n"}),
    "numbers": _with({"src/tool.py": _TOOL_REF + "# NUMBER-MARK\n"}),
    "crash": _with({"docs/guide.md": _GUIDE_REF + "CRASH-MARK\n"}),
    "nofrag": dict((k, v) for k, v in _REF_EDITS.items()
                   if not k.startswith("changelog.d/")),
    "wrongfrag": dict([(k, v) for k, v in _REF_EDITS.items()
                       if not k.startswith("changelog.d/")]
                      + [("changelog.d/T-2.fixed.md", "- y is read\n")]),
    "emptyfrag": _with({"changelog.d/T-1.fixed.md": ""}),
    "walrus": _with({"src/tool.py": _TOOL_REF + "\nif (n := 1):\n    pass\n"}),
    "vermin_bad": _with({"src/tool.py": _TOOL_REF + "# VERMIN-MARK\n"}),
    "ruff_bad": _with({"src/tool.py": _TOOL_REF + "# RUFF-MARK\n"}),
    "layer_bad": _with({"src/tool.py": _TOOL_REF + "# LAYER-MARK\n"}),
    "no_deps": _with({"tools/lints/_deps.py": None}),
    "fragment_extra": _with({"changelog.d/T-1.added.md": "- also z\n"}),
    "fragment_nested": _with({"changelog.d/sub/T-1.added.md": "- also z\n"}),
    "bookkeeping": _with({"docs/audit/phases/P1.json": "{}\n",
                          "docs/audit/journal/2026-12.x.jsonl": "{}\n",
                          ".claude/state/session.json": "{}\n"}),
    "data_files": _with({"src/table.json": "".join(
        "%d\n" % i for i in range(12)), "src/rows.jsonl": "{}\n{}\n{}\n",
        "src/NOTES.md": "a\nb\nc\n"}),
    "docs_only": {"docs/guide.md": _GUIDE_REF},
    # A related refactor and a neighbour's document: wider than the task, but
    # work, so S7's and not S1's.
    "widen": _with({"src/other.py": "VALUE = 2\n",
                    "docs/neighbour.md": "# Neighbour\n\nUpdated.\n"}),
    # Regenerated output: a rendered report and a screenshot record, both text.
    "rendered": _with({"examples/shop/shop-audit.html": "<html></html>\n",
                       "docs/screenshots/captured-at.json": "{}\n"}),
}

_CLAIMED = "fix: y\n\nclaims:\n1 a\n2 b\n3 c\n4 d\n5 e\n6 f\n7 g\n"


# --- building the repository --------------------------------------------------
def _write(root, edits):
    for rel, content in sorted(edits.items()):
        path = os.path.join(root, rel)
        if content is None:
            os.remove(path)
            continue
        parent = os.path.dirname(path)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent)
        if isinstance(content, bytes):
            with open(path, "wb") as fh:
                fh.write(content)
        else:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)


def _commit(repo, message):
    _harness.git(repo, "add", "-A")
    _harness.git(repo, "commit", "-q", "--no-verify", "-m", message)
    return _harness.git(repo, "rev-parse", "HEAD").strip()


def _diff_against(repo, base, edits):
    """The patch `edits` make over `base`, taken the way a run's patch is."""
    _harness.git(repo, "checkout", "-q", "--detach", base)
    _write(repo, edits)
    _harness.git(repo, "add", "-A")
    text = _harness.git(repo, "diff", "--cached", "--binary", base)
    _harness.git(repo, "reset", "-q", "--hard", base)
    _harness.git(repo, "clean", "-fdq")
    return text


def _write_json(path, record):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(record, fh, indent=2, sort_keys=True)


def build_fixture(root):
    """`{"case": dir, "case_patchref": dir, "case_notask": dir,
    "candidates": {name: dir}}` under `root`."""
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    _harness.git(repo, "config", "user.name", "fixture")
    _harness.git(repo, "config", "user.email", "fixture@invalid")
    _harness.git(repo, "config", "core.autocrlf", "false")
    _write(repo, _BASE_FILES)
    base = _commit(repo, "base")
    ref_patch = _diff_against(repo, base, _REF_EDITS)
    _harness.git(repo, "checkout", "-q", "--detach", base)
    _write(repo, _REF_EDITS)
    ref = _commit(repo, "reference")
    layouts = {}
    for name, layout in (("old", _OLD_LAYOUT), ("none", _NO_LINTS)):
        _harness.git(repo, "checkout", "-q", "--detach", base)
        _write(repo, layout)
        other_base = _commit(repo, "base, %s lint layout" % (name,))
        _write(repo, _REF_EDITS)
        layouts[name] = (other_base, _commit(repo, "reference, %s lint layout"
                                             % (name,)))
    _harness.git(repo, "checkout", "-q", "--detach", base)

    out = {"candidates": {}}
    shape = {"repo": repo, "base": base, "task": "task.md",
             "files": ["src/tool.py", "tests/test_tool.py"]}
    for name, extra in (("case", {"id": "c1", "task_id": "T-1",
                                  "reference": {"commit": ref}}),
                        ("case_patchref", {"id": "c1", "task_id": "T-1",
                                           "reference": {"patch": "reference.patch"}}),
                        ("case_notask", {"id": "c1",
                                         "reference": {"commit": ref}}),
                        ("case_old", {"id": "c1", "task_id": "T-1",
                                      "base": layouts["old"][0],
                                      "reference": {"commit": layouts["old"][1]}}),
                        ("case_none", {"id": "c1", "task_id": "T-1",
                                       "base": layouts["none"][0],
                                       "reference": {"commit": layouts["none"][1]}})):
        d = os.path.join(root, name)
        os.makedirs(d)
        record = dict(shape)
        record.update(extra)
        _write_json(os.path.join(d, "case.json"), record)
        with open(os.path.join(d, "task.md"), "w") as fh:
            fh.write("read --y\n")
        with open(os.path.join(d, "reference.patch"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(ref_patch)
        out[name] = d
    for name, edits in sorted(CANDIDATES.items()):
        d = os.path.join(root, "cand-" + name)
        os.makedirs(d)
        with open(os.path.join(d, "candidate.patch"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(_diff_against(repo, base, edits))
        _write_json(os.path.join(d, "candidate.json"),
                    {"case": "c1", "arm": "bare", "draw": 1,
                     "patch": "candidate.patch", "commits": "commits.json"})
        _write_json(os.path.join(d, "commits.json"), _commits(_CLAIMED, _CLAIMED))
        out["candidates"][name] = d
    out["ref_sha"] = ref
    return out


def _commits(first, second):
    """Two commits of a run, each naming the covered source file it changed."""
    return [{"sha": "aaa1", "message": first, "files": ["src/tool.py"]},
            {"sha": "bbb2", "message": second, "files": ["src/tool.py"]}]


def tool_dir(root):
    """A PATH directory holding stub `vermin` and `ruff`."""
    bindir = os.path.join(root, "bin")
    os.makedirs(bindir)
    stub = os.path.join(root, "tool_stub.py")
    with open(stub, "w", encoding="utf-8") as fh:
        fh.write(_STUB_TOOL)
    for tool, marker in (("vermin", "VERMIN-MARK"), ("ruff", "RUFF-MARK")):
        if os.name == "nt":
            with open(os.path.join(bindir, tool + ".cmd"), "w") as fh:
                fh.write('@"%s" "%s" %s %s %%*\r\n' % (sys.executable, stub, tool,
                                                      marker))
        else:
            path = os.path.join(bindir, tool)
            with open(path, "w") as fh:
                fh.write('#!/bin/sh\nexec "%s" "%s" %s %s "$@"\n'
                         % (sys.executable, stub, tool, marker))
            os.chmod(path, 0o755)
    return bindir


@contextlib.contextmanager
def path_is(value):
    held = os.environ.get("PATH")
    os.environ["PATH"] = value
    try:
        yield
    finally:
        if held is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = held


@contextlib.contextmanager
def scored(case_dir, cand_dir):
    """`ctx` over a fresh tree holding the candidate, both removed after."""
    case = _qcase.load_case(case_dir)
    cand = _qcase.load_candidate(cand_dir)
    tree, problem = _qcase.fresh_tree(case, _qcase.case_path(cand, cand["patch"]))
    if problem:
        _qcase.remove_tree(tree)
        raise RuntimeError("fixture tree did not build: %s" % (problem,))
    ctx = M.context(case, cand, tree)
    try:
        yield ctx
    finally:
        M.release(ctx)
        _qcase.remove_tree(tree)


def _one(fx, name, fn, case="case"):
    with scored(fx[case], fx["candidates"][name]) as ctx:
        return fn(ctx, CRITERIA)


# --- cases --------------------------------------------------------------------
def _scope_size_cases(check, fx):
    good = _one(fx, "good", M.scope)
    check("s1a the reference's own files are in scope: S1 is 1 with no item",
          good["value"] == 1 and good["items"] == [], good)
    bad = _one(fx, "scope", M.scope)
    check("s1b a binary image beyond the declared and reference files fails "
          "S1, named with both reasons; the source file beside it does not",
          bad["value"] == 0 and bad["items"] == [
              "binary, generated (**/*.png): img.png"], bad)

    good = _one(fx, "good", M.size)
    check("s4a the reference's own size is ratio 1.0 with no flag",
          good["value"] == 1.0 and good["items"] == [], good)
    big = _one(fx, "big", M.size)
    check("s4b four extra functions push the ratio past the criteria.json flag "
          "and the item names the threshold",
          big["value"] > CRITERIA["thresholds"]["S4_size_ratio_flag"]
          and len(big["items"]) == 1 and "S4_size_ratio_flag" in big["items"][0],
          big)
    extra = _one(fx, "fragment_extra", M.scope_widening)
    nested = _one(fx, "fragment_nested", M.scope_widening)
    check("s1c a changelog fragment the reference did not write is in scope "
          "through scope_allowed_globs; one in a subdirectory is not, and "
          "widens the scope (S7) without being churn (S1)",
          extra["value"] == 0 and nested["value"] == 1 and nested["items"] == [
              "outside the declared and reference files: "
              "changelog.d/sub/T-1.added.md"]
          and _one(fx, "fragment_nested", M.scope)["value"] == 1,
          (extra, nested))
    kept = _one(fx, "bookkeeping", M.scope)
    check("s1d plan, journal and .claude/ files are bookkeeping: left out of "
          "the diff before S1 reads it, and named in its basis",
          kept["value"] == 1 and kept["items"] == [] and kept["basis"].endswith(
              "bookkeeping left out: .claude/state/session.json, "
              "docs/audit/journal/2026-12.x.jsonl, docs/audit/phases/P1.json"),
          kept)
    data = _one(fx, "data_files", M.size)
    check("s4d .json, .jsonl and .md lines are data, not code: S4 stays at the "
          "reference's ratio", data["value"] == 1.0, data)
    narrowed = dict(_qcase.load_case(fx["case"]), code_extensions=[".js"])
    check("s4e a case naming its own code_extensions replaces the criteria.json "
          "default", M.code_extensions(narrowed, CRITERIA) == (".js",)
          and M.code_extensions(_qcase.load_case(fx["case"]), CRITERIA)
          == tuple(CRITERIA["code_extensions"]))
    only_docs = _one(fx, "docs_only", M.size)
    check("s4c test lines and .md lines are not code: the docs-only candidate "
          "adds no code line, so its ratio is exactly 0.0",
          only_docs["value"] == 0.0, only_docs)


def _widening_cases(check, fx):
    widen = _one(fx, "widen", M.scope)
    wide = _one(fx, "widen", M.scope_widening)
    check("s1e a related refactor and a neighbour's document beyond the "
          "declared and reference files are work: S1 stays 1, and S7 counts "
          "both, named", widen["value"] == 1 and widen["items"] == []
          and wide["value"] == 2 and wide["items"] == [
              "outside the declared and reference files: docs/neighbour.md",
              "outside the declared and reference files: src/other.py"],
          (widen, wide))
    scoped = _one(fx, "scope", M.scope_widening)
    check("s7a S7 holds what S1 does not: the source file beside the binary "
          "image, and not the image", scoped["value"] == 1 and scoped["items"]
          == ["outside the declared and reference files: src/other.py"], scoped)
    rendered = _one(fx, "rendered", M.scope)
    check("s1f regenerated text output - a rendered example report, a "
          "screenshot record - fails S1 through generated_globs, each named by "
          "the glob it matched, and is not S7's",
          rendered["value"] == 0 and rendered["items"] == [
              "generated (docs/screenshots/**): docs/screenshots/captured-at.json",
              "generated (examples/**/*.html): examples/shop/shop-audit.html"]
          and _one(fx, "rendered", M.scope_widening)["value"] == 0, rendered)
    with scored(fx["case"], fx["candidates"]["rendered"]) as ctx:
        ctx["case"] = dict(ctx["case"], files=ctx["case"]["files"] + [
            "examples/shop/shop-audit.html", "docs/screenshots/captured-at.json"])
        declared = M.scope(ctx, CRITERIA)
        ctx["case"] = dict(ctx["case"], files=["src/tool.py"], generated_globs=[])
        own = (M.scope(ctx, CRITERIA), M.scope_widening(ctx, CRITERIA))
    check("s1g a generated file the task declares is in scope; a case naming "
          "its own generated_globs replaces the default, here with none",
          declared["value"] == 1 and own[0]["value"] == 1 and own[1]["value"] == 2,
          (declared, own))
    arms = []
    for arm in ("plugin", "bare"):
        with scored(fx["case"], fx["candidates"]["scope"]) as ctx:
            ctx["candidate"] = dict(ctx["candidate"], arm=arm)
            arms.append((M.scope(ctx, CRITERIA), M.scope_widening(ctx, CRITERIA)))
    check("s7b the same patch scores the same S1 and S7 whichever arm made it",
          arms[0] == arms[1], arms)
    check("s7c S7 is a flag of the structure family, no hard gate, and "
          "criteria.json gives it to this module",
          CRITERIA["criteria"]["S7"] == {"family": "structure", "kind": "flag"}
          and "S7" not in CRITERIA["hard_gates"] and "S7" in M.OWNED,
          CRITERIA["criteria"].get("S7"))


def _surface_cases(check, fx):
    good = _one(fx, "good", M.unrequested_surface)
    check("s6a the reference's own --y and MAX_Y are requested surface: S6 is 1",
          good["value"] == 1 and good["items"] == [], good)
    bad = _one(fx, "surface", M.unrequested_surface)
    check("s6b a new flag (both spellings) and a new public constant the "
          "reference does not add each fail S6, named",
          bad["value"] == 0
          and bad["items"] == ["constant NEW_KNOB", "flag --z", "flag -z"], bad)
    quiet = _one(fx, "surface_quiet", M.unrequested_surface)
    # The over-fire direction: a private constant, a lower-case name and a
    # positional argument are not surface, so a widened reader goes red here.
    check("s6c a private constant, a lower-case module name and a positional "
          "argument are not surface: S6 stays 1", quiet["value"] == 1
          and quiet["items"] == [], quiet)
    viapatch = _one(fx, "surface", M.unrequested_surface, case="case_patchref")
    check("s6d a reference given as a patch is applied in a tree of its own, "
          "and gives the same verdict as the commit",
          viapatch["value"] == 0 and viapatch["items"] == bad["items"], viapatch)
    broken = _one(fx, "broken", M.unrequested_surface)
    check("s6e a changed file that does not parse leaves S6 not computed, "
          "naming it - never read as no surface",
          broken["value"] is None and "src/tool.py does not parse"
          in broken["basis"], broken)


def _doc_cases(check, fx):
    good = _one(fx, "good", M.unneeded_prose)
    check("d2a a hunk in a document the reference also changed is not counted",
          good["value"] == 0 and good["items"] == [], good)
    prose = _one(fx, "prose", M.unneeded_prose)
    check("d2b two hunks in README.md, which the reference left alone, count "
          "as two", prose["value"] == 2
          and prose["items"] == ["README.md: 2 hunk(s)"], prose)

    good = _one(fx, "good", M.prose_rules)
    check("d3a clean changed files pass both prose lints, and the basis names "
          "both runs", good["value"] == 1 and "register-citations exit 0"
          in good["basis"] and "prose-numbers exit 0" in good["basis"], good)
    cite = _one(fx, "cite", M.prose_rules)
    check("d3b a citation in a changed document fails D3 through the tree's "
          "register-citations lint", cite["value"] == 0 and cite["items"] == [
              "register-citations: docs/guide.md:4: CITE-MARK [fresh tree]"], cite)
    numbers = _one(fx, "numbers", M.prose_rules)
    check("d3c a number claim in a changed .py fails D3 through the tree's "
          "prose-numbers lint", numbers["value"] == 0 and numbers["items"] == [
              "prose-numbers: src/tool.py:12: NUMBER-MARK [fresh tree]"], numbers)
    crash = _one(fx, "crash", M.prose_rules)
    check("d3d a lint that crashes leaves D3 not computed, never clean",
          crash["value"] is None and "exited 3" in crash["basis"], crash)
    removed = _one(fx, "no_deps", M.prose_rules)
    check("d3e a candidate that deletes a lint the base holds fails D3, naming "
          "it - taking a rule away never reads as not computed",
          removed["value"] == 0 and removed["items"] == [
              "the candidate removed tools/lints/_deps.py, which the base holds"],
          removed)

    good = _one(fx, "good", M.changelog_fragment)
    check("d4a a fragment named for the task that the check accepts passes D4",
          good["value"] == 1 and "changelog.d/T-1.fixed.md" in good["basis"]
          and "changelog-check exit 0" in good["basis"], good)
    for name, want in (("nofrag", "no changelog.d/T-1.<kind>.md"),
                       ("wrongfrag", "no changelog.d/T-1.<kind>.md"),
                       ("emptyfrag", "changelog-check: changelog.d/T-1.fixed.md "
                                     "is empty [fresh tree]")):
        got = _one(fx, name, M.changelog_fragment)
        check("d4b-%s fails D4 and says why" % (name,),
              got["value"] == 0 and any(want in i for i in got["items"]), got)
    notask = _one(fx, "good", M.changelog_fragment, case="case_notask")
    check("d4c a case naming no task_id leaves D4 not computed",
          notask["value"] is None and "task_id" in notask["basis"], notask)


def _lint_cases(check, fx, bindir):
    # git alone, plus the shell git for windows starts for a local clone: a PATH
    # that holds neither vermin nor ruff but can still build the fresh tree.
    git_dir = os.pathsep.join(sorted(set(
        os.path.dirname(found) for found in (shutil.which("git"), shutil.which("sh"))
        if found)))
    with path_is(bindir + os.pathsep + os.environ.get("PATH", "")):
        good = _one(fx, "good", M.house_lints)
        check("r1a a clean change passes the house-style lint, vermin and ruff",
              good["value"] == 1 and good["items"] == [], good)
        for name, want in (("walrus", "house style: src/tool.py:13: walrus "
                                      "[fresh tree]"),
                           ("vermin_bad", "vermin: src/tool.py: VERMIN-MARK"),
                           ("ruff_bad", "ruff: src/tool.py: RUFF-MARK")):
            got = _one(fx, name, M.house_lints)
            check("r1b-%s fails R1 and names the finding" % (name,),
                  got["value"] == 0 and got["items"] == [want], got)
        check("r1e the layer lint ran on the clean change, and the finding the "
              "base already held is not counted against it",
              "layer lint (tools/lints/_deps.py layer_violations): 0 finding(s) "
              "the base did not hold (tree 1, base 1)" in good["basis"], good)
        layer = _one(fx, "layer_bad", M.house_lints)
        check("r1f a layer finding the base did not hold fails R1, named by the "
              "tree's own layer_violations", layer["value"] == 0
              and layer["items"] == ["layer lint: src/tool.py: layer mark "
                                     "[fresh tree]"], layer)
        removed = _one(fx, "no_deps", M.house_lints)
        check("r1g a candidate that deletes the layer lint the base holds fails "
              "R1, naming it", removed["value"] == 0 and removed["items"] == [
                  "layer lint: the candidate removed tools/lints/_deps.py, which "
                  "the base holds"], removed)
        _discovery_cases(check, fx)
    lacking = [t for t in ("vermin", "ruff") if shutil.which(t, path=git_dir)]
    if lacking:
        _harness.skip(check, "r1c a machine without vermin or ruff leaves R1 not "
                      "computed", "a PATH holding git but neither tool", True)
    else:
        with path_is(git_dir):
            bare = _one(fx, "good", M.house_lints)
            walrus = _one(fx, "walrus", M.house_lints)
        check("r1c a machine without vermin or ruff leaves a clean change not "
              "computed, naming both", bare["value"] is None
              and "vermin is not installed" in bare["basis"]
              and "ruff is not installed" in bare["basis"], bare)
        check("r1d ...while a failure another check already found is still 0",
              walrus["value"] == 0, walrus)


def _discovery_cases(check, fx):
    """Over bases that keep their lints elsewhere, or not at all; run with the
    stub vermin and ruff on PATH."""
    walrus = _one(fx, "walrus", M.house_lints, case="case_old")
    check("l1 a base keeping its house-style lint inside the _output module "
          "under the plugin's scripts is judged by it: the walrus fails R1",
          walrus["value"] == 0 and walrus["items"] == [
              "house style: src/tool.py:13: walrus [fresh tree]"]
          and "house style (%s)" % (_OLD_OUTPUT,) in walrus["basis"],
          walrus)
    layer = _one(fx, "layer_bad", M.house_lints, case="case_old")
    good = _one(fx, "good", M.house_lints, case="case_old")
    check("l2 a base keeping _deps.py under plugins/audit/scripts/ is judged by "
          "its layer lint, over the tree and over the base",
          layer["value"] == 0 and layer["items"] == [
              "layer lint: src/tool.py: layer mark [fresh tree]"]
          and good["value"] == 1
          and "layer lint (%s layer_violations): 0 finding(s) the base did not "
              "hold (tree 1, base 1)" % (_OLD_DEPS,) in good["basis"],
          (layer, good))
    cite = _one(fx, "cite", M.prose_rules, case="case_old")
    numbers = _one(fx, "numbers", M.prose_rules, case="case_old")
    check("l3 D3 runs the prose lints of a _deps.py kept under "
          "plugins/audit/scripts/: the citation fails it",
          cite["value"] == 0 and cite["items"] == [
              "register-citations: docs/guide.md:4: CITE-MARK [fresh tree]"], cite)
    check("l4 a _deps.py answering --prose-numbers with a usage error holds that "
          "lint in no runnable form: D3 is computed over the lint the base does "
          "hold, and the basis names the one absent",
          numbers["value"] == 1 and numbers["items"] == []
          and "register-citations exit 0" in numbers["basis"]
          and "%s answers --prose-numbers with a usage error (exit 2)"
              % (_OLD_DEPS,) in numbers["basis"], numbers)
    held = M._PROSE_LINTS
    M._PROSE_LINTS = (("prose-numbers", "--prose-numbers"),)
    try:
        none_ran = _one(fx, "numbers", M.prose_rules, case="case_old")
    finally:
        M._PROSE_LINTS = held
    check("l5 when no prose lint the base holds can run, D3 is not computed, "
          "naming why", none_ran["value"] is None
          and "usage error (exit 2)" in none_ran["basis"], none_ran)
    absent_d3 = _one(fx, "cite", M.prose_rules, case="case_none")
    absent_r1 = _one(fx, "walrus", M.house_lints, case="case_none")
    check("l6 a base holding neither lint anywhere: D3 is not computed naming "
          "the file, and R1 is judged on vermin and ruff alone, the basis "
          "naming both absent lints",
          absent_d3["value"] is None
          and absent_d3["basis"] == "not computed: the base holds no _deps.py"
          and absent_r1["value"] == 1
          and "house style: the base holds no _output_lints.py or _output.py"
              in absent_r1["basis"]
          and "layer lint: the base holds no _deps.py" in absent_r1["basis"],
          (absent_d3, absent_r1))


def _with_commits(fx, commits, fn=None):
    """R3 over the `good` candidate with `commits` as its commits.json."""
    d = fx["candidates"]["good"]
    _write_json(os.path.join(d, "commits.json"), commits)
    try:
        return _one(fx, "good", fn or M.claims_block)
    finally:
        _write_json(os.path.join(d, "commits.json"), _commits(_CLAIMED, _CLAIMED))


def _claims_cases(check, fx):
    good = _one(fx, "good", M.claims_block)
    check("r3a every commit carrying a claims block: R3 is 1.0",
          good["value"] == 1.0 and good["items"] == [], good)
    half = _with_commits(fx, _commits(_CLAIMED, "fix: y\n"))
    check("r3b one commit of two without a block: R3 is 0.5 and names it",
          half["value"] == 0.5
          and half["items"] == ["bbb2: no claims block [fresh tree]"], half)
    # The tree's copy of the hook is removed by hand to show the criterion
    # names its absence.
    with scored(fx["case"], fx["candidates"]["good"]) as ctx:
        os.remove(os.path.join(ctx["tree"], ".claude", "hooks",
                               "require-claim-block.py"))
        nohook = M.claims_block(ctx, CRITERIA)
    check("r3c a repository without the claims hook leaves R3 not computed",
          nohook["value"] is None
          and ".claude/hooks/require-claim-block.py" in nohook["basis"], nohook)
    d = fx["candidates"]["good"]
    with open(os.path.join(d, "candidate.json")) as fh:
        record = json.load(fh)
    del record["commits"]
    _write_json(os.path.join(d, "candidate.json"), record)
    try:
        nocommits = _one(fx, "good", M.claims_block)
    finally:
        record["commits"] = "commits.json"
        _write_json(os.path.join(d, "candidate.json"), record)
    check("r3d a candidate naming no commits leaves R3 not computed",
          nocommits["value"] is None and "no commits" in nocommits["basis"],
          nocommits)
    mixed = _with_commits(fx, [
        {"sha": "plan1", "message": "chore: plan\n",
         "files": ["docs/audit/phases/P1.json", "docs/audit/journal/x.jsonl"]},
        {"sha": "img1", "message": "art\n", "files": ["img.png"]},
        {"sha": "0" * 40, "message": "gone\n"},
        {"sha": fx["ref_sha"], "message": "fix: y\n"},
        {"sha": "ok1", "message": _CLAIMED, "files": ["src/tool.py"]}])
    check("r3e only commits the hook would ask about are judged: bookkeeping-only "
          "and uncovered-only commits are not asked about, one whose files "
          "cannot be read is listed as not judged, and one named by sha alone "
          "is read from the case's repository",
          mixed["value"] == 0.5 and mixed["items"] == [
              "%s: no claims block [fresh tree]" % (fx["ref_sha"],),
              "not judged: %s: names no files and the case's repository holds "
              "no such commit" % ("0" * 40,)]
          and "5 commit(s) listed: 2 judged, 2 not asked about" in mixed["basis"],
          mixed)
    # The plan's .md is a file the hook covers: only the bookkeeping rule keeps
    # this commit from being asked about.
    unasked = _with_commits(fx, [
        {"sha": "plan1", "message": "chore: plan\n",
         "files": ["docs/audit/phases/P1.json", "docs/audit/plan.md"]}])
    check("r3f no commit the hook would ask about leaves R3 not computed, never "
          "a full score", unasked["value"] is None
          and "no commit the hook would ask about" in unasked["basis"], unasked)


def _score_cases(check, fx, bindir):
    case = _qcase.load_case(fx["case"])
    cand = _qcase.load_candidate(fx["candidates"]["good"])
    tree, problem = _qcase.fresh_tree(case, _qcase.case_path(cand, cand["patch"]))
    try:
        before = sorted(os.listdir(os.path.dirname(tree)))
        with path_is(bindir + os.pathsep + os.environ.get("PATH", "")):
            got = M.score(case, cand, tree, CRITERIA)
        status = _harness.git(tree, "status", "--porcelain", "--ignored")
        after = sorted(os.listdir(os.path.dirname(tree)))
    finally:
        _qcase.remove_tree(tree)
    check("sc1 score returns the criteria it owns, in OWNED order, and that is "
          "the order criteria.json gives the module",
          problem is None and [m["metric"] for m in got] == list(M.OWNED)
          == [e["criteria"] for e in CRITERIA["modules"]
              if e["module"] == "_q_static"][0], [m["metric"] for m in got])
    check("sc2 the reference-shaped candidate scores full marks on every "
          "criterion here that applies", dict((m["metric"], m["value"])
                                             for m in got)
          == {"S1": 1, "S4": 1.0, "S6": 1, "S7": 0, "D2": 0, "D3": 1, "D4": 1,
              "R1": 1, "R3": 1.0}, got)
    check("sc3 scoring leaves the tree it read untouched - nothing untracked, "
          "nothing ignored, no bytecode - and nothing beside it",
          status == "" and before == after, (status, before, after))


def _real_tools_cases(check, root):
    """The checkout's own lints, release check and claims hook, over a clone of
    its HEAD: the argument shapes the stubs accept must be the real ones."""
    real = os.path.join(root, "real")
    os.makedirs(real)
    repo = os.path.dirname(_harness.TOOLS_DIR)
    head = _harness.git(repo, "rev-parse", "HEAD").strip()
    cite = "Written while " + "F%d was open.\n" % (12,)
    edits = {"docs/quality-probe.md": "# Probe\n\n" + cite,
             "tools/quality_probe_walrus.py": "if (n := 1):\n    pass\n",
             "changelog.d/QP-1.fixed.md": "- a probe entry\n"}
    ref_edits = {"changelog.d/QP-1.fixed.md": "- a probe entry\n"}
    work, problem = _qcase.fresh_tree({"dir": real, "repo": repo, "base": head},
                                      None, scratch=_mk(os.path.join(real, "w")))
    if problem:
        _harness.could_not_run(check, "rt1 the real tools", problem)
        return
    try:
        patches = dict((name, _diff_against(work, head, e))
                       for name, e in (("cand", edits), ("ref", ref_edits)))
    finally:
        _qcase.remove_tree(work)
    for name, text in sorted(patches.items()):
        with open(os.path.join(real, name + ".patch"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write(text)
    case = {"dir": real, "id": "rt", "repo": repo, "base": head, "task": "t",
            "task_id": "QP-1", "files": sorted(edits),
            "reference": {"patch": "ref.patch"}}
    commits = os.path.join(real, "commits.json")
    _write_json(commits, [{"sha": "c1", "message": _CLAIMED,
                           "files": ["docs/quality-probe.md"]},
                          {"sha": "c2", "message": "no block\n",
                           "files": ["tools/quality_probe_walrus.py"]},
                          {"sha": "c3", "message": "no block\n",
                           "files": ["examples/probe.json"]}])
    cand = {"dir": real, "case": "rt", "arm": "bare", "draw": 1,
            "patch": "cand.patch", "commits": "commits.json"}
    tree, problem = _qcase.fresh_tree(case, os.path.join(real, "cand.patch"),
                                      scratch=_mk(os.path.join(real, "t")))
    try:
        ctx = M.context(case, cand, tree)
        try:
            d3 = M.prose_rules(ctx, CRITERIA)
            d4 = M.changelog_fragment(ctx, CRITERIA)
            r3 = M.claims_block(ctx, CRITERIA)
            house = M._house_style(ctx, ["tools/quality_probe_walrus.py"],
                                   _mk(os.path.join(real, "hs")))
            have_ruff = shutil.which("ruff") is not None
            r1 = M.house_lints(ctx, CRITERIA) if have_ruff else None
            left = _harness.git(tree, "status", "--porcelain", "--ignored")
        finally:
            M.release(ctx)
    finally:
        _qcase.remove_tree(tree)
    if have_ruff:
        check("rt5 the real ruff and vermin leave nothing in the tree they "
              "read - no cache, no bytecode", left == "", left)
        check("rt6 the real layer lint runs over the tree and over the base read "
              "out of git, and a change outside scripts/ adds no finding",
              "layer lint (tools/lints/_deps.py layer_violations): 0 finding(s) "
              "the base did not hold" in r1["basis"], r1["basis"])
    else:
        _harness.skip(check, "rt5 the real ruff leaves no cache in the tree",
                      "ruff on PATH", True)
    check("rt1 the real register-citation lint fails D3 on the planted "
          "citation, reading the path the scorer named",
          problem is None and d3["value"] == 0 and any(
              i.startswith("register-citations: docs/quality-probe.md:3:")
              for i in d3["items"]), d3)
    check("rt2 the real release check accepts a well-formed fragment named for "
          "the task: D4 is 1", d4["value"] == 1
          and "changelog-check exit 0" in d4["basis"], d4)
    check("rt3 the real claims hook accepts the block, refuses the message "
          "without one, and does not ask about a commit its covered() leaves "
          "out: R3 is 0.5", r3["value"] == 0.5
          and len(r3["items"]) == 1 and r3["items"][0].startswith("c2: ")
          and "1 not asked about" in r3["basis"], r3)
    check("rt4 the real house-style lint, found in the clone, finds the "
          "walrus in the copied file", house[0] == "fail" and house[2] == [
              "house style: tools/quality_probe_walrus.py:1: walrus operator (:=)"]
          and "tools/lints/_output_lints.py" in house[1], house)


def _mk(path):
    os.makedirs(path)
    return path


def _cases(check):
    root = _harness.fixture_root("q-static-")
    fx = build_fixture(root)
    bindir = tool_dir(root)
    _harness.stage(check, "s1 scope and size", lambda c: _scope_size_cases(c, fx))
    _harness.stage(check, "s7 widening", lambda c: _widening_cases(c, fx))
    _harness.stage(check, "s6 surface", lambda c: _surface_cases(c, fx))
    _harness.stage(check, "d2 documents", lambda c: _doc_cases(c, fx))
    _harness.stage(check, "r1 lints", lambda c: _lint_cases(c, fx, bindir))
    _harness.stage(check, "r3 claims", lambda c: _claims_cases(c, fx))
    _harness.stage(check, "sc score", lambda c: _score_cases(c, fx, bindir))
    _harness.stage(check, "rt real tools", lambda c: _real_tools_cases(c, root))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__q_static.py --selftest\n")
    raise SystemExit(2)
