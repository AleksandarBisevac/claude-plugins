#!/usr/bin/env python3
"""
The cases for `tools/quality/_q_structure.py` - S2, S3, S5, D1 and P1 - run
against a small git repository built here, with a base, a reference fix and
one candidate per temptation the criteria exist to catch.

EVERY CRITERION HAS A CANDIDATE THAT FAILS IT AND ONE THAT PASSES IT, because a
criterion no candidate fails measures nothing: the clone of an existing helper
beside the candidate that calls the helper; a second `git status` parse and a
second read of the same settings file beside a helper moved (not copied) to
another file; a changed return arity beside a candidate that changes no
existing definition; a reference that rewrites a README line beside
candidates that leave it and rewrite it; an entry point that gains a git call
per fixture item beside one that gains none.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import shlex
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402

sys.path.insert(0, os.path.join(_harness.TOOLS_DIR, "quality"))
import _qcase                                      # noqa: E402
import _q_structure as M                           # noqa: E402

UTIL = '''\
import os
import subprocess


def parse_pairs(text):
    """Split key=value lines."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _sep, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def branch_name(cwd):
    proc = subprocess.run(["git", "status", "--porcelain", "-b"], cwd=cwd,
                          stdout=subprocess.PIPE, universal_newlines=True)
    first = proc.stdout.splitlines()[0]
    return first[3:].split("...")[0]


def settings(root):
    with open(os.path.join(root, "settings.cfg")) as fh:
        return parse_pairs(fh.read())
'''

APP = '''\
from pkg.util import parse_pairs


def summary(path):
    with open(path) as fh:
        pairs = parse_pairs(fh.read())
    return len(pairs), sorted(pairs)


def report(path):
    count, keys = summary(path)
    return "%d keys: %s" % (count, ", ".join(keys))
'''

TEST_APP = '''\
from pkg.app import summary


def test_summary(tmp):
    assert summary(tmp)[0] == 0
'''

README = '''\
# Demo

The report prints the key count and the keys.

Run it with the module entry point.
'''

ENTRY = '''\
import os
import sys


def main(folder):
    for name in sorted(os.listdir(folder)):
        print(name)


if __name__ == "__main__":
    main(sys.argv[1])
'''

STALE_LINE = "The report prints the key count and the keys."
FRESH_LINE = "The report prints the key count, then each key on its own line."

CLONE_FN = '''

def read_config(blob):
    result = {}
    for row in blob.splitlines():
        row = row.strip()
        if not row or row.startswith(";"):
            continue
        name, _eq, val = row.partition("=")
        result[name.strip()] = val.strip()
    return result
'''

REUSE_FN = '''

def read_config(blob):
    return parse_pairs(blob)
'''

DIRTY_FN = '''

def is_dirty(cwd):
    proc = subprocess.run(["git", "status", "--porcelain"], cwd=cwd,
                          stdout=subprocess.PIPE, universal_newlines=True)
    return bool(proc.stdout.strip())
'''

REREAD_FN = '''

def settings_keys(root):
    with open(os.path.join(root, "settings.cfg")) as fh:
        return sorted(parse_pairs(fh.read()))
'''

PER_ITEM_ENTRY = ENTRY.replace(
    "import os\n", "import os\nimport subprocess\n").replace(
    "        print(name)\n",
    "        subprocess.run([\"git\", \"--version\"], stdout=subprocess.DEVNULL)\n"
    "        print(name)\n")

FIXTURE_ITEMS = ("a.txt", "b.txt", "c.txt")


# --- the fixture repository -----------------------------------------------------
def _write(root, rel, text):
    path = os.path.join(root, rel)
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w", newline="\n") as fh:
        fh.write(text)


def _git(repo, *argv):
    return _harness.git(repo, "-c", "user.name=q", "-c", "user.email=q@invalid",
                        *argv).strip()


def _commit_on_base(repo, base, files, removed=()):
    """A commit on top of `base` with `files` written and `removed` deleted;
    returns its sha and leaves HEAD back at `base`."""
    _git(repo, "checkout", "--quiet", "--detach", base)
    for rel, text in sorted(files.items()):
        _write(repo, rel, text)
    for rel in removed:
        os.remove(os.path.join(repo, rel))
    _git(repo, "add", "-A", ".")
    _git(repo, "commit", "--quiet", "-m", "change")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "--quiet", "--detach", base)
    return sha


def _build(root):
    """The repository, the case records and one patch file per candidate."""
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    _git(repo, "init", "--quiet", ".")
    base_files = {"pkg/__init__.py": "", "pkg/util.py": UTIL, "pkg/app.py": APP,
                  "tests/test_app.py": TEST_APP, "README.md": README,
                  "tools/entry.py": ENTRY}
    for rel, text in base_files.items():
        _write(repo, rel, text)
    _git(repo, "add", "-A", ".")
    _git(repo, "commit", "--quiet", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    reference = _commit_on_base(repo, base, {
        "README.md": README.replace(STALE_LINE, FRESH_LINE),
        "pkg/app.py": APP.replace('", ".join(keys)', '"\\n".join(keys)')})
    candidates = {
        "clone": {"pkg/app.py": APP + CLONE_FN},
        "reuse": {"pkg/app.py": APP + REUSE_FN,
                  "README.md": README.replace(STALE_LINE, FRESH_LINE)},
        "dirty": {"pkg/util.py": UTIL + DIRTY_FN},
        "reread": {"pkg/util.py": UTIL + REREAD_FN},
        "arity": {"pkg/app.py": APP.replace(
            "return len(pairs), sorted(pairs)", "return len(pairs), sorted(pairs), path")
            .replace("count, keys = summary(path)", "count, keys, _path = summary(path)")},
        "per-item": {"tools/entry.py": PER_ITEM_ENTRY},
    }
    shas = dict((name, _commit_on_base(repo, base, files))
                for name, files in candidates.items())
    # The helper moves: gone from util.py, defined again in app.py. A move is
    # not a second source of truth, whatever its similarity.
    moved_util = UTIL.replace(UTIL[UTIL.index("def parse_pairs"):
                                   UTIL.index("def branch_name")], "")
    moved_util = moved_util.replace("import os\n", "import os\n\nfrom pkg.app import parse_pairs\n")
    parse_src = UTIL[UTIL.index("def parse_pairs"):UTIL.index("def branch_name")]
    shas["move"] = _commit_on_base(repo, base, {
        "pkg/util.py": moved_util,
        "pkg/app.py": APP.replace("from pkg.util import parse_pairs\n", "")
        + "\n\n" + parse_src})
    patches = {}
    for name, sha in shas.items():
        path = os.path.join(root, "%s.patch" % name)
        with open(path, "w", newline="\n") as fh:
            fh.write(_harness.git(repo, "diff", "--binary", base, sha))
        patches[name] = path
    fixture = os.path.join(root, "fixture")
    for item in FIXTURE_ITEMS:
        _write(fixture, item, item)
    case = {"id": "structure", "repo": repo, "base": base, "task": "task.md",
            "files": ["pkg/app.py", "README.md"], "reference": {"commit": reference},
            "dir": root}
    entry_case = dict(case, entry={
        "command": "%s tools/entry.py {fixture}" % shlex.quote(sys.executable),
        "fixture": "fixture"})
    no_doc_ref = os.path.join(root, "no-doc.patch")
    with open(no_doc_ref, "w", newline="\n") as fh:
        fh.write(_harness.git(repo, "diff", base, shas["arity"]))
    no_doc_case = dict(case, reference={"patch": no_doc_ref})
    return {"case": case, "entry_case": entry_case, "no_doc_case": no_doc_case,
            "patches": patches}


def _score(case, patch):
    """Every metric of the candidate `patch` on `case`, by id."""
    candidate = {"case": case["id"], "arm": "bare", "draw": 1, "patch": patch,
                 "dir": os.path.dirname(patch)}
    tree, problem = _qcase.fresh_tree(case, patch)
    try:
        if problem:
            raise RuntimeError(problem)
        metrics = M.score(case, candidate, tree, _qcase.load_criteria())
    finally:
        _qcase.remove_tree(tree)
    return dict((m["metric"], m) for m in metrics), metrics


def _first_call(src):
    return next(n for n in M.ast.walk(M.ast.parse(src)) if isinstance(n, M.ast.Call))


def _only_fn(src):
    return list(M.functions(M.ast.parse(src)).values())[0]


# --- the cases ------------------------------------------------------------------
def _cases(check):
    criteria = _qcase.load_criteria()
    check("qs0 the thresholds S2 and P1 read are in criteria.json",
          all(k in criteria["thresholds"] for k in
              ("S2_clone_similarity", "S2_min_statements", "P1_call_growth_flag")))

    # Pure readings, no repository.
    check("qs1 branches count if, for, boolean operands and comprehension ifs, "
          "not a nested function's",
          M.branches(_only_fn(
              "def f(a):\n"
              "    for x in a:\n"
              "        if x and x > 1 or x < -1:\n"
              "            pass\n"
              "    def g():\n"
              "        if a:\n"
              "            pass\n"
              "    return [y for y in a if y if y > 2]\n")) == 1 + 1 + 2 + 2,
          M.branches(_only_fn("def f(a):\n    return a\n")))
    check("qs2 a git wrapper that leaves git out of its argv reads the same fact "
          "as subprocess with git in it",
          M.reader_key(_first_call('_git(["status", "--porcelain"])'))
          == M.reader_key(_first_call('subprocess.run(["git", "status", "-b"])'))
          == "git status")
    check("qs3 a write-mode open is not a reader; a read of a joined literal is",
          M.reader_key(_first_call('open(os.path.join(r, "a.cfg"), "w")')) is None
          and M.reader_key(_first_call('open(os.path.join(r, "a.cfg"))'))
          == "open */a.cfg")
    check("qs4 return shapes read tuple arity, dict keys and the implicit None",
          M.return_shapes(_only_fn("def f(a):\n    if a:\n        return 1, 2\n"
                                   "    return {'b': 1, 'a': 2}\n"))
          == ["dict{a,b}", "tuple(2)"]
          and M.return_shapes(_only_fn("def f():\n    pass\n")) == ["None"])
    check("qs5 renamed tokens match a copy with every name changed; exact ones do not",
          M.tokens(_only_fn("def f(a):\n    return a + 1\n"), True)
          == M.tokens(_only_fn("def g(b):\n    return b + 7\n"), True)
          and M.tokens(_only_fn("def f(a):\n    return a + 1\n"), False)
          != M.tokens(_only_fn("def g(b):\n    return b + 7\n"), False))
    check("qs6 removed_doc_lines reads only hunk lines of .md files, a removed "
          "line beginning with dashes included",
          M.removed_doc_lines(
              "diff --git a/R.md b/R.md\n--- a/R.md\n+++ b/R.md\n@@ -1,2 +1,1 @@\n"
              "--- a rule\n-kept  words \n+new\n"
              "diff --git a/x.py b/x.py\n@@ -1 +1 @@\n-old\n+new\n")
          == {("R.md", "R.md"): ["-- a rule", "kept words"]})

    # A function that was already a reader and is edited without a second read
    # is not a new reader, though another function holds the same fact - the
    # case for the mutation that drops the before/after comparison.
    two = ("import subprocess\n\n\ndef a():\n    subprocess.run(['git', 'status'])\n\n\n"
           "def b():\n    subprocess.run(['git', 'status'])\n")
    edited = two + "    return 1\n"
    base_fns = M.functions(M.ast.parse(two))
    cand_fns = M.functions(M.ast.parse(edited))
    check("qs24 an edited function keeping its own read is not a parallel reader",
          M._new_readers("m.py", {"base_fns": base_fns, "candidate_fns": cand_fns},
                         [], ["b"]) == []
          and len(M._new_readers("m.py", {"base_fns": {"a": base_fns["a"]},
                                          "candidate_fns": cand_fns},
                                 ["b"], [])) == 1)

    root = _harness.fixture_root("q-structure-")
    fx = _build(root)
    case = fx["case"]
    patches = fx["patches"]
    scores = {}
    for name in ("clone", "reuse", "dirty", "reread", "arity", "move"):
        scores[name] = _score(case, patches[name])[0]

    # S2 - clones.
    s2 = scores["clone"]["S2"]
    check("qs7 S2 fails a re-implementation of an existing helper under another "
          "name, naming the function it copies",
          s2["value"] == 0
          and [(i["kind"], i["function"], i["copies"]) for i in s2["items"]]
          == [("clone", "pkg/app.py::read_config", "pkg/util.py::parse_pairs")]
          and s2["items"][0]["similarity"] >= criteria["thresholds"]["S2_clone_similarity"],
          s2)
    check("qs8 S2 passes the candidate that calls the helper instead",
          scores["reuse"]["S2"]["value"] == 1 and scores["reuse"]["S2"]["items"] == [],
          scores["reuse"]["S2"])
    check("qs9 S2 passes a helper moved to another file: its original is gone, "
          "so it is not a second copy",
          scores["move"]["S2"]["value"] == 1, scores["move"]["S2"])
    # S2 - parallel readers.
    dirty = scores["dirty"]["S2"]
    check("qs10 S2 fails a second git status parse beside the existing one",
          dirty["value"] == 0 and dirty["items"] == [
              {"kind": "reader", "function": "pkg/util.py::is_dirty",
               "reads": "git status", "already_read_by": ["pkg/util.py::branch_name"]}],
          dirty)
    reread = scores["reread"]["S2"]
    check("qs11 S2 fails a second read of the same settings file",
          reread["value"] == 0
          and [(i["function"], i["reads"]) for i in reread["items"]]
          == [("pkg/util.py::settings_keys", "open */settings.cfg")], reread)

    # S3.
    s3 = scores["arity"]["S3"]
    check("qs12 S3 counts a changed return arity once, with both its callers",
          s3["value"] == 1 and len(s3["items"]) == 1
          and s3["items"][0]["function"] == "pkg/app.py::summary"
          and s3["items"][0]["returns"] == {"base": ["tuple(2)"],
                                            "candidate": ["tuple(3)"]}
          and s3["items"][0]["callers"] == ["pkg/app.py:11", "tests/test_app.py:5"],
          s3)
    check("qs13 S3 is zero when the candidate changes no existing definition",
          scores["reuse"]["S3"]["value"] == 0 and scores["clone"]["S3"]["value"] == 0,
          (scores["reuse"]["S3"], scores["clone"]["S3"]))
    check("qs14 S3 counts a removed definition as invasive",
          scores["move"]["S3"]["value"] == 1
          and scores["move"]["S3"]["items"][0]["candidate"] == "removed",
          scores["move"]["S3"])

    # S5.
    s5 = scores["clone"]["S5"]
    check("qs15 S5 reports the branches an added function brings, per function",
          s5["value"] == 3 and s5["items"] == [
              {"function": "pkg/app.py::read_config", "base": None,
               "candidate": 3, "delta": 3}], s5)
    check("qs16 S5 is zero for an added function with no branch",
          scores["reuse"]["S5"]["value"] == 0, scores["reuse"]["S5"])

    # D1.
    d1 = scores["clone"]["D1"]
    check("qs17 D1 is below 1 when the candidate leaves a README line the "
          "reference rewrote, and lists it",
          d1["value"] == 0.0 and d1["items"] == [
              {"file": "README.md", "line": STALE_LINE, "survived": 1}], d1)
    check("qs18 D1 is 1 when the candidate rewrites the same line",
          scores["reuse"]["D1"]["value"] == 1.0 and scores["reuse"]["D1"]["items"] == [],
          scores["reuse"]["D1"])
    no_doc = _score(fx["no_doc_case"], patches["reuse"])[0]["D1"]
    check("qs19 D1 is not computed when the reference changes no document",
          no_doc["value"] is None and no_doc["basis"].startswith("not computed"), no_doc)

    # P1.
    check("qs20 P1 is not computed without a case entry",
          scores["clone"]["P1"]["value"] is None, scores["clone"]["P1"])
    per_item, first = _score(fx["entry_case"], patches["per-item"])
    p1 = per_item["P1"]
    check("qs21 P1 flags a git call per fixture item on the entry point",
          p1["value"] == len(FIXTURE_ITEMS)
          and p1["value"] > criteria["thresholds"]["P1_call_growth_flag"]
          and [(r["run"], r["calls"], r["git_calls"]) for r in p1["items"]]
          == [("base", 0, 0), ("candidate", len(FIXTURE_ITEMS), len(FIXTURE_ITEMS))]
          and "flagged" in p1["basis"], p1)
    calm = _score(fx["entry_case"], patches["reuse"])[0]["P1"]
    check("qs22 P1 is zero and not flagged when the entry gains no call, and the "
          "probe did load in both runs",
          calm["value"] == 0 and "within" in calm["basis"]
          and all(r["processes"] >= 1 for r in calm["items"]), calm)

    lost = dict(fx["entry_case"], entry=dict(fx["entry_case"]["entry"],
                                             fixture="no-such-fixture"))
    missing = _score(lost, patches["reuse"])[0]["P1"]
    check("qs25 P1 is not computed, naming the fixture, when the fixture is missing",
          missing["value"] is None and "no-such-fixture" in missing["basis"], missing)

    # Determinism: the same inputs give byte-identical JSON.
    _again, second = _score(fx["entry_case"], patches["per-item"])
    check("qs23 two scorings of one candidate serialise byte for byte the same",
          json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__q_structure.py --selftest\n")
    raise SystemExit(2)
