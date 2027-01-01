#!/usr/bin/env python3
"""
The cases for `integrate-task.py` - one task tree's bytes carried into the phase
tree, and every way that is refused.

Each case drives REAL git: a phase repository, real task worktrees made by
`manage-worktrees.py task-add` (so the marker the product reads is the marker the
product writes), and the integration run against them. A fixture that faked git
would assert the fake.

Fixtures are chosen so the wrong implementation disagrees with the right one:

- `i1` has both tasks edit the SAME line of an undeclared `package.json`, so the
  only honest outcome is a refusal that names the pair; the integration that
  silently let the later task win would write a file and exit 0.
- `i2` has the two tasks edit lines far apart, so a text merge is clean and an
  implementation that refused every overlap goes red - the allow case.
- `i6` puts a lockfile in a DECLARED DIRECTORY and has the two tasks edit lines far
  apart, so a text merge would be clean: only reading the real changed path, not the
  declared entry `deps`, can refuse it. `_wave.overlap` on the declarations is
  asserted to call that overlap mergeable, which is the premise.
- `i5` compares the phase tree's index FILE byte for byte, not a staged-path list:
  a refresh of its stat cache is a write the list cannot see.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import hashlib
import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402

M = _loader.load_script("integrate-task.py")
MW = _loader.load_script("manage-worktrees.py")
AT = _loader.load_script("audit-task.py")

GIT = ("git",) + _harness.NO_AUTO_MAINTENANCE + (
    "-c", "user.email=t@t.t", "-c", "user.name=t",
    "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main")

TEN = "".join("line %d\n" % n for n in range(1, 11))


def _run(cwd, *argv):
    return _harness.git(cwd, *argv, prefix=GIT, timeout=30)


def _write(root, rel, text):
    path = os.path.join(root, rel)
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _read(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8", newline="") as fh:
        return fh.read()


def _world(prefix, tasks, files, trees=True, seed=None):
    """A committed phase repository holding `files` (rel -> text) and its manifest,
    whose phase P1 carries `tasks` (id -> declared files); `seed(proj)` adds to
    it before the base commit. -> dict."""
    root = os.path.realpath(_harness.fixture_root(prefix))
    proj = os.path.join(root, "proj")
    os.makedirs(proj)
    for rel, text in files.items():
        _write(proj, rel, text)
    if seed is not None:
        seed(proj)
    manifest = {"meta": {"version": 3, "developmentBranch": "main"},
                "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                            "tasks": [{"id": tid, "title": tid,
                                       "status": "in_progress", "files": decl}
                                      for tid, decl in sorted(tasks.items())]}]}
    manifest_path = os.path.join(proj, "audit-plan.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    _run(proj, "init", "-q")
    _run(proj, "add", "-A")
    _run(proj, "commit", "-qm", "base")
    base = _run(proj, "rev-parse", "HEAD").strip()
    world = {"root": root, "proj": proj, "manifest": manifest,
             "manifest_path": manifest_path, "base": base, "trees": {}}
    for tid in sorted(tasks) if trees else ():
        code, answer = MW.do_task_add(proj, manifest, tid, base, project=proj,
                                      path=os.path.join(root, "wt-" + tid))
        if code != 0:
            raise RuntimeError("task-add %s: %r" % (tid, answer))
        world["trees"][tid] = answer["path"]
    return world


def _integrate(world, tid, undeclared=None):
    phase = world["manifest"]["phases"][0]
    task = [t for t in phase["tasks"] if t["id"] == tid][0]
    return M.integrate(world["manifest"], phase, task, world["manifest_path"],
                       world["proj"], world["proj"], undeclared=undeclared)


def _index_digest(proj):
    with open(os.path.join(proj, ".git", "index"), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _edit_line(text, number, new):
    lines = text.splitlines(True)
    lines[number - 1] = new + "\n"
    return "".join(lines)


def _conflict_cases(check):
    world = _world("itc", {"P1.1": ["src/a.txt"], "P1.2": ["src/b.txt"]},
                   {"package.json": "{\n  \"name\": \"x\"\n}\n",
                    "src/a.txt": "a\n", "src/b.txt": "b\n"})
    t1, t2 = world["trees"]["P1.1"], world["trees"]["P1.2"]
    _write(t1, "src/a.txt", "a1\n")
    _write(t1, "package.json", "{\n  \"name\": \"one\"\n}\n")
    _write(t2, "src/b.txt", "b2\n")
    _write(t2, "package.json", "{\n  \"name\": \"two\"\n}\n")
    code1, ans1 = _integrate(world, "P1.1", undeclared="widen")
    check("i1a the first task widens the undeclared package.json and integrates: "
          "%r %r" % (code1, ans1.get("refused")),
          code1 == 0 and _read(world["proj"], "package.json").count("one") == 1)
    code2, ans2 = _integrate(world, "P1.2")
    check("i1 two tasks writing package.json undeclared on the same line are "
          "REFUSED (exit 1, kind conflict) and BOTH are named: %r %r"
          % (code2, ans2.get("refused")),
          code2 == 1 and (ans2.get("refused") or {}).get("kind") == "conflict"
          and ans2["refused"]["tasks"] == ["P1.1", "P1.2"]
          and ans2["refused"]["paths"] == ["package.json"])
    check("i1b ...and the refusal wrote nothing: the second task's own file is "
          "absent from the phase tree and package.json is still the first task's",
          _read(world["proj"], "src/b.txt") == "b\n"
          and "one" in _read(world["proj"], "package.json"))


def _clean_overlap_cases(check):
    world = _world("ito", {"P1.1": ["shared.txt"], "P1.2": ["shared.txt"]},
                   {"shared.txt": TEN})
    _write(world["trees"]["P1.1"], "shared.txt", _edit_line(TEN, 1, "first"))
    _write(world["trees"]["P1.2"], "shared.txt", _edit_line(TEN, 9, "ninth"))
    code1, ans1 = _integrate(world, "P1.1")
    check("i2a the FIRST task of an overlapping pair has nothing to re-gate "
          "against (regate false): %r" % (ans1.get("regate"),),
          code1 == 0 and ans1.get("regate") is False)
    code2, ans2 = _integrate(world, "P1.2")
    merged = _read(world["proj"], "shared.txt")
    check("i2 a CLEAN overlap of a declared file is integrated, both edits "
          "survive, and it is marked `regate: true`: %r %r"
          % (code2, ans2.get("regate")),
          code2 == 0 and ans2.get("regate") is True
          and "first\n" in merged and "ninth\n" in merged
          and ans2.get("overlapWith") == ["P1.1"])


def _dirty_cases(check):
    world = _world("itd", {"P1.1": ["a.txt"]}, {"a.txt": "a\n"})
    _write(world["trees"]["P1.1"], "a.txt", "a1\n")
    journal = os.path.join(M._journal_io.journal_dir(world["proj"]), "x.jsonl")
    os.makedirs(os.path.dirname(journal))
    with open(journal, "w", encoding="utf-8") as fh:
        fh.write("{}\n")
    _write(world["proj"], "stray.txt", "not mine\n")
    code, ans = _integrate(world, "P1.1")
    check("i3 a non-record dirty path in the phase tree is REFUSED and named - and "
          "the journal file beside it is a record, so it is NOT named: %r %r"
          % (code, ans.get("refused")),
          code == 1 and (ans.get("refused") or {}).get("kind") == "dirty"
          and ans["refused"]["paths"] == ["stray.txt"])
    check("i3b ...and nothing was written before the refusal",
          _read(world["proj"], "a.txt") == "a\n")
    os.remove(os.path.join(world["proj"], "stray.txt"))
    code, ans = _integrate(world, "P1.1")
    check("i3c the same tree with only record paths dirty integrates - the "
          "refusal reads the stray file, not the journal: %r %r"
          % (code, ans.get("refused")),
          code == 0 and _read(world["proj"], "a.txt") == "a1\n")


def _resume_cases(check):
    world = _world("itr", {"P1.1": ["a.txt"]}, {"a.txt": "a\n"})
    _write(world["trees"]["P1.1"], "a.txt", "a1\n")
    first = _integrate(world, "P1.1")
    check("i4a a first run is NOT 'already integrated' (the quiet-tree direction "
          "of i4): %r" % (first[1].get("already"),),
          first[0] == 0 and first[1].get("already") is False)
    again = _integrate(world, "P1.1")
    check("i4 a second run after a crash between write and commit is a no-op that "
          "says 'already integrated': %r" % (again[1].get("sentence"),),
          again[0] == 0 and again[1].get("already") is True
          and "already integrated" in again[1].get("sentence", "")
          and _read(world["proj"], "a.txt") == "a1\n")
    os.remove(M.state_file(world["proj"]))
    lost = _integrate(world, "P1.1")
    check("i4b ...and with the state file LOST the bytes themselves say the same: "
          "%r" % (lost[1].get("sentence"),),
          lost[0] == 0 and lost[1].get("already") is True)


def _index_cases(check):
    world = _world("iti", {"P1.1": ["a.txt", "new/"]},
                   {"a.txt": "a\n"})
    _write(world["trees"]["P1.1"], "a.txt", "a1\n")
    _write(world["trees"]["P1.1"], "new/b.txt", "b\n")
    before = _index_digest(world["proj"])
    code, ans = _integrate(world, "P1.1")
    check("i5 the phase tree's git index FILE is byte-identical after an "
          "integration, and nothing is staged: %r" % (ans.get("refused"),),
          code == 0 and _index_digest(world["proj"]) == before
          and _run(world["proj"], "diff", "--cached", "--name-only") == "")
    check("i5b ...while the working tree did change (otherwise i5 passes on a "
          "no-op): modified %r"
          % (_run(world["proj"], "diff", "--name-only").split(),),
          _run(world["proj"], "diff", "--name-only").split() == ["a.txt"]
          and _read(world["proj"], "new/b.txt") == "b\n")


def _lockfile_cases(check):
    lock = "".join("dep %d\n" % n for n in range(1, 11))
    world = _world("itl", {"P1.1": ["deps"], "P1.2": ["deps"]},
                   {"deps/pkg.lock": lock, "deps/notes.txt": TEN})
    premise = M._wave.overlap({"id": "P1.1", "files": ["deps"]},
                              {"id": "P1.2", "files": ["deps"]})
    check("i6a premise: the DECLARATIONS alone call this overlap mergeable - the "
          "directory entry hides the lockfile: %r" % (premise,),
          premise is not None and premise["mergeable"] is True)
    _write(world["trees"]["P1.1"], "deps/pkg.lock", _edit_line(lock, 1, "x"))
    _write(world["trees"]["P1.2"], "deps/pkg.lock", _edit_line(lock, 9, "y"))
    _write(world["trees"]["P1.1"], "deps/notes.txt", _edit_line(TEN, 1, "x"))
    _write(world["trees"]["P1.2"], "deps/notes.txt", _edit_line(TEN, 9, "y"))
    check("i6b the first task integrates", _integrate(world, "P1.1")[0] == 0)
    code, ans = _integrate(world, "P1.2")
    refused = ans.get("refused") or {}
    check("i6 a lockfile inside a declared directory changed by two tasks is "
          "REFUSED as non-mergeable, naming the lockfile and both tasks - though "
          "its text merges clean: %r %r" % (code, refused),
          code == 1 and refused.get("kind") == "non-mergeable"
          and refused.get("paths") == ["deps/pkg.lock"]
          and refused.get("tasks") == ["P1.1", "P1.2"])
    check("i6c ...and the mergeable file beside it was NOT written by the refused "
          "task (no half-applied integration)",
          "y\n" not in _read(world["proj"], "deps/notes.txt"))


def _undeclared_cases(check):
    def fresh():
        world = _world("itu", {"P1.1": ["a.txt"]}, {"a.txt": "a\n"})
        _write(world["trees"]["P1.1"], "a.txt", "a1\n")
        _write(world["trees"]["P1.1"], "extra.txt", "x\n")
        return world
    world = fresh()
    code, ans = _integrate(world, "P1.1")
    decision = ans.get("decision") or {}
    check("i7 an undeclared path is a DECISION (exit 3) offering widen / discard / "
          "block, naming the path, and nothing is written: %r %r" % (code, decision),
          code == 3 and decision.get("kind") == "undeclared-change"
          and decision.get("options") == ["widen", "discard", "block"]
          and decision.get("paths") == ["extra.txt"]
          and _read(world["proj"], "a.txt") == "a\n"
          and not os.path.exists(os.path.join(world["proj"], "extra.txt")))
    world = fresh()
    code, ans = _integrate(world, "P1.1", undeclared="discard")
    check("i7b discard integrates the declared work, LISTS what it left behind, "
          "and does not write it: %r %r" % (code, ans.get("discarded")),
          code == 0 and ans.get("discarded") == ["extra.txt"]
          and not os.path.exists(os.path.join(world["proj"], "extra.txt"))
          and _read(world["proj"], "a.txt") == "a1\n")
    world = fresh()
    code, ans = _integrate(world, "P1.1", undeclared="widen")
    check("i7c widen integrates both and reports the paths the manifest must now "
          "declare: %r %r" % (code, ans.get("widened")),
          code == 0 and ans.get("widened") == ["extra.txt"]
          and _read(world["proj"], "extra.txt") == "x\n")
    world = fresh()
    code, ans = _integrate(world, "P1.1", undeclared="block")
    check("i7d block refuses and writes nothing: %r %r" % (code, ans.get("refused")),
          code == 1 and (ans.get("refused") or {}).get("kind") == "undeclared"
          and _read(world["proj"], "a.txt") == "a\n")


def _nested_world(prefix, files, declared, outputs=None):
    """A committed repository whose PROJECT is its subdirectory `proj/`, holding
    `files` (checkout-relative path -> text) and a manifest declaring `declared`
    (project-relative) for task P1.1 - and `outputs` patterns when given - with
    that task's real worktree. -> dict."""
    root = os.path.realpath(_harness.fixture_root(prefix))
    repo = os.path.join(root, "repo")
    proj = os.path.join(repo, "proj")
    os.makedirs(proj)
    for rel, text in files.items():
        _write(repo, rel, text)
    manifest = {"meta": {"version": 3, "developmentBranch": "main", "gitRoot": ".."},
                "phases": [{"id": "P1", "title": "p", "status": "in_progress",
                            "tasks": [{"id": "P1.1", "title": "P1.1",
                                       "status": "in_progress", "files": declared}]}]}
    if outputs is not None:
        manifest["phases"][0]["tasks"][0]["outputs"] = outputs
    manifest_path = os.path.join(proj, "audit-plan.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    _run(repo, "init", "-q")
    _run(repo, "add", "-A")
    _run(repo, "commit", "-qm", "base")
    base = _run(repo, "rev-parse", "HEAD").strip()
    code, answer = MW.do_task_add(repo, manifest, "P1.1", base, project=proj,
                                  path=os.path.join(root, "wt-P1.1"))
    if code != 0:
        raise RuntimeError("task-add P1.1: %r" % (answer,))
    return {"repo": repo, "proj": proj, "manifest": manifest,
            "manifest_path": manifest_path, "tree": answer["path"]}


def _nested_cases(check):
    world = _nested_world("itn", {"a.txt": "root a\n", "proj/a.txt": "proj a\n"},
                          ["a.txt"])
    tree = world["tree"]
    _write(tree, "proj/a.txt", "proj a1\n")
    _write(tree, "proj/extra.txt", "x\n")
    _write(tree, "a.txt", "root a1\n")
    phase = world["manifest"]["phases"][0]
    code, ans = M.integrate(world["manifest"], phase, phase["tasks"][0],
                            world["manifest_path"], world["proj"], world["repo"])
    decision = ans.get("decision") or {}
    # The fixture: the checkout-root `a.txt` shares the declared file's NAME, so a
    # comparison that never rebases reads it covered and reads `proj/a.txt` (the
    # declared one) undeclared - the answer must be the reverse.
    check("n1 a project nested under its git root - a declared project-relative "
          "file is not reported undeclared, and an undeclared sibling is (%r %r)"
          % (code, decision),
          code == 3 and decision.get("kind") == "undeclared-change"
          and decision.get("paths") == ["a.txt", "proj/extra.txt"])
    # The allow direction: a rebase that reported everything undeclared would pass
    # the case above; here the nested declared file alone must integrate.
    world = _nested_world("itn2", {"a.txt": "root a\n", "proj/a.txt": "proj a\n"},
                          ["a.txt"])
    _write(world["tree"], "proj/a.txt", "proj a1\n")
    phase = world["manifest"]["phases"][0]
    code, ans = M.integrate(world["manifest"], phase, phase["tasks"][0],
                            world["manifest_path"], world["proj"], world["repo"])
    check("n2 a nested project's declared file alone integrates with no decision "
          "owed (%r %r)" % (code, ans.get("decision")),
          code == 0 and not ans.get("decision")
          and _read(world["repo"], "proj/a.txt") == "proj a1\n"
          and _read(world["repo"], "a.txt") == "root a\n")


def _wave_output_cases(check):
    """A wave member's own output is declared at integration as it was at its
    submit: a changed path its task's honoured `outputs` pattern covers is
    carried with its work, never asked widen / discard / block after the
    review - where a discard would drop the task's own output. The project is
    nested, so the pattern (`gen/*.md`) and git's spelling (`proj/gen/r.md`)
    differ and a match against the wrong spelling asks for the output too."""
    def member(prefix):
        world = _nested_world(prefix, {"proj/a.txt": "proj a\n"}, ["a.txt"],
                              outputs=["gen/*.md"])
        _write(world["tree"], "proj/a.txt", "proj a1\n")
        _write(world["tree"], "proj/gen/r.md", "report\n")
        _write(world["tree"], "proj/gen/r.txt", "stray\n")
        return world

    def run(world, undeclared=None):
        phase = world["manifest"]["phases"][0]
        return M.integrate(world["manifest"], phase, phase["tasks"][0],
                           world["manifest_path"], world["proj"], world["repo"],
                           undeclared=undeclared)
    code, ans = run(member("itw"))
    decision = ans.get("decision") or {}
    check("iw1 a wave member's own output is not asked at integration, and the "
          "path beside it no pattern of its task covers is: the decision names "
          "the stray alone (%r %r)" % (code, decision),
          code == 3 and decision.get("kind") == "undeclared-change"
          and decision.get("paths") == ["proj/gen/r.txt"])
    world = member("itw2")
    code, ans = run(world, undeclared="discard")
    check("iw2 a discard drops the stray and carries the member's own output "
          "with its work (%r %r %r)" % (code, ans.get("discarded"), ans.get("paths")),
          code == 0 and ans.get("discarded") == ["proj/gen/r.txt"]
          and _read(world["repo"], "proj/gen/r.md") == "report\n"
          and _read(world["repo"], "proj/a.txt") == "proj a1\n"
          and not os.path.exists(os.path.join(world["repo"], "proj", "gen",
                                              "r.txt")))


# A generated file and the owner that claims it. The owner is a script of the
# fixture's own at the first `tools/*.py` path the integration asks, and its recipe
# a second script of the fixture's, so the recipe runs in the scratch copy with
# nothing of the plugin around it.
GEN = "gen.txt"
_GEN_REGEN = ("with open('gen.txt', 'w', encoding='utf-8', newline='\\n') as fh:\n"
              "    fh.write('regenerated\\n')\n")


def _gen_recipe():
    return "%s regen.py" % ('"%s"' % sys.executable if " " in sys.executable
                            else sys.executable)


def _gen_owner():
    return ("import json, sys\n"
            "for rel in sys.argv[2:]:\n"
            "    if rel == %r:\n"
            "        print('FOLLOWER-OWED ' + json.dumps({'path': rel, 'recipe': %r, "
            "'owner': 'gen'}))\n" % (GEN, _gen_recipe()))


def _gen_world(prefix):
    owner = [o for o in M._evidence_io.FOLLOWER_OWNERS
             if o.startswith("tools/") and o.endswith(".py")][0]
    return _world(prefix, {"P1.1": ["a.txt"]},
                  {"a.txt": "a\n", GEN: "from before\n", "regen.py": _GEN_REGEN,
                   owner: _gen_owner()})


def _follower_cases(check):
    world = _gen_world("itf")
    tree = world["trees"]["P1.1"]
    _write(tree, "a.txt", "a1\n")
    _write(tree, GEN, "edited by hand\n")
    code, ans = _integrate(world, "P1.1")
    decision = ans.get("decision") or {}
    check("an undeclared generated file whose bytes the owner's recipe does not "
          "reproduce stays an undeclared-change decision, naming the path (%r %r)"
          % (code, decision),
          code == 3 and "edited by hand" in _read(tree, GEN)
          and decision.get("paths") == [GEN]
          and sorted(decision.get("unreproduced") or {}) == [GEN]
          and _gen_recipe() in decision["unreproduced"][GEN]
          and GEN in ans.get("sentence", "")
          and "from before" in _read(world["proj"], GEN))

    # The over-fire direction: a guard that kept every claimed path a decision
    # passes the case above and fails this one.
    world = _gen_world("itg")
    tree = world["trees"]["P1.1"]
    _write(tree, "a.txt", "a1\n")
    _write(tree, GEN, "regenerated\n")
    code, ans = _integrate(world, "P1.1")
    check("i9b a generated file the owner's recipe reproduces byte for byte is "
          "integrated with no decision, as that owner's follower: %r %r"
          % (code, ans.get("followers")),
          code == 0 and not ans.get("decision")
          and ans.get("followers") == [{"path": GEN, "recipe": _gen_recipe(),
                                        "owner": "gen"}]
          and _read(world["proj"], GEN) == _read(tree, GEN))


def _noop_owner_cases(check):
    # An owner whose recipe writes nothing: run over the tree's own bytes it
    # would "reproduce" every edit, so the path must go back to the base first.
    owner = [o for o in M._evidence_io.FOLLOWER_OWNERS
             if o.startswith("tools/") and o.endswith(".py")][0]
    world = _world("ith", {"P1.1": ["a.txt"]}, {"a.txt": "a\n", "made.txt": "0\n",
                                                owner: _NOOP_OWNER})
    _write(world["trees"]["P1.1"], "made.txt", "1\n")
    code, ans = _integrate(world, "P1.1")
    check("i9c a recipe that writes nothing reproduces nothing: the claimed path "
          "is put back at the base before it runs, so it stays a decision: %r %r"
          % (code, ans.get("decision")),
          code == 3 and (ans.get("decision") or {}).get("paths") == ["made.txt"]
          and "other bytes" in (ans["decision"].get("unreproduced") or {}).get(
              "made.txt", ""))


_NOOP_OWNER = ("import json, sys\n"
               "for rel in sys.argv[2:]:\n"
               "    if rel == 'made.txt':\n"
               "        print('FOLLOWER-OWED ' + json.dumps({'path': rel, "
               "'recipe': 'true', 'owner': 'noop'}))\n")


def _cli_cases(check):
    world = _world("itm", {"P1.1": ["a.txt"]}, {"a.txt": "a\n"})
    _write(world["trees"]["P1.1"], "a.txt", "a1\n")
    lines = []
    code = M.main([world["manifest_path"], "P1.1", "--project", world["proj"],
                   "--json"], out=lines.append)
    body = json.loads("\n".join(lines)) if lines else {}
    check("i8 the command integrates and prints the answer as JSON (exit 0): "
          "%r %r" % (code, body.get("paths")),
          code == 0 and body.get("paths") == ["a.txt"])
    code = M.main([world["manifest_path"], "P9.9", "--project", world["proj"]],
                  out=lambda _line: None)
    check("i8b a task the plan does not hold is a usage error (exit 2): %r" % (code,),
          code == 2)
    bare = _world("itn", {"P1.1": ["a.txt"]}, {"a.txt": "a\n"}, trees=False)
    code, ans = _integrate(bare, "P1.1")
    check("i8c a task with no marked tree is refused and says so, rather than "
          "integrating nothing and exiting 0: %r %r" % (code, ans.get("refused")),
          code == 1 and (ans.get("refused") or {}).get("kind") == "no-task-tree")


def _record_set(proj, index, head_index, phase=None):
    """`record_paths` over an index written into `proj`, or the error it raised -
    a record set that cannot take a HEAD index is a failing case, not a crash."""
    index_path = os.path.join(proj, "docs", "audit", "audit-plan.json")
    _write(proj, "docs/audit/audit-plan.json", json.dumps(index))
    phase = phase if phase is not None else {"id": "P1", "shard": "phases/P1.json"}
    extra = {"head_index": head_index} if head_index is not None else {}
    try:
        return M.record_paths(index, phase, index_path, proj, proj, **extra)
    except Exception as exc:                                   # noqa: BLE001
        return "%s: %s" % (type(exc).__name__, exc)


def _record_set_cases(check):
    proj = os.path.join(os.path.realpath(
        _harness.fixture_root("integrate-records-")), "proj")
    os.makedirs(proj)
    stubs = [{"id": "P1", "shard": "phases/P1.json"}]
    # The working copy's index names P1 alone; the commit a refresh copies from
    # names P2 as well, so only a set that reads the HEAD index carries P2.
    head = {"phases": stubs + [{"id": "P2", "shard": "phases/P2.json"}]}
    got = _record_set(proj, {"phases": stubs}, head)
    check("a task added to a sibling phase while a wave member is in flight "
          "leaves that member's records valid and its gate green (unit: "
          "record_paths includes a sibling shard named only by the HEAD index, "
          "beside the index and this phase's own shard): %r" % (got,),
          isinstance(got, list) and "docs/audit/phases/P2.json" in got
          and "docs/audit/phases/P1.json" in got
          and "docs/audit/audit-plan.json" in got)
    got = _record_set(proj, head, None)
    check("a task added to a sibling phase while a wave member is in flight "
          "leaves that member's records valid and its gate green (unit: "
          "record_paths includes every sibling shard the working copy's index "
          "names, each once): %r" % (got,),
          isinstance(got, list) and got.count("docs/audit/phases/P2.json") == 1
          and got.count("docs/audit/phases/P1.json") == 1)
    # The other direction: a set that always widened would sweep in files no
    # index names. A single-file plan names no shard, so it carries none.
    got = _record_set(proj, {"phases": [{"id": "P1"}]}, None, phase={"id": "P1"})
    check("a single-file plan's record set names no shard at all - the set is "
          "the index, the journal and the filed returns: %r" % (got,),
          isinstance(got, list) and not [p for p in got if "/phases/" in p]
          and "docs/audit/audit-plan.json" in got)


TOPOLOGY_CLAUSE = ("nested project and gitRoot-below-project - a declared "
                   "change is not undeclared")


def _topology_cases(check):
    """`undeclared_paths` over both topologies, with real directories because
    the comparison resolves the checkout and the project before rebasing."""
    root = os.path.realpath(_harness.fixture_root("itp-"))
    repo, member = os.path.join(root, "repo"), os.path.join(root, "repo", "member")
    proj, below = os.path.join(root, "proj"), os.path.join(root, "proj", "test")
    for d in (member, below):
        os.makedirs(d)
    got_member = M.undeclared_paths(
        {"id": "P1.1", "files": ["src/a.py", "other.py"]},
        ["member/src/a.py", "member/other.py", "other.py"], repo, member)
    check("n3 %s (a member project: the declared changes are covered and the "
          "checkout-root file sharing a declared name is not: %r)"
          % (TOPOLOGY_CLAUSE, got_member),
          got_member == ["other.py"])
    got_below = M.undeclared_paths({"id": "P1.1", "files": ["test/src/a.py"]},
                                   ["src/a.py", "src/b.py"], below, proj)
    check("n4 %s (gitRoot below the project: the declared change, which git "
          "names without the test/ prefix, is covered and its sibling is not: "
          "%r)" % (TOPOLOGY_CLAUSE, got_below),
          got_below == ["src/b.py"])


def _task_tree_bug_cases(check):
    """A bug filed from a task tree is in the phase plan before integration, so
    the record refresh integration performs has nothing of it to drop."""
    world = _world("integrate-bug-", {"T1": ["a.txt"]}, {"a.txt": TEN})
    tree = world["trees"]["T1"]
    try:
        tree_plan = os.path.join(tree, "audit-plan.json")
        lines = []
        code = AT.main(["bug-add", "Found while working", "--severity", "low",
                        "--description", "d", "--project-dir", tree, tree_plan],
                       lines.append)
        filed = [b.get("id") for b in json.loads(
            _read(world["proj"], "audit-plan.json")).get("bugs") or []]
        # The phase tree's own commit carries the row, as it carries any record
        # written there.
        _run(world["proj"], "add", "-A")
        _run(world["proj"], "commit", "-qm", "records")
        _write(tree, "a.txt", _edit_line(TEN, 3, "changed 3"))
        result = _integrate(world, "T1")
        after = json.loads(_read(world["proj"], "audit-plan.json"))
        kept = [b.get("id") for b in after.get("bugs") or []]
        check("itb1 after a task tree's bug-add, integrating that task leaves the "
              "bug in the phase plan and carries the task's own change: %r"
              % ((code, filed, kept, result, lines[-1:]),),
              code == 0 and len(filed) == 1 and kept == filed
              and _read(world["proj"], "a.txt") == _edit_line(TEN, 3,
                                                                "changed 3"))
        check("itb2 integration carries the task's declared change alone - the "
              "plan is still a record path it never carries, and the task tree's "
              "plan never held the bug: %r" % ((result[0], result[1].get("paths")),),
              result[0] == 0 and result[1].get("paths") == ["a.txt"]
              and "Found while working" not in _read(tree, "audit-plan.json"))
    finally:
        _harness.remove_tree(world["root"])


def _plan_status(world, tid, status):
    """Set `tid`'s status in the world's manifest, on disk and in the dict the
    integration is handed, as a verb's write would leave it."""
    for task in world["manifest"]["phases"][0]["tasks"]:
        if task["id"] == tid:
            task["status"] = status
    with open(world["manifest_path"], "w", encoding="utf-8") as fh:
        json.dump(world["manifest"], fh, indent=2)


def _admit(world, tid, files):
    """Commit the phase tree's records and every path `files` names, as a
    close and a record commit would, then cut `tid`'s tree at the new HEAD - a
    member admitted after the wave opened, reading against another base."""
    for rel, text in files.items():
        _write(world["proj"], rel, text)
    # The journal a verb wrote is a record too; this fixture's plan carries no
    # config naming it, so it is committed by name.
    records = ["audit-plan.json"] + (
        ["journal"] if os.path.isdir(os.path.join(world["proj"], "journal")) else [])
    _run(world["proj"], "add", "--", *(records + sorted(files)))
    _run(world["proj"], "commit", "--allow-empty", "-qm", "records and a close")
    head = _run(world["proj"], "rev-parse", "HEAD").strip()
    code, answer = MW.do_task_add(world["proj"], world["manifest"], tid, head,
                                  project=world["proj"],
                                  path=os.path.join(world["root"], "wt-" + tid))
    if code != 0:
        raise RuntimeError("task-add %s: %r" % (tid, answer))
    world["trees"][tid] = answer["path"]
    return head


def _withdraw(world, tid):
    phase = world["manifest"]["phases"][0]
    task = [t for t in phase["tasks"] if t["id"] == tid][0]
    return M.withdraw(world["manifest"], phase, task, world["manifest_path"],
                      world["proj"], world["proj"])


def _journal_rows(proj):
    """The journal rows of a world whose plan sits at the project's top."""
    return M._journal_io.read_all(proj, {"manifestPath": "audit-plan.json"})


def _withdraw_block_cases(check):
    """A member blocked after its integration: `block` takes its bytes back out
    of the phase tree, its tree keeps them, a sibling's integrated file is not
    touched, and a member admitted at a later head integrates after it."""
    world = _world("itq", {"P1.1": ["a.txt"], "P1.2": ["b.txt", "shared.txt"],
                           "P1.3": ["shared.txt"], "P1.4": ["c.txt"]},
                   {"a.txt": "a\n", "b.txt": "b\n", "c.txt": "c\n",
                    "shared.txt": TEN}, trees=False)
    try:
        for tid in ("P1.1", "P1.2", "P1.3"):
            code, answer = MW.do_task_add(world["proj"], world["manifest"], tid,
                                          world["base"], project=world["proj"],
                                          path=os.path.join(world["root"],
                                                            "wt-" + tid))
            world["trees"][tid] = answer["path"]
        _write(world["trees"]["P1.1"], "a.txt", "a1\n")
        _write(world["trees"]["P1.2"], "b.txt", "b2\n")
        _write(world["trees"]["P1.2"], "shared.txt", _edit_line(TEN, 1, "two"))
        _write(world["trees"]["P1.3"], "shared.txt", _edit_line(TEN, 9, "three"))
        codes = [_integrate(world, t)[0] for t in ("P1.1", "P1.2", "P1.3")]
        lines = []
        blocked = AT.main(["block", "P1.1", "--reason", "re-gate red",
                           "--project-dir", world["proj"],
                           world["manifest_path"]], lines.append)
        rows = [r for r in _journal_rows(world["proj"])
                if r.get("action") == "task.block"]
        moved = [c for r in rows for c in (r.get("details") or {}).get(
            "changes") or [] if c.get("field") == "withdrawn"]
        entry = M._load_state(M.state_file(world["proj"])).get("P1.1") or {}
        check("iq1 blocking a member after its integration takes its bytes back "
              "out of the phase tree to HEAD, keeps them in its own tree, says "
              "so, and journals the path on the block row: %r" % (
                  (codes, blocked, _read(world["proj"], "a.txt"), moved,
                   entry.get("status"), lines[:3]),),
              codes == [0, 0, 0] and blocked == 0
              and _read(world["proj"], "a.txt") == "a\n"
              and _read(world["trees"]["P1.1"], "a.txt") == "a1\n"
              and [c.get("id") for c in moved] == ["a.txt"]
              and entry.get("status") == M.WITHDRAWN and entry.get("paths") == []
              and any("withdrew 1 path(s) of task P1.1" in ln for ln in lines))
        # The allow twin: an over-firing withdrawal that put back every path
        # the phase tree changed would take P1.2's and P1.3's work with it.
        check("iq2 ...and the files the other integrated members changed are "
              "not touched: %r" % ((_read(world["proj"], "b.txt"),),),
              _read(world["proj"], "b.txt") == "b2\n"
              and "two\n" in _read(world["proj"], "shared.txt")
              and "three\n" in _read(world["proj"], "shared.txt"))
        _plan_status(world, "P1.1", "blocked")
        _admit(world, "P1.4", {"b.txt": "b2\n",
                               "shared.txt": _read(world["proj"], "shared.txt")})
        _write(world["trees"]["P1.4"], "c.txt", "c4\n")
        code, answer = _integrate(world, "P1.4")
        check("iq3 a member admitted at a later head integrates after the "
              "blocked one - nothing of the blocked member's is left for it to "
              "read as stray: %r %r" % (code, answer.get("refused")),
              code == 0 and _read(world["proj"], "c.txt") == "c4\n")
    finally:
        _harness.remove_tree(world["root"])


def _withdraw_kept_cases(check):
    """What a withdrawal keeps, and when it refuses: a path another integration
    placed too, a task in progress, a task with no tree, and a change its own
    tree no longer holds."""
    world = _world("itq2", {"P1.1": ["shared.txt", "a.txt"],
                            "P1.2": ["shared.txt", "b.txt"]},
                   {"shared.txt": TEN, "a.txt": "a\n", "b.txt": "b\n"})
    try:
        _write(world["trees"]["P1.1"], "shared.txt", _edit_line(TEN, 1, "one"))
        _write(world["trees"]["P1.1"], "a.txt", "a1\n")
        _write(world["trees"]["P1.2"], "shared.txt", _edit_line(TEN, 9, "two"))
        _write(world["trees"]["P1.2"], "b.txt", "b2\n")
        codes = [_integrate(world, t)[0] for t in ("P1.1", "P1.2")]
        running = _withdraw(world, "P1.2")
        check("iq4 a task still in progress is refused before anything is "
              "written - its close commits its work: %r" % (
                  (running[0], (running[1].get("refused") or {}).get("kind")),),
              codes == [0, 0] and running[0] == M.E_REFUSED
              and running[1]["refused"]["kind"] == "in-progress"
              and _read(world["proj"], "b.txt") == "b2\n")
        _plan_status(world, "P1.2", "blocked")
        code, answer = _withdraw(world, "P1.2")
        check("iq5 a path another member integrated too is kept and named, its "
              "merged bytes untouched, while the task's own path goes back to "
              "HEAD: %r" % ((code, answer.get("withdrawn"), answer.get("kept")),),
              code == 0 and answer.get("withdrawn") == ["b.txt"]
              and list(answer.get("kept") or {}) == ["shared.txt"]
              and "P1.1 also integrated it" in answer["kept"]["shared.txt"]
              and "one\n" in _read(world["proj"], "shared.txt")
              and "two\n" in _read(world["proj"], "shared.txt")
              and _read(world["proj"], "b.txt") == "b\n")
        _plan_status(world, "P1.1", "blocked")
        _write(world["trees"]["P1.1"], "a.txt", "a\n")
        code, answer = _withdraw(world, "P1.1")
        check("iq6 a change the task's own tree no longer holds is kept in the "
              "phase tree, its only copy: %r" % ((code, answer.get("kept")),),
              code == 0 and "a.txt" in (answer.get("kept") or {})
              and _read(world["proj"], "a.txt") == "a1\n")
        _run(world["proj"], "worktree", "remove", "--force",
             world["trees"]["P1.1"])
        code, answer = _withdraw(world, "P1.1")
        check("iq7 with no tree marked for the task the withdrawal is refused and "
              "the phase tree keeps the work: %r" % (
                  (code, (answer.get("refused") or {}).get("kind")),),
              code == M.E_REFUSED and answer["refused"]["kind"] == "no-task-tree"
              and _read(world["proj"], "a.txt") == "a1\n")
    finally:
        _harness.remove_tree(world["root"])


def _withdraw_hand_cases(check):
    """A withdrawal by hand, over a phase tree the owner edited after the
    integration: a path whose phase-tree bytes are no longer those the
    integration placed is kept and named, the untouched one goes back to
    HEAD, and the withdrawal writes its own journal row."""
    world = _world("itq5", {"P1.1": ["a.txt", "b.txt"]},
                   {"a.txt": "a\n", "b.txt": "b\n"})
    try:
        _write(world["trees"]["P1.1"], "a.txt", "a1\n")
        _write(world["trees"]["P1.1"], "b.txt", "b1\n")
        first = _integrate(world, "P1.1")[0]
        _write(world["proj"], "a.txt", "a1 resolved by hand\n")
        _plan_status(world, "P1.1", "blocked")
        code, answer = _withdraw(world, "P1.1")
        rows = [r for r in _journal_rows(world["proj"])
                if r.get("action") == M.WITHDRAW_ACTION]
        changes = [(c.get("id"), c.get("field")) for r in rows
                   for c in (r.get("details") or {}).get("changes") or []]
        check("iq11 a path the owner changed in the phase tree after the "
              "integration placed it is kept and named, its bytes untouched, "
              "while the untouched path goes back to HEAD: %r" % (
                  (first, code, answer.get("withdrawn"), answer.get("kept")),),
              first == 0 and code == 0 and answer.get("withdrawn") == ["b.txt"]
              and list(answer.get("kept") or {}) == ["a.txt"]
              and "not the bytes the integration placed" in answer["kept"]["a.txt"]
              and _read(world["proj"], "a.txt") == "a1 resolved by hand\n"
              and _read(world["proj"], "b.txt") == "b\n")
        check("iq12 ...and the withdrawal journals what it withdrew and kept in "
              "a row of its own: %r" % ((answer.get("journal"), changes),),
              (answer.get("journal") or {}).get("journaled") is True
              and len(rows) == 1
              and changes == [("b.txt", M.WITHDRAWN), ("a.txt", "kept")])
    finally:
        _harness.remove_tree(world["root"])


def _withdraw_verbs_cases(check):
    """Cancel, hold and amend take a member out of the wave as block does, and
    each takes the member's integrated work back out of the phase tree."""
    world = _world("itq4", {"P1.1": ["a.txt"], "P1.2": ["b.txt"],
                            "P1.3": ["c.txt"]},
                   {"a.txt": "a\n", "b.txt": "b\n", "c.txt": "c\n"})
    try:
        _write(world["trees"]["P1.1"], "a.txt", "a1\n")
        _write(world["trees"]["P1.2"], "b.txt", "b2\n")
        _write(world["trees"]["P1.3"], "c.txt", "c3\n")
        codes = [_integrate(world, t)[0] for t in ("P1.1", "P1.2", "P1.3")]
        # `amend` validates what it writes, and this fixture's plan carries no
        # fileIndex until the verb that derives it runs.
        codes.append(AT.main(["reindex", "--project-dir", world["proj"],
                              world["manifest_path"]], [].append))
        said = {}
        for verb, tid, extra in (("cancel", "P1.1", []), ("hold", "P1.2", []),
                                 ("amend", "P1.3", ["--description", "again"])):
            lines = []
            code = AT.main([verb, tid, "--reason", "left the wave",
                            "--project-dir", world["proj"], "--json"] + extra
                           + [world["manifest_path"]], lines.append)
            try:
                got = json.loads("\n".join(ln for ln in lines
                                           if not ln.startswith("WARNING")))
            except ValueError:
                got = {"unparsed": lines}
            if code:
                said[verb + "-said"] = lines[-4:]
            said[verb] = (code, sorted((got.get("withdrawal") or {}).get(
                tid, {}).get("withdrawn") or []))
        check("iq10 cancel, hold and amend each withdraw the member's integrated "
              "work, its tree keeping it, and say so in their answer: %r" % (said,),
              codes == [0, 0, 0, 0] and said == {"cancel": (0, ["a.txt"]),
                                              "hold": (0, ["b.txt"]),
                                              "amend": (0, ["c.txt"])}
              and _read(world["proj"], "a.txt") == "a\n"
              and _read(world["proj"], "b.txt") == "b\n"
              and _read(world["proj"], "c.txt") == "c\n"
              and _read(world["trees"]["P1.3"], "c.txt") == "c3\n"
              and _read(world["trees"]["P1.1"], "a.txt") == "a1\n"
              and _read(world["trees"]["P1.2"], "b.txt") == "b2\n")
    finally:
        _harness.remove_tree(world["root"])


def _dirty_owner_cases(check):
    """A member admitted at a later head meets a sibling's integrated,
    uncommitted bytes: the refusal names whose work it is and the verb that
    takes it back out - the close for a task in progress, the withdrawal for
    one that left the wave."""
    world = _world("itq3", {"P1.1": ["a.txt"], "P1.2": ["c.txt"]},
                   {"a.txt": "a\n", "c.txt": "c\n"}, trees=False)
    try:
        code, answer = MW.do_task_add(world["proj"], world["manifest"], "P1.1",
                                      world["base"], project=world["proj"],
                                      path=os.path.join(world["root"], "wt-P1.1"))
        world["trees"]["P1.1"] = answer["path"]
        _write(world["trees"]["P1.1"], "a.txt", "a1\n")
        first = _integrate(world, "P1.1")[0]
        _admit(world, "P1.2", {})
        _write(world["trees"]["P1.2"], "c.txt", "c2\n")
        _write(world["proj"], "loose.txt", "nobody's\n")
        live = _integrate(world, "P1.2")
        _plan_status(world, "P1.1", "blocked")
        left = _integrate(world, "P1.2")
        said = [(a[1].get("refused") or {}) for a in (live, left)]
        check("iq8 the dirty refusal names the sibling whose integrated work each "
              "path is, among its tasks: %r" % (said,),
              first == 0 and all(r.get("kind") == "dirty"
                                 and r.get("tasks") == ["P1.1", "P1.2"]
                                 and r.get("owners") == {"P1.1": ["a.txt"]}
                                 for r in said))
        check("iq9 ...and the verb that resolves it: the close for a task in "
              "progress, the withdrawal command for a blocked one - and a path no "
              "integration placed is still said as such: %r" % (
                  [r.get("reason") for r in said],),
              "its close commits it" in said[0].get("reason", "")
              and "--withdraw" not in said[0].get("reason", "")
              and "P1.1 --project" in said[1].get("reason", "")
              and "--withdraw` takes it back" in said[1].get("reason", "")
              and all("changes no integration accounts for: loose.txt"
                      in r.get("reason", "") for r in said))
    finally:
        _harness.remove_tree(world["root"])


def _cases(check):
    _harness.stage(check, "itq", _withdraw_block_cases)
    _harness.stage(check, "itq2", _withdraw_kept_cases)
    _harness.stage(check, "itq3", _dirty_owner_cases)
    _harness.stage(check, "itq4", _withdraw_verbs_cases)
    _harness.stage(check, "itq5", _withdraw_hand_cases)
    _harness.stage(check, "itp", _topology_cases)
    _harness.stage(check, "itk", _record_set_cases)
    _harness.stage(check, "itc", _conflict_cases)
    _harness.stage(check, "ito", _clean_overlap_cases)
    _harness.stage(check, "itd", _dirty_cases)
    _harness.stage(check, "itr", _resume_cases)
    _harness.stage(check, "iti", _index_cases)
    _harness.stage(check, "itl", _lockfile_cases)
    _harness.stage(check, "itu", _undeclared_cases)
    _harness.stage(check, "itn", _nested_cases)
    _harness.stage(check, "itw", _wave_output_cases)
    _harness.stage(check, "itf", _follower_cases)
    _harness.stage(check, "itx", _noop_owner_cases)
    _harness.stage(check, "itm", _cli_cases)
    _harness.stage(check, "itb", _task_tree_bug_cases)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_integrate_task.py --selftest\n")
    raise SystemExit(2)
