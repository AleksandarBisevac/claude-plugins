#!/usr/bin/env python3
"""
The cases for `status/_reuse.py` - which existing code already answers the
question a task's code is about.

- **A same-name reader in another module is listed with its file:line** (`ru1`):
  a task about workflow job blocks finds `_workflow_jobs` in `pkg/gate.py`.
- **An imported helper ranks above a same-name reader with the same shared
  terms** (`ru2`). The fixture is built so every other ordering disagrees: the
  helper's file sorts after the reader's, its name sorts after it, and more files
  name it - so a ranking by name, by file or by files-naming alone is red.
- **A declared file's own def is never its own candidate** (`ru3`), though its
  name shares more terms than anything else in the fixture.
- **An empty answer says what it searched, and a git failure is an error**
  (`ru4`): the two sentinels are told apart both ways.
- **A cut keeps shown and total** (`ru5`), through the named `CAP` and through
  the caller's own cap.
"""
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _reuse as M                                 # noqa: E402

DECLARED = "pkg/new_reader.py"
_TRACKED = {
    "pkg/gate.py": ('"""Gate parity."""\n\n\n'
                    "def _workflow_jobs(text):\n"
                    '    """[(job id, lines)] under the top-level jobs: key.\n\n'
                    '    More text."""\n'
                    "    return []\n"),
    "pkg/zz_blocks.py": ("def job_blocks(text):\n"
                         '    """The blocks of each job."""\n'
                         "    return []\n\n\n"
                         "UNRELATED = 1\n"),
    "pkg/other.py": "import zz_blocks\n\nx = zz_blocks.job_blocks('')\n",
    DECLARED: ("from zz_blocks import job_blocks\n\n\n"
               "def parse_workflow_job_blocks(text):\n"
               '    """The new reading."""\n'
               "    return job_blocks(text)\n"),
}
TITLE = "A reader for workflow job blocks"
DESCRIPTION = "Read the workflow job blocks of ci.yml."


def _write(root, files):
    for rel, text in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path) or root, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def _repo():
    root = os.path.join(_harness.fixture_root("reuse-"), "repo")
    os.makedirs(root)
    _harness.git(root, "init", "-q")
    _write(root, _TRACKED)
    _harness.git(root, "add", "-A")
    _harness.git(root, "commit", "-q", "-m", "fixture")
    return root


def _named(result, name):
    return [c for c in result["candidates"] if c["name"] == name]


def _cases(check):
    root = _repo()
    try:
        _run_cases(check, root)
    finally:
        _harness.remove_tree(os.path.dirname(root))


def _run_cases(check, root):
    result = M.candidates(root, [DECLARED], TITLE, DESCRIPTION)
    check("ru0 the scan ran", result["error"] is None, repr(result["error"]))

    jobs = _named(result, "_workflow_jobs")
    check("ru1 _workflow_jobs in another module is a same-name reader at its file:line",
          [(c["kind"], c["file"], c["line"], c["doc"]) for c in jobs]
          == [("same-name", "pkg/gate.py", 4,
               "[(job id, lines)] under the top-level jobs: key.")], repr(jobs))

    helper = _named(result, "job_blocks")
    order = [c["name"] for c in result["candidates"]]
    check("ru2 an imported helper is already-called, listed once, and ranks "
          "above the same-name reader sharing as many terms",
          [(c["kind"], c["file"], c["line"]) for c in helper]
          == [("already-called", "pkg/zz_blocks.py", 1)]
          and bool(jobs) and len(helper[0]["shared"]) == len(jobs[0]["shared"]) == 2
          and order.index("job_blocks") < order.index("_workflow_jobs"),
          repr(order))

    check("ru3 a declared file's own def is never its own candidate",
          not [c for c in result["candidates"] if c["file"] == DECLARED]
          and not _named(result, "parse_workflow_job_blocks")
          and result["total"] == 2, repr(result["candidates"]))

    empty = M.candidates(root, [DECLARED], "Frobnicate quux", "Widen the gizmo.")
    check("ru4 an empty answer names the terms and files it searched",
          empty["error"] is None and empty["candidates"] == []
          and empty["total"] == 0 and empty["terms"] == ["frobnicate", "quux", "widen", "gizmo"]
          and empty["note"] and "frobnicate, quux, widen, gizmo" in empty["note"]
          and DECLARED in empty["note"] and "3 tracked .py file(s)" in empty["note"],
          repr(empty))

    def refuse_grep(argv, cwd):
        if argv[0] == "grep":
            return 128, "", "fatal: refused by the fixture"
        return M._impact.run_git(argv, cwd)
    failed = M.candidates(root, [DECLARED], TITLE, DESCRIPTION, git=refuse_grep)
    check("ru4b a failed git grep is an error, never an empty list",
          failed["error"] == "fatal: refused by the fixture" and failed["note"] is None,
          repr(failed))

    not_repo = os.path.join(os.path.dirname(root), "not-a-repo")
    os.makedirs(not_repo)
    bare = M.candidates(not_repo, [DECLARED], TITLE, DESCRIPTION)
    check("ru4c a directory git cannot read is an error, never an empty list",
          bare["error"] and bare["note"] is None and bare["candidates"] == [],
          repr(bare))

    capped = M.candidates(root, [DECLARED], TITLE, DESCRIPTION, cap=1)
    saved = M.CAP
    M.CAP = 1
    try:
        named_cap = M.candidates(root, [DECLARED], TITLE, DESCRIPTION)
    finally:
        M.CAP = saved
    check("ru5 past the cap the result keeps shown and total",
          (capped["shown"], capped["total"], len(capped["candidates"])) == (1, 2, 1)
          and (named_cap["shown"], named_cap["total"]) == (1, 2)
          and capped["candidates"][0]["name"] == "job_blocks",
          repr((capped["shown"], capped["total"], named_cap["shown"])))


def _term_cases(check):
    check("rt1 identifier words split, fold plurals and drop stop words; "
          "backticked names come first",
          M.subject_terms("parseWorkflowJobs", "the `_include_entries` of a CI file")
          == ["include", "entry", "parse", "workflow", "job"],
          repr(M.subject_terms("parseWorkflowJobs", "the `_include_entries` of a CI file")))
    check("rt2 text_names reads backticked names, not phrases or fences",
          M.text_names("`a.py:12` and `x y` and ```\n`z`\n``` `f()`") == ["a.py", "f"],
          repr(M.text_names("`a.py:12` and `x y` and ```\n`z`\n``` `f()`")))


def _selftest():
    def body(check):
        _term_cases(check)
        _cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__reuse.py --selftest\n")
    raise SystemExit(2)
