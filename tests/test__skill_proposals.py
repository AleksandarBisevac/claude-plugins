"""Cases for `scripts/manifest/_skill_proposals.py`: which skills a task is
proposed, on what basis, and whether a clone would carry each."""
import builtins
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness  # noqa: E402,F401  (puts scripts/ on sys.path)
import _output  # noqa: E402
from _output import safe_stdio  # noqa: E402

_output.install_path()
import _skill_proposals as M  # noqa: E402

PASSED, TOTAL = [0], [0]


def check(label, ok):
    TOTAL[0] += 1
    PASSED[0] += 1 if ok else 0
    print("%s %s" % ("PASS" if ok else "FAIL", label))


def _inv():
    return {"skills": [
        {"name": "writing-python", "description": "How Python is written",
         "source": "project", "path": "/p/.claude/skills/writing-python/SKILL.md",
         "travels": True, "travelsBasis": "committed under .claude/"},
        {"name": "python-style", "description": "personal python habits",
         "source": "user", "path": "/h/.claude/skills/python-style/SKILL.md",
         "travels": False, "travelsBasis": "lives in a home directory"},
        {"name": "deploy-tools", "description": "deploys Python services",
         "source": "plugin", "path": "/q", "travels": True,
         "travelsBasis": "plugin"},
        {"name": "writing-css", "description": "How CSS is written",
         "source": "project", "path": "/p/x", "travels": True,
         "travelsBasis": "committed"}]}


def main():
    manifest = {"meta": {"areas": {"backend": {"root": "src",
                                               "skills": ["python-style"]}}}}
    task = {"id": "P1.1", "title": "tidy", "files": ["src/a.py"], "skills": []}
    got = M.propose({}, {"id": "P1"}, task, _inv())
    names = [p["name"] for p in got]
    check("sp1 a task declaring src/a.py with writing-python in the inventory is "
          "proposed writing-python with its basis: %r" % (got,),
          names == ["writing-python", "python-style"]
          and "src/a.py is python by its extension" in got[0]["why"]
          and got[0]["portable"] is True)
    check("sp1c a skill whose description alone mentions python is not proposed: %r"
          % (names,), "deploy-tools" not in names)
    check("sp1b twin: a task declaring only a .md file is proposed nothing: %r"
          % (M.propose({}, {}, dict(task, files=["README.md"]), _inv()),),
          M.propose({}, {}, dict(task, files=["README.md"]), _inv()) == [])
    got = M.propose(manifest, {"id": "P1", "area": "backend"}, task, _inv())
    check("sp2 an area default is not repeated: %r" % ([p["name"] for p in got],),
          [p["name"] for p in got] == ["writing-python"])
    got = M.propose({}, {"id": "P1"}, task, _inv())
    user = [p for p in got if p["name"] == "python-style"]
    check("sp3 a user-only skill is marked not portable, with its basis: %r" % (user,),
          len(user) == 1 and user[0]["portable"] is False
          and "home directory" in user[0]["portableBasis"]
          and M.portable_names(got) == ["writing-python"])
    check("sp3b a task that opted out with skills null is proposed nothing",
          M.propose({}, {}, dict(task, skills=None), _inv()) == [])
    saved = (builtins.open, os.scandir, os.listdir, os.stat, os.path.exists,
             os.path.isfile, os.path.isdir)

    def refuse(*_a, **_k):
        raise AssertionError("the proposer touched the filesystem")
    builtins.open = os.scandir = os.listdir = os.stat = refuse
    os.path.exists = os.path.isfile = os.path.isdir = refuse
    try:
        got, err = M.propose({}, {"id": "P1"}, task, _inv()), None
    except AssertionError as exc:
        got, err = None, exc
    finally:
        (builtins.open, os.scandir, os.listdir, os.stat, os.path.exists,
         os.path.isfile, os.path.isdir) = saved
    check("sp4 the function reads nothing but its arguments: %r" % (err,),
          err is None and [p["name"] for p in got] == ["writing-python",
                                                       "python-style"])
    lines = M.report_lines("P1.1", M.propose({}, {}, task, _inv()))
    check("sp5 the report names the written proposal and offers to vendor the "
          "user-only one: %r" % (lines,),
          sum("vendor it into this project's .claude/skills/" in ln
              for ln in lines) == 1 and lines[0].startswith(
              "skills: writing-python proposed for P1.1 - src/a.py is python"))
    print("%d/%d cases passed" % (PASSED[0], TOTAL[0]))
    return 0 if PASSED[0] == TOTAL[0] else 1


if __name__ == "__main__":
    safe_stdio()
    sys.exit(main())
