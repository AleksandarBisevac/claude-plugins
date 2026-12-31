#!/usr/bin/env python3
"""
The cases for `stamp-verification.py` — the door, not the arithmetic.

`test__tree_stamp.py` proves the identity fields and the three-word comparison
against a real repository, one moved thing at a time. What is left for the door is
everything a caller can get wrong, and everything the exit code promises.

- **Three answers need three exit codes.** `unestablished` sharing 0 makes an
  ungradeable comparison read as "unchanged", which is the false clean sheet the
  whole design refuses; sharing 1 makes it read as "the tree moved" and sends a
  reader to re-run work that may be perfectly current. `sv5` reads the map off the
  module's own verdict words, so a fourth verdict cannot be added without a code.
- **A stamp that cannot be READ is not a stamp that matched.** Every refusal here
  exits 2, and `sv13` is the case that asserts the one thing that must never
  happen: an unreadable stamp coming back 0.
- **The scope rides inside the stamp.** `compare` refuses a `--files`/`--task` of
  its own, because a comparison handed a second file set silently answers about a
  different question — which is the held-model-of-state failure this command was
  built for, reappearing inside the tool meant to catch it.
- **`--task` reads the plan.** A hand-typed file list beside a manifest is the
  same failure one step earlier, so the door takes the declared scope off the task
  and `sv8` asserts both routes reach the same digest.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import hashlib
import importlib.util
import inspect
import io
import json
import ntpath
import os
import posixpath
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types

import _harness                                   # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
import _output_lints  # noqa: E402  (the lint half, development code)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _tree_stamp                                 # noqa: E402
import _invariants                                 # noqa: E402
import _proc_group                                 # noqa: E402
import _runner_output                              # noqa: E402
import _filed_returns                              # noqa: E402
import _worktrees as _wt                           # noqa: E402

M = _loader.load_script("stamp-verification.py", modname="stamp_verification")
M_PLUGIN = _output.PLUGIN_ROOT


def _git(repo, *args):
    """A git command that must succeed, with the identity a fresh runner lacks."""
    _harness.git(None, *args,
                 prefix=("git", "-C", repo,
                         "-c", "user.email=fixture@example.invalid",
                         "-c", "user.name=fixture",
                         "-c", "commit.gpgsign=false"))


def _write(path, text):
    """`text` at `path` as UTF-8, whatever the locale: windows-latest's default
    is cp1252, which has no code for a jest bullet, and Python reads a source
    file it runs as UTF-8 either way."""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


# The one seeded repository this process copies for every case that asks for
# one: `{"root": path}` once `_seeded_repo` has built it.
_SEED_TEMPLATE = {}


def _seeded_repo(prefix):
    """A committed fixture repository with its line endings pinned in the
    REPOSITORY's own config. The helper drops every GIT_* variable before it
    calls git, the sweep's GIT_CONFIG_NOSYSTEM with them, so without the pin its
    git reads a system config this suite's git never saw - Git for Windows ships
    one setting core.autocrlf - and the two disagree about the bytes a
    checkout writes.

    Built ONCE per process and copied for each caller: the init, config, add
    and commit are the same git calls every time, and a copy of the
    finished repository - `.git` and all, file times kept - is the same
    repository at a fraction of the cost. Each copy is its own: nothing a case
    does to one reaches the template or another copy. Both live under
    `fixture_root`, so both are removed at exit through `remove_tree`."""
    template = _SEED_TEMPLATE.get("root")
    if template is None:
        template = _harness.fixture_root("stamp-seed-template-")
        _harness.git(None, "init", "-q", template, prefix=("git",))
        _git(template, "config", "core.autocrlf", "false")
        os.makedirs(os.path.join(template, "src"))
        _write(os.path.join(template, "src", "mine.py"), "v = 1\n")
        _git(template, "add", "src/mine.py")
        _git(template, "commit", "-q", "-m", "seed")
        _SEED_TEMPLATE["root"] = template
    root = _harness.fixture_root(prefix)
    shutil.copytree(template, root, symlinks=True, dirs_exist_ok=True)
    return root


def _run(argv, stdin_text=None, module=None):
    """`(code, text)` from one invocation of `module` (`M` when None), stderr
    silenced the way `run()` does.

    The door writes its refusals to stderr, so a case that only collected stdout
    would grade a refusal by its exit code alone and could not tell one refusal
    from another."""
    lines = []
    held = sys.stderr
    sys.stderr = io.StringIO()
    try:
        code = (M if module is None else module).main(
            argv, out=lines.append, stdin=io.StringIO(stdin_text or ""))
        errs = sys.stderr.getvalue()
    finally:
        sys.stderr = held
    return code, "\n".join(lines) + errs


MANIFEST = {
    "meta": {"version": 3, "repo": "fixture", "title": "fixture",
             "createdISO": "2026-01-01T00:00:00Z", "developmentBranch": "main",
             "branchPrefix": "audit", "gitRoot": ".",
             "buildCommands": {"test": "true"}},
    "phases": [{"id": "P1", "title": "one", "status": "in_progress",
                "tasks": [{"id": "P1.1", "title": "t", "status": "pending",
                           "files": ["src/mine.py"]},
                          {"id": "P1.2", "title": "u", "status": "pending",
                           "files": []}]}]}


# --- take: the stamp, and where its scope comes from --------------------------
def _take_cases(check):
    repo = _seeded_repo("stamp-door-take-")
    code, text = _run(["take", "--project", repo, "--files", "src/mine.py"])
    check("sv1 `take` exits 0 and prints the one line a report or a commit "
          "message carries - the token is the whole product, so a run that "
          "printed the fields and not the line would have produced nothing to "
          "carry: exit=%r" % (code,),
          code == 0 and _tree_stamp.STAMP_TOKEN in text)

    stamp, problem = _tree_stamp.parse_stamp(text)
    check("sv2 ...and what it printed parses back, which is the only property "
          "that makes the line worth printing: %r" % (problem,),
          problem is None and stamp.get("scope") == ["src/mine.py"])

    man_path = os.path.join(repo, "audit-plan.json")
    _write(man_path, json.dumps(MANIFEST))
    code_task, text_task = _run(["take", "--project", repo,
                                 "--manifest", man_path, "--task", "P1.1"])
    by_task, _p = _tree_stamp.parse_stamp(text_task)
    check("sv3 `--task` takes the declared scope OFF THE PLAN, and reaches the "
          "same digest a hand-typed list does. The hand-typed list is the held "
          "model of state this command is about, so the plan has to be a route: "
          "exit=%r" % (code_task,),
          code_task == 0
          and by_task.get("scope") == stamp.get("scope")
          and by_task.get("scopeDigest") == stamp.get("scopeDigest"))

    code_empty, text_empty = _run(["take", "--project", repo,
                                   "--manifest", man_path, "--task", "P1.2"])
    empty, _p2 = _tree_stamp.parse_stamp(text_empty)
    check("sv4 a task that declares NO files is a stamp with no scope digest and "
          "a sentence saying why - not an error, and not a digest over an empty "
          "list, which would compare equal across every such run and read as "
          "agreement: exit=%r" % (code_empty,),
          code_empty == 0 and empty.get("scope") == []
          and empty.get("scopeDigest") is None
          and "declares no files" in text_empty)

    both = _run(["take", "--project", repo, "--files", "src/mine.py",
                 "--manifest", man_path, "--task", "P1.1"])
    no_man = _run(["take", "--project", repo, "--task", "P1.1"])
    missing = _run(["take", "--project", repo, "--manifest", man_path,
                    "--task", "P9.9"])
    unread = _run(["take", "--project", repo, "--manifest",
                   os.path.join(repo, "nope.json"), "--task", "P1.1"])
    check("sv5 every way of naming the wrong work is a refusal with its own "
          "sentence and exit 2 - two scopes at once, a task with no manifest, a "
          "task that is not there (the message lists what is), and a manifest "
          "that will not read: %r"
          % ([c for c, _t in (both, no_man, missing, unread)],),
          [c for c, _t in (both, no_man, missing, unread)] == [2, 2, 2, 2]
          and "P1.1" in missing[1])


# --- compare: three answers, three exit codes ---------------------------------
def _compare_cases(check):
    repo = _seeded_repo("stamp-door-compare-")
    _code, taken = _run(["take", "--project", repo, "--files", "src/mine.py"])

    quiet_code, quiet_text = _run(["compare", "--project", repo], stdin_text=taken)
    check("sv6 THE ALLOW CASE: an untouched tree is `current` and exits 0, read "
          "off STDIN because a commit message or a report is what a caller "
          "already has in hand. A stamp that cried stale here would be ignored "
          "within a day: exit=%r" % (quiet_code,),
          quiet_code == 0 and _tree_stamp.CURRENT in quiet_text)

    _write(os.path.join(repo, "src", "mine.py"), "v = 2\n")
    stale_code, stale_text = _run(["compare", "--project", repo,
                                   "--stamp", taken])
    check("sv7 an edited tree is `stale`, exits 1, and NAMES the field that "
          "moved. 'Stale' with no cause sends the reader back to re-run "
          "everything: exit=%r" % (stale_code,),
          stale_code == M.E_STALE and _tree_stamp.STALE in stale_text
          and "scopeDigest" in stale_text)

    plain = _harness.fixture_root("stamp-door-nogit-")
    _dead_code, dead = _run(["take", "--project", plain])
    dead_code, dead_text = _run(["compare", "--project", plain], stdin_text=dead)
    check("sv8 THE THIRD ANSWER: a directory git cannot describe is "
          "`unestablished` on its OWN exit code, neither 0 nor 1. Sharing 0 "
          "would make an ungradeable comparison read as unchanged; sharing 1 "
          "would send a reader to re-run work that may be current: exit=%r"
          % (dead_code,),
          dead_code == M.E_UNESTABLISHED
          and _tree_stamp.UNESTABLISHED in dead_text
          and _tree_stamp.CURRENT not in dead_text.splitlines()[0])

    check("sv9 the three codes really are three, and every verdict the module "
          "declares has one - read off `_tree_stamp`'s own words, so a fourth "
          "verdict cannot be added and left sharing a neighbour's code: %r"
          % (M.EXIT_FOR,),
          set(M.EXIT_FOR) == set(_tree_stamp.VERDICT_HELP)
          and len(set(M.EXIT_FOR.values())) == len(M.EXIT_FOR)
          and M.EXIT_FOR[_tree_stamp.CURRENT] == 0)

    scoped = _run(["compare", "--project", repo, "--files", "src/mine.py"],
                  stdin_text=taken)
    tasked = _run(["compare", "--project", repo, "--task", "P1.1"],
                  stdin_text=taken)
    check("sv10 `compare` refuses a scope of its own. The scope rides inside the "
          "stamp, and a second one here would let the comparison answer about a "
          "different file set than the stamp was taken over - this command's own "
          "defect, reappearing inside it: %r"
          % ([c for c, _t in (scoped, tasked)],),
          [c for c, _t in (scoped, tasked)] == [2, 2])

    both_sources = _run(["compare", "--project", repo, "--stamp", taken,
                         "--stamp-file", os.path.join(repo, "nope.txt")])
    no_file = _run(["compare", "--project", repo, "--stamp-file",
                    os.path.join(repo, "nope.txt")])
    garbage = _run(["compare", "--project", repo], stdin_text="gates are green\n")
    check("sv13 A STAMP THAT CANNOT BE READ IS NOT A STAMP THAT MATCHED. Two "
          "sources, a file that is not there, and a document carrying no token "
          "all exit 2 - never 0, which is the one answer that would let the "
          "claim go on being cited: %r"
          % ([c for c, _t in (both_sources, no_file, garbage)],),
          [c for c, _t in (both_sources, no_file, garbage)] == [2, 2, 2])


# --- the content field at the door: the recorder's own writes left out --------
def _recorder_cases(check):
    repo = _seeded_repo("stamp-door-recorder-")
    man_path = os.path.join(repo, "audit-plan.json")
    other = os.path.join(repo, "other.txt")
    _write(man_path, json.dumps(MANIFEST))
    _write(other, "a sibling's in-flight edit\n")
    code, text = _run(["take", "--project", repo, "--manifest", man_path,
                       "--task", "P1.1"])
    stamp, problem = _tree_stamp.parse_stamp(text)
    line = _tree_stamp.format_stamp(stamp) if stamp else ""
    # The orchestrator's own bookkeeping, between the stamp and the compare.
    _write(man_path, json.dumps(MANIFEST, indent=1))
    kept_code, kept_text = _run(["compare", "--project", repo],
                                stdin_text=line)
    check("sv16 THE ALLOW CASE FOR THE CONTENT FIELD: a write to the plan the "
          "stamp names, after the stamp, still compares `current`. The stamp "
          "stores the manifest project-relative and `compare` derives the "
          "recorder's paths from it again; left in, every stamp would go stale "
          "on the orchestrator's next manifest write: take=%r problem=%r "
          "manifest=%r compare=%r"
          % (code, problem, (stamp or {}).get("manifest"), kept_code),
          code == 0 and problem is None
          and (stamp or {}).get("manifest") == "audit-plan.json"
          and kept_code == 0 and _tree_stamp.CURRENT in kept_text)

    _write(other, "the sibling rewrote it\n")
    moved_code, moved_text = _run(["compare", "--project", repo],
                                  stdin_text=line)
    check("sv17 ...and a rewrite of the undeclared dirty file beside it is "
          "`stale`, exit 1, with that path named once - the door reaches the "
          "same content field the module grades: exit=%r named=%r"
          % (moved_code, moved_text.count("moved: other.txt")),
          moved_code == M.E_STALE
          and moved_text.count("moved: other.txt") == 1)


def _nested_repo(prefix):
    """A committed repository whose PROJECT sits one directory under its git
    root: the plan, its shard, a journal and a file of source live under `app/`,
    with the project's own marker and config there, so the git root and the
    project are two directories. `(root, manifest path)`."""
    root = _seeded_repo(prefix)
    app = os.path.join(root, "app")
    audit = os.path.join(app, "docs", "audit")
    for where in (os.path.join(audit, "phases"), os.path.join(audit, "journal"),
                  os.path.join(app, "src"), os.path.join(app, ".claude")):
        os.makedirs(where)
    _write(os.path.join(app, ".claude", "audit.config.json"),
           json.dumps({"manifestPath": "docs/audit/audit-plan.json"}))
    index = {"meta": MANIFEST["meta"],
             "phases": [{"id": "P1", "shard": "phases/P1.json"}]}
    _write(os.path.join(audit, "audit-plan.json"), json.dumps(index))
    _write(os.path.join(audit, "phases", "P1.json"),
           json.dumps(MANIFEST["phases"][0]))
    _write(os.path.join(audit, "journal", "2026-10.a.jsonl"), "{}\n")
    _write(os.path.join(audit, "journal-notes.md"), "notes\n")
    # Not the bytes the git root's own `src/mine.py` holds, so a digest read at
    # the wrong level cannot equal the right one by coincidence.
    _write(os.path.join(app, "src", "mine.py"), "v = 7\n")
    _git(root, "add", "app")
    _git(root, "commit", "-q", "-m", "nested plan")
    return root, os.path.join(audit, "audit-plan.json")


def _nested_record_cases(check):
    root, man_path = _nested_repo("stamp-door-nested-")
    audit = os.path.join(root, "app", "docs", "audit")
    code, text = _run(["take", "--project", root, "--manifest", man_path,
                       "--files", "app/src/mine.py"])
    line = _tree_stamp.format_stamp(_tree_stamp.parse_stamp(text)[0] or {})
    # What a refresh or a journal append does to a member tree after the stamp.
    _write(os.path.join(audit, "journal", "2026-10.b.jsonl"), "{}\n")
    _write(os.path.join(audit, "journal", "2026-10.a.jsonl"), "{}\n{}\n")
    _write(os.path.join(audit, "phases", "P1.json"),
           json.dumps(dict(MANIFEST["phases"][0], status="done")))
    kept_code, kept_text = _run(["compare", "--project", root], stdin_text=line)
    real = os.path.realpath
    shared = _invariants.record_rels(
        real(man_path), None, real(os.path.join(root, "app")), real(root))
    excluded, _label, _note = M.recorder_exclusion(root, man_path)
    check("sv30 in a project nested under its git root, the stamp's record "
          "exclusion reads the shared git-root-relative record set, so a "
          "journal change in the member tree is not graded as the task's "
          "change (take=%r compare=%r excluded=%r shared=%r): %s"
          % (code, kept_code, excluded, shared, kept_text.strip()[:200]),
          code == 0 and kept_code == 0 and _tree_stamp.CURRENT in kept_text
          and excluded == sorted(shared) and "app/docs/audit/journal" in excluded)
    # The deny twin: a file BESIDE the journal and a source edit are work, so an
    # exclusion that swallowed `app/docs/audit` whole would read them as records.
    _write(os.path.join(audit, "journal-notes.md"), "changed\n")
    notes_code, notes_text = _run(["compare", "--project", root], stdin_text=line)
    check("sv31 ...and a change beside the journal, not under it, is still the "
          "task's: stale, exit 1, that path named once: exit=%r named=%r"
          % (notes_code, notes_text.count("moved: app/docs/audit/journal-notes.md")),
          notes_code == M.E_STALE
          and notes_text.count("moved: app/docs/audit/journal-notes.md") == 1)


NESTED_FILES_CLAUSE = ("in a project nested under its git root, take with --task "
                       "(project-relative files) digests the file under the "
                       "project directory, compare names it moved after an edit, "
                       "and red finds the task's test file under the project; a "
                       "project that is its git root stamps exactly as before")


def _nested_red_repo(prefix):
    """A repository whose project sits under `app/` and whose working tree holds
    a fix and its new test there, with the plan under the project and the task
    declaring PROJECT-relative files. `(root, manifest path)`."""
    root = _seeded_repo(prefix)
    app = os.path.join(root, "app")
    for where in (os.path.join(app, "src"), os.path.join(app, "tests"),
                  os.path.join(app, ".claude"),
                  os.path.join(app, "docs", "audit")):
        os.makedirs(where)
    _write(os.path.join(app, ".claude", "audit.config.json"),
           json.dumps({"manifestPath": "docs/audit/audit-plan.json"}))
    _write(os.path.join(app, "src", "mine.py"), "v = 1\n")
    _write(os.path.join(app, "tests", "test_mine.py"),
           _red_test("import mine", "mine.v >= 1", label="old1"))
    _git(root, "add", "app")
    _git(root, "commit", "-q", "-m", "nested seed")
    _write(os.path.join(app, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(app, "tests", "test_mine.py"),
           _red_test("import mine", "mine.v == 2"))
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["src/mine.py", "tests/test_mine.py"]
    task["tests"] = {"mode": "tdd", "add": ["tests/test_mine.py: v is two"]}
    man = os.path.join(app, "docs", "audit", "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _nested_files_cases(check):
    def clause(detail):
        return "%s (%s)" % (NESTED_FILES_CLAUSE, detail)

    root, man_path = _nested_repo("stamp-nested-files-")
    app = os.path.join(root, "app")
    code, text = _run(["take", "--project", root, "--manifest", man_path,
                       "--task", "P1.1", "--json"])
    try:
        taken = json.loads(text)
    except ValueError:
        taken = {}
    stamp = taken.get("stamp") or {}
    want, _b = _tree_stamp.scope_digest(root, ["app/src/mine.py"])
    wrong, _b = _tree_stamp.scope_digest(root, ["src/mine.py"])
    check(clause("sv35 take digests app/src/mine.py, the project's file, and not "
                 "the checkout top's src/mine.py: exit=%r scope=%r got=%r "
                 "want=%r top=%r" % (code, stamp.get("scope"),
                                     stamp.get("scopeDigest"), want, wrong)),
          code == 0 and want != wrong and stamp.get("scope") == ["app/src/mine.py"]
          and stamp.get("scopeDigest") == want)
    line = taken.get("line") or ""
    _write(os.path.join(app, "src", "mine.py"), "v = 8\n")
    c_code, c_text = _run(["compare", "--project", root], stdin_text=line)
    check(clause("sv36 after an edit to app/src/mine.py compare is stale, the "
                 "scope digest itself moved, and that checkout-relative path is "
                 "named once: exit=%r named=%r scopeMoved=%r"
                 % (c_code, c_text.count("moved: app/src/mine.py"),
                    "scopeDigest  moved" in c_text)),
          c_code == M.E_STALE and c_text.count("moved: app/src/mine.py") == 1
          and "scopeDigest  moved" in c_text)

    py = sys.executable
    red_root, red_man = _nested_red_repo("stamp-nested-red-")
    r_code, got = _red(red_root, red_man, [py, "app/tests/test_mine.py"])
    block = got.get("redFirst") or {}
    check(clause("sv37 red finds the task's test file under app/ and runs it: "
                 "exit=%r atHead=%r copied=%r block=%r note=%r"
                 % (r_code, got.get("atHead"), got.get("copied"), block,
                    got.get("note") or got.get("unparsed"))),
          r_code == M.E_PROVED and block.get("status") == "proved"
          and got.get("atHead") == ["app/src/mine.py"]
          and got.get("copied") == ["app/tests/test_mine.py"])

    # The mutation this twin is there for: a prefix applied everywhere. A project
    # that IS its git root has no offset, so --task and --files must agree.
    flat = _seeded_repo("stamp-flat-files-")
    flat_man = os.path.join(flat, "audit-plan.json")
    _write(flat_man, json.dumps(MANIFEST))
    by_task = _run(["take", "--project", flat, "--manifest", flat_man,
                    "--task", "P1.1", "--json"])[1]
    by_files = _run(["take", "--project", flat, "--manifest", flat_man,
                     "--files", "src/mine.py", "--json"])[1]
    t_stamp, f_stamp = (json.loads(by_task).get("stamp") or {},
                        json.loads(by_files).get("stamp") or {})
    keep = ("scope", "scopeDigest", "head", "manifest")
    check(clause("sv38 a project that is its git root stamps --task exactly as "
                 "--files: %r vs %r" % (dict((k, t_stamp.get(k)) for k in keep),
                                        dict((k, f_stamp.get(k)) for k in keep))),
          t_stamp.get("scope") == ["src/mine.py"] and t_stamp.get("scopeDigest")
          and all(t_stamp.get(k) == f_stamp.get(k) for k in keep))


class _Stub(object):
    """A bag of attributes standing in for a module the drive reads."""

    def __init__(self, **attrs):
        self.__dict__.update(attrs)


def _nested_drive_cases(check):
    """What the drive hands a member's tree when the project sits under its git
    root: the gate and the standing-approval digest read the project's own
    directory inside the checkout, where the declared files and the
    project-relative records are, and not the checkout's top."""
    root, man_path = _nested_repo("stamp-drive-nested-")
    app = os.path.join(root, "app")
    DP = _loader.load_script("drive-phase.py", modname="dp_for_nested")
    nested = {"project": app, "gitRoot": root}
    flat = {"project": root, "gitRoot": root}
    check("sv32 the member's project directory is the checkout's top for a "
          "project that IS the git root and the project's place under it for a "
          "nested one, and nothing for no tree: %r"
          % ((DP.member_project(nested, root), DP.member_project(flat, root),
              DP.member_project(nested, None)),),
          DP.member_project(nested, root) == os.path.join(root, "app")
          and DP.member_project(flat, root) == root
          and DP.member_project(nested, None) is None)
    seen = []
    DP.run_verb = lambda ctx, script, args, **kw: (seen.append((script, list(args)))
                                                 or (0, "", ""))
    DP.record_gate(dict(nested, manifest=man_path), {"id": "P1"}, {"id": "P1.1"},
                   tree=root)
    DP.record_gate(dict(flat, manifest=man_path), {"id": "P1"}, {"id": "P1.1"},
                   tree=root)
    DP.record_gate(dict(nested, manifest=man_path), {"id": "P1"}, {"id": "P1.1"})
    trees = [a[a.index("--tree") + 1] if "--tree" in a else None
             for _s, a in seen]
    check("sv33 the gate is measured in the project's directory inside the "
          "member's checkout - run-test-gate takes its --tree as where the "
          "project is - and with no --tree for no member: %r" % (trees,),
          trees == [os.path.join(root, "app"), root, None])

    task = {"id": "P1.1", "files": ["src/mine.py"]}
    entries = []
    fake_cfg = _Stub(
        standing_approval_across=lambda project, config=None: {
            "armed": True, "since": "then", "tree": project},
        standing_use_entry=lambda tid, pid, digest, approval: {"digest": digest})
    DP._journal_io = _Stub(
        read_all=lambda project: [],
        append_from_cli_why=lambda project, entry: (entries.append(entry)
                                                    or (True, None)))
    DP._loader = _Stub(load_hooks_config=lambda modname=None: fake_cfg)
    ctx = dict(nested, manifest=man_path, config={}, did=[])
    DP.standing_use(ctx, {"id": "P1"}, task, tree=root)
    want, _basis = _tree_stamp.scope_digest(app, ["src/mine.py"])
    wrong, _b = _tree_stamp.scope_digest(root, ["src/mine.py"])
    got = entries[0].get("digest") if entries else None
    check("sv34 the standing approval's scope digest is taken over the declared "
          "files where the project sits in the member's tree, so the digest "
          "names the file's bytes - at the checkout's top the same relative "
          "path is a file that is not there: got=%r want=%r top=%r did=%r"
          % (got, want, wrong, ctx["did"]),
          got is not None and got == want and want != wrong)

    real_cfg = _loader.load_hooks_config(modname="audit__config")
    shapes = (("standing_approval_across", (root,), {}),
              ("standing_approval_across", (root, {}), {}),
              ("standing_use_entry", ("P1.1", "P1", "d", {}), {}))
    unbound = []
    for name, args, kwargs in shapes:
        fn = getattr(real_cfg, name, None)
        try:
            inspect.signature(fn).bind(*args, **kwargs)
        except (TypeError, ValueError):
            unbound.append(name)
    check("sv34b the stub sv34 hands the drive is called the way the hooks' "
          "own _config takes it - both functions exist there and bind the "
          "drive's call shapes, so a stub cannot keep passing over a reader "
          "that was renamed: unbound=%r" % (unbound,),
          not unbound)


def _plan_repo(prefix):
    """A committed repository laid out the way the plugin writes one: a sharded
    plan at the default manifest path, its shard, a gate ledger under the
    evidence directory, a journal file, and a file merely NAMED like the
    evidence directory beside it."""
    repo = _seeded_repo(prefix)
    audit = os.path.join(repo, "docs", "audit")
    for sub in ("phases", "evidence", "journal"):
        os.makedirs(os.path.join(audit, sub))
    index = {"meta": MANIFEST["meta"],
             "phases": [{"id": "P1", "shard": "phases/P1.json"}]}
    _write(os.path.join(audit, "audit-plan.json"), json.dumps(index))
    _write(os.path.join(audit, "phases", "P1.json"),
           json.dumps(MANIFEST["phases"][0]))
    _write(os.path.join(audit, "evidence", "gates.jsonl"), "{}\n")
    _write(os.path.join(audit, "journal", "2026-10.jsonl"), "{}\n")
    _write(os.path.join(audit, "evidence-notes.md"), "notes\n")
    _git(repo, "add", "docs")
    _git(repo, "commit", "-q", "-m", "plan")
    return repo, os.path.join(audit, "audit-plan.json")


def _stamp_then(repo, man_path, mutate):
    """`(code, text)` of a compare against a stamp taken just before `mutate`."""
    _code, text = _run(["take", "--project", repo, "--manifest", man_path,
                        "--files", "src/mine.py"])
    mutate()
    return _run(["compare", "--project", repo], stdin_text=text)


def _recorder_dirty_cases(check):
    """The dirty digest at the door: what the plugin's own recorders write
    between a stamp and its comparison - a filed return, a recorded gate - is
    left out, and every other write still reads stale."""
    repo, man_path = _plan_repo("stamp-door-dirty-")
    audit = os.path.join(repo, "docs", "audit")

    def file_return():
        where = os.path.join(audit, "evidence", "returns", "P1.1")
        os.makedirs(where)
        _write(os.path.join(where, "20261008T000000Z.executor.json"), "{}\n")
    code, text = _stamp_then(repo, man_path, file_return)
    check("sv18 A FILED RETURN ALONE LEAVES THE STAMP CURRENT, exit 0: the "
          "return lands in the evidence directory's returns' folder, which the "
          "stamp's dirty digest leaves out the way its content field does: "
          "exit=%r %r" % (code, [ln for ln in text.splitlines()
                                 if "dirtyDigest" in ln]),
          code == 0 and _tree_stamp.CURRENT in text)

    def record_gate():
        with open(os.path.join(audit, "journal", "2026-10.jsonl"), "a") as fh:
            fh.write('{"row": 2}\n')
        _write(os.path.join(audit, "phases", "P1.json"),
               json.dumps(MANIFEST["phases"][0], indent=1))
        _write(man_path, json.dumps({"meta": MANIFEST["meta"], "phases": [
            {"id": "P1", "shard": "phases/P1.json"}]}, indent=1))
    code, text = _stamp_then(repo, man_path, record_gate)
    check("sv19 A RECORDED GATE ALONE LEAVES THE STAMP CURRENT, exit 0: a "
          "journal row, and the plan index and its shard rewritten - every "
          "path a recorded run writes: exit=%r %r"
          % (code, [ln for ln in text.splitlines() if "dirtyDigest" in ln]),
          code == 0 and _tree_stamp.CURRENT in text)

    def append_ledger_row():
        with open(os.path.join(audit, "evidence", "gates.jsonl"), "a") as fh:
            fh.write('{"row": 2}\n')
    code, text = _stamp_then(repo, man_path, append_ledger_row)
    check("sv19b ...BUT A ROW APPENDED TO A LEDGER FILE UNDER THE EVIDENCE "
          "DIRECTORY READS STALE, exit 1: no recorder writes there any more, "
          "so the stamp no longer leaves the directory out and a change to a "
          "frozen ledger is a change to the tree: exit=%r %r"
          % (code, [ln for ln in text.splitlines() if "moved" in ln]),
          code == M.E_STALE and "moved" in text)

    code, text = _stamp_then(
        repo, man_path,
        lambda: _write(os.path.join(repo, "src", "other.py"), "x = 1\n"))
    check("sv20 ...AND A SOURCE EDIT OUTSIDE THOSE PATHS STILL READS STALE, "
          "exit 1, on the dirty digest itself - an exclusion that swallowed "
          "every dirty line would pass sv18 and sv19 and fail here: exit=%r"
          % (code,),
          code == M.E_STALE and "dirtyDigest  moved" in text)

    code, text = _stamp_then(
        repo, man_path,
        lambda: _write(os.path.join(audit, "evidence-notes.md"), "edited\n"))
    check("sv21 THE OVER-FIRE TWIN: an edit to a file merely named like the "
          "evidence directory, beside it and not under it, reads stale on the "
          "dirty digest, exit 1: exit=%r" % (code,),
          code == M.E_STALE and "dirtyDigest  moved" in text)


# --- the machine-readable half and the command's own shape --------------------
def _shape_cases(check):
    repo = _seeded_repo("stamp-door-json-")
    code, text = _run(["take", "--project", repo, "--files", "src/mine.py",
                       "--json"])
    payload = json.loads(text)
    check("sv11 `take --json` carries the stamp, the full basis for every field, "
          "and the line to paste - a caller that got only the digests would have "
          "to re-derive the sentence that bounds them: exit=%r" % (code,),
          code == 0 and set(payload) == set(("stamp", "state", "line"))
          and payload["line"].startswith(_tree_stamp.STAMP_TOKEN)
          and all(payload["state"].get(key)
                  for _f, key, _l in _tree_stamp.FIELD_LIMIT))

    _cmp_code, cmp_text = _run(["compare", "--project", repo, "--json"],
                               stdin_text=payload["line"])
    verdict = json.loads(cmp_text)
    check("sv12 `compare --json` carries the verdict AND the per-field words it "
          "was assembled from, so a caller can act on which part moved rather "
          "than on the one word: %r" % (verdict["verdict"],),
          verdict["verdict"] == _tree_stamp.CURRENT
          and [e["field"] for e in verdict["fields"]]
          == list(_tree_stamp.IDENTITY_FIELDS))

    bad_verb = _run(["stamp"])
    check("sv14 a verb this command does not have is a usage error and not a "
          "silent default - guessing which of two actions was meant is the "
          "guess this whole command exists to stop: %r" % (bad_verb[0],),
          bad_verb[0] == M.E_USAGE)

    coverage = _output_lints.selftest_coverage()
    mine = ["scripts/governance/stamp-verification.py",
            "scripts/governance/_tree_stamp.py"]
    check("sv15 both new files are classified `covered` - a suite in tests/ and "
          "no inline one. Asked of `selftest_coverage()` rather than of the "
          "source text, because the classifier reads STRING LITERALS and a file "
          "explaining the rule in a comment would fail a grep while being "
          "perfectly compliant: %r"
          % ([name for name in mine if name not in coverage["covered"]],),
          all(name in coverage["covered"] for name in mine)
          and not [d for d in coverage["defects"] if any(n in d for n in mine)])


# --- red: a red-first proof in a throwaway tree, never in the shared one -------
# The test file a fixture task declares. It prints the house tally so the helper
# reads a count of collected cases; the literal is BUILT, because the tally is the
# contract CI greps for and a spelled one in a fixture reads as a suite of its own.
_TALLY = "%s: %d/%d cases " + "passed"
_PATH_LINE = ("sys.path.insert(0, os.path.join(os.path.dirname("
              "os.path.abspath(__file__)), '..', 'src'))")


def _house_test(imports, cases):
    """A house-style suite: one PASS/FAIL line per `(label, cond)` and the tally."""
    body = ["import os, sys", _PATH_LINE, imports, "results = []"]
    for label, cond in cases:
        body += ["ok = bool(%s)" % (cond,), "results.append(ok)",
                 "print('%%s %s' %% ('PASS' if ok else 'FAIL'))" % (label,)]
    body += ["n = sum(results)",
             "print(%r %% ('ALL PASS' if n == len(results) else 'SELFTEST FAILED',"
             " n, len(results)))" % (_TALLY,),
             "sys.exit(0 if n == len(results) else 1)"]
    return "\n".join(body) + "\n"


def _red_test(imports, cond, label="new1"):
    """A suite keeping HEAD's case `old1` beside the task's `label` - a red is
    measured against HEAD's own run, which refuses a comparison in which a
    case HEAD ran is gone."""
    if label == "old1":
        return _house_test(imports, [(label, cond)])
    return _house_test(imports, [("old1", "True"), (label, cond)])


def _red_repo(prefix, wt_test, extra=None, files=None, head_test=None):
    """A repository whose HEAD holds `v = 1` and a passing test (`head_test`, or
    one case `old1`), and whose working tree holds the fix (`v = 2`), `wt_test` as
    the task's new test, an untracked sibling file, and a manifest declaring the
    task."""
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tests"))
    _write(os.path.join(root, "tests", "test_mine.py"),
           head_test or _red_test("import mine", "mine.v >= 1", label="old1"))
    _git(root, "add", "tests/test_mine.py")
    _git(root, "commit", "-q", "-m", "test")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(root, "tests", "test_mine.py"), wt_test)
    _write(os.path.join(root, "notes.txt"), "a sibling's uncommitted work\n")
    for rel, text in (extra or {}).items():
        dst = os.path.join(root, *rel.split("/"))
        if not os.path.isdir(os.path.dirname(dst)):
            os.makedirs(os.path.dirname(dst))
        _write(dst, text)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = files or ["src/mine.py", "tests/test_mine.py"]
    task["tests"] = {"mode": "tdd", "add": ["tests/test_mine.py: v is two"]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _snapshot(root):
    """Every byte of the working tree outside `.git`, plus what git says about it."""
    files = {}
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                files[os.path.relpath(path, root)] = hashlib.sha256(
                    fh.read()).hexdigest()
    status = subprocess.run(["git", "-C", root, "status", "--porcelain", "-uall"],
                            stdout=subprocess.PIPE, universal_newlines=True).stdout
    return files, status, _worktrees(root)


def _worktrees(root):
    return subprocess.run(["git", "-C", root, "worktree", "list", "--porcelain"],
                          stdout=subprocess.PIPE, universal_newlines=True).stdout


def _lists(root, path):
    """Whether git's worktree list names `path`, compared as a path. git prints
    its own spelling - forward slashes and long names on Windows - so a
    substring test of a native path against the listing answers "absent" for a
    tree git lists, and an `x not in listing` assertion passes for nothing."""
    return any(_wt.same_tree(rec["path"], path)
               for rec in _wt.parse_list(_worktrees(root)))


def _sh_word(path):
    """`path` as one word of an `sh -c` script: quoted, so a space does not split
    it, and forward-slashed, so the POSIX shell Git for Windows runs does not
    read a backslash as an escape."""
    return shlex.quote(path.replace("\\", "/"))


def _red(root, man, cmd, *extra, module=None):
    code, text = _run(["red", "--project", root, "--manifest", man,
                       "--task", "P1.1", "--json"] + list(extra) + ["--"] + cmd,
                      module=module)
    try:
        return code, json.loads(text)
    except ValueError:
        return code, {"unparsed": text}


def _proof(root, man, cmd, key, *extra):
    """A real proof (`_red`) when `key` is None, else the shape judged from the
    runs recorded under `key` (`_judged`) - one call site for both, so a case
    names which it is by the key it passes."""
    if key is None:
        return _red(root, man, cmd, *extra)
    return _judged(root, man, cmd, key, *extra)


# --- a verdict shape, judged from the runs `red` recorded for it ---
# Many red-first cases here prove a SHAPE of verdict: HEAD's run prints this, the
# task's run prints that, and the judge credits the red or refuses it. Such a
# case builds its fixture repository exactly as before, real git and the HEAD
# contract kept, and runs `red` itself, in process (`_red`): its scope, its
# reading of HEAD, the deadline and held-back time, which runs it owes, the
# stubs it hands HEAD's run and the verdict are all `red`'s own code. Only the
# throwaway's git and the runs are stood in for - each run `red` starts is
# answered with the transcript recorded for that fixture in `_RECORDED` at the
# end of this file. What a RUN is - the throwaway, its resets, the isolated
# homes, each runner's own printing - is proved by the real proofs kept for
# every dialect, which the comment above `_RECORDED` names.
def _ran(record):
    """`red`'s record of one run that was made, from a recorded `(code, text)`,
    or None for a run it did not make."""
    if record is None:
        return None
    return {"code": record[0], "text": record[1], "problem": None, "seconds": 0.0}


def _unjudged(key, why):
    """Refuse to judge `_RECORDED[key]`, by raising: there is no exit to return
    that a check cannot read as the answer it wanted."""
    raise AssertionError("%s not judged: %s" % (key, why))


# The `_RECORDED` slot answering each run `red` starts, by the tag it starts
# the run under. A tag missing here is a run no record can answer.
_RECORDED_SLOT = {"baseline": "head", "task": "task", "second": "second",
                  "fix": "fix"}


def _judged(root, man, cmd, key, *extra, module=None):
    """`(exit, payload)` - `red`'s own exit and JSON payload for the fixture at
    `root`, `extra` passed as `red`'s own flags, with every run `red` starts
    answered from `_RECORDED[key]` instead of made. `module` is the
    stamp-verification module to drive, `M` when None.

    Stood in for, and nothing else: `_build_throwaway` builds no worktree,
    `_isolated_run` lays the run's files over with `red`'s own `_lay_over` and
    hands back the transcript recorded for the run's tag instead of running
    the command, `_remove_throwaway` removes the holder `red` made without
    asking git, `leftover_throwaways` lists none, and HEAD's commit id is not
    asked (the payload's `throwaway.head` says so). So the declared tests,
    `_at_head`, `head_tree`, the dependency plan, a sweep-shaped command's
    deadline and held-back time, the owed second and fix runs and the stubs
    are decided by `red` as it runs - a change to any of them reaches every
    judged case, where a copy of them here would have stayed green. With no
    throwaway checked out, the files the judge weighs a runner's module name
    against, beside the declared tests, are HEAD's alone.

    The payload gains `handed`: `{slot: {"rels", "stubs"}}`, the files `red`
    laid over and the files it stubbed for each run it started.

    A run `red` starts that the record lacks, one it starts twice, and a
    recorded run it never starts - a refusal of the scope included - are not
    judged: `_unjudged` raises, naming the key and the run. A raise rather
    than a returned value, because a value is only as loud as the check that
    reads it: an exit of None satisfies a check worded as a negation
    (`code != M.E_PROVED`), so a refusal returned would pass every such case.
    Raised, it fails the enclosing block under the block's name
    (`_harness.stage`) however its checks are worded, and a change to a
    decision that starts a run cannot leave standing a record that no longer
    describes what `red` does."""
    mod = M if module is None else module
    rec = _RECORDED[key]
    handed = {}
    real_git = mod._git
    lay_over = mod._lay_over

    def isolated_run(top, path, rels, _cmd, _deadline, _timeout, _env, _scratch,
                     tag, stubs=(), deps=None, texts=None, started=None):
        slot = _RECORDED_SLOT.get(tag)
        if slot is None or rec.get(slot) is None:
            _unjudged(key, "`red` starts the %s run, which the record lacks"
                      % (tag,))
        if slot in handed:
            _unjudged(key, "`red` starts the %s run twice" % (tag,))
        handed[slot] = {"rels": list(rels), "stubs": list(stubs)}
        return _ran(rec[slot]), lay_over(top, path, rels)

    def remove_throwaway(_top, holder, _path, wait=None, clock=None):
        return _harness.remove_tree(holder)

    def git(top, args, *rest, **kw):
        if list(args) == ["rev-parse", "HEAD"]:
            return 0, "not asked: judged from recorded runs"
        return real_git(top, args, *rest, **kw)

    seams = {"_isolated_run": isolated_run,
             "_build_throwaway": lambda _top, _path, _tests, timeout=None: ([], None),
             "_remove_throwaway": remove_throwaway,
             "leftover_throwaways": lambda _top, timeout=None: [],
             "_git": git}
    held = dict((name, getattr(mod, name)) for name in seams)
    try:
        for name, stand_in in seams.items():
            setattr(mod, name, stand_in)
        code, payload = _red(root, man, cmd, *extra, module=mod)
    finally:
        for name, real in held.items():
            setattr(mod, name, real)
    unmade = [slot for slot in ("head", "task", "second", "fix")
              if rec.get(slot) is not None and slot not in handed]
    if unmade:
        _unjudged(key, "the record holds the %s run, which `red` does not start "
                  "(exit %r: %s)" % (unmade[0], code,
                                     str(payload.get("note")
                                         or payload.get("unparsed"))[:300]))
    return code, dict(payload, handed=handed)


def _stubs_handed(got):
    """The stubs `red` handed HEAD's run in a `_judged` payload, or None when
    it started no such run."""
    return ((got.get("handed") or {}).get("head") or {}).get("stubs")


def _new_only_proved(code, got):
    """sr138's verdict over a `_judged` answer: proved, the basis naming the
    empty stubs, and `tests/test_new.py` - the file HEAD lacks - both the one
    the payload reports stubbed and the one `red` actually handed HEAD's run."""
    basis = (got.get("redFirst") or {}).get("basis", "")
    return (code == M.E_PROVED and "laid over as empty files" in basis
            and (got.get("baseline") or {}).get("stubbed") == ["tests/test_new.py"]
            and _stubs_handed(got) == ["tests/test_new.py"])


def _mutated_module(anchor, replacement, modname):
    """A fresh stamp-verification module compiled from its source with the one
    occurrence of `anchor` replaced by `replacement`. Raises when `anchor` is
    not there exactly once: a rewrite that never applied leaves the copy
    identical to `M`, and a case judging it would read the real code as the
    rewritten one."""
    with open(M.__file__, encoding="utf-8") as fh:
        source = fh.read()
    if source.count(anchor) != 1:
        raise AssertionError("the rewrite's anchor is in stamp-verification.py "
                             "%d times, not once: %r" % (source.count(anchor), anchor))
    mod = types.ModuleType(modname)
    mod.__file__ = M.__file__
    exec(compile(source.replace(anchor, replacement), M.__file__, "exec"),
         mod.__dict__)
    return mod


# --- clock bounds: the helper's own figure, a witness, or a ladder ---
# A bound a slower runner can exhaust turns a correct helper red on a loaded
# machine, and moving it higher only moves the machine that trips it. So every
# clock bound here is one of five things: the helper's own figure, since a
# runner that cannot finish a read inside the deadline the helper gives a whole
# proof cannot make a proof at all, and a case asking that much asks no more of
# the runner than the helper does; the block timeout the sweep hands down
# (`_harness.stage_timeout()`), sized from the recorded costs, as a child's
# hang detector; a deadline polled against, which ends the moment the awaited
# thing happens; a fake clock; or a ladder of deadlines whose
# tries each report through a witness file whether they reached what the case
# judges, the next rung grown from what the last try measured, with no top
# below the longest deadline the helper accepts. A literal clock figure is
# none of these, so `sk1` reads this file for every one and fails one that
# `_CLOCK_LITERALS_JUDGED` does not answer for.
_AMPLE_DEADLINE = M.DEFAULT_TIMEOUT
# The ladder's first rung; a runner too slow for it climbs.
_FIRST_RUNG = 6


def _next_rung(deadline, partial_after=None):
    """The deadline the try after one at `deadline` that did not reach its
    witness gets, or None when `deadline` was already the ceiling.

    At least double the last; when that try reached a partial witness
    `partial_after` seconds in, at least three times that plus the task run's
    hold, since what is left to reach costs about what the try spent getting
    there, twice over. Capped at `M.MAX_TIMEOUT`, the longest `--timeout` the
    helper accepts: a runner that cannot reach the witness inside it cannot
    make such a proof under the helper at all."""
    if deadline >= M.MAX_TIMEOUT:
        return None
    grown = 2 * deadline
    if partial_after is not None:
        grown = max(grown, int(3 * partial_after + _FIRST_HOLD) + 1)
    return min(grown, M.MAX_TIMEOUT)


def _ladder(attempt, first=_FIRST_RUNG):
    """`[try]` - `attempt(deadline)` once per rung from `first`, until a try
    says `reached` or the ceiling's try is made. A try is a dict carrying
    `reached` and, when it saw one, `partial_after`."""
    tries, deadline = [], first
    while deadline is not None:
        tries.append(attempt(deadline))
        if tries[-1]["reached"]:
            break
        deadline = _next_rung(deadline, tries[-1].get("partial_after"))
    return tries


def _beating_source(witness, then="beat"):
    """Python source that stamps `start` in `witness`, writes its pid to
    `pid`, and then appends a heartbeat to `then` until it is killed, so it
    can only end at a deadline, however fast the runner is."""
    return "\n".join([
        "import os, time",
        "W = %r" % (witness,),
        "def mark(name, mode='w', text=None):",
        "    with open(os.path.join(W, name), mode) as fh:",
        "        fh.write((text or repr(time.time())) + '\\n')",
        "mark('pid', text=str(os.getpid()))",
        "mark('start')",
        "while True:",
        "    mark(%r, 'a')" % (then,),
        "    time.sleep(%r)" % (_BEAT,)]) + "\n"


def _witness_size(witness, name):
    """The byte size of a witness file, 0 when there is none."""
    try:
        return os.path.getsize(os.path.join(witness, name))
    except OSError:
        return 0


def _witness_times(witness, name):
    """Every COMPLETE line of a witness file as a time, in order."""
    try:
        with open(os.path.join(witness, name), encoding="utf-8") as fh:
            lines = fh.read().split("\n")[:-1]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(float(line))
        except ValueError:
            continue
    return out


def _frozen_git_timeouts(call):
    """`(answer, [timeout])` - `call(deadline)` with the helper's clock read
    frozen at one moment and the timeout of every git call recorded.

    Frozen, the time a call has left is exactly the deadline's distance from
    that moment however slow the runner, so each timeout is compared with it
    for equality rather than against a window a slow runner's git could
    outlast. The deadline is the helper's default, so the git calls it times
    get as long as they would in a real proof, and a timeout that ignores the
    deadline - git's own default, or any constant - is told from it. The
    moment is a whole second, so the deadline's distance from it is exact."""
    frozen = float(int(time.time()))
    real_git, real_left = M._git, M._left
    calls = []

    def recording(where, args, timeout=None, **kwargs):
        calls.append(timeout)
        if timeout is None:
            return real_git(where, args, **kwargs)
        return real_git(where, args, timeout=timeout, **kwargs)
    M._git = recording
    M._left = lambda deadline: int(deadline - frozen)
    try:
        answer = call(frozen + _AMPLE_DEADLINE)
    finally:
        M._git, M._left = real_git, real_left
    return answer, calls


def _ticking(step=0.1):
    """A fake clock that moves `step` each time it is read, so a wait it
    measures is a count of reads, never the runner's speed."""
    now = [0.0]

    def clock():
        now[0] += step
        return now[0]
    return clock


def _clock_literals(source):
    """`[(function, shape)]` - every literal clock figure `source` holds, by
    the function holding it (`<module>` for a module constant).

    THE SHAPES: `time.time()` plus or minus a number; a `timeout=` keyword
    given a number; a `--timeout` argument followed by a literal; a
    `time.sleep` of a number; and a module-level name bound to a number or a
    tuple of numbers. WHAT IT CANNOT SEE: a figure passed positionally to a
    function that uses it as a clock, a figure built at run time, and a
    figure inside source text handed to a child, which is a string here."""
    tree = ast.parse(source)
    found = []

    def number(node):
        return isinstance(node, ast.Constant) and not isinstance(node.value, bool) \
            and isinstance(node.value, (int, float))

    def is_now(node):
        return isinstance(node, ast.Call) and not node.args \
            and isinstance(node.func, ast.Attribute) and node.func.attr == "time" \
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "time"

    def walk(node, where):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef,
                                                     ast.AsyncFunctionDef)) else where
            if isinstance(child, ast.BinOp) and is_now(child.left) \
                    and number(child.right) \
                    and isinstance(child.op, (ast.Add, ast.Sub)):
                found.append((where, "time.time() %s %r" % (
                    "+" if isinstance(child.op, ast.Add) else "-", child.right.value)))
            if isinstance(child, ast.Call):
                found.extend((where, "timeout=%r" % (k.value.value,))
                             for k in child.keywords
                             if k.arg == "timeout" and number(k.value))
                args = child.args
                found.extend((where, "--timeout %s" % (b.value,))
                             for a, b in zip(args, args[1:])
                             if isinstance(a, ast.Constant) and a.value == "--timeout"
                             and isinstance(b, ast.Constant))
                if isinstance(child.func, ast.Attribute) and child.func.attr == "sleep" \
                        and args and number(args[0]):
                    found.append((where, "time.sleep(%r)" % (args[0].value,)))
            walk(child, inner)

    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            value = node.value
            items = value.elts if isinstance(value, ast.Tuple) else [value]
            if items and all(number(v) for v in items):
                found.append(("<module>", "%s = %s" % (node.targets[0].id,
                                                       _literal_text(value))))
    walk(tree, "<module>")
    return found


def _literal_text(value):
    """A number, or a tuple of them, as source text."""
    if isinstance(value, ast.Tuple):
        return "(%s)" % (", ".join(repr(v.value) for v in value.elts),)
    return repr(value.value)


def _leg_cases(check, proved):
    """The payload's `legs` and `run.seconds`: what each run of a proof cost,
    and which run was not made. `proved` is a payload of a red proof."""
    py = sys.executable
    legs = proved.get("legs")
    legs = legs if isinstance(legs, list) else []
    by_name = dict((l.get("leg"), l) for l in legs if isinstance(l, dict))
    check("sr4l a proof that shows the red records each leg it made - baseline, "
          "task, fix, in that order - with its own seconds, and `run.seconds` is "
          "the task leg's: %r" % (legs,),
          [l.get("leg") for l in legs] == ["baseline", "task", "fix"]
          and all(l.get("ran") is True and isinstance(l.get("seconds"), float)
                  and "why" not in l for l in legs)
          and (proved.get("run") or {}).get("seconds")
          == by_name.get("task", {}).get("seconds"))
    # THE OTHER DIRECTION: a leg that was not made says so and why, rather than
    # reading as a zero - a record that listed only the legs that ran, or gave
    # the missing one 0.0 seconds, would pass the case above.
    root, man = _red_repo("stamp-red-legs-", _red_test("import mine", "True"))
    code, got = _red(root, man, [py, "tests/test_mine.py"])
    legs_n = got.get("legs") if isinstance(got.get("legs"), list) else []
    fix = dict((l.get("leg"), l) for l in legs_n if isinstance(l, dict)).get("fix", {})
    check("sr4n a proof whose task run is green makes no fix run, and its `legs` "
          "names the fix leg as not run with the reason, seconds None: "
          "exit=%r %r" % (code, legs_n),
          code != M.E_PROVED
          and [l.get("leg") for l in legs_n] == ["baseline", "task", "fix"]
          and fix.get("ran") is False and fix.get("seconds") is None
          and isinstance(fix.get("why"), str) and fix["why"].strip()
          and all(l.get("ran") is True for l in legs_n[:2])
          and isinstance((got.get("run") or {}).get("seconds"), float))


def _red_cases(check):
    py = sys.executable
    root, man = _red_repo("stamp-red-", _red_test("import mine", "mine.v == 2"))
    shared = subprocess.run([py, "tests/test_mine.py"], cwd=root,
                            stdout=subprocess.DEVNULL).returncode
    before = _snapshot(root)
    code, got = _red(root, man, [py, "tests/test_mine.py"])
    after = _snapshot(root)
    block = got.get("redFirst") or {}
    check("sr1 a test that fails on HEAD's implementation is `proved`, in the "
          "shape the executor's return already carries - status, basis, at - "
          "and the basis names the command, its exit and the tally it read. The "
          "same test PASSES in the shared tree (exit %r there), so a helper that "
          "ran it there would come back green: exit=%r %r"
          % (shared, code, block),
          shared == 0 and code == M.E_PROVED and got.get("verdict") == "red"
          and block.get("status") == "proved"
          and set(block) == set(("status", "basis", "at"))
          and "tests/test_mine.py" in block.get("basis", "")
          and "exited 1" in block.get("basis", "")
          and "SELFTEST FAILED" in block.get("basis", ""))
    check("sr2 the SHARED tree is byte-identical after the run - every file "
          "outside `.git`, the untracked sibling included, git's own status, and "
          "the worktree list: %r"
          % (sorted(set(before[0].items()) ^ set(after[0].items())),),
          before == after and "notes.txt" in after[0])
    tw = got.get("throwaway") or {}
    check("sr3 the throwaway tree is REMOVED, and that is proved rather than "
          "assumed: the path it names is gone from disk and from git's worktree "
          "list: %r" % (tw,),
          tw.get("path") and tw.get("removed") is True
          and not os.path.exists(tw["path"])
          and not _lists(root, tw["path"]))
    check("sr4 the throwaway held HEAD's implementation and the working tree's "
          "test, split on what the task declares, and says which was which: %r"
          % ((got.get("atHead"), got.get("copied")),),
          got.get("atHead") == ["src/mine.py"]
          and got.get("copied") == ["tests/test_mine.py"]
          and len(str(tw.get("head") or "")) >= 7)
    _leg_cases(check, got)

    check("sr4p the payload names the labels the suite printed, from the run that "
          "shows the work whole (the fix run), so `drive-phase.py submit` can grade "
          "a returned case id against them: %r" % (got.get("printed"),),
          got.get("printed") == ["old1", "new1"])

    root_g, man_g = _red_repo("stamp-red-green-",
                              _red_test("import mine", "mine.v >= 1"))
    code_g, got_g = _red(root_g, man_g, [py, "tests/test_mine.py"])
    check("sr5 a test that PASSES without the fix is not red: exit %r, no "
          "`redFirst` block to paste, and a sentence saying the test proves "
          "nothing yet - never a word the record would take as a proof: %r"
          % (M.E_NOT_RED, (code_g, got_g.get("verdict"), got_g.get("redFirst"))),
          code_g == M.E_NOT_RED and got_g.get("verdict") == "green"
          and got_g.get("redFirst") is None and got_g.get("note")
          and (got_g.get("throwaway") or {}).get("removed") is True)

    new_files = ["src/mine.py", "src/newmod.py", "tests/test_mine.py"]
    root_c, man_c = _red_repo(
        "stamp-red-collect-",
        _red_test("from newmod import helper_fn", "helper_fn() == 2"),
        extra={"src/newmod.py": "def helper_fn():\n    return 2\n"},
        files=new_files)
    code_c, got_c = _red(root_c, man_c, [py, "tests/test_mine.py"])
    block_c = got_c.get("redFirst") or {}
    check("sr6 a compile or collection error - here the module the test imports "
          "does not exist at HEAD, and no case ran - is `could-not-prove`, not "
          "`proved`: exit=%r %r" % (code_c, block_c),
          code_c == M.E_CANNOT_PROVE
          and got_c.get("verdict") == "collection-error"
          and block_c.get("status") == "could-not-prove"
          and "no test" in block_c.get("basis", ""))
    root_x, man_x = _red_repo(
        "stamp-red-introduces-redhead-",
        _red_test("from newmod import helper_fn", "helper_fn() == 2"),
        extra={"src/newmod.py": "def helper_fn():\n    return 2\n"},
        files=new_files,
        head_test=_house_test("import mine", [("old1", "mine.v == 5")]))
    code_x, got_x = _red(root_x, man_x, [py, "tests/test_mine.py"],
                         "--introduces", "newmod")
    check("sr141 --introduces requires the same green baseline: HEAD's own tests "
          "red on HEAD's code leave even an introduced symbol could-not-prove: "
          "exit=%r %r" % (code_x, (got_x.get("redFirst") or {}).get("basis", "")[:240]),
          code_x == M.E_CANNOT_PROVE
          and "narrow" in (got_x.get("redFirst") or {}).get("basis", ""))
    code_i, got_i = _red(root_c, man_c, [py, "tests/test_mine.py"],
                         "--introduces", "newmod")
    block_i = got_i.get("redFirst") or {}
    check("sr7 ...unless the task INTRODUCES the symbol: named by --introduces, "
          "absent from every declared implementation file at HEAD, present in the "
          "working tree's copy, and named by the run's own output. Then the "
          "error is the absence the test asserts, and it is `proved` with those "
          "three observations as its basis: exit=%r %r" % (code_i, block_i),
          code_i == M.E_PROVED and block_i.get("status") == "proved"
          and "introduces" in block_i.get("basis", "")
          and "src/newmod.py" in block_i.get("basis", ""))
    code_h, got_h = _red(root_c, man_c, [py, "tests/test_mine.py"],
                         "--introduces", "mine")
    check("sr8 ...and a symbol HEAD already has is not introduced by this task, "
          "whatever the flag says, so the error stays `could-not-prove` and the "
          "basis says where HEAD carries it: exit=%r %r"
          % (code_h, got_h.get("redFirst")),
          code_h == M.E_CANNOT_PROVE
          and (got_h.get("redFirst") or {}).get("status") == "could-not-prove"
          and "src/mine.py" in (got_h.get("redFirst") or {}).get("basis", ""))

    # The sleeping run alone is given a short timeout; the build and the
    # resets keep the helper's own deadline, so the run is started on every
    # runner and it is the run that times out, in `_run_in`'s own teardown.
    sleeper = [py, "-c", "import time; time.sleep(30)"]
    real_run_in = M._run_in

    def run_on_its_floor(path, cmd, timeout, env, started=None):
        if cmd != sleeper:
            return real_run_in(path, cmd, timeout, env, started=started)
        return real_run_in(path, cmd, timeout=1, env=env, started=started)
    M._run_in = run_on_its_floor
    try:
        code_t, got_t = _red(root, man, sleeper)
    finally:
        M._run_in = real_run_in
    code_n, got_n = _red(root, man, ["no-such-binary-for-a-red-run"])
    check("sr9 a run that outlives its own timeout, and a command that cannot "
          "start, are `could-not-prove` with the reason as basis - and the "
          "throwaway is removed on both paths, because the removal sits in a "
          "`finally`: %r"
          % ([(c, (g.get("redFirst") or {}).get("status"),
               (g.get("throwaway") or {}).get("removed"))
              for c, g in ((code_t, got_t), (code_n, got_n))],),
          all(c == M.E_CANNOT_PROVE
              and (g.get("redFirst") or {}).get("status") == "could-not-prove"
              and (g.get("throwaway") or {}).get("removed") is True
              and not os.path.exists((g.get("throwaway") or {}).get("path") or "")
              for c, g in ((code_t, got_t), (code_n, got_n)))
          and "timed out" in (got_t.get("redFirst") or {}).get("basis", ""))
    basis_t = (got_t.get("redFirst") or {}).get("basis", "")
    check("sr222 ...and that timed-out run's basis is `_run_in`'s own: the run "
          "started, outlived its timeout, and its process group was torn down "
          "and confirmed - not a deadline spent before the run began: %r"
          % (basis_t[:240],),
          "the run timed out after 1 s and its process group was torn down;"
          in basis_t
          and "(not confirmed)" not in basis_t)

    held = _worktrees(root)
    code_s, _t = _run(["red", "--project", root, "--manifest", man, "--task",
                       "P1.1", "--", py, os.path.join(root, "tests",
                                                      "test_mine.py")])
    check("sr10 a command that names the SHARED tree by path is refused before "
          "anything is built - it would run the shared files and grade the fix, "
          "not HEAD: exit=%r" % (code_s,),
          code_s == M.E_USAGE and _worktrees(root) == held)

    no_cmd = _run(["red", "--project", root, "--manifest", man, "--task", "P1.1"])
    take_cmd = _run(["take", "--project", root, "--", py])
    no_task = _run(["red", "--project", root, "--", py, "tests/test_mine.py"])
    root_x, man_x = _red_repo("stamp-red-notest-",
                              _red_test("import mine", "mine.v == 2"),
                              files=["src/mine.py"])
    no_tests = _run(["red", "--project", root_x, "--manifest", man_x, "--task",
                     "P1.1", "--", py, "tests/test_mine.py"])
    check("sr11 every way of asking for a red that cannot be graded is a usage "
          "error: no command, a command given to `take`, no task, and a task "
          "declaring no test file - a throwaway holding only HEAD would prove "
          "nothing about this task's test: %r"
          % ([c for c, _t2 in (no_cmd, take_cmd, no_task, no_tests)],),
          [c for c, _t2 in (no_cmd, take_cmd, no_task, no_tests)]
          == [M.E_USAGE] * 4
          and "test file" in no_tests[1])

    script = os.path.join(M_PLUGIN, "scripts", "governance",
                          "stamp-verification.py")
    as_cmd = subprocess.run([py, script, "red", "--project", root, "--manifest",
                             man, "--task", "P1.1", "--json", "--", py,
                             "tests/test_mine.py", "--selftest"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True)
    check("sr15 a test command carrying `--selftest` after `--` is the RED RUN'S "
          "flag, not this command's: run as a command, the helper still builds "
          "the throwaway and proves the red rather than answering its own "
          "migrated-suite notice with exit 0: exit=%r %r"
          % (as_cmd.returncode, as_cmd.stdout[:160]),
          as_cmd.returncode == M.E_PROVED and '"verdict": "red"' in as_cmd.stdout)

    with open(os.path.join(M_PLUGIN, "schema", "audit-plan.schema.json"),
              "r", encoding="utf-8") as fh:
        enum = (json.load(fh)["$defs"]["redFirst"]["properties"]["status"]
                ["enum"])
    check("sr12 every word the helper writes is a word the schema declares - the "
          "enum is the one source, and a helper printing a word the record "
          "refuses would hand the executor an unrecordable block: %r"
          % (sorted(M.RED_WORDS),),
          set(M.RED_WORDS) <= set(enum) and M.RED_WORDS)


def _tally_cases(check):
    def house(body):
        held = sys.stdout
        sys.stdout = io.StringIO()
        held_err = sys.stderr
        sys.stderr = io.StringIO()
        try:
            code = _harness.run(body)
            return code, sys.stdout.getvalue()
        finally:
            sys.stdout = held
            sys.stderr = held_err

    def failing(chk):
        chk("x1 asserts", False)

    def escaping(chk):
        _harness.stage(chk, "x-build", lambda c: {}["missing"])

    shapes = [
        ("house assertion", house(failing)),
        ("house escape", house(escaping)),
        ("pytest failed", (1, "FAILED t.py::test_x - assert 1 == 2\n"
                                  "===== 1 failed, 2 passed in 0.12s =====\n")),
        ("pytest error", (2, "=== 1 error in 0.30s ===\n")),
        ("pytest none", (5, "collected 0 items\n\n=== no tests ran in 0.01s ===\n")),
        ("unittest failure", (1, "Ran 3 tests in 0.001s\n\nFAILED (failures=1)\n")),
        ("unittest error", (1, "Ran 1 test in 0.001s\n\nFAILED (errors=1)\n")),
        ("bare traceback", (1, "Traceback (most recent call last):\n"
                               "ModuleNotFoundError: No module named 'x'\n")),
        ("no tally", (1, "the runner stopped\n")),
    ]
    got = dict((name, M.classify_run(code, text)[0]) for name, (code, text) in shapes)
    want = {"house assertion": "red", "house escape": "collection-error",
            "pytest failed": "red", "pytest error": "collection-error",
            "pytest none": "collection-error", "unittest failure": "red",
            "unittest error": "collection-error",
            "bare traceback": "collection-error", "no tally": "no-tally"}
    check("sr13 the verdict reads a TALLY, and `red` needs at least one test "
          "collected and an assertion failing: a house suite whose only failure "
          "is a block that raised while being built, a pytest error with nothing "
          "failed, zero collected and a bare traceback are none of them red. The "
          "house shapes come from the real harness, so the helper cannot drift "
          "from what a suite actually prints: %r"
          % (dict((k, v) for k, v in got.items() if want[k] != v),),
          got == want)
    check("sr14 THE ALLOW CASE for sr13: a green run is `green` whatever it "
          "prints - exit 0 is never read as a red by a tally that happens to "
          "contain the word failed: %r"
          % (M.classify_run(0, "== 0 failed, 3 passed in 0.1s ==\n")[0],),
          M.classify_run(0, "== 0 failed, 3 passed in 0.1s ==\n")[0] == "green")


# --- the review's findings, each as the case that went red --------------------
# Real pytest output, captured from `pytest -q` and `pytest` over one file holding
# a passing test, an assertion and a body TypeError - a hand-written shape is the
# parser's own assumption, so the shapes come from the runner.
_PYTEST_Q = (
    "..F.F\n"
    "=========================== short test summary info ============================\n"
    "FAILED test_a.py::test_assert - assert 1 == 2\n"
    "FAILED test_a.py::test_type - TypeError: unsupported operand type(s) for +: '...\n"
    "2 failed, 1 passed in 0.01s\n")
_PYTEST_FULL = _PYTEST_Q.replace(
    "2 failed, 1 passed in 0.01s\n",
    "========================= 2 failed, 1 passed in 0.01s ==========================\n")
_PYTEST_TYPE_ONLY = (
    "=========================== short test summary info ============================\n"
    "FAILED test_a.py::test_type - TypeError: unsupported operand type(s) for +: '...\n"
    "1 failed in 0.01s\n")


def _introduces_cases(check):
    py = sys.executable
    files = ["src/mine.py", "src/newmod.py", "tests/test_mine.py"]
    newmod = {"src/newmod.py": "def helper_fn():\n    return 2\n"}
    root, man = _red_repo(
        "stamp-red-syntax-",
        _red_test("from newmod import helper_fn", "helper_fn() == 2 )"),
        extra=newmod, files=files)
    code, got = _judged(root, man, [py, "tests/test_mine.py"], "sr16",
                        "--introduces", "helper_fn")
    block = got.get("redFirst") or {}
    check("sr16 a test broken by a SyntaxError WITH the fix present is not a "
          "proved red under --introduces: the error is the test's, it survives "
          "the fix, and syntax errors never qualify: exit=%r %r" % (code, block),
          code == M.E_CANNOT_PROVE and block.get("status") == "could-not-prove")

    root_i, man_i = _red_repo(
        "stamp-red-intro-",
        _red_test("from newmod import helper_fn", "helper_fn() == 2"),
        extra=newmod, files=files)
    empty = _run(["red", "--project", root_i, "--manifest", man_i, "--task",
                  "P1.1", "--introduces", "", "--", py, "tests/test_mine.py"])
    dotted = _run(["red", "--project", root_i, "--manifest", man_i, "--task",
                   "P1.1", "--introduces", "new mod", "--", py,
                   "tests/test_mine.py"])
    check("sr17 a symbol that is not identifier-shaped is refused before anything "
          "runs - the empty string is a substring of every output: %r"
          % ([empty[0], dotted[0]],),
          [empty[0], dotted[0]] == [M.E_USAGE, M.E_USAGE])
    code_s, got_s = _judged(root_i, man_i, [py, "tests/test_mine.py"], "sr18.0",
                            "--introduces", "newm")
    code_o, got_o = _judged(root_i, man_i, [py, "tests/test_mine.py"], "sr18.1",
                            "--introduces", "helper_fn")
    check("sr18 the final error must name THE symbol, whole, as the runtime "
          "quotes it: a substring of the missing name is not it, and neither is "
          "another symbol the task adds when the error names its module: "
          "exit=%r/%r %r"
          % (code_s, code_o, (got_o.get("redFirst") or {}).get("basis", "")[-120:]),
          [code_s, code_o] == [M.E_CANNOT_PROVE, M.E_CANNOT_PROVE]
          and (got_s.get("redFirst") or {}).get("status") == "could-not-prove"
          and (got_o.get("redFirst") or {}).get("status") == "could-not-prove")
    code_p, got_p = _red(root_i, man_i, [py, "tests/test_mine.py"],
                         "--introduces", "newmod")
    basis = (got_p.get("redFirst") or {}).get("basis", "")
    check("sr19 ...and the qualifying case is decided by a SECOND run with the "
          "working tree's implementation copied in, in which the error is gone - "
          "the basis says both runs: exit=%r %r" % (code_p, basis),
          code_p == M.E_PROVED and "second run" in basis
          and "ModuleNotFoundError" in basis)

    root_k, man_k = _red_repo(
        "stamp-red-stays-",
        _red_test("from newmod import helper_fn\nimport nothere_mod",
                  "helper_fn() == 2"),
        extra=newmod, files=files)
    code_k, got_k = _judged(root_k, man_k, [py, "tests/test_mine.py"], "sr20",
                            "--introduces", "newmod")
    check("sr20 an import error that the fix does NOT remove is not the task's: "
          "with the working tree's implementation copied in the run still fails "
          "to import, so it stays could-not-prove: exit=%r %r"
          % (code_k, (got_k.get("redFirst") or {}).get("basis", "")[-160:]),
          code_k == M.E_CANNOT_PROVE)


def _directory_scope_cases(check):
    """A declared DIRECTORY holding the fix is laid over the fix tree like the
    files under it (the shape of a task declaring `ui/report-css`)."""
    py = sys.executable
    for n, spelling in (("sr205", "src"), ("sr206", "src/")):
        root, man = _red_repo(n + "-dir-", _red_test("import mine", "mine.v == 2"),
                              files=[spelling, "tests/test_mine.py"])
        code, got = _red(root, man, [py, "tests/test_mine.py"])
        block = got.get("redFirst") or {}
        check("%s a task declaring the DIRECTORY %r that holds its fix gets a "
              "red from HEAD and a green from the fix tree, not could-not-prove "
              "- the directory's files are laid over, not skipped: exit=%r %r"
              % (n, spelling, code, block),
              code == M.E_PROVED and block.get("status") == "proved")
    # The deny twin: a declared directory that does NOT hold the fix must stay
    # unproved, so a layer-over that copied the whole tree would be caught.
    root_o, man_o = _red_repo("sr207-dir-other-",
                              _red_test("import mine", "mine.v == 2"),
                              extra={"docs/readme.txt": "unrelated\n"},
                              files=["docs", "tests/test_mine.py"])
    code_o, got_o = _red(root_o, man_o, [py, "tests/test_mine.py"])
    check("sr207 a declared directory that does not hold the fix is not "
          "credited with it: the fix tree stays at HEAD's code and the red is "
          "not proved: exit=%r %r" % (code_o, got_o.get("redFirst")),
          code_o != M.E_PROVED
          and (got_o.get("redFirst") or {}).get("status") != "proved")


# --- a test-support module, and which run the labels are read from ---
# A support module is code under a test directory that no runner collects as a
# suite: suites import it. When HEAD already has one and the task edits it, the
# edit may be the work the new cases test - laid over HEAD, it hands the red
# run the helper the new case calls, and that run passes on the task's own
# work. So a red run that passes with it laid over is made again with HEAD's
# copy.
_SUPPORT_HEAD = "def old():\n    return 1\n"
_SUPPORT_WT = _SUPPORT_HEAD + "\n\ndef doubled(n):\n    return n * 2\n"


def _support_suite(cases):
    return _house_test("import mine\nimport _support", cases)


def _support_module_cases(check):
    py = sys.executable
    old = [("old1", "_support.old() == 1")]
    # The case asserts on the helper alone, so only the support module decides
    # it: with the task's copy laid over HEAD it passes there, and the helper
    # would answer "not red".
    new = [("new1", "getattr(_support, 'doubled', lambda n: None)(2) == 4")]
    root, man = _tree_repo(
        "stamp-red-sr223-",
        {"tests/_support.py": _SUPPORT_HEAD, "tests/test_mine.py": _support_suite(old)},
        {"tests/_support.py": _SUPPORT_WT,
         "tests/test_mine.py": _support_suite(old + new)},
        ["tests/test_mine.py", "tests/_support.py"])
    code, got = _red(root, man, [py, "tests/test_mine.py"])
    block = got.get("redFirst") or {}
    check("sr223 a task adding a helper to a test-support module HEAD already has, "
          "and a suite case calling it, is red at HEAD and green with the work: the "
          "red run passing with the task's copy laid over is made again with HEAD's "
          "copy, the module is laid over in the run that shows the fix, and the "
          "payload reads that run's labels: "
          "exit=%r %r printed=%r from=%r note=%r"
          % (code, block.get("basis", "")[:300], got.get("printed"),
             got.get("printedFrom"), got.get("note")),
          code == M.E_PROVED and block.get("status") == "proved"
          and "new1" in block.get("basis", "")
          and "made again with HEAD's copy" in block.get("basis", "")
          and got.get("supportAtHead") == ["tests/_support.py"]
          and got.get("printed") == ["old1", "new1"]
          and got.get("printedFrom") == "fix")

    # The allow twin for a support module HEAD has: the new case calls the
    # helper the task adds AND asserts the fixed value, so the run with the
    # task's copy laid over is red on HEAD's implementation. That red is the
    # implementation's - the run with the fix differs from it only there - and
    # is credited as it always was, with nothing held. A helper that held every
    # support module HEAD has at HEAD's copy goes red here: the case would stop
    # on the missing helper, not on its assertion.
    calls = [("new1", "_support.doubled(mine.v) == 4")]
    root_n, man_n = _tree_repo(
        "stamp-red-sr226-",
        {"tests/_support.py": _SUPPORT_HEAD, "tests/test_mine.py": _support_suite(old)},
        {"tests/_support.py": _SUPPORT_WT,
         "tests/test_mine.py": _support_suite(old + calls)},
        ["tests/test_mine.py", "tests/_support.py"])
    code_n, got_n = _red(root_n, man_n, [py, "tests/test_mine.py"])
    block_n = got_n.get("redFirst") or {}
    check("sr226 ALLOW: a support module HEAD has, laid over in the red run, whose "
          "new helper the case needs while its red is the implementation's, is "
          "proved on the case's assertion with no support module held: "
          "exit=%r %r held=%r"
          % (code_n, block_n.get("basis", "")[:300] or got_n.get("note"),
             got_n.get("supportAtHead")),
          code_n == M.E_PROVED and block_n.get("status") == "proved"
          and "new1" in block_n.get("basis", "")
          and "AttributeError" not in block_n.get("basis", "")
          and "test-support" not in block_n.get("basis", "")
          and got_n.get("supportAtHead") == [])

    # The other direction: a support module NEW in the task has no HEAD copy to
    # keep, so it is laid over in the red run as before - held back, the new
    # suite would die importing it and the red would be an import error, not the
    # case's own assertion. A helper that held back every support module goes
    # red here.
    fresh = _house_test("import mine\nimport _fresh",
                        [("old1", "True"), ("new1", "_fresh.two() == mine.v")])
    root_f, man_f = _tree_repo(
        "stamp-red-sr224-", {"tests/test_mine.py": _red_test(
            "import mine", "mine.v >= 1", label="old1")},
        {"tests/_fresh.py": "def two():\n    return 2\n", "tests/test_mine.py": fresh},
        ["tests/test_mine.py", "tests/_fresh.py"])
    code_f, got_f = _red(root_f, man_f, [py, "tests/test_mine.py"])
    block_f = got_f.get("redFirst") or {}
    check("sr224 ALLOW: a support module the task ADDS is laid over HEAD in the red "
          "run, so the new case fails on its own assertion against HEAD's code "
          "rather than on importing a module HEAD lacks: exit=%r %r"
          % (code_f, block_f.get("basis", "")[:300] or got_f.get("note")),
          code_f == M.E_PROVED and block_f.get("status") == "proved"
          and "new1" in block_f.get("basis", "")
          and "ModuleNotFoundError" not in block_f.get("basis", ""))

    # An introduced-symbol proof: HEAD's run dies importing a module the task
    # adds, so it prints no label at all, and every tests.add id is bound only
    # by the labels of the run that holds the work.
    files = ["src/mine.py", "src/newmod.py", "tests/test_mine.py"]
    root_i, man_i = _red_repo(
        "stamp-red-sr225-",
        _red_test("from newmod import helper_fn", "helper_fn() == 2"),
        extra={"src/newmod.py": "def helper_fn():\n    return 2\n"}, files=files)
    code_i, got_i = _red(root_i, man_i, [py, "tests/test_mine.py"],
                         "--introduces", "newmod")
    task = {"tests": {"add": ["tests/test_mine.py: v is two"]}}
    gaps = _filed_returns.case_binding_gaps(task, ["new1"], got_i.get("printed"))
    check("sr225 an introduced-symbol proof whose HEAD run crashes before any case "
          "binds every tests.add id: the payload's labels come from the run that "
          "holds the work, never the HEAD run that printed none, and the payload "
          "names the run it read - the second run, as no fix run is made on "
          "this route: exit=%r printed=%r from=%r gaps=%r"
          % (code_i, got_i.get("printed"), got_i.get("printedFrom"), gaps),
          code_i == M.E_PROVED and got_i.get("printed") == ["old1", "new1"]
          and got_i.get("printedFrom") == "second" and gaps == [])


def _sandbox_words_cases(check):
    """The sandbox description lands in the committed shard, so it names the
    project root and the home directory by role, never by machine path."""
    home = os.path.expanduser("~")
    plan = {"source": os.path.join(home, "work", "proj"), "linked": ["node_modules"],
            "kind": M.LINK_SYMLINK, "skipped": [],
            "npmrc": ["the user's .npmrc in the home directory dropped"]}
    words = M.deps_clause(plan)
    check("sr208 the sandbox description names no absolute project path, no home "
          "directory and spells no ~ shorthand, yet still names the linked "
          "entry: %s" % (words[:400],),
          plan["source"] not in words and home not in words and "~" not in words
          and "node_modules" in words and "project root" in words)
    fake_home = tempfile.mkdtemp(prefix="sr209-home-")
    saved = dict((k, os.environ.get(k)) for k in ("HOME", "USERPROFILE"))
    try:
        _write(os.path.join(fake_home, ".npmrc"), "fund=false\n")
        os.environ["HOME"] = os.environ["USERPROFILE"] = fake_home
        said = M._npmrc_state(fake_home, time.time() + _AMPLE_DEADLINE)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _harness.remove_tree(fake_home)
    check("sr209 the sentence about a user .npmrc spells no ~ and no machine "
          "path: %r" % (said,),
          any("home directory" in w and "dropped" in w for w in said)
          and not any("~" in w or fake_home in w for w in said))


# How long a killed writer's witness is watched for a write that would mean it
# survived: this many of the longest gaps it showed between its own writes
# while it lived, and never under the floor. Only a survivor writes at all, so
# these decide how surely one is seen, never whether a killed writer passes.
_QUIET_GAPS = 10
_QUIET_FLOOR = 1.0


def _quiet_wait(witness, name):
    """The watch `_QUIET_GAPS` and `_QUIET_FLOOR` size for one witness file,
    read off the gaps between the start stamp and the writes after it."""
    times = _witness_times(witness, "start") + _witness_times(witness, name)
    gaps = [b - a for a, b in zip(times, times[1:])]
    return max(_QUIET_FLOOR, _QUIET_GAPS * max(gaps or [0.0]))


def _stop_survivor(witness):
    """Kill the writer whose pid `witness` names - called only once its
    witness grew after the helper returned, so the pid is a live process's."""
    try:
        with open(os.path.join(witness, "pid"), encoding="utf-8") as fh:
            pid = int(fh.read().strip() or "0")
        if pid > 0:
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass


def _grandchild_tries(py, root, man):
    """One `red` per rung of `_ladder` over a command that starts a grandchild
    and then waits to be killed. The grandchild stamps its start and beats
    until it is killed, so a try reached it when the start stamp exists; once
    the helper returns, the beat file is watched for `_quiet_wait` and any
    growth is a grandchild that outlived the group kill."""
    marks = _harness.fixture_root("stamp-red-marks-")

    def attempt(deadline):
        here = os.path.join(marks, "try-%d" % (deadline,))
        os.makedirs(here)
        spawn = ("import subprocess, sys, time\n"
                 "subprocess.Popen([sys.executable, '-c', %r])\n"
                 "while True:\n    time.sleep(1)\n" % (_beating_source(here),))
        code, got = _red(root, man, [py, "-c", spawn], "--timeout", str(deadline))
        held = _witness_size(here, "beat")
        time.sleep(_quiet_wait(here, "beat"))
        survived = _witness_size(here, "beat") > held
        if survived:
            _stop_survivor(here)
        return {"deadline": deadline, "exit": code,
                "removed": (got.get("throwaway") or {}).get("removed"),
                "start": _witness_time(here, "start"), "survived": survived,
                "reached": _witness_time(here, "start") is not None}
    return _ladder(attempt)


def _process_cases(check):
    py = sys.executable
    root, man = _red_repo("stamp-red-proc-", _red_test("import mine", "mine.v == 2"))
    check("sr21 the default timeout stays under the host's Bash limit, so the "
          "helper's own timeout fires - and its `finally` runs - before the host "
          "kills it: %r < %r" % (M.DEFAULT_TIMEOUT, M.HOST_BASH_LIMIT),
          M.DEFAULT_TIMEOUT < M.HOST_BASH_LIMIT)

    tries = _grandchild_tries(py, root, man)
    check("sr22 a timeout kills the run's whole process GROUP: a grandchild the "
          "test runner started - seen running - writes nothing after the helper "
          "returns, on a rung that reached it and on every rung before: %r"
          % (tries,),
          tries[-1]["reached"]
          and all(t["exit"] == M.E_CANNOT_PROVE and t["removed"] is True
                  and not t["survived"] for t in tries))

    leftover = os.path.join(_harness.fixture_root("stamp-red-left-"),
                            M.THROWAWAY_PREFIX + "stale", "tree")
    _git(root, "worktree", "add", "--detach", "--quiet", leftover, "HEAD")
    code_l, got_l = _red(root, man, [py, "tests/test_mine.py"])
    check("sr24 a throwaway an earlier run could not remove (SIGKILL cannot be "
          "caught) is REPORTED by name, and never pruned - it may be another "
          "run's, still going: %r" % (got_l.get("leftovers"),),
          [_wt.same_tree(x["path"], leftover)
           for x in got_l.get("leftovers") or []] == [True]
          and _lists(root, leftover)
          and code_l == M.E_PROVED)
    _git(root, "worktree", "remove", "--force", leftover)

    # A leftover is LEFT BEHIND only when no live process holds it: a sibling's
    # `red` running now registers a throwaway exactly like one SIGKILL stranded.
    states = {}
    for label, pid in (("dead", 2 ** 22 + 12345), ("live", os.getpid())):
        holder = os.path.join(_harness.fixture_root("stamp-red-held-"),
                              M.THROWAWAY_PREFIX + label)
        tree = os.path.join(holder, "tree")
        _git(root, "worktree", "add", "--detach", "--quiet", tree, "HEAD")
        with open(os.path.join(holder, M.OWNER_FILE), "w", encoding="utf-8") as fh:
            json.dump({"pid": pid}, fh)
        states[label] = tree
    _code_h, got_h = _red(root, man, [py, "tests/test_mine.py"])
    by = dict((os.path.realpath(x["path"]), x["state"])
              for x in got_h.get("leftovers") or [])
    check("sr31 a registered throwaway whose owning process is gone is `left "
          "behind`; one whose owner is alive is `running`, never called left "
          "behind: %r" % (by,),
          by.get(os.path.realpath(states["dead"])) == "left-behind"
          and by.get(os.path.realpath(states["live"])) == "running")
    for tree in states.values():
        _git(root, "worktree", "remove", "--force", tree)


# --- a signal mid-run: the throwaway is still removed ---
# How long a case waits for the nested `red` to reach its command: as long as
# the nested helper keeps going. A nested run inside a red-first proof's own
# throwaway, on a loaded machine, takes far longer than a run in the shared
# tree to reach its command, so the wait is polled against and ends the moment
# the mark appears or the helper exits; the host's own limit is the outer
# bound, since a helper still running past it is one the host kills too.
START_DEADLINE = M.HOST_BASH_LIMIT
# How long the SIGKILL case waits, between its two reads of the pids the held
# command wrote, for a run started just before the kill to write its own.
_LATE_PID_WAIT = 0.5
# How long a helper may take, from the signal to its exit, to tear down every
# leg's process group and remove its throwaways. A helper that waited for a
# leg it did not tear down would end only at that leg's own deadline.
_TEARDOWN_BOUND = 120.0


def _await_mark(path, seconds, poll=0.05, running=None):
    """Whether `path` exists within `seconds`, polled every `poll`, giving up
    early once `running()` says the process that would write it has ended."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if os.path.exists(path):
            return True
        if running is not None and not running():
            break
        time.sleep(poll)
    return os.path.exists(path)


def _signal_mid_run(root, man, marks, tag, sig, delay=0.0, wait_s=START_DEADLINE):
    """`{"started", "code", "left", "out"}` - a nested `red` whose command
    sleeps `delay` seconds, then writes its pid to a mark and holds until it
    is killed; `sig` is sent once the mark is seen, or once the helper has
    ended or `wait_s` runs out without it."""
    py = sys.executable
    script = os.path.join(_output.PLUGIN_ROOT, "scripts", "governance",
                          "stamp-verification.py")
    mark = os.path.join(marks, tag + "-started")
    # Every run of the command appends its pid to `pids` - the baseline and
    # task legs both run it, at once - and writes the mark. The pid is written
    # beside the mark, under a name of its own run's, and renamed onto it, so a
    # mark seen always carries one run's whole pid.
    pids = mark + ".pids"
    hold = ("import os, time\ntime.sleep(%r)\n"
            "with open(%r, 'a') as fh:\n    fh.write('%%d\\n' %% os.getpid())\n"
            "part = %r + '.%%d.part' %% os.getpid()\n"
            "with open(part, 'w') as fh:\n    fh.write(str(os.getpid()))\n"
            "os.replace(part, %r)\nwhile True:\n    time.sleep(1)\n"
            % (delay, pids, mark, mark))
    proc = subprocess.Popen([py, script, "red", "--project", root, "--manifest",
                             man, "--task", "P1.1", "--json", "--", py, "-c", hold],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            universal_newlines=True)
    started = _await_mark(mark, wait_s, running=lambda: proc.poll() is None)
    signalled = time.time()
    if proc.poll() is None:
        proc.send_signal(sig)
    # The helper's teardown is bounded by its own budget, which fits inside
    # the host's limit; a helper still going past that limit is a fault the
    # host would see too, not a slow runner.
    out, _e = proc.communicate(timeout=M.HOST_BASH_LIMIT)
    ended_after = time.time() - signalled
    # Which runs of the command are still alive once the helper has ended -
    # read before any is stopped here, so a teardown that missed one shows.
    alive = [pid for pid in _held_pids(pids) if _pid_running(pid)]
    if started and sig == getattr(signal, "SIGKILL", None):
        # A SIGKILL'd helper tears nothing down, so every run of its command
        # is still holding - both legs' - and each is stopped here rather
        # than left to outlive the case. Read twice, apart, because a run
        # the helper started just before the kill may write its pid late.
        for _pass in range(2):
            for pid in _held_pids(pids):
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass
            time.sleep(_LATE_PID_WAIT)
    return {"started": started, "code": proc.returncode,
            "left": _throwaways_of(root), "out": out, "alive": alive,
            "pids": _held_pids(pids), "ended_after": ended_after}


def _held_pids(path):
    """The pids the held command's runs appended to `path`, or [] when none
    did."""
    try:
        with open(path, encoding="utf-8") as fh:
            return [int(ln) for ln in fh.read().split("\n")[:-1] if ln.strip()]
    except (OSError, ValueError):
        return []


def _pid_running(pid):
    """Whether `pid` names a live process. A run the helper tore down was
    waited for by it, so it is gone, not a zombie."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _throwaways_of(root):
    """The throwaways git's worktree list names for `root`: a tree whose
    HOLDER carries the throwaway prefix, never `root` itself. A substring test
    of the whole line read the fixture repository as a throwaway whenever the
    temp directory it was built in lay inside one - which is every run of this
    suite inside a red-first proof's own throwaway."""
    return [rec["path"] for rec in _wt.parse_list(_worktrees(root))
            if not _wt.same_tree(rec["path"], root)
            and os.path.basename(os.path.dirname(rec["path"].rstrip("/\\")))
            .startswith(M.THROWAWAY_PREFIX)]


def _removal_holds(got):
    """sr23's assertion: the signal turned into an exception, the `finally`
    ran, and git's worktree list names no throwaway."""
    return got["left"] == [] and got["code"] == M.E_CANNOT_PROVE


def _drop_leftovers(root, left):
    """Remove what a killed `red` stranded: each worktree and its holder. The
    holder carries git objects, which are read-only (Windows will not unlink
    them), so it goes through `remove_tree`; the holders it could not remove
    are returned, never swallowed."""
    stuck = []
    for tree in left:
        _git(root, "worktree", "remove", "--force", tree)
        holder = os.path.dirname(tree)
        if not _harness.remove_tree(holder):
            stuck.append(holder)
    return stuck


def _sigterm_cases(check):
    """A SIGTERM mid-run still removes the throwaway - read only once the
    nested run has reached its command; a run that never got there is a case
    that could not run, never a failed removal."""
    inner = os.path.join(_harness.fixture_root(M.THROWAWAY_PREFIX + "outer-"), "tree")
    os.makedirs(inner)
    _git(inner, "init", "-q")
    _write(os.path.join(inner, "a.txt"), "a\n")
    _git(inner, "add", "a.txt")
    _git(inner, "commit", "-q", "-m", "a")
    before = _throwaways_of(inner)
    stray = os.path.join(_harness.fixture_root(M.THROWAWAY_PREFIX + "held-"), "tree")
    _git(inner, "worktree", "add", "--detach", "--quiet", stray, "HEAD")
    after = _throwaways_of(inner)
    _git(inner, "worktree", "remove", "--force", stray)
    check("sr23d a repository that itself lies inside a throwaway - as this "
          "suite's fixtures do in a red-first proof - is not read as a "
          "throwaway left behind, and one registered beside it still is: "
          "%r then %r" % (before, after),
          before == [] and len(after) == 1 and _wt.same_tree(after[0], stray))
    if not hasattr(signal, "SIGTERM") or os.name == "nt":
        for cid in ("sr23", "sr23b", "sr23c"):
            _harness.skip(check, "%s a signal mid-run" % (cid,), "posix",
                          "no POSIX SIGTERM delivery on this platform")
        return
    root, man = _red_repo("stamp-red-term-", _red_test("import mine", "mine.v == 2"))
    marks = _harness.fixture_root("stamp-red-term-marks-")
    got = _signal_mid_run(root, man, marks, "term", signal.SIGTERM)
    label = ("sr23 SIGTERM mid-run still removes the throwaway: the signal is "
             "turned into an exception, so the `finally` runs, and nothing is "
             "left in git's worktree list")
    if not got["started"]:
        _harness.could_not_run(check, label, "the nested `red` ended, or ran "
                               "past the host's %ds limit, without reaching its "
                               "command: exit=%r %r"
                               % (START_DEADLINE, got["code"], got["out"][-200:]))
    else:
        check("%s: exit=%r left=%r %r" % (label, got["code"], got["left"],
                                         got["out"][-200:]), _removal_holds(got))
    # The baseline and task legs run the held command at once, the baseline on
    # a thread the signal does not reach: both process groups are torn down.
    label5 = ("cl5 SIGTERM mid-run tears down the process group of EVERY leg "
              "running - the baseline's, run on a thread of its own, as well as "
              "the task's - so no run of the command outlives the helper")
    if not got["started"]:
        _harness.could_not_run(check, label5, "the nested `red` never reached "
                               "its command: exit=%r" % (got["code"],))
    else:
        # The bound is what tells a teardown from a wait: a helper that joined
        # the baseline's thread without stopping its run would still end with
        # nothing alive, at that run's own deadline.
        check("%s: pids %r, alive after the helper ended %r, %.1fs from the "
              "signal to its exit" % (label5, got["pids"], got["alive"],
                                      got["ended_after"]),
              len(got["pids"]) >= 1 and got["alive"] == []
              and got["ended_after"] < _TEARDOWN_BOUND
              and _TEARDOWN_BOUND < M.DEFAULT_TIMEOUT)
    slow = _signal_mid_run(root, man, marks, "slow", signal.SIGTERM, delay=12.0)
    check("sr23b a nested run that reaches its command only after the fixed "
          "window sr23 once waited is still waited for, and its removal "
          "asserted: started=%r exit=%r left=%r"
          % (slow["started"], slow["code"], slow["left"]),
          slow["started"] and _removal_holds(slow))
    killed = _signal_mid_run(root, man, marks, "kill", signal.SIGKILL)
    stuck = _drop_leftovers(root, killed["left"])
    check("sr23c ...and a removal that leaves a throwaway still FAILS sr23's "
          "assertion: a SIGKILL, which no `finally` survives, strands one: "
          "started=%r exit=%r left=%r not removed afterwards=%r"
          % (killed["started"], killed["code"], killed["left"], stuck),
          killed["started"] and killed["left"] != [] and stuck == []
          and not _removal_holds(killed))


def _own_case_cases(check):
    py = sys.executable
    two = _house_test("import mine", [("old1", "mine.v == 2"), ("new1", "True")])
    root, man = _red_repo("stamp-red-own-", two)
    code, got = _red(root, man, [py, "tests/test_mine.py"])
    said = json.dumps(got.get("redFirst") or got.get("note"))
    check("sr25 an EXISTING case edited to fail, while the task's new case "
          "passes, proves: against a green baseline the red comes from the "
          "task's own edit, and the basis names it: exit=%r %s" % (code, said[:240]),
          code == M.E_PROVED and "old1" in said)
    code_c, got_c = _red(root, man, [py, "tests/test_mine.py"], "--case", "zz9")
    check("sr26 --case names the task's own case, and a red whose failing cases "
          "do not include it is not proved: exit=%r" % (code_c,),
          code_c != M.E_PROVED)
    root_n, man_n = _red_repo("stamp-red-named-",
                              _red_test("import mine", "mine.v == 2"))
    code_n, got_n = _red(root_n, man_n, [py, "tests/test_mine.py"])
    check("sr27 a proved red NAMES the failing case it rests on: %r"
          % ((got_n.get("redFirst") or {}).get("basis"),),
          code_n == M.E_PROVED
          and "new1" in (got_n.get("redFirst") or {}).get("basis", ""))

    got = dict((name, M.classify_run(1, text)[0]) for name, text in (
        ("pytest -q", _PYTEST_Q), ("pytest", _PYTEST_FULL),
        ("pytest body TypeError", _PYTEST_TYPE_ONLY)))
    fails = M.failing_cases(_PYTEST_Q)
    check("sr28 pytest -q's unframed summary is a tally (it read as no-tally), a "
          "body TypeError is not an assertion failure, and each failing node is "
          "named with whether it asserted: %r %r" % (got, fails),
          got == {"pytest -q": "red", "pytest": "red",
                  "pytest body TypeError": "collection-error"}
          and [(f["id"], f["assertion"]) for f in fails]
          == [("test_assert", True), ("test_type", False)])


def _seeded_repo_cases(check):
    """The fixture every git-backed case starts from: one committed file, the
    line-ending pin in the repository's own config, and a private copy per
    caller. The docstring states what the helper does without a figure that
    the code would have to keep matching."""
    first = _seeded_repo("stamp-seed-a-")
    second = _seeded_repo("stamp-seed-b-")
    pin = _harness.git(None, "-C", first, "config", "--local", "core.autocrlf",
                       prefix=("git",)).strip()
    log = _harness.git(None, "-C", first, "log", "--format=%s",
                       prefix=("git",)).split()
    tracked = _harness.git(None, "-C", first, "ls-files",
                           prefix=("git",)).split()
    marker = os.path.join(first, "only-in-first.txt")
    _write(marker, "x\n")
    doc = _seeded_repo.__doc__ or ""
    counted = re.findall(
        r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+git\s+calls",
        doc, re.IGNORECASE)
    check("ssr1 the seeded repository holds the single seed commit with its "
          "one tracked file and the line-ending pin in its own config, and a "
          "file added to one copy is absent from the next: pin=%r log=%r "
          "tracked=%r" % (pin, log, tracked),
          pin == "false" and log == ["seed"] and tracked == ["src/mine.py"]
          and not os.path.exists(os.path.join(second, "only-in-first.txt")))
    check("ssr2 the helper's docstring says what it does without writing a "
          "number of git calls: counted=%r" % (counted,),
          bool(doc) and not counted)


def _env_cases(check):
    py = sys.executable
    root, man = _red_repo("stamp-red-env-", _red_test("import mine", "mine.v >= 1"))
    mark = os.path.join(_harness.fixture_root("stamp-red-envmark-"), "env.json")
    probe = ("import json, os\njson.dump(sorted(os.environ), open(%r, 'w'))\n"
             % (mark,))
    # Values OUTSIDE the shared root for the named variables: they go because of
    # what they are - a redirection of git or of Python's import path - and not
    # because they happen to name the root.
    elsewhere = os.path.join(_harness.fixture_root("stamp-red-elsewhere-"), "x")
    planted = {"PYTHONPATH": elsewhere, "CLAUDE_PROJECT_DIR": root,
               "GIT_DIR": os.path.join(elsewhere, "git"), "GIT_WORK_TREE": elsewhere,
               "GIT_INDEX_FILE": os.path.join(elsewhere, "index")}
    held = dict((k, os.environ.get(k)) for k in planted)
    os.environ.update(planted)
    try:
        code, got = _red(root, man, [py, "-c", probe])
    finally:
        for k, v in held.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    seen = []
    if os.path.exists(mark):
        with open(mark, "r", encoding="utf-8") as fh:
            seen = [k for k in json.load(fh) if k in planted]
    check("sr29 the red run's environment is SCRUBBED of what reaches the shared "
          "tree - PYTHONPATH, CLAUDE_PROJECT_DIR and git's own GIT_DIR/"
          "GIT_WORK_TREE/GIT_INDEX_FILE, which also would have pointed the "
          "helper's own git elsewhere - and the output names what it dropped: "
          "exit=%r child saw %r dropped %r"
          % (code, seen, (got.get("environment") or {}).get("dropped")),
          code == M.E_NOT_RED and os.path.exists(mark) and seen == []
          and set(planted) <= set((got.get("environment") or {}).get("dropped")
                                  or []))
    check("sr30 ...and a green run says it passed IN THE THROWAWAY, which is what "
          "was observed, not that the test passes without the fix everywhere: %r"
          % (got.get("note"),),
          "in the throwaway" in (got.get("note") or ""))


# Captured from `pytest -q` over a test whose module imports a name the module
# under test does not define yet - pytest's collection-error shape.
_PYTEST_COLLECT = (
    "==================================== ERRORS ====================================\n"
    "__________________________ ERROR collecting test_b.py __________________________\n"
    "ImportError while importing test module '/tmp/x/test_b.py'.\n"
    "Hint: make sure your test modules/packages have valid Python names.\n"
    "Traceback:\n"
    "test_b.py:1: in <module>\n"
    "    from newmod import helper_fn\n"
    "E   ImportError: cannot import name 'helper_fn' from 'newmod' (/tmp/x/newmod.py)\n"
    "=========================== short test summary info ============================\n"
    "ERROR test_b.py\n"
    "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
    "1 error in 0.04s\n")


# How long the task's run holds before its ImportError, and how often the
# second run beats while it waits to be killed. The first is the gap a helper
# granting each run a deadline of its own adds to the second run's cut-off, so
# half of it is the margin on either side of the bound `_one_deadline_holds`
# draws; the second only has to be well under that half.
_FIRST_HOLD = 2.0
_BEAT = 0.05
# WHETHER THE SECOND RUN IS REACHED AT ALL is the runner's speed, not the
# helper's: a slow runner spends the deadline building the throwaway and
# starting interpreters. So the witness, not a margin, says whether a try
# reached it, and `_ladder` grows the deadline - from the first run's stamp
# when the try reached that far - until one does, with no rung below the
# helper's own ceiling as its top.


def _witness_test(witness):
    """A suite that tells its two runs apart by whether `newmod` imports: the
    task's run (no `newmod` at HEAD) stamps `first`, holds `_FIRST_HOLD` and
    re-raises the ImportError that owes a second run; the second run stamps
    `second` and then appends a heartbeat to `beat` until it is killed, so it
    can only end at the deadline, however fast the runner is."""
    prelude = "\n".join([
        "import time",
        "W = %r" % (witness,),
        "def mark(name, mode='w'):",
        "    with open(os.path.join(W, name), mode) as fh:",
        "        fh.write(repr(time.time()) + '\\n')",
        "try:",
        "    from newmod import helper_fn",
        "except ImportError:",
        "    mark('first')",
        "    time.sleep(%r)" % (_FIRST_HOLD,),
        "    raise",
        "mark('second')",
        "while True:",
        "    mark('beat', 'a')",
        "    time.sleep(%r)" % (_BEAT,)])
    return _house_test(prelude, [("new1", "helper_fn() == 2")])


def _witness_time(witness, name):
    """The last COMPLETE line of a witness file as a time, or None - a line the
    kill cut short has no newline yet and is not read."""
    try:
        with open(os.path.join(witness, name), encoding="utf-8") as fh:
            lines = fh.read().split("\n")[:-1]
    except OSError:
        return None
    for line in reversed(lines):
        try:
            return float(line)
        except ValueError:
            continue
    return None


def _one_deadline_tries(py):
    """One `red` per rung of `_ladder` over the witness suite, until a try's
    second run stamps its witness; a try whose task run stamped `first` hands
    the ladder how long that took. Each try writes the suite again with a
    witness directory of its own, so no file a killed run may still hold is
    removed or reused."""
    witness = _harness.fixture_root("stamp-red-witness-")
    root, man = _red_repo("stamp-red-deadline-", _witness_test(witness),
                          extra={"src/newmod.py": "def helper_fn():\n    return 2\n"},
                          files=["src/mine.py", "src/newmod.py", "tests/test_mine.py"])

    def attempt(deadline):
        here = os.path.join(witness, "try-%d" % (deadline,))
        os.makedirs(here)
        _write(os.path.join(root, "tests", "test_mine.py"), _witness_test(here))
        started = time.time()
        code, got = _red(root, man, [py, "tests/test_mine.py"],
                         "--introduces", "newmod", "--timeout", str(deadline))
        basis = (got.get("redFirst") or {}).get("basis", "")
        first = _witness_time(here, "first")
        second = _witness_time(here, "second")
        return {"deadline": deadline, "exit": code,
                "took": round(time.time() - started, 1),
                "first": first, "second": second,
                "beat": _witness_time(here, "beat"),
                "run_exit": (got.get("run") or {}).get("exit"),
                "second_run": (got.get("run") or {}).get("second") is not None,
                "timed_out": "timed out" in basis, "basis": basis[-140:],
                "reached": second is not None,
                "partial_after": None if first is None else first - started}
    return _ladder(attempt)


def _one_deadline_holds(t):
    """Every try is a could-not-prove that says it timed out; a try whose
    second run was reached also has the task's run ending in its error and a
    last sign of life - its last heartbeat, or its `second` stamp when the
    kill came before the first beat - before the first run's stamp plus the
    deadline plus half the hold. One deadline puts that moment before the
    helper's start plus the deadline, which is earlier than the first stamp
    plus the deadline; a deadline of its own for the second run keeps it
    beating until at least the whole hold past the first stamp plus the
    deadline, since the second run starts only after the hold. The stamp is
    the weaker bound - the run lived at least that long - and a second run
    killed before its first beat cannot have had a deadline of its own."""
    if t["exit"] != M.E_CANNOT_PROVE or not t["timed_out"]:
        return False
    if t["second"] is None:
        return True
    last = t["beat"] if t["beat"] is not None else t["second"]
    return (t["run_exit"] == 1 and t["second_run"]
            and t["first"] is not None
            and last < t["first"] + t["deadline"] + _FIRST_HOLD / 2)


def _modelled_ladder(need, partial=None):
    """The ladder's tries against a modelled runner that reaches the witness
    `need` seconds into a try and its partial witness `partial` seconds in -
    no `red` is run, so a runner of any speed can be modelled."""
    def attempt(deadline):
        return {"deadline": deadline, "reached": deadline >= need,
                "partial_after": partial if partial is not None
                and partial < deadline else None}
    return _ladder(attempt)


def _ladder_cases(check):
    """The ladder sr39 climbs, and the bound it judges a reached try by, read
    without running anything: what they answer is the whole of what makes
    sr39 hold on a runner of any speed."""
    ceiling = M.MAX_TIMEOUT
    needs = [_FIRST_RUNG - 1, 4 * _FIRST_RUNG + 1, ceiling // 4, ceiling // 2,
             ceiling]
    modelled = dict(((need, partial), [t["deadline"] for t in
                                       _modelled_ladder(need, partial)])
                    for need in needs for partial in (None, need / 3.0))
    climbs = all(rungs[-1] >= need and rungs == sorted(set(rungs))
                 and rungs[-1] <= ceiling
                 for (need, _p), rungs in modelled.items())
    beyond = [t["deadline"] for t in _modelled_ladder(ceiling + 1)]
    grown = _next_rung(4 * _FIRST_RUNG, 20.0)
    check("sr39a the ladder has no fixed top below the helper's own ceiling: a "
          "modelled runner needing any time up to the longest --timeout the "
          "helper accepts is reached, each rung at least double the last and "
          "grown further from the partial witness a try reached, and a runner "
          "slower than the ceiling ends at it rather than climbing for ever: "
          "%r beyond=%r grown=%r" % (modelled, beyond, grown),
          climbs and beyond[-1] == ceiling and beyond == sorted(set(beyond))
          and grown >= int(3 * 20.0 + _FIRST_HOLD)
          and _next_rung(4 * _FIRST_RUNG) == 8 * _FIRST_RUNG
          and _next_rung(ceiling) is None)
    reached = {"exit": M.E_CANNOT_PROVE, "timed_out": True, "run_exit": 1,
               "second_run": True, "deadline": _FIRST_RUNG, "first": 100.0,
               "second": 100.0 + _FIRST_HOLD + 1, "beat": None}
    late = 100.0 + _FIRST_RUNG + _FIRST_HOLD
    verdicts = (_one_deadline_holds(reached),
                _one_deadline_holds(dict(reached, second=late)),
                _one_deadline_holds(dict(reached, beat=late)),
                _one_deadline_holds(dict(reached, beat=reached["second"] + 0.1)))
    # The second and third verdicts are the mutated helper's shape - a sign
    # of life past the bound - and must stay False, so a fallback that read a
    # missing beat as a pass whatever the stamp said would be red here.
    check("sr39b a try whose second run stamped but was killed before its first "
          "heartbeat is judged by its stamp, the weaker bound, rather than "
          "failed; a stamp or a beat past the bound still fails it, and an "
          "ordinary beat inside it passes: %r" % (verdicts,),
          verdicts == (True, False, False, True))


def _final_pass_cases(check):
    py = sys.executable
    env = {"PATH": os.pathsep.join(["/repo/x/.venv/bin", "/usr/bin", "/bin"]),
           "TMPDIR": "/repo/x/.tmp", "PWD": "/repo/x", "SIBLING": "/repo/x-other/lib",
           "NOTE": "see /repo/x for details", "HOME": "/home/me",
           "PYTHONPATH": "/elsewhere"}
    kept, dropped, _naming = M.child_env("/repo/x", environ=env)
    check("sr32 the scrub is by PATH, not by substring: an in-root PATH entry is "
          "removed while PATH itself survives, a variable whose value IS a path "
          "under the root goes, a sibling directory that merely shares the "
          "prefix stays, and so does text that mentions the root: %r %r"
          % (kept, dropped),
          kept.get("PATH") == os.pathsep.join(["/usr/bin", "/bin"])
          and "TMPDIR" not in kept and "PWD" not in kept
          and kept.get("SIBLING") == "/repo/x-other/lib"
          and kept.get("NOTE") == "see /repo/x for details"
          and kept.get("HOME") == "/home/me" and "PYTHONPATH" not in kept
          and "PATH entry /repo/x/.venv/bin" in dropped)

    root, man = _red_repo("stamp-red-envbasis-", _red_test("import mine", "mine.v == 2"))
    held = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = root
    try:
        _c, got = _red(root, man, [py, "tests/test_mine.py"])
    finally:
        if held is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = held
    check("sr33 every redFirst basis names what the environment lost, so a proof "
          "made without a variable says so: %r"
          % ((got.get("redFirst") or {}).get("basis", "")[-160:],),
          "PYTHONPATH" in (got.get("redFirst") or {}).get("basis", "")
          .split("run without")[-1])

    err = M.final_error(_PYTEST_COLLECT)
    check("sr34 pytest's `E   ` prefix is read: the final error of a collection "
          "failure is the ImportError naming the symbol, so --introduces can "
          "reach its second run under pytest: %r" % (err,),
          err is not None and err[0] == "ImportError"
          and M.qualifying_error(_PYTEST_COLLECT, "helper_fn") is not None)
    twins = {"crlf": _PYTEST_COLLECT.replace("\n", "\r\n"),
             "cr": _PYTEST_COLLECT.replace("\n", "\r"),
             "colour": "\n".join("\x1b[31m%s\x1b[0m" % (ln,) if ln else ln
                                 for ln in _PYTEST_COLLECT.split("\n"))}
    read = dict((k, (M.final_error(v), M.qualifying_error(v, "helper_fn")))
                for k, v in twins.items())
    check("sr34a the final error is read the same off the run's CRLF, lone-CR and "
          "colour-escaped twins - final_error reads its text through the one "
          "line-end normalisation, whoever calls it: %r" % (read,),
          all(got == (err, M.qualifying_error(_PYTEST_COLLECT, "helper_fn"))
              for got in read.values()))
    attr = "Traceback (most recent call last):\nAttributeError: module 'newmod' has no attribute 'helper_fn'\n"
    check("sr35 ...and a bare AttributeError with no tally is a collection error, "
          "so it reaches the second run too, not no-tally: %r"
          % (M.classify_run(1, attr)[0],),
          M.classify_run(1, attr)[0] == M.V_COLLECT
          and M._wants_second(1, attr, ["helper_fn"]))

    two = _house_test("import mine", [("old1", "mine.v == 2"), ("new1", "True")])
    root_c, man_c = _red_repo("stamp-red-caseold-", two)
    code_c, got_c = _red(root_c, man_c, [py, "tests/test_mine.py"], "--case", "old1")
    code_p, got_p = _red(root_c, man_c, [py, "tests/test_mine.py"], "--case", "new1")
    check("sr36 --case must name a case that FAILED in the task's run: the edited "
          "old1 is one and proves, the passing new1 is not and is refused, "
          "whoever chooses the flag: exit=%r/%r %r"
          % (code_c, code_p, (got_p.get("redFirst") or {}).get("basis", "")[-160:]),
          code_c == M.E_PROVED and code_p == M.E_CANNOT_PROVE
          and "new1" in (got_p.get("redFirst") or {}).get("basis", ""))
    root_d, man_d = _red_repo("stamp-red-casenew-",
                              _red_test("import mine", "mine.v == 2"))
    code_d, got_d = _red(root_d, man_d, [py, "tests/test_mine.py"], "--case", "new1")
    check("sr37 ...and a proved basis says whether the case was NAMED by --case or "
          "derived: exit=%r %r" % (code_d, (got_d.get("redFirst") or {}).get("basis")),
          code_d == M.E_PROVED
          and "named by --case" in (got_d.get("redFirst") or {}).get("basis", ""))

    big = _run(["red", "--project", root_d, "--manifest", man_d, "--task", "P1.1",
                "--timeout", str(M.HOST_BASH_LIMIT), "--", py, "tests/test_mine.py"])
    check("sr38 a --timeout that would outlive the host's Bash limit is refused: "
          "the helper's own deadline has to fire first: exit=%r" % (big[0],),
          big[0] == M.E_USAGE)
    _ladder_cases(check)
    tries = _one_deadline_tries(py)
    check("sr39 ONE deadline covers both runs: the second run gets what the first "
          "left, so a two-run proof cannot take twice the budget - the second "
          "run is reached and cut off, its last heartbeat before the first "
          "run's start plus the deadline, and the proof is could-not-prove, "
          "however slow the runner: %r" % (tries,),
          tries[-1]["second"] is not None
          and all(_one_deadline_holds(t) for t in tries))

    root_t, man_t = _red_repo("stamp-red-tmpdir-",
                              _red_test("import mine", "mine.v == 2"))
    inside = os.path.join(root_t, "untracked-tmp")
    os.makedirs(inside)
    held_tmp = tempfile.tempdir
    tempfile.tempdir = inside
    try:
        code_t, got_t = _red(root_t, man_t, [py, "tests/test_mine.py"])
    finally:
        tempfile.tempdir = held_tmp
    where = (got_t.get("throwaway") or {}).get("path") or ""
    check("sr40 a temp directory inside the shared tree is never where the "
          "throwaway goes - it would be a worktree siblings see in `git status`: "
          "%r (inside: %r)" % (where, os.listdir(inside)),
          where and not os.path.realpath(where).startswith(
              os.path.realpath(root_t) + os.sep)
          and os.listdir(inside) == [] and code_t == M.E_PROVED)


# How long a stand-in build sleeps before the throwaway is made. A helper that
# counts the build against the deadline cuts the first run off at least this
# long before one that starts a fresh timeout once the build is done would, so
# half of it is the margin on either side of the bound `_build_counted` draws.
_BUILD_DELAY = 2.0


def _build_counted_tries(py, root, man):
    """One `red` per rung of `_ladder` over a command that stamps its start and
    beats until it is killed, behind a build slowed by `_BUILD_DELAY`. A try
    reached the run when the start stamp exists; one whose build ate the
    deadline made no run, and the next rung is longer. `built` is the moment
    the build returned, read in this process: the spawn comes after it, and
    the child's own start stamp comes an interpreter start after that."""
    real = M._build_throwaway
    witness = _harness.fixture_root("stamp-red-budget-witness-")

    def attempt(deadline):
        here = os.path.join(witness, "try-%d" % (deadline,))
        os.makedirs(here)
        built = []

        def slow_build(*args, **kwargs):
            time.sleep(_BUILD_DELAY)
            try:
                return real(*args, **kwargs)
            finally:
                built.append(time.time())

        M._build_throwaway = slow_build
        try:
            code, got = _red(root, man, [py, "-c", _beating_source(here)],
                             "--timeout", str(deadline))
        finally:
            M._build_throwaway = real
        basis = (got.get("redFirst") or {}).get("basis", "")
        start = _witness_time(here, "start")
        return {"deadline": deadline, "exit": code, "start": start,
                "beat": _witness_time(here, "beat"),
                "built": built[-1] if built else None,
                "timed_out": "timed out" in basis, "basis": basis[-120:],
                "reached": start is not None}
    return _ladder(attempt)


def _build_counted(t):
    """Every try is a could-not-prove that says it timed out; a try whose run
    started also has its last sign of life - the last heartbeat, else the
    start stamp - before the build's end plus the deadline less half the
    build delay.

    The bound is drawn from `built`, the build's end read in the helper's
    process, and not from the child's start stamp, because the child's
    interpreter start sits between the spawn and that stamp: a bound drawn
    from it moves later by the interpreter start, and a helper granting a
    fresh timeout at the spawn passes it once that start reaches half the
    delay.
    - A correct helper cuts the run off at its own start plus the deadline,
      and the build ended at least the whole delay after that start, so the
      last sign of life lies half the delay plus the real build under the
      bound. A slower runner lengthens the build; its interpreter start does
      not enter the sum.
    - A helper that starts a fresh timeout at the spawn, or anywhere after the
      build, cuts the run off no earlier than the build's end plus the
      deadline, and the run beats until it is cut, so its last sign of life
      lies within one beat interval of that cut - over the bound by half the
      delay less one beat interval. A slower interpreter start delays the
      child's first beat, not the cut, so it does not enter that sum either.
    A run that started with no `built` read is red: the build ends before any
    spawn, so the pair cannot happen under a helper that builds at all."""
    if t["exit"] != M.E_CANNOT_PROVE or not t["timed_out"]:
        return False
    if t["start"] is None:
        return True
    if t["built"] is None:
        return False
    last = t["beat"] if t["beat"] is not None else t["start"]
    return last < t["built"] + t["deadline"] - _BUILD_DELAY / 2


# Every literal clock figure this file holds, with why a slower runner cannot
# turn the case using it red. `sk1` fails a figure missing here and a row
# naming a figure that is gone, so a fixed window added later is judged
# before it lands rather than after a loaded runner trips it.
_CLOCK_LITERALS_JUDGED = {
    ("<module>", "_RENDEZVOUS = 30.0"):
        "how long each leg of cl1's suite waits for the other to start: the "
        "correct helper starts both legs together, so the wait ends after the "
        "skew between two throwaway resets, and only a helper making the legs "
        "one after the other waits it out. A slower runner lengthens that "
        "skew, and turns a correct helper red only if two resets started "
        "together finish this far apart",
    ("<module>", "_LATE_PID_WAIT = 0.5"):
        "cleanup only: the pause between the SIGKILL case's two reads of the "
        "pids it stops. No case reads it, so a slower runner can leave a held "
        "run unstopped, never turn a case red",
    ("<module>", "_TEARDOWN_BOUND = 120.0"):
        "cl5's bound from the signal to the helper's exit: the correct helper "
        "spends a process group's grace per running leg and two worktree "
        "removals in it, which a slower runner lengthens by seconds; the "
        "helper it is there to catch ends at the leg's own deadline, "
        "`DEFAULT_TIMEOUT` from its start, which cl5 also asserts is longer",
    ("<module>", "_FIRST_RUNG = 6"):
        "the ladder's first rung: a runner too slow for it climbs, and the "
        "ladder has no top below the helper's own ceiling",
    ("<module>", "_FIRST_HOLD = 2.0"):
        "the task run's hold in sr39: half of it is the correct helper's "
        "margin, to which the build and interpreter starts add, and those "
        "grow with load",
    ("<module>", "_BEAT = 0.05"):
        "a heartbeat interval: only the mutated side reads it - a slower beat "
        "can let a mutated helper pass, never fail a correct one",
    ("<module>", "_BUILD_DELAY = 2.0"):
        "a delay injected into the build, measured from the build's end read "
        "in this process: a slower runner lengthens the build, which only adds "
        "to the correct helper's margin, and the interpreter start enters "
        "neither side of the bound. A mutated helper that grants a fresh "
        "timeout at the spawn ends half the delay less one beat interval over "
        "sr42's bound on an unloaded runner; a child starved of CPU near the "
        "cut can miss its last beats and let such a mutant through, as the "
        "_BEAT row says, so a slow runner can hide the mutant but never fail "
        "a correct helper",
    ("<module>", "_QUIET_GAPS = 10"):
        "how long a killed writer is watched, in its own gaps: only a survivor "
        "writes at all, so it never fails a killed one",
    ("<module>", "_QUIET_FLOOR = 1.0"):
        "the floor of that watch, read only by a survivor's detection",
    ("<module>", "_SLOW_SECONDS = 4"):
        "how long the stand-in sweep sleeps: swd2 needs it to OUTLAST the "
        "short default, which a slower runner only makes surer, and swd1 runs "
        "it under a deadline sized to the helper's own default",
    ("<module>", "_SHORT_DEFAULT = 3"):
        "the default swd2 needs the slow run to outlast: a slower runner "
        "reaches it sooner, never later",
    ("run_on_its_floor", "timeout=1"):
        "sr9's sleeping run alone is given it, while the build and the resets "
        "before it keep the helper's own deadline: the run sleeps far past it, "
        "so the run is started and is what times out on any runner, a slower "
        "one only sooner",
    ("build_on_its_floor", "timeout=1"):
        "skb1's build alone is given it, while every git read before the build "
        "keeps the helper's own deadline: the build blocks in a filter that "
        "sleeps far past it, so the build is reached and is what times out on "
        "any runner, a slower one only sooner",
    ("reset_on_its_floor", "timeout=1"):
        "skb3's one armed reset alone is given it, and it disarms the filter "
        "when it returns: the reset blocks in a filter that sleeps far past "
        "it, so that reset is what times out on any runner, a slower one only "
        "sooner, and no other call is given less than the helper's own deadline",
    ("_timed_out_problem", "timeout=1"):
        "srn1-srn3's run sleeps far past it and the swapped teardown and drain "
        "decide the confirmation: a slower runner only reaches the timeout "
        "sooner",
    ("_located_cases", "time.time() + 0.5"):
        "sr155 needs under a second left: a slower runner only leaves less",
    ("_scan_cases", "time.time() - 1"):
        "sd9 needs a deadline already passed, which a slower runner cannot "
        "undo",
    ("<module>", "_BASELINE_LAG = 2.0"):
        "how late swt5's baseline leg starts behind its task leg, so the fake "
        "clock's jump is always made with the task leg back first: a slower "
        "runner only makes the baseline later still, which the jump waits "
        "for, and the jump moves the clock the same distance either way",
    ("stopped_leg_run", "time.sleep(0.5)"):
        "il2's pause between the main thread raising and the baseline's "
        "command starting, so the stop is marked first: on a runner slow "
        "enough to start the command before the mark, the main thread finds "
        "it live and tears it down marked all the same, so il2 still holds",
    ("stopped_leg_run", "time.time() + 120"):
        "the deadline of the il runs: the held one is torn down by the "
        "interrupt, the others exit at once, so none comes near it",
    ("interrupt_once_started", "time.time() + 30"):
        "how long il1 waits for the baseline's command to start - a process "
        "start, which no runner stretches this far",
    ("interrupt_once_started", "time.sleep(0.05)"):
        "the poll interval of that wait: a slower poll only ends it later",
    ("interrupt_once_started", "time.sleep(0.3)"):
        "the pause before il1's interrupt, so it lands while the run is "
        "waited for: one landing sooner finds the run live and tears it down "
        "marked all the same, so il1 still holds",
}


def _clock_literal_cases(check):
    """`sk1`: every literal clock figure in this file is judged; `sk2`: the
    scan sees each shape it names and none of the shapes it must not."""
    with open(os.path.abspath(__file__), encoding="utf-8") as fh:
        found = _clock_literals(fh.read())
    unjudged = sorted(set(found) - set(_CLOCK_LITERALS_JUDGED))
    stale = sorted(set(_CLOCK_LITERALS_JUDGED) - set(found))
    check("sk1 every literal clock figure this suite holds is one a slower "
          "runner cannot turn red, with the reason in _CLOCK_LITERALS_JUDGED; "
          "a figure missing there, or a row naming a figure that is gone, is "
          "red: unjudged %r, stale %r" % (unjudged, stale),
          found and not unjudged and not stale)
    probe = "\n".join([
        "import time",
        "_HOLD = 3",
        "_PAIR = (1, 2.5)",
        "_NAME = 'x'",
        "_FLAG = True",
        "def f(timeout=120):",
        "    a = time.time() + 30",
        "    b = time.time() - 1",
        "    run(x, timeout=60)",
        "    red(r, m, cmd, '--timeout', '3')",
        "    time.sleep(6)",
        "    src = 'time.sleep(5)'",
        "    c = time.time() + left",
        "    run(x, timeout=left)"])
    got = sorted(_clock_literals(probe))
    want = sorted([("<module>", "_HOLD = 3"), ("<module>", "_PAIR = (1, 2.5)"),
                   ("f", "time.time() + 30"), ("f", "time.time() - 1"),
                   ("f", "timeout=60"), ("f", "--timeout 3"),
                   ("f", "time.sleep(6)")])
    # The last four lines of the probe are the allow side: a parameter's
    # default, a figure inside source text, and a derived figure are not
    # literal clock bounds, and a scan widened to them would bury sk1 in rows.
    check("sk2 the clock-literal scan reports each shape it names - a "
          "constant, a tuple of them, a deadline off time.time(), a timeout "
          "keyword, a --timeout argument, a sleep - and none of a default, a "
          "string or a derived figure: %r" % (got,),
          got == want)


def _budget_cases(check):
    py = sys.executable
    check("sr41 the margin under the host's limit pays for ONE teardown (two waits "
          "and a drain - the baseline and task legs time out at once, each "
          "tearing its own down beside the other) and both throwaways' removals "
          "(two git calls each, each capped), so the largest accepted --timeout "
          "still leaves the host room: %r"
          % ((M.MAX_TIMEOUT, M.TEARDOWN_MARGIN, M.HOST_BASH_LIMIT),),
          M.MAX_TIMEOUT + M.TEARDOWN_MARGIN == M.HOST_BASH_LIMIT
          and M.TEARDOWN_MARGIN >= 3 * _proc_group.GRACE_SECONDS
          + 4 * M.REMOVE_GIT_TIMEOUT)
    root, man = _red_repo("stamp-red-budget-", _red_test("import mine", "mine.v == 2"))
    tries = _build_counted_tries(py, root, man)
    check("sr42 the FIRST run gets what the build left of the deadline, not a "
          "fresh full timeout: behind a build slowed on purpose, the run is cut "
          "off before the build's end, read in the helper's process, plus the "
          "deadline less half the delay, on a rung that reached it, and every "
          "rung is a timed-out could-not-prove: "
          "%r" % (tries,),
          tries[-1]["reached"] and all(_build_counted(t) for t in tries))
    _clock_literal_cases(check)

    env = {"NODE_OPTIONS": "--require /repo/x/test/setup.js",
           "PYTEST_ADDOPTS": "--basetemp=/repo/x/.t -c /repo/x/pytest.ini",
           "NOTE": "see /repo/x for details", "PLAIN": "--flag value"}
    kept, dropped, naming = M.child_env("/repo/x", environ=env)
    check("sr43 an OPTION STRING carrying a path under the shared root is kept - "
          "it is not a path to rewrite - but NAMED, so a basis resting on a shared "
          "file says so; a value naming nothing under the root is not listed: "
          "%r %r" % (naming, dropped),
          naming == ["NODE_OPTIONS", "NOTE", "PYTEST_ADDOPTS"]
          and all(k in kept for k in env) and dropped == [])
    # QUOTED THE WAY NODE READS IT: double quotes around a preload whose path
    # holds a space. Node honours no single quote in NODE_OPTIONS, so a
    # shell-quoted word would be a different preload to the runner.
    held = os.environ.get("NODE_OPTIONS")
    # Node reads a backslash inside the quotes as an escape on every platform,
    # so a Windows path is written with each one doubled; a POSIX path has none.
    os.environ["NODE_OPTIONS"] = '--require "%s"' % (
        os.path.join(root, "a b", "setup.js").replace("\\", "\\\\"),)
    try:
        _c, got_n = _red(root, man, [py, "tests/test_mine.py"])
    finally:
        if held is None:
            os.environ.pop("NODE_OPTIONS", None)
        else:
            os.environ["NODE_OPTIONS"] = held
    check("sr44 ...and the redFirst basis carries it, for a double-quoted "
          "--require preload whose path holds a space: %r"
          % ((got_n.get("redFirst") or {}).get("basis", "")[-160:],),
          "kept, naming the shared root: NODE_OPTIONS"
          in (got_n.get("redFirst") or {}).get("basis", ""))
    win = _node_words_of('--require "C:\\\\repo x\\\\a b\\\\setup.js"')
    check("sr44b a Windows path written for node - backslashes doubled inside "
          "double quotes - reads back as the one path, on every OS: %r" % (win,),
          win == ["--require", "C:\\repo x\\a b\\setup.js"])
    spaced = {
        "NODE_OPTIONS": '--require "/repo x/a b/setup.js"',
        "ESCAPED": '--require "/repo x/say \\"hi\\".js"',
        "JOINED": '--import="/repo x/hook.mjs"',
        "OUTSIDE": '--require "/repo xy/setup.js"',
        "SPLIT": "--require /repo x/setup.js"}
    _k, _d, spaced_naming = M.child_env("/repo x", environ=spaced)
    check("sr44a NODE_OPTIONS is read the way node reads it - a double-quoted "
          "word is one word, a backslash inside the quotes escapes the next "
          "character, and an option joined by `=` still names its path - so "
          "a preload under a root holding a space is named; a sibling root "
          "sharing its prefix and an UNQUOTED spaced path, which node reads "
          "as two words, are not: %r" % (spaced_naming,),
          spaced_naming == ["ESCAPED", "JOINED", "NODE_OPTIONS"])

    with open(os.path.join(M_PLUGIN, "reference", "execute-task.md"), "r",
              encoding="utf-8") as fh:
        ref = " ".join(fh.read().split())
    check("sr45 execute-task.md states the rule the helper enforces: a red counts "
          "only against a GREEN baseline of HEAD's own test files, a command "
          "already red at HEAD must be narrowed to the task's cases, and --case "
          "is held to that same test - not an alternative to it",
          "GREEN baseline" in ref and "narrow the command to the task's cases" in ref
          and "`--case` narrows" in ref and "held to that same test" in ref
          and "did not name" not in ref)


# --- a house case is its label; a runner's lines count only in its own output --
# A house label is usually a sentence, so its first word is an ordinary one that
# HEAD's test file carries too; and a passing house case may print an error line
# on purpose, because the case asserts on that message.
_OLD_LABEL = "the old value is at least one"
_NEW_LABEL = "the new value is two, as the fix sets it, read as 1"
_NEW_LABEL_SRC = ('("the new value is two, as the fix sets it, "\n'
                  '       "read as %r" % (mine.v,))')
_EXPECTED_ERRORS = ("print('ERROR: /tmp/nope is not a directory')",
                    "print('ERROR tests/data.json - the path is missing')")


def _label_suite(cases, extra=()):
    """A suite in the house harness's own shape: `check(label, cond, detail)`,
    the detail in parentheses on a FAIL line, and a label written as a literal
    that may wrap across source lines and interpolate a value."""
    body = ["import os, sys", _PATH_LINE, "import mine", "results = []",
            "def check(label, ok, detail=''):",
            "    results.append(bool(ok))",
            "    print('%s %s%s' % ('PASS' if ok else 'FAIL', label,",
            "          (' (%s)' % detail) if detail and not ok else ''))"]
    body += list(extra)
    for src, cond in cases:
        body.append("check(%s, %s, 'saw %%r' %% (mine.v,))" % (src, cond))
    body += ["n = sum(results)",
             "print(%r %% ('ALL PASS' if n == len(results) else 'SELFTEST FAILED',"
             " n, len(results)))" % (_TALLY,),
             "sys.exit(0 if n == len(results) else 1)"]
    return "\n".join(body) + "\n"


def _real_unittest():
    """`(code, text)` from a real `python -m unittest` over one assertion, one
    body exception and a test that prints a house-shaped line - captured from the
    runner, so the reader is not tested against its own assumption."""
    where = _harness.fixture_root("stamp-unittest-")
    _write(os.path.join(where, "test_u.py"), "\n".join([
        "import unittest", "", "", "class T(unittest.TestCase):",
        "    def test_assert(self):",
        "        print('FAIL printed by a test, not a case the house harness ran')",
        "        self.assertEqual(1, 2)", "",
        "    def test_pass(self):", "        pass", "",
        "    def test_raise(self):", "        raise TypeError('a body that raised')",
        ""]))
    proc = subprocess.run([sys.executable, "-m", "unittest", "test_u"], cwd=where,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True)
    return proc.returncode, proc.stdout


def _shape(cases):
    return [(c.get("id"), c.get("label"), c["assertion"]) for c in cases]


def _label_cases(check):
    py = sys.executable
    reported = ("FAIL the gate-economy row is wired: [1]\n"
                "ERROR: /tmp/nope is not a directory\n"
                + _TALLY % ("SELFTEST FAILED", 155, 156) + "\n")
    check("sr46 a house FAIL whose label is a sentence is named by its FULL "
          "label with no id - its first word is an ordinary one - and an "
          "`ERROR:` line in house output is not a unittest case: %r"
          % (_shape(M.failing_cases(reported)),),
          _shape(M.failing_cases(reported))
          == [(None, "the gate-economy row is wired: [1]", True)])
    led = ("FAIL me1 the value is read (saw 1)\nFAIL ga9b a suffix\n"
           "FAIL pc-sd0 a hyphen\n" + _TALLY % ("SELFTEST FAILED", 0, 3) + "\n")
    check("sr47 a label led by an id-shaped token is still named by that id, and "
          "carries its full label beside it: %r" % (_shape(M.failing_cases(led)),),
          _shape(M.failing_cases(led))
          == [("me1", "me1 the value is read (saw 1)", True),
              ("ga9b", "ga9b a suffix", True), ("pc-sd0", "pc-sd0 a hyphen", True)])
    code_u, text_u = _real_unittest()
    got_u = sorted(((c["id"], c["assertion"]) for c in M.failing_cases(text_u)),
                   key=repr)
    verdict_u, tally_u = M.classify_run(code_u, text_u)
    check("sr48 real unittest output still counts its cases - `FAIL:` as an "
          "assertion, `ERROR:` named but NOT credited as one - and a house-shaped "
          "line a unittest test printed is not a house case: %r %r"
          % (got_u, verdict_u),
          got_u == [("test_assert", True), ("test_raise", False)]
          and verdict_u == "red" and (tally_u or {}).get("assertions") == 1,
          text_u[-400:])
    quiet = ("ERROR: /tmp/nope is not a directory\n"
             "ERROR tests/data.json - the path is missing\n"
             "PASS the path is refused\n"
             + _TALLY % ("ALL PASS", 1, 1) + "\n")
    check("sr49 a passing house run that PRINTS error lines on purpose names no "
          "failing case at all - neither the unittest nor the pytest reader "
          "applies to output neither runner printed: %r"
          % (M.failing_cases(quiet),),
          M.failing_cases(quiet) == [])

    head = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1")])
    wt = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1"),
                       (_NEW_LABEL_SRC, "mine.v == 2")], extra=_EXPECTED_ERRORS)
    root, man = _red_repo("stamp-red-label-", wt, head_test=head)
    code, got = _red(root, man, [py, "tests/test_mine.py"])
    basis = (got.get("redFirst") or {}).get("basis", "")
    check("sr50 a house suite whose new case has a SENTENCE label proves red - "
          "HEAD's test file carries the label's first word in a case of its own, "
          "so a first word read as an id was refused - and an error line a "
          "passing case printed is no phantom case: exit=%r %s"
          % (code, json.dumps(got.get("redFirst") or got.get("note"))[:400]),
          code == M.E_PROVED and _NEW_LABEL in basis and "/tmp/nope" not in basis
          and "data.json" not in basis)
    runs = dict((flag, _judged(root, man, [py, "tests/test_mine.py"], "sr51.%d" % (i,),
                               "--case", flag))
                for i, flag in enumerate((_NEW_LABEL, "the", _OLD_LABEL)))
    check("sr51 --case names a sentence-labelled case by its full label; its "
          "first word alone is not a name, and the label of a case that passes "
          "is refused: %r" % (dict((k, v[0]) for k, v in runs.items()),),
          runs[_NEW_LABEL][0] == M.E_PROVED
          and runs["the"][0] == M.E_CANNOT_PROVE
          and runs[_OLD_LABEL][0] == M.E_CANNOT_PROVE
          and "names no case that failed" in json.dumps(runs[_OLD_LABEL][1]))

    wt_id = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1"),
                          ("'nv2 the new value is two'", "mine.v == 2")])
    root_i, man_i = _red_repo("stamp-red-idlabel-", wt_id, head_test=head)
    by = dict((flag, _judged(root_i, man_i, [py, "tests/test_mine.py"],
                             "sr52.%d" % (i,), *flag))
              for i, flag in enumerate(((), ("--case", "nv2"),
                                        ("--case", "nv2 the new value is two"))))
    check("sr52 an id-led label proves red and the basis names it by its id; "
          "--case takes the id or the full label: %r"
          % (dict((k, (v[0], (v[1].get("redFirst") or {}).get("basis", "")[:160]))
                  for k, v in by.items()),),
          all(v[0] == M.E_PROVED for v in by.values())
          and "nv2 (house FAIL)" in by[()][1]["redFirst"]["basis"])


def _label_id_cases(check):
    labels = ["me1 x", "ga9b y", "pc-sd0 z", "bw1-a q", "h2b", "the thing",
              "viewer: x", "x-build", "", "a", "utf8 bytes", "9lives"]
    check("sr53 the id a house label is named by is the id the harness hands "
          "out and prove-gates attributes by - one shape, pinned by agreement "
          "rather than by a comment: %r"
          % ([(lb, M.house_case_id(lb), _harness.case_id(lb)) for lb in labels
              if M.house_case_id(lb) != _harness.case_id(lb)],),
          all(M.house_case_id(lb) == _harness.case_id(lb) for lb in labels))

# --- only the runner that ran; labels that loose literals happen to fit ---
# A passing house case may print a captured unittest transcript, `Ran N tests`
# line and all; a test file may hold a loose literal (`'%dx%d'`) or a generic
# message template (`'%s is %s'`) that fits labels it was never written for;
# and a FAIL line's detail may span lines, leaving ` (` with no closing paren.
_TRANSCRIPT = ("TRANSCRIPT = 'FAIL: test_new_rule (test_u.T)\\n----\\n"
               "Ran 3 tests in 0.001s\\n\\nFAILED (failures=1)'",
               "print(TRANSCRIPT)")


def _label_red(prefix, head_extra, wt_cases, wt_extra=(), flags=(), key=None):
    """`(exit, basis)` of a red over a HEAD suite holding the old sentence case
    and `head_extra`, and a working-tree suite adding `wt_cases` - judged from
    the runs recorded under `key` when one is given (`_proof`)."""
    old = [(repr(_OLD_LABEL), "mine.v >= 1")]
    head = _label_suite(old, extra=head_extra)
    wt = _label_suite(old + list(wt_cases),
                      extra=list(head_extra) + list(wt_extra))
    root, man = _red_repo(prefix, wt, head_test=head)
    code, got = _proof(root, man, [sys.executable, "tests/test_mine.py"], key, *flags)
    return code, json.dumps(got.get("redFirst") or got.get("note") or got)


def _runner_cases(check):
    echoed = ("PASS the gate reports the unittest failure it ran\n"
              "FAIL: test_new_rule (test_u.T)\n----\nRan 3 tests in 0.001s\n\n"
              "FAILED (failures=1)\nFAIL %s\n" % (_OLD_LABEL,)
              + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
    verdict = M.classify_run(1, echoed)
    check("sr55 output carrying the tallies of TWO runners - a house run that "
          "prints a captured unittest transcript - names no runner by itself: "
          "no runner's cases are read, and the verdict says the tallies are "
          "mixed, where a fixed precedence used to pick one: %r %r"
          % (M.failing_cases(echoed), verdict),
          M.failing_cases(echoed) == [] and verdict[0] == M.V_MIXED
          and sorted(verdict[1]["mixed"]) == ["house", "unittest"]
          and _shape(M.failing_cases(echoed, "house"))
          == [(None, _OLD_LABEL, True)])
    head = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1")])
    wt = _label_suite([(repr(_OLD_LABEL), "mine.v == 2"),
                       ("'the gate reports the unittest failure it ran'",
                        "'FAILED' in TRANSCRIPT")], extra=_TRANSCRIPT)
    root, man = _red_repo("stamp-red-echo-", wt, head_test=head)
    code, got = _judged(root, man, [sys.executable, "tests/test_mine.py"], "sr56")
    check("sr56 ...so an EXISTING case edited to go red, beside a new passing "
          "case that echoes a unittest `FAIL:`, is not proved on that phantom: "
          "exit=%r %s" % (code, json.dumps(got.get("redFirst"))[:300]),
          code == M.E_CANNOT_PROVE
          and "test_new_rule" not in (got.get("redFirst") or {}).get("basis", "?"))


def _specific_cases(check):
    new = [("'the fix sets the next value'", "mine.v == 2")]
    code, said = _label_red("stamp-red-loose-", ["VIEW = '%dx%d' % (1280, 720)"],
                            new, key="sr57")
    check("sr57 a genuinely new sentence case PROVES although HEAD's test file "
          "holds a loose literal (`'%%dx%%d'`) the label happens to fit: HEAD's "
          "own run never printed that label: exit=%r %s" % (code, said[:300]),
          code == M.E_PROVED and "the fix sets the next value" in said)
    code_g, said_g = _label_red(
        "stamp-red-generic-", ["check('%s is %s' % ('a', 'b'), True)"],
        [("'the next value is %r once fixed' % (mine.v,)", "mine.v == 2")],
        key="sr58")
    check("sr58 ...and although HEAD holds a case whose label template "
          "(`'%%s is %%s'`) would fit it: that case printed its own label, not "
          "this one: exit=%r %s" % (code_g, said_g[:300]),
          code_g == M.E_PROVED and "the next value is 1 once fixed" in said_g)
    multi = "'line one\\nline two'"
    head_m = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1")])
    wt_m = head_m.replace("n = sum(results)",
                          "check('the value is two after the fix', mine.v == 2, "
                          "%s)\nn = sum(results)" % (multi,))
    root_m, man_m = _red_repo("stamp-red-multiline-", wt_m, head_test=head_m)
    code_m, got_m = _judged(root_m, man_m, [sys.executable, "tests/test_mine.py"],
                            "sr60")
    check("sr60 a genuinely new sentence case PROVES when its FAIL detail spans "
          "lines - the printed line keeps ` (` and loses the closing paren: "
          "exit=%r %s" % (code_m, json.dumps(got_m.get("redFirst"))[:300]),
          code_m == M.E_PROVED)
def _wording_cases(check):
    with open(os.path.join(M_PLUGIN, "reference", "execute-task.md"), "r",
              encoding="utf-8") as fh:
        ref = " ".join(fh.read().split())
    helps = [a.help for a in M.build_parser()._actions if "--case" in a.option_strings]
    check("sr64 every place that spells --case says it takes an id OR a full "
          "label - the usage line, the flag's help, and the reference "
          "that tells the orchestrator what the helper takes: %r" % (helps,),
          "[--case ID|LABEL ...]" in (M.__doc__ or "")
          and helps and "full label" in helps[0]
          and "`--case` narrows to the ids or labels it names" in ref)


# --- labels spelled twice or built at run time; two runners' tallies ---
_UNIT_HEAD = "\n".join([
    "import os, sys, unittest", _PATH_LINE, "import mine",
    "class T(unittest.TestCase):",
    "    def test_old(self):", "        self.assertTrue(mine.v >= 1)",
    "if __name__ == '__main__':", "    unittest.main()"]) + "\n"


def _unit_echo(tally):
    """A unittest file whose existing test is edited to fail and whose new
    passing test prints a house FAIL line - and, when `tally`, a house tally."""
    lines = ["import os, sys, unittest", _PATH_LINE, "import mine",
             "class T(unittest.TestCase):",
             "    def test_old(self):", "        self.assertEqual(mine.v, 2)",
             "    def test_echo(self):",
             "        print('FAIL zz9 the harness names a failing case')"]
    if tally:
        lines.append("        print('SELFTEST FAILED: 1/2 cases ' + 'passed')")
    lines += ["if __name__ == '__main__':", "    unittest.main()"]
    return "\n".join(lines) + "\n"


def _suite_red(prefix, head, wt, cmd=None, key=None):
    """`(exit, basis)` of a red over `head` and `wt` as tests/test_mine.py -
    judged from the runs recorded under `key` when one is given (`_proof`)."""
    root, man = _red_repo(prefix, wt, head_test=head)
    code, got = _proof(root, man, cmd or [sys.executable, "tests/test_mine.py"], key)
    return code, (got.get("redFirst") or {}).get("basis", json.dumps(got))


def _exact_cases(check):
    head_p = _label_suite([("'the value'", "mine.v >= 1")])
    wt_p = _label_suite([("'the value'", "mine.v >= 1"),
                         ("'the value (as read)'", "mine.v == 2")])
    code_p, basis_p = _suite_red("stamp-red-paren-", head_p, wt_p, key="sr67")
    check("sr67 THE ALLOW CASE for sr65: a genuinely new label holding a "
          "parenthesis still proves beside an older, shorter label HEAD's run "
          "printed, because the task's run prints that older label again: "
          "exit=%r %s" % (code_p, basis_p[:300]),
          code_p == M.E_PROVED and "the value (as read)" in basis_p)
def _command_cases(check):
    echoed = ("FAIL: test_new_rule (test_u.T)\n----\nRan 3 tests in 0.001s\n\n"
              "FAILED (failures=1)\nFAIL %s\n" % (_OLD_LABEL,)
              + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
    py = sys.executable
    runners = dict((name, (M.classify_run(1, echoed, cmd)[1] or {}).get("runner"))
                   for name, cmd in (
                       ("a house --selftest", [py, "t.py", "--selftest"]),
                       ("python -m unittest", [py, "-m", "unittest", "t"]),
                       ("pytest", ["pytest", "-q", "t.py"]),
                       ("nothing named", [py, "t.py"])))
    check("sr69 when two runners' tallies appear, the test command decides when "
          "it names the runner - a house --selftest, -m unittest, pytest - and "
          "otherwise no runner is picked: %r" % (runners,),
          runners == {"a house --selftest": "house",
                      "python -m unittest": "unittest",
                      "pytest": None, "nothing named": None})


def _mixed_cases(check):
    code, basis = _suite_red("stamp-red-mixed-", _UNIT_HEAD, _unit_echo(True),
                             key="sr70")
    check("sr70 a unittest run whose new passing test echoes a house FAIL line "
          "and a house tally is not proved on that phantom: the command names no "
          "runner, so the red is could-not-prove and names both tallies: "
          "exit=%r %s" % (code, basis[:400]),
          code == M.E_CANNOT_PROVE and "zz9" not in basis.split(" - ")[0]
          and "SELFTEST FAILED" in basis and "Ran 2 tests" in basis)
    code_c, basis_c = _suite_red("stamp-red-plain-", _UNIT_HEAD, _unit_echo(False),
                                 key="sr71")
    check("sr71 THE ALLOW CASE for sr70: the same unittest run with no house "
          "tally echoed is read as unittest, and its edited test_old proves - the "
          "task's own edit against a green baseline: exit=%r %s"
          % (code_c, basis_c[:300]),
          code_c == M.E_PROVED and "test_old" in basis_c)


# --- every red is the task's own against a GREEN baseline ---
# HEAD's own tests run on HEAD's code in an isolated clean throwaway; when they
# pass, every failure of the task's run comes from the task's change to the tests
# - a new case or an edited one - and the fix run must turn each one green. A
# red baseline is could-not-prove, whatever shape the red takes, with the
# instruction to narrow the command to the task's cases.
_L = "the next value is read"
_GENERIC = "check('%s is %s' % ('a', 'b'), True)"
_NEW_RULE = "the new rule is honoured"
_TMP = ["import atexit, shutil, tempfile", "WHERE = tempfile.mkdtemp(prefix='lbl-')",
        "atexit.register(shutil.rmtree, WHERE, True)"]


def _extra_red(prefix, head_extra, wt_extra, siblings=None, key=None):
    """`(exit, basis)` of a red over suites built from `extra` lines alone;
    `siblings` are further test modules committed at HEAD beside the suite.
    Judged from the runs recorded under `key` when one is given (`_proof`)."""
    root, man = _red_repo(prefix, _label_suite([], extra=wt_extra),
                          head_test=_label_suite([], extra=head_extra))
    for rel, text in (siblings or {}).items():
        _write(os.path.join(root, *rel.split("/")), text)
        _git(root, "add", rel)
    if siblings:
        _git(root, "commit", "-q", "-m", "siblings")
    code, got = _proof(root, man, [sys.executable, "tests/test_mine.py"], key)
    return code, (got.get("redFirst") or {}).get("basis", json.dumps(got))


def _green_baseline_cases(check):
    head_t = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1")])
    wt_t = _label_suite([(repr(_OLD_LABEL), "mine.v >= 1")], extra=[
        "ROWS = [('the table row is read', 2)]",
        "for lb, want in ROWS:",
        "    check(lb, mine.v == want)"])
    code_t, basis_t = _suite_red("stamp-red-table-", head_t, wt_t, key="sr74")
    check("sr74 a new case whose label comes from a table proves: HEAD's own tests "
          "are green and the fix turns the new case green: exit=%r %s"
          % (code_t, basis_t[:300]),
          code_t == M.E_PROVED and "the table row is read" in basis_t)
    code_n, basis_n = _extra_red(
        "stamp-red-others-", ["check('the old one holds', True)"],
        ["check('the old one holds', True)",
         "ROWS = {'k': 'the dict row is read'}", "check(ROWS['k'], mine.v == 2)"],
        key="sr88")
    check("sr88 a new case whose label is a dict value proves: exit=%r %s"
          % (code_n, basis_n[:260]),
          code_n == M.E_PROVED and "the dict row is read" in basis_n)
    edits = [
        ("a dict value", ["ROWS = {'k': %r}" % (_L,), "check(ROWS['k'], mine.v >= 1)"],
         ["ROWS = {'k': %r}" % (_L,), "check(ROWS['k'], mine.v == 2)"]),
        ("a table row", ["ROWS = [(%r, 1)]" % (_L,), "for lb, want in ROWS:",
                         "    check(lb, mine.v >= want)"],
         ["ROWS = [(%r, 2)]" % (_L,), "for lb, want in ROWS:",
          "    check(lb, mine.v == want)"]),
        ("a label carrying a per-run value", _TMP + [
            "check('the file under %s is read' % (WHERE,), mine.v >= 1)"],
         _TMP + ["check('the file under %s is read' % (WHERE,), mine.v == 2)"]),
    ]
    got = dict((how, _extra_red("stamp-red-edit-", head, wt,
                                key="sr127.%d" % (i,))[0])
               for i, (how, head, wt) in enumerate(edits))
    check("sr127 THE ALLOW CASE: an EXISTING case edited to go red, however its "
          "label is named, proves against a green baseline - the red is the "
          "task's own edit, and the fix turns it green: %r" % (got,),
          all(c == M.E_PROVED for c in got.values()))
    code_s, basis_s = _extra_red(
        "stamp-red-stillred-", ["check('the old one holds', True)"],
        ["check('the old one holds', True)",
         "check('the new case the fix does not fix', mine.v == 3)"], key="sr128")
    check("sr128 a new failing case that still fails with the working tree's "
          "implementation is not proved - the fix run must turn every failure "
          "green: exit=%r %s" % (code_s, basis_s[:300]),
          code_s == M.E_CANNOT_PROVE and "do not all pass" in basis_s)


def _wrapper_cases(check):
    lam = ["expect = lambda n, c: check(n, c, 'saw %r' % (mine.v,))"]
    method = ["class Suite:", "    def expect(self, name, ok):",
              "        check(name, ok, 'saw %r' % (mine.v,))", "s = Suite()"]
    helper = ("def expect(check, name, ok):\n"
              "    check(name, ok, 'saw %r' % (ok,))\n")
    shapes = [
        ("sr81", "a lambda wrapper", lam,
         "expect(%r, mine.v == 2)" % (_NEW_RULE,), None),
        ("sr82", "a method wrapper", method,
         "s.expect(%r, mine.v == 2)" % (_NEW_RULE,), None),
        ("sr83", "a keyword label", [],
         "check(label=%r, ok=mine.v == 2)" % (_NEW_RULE,), None),
        ("sr84", "a wrapper imported from a sibling test module",
         ["from _helpers import expect"],
         "expect(check, %r, mine.v == 2)" % (_NEW_RULE,),
         {"tests/_helpers.py": helper}),
    ]
    for cid, how, base, new, siblings in shapes:
        code, basis = _extra_red("stamp-red-%s-" % (cid,), base + [_GENERIC],
                                 base + [_GENERIC, new], siblings, key=cid)
        check("%s a new case named through %s proves, however its label is "
              "written: exit=%r %s" % (cid, how, code, basis[:260]),
              code == M.E_PROVED and _NEW_RULE in basis)


def _pytest_command_cases(check):
    text = ("FAILED t.py::test_x - assert 1 == 2\n"
            "===== 1 failed, 2 passed in 0.12s =====\n"
            + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
    py = sys.executable
    got = dict((name, (M.classify_run(1, text, cmd)[1] or {}).get("runner"))
               for name, cmd in (("pytest", ["pytest", "-q", "t.py"]),
                                 ("python -m pytest", [py, "-m", "pytest", "t.py"]),
                                 ("bare", [py, "t.py"])))
    check("sr86 with a pytest summary beside a house tally, the command decides "
          "for pytest too - under `pytest` and `python -m pytest` - and a bare "
          "command reads mixed: %r" % (got,),
          got == {"pytest": "pytest", "python -m pytest": "pytest", "bare": None})


def _unittest_cases(check):
    unit_head = _unit_suite(["    def test_old(self):",
                             "        self.assertTrue(mine.v >= 1)"])
    unit_new = _unit_suite(["    def test_old(self):",
                            "        self.assertTrue(mine.v >= 1)",
                            "    def test_new(self):",
                            "        self.assertEqual(mine.v, 2)"])
    unit_edit = _unit_suite(["    def test_old(self):",
                             "        self.assertEqual(mine.v, 2)"])
    verbose = [sys.executable, "tests/test_mine.py", "-v"]
    runs = dict((k, _suite_red("stamp-red-unit-%s-" % (k,), unit_head, wt, cmd,
                               key="sr93.%d" % (i,)))
                for i, (k, wt, cmd) in enumerate((
                    ("new", unit_new, verbose), ("edited", unit_edit, verbose),
                    ("quiet", unit_new, [sys.executable, "tests/test_mine.py"]))))
    check("sr93 THE ALLOW CASE under unittest: with HEAD's own tests green, a new "
          "failing test proves, an existing one edited to fail proves, and so "
          "does a run that names only its failures: %r"
          % (dict((k, (c, b[-160:])) for k, (c, b) in runs.items()),),
          all(c == M.E_PROVED for c, _b in runs.values())
          and "test_new" in runs["new"][1] and "test_old" in runs["edited"][1])
    two = "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                     "class A(unittest.TestCase):", "    def test_x(self):",
                     "        self.assertTrue(True)",
                     "class B(unittest.TestCase):", "    def test_x(self):",
                     "        self.assertTrue(True)",
                     "if __name__ == '__main__':", "    unittest.main()"]) + "\n"
    two_new = two.replace("class B(unittest.TestCase):",
                          "class C(unittest.TestCase):\n    def test_new(self):\n"
                          "        self.assertEqual(mine.v, 2)\n"
                          "class B(unittest.TestCase):")
    code_q, basis_q = _suite_red("stamp-red-classes-", two, two_new,
                                 [sys.executable, "tests/test_mine.py", "-v"],
                                 key="sr103")
    check("sr103 a new unittest test beside two classes sharing a method name "
          "proves: exit=%r %s" % (code_q, basis_q[:300]),
          code_q == M.E_PROVED and "test_new" in basis_q)
    new_rel = "tests/test_new.py"
    root, man = _red_repo("stamp-red-newfile-", _red_test("import mine", "True"),
                          extra={new_rel: _red_test("import mine", "mine.v == 2",
                                                    label="the new file holds a case")},
                          files=["src/mine.py", new_rel])
    code_f, got_f = _red(root, man, [sys.executable, new_rel])
    fix_run = (got_f.get("run") or {}).get("fix") or {}
    check("sr94 a test file that is new at HEAD proves - HEAD's run, made with "
          "it as an empty stub, is green - and the payload records the fix run "
          "with its exit and "
          "how long it took: exit=%r %r" % (code_f, fix_run),
          code_f == M.E_PROVED and isinstance(fix_run.get("seconds"), float)
          and fix_run.get("exit") == 0)
    with open(os.path.join(M_PLUGIN, "reference", "execute-task.md"), "r",
              encoding="utf-8") as fh:
        ref = " ".join(fh.read().split())
    check("sr97 execute-task.md states the rule: HEAD's "
          "own test files must be green on HEAD's code, else narrow the command "
          "to the task's cases, and the fix must turn every failure green",
          all("HEAD's own test files" in t and "GREEN baseline" in t
              and "narrow the command to the task's cases" in t
              and "fix run" in t for t in (ref,)))


def _red_baseline_cases(check):
    py = sys.executable
    shapes = [
        ("sr99", "HEAD already red on a per-run label, the task adding only a "
         "passing case",
         _label_suite([("'the object %r is kept' % (object(),)", "mine.v == 2")]),
         _label_suite([("'the object %r is kept' % (object(),)", "mine.v == 2"),
                       ("'the new pass'", "True")]), None),
        ("sr102", "HEAD red under unittest -f, the task fixing only the first "
         "broken test", _unit_suite(_FAILFAST_HEAD), _unit_suite(_FAILFAST_WT),
         [py, "tests/test_mine.py", "-v", "-f"]),
        ("sr117", "a case already red at HEAD, relabelled while its old label goes "
         "to a new passing case",
         _label_suite([("'the old broken case'", "mine.v == 2")]),
         _label_suite([("'the old broken case'", "True"),
                       ("'the renamed broken case'", "mine.v == 2")]), None),
        ("sr118", "a new failing case beside a case already red at HEAD",
         _label_suite([("'the old broken case'", "mine.v == 2")]),
         _label_suite([("'the old broken case'", "mine.v == 2"),
                       ("'the new failing case'", "mine.v == 2")]), None),
        ("sr119", "two reds at HEAD sharing a label, one relabelled",
         _label_suite([("'the old broken case'", "mine.v == 2"),
                       ("'the old broken case'", "mine.v == 2")]),
         _label_suite([("'the renamed case'", "mine.v == 2"),
                       ("'the old broken case'", "mine.v == 2"),
                       ("'the old broken case'", "True")]), None),
        ("sr120", "two reds at HEAD whose labels share a reading, one relabelled",
         _label_suite([("'the value'", "mine.v == 2"),
                       ("'the value (as read)'", "mine.v == 2")]),
         _label_suite([("'the renamed case'", "mine.v == 2"), ("'the value'", "True"),
                       ("'the value (as read)'", "mine.v == 2")]), None),
        ("sr121", "a failfast set in HEAD's test file itself",
         _unit_main(True), _unit_main(False), [py, "tests/test_mine.py", "-v"]),
        ("sr126", "a house suite that stops quietly after its first red at HEAD",
         _label_suite([], extra=_quiet_stop(True)),
         _label_suite([], extra=_quiet_stop(False)), None),
    ]
    for cid, how, head, wt, cmd in shapes:
        # sr102 stays a real proof: unittest run as a script under -f is the
        # dialect sr109's and sr121's recorded runs were printed in.
        code, basis = _suite_red("stamp-red-%s-" % (cid,), head, wt, cmd,
                                 key=None if cid == "sr102" else cid)
        check("%s %s is not proved: HEAD's own tests are red on HEAD's code, so "
              "the command is already red at HEAD and must be narrowed to the "
              "task's cases: exit=%r %s" % (cid, how, code, basis[:300]),
              code == M.E_CANNOT_PROVE and "already red" in basis
              and "narrow" in basis)
    head = _label_suite([("'the next value is read'", "mine.v >= 1")])
    wt = _label_suite([("'the next value is read'", "mine.v == 2")])
    root, man = _red_repo("stamp-red-rename-", wt, head_test=head,
                          extra={"tests/test_ren.py": wt},
                          files=["src/mine.py", "tests/test_mine.py",
                                 "tests/test_ren.py"])
    os.remove(os.path.join(root, "tests", "test_mine.py"))
    code_r, got_r = _red(root, man, [py, "tests/test_ren.py"])
    basis_r = json.dumps(got_r.get("redFirst"))
    check("sr101 a declared test file renamed, the command naming only the new path: "
          "HEAD's run is made with that path as an empty stub and is green; the "
          "edited case in it fails on HEAD's code and passes with the fix, which "
          "is the proof: exit=%r %s" % (code_r, basis_r[:300]),
          code_r == M.E_PROVED and "laid over as empty files" in basis_r)
    probe = ["import os", "HERE = os.path.dirname(os.path.abspath(__file__))",
             "MARK = os.path.join(HERE, 'skip-the-legacy-case')"]
    head_i = _label_suite([], extra=probe + [
        "if not os.path.exists(MARK):",
        "    check('the legacy field is kept', mine.v == 99)"])
    wt_i = _label_suite([], extra=probe + [
        "open(MARK, 'w').close()",
        "check('the new case', mine.v == 2)"])
    code_i, basis_i = _suite_red("stamp-red-isolated-", head_i, wt_i)
    check("sr129 HEAD's own run is made in a throwaway reset to HEAD: a file the "
          "task's run left behind, which HEAD's test would read and skip its red "
          "case on, is gone - so HEAD's red baseline is seen and the red is not "
          "proved: exit=%r %s" % (code_i, basis_i[:300]),
          code_i == M.E_CANNOT_PROVE and "already red" in basis_i)
    tmp_probe = ["import os, tempfile",
                 "MARK = os.path.join(tempfile.gettempdir(), 'skip-legacy-%d' "
                 "% (os.getppid(),))"]
    head_t = _label_suite([], extra=tmp_probe + [
        "if not os.path.exists(MARK):",
        "    check('the legacy field is kept', mine.v == 99)"])
    wt_t = _label_suite([], extra=tmp_probe + [
        "open(MARK, 'w').close()",
        "check('the new case', mine.v == 2)"])
    code_t, basis_t = _suite_red("stamp-red-tmpdir-", head_t, wt_t)
    mark = os.path.join(tempfile.gettempdir(), "skip-legacy-%d" % (os.getpid(),))
    if os.path.exists(mark):
        os.remove(mark)
    home_probe = ["import os",
                  "MARK = os.path.join(os.path.expanduser('~'), '.skip-legacy-%d' "
                  "% (os.getppid(),))"]
    head_h = _label_suite([], extra=home_probe + [
        "if not os.path.exists(MARK):",
        "    check('the legacy field is kept', mine.v == 99)"])
    wt_h = _label_suite([], extra=home_probe + [
        "open(MARK, 'w').close()",
        "check('the new case', mine.v == 2)"])
    code_h, basis_h = _suite_red("stamp-red-home-", head_h, wt_h)
    home_mark = os.path.join(os.path.expanduser("~"),
                             ".skip-legacy-%d" % (os.getpid(),))
    if os.path.exists(home_mark):
        os.remove(home_mark)
    check("sr132 HEAD's own run gets a home of its own: a file the task's run left "
          "in $HOME, which HEAD's test would read and skip its red case on, is not "
          "there - so the red baseline is seen: exit=%r %s" % (code_h, basis_h[:300]),
          code_h == M.E_CANNOT_PROVE and "already red" in basis_h)
    spec = importlib.util.spec_from_file_location(
        "sweep_selftests_homes",
        os.path.join(_output.REPO_ROOT, "tools", "sweep-selftests.py"))
    sweep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sweep)
    theirs = getattr(sweep, "HOME_VARS", None)
    check("sr133 the home names the baseline and the fix run are given are the "
          "table tools/sweep-selftests.py isolates its children with - one list, "
          "pinned by agreement: %r vs %r" % (M.HOME_VARS, theirs),
          theirs is not None and tuple(M.HOME_VARS) == tuple(theirs))
    check("sr130 HEAD's own run gets a TMPDIR of its own and no user site: a file "
          "the task's run left in its temp directory, which HEAD's test would read "
          "and skip its red case on, is not there - so the red baseline is seen: "
          "exit=%r %s" % (code_t, basis_t[:300]),
          code_t == M.E_CANNOT_PROVE and "already red" in basis_t)
    _new_stage_cases(check)


def _baseline_unit_cases(check):
    py = sys.executable
    green = {"code": 0, "problem": None,
             "text": "PASS a\n" + _TALLY % ("ALL PASS", 1, 1) + "\n"}
    shapes = {
        "a red house run": {"code": 1, "problem": None,
                            "text": "FAIL a (x)\n" + _TALLY % ("SELFTEST FAILED", 0, 1)},
        "a run with no tally": {"code": 1, "problem": None, "text": "boom\n"},
        "a run that could not be made": {"code": None, "text": "",
                                         "problem": "timed out"},
        "exit 0 with a failure counted": {
            "code": 0, "problem": None,
            "text": "FAIL a (x)\n" + _TALLY % ("SELFTEST FAILED", 0, 1)},
        "a pytest run that stopped": {
            "code": 1, "problem": None,
            "text": "!!! stopping after 1 failures !!!\n=== 1 failed in 0.1s ===\n"},
    }
    got = dict((k, M.baseline_problem(h, [py, "t.py"])) for k, h in shapes.items())
    got["green"] = M.baseline_problem(green, [py, "t.py"])
    got["an empty stub run by its script"] = M.baseline_problem(
        {"code": 0, "problem": None, "text": ""}, [py, "tests/test_new.py"])
    got["unittest ran no test"] = M.baseline_problem(
        {"code": 5, "problem": None,
         "text": "\n----\nRan 0 tests in 0.000s\n\nNO TESTS RAN\n"},
        [py, "-m", "unittest", "-v", "tests/test_new.py"])
    got["pytest collected nothing"] = M.baseline_problem(
        {"code": 5, "problem": None, "text": "=== no tests ran in 0.01s ===\n"},
        ["pytest", "tests/test_new.py"])
    got["pytest deselected every case"] = M.baseline_problem(
        {"code": 5, "problem": None, "text": "=== 2 deselected in 0.01s ===\n"},
        ["pytest", "tests/test_old.py", "-k", "test_new_case"])
    got["not made"] = M.baseline_problem(None, [py, "t.py"])
    reds = {
        "a red run, then the stub's empty one, behind exit 5": (
            {"code": 5, "problem": None,
             "text": "FAIL: test_value_is_two (tests.test_old.Old.test_value_is_two)\n"
                     "Ran 1 test in 0.0s\n\nFAILED (failures=1)\n"
                     "Ran 0 tests in 0.0s\n\nNO TESTS RAN\n"},
            ["sh", "-c", "two runs", "--", "-m", "unittest"]),
        "a mixed tally behind exit 5 and NO TESTS RAN": (
            {"code": 5, "problem": None,
             "text": "FAIL a (x)\n" + _TALLY % ("SELFTEST FAILED", 0, 1)
                     + "\nRan 0 tests in 0.0s\n\nNO TESTS RAN\n"},
            [py, "t.py"]),
        "a pytest exit 5 counting an error and no case run": (
            {"code": 5, "problem": None, "text": "=== 1 error in 0.01s ===\n"},
            ["pytest", "tests/test_new.py"]),
        "pytest's red run, then the stub's `no tests ran`, behind exit 5": (
            {"code": 5, "problem": None,
             "text": "FAILED tests/test_old.py::test_value_is_two - assert 1 == 2\n"
                     "==== 1 failed in 0.01s ====\n==== no tests ran in 0.00s ====\n"},
            ["sh", "-c", "pytest tests/test_old.py; pytest tests/test_new.py"]),
        "exit 5 with no tally at all, saying no tests ran": (
            {"code": 5, "problem": None, "text": "no tests ran\n"}, [py, "t.py"]),
    }
    for k, (h, cmd) in reds.items():
        got[k] = M.baseline_problem(h, cmd)
    greens = ("green", "an empty stub run by its script", "unittest ran no test",
              "pytest collected nothing", "pytest deselected every case")
    check("sr104 the baseline is green on exit 0 with no failure counted, or on an "
          "exit 5 whose ONE runner's tally counts no case run and no failure - what a "
          "command naming only new files gives when they are empty stubs, and pytest "
          "gives when -k deselects everything; never on the words alone, a red run "
          "before an empty one, or a mixed tally; and a run not made is never "
          "green: %r"
          % (got,),
          all(got[k] is None for k in greens)
          and all(got[k] and "narrow" in got[k]
                  for k in list(shapes) + ["not made"] + list(reds)))
    summed = M._unittest_tally("Ran 1 test in 0.0s\n\nFAILED (failures=1)\n"
                               "Ran 2 tests in 0.0s\n\nOK\n")
    two_fix = ("FAILED tests/test_new.py::test_always - assert False\n"
               "==== 1 failed in 0.01s ====\n==== 1 passed in 0.01s ====\n")
    p2 = M.fix_problem({"code": 0, "problem": None, "text": two_fix},
                       ["sh", "-c", "pytest tests/test_new.py; pytest tests/test_b.py"],
                       {"runner": "pytest", "collected": 1, "failed": 1}, "")
    p2_tally = M.read_tally(two_fix, None)
    check("sr171 pytest's tally sums every summary line, so a fix run whose first "
          "invocation still fails is not passing because its last one passed: %r %r"
          % (p2, p2_tally),
          p2 is not None and "do not all pass" in p2
          and p2_tally["failed"] == 1 and p2_tally["collected"] == 2)
    check("sr163 unittest's tally counts every `Ran N` line it counts the FAILED "
          "lines of, so two runs read as one tally and not as the last: %r"
          % (summed,), summed["collected"] == 3 and summed["failed"] == 1)
    one = {"code": 0, "problem": None,
           "text": "PASS a\n" + _TALLY % ("ALL PASS", 1, 1) + "\n"}
    fewer = M.fix_problem(one, [py, "t.py"], {"collected": 2}, "")
    same = M.fix_problem(one, [py, "t.py"], {"collected": 1}, "")
    red_fix = M.fix_problem(shapes["a red house run"], [py, "t.py"], {"collected": 1},
                             "")
    check("sr131 the fix run must be green and run no fewer cases than the task's "
          "run - a failing case may not go missing instead of passing: %r"
          % ((fewer, same, red_fix),),
          fewer and "missing" in fewer and same is None
          and red_fix and "do not all pass" in red_fix)
    rel = "tests/t.py"
    failing = [{"id": None, "label": rel + "::test_a", "assertion": True,
                "why": "assert False"},
               {"id": None, "label": rel + "::test_b", "assertion": False,
                "why": "TypeError"}]
    own = M.own_failures(failing, [rel + "::test_a", "tests/t.py::test_b"])
    check("sr63 --case must name a case that failed an assertion in the task's "
          "run: a pytest node id does, a body error does not: %r" % (own,),
          [f["label"] for f in own[0]] == [rel + "::test_a"]
          and own[1] == ["tests/t.py::test_b"])
    root = _seeded_repo("stamp-isolate-")
    os.makedirs(os.path.join(root, "tests"))
    committed = b"x = 1\n\n\n"
    with open(os.path.join(root, "tests", "t.py"), "wb") as fh:
        fh.write(committed)
    _write(os.path.join(root, ".gitignore"), "*.log\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "t")
    _write(os.path.join(root, "tests", "t.py"), "x = 2\n")
    _write(os.path.join(root, "tests", "stray.py"), "left behind\n")
    _write(os.path.join(root, "run.log"), "ignored, left behind\n")
    problem, calls = _frozen_git_timeouts(lambda deadline: M._isolate(root, deadline))
    with open(os.path.join(root, "tests", "t.py"), "rb") as fh:
        back = fh.read()
    left = [p for p in ("tests/stray.py", "run.log")
            if os.path.exists(os.path.join(root, *p.split("/")))]
    check("sr105 the throwaway is reset to HEAD exactly before HEAD's own run: a "
          "rewritten tracked file comes back byte for byte, an untracked and an "
          "ignored file are removed, and every git call runs under the one "
          "deadline: %r" % ((problem, back, left, calls),),
          problem is None and back == committed and not left and calls
          and all(t == _AMPLE_DEADLINE for t in calls))


def _round5_cases(check):
    py = sys.executable
    broken = _label_suite([("'the old broken case'", "mine.v == 2")])
    plus_new = _label_suite([("'the old broken case'", "mine.v == 2"),
                             ("'the new pass'", "True")])
    got = dict((rel, _path_red("stamp-red-path-", rel, broken, plus_new,
                               key="sr107.%d" % (i,)))
               for i, rel in enumerate(("tests/test_café.py", "tests/test_cafe.py")))
    check("sr107 a declared test file whose path git quotes (not plain ASCII) is "
          "found at HEAD like an ASCII one, so HEAD's red baseline is seen: %r"
          % (dict((k, v[0]) for k, v in got.items()),),
          all(v[0] == M.E_CANNOT_PROVE and "already red" in v[1]
              for v in got.values()))
    head_u, wt_u = _unit_suite(_FAILFAST_HEAD), _unit_suite(_FAILFAST_WT)
    runs = dict((" ".join(flags), _suite_red("stamp-red-ff-", head_u, wt_u,
                                             [py, "tests/test_mine.py"] + flags,
                                             key="sr109.%d" % (i,))[0])
                for i, flags in enumerate((["-vf"], ["-fv"], ["-v", "-cf"],
                                           ["-v", "--failf"])))
    runs["sh -c"] = _suite_red("stamp-red-sh-", head_u, wt_u,
                               ["sh", "-c", "%s tests/test_mine.py -v -f"
                                % (_sh_word(py),)], key="sr109.4")[0]
    check("sr109 HEAD red under failfast in any spelling, or under a wrapper, is "
          "not proved - the baseline is red whatever stopped it: %r" % (runs,),
          all(c == M.E_CANNOT_PROVE for c in runs.values()))
    old_u = _unit_suite(["    def test_old(self):",
                         "        self.assertEqual(mine.v, 3)"])
    new_u = _unit_suite(["    def test_old(self):", "        self.assertEqual(mine.v, 3)",
                         "    def test_new(self):", "        self.assertEqual(mine.v, 2)"])
    code_v, basis_v = _suite_red("stamp-red-vv-", old_u, new_u,
                                 [py, "tests/test_mine.py", "-vv"], key="sr110")
    check("sr110 a new test beside an existing one already red at HEAD is not "
          "proved under any runner - narrow the command to the task's cases: "
          "exit=%r %s" % (code_v, basis_v[:300]),
          code_v == M.E_CANNOT_PROVE and "narrow" in basis_v)


def _round5_unit_cases(check):
    root = _seeded_repo("stamp-quoted-")
    rels = ["tests/test_café.py", "tests/t.py"]
    os.makedirs(os.path.join(root, "tests"))
    for rel in rels:
        _write(os.path.join(root, *rel.split("/")), "x = 1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "t")
    (present, problem), calls = _frozen_git_timeouts(
        lambda deadline: M._at_head(root, rels + ["tests/absent.py"], deadline))
    check("sr111 HEAD's file list is read NUL-separated, so a path git quotes is "
          "found exactly like an ASCII one, an absent path is absent, and the git "
          "call runs under the one deadline: %r" % ((present, problem, calls),),
          problem is None and present == set(rels) and calls
          and all(c == _AMPLE_DEADLINE for c in calls))
    root = _seeded_repo("stamp-introduced-")
    _held, calls = _frozen_git_timeouts(
        lambda deadline: M.introduced(root, ["src/mine.py"], "helper_fn", deadline))
    check("sr115 --introduces reads HEAD's implementation files under the one "
          "deadline too: %r" % (calls,),
          calls and all(t == _AMPLE_DEADLINE for t in calls))
    wt = _house_test("import mine", [("old1", "True"), ("new1", "mine.v == 2"),
                                     ("the child writes no bytecode",
                                      "sys.dont_write_bytecode")])
    head = _house_test("import mine", [("old1", "True"),
                                       ("the child writes no bytecode",
                                        "sys.dont_write_bytecode")])
    root_b, man_b = _red_repo("stamp-red-pyc-", wt, head_test=head)
    code_b, got_b = _red(root_b, man_b, [sys.executable, "tests/test_mine.py"])
    basis_b = (got_b.get("redFirst") or {}).get("basis", "")
    check("sr116 every run in the throwaway is made with bytecode writing off - a "
          "file swapped for one of the same size in the same second is otherwise "
          "shadowed by a stale cached copy - and the payload says so: exit=%r %s"
          % (code_b, basis_b[:200]),
          code_b == M.E_PROVED
          and "PASS the child writes no bytecode"
          in ((got_b.get("run") or {}).get("outputTail") or [])
          and "PYTHONDONTWRITEBYTECODE=1"
          in (got_b.get("environment") or {}).get("set", []))


# --- every run isolated; HEAD's baseline first, skipped only on proof ---
def _with_env(name, value, fn):
    """`fn()` with `os.environ[name]` set to `value`, restored after."""
    held = os.environ.get(name)
    os.environ[name] = value
    try:
        return fn()
    finally:
        if held is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = held


def _new_only_repo(prefix):
    """HEAD holds tests/test_old.py, red at HEAD and fixed by the implementation;
    the task declares src/mine.py and a NEW tests/test_new.py asserting nothing."""
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tests"))
    _write(os.path.join(root, "tests", "test_old.py"), "\n".join([
        "import os, sys, unittest", _PATH_LINE, "import mine",
        "class Old(unittest.TestCase):", "    def test_value_is_two(self):",
        "        self.assertEqual(mine.v, 2)"]) + "\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "red at HEAD")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(root, "tests", "test_new.py"), "\n".join([
        "import unittest", "class New(unittest.TestCase):",
        "    def test_new(self):", "        self.assertTrue(True)"]) + "\n")
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["src/mine.py", "tests/test_new.py"]
    task["tests"] = {"mode": "tdd", "add": ["tests/test_new.py: v is two"]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _every_run_cases(check):
    py = sys.executable
    home_case = ("'the home holds no stray config'",
                 "not os.path.exists(os.path.join(os.path.expanduser('~'), "
                 "'.mine-stray'))")
    head = _label_suite([home_case])
    wt = _label_suite([home_case, ("'the new case'", "True")])
    home = _harness.fixture_root("stamp-caller-home-")
    _write(os.path.join(home, ".mine-stray"), "x\n")
    root, man = _red_repo("stamp-red-callerhome-", wt, head_test=head)
    code_h, got_h = _with_env("HOME", home, lambda: _red(
        root, man, [py, "tests/test_mine.py"]))
    check("sr134 a HEAD case red only under the CALLER's home is not credited: the "
          "task's run gets a fresh home as every run does, so that case passes "
          "there and nothing of the task's is red: exit=%r %s"
          % (code_h, json.dumps(got_h.get("redFirst") or got_h.get("note"))[:300]),
          code_h == M.E_NOT_RED and "PASSED in the throwaway" in (got_h.get("note") or ""))
    tmp_case = ("'no stale lock is left in the temp dir'",
                "not os.path.exists(os.path.join(__import__('tempfile')"
                ".gettempdir(), 'mine.lock'))")
    head_t = _label_suite([tmp_case])
    wt_t = _label_suite([tmp_case, ("'the new case'", "True")])
    tmpd = _harness.fixture_root("stamp-caller-tmp-")
    _write(os.path.join(tmpd, "mine.lock"), "x")
    root_t, man_t = _red_repo("stamp-red-callertmp-", wt_t, head_test=head_t)
    code_t, got_t = _with_env("TMPDIR", tmpd, lambda: _red(
        root_t, man_t, [py, "tests/test_mine.py"]))
    check("sr135 ...and the same through the caller's TMPDIR: exit=%r %s"
          % (code_t, json.dumps(got_t.get("redFirst") or got_t.get("note"))[:300]),
          code_t == M.E_NOT_RED and "PASSED in the throwaway" in (got_t.get("note") or ""))
    discover = [py, "-m", "unittest", "discover", "-s", "tests", "-v"]
    root_n, man_n = _new_only_repo("stamp-red-newonly-")
    code_n, got_n = _judged(root_n, man_n, discover, "sr136")
    basis_n = json.dumps(got_n.get("redFirst") or got_n.get("note"))
    check("sr136 every declared test file new at HEAD, the command reaching HEAD's "
          "old tests too (a discovery): HEAD's run, red on those old tests, is "
          "not a green baseline, and the red is not credited: exit=%r %s"
          % (code_n, basis_n[:300]),
          code_n == M.E_CANNOT_PROVE and "narrow" in basis_n)
    root_1, man_1 = _new_only_repo("stamp-red-newonly1-")
    code_1, _got_1 = _judged(root_1, man_1, discover, "sr137", "--case", "test_new")
    check("sr137 ...and with --case naming the new test, still not proved: "
          "exit=%r" % (code_1,), code_1 == M.E_CANNOT_PROVE)
    root_o, man_o = _new_only_repo("stamp-red-newonly2-")
    _write(os.path.join(root_o, "tests", "test_new.py"), "\n".join([
        "import os, sys, unittest", _PATH_LINE, "import mine",
        "class New(unittest.TestCase):", "    def test_new(self):",
        "        self.assertEqual(mine.v, 2)",
        "if __name__ == '__main__':", "    unittest.main()"]) + "\n")
    cmd_o = [py, "tests/test_new.py", "-v"]
    code_o, got_o = _judged(root_o, man_o, cmd_o, "sr138")
    basis_o = (got_o.get("redFirst") or {}).get("basis", "")
    check("sr138 THE ALLOW CASE: a command naming ONLY a test file new at HEAD "
          "proves - the file HEAD lacks is the one stubbed for HEAD's run, that "
          "run's green record is a green baseline, and the basis says so: "
          "exit=%r %r stubs handed %r %s"
          % (code_o, got_o.get("baseline"), _stubs_handed(got_o), basis_o[:300]),
          _new_only_proved(code_o, got_o))
    # The judged path is `red`'s own code, not a copy of it: each of these
    # rewrites one line of `run_red` in a fresh copy of the module, and the
    # judged case must see it - a copy of those lines in `_judged` would not.
    emptied = _mutated_module(
        'stubs = [rel for rel in state["new"] if rel not in state["absent"]]',
        'stubs = []', "sv_jd1")
    code_m, got_m = _judged(root_o, man_o, cmd_o, "sr138", module=emptied)
    check("jd1 with `run_red`'s stub list for HEAD's run emptied, sr138's judged "
          "run sees it: HEAD's run is handed no stub, and sr138's own check "
          "fails: exit=%r stubs handed %r" % (code_m, _stubs_handed(got_m)),
          _stubs_handed(got_m) == [] and not _new_only_proved(code_m, got_m))
    unowed = _mutated_module("owes_fix = verdict1 == V_RED and baseline_problem(",
                             "owes_fix = False and baseline_problem(", "sv_jd2")
    try:
        _judged(root_o, man_o, cmd_o, "sr138", module=unowed)
        refused = None
    except AssertionError as exc:
        refused = str(exc)
    check("jd2 with `run_red`'s owed-fix-run predicate rewritten to owe none, "
          "sr138's judged run refuses its record, which holds a fix run `red` "
          "no longer starts: %r" % (refused,),
          refused is not None and "holds the fix run" in refused)
    detail = repr([(i, i + 1) for i in range(20000)])
    long_fail = {"id": None, "label": "the pairs round-trip (saw %s)" % (detail,),
                 "assertion": True, "why": "house FAIL"}
    code = "\n".join([
        "import sys, tracemalloc", "sys.path.insert(0, %r)" % (_output.TESTS_DIR,),
        "import _harness, _loader",
        "M = _loader.load_script('stamp-verification.py', modname='sv_forms')",
        "d = repr([(i, i + 1) for i in range(20000)])",
        "f = {'id': None, 'label': 'the pairs round-trip (saw %s)' % (d,),"
        " 'assertion': True, 'why': 'house FAIL'}",
        "tracemalloc.start()",
        "own, refused = M.own_failures([f], ['the pairs round-trip'])",
        "print(len(own), len(refused), tracemalloc.get_traced_memory()[1])"])
    try:
        proc = subprocess.run([py, "-c", code], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True,
                              timeout=_harness.stage_timeout())
        out = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    except subprocess.TimeoutExpired:
        out = "timed out"
    parts = out.split()
    rss_mb = (int(parts[2]) // (1 << 20)
              if len(parts) == 3 and parts[2].isdigit() else None)
    check("sr139 --case names a label beside a long parenthesised detail in linear "
          "memory - no prefix of the line is built; measured with tracemalloc, "
          "which every platform has: %r (%r MB peak) %d chars"
          % (out, rss_mb, len(long_fail["label"])),
          parts[:2] == ["1", "0"] and rss_mb is not None and rss_mb < 8)
    # The task's run leaves a marker where the fix run would read it, and its new
    # case passes on that marker alone - the fix (v = 2) never satisfies it. Only
    # a fix run with a home, a temp directory and a tree of its own sees the case
    # stay red.
    channels = [
        ("sr142", "its home", "os.path.join(os.path.expanduser('~'), "
                              "'.fix-mark-%d' % (os.getppid(),))"),
        ("sr143", "its temp directory", "os.path.join(__import__('tempfile')"
                                        ".gettempdir(), 'fix-mark-%d' % (os.getppid(),))"),
        ("sr144", "the throwaway tree", "os.path.join(os.path.dirname("
                                        "os.path.abspath(__file__)), 'fix-mark')"),
    ]
    head_f = _label_suite([("'the old one holds'", "True")])
    for cid, where_ch, mark in channels:
        wt_f = _label_suite([("'the old one holds'", "True")], extra=[
            "import atexit", "MARK = %s" % (mark,),
            "check('the new case', os.path.exists(MARK) or mine.v == 3)",
            "atexit.register(lambda: open(MARK, 'w').close())"])
        code_f, basis_f = _suite_red("stamp-red-%s-" % (cid,), head_f, wt_f)
        for leftover in (os.path.join(os.path.expanduser("~"),
                                      ".fix-mark-%d" % (os.getpid(),)),
                         os.path.join(tempfile.gettempdir(),
                                      "fix-mark-%d" % (os.getpid(),))):
            if os.path.exists(leftover):
                os.remove(leftover)
        check("%s the fix run gets %s of its own: a marker the task's run left "
              "there, on which alone its new case passes, is not there, so the "
              "case stays red with the fix and is not proved: exit=%r %s"
              % (cid, where_ch, code_f, basis_f[:240]),
              code_f == M.E_CANNOT_PROVE and "do not all pass" in basis_f)


# --- the baseline reaches what the task's run reaches; only located reds count --
_NEW_TRIVIAL = "\n".join(["import unittest", "class New(unittest.TestCase):",
                          "    def test_new(self):", "        self.assertTrue(True)"]) + "\n"
_OLD_RED = "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                      "class Old(unittest.TestCase):",
                      "    def test_value_is_two(self):",
                      "        self.assertEqual(mine.v, 2)"]) + "\n"


def _reach_repo(prefix, new_text=_NEW_TRIVIAL, old_text=_OLD_RED, declare_old=False,
                wt_old=None):
    """HEAD holds a unittest package `tests/` with test_old.py (red at HEAD by
    default, fixed by the implementation); the task declares src/mine.py and a
    NEW tests/test_new.py - and test_old.py too when `declare_old`."""
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tests"))
    _write(os.path.join(root, "tests", "__init__.py"), "")
    _write(os.path.join(root, "tests", "test_old.py"), old_text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "at HEAD")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(root, "tests", "test_new.py"), new_text)
    if wt_old is not None:
        _write(os.path.join(root, "tests", "test_old.py"), wt_old)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = (["src/mine.py", "tests/test_new.py"]
                     + (["tests/test_old.py"] if declare_old else []))
    task["tests"] = {"mode": "tdd", "add": ["tests/test_new.py: v is two"]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _tree_repo(prefix, head, wt, declared, moves=()):
    """HEAD holds `head` (`{rel: text}`) beside the seeded src/mine.py; the
    working tree fixes mine.py, `git mv`s each `(old, new)` of `moves` and then
    writes `wt`; the task declares src/mine.py and `declared`."""
    root = _seeded_repo(prefix)

    def put(rel, text):
        path = os.path.join(root, *rel.split("/"))
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        _write(path, text)
    for rel, text in head.items():
        put(rel, text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "at HEAD")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    for old, new in moves:
        _git(root, "mv", old, new)
    for rel, text in wt.items():
        put(rel, text)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["src/mine.py"] + list(declared)
    task["tests"] = {"mode": "tdd", "add": ["%s: v is two" % (declared[0],)]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _moved_cases(check):
    py = sys.executable
    unit = [py, "-m", "unittest", "-v"]
    head = {"tests/__init__.py": "", "tests/test_old.py": _OLD_RED}
    move = [("tests/test_old.py", "tests/test_moved.py")]
    red_shapes = [
        ("sr164", "HEAD's red file `git mv`d, unchanged, the new path declared",
         head, {}, ["tests/test_moved.py"], move, "tests/test_moved.py"),
        ("sr165", "the same rename with both paths declared", head, {},
         ["tests/test_moved.py", "tests/test_old.py"], move, "tests/test_moved.py"),
        ("sr166", "a verbatim copy of HEAD's red class in a new declared file", head,
         {"tests/test_new.py": _OLD_RED}, ["tests/test_new.py"], (),
         "tests/test_new.py"),
    ]
    for cid, how, head_files, wt, declared, moves, target in red_shapes:
        root, man = _tree_repo("stamp-red-%s-" % (cid,), head_files, wt, declared,
                               moves)
        code, got = _judged(root, man, unit + [target], cid)
        basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
        check("%s %s does not get HEAD's red credited - an ast-identical def under "
              "the same class and name anywhere in HEAD's test files is HEAD's "
              "case: exit=%r %s" % (cid, how, code, basis[:400]),
              code == M.E_CANNOT_PROVE and "HEAD's tests/test_old.py" in basis)
    edited = _OLD_RED.replace("assertEqual(mine.v, 2)", "assertEqual(2, mine.v)")
    root, man = _tree_repo("stamp-red-sr167-", head, {"tests/test_moved.py": edited},
                           ["tests/test_moved.py"], move)
    code, got = _red(root, man, unit + ["tests/test_moved.py"])
    basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
    check("sr167 THE ALLOW CASE: a case EDITED in a renamed file is the task's and "
          "proves: exit=%r %s" % (code, basis[:400]),
          code == M.E_PROVED and "test_value_is_two" in basis)
    legacy = "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                        "class Old(unittest.TestCase):",
                        "    def test_value_is_two(self):",
                        "        self.assertEqual(mine.v, 2)"]) + "\n"
    reach = "\n".join(["import os, sys, unittest",
                       "sys.path.insert(0, os.path.join(os.path.dirname("
                       "os.path.abspath(__file__)), '..', 'legacy'))",
                       "from test_old import Old", "class New(unittest.TestCase):",
                       "    def test_new(self):", "        self.assertTrue(True)"]) + "\n"
    decoy = "\n".join(["import unittest", "class Old(unittest.TestCase):",
                       "    def test_value_is_two(self):",
                       "        self.assertTrue(True)"]) + "\n"
    root, man = _tree_repo("stamp-red-sr168-",
                           {"tests/__init__.py": "", "legacy/test_old.py": legacy},
                           {"tests/test_new.py": reach, "tests/test_old.py": decoy},
                           ["tests/test_new.py", "tests/test_old.py"])
    code, got = _judged(root, man, unit + ["tests/test_new.py"], "sr168")
    basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
    check("sr168 a module name whose trailing components also name an undeclared "
          "file HEAD has (legacy/test_old.py) is not mapped to the declared one that "
          "shares them: exit=%r %s" % (code, basis[:400]),
          code == M.E_CANNOT_PROVE and "no declared test file" in basis)
    rebinds = [
        ("sr169", "a class-body assignment after the def rebinds the case to HEAD's "
         "function", "\n".join([
             "import unittest", "from tests import test_old",
             "class New(unittest.TestCase):", "    def test_value_is_two(self):",
             "        self.assertTrue(True)",
             "    test_value_is_two = test_old.Old.test_value_is_two"]) + "\n"),
        ("sr170", "a module-level `New = type(...)` after class New rebinds the class",
         "\n".join([
             "import unittest", "from tests import test_old",
             "class New(unittest.TestCase):", "    def test_value_is_two(self):",
             "        self.assertTrue(True)",
             "New = type('New', (test_old.Old,), {})"]) + "\n"),
    ]
    for cid, how, text in rebinds:
        root, man = _tree_repo("stamp-red-%s-" % (cid,), head,
                               {"tests/test_new.py": text}, ["tests/test_new.py"])
        code, got = _judged(root, man, unit + ["tests/test_new.py"], cid)
        basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
        check("%s %s - the def is not what runs, so it is not credited: exit=%r %s"
              % (cid, how, code, basis[:400]),
              code == M.E_CANNOT_PROVE and "does not define it" in basis)



def _binding_cases(check):
    py = sys.executable
    unit = [py, "-m", "unittest", "-v"]
    head = {"tests/__init__.py": "", "tests/test_old.py": _OLD_RED}
    own_red = "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                         "class New(unittest.TestCase):",
                         "    def test_new_two(self):",
                         "        self.assertEqual(mine.v, 2)",
                         "New.maxDiff = None"]) + "\n"
    root, man = _tree_repo("stamp-red-sr175-", head, {"tests/test_new.py": own_red},
                           ["tests/test_new.py"])
    code, got = _judged(root, man, unit + ["tests/test_new.py"], "sr175")
    basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
    check("sr175 THE ALLOW CASE: a new red case whose class gets `New.maxDiff = None` "
          "after it proves - an attribute assignment rebinds no name: exit=%r %s"
          % (code, basis[:400]),
          code == M.E_PROVED and "test_new_two" in basis)
    rebinds = [
        ("sr176", "a class-body `with ... as test_value_is_two` after the def", "\n".join([
            "import contextlib, unittest", "from tests import test_old",
            "class New(unittest.TestCase):", "    def test_value_is_two(self):",
            "        self.assertTrue(True)",
            "    with contextlib.nullcontext(test_old.Old.test_value_is_two)"
            " as test_value_is_two:", "        pass"]) + "\n"),
        ("sr177", "a class-body walrus after the def", "\n".join([
            "import unittest", "from tests import test_old",
            "class New(unittest.TestCase):", "    def test_value_is_two(self):",
            "        self.assertTrue(True)",
            "    (test_value_is_two := test_old.Old.test_value_is_two)"]) + "\n"),
    ]
    for cid, how, text in rebinds:
        root, man = _tree_repo("stamp-red-%s-" % (cid,), head,
                               {"tests/test_new.py": text}, ["tests/test_new.py"])
        code, got = _judged(root, man, unit + ["tests/test_new.py"], cid)
        basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
        check("%s %s rebinds the case to HEAD's function, so the def is not what "
              "runs and HEAD's red is not credited: exit=%r %s"
              % (cid, how, code, basis[:400]),
              code == M.E_CANNOT_PROVE and "does not define it" in basis)
    passing = ["import unittest", "from tests import test_old",
               "class New(unittest.TestCase):", "    def test_value_is_two(self):",
               "        self.assertTrue(True)"]
    replaced = [
        ("sr184", "a module-level `New.test_value_is_two = ...` after the class",
         "New.test_value_is_two = test_old.Old.test_value_is_two"),
        ("sr185", "a module-level `setattr(New, 'test_value_is_two', ...)`",
         "setattr(New, 'test_value_is_two', test_old.Old.test_value_is_two)"),
    ]
    for cid, how, line in replaced:
        root, man = _tree_repo("stamp-red-%s-" % (cid,), head,
                               {"tests/test_new.py": "\n".join(passing + [line]) + "\n"},
                               ["tests/test_new.py"])
        code, got = _judged(root, man, unit + ["tests/test_new.py"], cid)
        basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
        check("%s %s replaces the passing def with HEAD's function, so the def is not "
              "what runs and HEAD's red is not credited: exit=%r %s"
              % (cid, how, code, basis[:400]),
              code == M.E_CANNOT_PROVE and "does not define it" in basis)
    legacy = "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                        "class Old(unittest.TestCase):",
                        "    def test_value_is_two(self):",
                        "        self.assertEqual(mine.v, 2)"]) + "\n"
    reach = "\n".join(["import os, sys, unittest",
                       "sys.path.insert(0, os.path.join(os.path.dirname("
                       "os.path.abspath(__file__)), '..', 'legacy'))",
                       "from test_old import Old", "class New(unittest.TestCase):",
                       "    def test_new(self):", "        self.assertTrue(True)"]) + "\n"
    decoy = "\n".join(["import unittest", "class Old(unittest.TestCase):",
                       "    def test_value_is_two(self):",
                       "        self.assertTrue(True)"]) + "\n"
    root, man = _tree_repo("stamp-red-sr178-",
                           {"tests/__init__.py": "", "legacy/test_old.py": legacy},
                           {"tests/test_new.py": reach, "test_old.py": decoy},
                           ["tests/test_new.py", "test_old.py"])
    code, got = _judged(root, man, unit + ["tests/test_new.py"], "sr178")
    basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
    check("sr178 a unittest module that EXACTLY names a declared file is still not "
          "mapped to it when an undeclared file HEAD has (legacy/test_old.py) ends "
          "with the same path - unittest found it through sys.path: exit=%r %s"
          % (code, basis[:400]),
          code == M.E_CANNOT_PROVE and "no declared test file" in basis)
    suite = _house_test("import mine", [("old1", "mine.v == 2")])
    house = [
        ("sr179", "HEAD's red house suite `git mv`d, unchanged", {
            "tests/test_hold.py": suite}, {}, ["tests/test_hmoved.py"],
         [("tests/test_hold.py", "tests/test_hmoved.py")], "tests/test_hmoved.py"),
        ("sr180", "a verbatim copy of HEAD's red house suite", {
            "tests/test_hold.py": suite}, {"tests/test_hcopy.py": suite},
         ["tests/test_hcopy.py"], (), "tests/test_hcopy.py"),
    ]
    for cid, how, head_files, wt, declared, moves, script in house:
        root, man = _tree_repo("stamp-red-%s-" % (cid,), head_files, wt, declared,
                               moves)
        code, got = _judged(root, man, [py, script], cid)
        basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
        check("%s %s is not credited under a house run - the script is identical to "
              "HEAD's tests/test_hold.py: exit=%r %s" % (cid, how, code, basis[:400]),
              code == M.E_CANNOT_PROVE and "HEAD's tests/test_hold.py" in basis)
    fresh = _house_test("import mine", [("new1", "mine.v == 2")])
    root, man = _tree_repo("stamp-red-sr181-", {"tests/test_hold.py": suite},
                           {"tests/test_hnew.py": fresh}, ["tests/test_hnew.py"])
    code, got = _judged(root, man, [py, "tests/test_hnew.py"], "sr181")
    basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
    check("sr181 THE ALLOW CASE: a NEW house suite with its own red case still proves: "
          "exit=%r %s" % (code, basis[:400]),
          code == M.E_PROVED and "new1" in basis)


def _reach_cases(check):
    py = sys.executable
    unit = [py, "-m", "unittest", "-v"]
    importing = "\n".join(["import os, sys, unittest",
                           "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))",
                           "from test_old import Old", "class New(unittest.TestCase):",
                           "    def test_new(self):", "        self.assertTrue(True)"]) + "\n"
    shapes = [
        ("sr145", "a second argument naming HEAD's red module by its dotted name",
         _NEW_TRIVIAL, unit + ["tests/test_new.py", "tests.test_old"], None),
        ("sr146", "a new test file that imports HEAD's red TestCase", importing,
         unit + ["tests/test_new.py"], None),
        ("sr147", "a shell wrapper whose script is a discovery",
         _NEW_TRIVIAL, ["sh", "-c", _sh_word(py) + " -m unittest discover -s tests -v",
                        "tests/test_new.py"], None),
        ("sr148", "HEAD's red file deleted in the working tree, undeclared, named "
         "beside the new file", _NEW_TRIVIAL,
         unit + ["tests/test_new.py", "tests/test_old.py"], "delete"),
        ("sr153", "a new TestCase that subclasses HEAD's red one and so inherits its "
         "case", importing.replace("class New(unittest.TestCase):", "class New(Old):"),
         unit + ["tests/test_new.py"], None),
    ]
    for cid, how, new_text, cmd, edit in shapes:
        root, man = _reach_repo("stamp-red-%s-" % (cid,), new_text=new_text)
        if edit == "delete":
            os.remove(os.path.join(root, "tests", "test_old.py"))
        code, got = _judged(root, man, cmd, cid)
        basis = json.dumps(got.get("redFirst") or got.get("note"))
        check("%s a new test file that asserts nothing, with %s, does not get HEAD's "
              "red credited: exit=%r %s" % (cid, how, code, basis[:300]),
              code == M.E_CANNOT_PROVE)
    fixing = "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                        "class New(unittest.TestCase):", "    def test_new(self):",
                        "        self.assertEqual(mine.v, 2)"]) + "\n"
    root, man = _reach_repo("stamp-red-reach-new-", new_text=fixing,
                            old_text=_OLD_RED.replace("assertEqual(mine.v, 2)",
                                                      "assertTrue(mine.v >= 1)"))
    code_n, got_n = _judged(root, man, unit + ["tests/test_new.py"], "sr149")
    basis_n = (got_n.get("redFirst") or {}).get("basis", "")
    check("sr149 THE ALLOW CASE: a new test file whose own case fails on HEAD's code "
          "and passes with the fix proves - its stub baseline is green, and the "
          "failure is located in it: exit=%r %s" % (code_n, basis_n[:300]),
          code_n == M.E_PROVED and "test_new" in basis_n)
    by_package = "\n".join(["import unittest", "from tests.test_old import Old",
                            "class New(unittest.TestCase):", "    def test_new(self):",
                            "        self.assertTrue(True)"]) + "\n"
    loading = "\n".join(["import unittest", "class New(unittest.TestCase):",
                         "    def test_new(self):", "        self.assertTrue(True)",
                         "def load_tests(loader, tests, pattern):",
                         "    import tests.test_old as o",
                         "    tests.addTests(loader.loadTestsFromModule(o))",
                         "    return tests"]) + "\n"
    same_name = "\n".join(["import unittest", "from tests import test_old",
                           "class New(test_old.Old):", "    def test_new(self):",
                           "        self.assertTrue(True)",
                           "class Other(unittest.TestCase):",
                           "    def test_value_is_two(self):",
                           "        self.assertTrue(True)"]) + "\n"
    declared_old = [
        ("sr157", "imports HEAD's red class from a DECLARED, unchanged test file",
         by_package, True, "unchanged"),
        ("sr158", "adds a DECLARED, unchanged test module through load_tests",
         loading, True, "unchanged"),
        ("sr159", "inherits HEAD's red case while an unrelated class defines one of "
         "the same name", same_name, False, "class New"),
    ]
    for cid, how, new_text, declare, why in declared_old:
        root, man = _reach_repo("stamp-red-%s-" % (cid,), new_text=new_text,
                                declare_old=declare)
        code, got = _judged(root, man, unit + ["tests/test_new.py"], cid)
        basis = (got.get("redFirst") or {}).get("basis", "") or json.dumps(got)
        check("%s a new test file that %s does not get HEAD's red credited, and the "
              "basis says why: exit=%r %s" % (cid, how, code, basis[:400]),
              code == M.E_CANNOT_PROVE and why in basis)
    two = "%s -m unittest -v tests/test_old.py; %s -m unittest -v tests/test_new.py" % (
        _sh_word(py), _sh_word(py))
    root_z, man_z = _reach_repo("stamp-red-sr160-", new_text=fixing, declare_old=True)
    code_z, got_z = _red(root_z, man_z, ["sh", "-c", two, "--", "-m", "unittest"],
                         "--case", "test_value_is_two")
    basis_z = (got_z.get("redFirst") or {}).get("basis", "") or json.dumps(got_z)
    check("sr160 HEAD's red run followed by the stub's empty one is not a green "
          "baseline behind exit 5 - HEAD's red case is not credited: exit=%r %s"
          % (code_z, basis_z[:400]),
          code_z == M.E_CANNOT_PROVE and "narrow" in basis_z)
    root_d, man_d = _reach_repo("stamp-red-sr161-", new_text=fixing,
                                old_text=_OLD_RED.replace("assertEqual(mine.v, 2)",
                                                          "assertTrue(mine.v >= 1)"))
    code_d, got_d = _judged(root_d, man_d, [py, "-m", "unittest", "discover", "-s",
                                            "tests", "-v"], "sr161")
    basis_d = (got_d.get("redFirst") or {}).get("basis", "") or json.dumps(got_d)
    check("sr161 THE ALLOW CASE: `unittest discover -s tests` prints the new module "
          "as `test_new`, which names the one declared tests/test_new.py by its "
          "dotted suffix - the new red case proves: exit=%r %s"
          % (code_d, basis_d[:400]),
          code_d == M.E_PROVED and "test_new" in basis_d)
    green_old = _OLD_RED.replace("assertEqual(mine.v, 2)", "assertTrue(mine.v >= 1)")
    root_e, man_e = _reach_repo("stamp-red-reach-edit-", new_text=_NEW_TRIVIAL,
                                old_text=green_old, declare_old=True,
                                wt_old=_OLD_RED)
    code_e, got_e = _judged(root_e, man_e, unit + ["tests/test_new.py",
                                                  "tests/test_old.py"], "sr150")
    basis_e = (got_e.get("redFirst") or {}).get("basis", "")
    check("sr150 THE ALLOW CASE: a command naming a new test file AND an edited old "
          "one still gets a green baseline - the new file a stub, the old one "
          "HEAD's - and the edited case proves: exit=%r %s" % (code_e, basis_e[:300]),
          code_e == M.E_PROVED and "test_value_is_two" in basis_e)


def _located_cases(check):
    py = sys.executable
    tests = ["tests/test_new.py"]
    unit = [py, "-m", "unittest", "-v", "tests/test_new.py"]
    root = os.path.join(os.sep, "abs", "repo")
    rows = {
        "a pytest node id in the new file": (
            {"label": "tests/test_new.py::New::test_x"}, "pytest", ["pytest"],
            tests, "tests/test_new.py"),
        "a pytest node id into HEAD's old file": (
            {"label": "tests/test_old.py::Old::test_value_is_two"}, "pytest",
            ["pytest"], tests, None),
        "a pytest node id relative to a rootdir under tests/": (
            {"label": "test_new.py::test_x"}, "pytest", ["pytest"], tests,
            "tests/test_new.py"),
        "unittest -v locating the new module": (
            {"module": "tests.test_new"}, "unittest", unit, tests, "tests/test_new.py"),
        "unittest discover -s tests, the module relative to tests/": (
            {"module": "test_new"}, "unittest", unit, tests, "tests/test_new.py"),
        "a bare module two declared files end with": (
            {"module": "test_new"}, "unittest", unit,
            ["a/test_new.py", "b/test_new.py"], None),
        "unittest -v locating HEAD's module (imported)": (
            {"module": "test_old"}, "unittest", unit, tests, None),
        "unittest with no location": ({"module": None}, "unittest", unit, tests, None),
        "unittest __main__ of the one declared script": (
            {"module": "__main__"}, "unittest", [py, "tests/test_new.py", "-v"], tests,
            "tests/test_new.py"),
        "__main__ of the script spelled ./": (
            {"module": "__main__"}, "unittest", [py, "./tests/test_new.py"], tests,
            "tests/test_new.py"),
        "__main__ of the script spelled absolute under the repository": (
            {"module": "__main__"}, "unittest",
            [py, os.path.join(root, "tests", "test_new.py")], tests,
            "tests/test_new.py"),
        "__main__ of `python -m tests.test_new`": (
            {"module": "__main__"}, "unittest", [py, "-m", "tests.test_new"], tests,
            "tests/test_new.py"),
        "a house run of the one declared script": (
            {}, "house", [py, "tests/test_new.py"], tests, "tests/test_new.py"),
        "a house run through a runner": (
            {}, "house", [py, "-m", "runner"], tests, None),
        "a house run under `-m unittest`": (
            {}, "house", [py, "-m", "unittest", "tests/test_new.py"], tests, None),
    }
    got = dict((k, (M.case_site(f, runner, declared, cmd, (root,)) or (None,))[0])
               for k, (f, runner, cmd, declared, _w) in rows.items())
    shared = ["legacy/test_new.py", "tests/test_old.py"]
    tails = {
        "a tail an undeclared HEAD file shares": M.case_site(
            {"module": "test_new", "qual": ["test_new", "New"]}, "unittest", tests,
            unit, (root,), shared),
        "the full module, when another HEAD file ends with it": M.case_site(
            {"module": "tests.test_new", "qual": ["tests", "test_new", "New"]},
            "unittest", tests, unit, (root,), ["legacy/tests/test_new.py"]),
        "the full module, no other file ending with it": M.case_site(
            {"module": "tests.test_new", "qual": ["tests", "test_new", "New"]},
            "unittest", tests, unit, (root,), shared),
        "a pytest node id's real path, whatever else ends with it": M.case_site(
            {"label": "tests/test_new.py::New::test_x", "id": "test_x"}, "pytest",
            tests, ["pytest"], (root,), ["legacy/tests/test_new.py"]),
        "a tail no other HEAD file shares": M.case_site(
            {"module": "test_new", "qual": ["test_new", "New"]}, "unittest", tests,
            unit, (root,), ["tests/test_old.py"]),
        "a nested class, the module the longest declared prefix": M.case_site(
            {"module": "tests.test_new.Outer",
             "qual": ["tests", "test_new", "Outer", "Inner"], "id": "test_x"},
            "unittest", tests, unit, (root,), ()),
    }
    tails = dict((k, v and (v[0], v[1])) for k, v in tails.items())
    walk_root = _harness.fixture_root("stamp-walk-")
    for rel in (".git/objects/x", "legacy/test_new.py", "top.py"):
        path = os.path.join(walk_root, *rel.split("/"))
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        _write(path, "")
    walked = sorted(M._throwaway_files(walk_root))
    binds = [
        ("New.maxDiff = None", "New", False),
        ("REG[New] = 1", "New", False),
        ("test_x.__doc__ = 'x'", "test_x", False),
        ("del New.x", "New", False),
        ("x: int", "x", False),
        ("x: int = 1", "x", True),
        ("a, *test_x = (1, 2)", "test_x", True),
        ("[a, (b, test_x)] = [1, (2, 3)]", "test_x", True),
        ("(test_x := 1)", "test_x", True),
        ("print([(test_x := i) for i in range(2)])", "test_x", True),
        ("f = lambda: (test_x := 1)", "test_x", False),
        ("with open('f') as test_x:\n    pass", "test_x", True),
        ("with open('f') as (a, test_x):\n    pass", "test_x", True),
        ("for test_x in range(2):\n    pass", "test_x", True),
        ("for i in range(2):\n    test_x = i", "test_x", False),
        ("print([test_x for test_x in range(2)])", "test_x", False),
        ("import os.path as test_x", "test_x", True),
        ("import test_x.sub", "test_x", True),
        ("from m import *", "test_x", True),
        ("del test_x", "test_x", True),
        ("if True:\n    (test_x := 1)", "test_x", False),
        ("try:\n    (test_x := 1)\nexcept Exception:\n    pass", "test_x", False),
    ]
    if sys.version_info >= (3, 9):
        # A decorator may be any expression only from 3.9; 3.8 cannot parse it.
        binds += [
            ("@(test_x := deco)\ndef f():\n    pass", "test_x", True),
        ]
    if sys.version_info >= (3, 10):
        binds += [
            ("match v:\n    case [test_x, *_]:\n        pass", "test_x", True),
            ("match v:\n    case {'k': 1, **test_x}:\n        pass", "test_x", True),
            ("match v:\n    case int() as test_x:\n        pass", "test_x", True),
            ("match v:\n    case Point(x=test_x.y):\n        pass", "test_x", False),
        ]
    wrong = [(src, name, want) for src, name, want in binds
             if M._binds(ast.parse(src).body[0], name) != want]
    check("sr182 only a real binding of the name counts - a Name target through "
          "tuples, lists and starred, never under an attribute or subscript; a walrus "
          "outside a nested scope; `with ... as`, a `for` target, a match capture, "
          "an import, a def, a class, a `del` - so `New.maxDiff = None` rebinds "
          "nothing: %d rows, wrong %r" % (len(binds), wrong), not wrong)
    suite_text = "import sys\nprint('ALL PASS: 1/1 cases passed')\n"
    head_modules = {M.module_key(suite_text): "tests/test_hold.py"}

    def house(text, modules):
        scope = {"tests": ["tests/test_h.py"], "cmd": [py, "tests/test_h.py"],
                 "roots": (root,), "wt": {"tests/test_h.py": text},
                 "head_defs": {}, "head_modules": modules, "others": ()}
        return M.credit_problem({"id": None, "label": "x"}, "house", scope)
    housed = {
        "identical to a HEAD suite": house(suite_text, head_modules),
        "the same module, a comment and blank lines added": house(
            "# moved\n\n" + suite_text, head_modules),
        "a suite of its own": house(suite_text + "print('new1')\n", head_modules),
        "HEAD's tree unread": house(suite_text + "print('new1')\n", None),
    }
    check("sr183 a house run's script is compared whole with HEAD's test files by "
          "module ast - identical or differing only in layout is HEAD's suite, an "
          "edited one is its own, and an unread HEAD refuses: %r" % (housed,),
          bool(housed["identical to a HEAD suite"])
          and "HEAD's tests/test_hold.py" in housed["identical to a HEAD suite"]
          and bool(housed["the same module, a comment and blank lines added"])
          and housed["a suite of its own"] is None
          and bool(housed["HEAD's tree unread"]))
    base = "class New:\n    def test_x(self):\n        pass\n"
    nested = ("class Outer:\n    class Inner:\n        def test_x(self):\n"
              "            pass\n")
    replacing = [
        ("the case's own attribute replaced", base + "New.test_x = f\n", ["New"], False),
        ("replaced through a tuple target", base + "(New.test_x, a) = (f, 1)\n",
         ["New"], False),
        ("replaced by an augmented assignment", base + "New.test_x += f\n", ["New"],
         False),
        ("replaced by an annotated assignment", base + "New.test_x: object = f\n",
         ["New"], False),
        ("a for target", base + "for New.test_x in [f]:\n    pass\n", ["New"], False),
        ("a with target", base + "with ctx() as New.test_x:\n    pass\n", ["New"],
         False),
        ("a with target inside a tuple", base + "with ctx() as (New.test_x, b):\n"
         "    pass\n", ["New"], False),
        ("an annotation with no value binds nothing", base + "New.test_x: int\n",
         ["New"], True),
        ("setattr with the literal name", base + "setattr(New, 'test_x', f)\n",
         ["New"], False),
        ("setattr inside an assignment", base + "_ = setattr(New, 'test_x', f)\n",
         ["New"], False),
        ("a nested chain replaced at module level",
         nested + "Outer.Inner.test_x = f\n", ["Outer", "Inner"], False),
        ("a nested chain replaced in the outer class body",
         nested.replace("            pass\n", "            pass\n    Inner.test_x = f\n"),
         ["Outer", "Inner"], False),
        ("another attribute of the class", base + "New.maxDiff = None\n", ["New"],
         True),
        ("the same name on another class", base + "Other.test_x = f\n", ["New"], True),
        ("a longer path through the case", base + "New.test_x.__doc__ = 'x'\n",
         ["New"], True),
        ("setattr with a computed name", base + "setattr(New, 'test_' + 'x', f)\n",
         ["New"], True),
        ("setattr on another object", base + "setattr(Other, 'test_x', f)\n", ["New"],
         True),
    ]
    wrong = [(k, want) for k, text, chain, want in replacing
             if (M._definition(text, chain, "test_x") is not None) != want]
    named = [M._is_named({"id": None, "label": "dg-red-moment the moment reads"},
                         "dg-red-moment"),
             M._is_named({"id": None, "label": "dg-red-moment the moment reads"},
                         "dg-red"),
             M._is_named({"id": "ab1", "label": "ab1 x"}, "ab1"),
             M._is_named({"id": None, "label": "the new value"}, "the")]
    check("sr212 --case names a house case by the first word of its printed "
          "label, a hyphenated id with no digit included - and a prefix of that "
          "word, or a plain first word of a sentence, does not name it: %r"
          % (named,), named == [True, False, True, False])
    root_d = tempfile.mkdtemp(prefix="stamp-derive-")
    try:
        for rel, text in (("src/old.py", "a = 1\n\n\ndef keep():\n    pass\n"),):
            os.makedirs(os.path.join(root_d, "src"), exist_ok=True)
            with open(os.path.join(root_d, rel), "w") as fh:
                fh.write(text)
        _harness.git(root_d, "init", "-q", prefix=("git",))
        _harness.git(root_d, "add", "-A", prefix=("git",))
        _harness.git(root_d, "-c", "user.name=t", "-c", "user.email=t@t", "commit",
                     "-qm", "x", prefix=("git",))
        for rel, text in (("src/old.py", "a = 1\nb = 2\n\n\ndef keep():\n    pass\n"
                                         "\n\ndef foo():\n    pass\n\n\nclass Bar:\n    pass\n"),
                          ("src/integrate-task.py", "def go():\n    pass\n"),
                          ("src/notes.md", "# foo\n")):
            with open(os.path.join(root_d, rel), "w") as fh:
                fh.write(text)
        derived = M.derive_introduced(root_d, ["src/old.py", "src/integrate-task.py",
                                               "src/notes.md"])
    finally:
        # `git init` + commit writes loose objects read-only, which Windows refuses
        # to unlink; `remove_tree` retries after a chmod pass and reports whether
        # the tree is gone, so a failed removal is asserted below, not swallowed.
        removed_d = _harness.remove_tree(root_d)
    check("sr214 the derive fixture leaves nothing behind - the directory this "
          "run made is removed and no longer exists: removed=%r exists=%r"
          % (removed_d, os.path.lexists(root_d)),
          removed_d is True and not os.path.lexists(root_d))
    check("sr213 the symbols a task's diff introduces are the new top-level def, "
          "class and assignment names of its declared Python files, plus the "
          "name of a file HEAD does not have - hyphenated included - and nothing "
          "HEAD already binds: %r" % (derived,),
          derived == ["Bar", "b", "foo", "go", "integrate-task"]
          and bool(M._SYMBOL_SHAPE.match("integrate-task")))
    check("sr186 once the chain resolves, a later assignment to the attribute "
          "<chain>.<case> - plain, through a tuple, augmented or annotated - or a "
          "`setattr(<chain>, '<case>', ...)` with that literal name replaces the def, "
          "at module level or in an enclosing class; any other attribute, another "
          "object, a longer path and a computed name do not: %d rows, wrong %r"
          % (len(replacing), wrong), not wrong)
    check("sr174 the throwaway's own files are listed for that refusal - relative, "
          "`/`-separated, `.git` left out: %r" % (walked,),
          walked == ["legacy/test_new.py", "top.py"])
    check("sr173 a unittest module - read through sys.path, so exact or trailing "
          "alike - is refused when an undeclared file in HEAD's tree shares its "
          "tail; a pytest node id is a real path and is not; and a nested class "
          "keeps its chain: %r" % (tails,),
          tails == {"a tail an undeclared HEAD file shares": None,
                    "the full module, when another HEAD file ends with it": None,
                    "the full module, no other file ending with it": (
                        "tests/test_new.py", ["New"]),
                    "a pytest node id's real path, whatever else ends with it": (
                        "tests/test_new.py", ["New"]),
                    "a tail no other HEAD file shares": ("tests/test_new.py", ["New"]),
                    "a nested class, the module the longest declared prefix": (
                        "tests/test_new.py", ["Outer", "Inner"])})
    check("sr151 a failure is located in the ONE declared test file the runner's "
          "location names - a pytest node id's path or unittest -v's module, matched "
          "by trailing components, or the one declared script a house or `__main__` "
          "run executes, spelled any way: %r" % (got,),
          got == dict((k, w) for k, (_f, _r, _c, _d, w) in rows.items()))
    new_text = "\n".join([
        "import unittest", "from tests import test_old", 'DOC = """',
        "def test_value_is_two(self):", '"""', "class New(test_old.Old):",
        "    def test_new(self):", "        pass", "class Other(unittest.TestCase):",
        "    def test_value_is_two(self):", "        pass", "def test_mine(x):",
        "    assert x"]) + "\n"
    old_head = "\n".join(["import unittest", "class Old(unittest.TestCase):",
                          "    def test_value_is_two(self):",
                          "        self.assertEqual(1, 2)"]) + "\n"
    both = ["tests/test_new.py", "tests/test_old.py"]

    def credit(failure, runner, wt_old=old_head, head_old=old_head, wt_new=new_text):
        defs = (None if head_old is None
                else M.test_definitions({"tests/test_old.py": head_old}))
        scope = {"tests": both, "cmd": unit, "roots": (root,),
                 "wt": {"tests/test_new.py": wt_new, "tests/test_old.py": wt_old},
                 "head_defs": defs, "others": ()}
        return M.credit_problem(failure, runner, scope)

    def ut(module, cls, name="test_value_is_two"):
        return {"id": name, "label": name, "module": module, "cls": cls}

    def pt(node):
        return {"id": node.split("::")[-1], "label": node}

    credits = {
        "an inherited unittest case, another class defining the name": credit(
            ut("tests.test_new", "New"), "unittest"),
        "the same through a pytest node id": credit(
            pt("tests/test_new.py::New::test_value_is_two"), "pytest"),
        "a module-level def that is only inside a string": credit(
            pt("tests/test_new.py::test_value_is_two"), "pytest"),
        "the unrelated class's own case": credit(
            pt("tests/test_new.py::Other::test_value_is_two"), "pytest"),
        "a parametrized module-level case of the new file": credit(
            pt("tests/test_new.py::test_mine[1]"), "pytest"),
        "HEAD's case, unchanged, in a declared existing file": credit(
            ut("tests.test_old", "Old"), "unittest"),
        "HEAD's case edited in a declared existing file": credit(
            ut("tests.test_old", "Old"), "unittest",
            wt_old=old_head.replace("(1, 2)", "(1, 3)")),
        "a case added to a declared existing file": credit(
            ut("tests.test_old", "Old", "test_added"), "unittest",
            wt_old=old_head + "    def test_added(self):\n        self.fail()\n"),
        "a declared existing file whose HEAD copy could not be read": credit(
            ut("tests.test_old", "Old"), "unittest", head_old=None),
        "HEAD's case copied verbatim into the new file": credit(
            ut("tests.test_new", "Old"), "unittest", wt_new=old_head),
        "a def rebound by an import alias after it": credit(
            pt("tests/test_new.py::test_mine"), "pytest",
            wt_new=new_text + "from os import sep as test_mine\n"),
        "a def rebound by an annotated assignment after it": credit(
            pt("tests/test_new.py::test_mine"), "pytest",
            wt_new=new_text + "test_mine: object = None\n"),
        "a def deleted after it": credit(
            pt("tests/test_new.py::test_mine"), "pytest",
            wt_new=new_text + "del test_mine\n"),
        "a class rebound by an assignment after it": credit(
            pt("tests/test_new.py::Other::test_value_is_two"), "pytest",
            wt_new=new_text + "Other = test_old.Old\n"),
        "a def rebound BEFORE it, the def the last binding": credit(
            pt("tests/test_new.py::test_mine"), "pytest",
            wt_new="test_mine = None\n" + new_text),
    }
    credited = ("the unrelated class's own case",
                "a parametrized module-level case of the new file",
                "HEAD's case edited in a declared existing file",
                "a case added to a declared existing file",
                "a def rebound BEFORE it, the def the last binding")
    check("sr154 a located case is the task's only when the class the runner names "
          "holds its def as its last binding (read by ast - a def in a string, in "
          "another class, or rebound after it is not it) and no HEAD test file holds "
          "an identical def under that class and name: %r" % (credits,),
          all(credits[k] is None for k in credited)
          and all(credits[k] for k in credits if k not in credited)
          and "HEAD's" in credits["HEAD's case, unchanged, in a declared existing "
                                   "file"]
          and "HEAD's tests/test_old.py" in credits[
              "HEAD's case copied verbatim into the new file"])
    gone = _harness.fixture_root("stamp-deadline-")
    late, copied = M._isolated_run(gone, os.path.join(gone, "no-tree"), [], [py, "-c", ""],
                                   time.time() + 0.5, 30, {}, gone, "late")
    check("sr155 with less than a second of the deadline left no run is made - not "
          "even the reset's git calls - and the problem is the run's own, naming the "
          "--timeout it spent, not the reset's: %r %r" % (late, copied),
          late["code"] is None
          and "no time was left of the 30-second deadline" in (late["problem"] or "")
          and copied == [])
    real = subprocess.run([py, "-m", "unittest", "-v", "test_u"], cwd=_where_unittest(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True).stdout
    mods = sorted(set(c.get("module") for c in M.failing_cases(real, "unittest")))
    check("sr152 a real unittest -v run gives each failing case its module: %r"
          % (mods,), mods == ["test_u"])
    twin = ("FAIL: test_value_is_two (test_old.Old.test_value_is_two)\n"
            "FAIL: test_value_is_two (tests.test_new.New.test_value_is_two)\n"
            "\n----\nRan 2 tests in 0.001s\n\nFAILED (failures=2)\n")
    both = [(c.get("module"), c.get("cls")) for c in M.failing_cases(twin, "unittest")]
    old_style = [(c.get("module"), c.get("cls")) for c in M.failing_cases(
        "FAIL: test_value_is_two (tests.test_new.New)\n\n----\nRan 1 test in 0.0s"
        "\n\nFAILED (failures=1)\n", "unittest")]
    check("sr156 two failing cases of one name in two modules keep a module and a "
          "class each - the imported one HEAD's, the inherited one the subclass's - "
          "and a pre-3.11 line gives the same: %r %r" % (both, old_style),
          both == [("test_old", "Old"), ("tests.test_new", "New")]
          and old_style == [("tests.test_new", "New")])
    calls = []
    lefts = [5, 0]
    real_git, real_left = M._git, M._left
    M._git = lambda path, args, timeout=120, strip=True, group=False: \
        calls.append(args) or (0, "")
    M._left = lambda deadline: lefts.pop(0) if lefts else 0
    try:
        floor = M._isolate("/nowhere", 0)
    finally:
        M._git, M._left = real_git, real_left
    check("sr162 the one-second floor is checked before EACH of the reset's git "
          "calls: with a second left for the first and none for the second, only the "
          "first is started: %r %r" % (calls, floor),
          len(calls) == 1 and "no time was left" in (floor or ""))


def _where_unittest():
    where = _harness.fixture_root("stamp-unittest-where-")
    _write(os.path.join(where, "test_u.py"), "\n".join([
        "import unittest", "", "", "class T(unittest.TestCase):",
        "    def test_assert(self):", "        self.assertEqual(1, 2)", "",
        "    def test_raise(self):", "        raise TypeError('a body that raised')",
        ""]))
    return where


def _path_red(prefix, rel, head, wt, cmd=None, key=None):
    """`(exit, basis)` of a red whose declared test file is `rel` - judged from
    the runs recorded under `key` when one is given (`_proof`)."""
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tests"))
    _write(os.path.join(root, *rel.split("/")), head)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "test")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(root, *rel.split("/")), wt)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["src/mine.py", rel]
    task["tests"] = {"mode": "tdd", "add": [rel + ": v is two"]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    code, got = _proof(root, man, cmd or [sys.executable, rel], key)
    return code, json.dumps(got.get("redFirst") or got.get("note") or got)


_FAILFAST_HEAD = ["    def test_a_p(self):", "        self.assertEqual(mine.v, 5)",
                  "    def test_b_f(self):", "        self.assertEqual(mine.v, 7)"]
_FAILFAST_WT = ["    def test_a_p(self):", "        self.assertEqual(mine.v, 1)",
                "    def test_b_f(self):", "        self.assertEqual(mine.v, 7)"]


def _unit_main(failfast):
    return "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                      "class T(unittest.TestCase):",
                      "    def test_a_p(self):", "        self.assertEqual(mine.v, 5)",
                      "    def test_b_f(self):", "        self.assertEqual(mine.v, 7)",
                      "if __name__ == '__main__':",
                      "    unittest.main(%s)" % ("failfast=True" if failfast else "")]
                     ) + "\n"


def _quiet_stop(stop):
    return ["STOP = %s" % (stop,), "ok = mine.v == 2",
            "check('the value is two', ok, 'saw %r' % (mine.v,))",
            "if not (STOP and not ok):",
            "    check('the legacy field is kept', mine.v == 99, 'saw %r' % (mine.v,))"]


def _unit_suite(methods):
    return "\n".join(["import os, sys, unittest", _PATH_LINE, "import mine",
                      "class T(unittest.TestCase):"] + list(methods)
                     + ["if __name__ == '__main__':", "    unittest.main()"]) + "\n"


def _crlf_cases(check):
    """The throwaway holds HEAD's bytes whatever the configs around it say."""
    root = _seeded_repo("stamp-crlf-")
    committed = b"x = 1\n\n\n"
    with open(os.path.join(root, "src", "lf.py"), "wb") as fh:
        fh.write(committed)
    _git(root, "add", "src/lf.py")
    _git(root, "commit", "-q", "-m", "lf")
    # The repository's own config, which no environment scrub can drop: the
    # shape a Windows machine's system config takes once git reads it.
    _git(root, "config", "core.autocrlf", "true")
    path = os.path.join(_harness.fixture_root("stamp-crlf-tree-"), "tree")
    built, problem = M._build_throwaway(root, path, [])
    target = os.path.join(path, "src", "lf.py")
    try:
        with open(target, "rb") as fh:
            after_add = fh.read()
        with open(target, "wb") as fh:
            fh.write(b"x = 2\r\n")
        reset = M._isolate(path, time.time() + _AMPLE_DEADLINE)
        with open(target, "rb") as fh:
            after_reset = fh.read()
    finally:
        _git(root, "worktree", "remove", "--force", path)
    check("sr187 a repository whose config sets core.autocrlf still gets HEAD's "
          "bytes in the throwaway, both when it is built and when it is reset - a "
          "checkout rewriting line endings would grade bytes HEAD does not hold: "
          "%r" % ((problem, after_add, reset, after_reset),),
          problem is None and reset is None and built == []
          and after_add == committed and after_reset == committed)


def _listing_cases(check):
    """Whether git still lists a throwaway is a comparison of PATHS."""
    real = os.path.realpath(_harness.fixture_root("stamp-listed-"))
    holder = os.path.join(real, M.THROWAWAY_PREFIX + "x")
    path = os.path.join(holder, "tree")
    link = os.path.join(_harness.fixture_root("stamp-listed-link-"), "link")
    try:
        os.symlink(real, link)
        linked = None
    except (OSError, NotImplementedError) as exc:
        linked = exc
    real_git = M._git

    def removed_given(listed_as):
        os.makedirs(path)
        listing = "worktree %s\nHEAD %s\ndetached\n" % (listed_as, "a" * 40)

        def fake(where, args, timeout=120, strip=True):
            if args[:2] == ["worktree", "list"]:
                return 0, listing
            return 1, "fatal: refused"
        M._git = fake
        try:
            return M._remove_throwaway(real, holder, path)
        finally:
            M._git = real_git
    if linked is not None:
        _harness.skip(check, "sr188 a throwaway git lists by another spelling is "
                      "not reported removed", "symlink", True)
    else:
        spelled = os.path.join(link, M.THROWAWAY_PREFIX + "x", "tree")
        check("sr188 a throwaway git still lists, under ANOTHER spelling of the "
              "same directory (here a symlink; on Windows forward slashes and a "
              "long name against a short one), is not reported removed: %r"
              % (spelled,), removed_given(spelled) is False)
    # The second direction, for a comparison widened until everything matches:
    # a sibling whose path merely BEGINS with this one is not this throwaway.
    check("sr189 THE ALLOW CASE: a listing naming only a sibling whose path "
          "begins with this throwaway's does not keep it listed - it was "
          "removed: %r" % (path + "-other",),
          removed_given(path + "-other") is True)
    win_listing = ("worktree C:/Users/runneradmin/work/repo\nHEAD %s\nbranch "
                   "refs/heads/main\n\nworktree C:/Users/runneradmin/AppData/Local/"
                   "Temp/audit-red-x/tree\nHEAD %s\ndetached\n" % ("b" * 40, "b" * 40))
    native = "C:\\Users\\RUNNER~1\\AppData\\Local\\Temp\\audit-red-x\\tree"

    def as_windows(p):
        return ntpath.normcase(ntpath.normpath(p)).replace("runner~1", "runneradmin")
    check("sr190 git's porcelain spelling and a native Windows spelling of one "
          "tree compare equal under Windows' resolution, and a different tree "
          "does not: %r" % (native,),
          M.still_listed(win_listing, native, as_windows) is True
          and M.still_listed(win_listing, native + "2", as_windows) is False)


def _leftover_cases(check):
    """`leftover_throwaways` reads the HOLDER directly above a `tree` directory
    - never any ancestor segment, and never the main worktree, however its own
    path happens to be spelled."""
    real_git = M._git
    root = "/nest/%snest/repo" % (M.THROWAWAY_PREFIX,)
    good_holder = "/tmp/%sabc" % (M.THROWAWAY_PREFIX,)
    good_path = good_holder + "/tree"
    deep_path = "/tmp/%snest/mid/tree" % (M.THROWAWAY_PREFIX,)
    listing = ("worktree %s\nHEAD %s\nbranch refs/heads/main\n\n"
              "worktree %s\nHEAD %s\ndetached\n\n"
              "worktree %s\nHEAD %s\ndetached\n"
              % (root, "a" * 40, good_path, "b" * 40, deep_path, "c" * 40))

    def fake(where, args, timeout=120, strip=True):
        if args[:2] == ["worktree", "list"]:
            return 0, listing
        return 1, "fatal: refused"
    M._git = fake
    try:
        found = [e["path"] for e in M.leftover_throwaways(root)]
    finally:
        M._git = real_git
    check("sr202 a repository checked out under a directory that itself carries "
          "THROWAWAY_PREFIX - a scratch test root, say - is the MAIN worktree "
          "and is never reported as its own leftover: %r" % (found,),
          root not in found)
    check("sr203 a genuine throwaway, whose HOLDER directly above the `tree` "
          "directory carries the prefix, is reported: %r" % (found,),
          good_path in found)
    check("sr204 THE ALLOW CASE for sr202/sr203: a tree nested two levels under "
          "a prefixed ancestor, whose DIRECT holder does not itself carry the "
          "prefix, is not reported - only the immediate holder is read, never "
          "any ancestor segment: %r" % (found,),
          deep_path not in found)

    win_holder = "C:/Users/runner/%sabc" % (M.THROWAWAY_PREFIX,)
    win_listing = ("worktree C:/Users/runner/repo\nHEAD %s\nbranch refs/heads/main\n\n"
                   "worktree %s/tree\nHEAD %s\ndetached\n" % ("a" * 40, win_holder, "b" * 40))

    def win_fake(where, args, timeout=120, strip=True):
        return 0, win_listing
    M._git = win_fake
    real_path = os.path
    os.path = ntpath
    try:
        win_found = [e["path"] for e in M.leftover_throwaways("C:\\Users\\runner\\repo")]
    finally:
        os.path = real_path
        M._git = real_git
    check("sr299 a throwaway git listed with forward slashes is found where "
          "os.path is ntpath, and is named by the backslashed path: %r"
          % (win_found,),
          win_found == ["C:\\Users\\runner\\%sabc\\tree" % (M.THROWAWAY_PREFIX,)])


def _killed_release_cases(check):
    """A run killed on its deadline whose tree still holds the throwaway after
    the kill: the removal waits for the tree to be reaped and is judged after
    it, so the run stays a timed-out could-not-prove and nothing is reported
    left behind. POSIX releases a name a dead process held at once, so the
    holder that clears only after the reap is staged through `shutil.rmtree`:
    it answers the sharing denial Windows gives until the killed tree has been
    seen gone, and the tree lingers for two looks after the kill first."""
    import errno
    real_git = M._git
    real_rmtree = M.shutil.rmtree
    events = []

    def git_ok(where, args, timeout=120, strip=True):
        events.append("git:%s" % (args[0],))
        return 0, ""

    def held_until_reaped(target, *a, **k):
        events.append("rmtree")
        if "gone" not in events:
            raise OSError(errno.EACCES, "held open by a killed process")
        real_rmtree(target)

    def gone(proc):
        # The killed tree lingers for two looks after the kill, then is gone.
        if events.count("look") < 2:
            events.append("look")
            return False
        events.append("gone")
        return M._tree_gone(proc)

    holder = _harness.fixture_root("stamp-killed-")
    path = os.path.join(holder, "tree")
    os.makedirs(path)
    where = {"holder": holder, "path": path, "procs": []}

    def record(proc):
        where["procs"].append(proc)
    code, _text, problem = M._run_in(
        path, [sys.executable, "-c", "import time; time.sleep(60)"], 1,
        dict(os.environ), started=record)
    M._git = git_ok
    M.shutil.rmtree = held_until_reaped
    try:
        removed = M._release_throwaway(holder, where, time.time(), gone=gone)
    finally:
        M._git = real_git
        M.shutil.rmtree = real_rmtree
        real_rmtree(holder, ignore_errors=True)
    first_rm = events.index("rmtree") if "rmtree" in events else len(events)
    check("sr227 a run killed on its deadline whose tree holds the throwaway "
          "after the kill is still a timed-out could-not-prove with the "
          "throwaway removed, not left behind, and the removal is not judged "
          "before the killed tree was reaped - two looks finding it alive, "
          "then one finding it gone, then exactly one rmtree: %r %r %r %r"
          % (code, problem, removed, events),
          code is None and str(problem).startswith("the run timed out")
          and removed is True and not os.path.exists(holder)
          and len(where["procs"]) == 1
          and events[:first_rm] == ["look", "look", "gone", "git:worktree"]
          and events.count("rmtree") == 1)

    # The other direction: a holder that never clears is still reported left
    # behind, and the wait for it ends - the reap is bounded by the teardown
    # window, read here on a fake clock so the case does not sit through it.
    ticks = [0.0]

    def clock():
        ticks[0] += 1.0
        return ticks[0]

    class Lingering(object):
        pid = -1
    lingering = M._mark_killed(Lingering())

    stuck_holder = _harness.fixture_root("stamp-killed-stuck-")
    looks = []

    def stuck(target, *a, **k):
        raise OSError(errno.EACCES, "held open for good")
    M._git = lambda where, args, timeout=120, strip=True: (0, "")
    M.shutil.rmtree = stuck
    try:
        kept = M._release_throwaway(
            stuck_holder, {"holder": stuck_holder,
                           "path": os.path.join(stuck_holder, "tree"),
                           "procs": [lingering]},
            0.0, gone=lambda proc: looks.append(proc) and False, clock=clock)
    finally:
        M._git = real_git
        M.shutil.rmtree = real_rmtree
        real_rmtree(stuck_holder, ignore_errors=True)
    check("sr228 a killed tree that never clears is reported left behind once "
          "the teardown window closes, the reap looking more than once and "
          "giving up at its bound: %r %d" % (kept, len(looks)),
          kept is False and 1 < len(looks) <= M.TEARDOWN_SECONDS + 1)
    _finished_release_cases(check)
    _real_killed_tree_cases(check)


def _finished_release_cases(check):
    """A throwaway whose runs all ended on their own is removed with the
    shared sharing bound alone: no look at any run's tree and no wait past
    that bound. The run here is real and finished before its deadline; the
    look answers "still there" every time, as a session-group member the run
    left alive would, so a release that reaps it would spend the teardown
    window (on a fake clock, so the case does not sit through it)."""
    real_remove = M._remove_throwaway
    holder = _harness.fixture_root("stamp-finished-")
    path = os.path.join(holder, "tree")
    os.makedirs(path)
    where = {"holder": holder, "path": path, "procs": []}

    def record(proc):
        where["procs"].append(proc)
    code, _text, problem = M._run_in(path, [sys.executable, "-c", "pass"], 60,
                                     dict(os.environ), started=record)
    looks = []
    waits = []
    ticks = [0.0]

    def clock():
        ticks[0] += 1.0
        return ticks[0]

    def spy_remove(top, held, tree_path, wait=None, clock=None):
        waits.append(wait)
        return True
    M._remove_throwaway = spy_remove
    try:
        removed = M._release_throwaway(
            holder, where, 1000.0, gone=lambda proc: looks.append(proc) and False,
            clock=clock)
    finally:
        M._remove_throwaway = real_remove
        shutil.rmtree(holder, ignore_errors=True)
    check("sr230 a throwaway whose one run ended on its own before the deadline "
          "is removed without a look at that run's tree and with the shared "
          "sharing bound as its wait, not the teardown window - a lingering "
          "group member it left costs nothing: code=%r problem=%r killed=%r "
          "removed=%r looks=%d waits=%r"
          % (code, problem, [M._was_killed(p) for p in where["procs"]],
             removed, len(looks), waits),
          code == 0 and problem is None and len(where["procs"]) == 1
          and not M._was_killed(where["procs"][0])
          and removed is True and looks == [] and waits == [None])


# A child that starts a grandchild in its own process group, and then both
# sleep past any deadline the case gives them.
_TREE_CHILD = ("import subprocess, sys, time; "
               "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
               "time.sleep(60)")


def _real_killed_tree_cases(check):
    """A real process tree, its cwd in a real scratch throwaway, killed as a
    deadline run by `_run_in` itself, then released through the real reap and
    the real `shutil.rmtree`: the directory is gone, the removal came only
    after a look found the tree gone, and nothing of the group is left
    running. Only git is stubbed, since the scratch directory is not a
    worktree of any repository. POSIX only: whether a killed tree on Windows
    releases the directory within the window has not been measured, so this
    case does not run there and says so."""
    if not hasattr(os, "killpg"):
        _harness.skip(check, "sr231 a real killed tree frees its throwaway",
                      "posix", not hasattr(os, "killpg"))
        return
    real_git = M._git
    real_rmtree = M.shutil.rmtree
    events = []
    holder = _harness.fixture_root("stamp-real-killed-")
    path = os.path.join(holder, "tree")
    os.makedirs(path)
    where = {"holder": holder, "path": path, "procs": []}

    def record(proc):
        where["procs"].append(proc)
    code, _text, problem = M._run_in(path, [sys.executable, "-c", _TREE_CHILD], 2,
                                     dict(os.environ), started=record)
    procs = list(where["procs"])

    def gone(proc):
        answer = M._tree_gone(proc)
        events.append("look:%s" % (answer,))
        return answer

    def removing(target, *a, **k):
        events.append("rmtree:%s" % (all(M._tree_gone(p) for p in procs),))
        real_rmtree(target, *a, **k)
    M._git = lambda where_, args, timeout=120, strip=True: (0, "")
    M.shutil.rmtree = removing
    try:
        removed = M._release_throwaway(holder, where, time.time(), gone=gone)
    finally:
        M._git = real_git
        M.shutil.rmtree = real_rmtree
        existed = os.path.exists(holder)
        real_rmtree(holder, ignore_errors=True)
    running = []
    for proc in procs:
        try:
            os.killpg(proc.pid, 0)
            running.append(proc.pid)
        except ProcessLookupError:
            pass
        except OSError:
            running.append(proc.pid)
    first_rm = next((i for i, e in enumerate(events) if e.startswith("rmtree")),
                    len(events))
    check("sr231 a real child tree with its cwd in a scratch throwaway, killed "
          "as a deadline run, is reaped before the throwaway is removed - the "
          "last look before the one rmtree found it gone - and then the "
          "directory is gone and no process of its group is left running "
          "(posix; Windows is unmeasured and skips this case): code=%r "
          "problem=%r killed=%r removed=%r existed=%r events=%r running=%r"
          % (code, problem, [M._was_killed(p) for p in procs], removed, existed,
             events, running),
          code is None and str(problem).startswith("the run timed out")
          and len(procs) == 1 and M._was_killed(procs[0])
          and removed is True and not existed and running == []
          and first_rm > 0 and events[first_rm - 1] == "look:True"
          and events[first_rm:] == ["rmtree:True"])


def _release_wiring_cases(check):
    """`red` itself, not a hand-built throwaway: every process a run in a
    throwaway starts is recorded on that throwaway, and the removal at the
    end goes through `_release_throwaway`, which is what waits on them. A
    case calling `_release_throwaway` directly fills `procs` itself, so it
    stays green with either half of this wiring gone."""
    py = sys.executable
    root, man = _red_repo("stamp-reap-wire-",
                          _red_test("import mine", "mine.v == 2"))
    spawned = []
    released = []
    real_run = M._isolated_run
    real_release = M._release_throwaway

    def spying_run(top, path, rels, run_cmd, deadline, timeout, env, scratch,
                   tag, stubs=(), deps=None, texts=None, started=None):
        def seen(proc):
            spawned.append(proc)
            return None if started is None else started(proc)
        return real_run(top, path, rels, run_cmd, deadline, timeout, env,
                        scratch, tag, stubs=stubs, deps=deps, texts=texts,
                        started=seen)

    def spying_release(top, where, deadline, *a, **k):
        released.append((where["path"], list(where["procs"])))
        return real_release(top, where, deadline, *a, **k)
    M._isolated_run = spying_run
    M._release_throwaway = spying_release
    try:
        code, got = _red(root, man, [py, "tests/test_mine.py"])
    finally:
        M._isolated_run = real_run
        M._release_throwaway = real_release
    recorded = [proc for _path, procs in released for proc in procs]
    check("sr229 `red` records on each throwaway every process its runs "
          "started and removes both throwaways through `_release_throwaway`, "
          "so the reap is reached from a real proof: exit=%r released %d "
          "throwaway(s) holding %d of %d spawned process(es), removed %r"
          % (code, len(released), len(recorded), len(spawned),
             (got.get("throwaway") or {}).get("removed")),
          len(released) == 2 and len(spawned) >= 2
          and sorted(map(id, recorded)) == sorted(map(id, spawned))
          and (got.get("throwaway") or {}).get("removed") is True)


def _remove_retry_cases(check):
    """`_remove_throwaway` removes the holder through `_output.while_shared`,
    the one retry for a name another process still holds open: a sharing
    denial is retried until its deadline, anything else is not retried."""
    import errno
    real_git = M._git
    real_rmtree = M.shutil.rmtree
    real_shared = M._output.while_shared

    def git_ok(where, args, timeout=120, strip=True):
        return 0, ""

    def denial():
        return OSError(errno.EACCES, "held open by another process")

    def run(rmtree, wait, clock=None):
        holder = _harness.fixture_root("stamp-retry-")
        os.makedirs(os.path.join(holder, "tree"))
        seen = []
        M._git = git_ok
        M.shutil.rmtree = lambda target, *a, **k: rmtree(target, seen)
        try:
            kwargs = {} if wait is None else {"wait": wait}
            if clock is not None:
                kwargs["clock"] = clock
            removed = M._remove_throwaway(holder, holder,
                                          os.path.join(holder, "tree"),
                                          **kwargs)
        finally:
            M._git = real_git
            M.shutil.rmtree = real_rmtree
            real_rmtree(holder, ignore_errors=True)
        return removed, seen

    def flaky(target, seen):
        seen.append(target)
        if len(seen) == 1:
            raise denial()
        real_rmtree(target)

    def stuck(target, seen):
        seen.append(target)
        raise denial()

    def broken(target, seen):
        seen.append(target)
        raise OSError(errno.EPERM, "not a sharing denial")

    ticks = [0.0]

    def clock():
        ticks[0] += 0.1
        return ticks[0]

    # Each wait is read on a fake clock, so how many attempts fit in it is a
    # count of reads, never how fast the runner made them.
    removed_ok, seen_ok = run(flaky, 5.0, _ticking())
    removed_stuck, seen_stuck = run(stuck, 0.35, clock)
    removed_bad, seen_bad = run(broken, 5.0, _ticking())

    routed = []

    def counting(op, deadline=None, clock=None):
        routed.append(deadline)
        return real_shared(op, deadline=deadline) if clock is None else \
            real_shared(op, deadline=deadline, clock=clock)
    M._output.while_shared = counting
    try:
        run(flaky, 5.0, _ticking())
    finally:
        M._output.while_shared = real_shared

    def plain(target, seen):
        seen.append(target)
        real_rmtree(target)

    def does_nothing(op, deadline=None, clock=None):
        return None
    M._output.while_shared = does_nothing
    try:
        removed_mut, seen_mut = run(plain, 5.0, _ticking())
    finally:
        M._output.while_shared = real_shared

    # A holder that lets go 0.6 s in: later than a quarter second, well inside
    # the shared bound. The clock is fake, so no real waiting beyond the
    # helper's own short pause. No `wait` is passed - the default is the thing
    # under test.
    now = [0.0]

    def late_clock():
        now[0] += 0.1
        return now[0]

    def releases_late(target, seen):
        seen.append(target)
        if now[0] < 0.6:
            raise denial()
        real_rmtree(target)
    removed_late, seen_late = run(releases_late, None, late_clock)

    # The deadline the removal asks for, read at two values of the shared
    # bound, against a clock that stands still so the difference is the wait.
    bound = M._output.SHARING_WAIT_SECONDS
    asked = []

    def recording(op, deadline=None, clock=None):
        asked.append(deadline - 100.0)
        return None
    M._output.while_shared = recording
    try:
        for value in (3.0, 7.0):
            M._output.SHARING_WAIT_SECONDS = value
            run(plain, None, lambda: 100.0)
    finally:
        M._output.while_shared = real_shared
        M._output.SHARING_WAIT_SECONDS = bound

    check("sr220 a throwaway whose holder releases its files after more than "
          "a quarter second, within the shared sharing wait, is removed after "
          "a timed-out run - %d attempt(s): %r"
          % (len(seen_late), (removed_late, bound)),
          removed_late is True and len(seen_late) > 2 and 0.25 < 0.6 < bound)
    check("sr221 the throwaway removal's wait is the shared helper's bound, "
          "not a constant of its own: a change to the shared bound changes "
          "it - waits asked for at bounds 3.0 and 7.0: %r" % (asked,),
          asked == [3.0, 7.0])
    check("sr215 a removal refused once as a sharing denial is retried and "
          "returns removed - %d attempt(s): %r"
          % (len(seen_ok), (removed_ok, seen_ok)),
          removed_ok is True and len(seen_ok) == 2)
    check("sr216 a holder whose removal is always denied is reported left "
          "behind once the deadline passes, not retried forever - attempts "
          "made: %d" % (len(seen_stuck),),
          removed_stuck is False and 1 < len(seen_stuck) < 10)
    check("sr217 an error that is not a sharing denial is not retried - one "
          "attempt, the holder reported left behind: %r"
          % ((removed_bad, len(seen_bad)),),
          removed_bad is False and len(seen_bad) == 1)
    check("sr218 the retry is `_output.while_shared`: it was asked exactly "
          "once for the removal, with a deadline of its own: %r" % (routed,),
          len(routed) == 1 and routed[0] is not None)
    check("sr219 MUTATION: with `while_shared` replaced by one that does "
          "nothing, a plain removal is never attempted and the holder is "
          "reported left behind - the removal lives behind the helper, not "
          "beside it: %r" % ((removed_mut, len(seen_mut)),),
          removed_mut is False and len(seen_mut) == 0)


def _hanging_file(root, armed):
    """Commit `hang.txt` under a smudge filter that sleeps far past any
    timeout a case gives while the file `armed` exists, and passes the
    content through when it does not."""
    py = sys.executable.replace("\\", "/")
    script = os.path.join(_harness.fixture_root("stamp-hang-filter-"), "hang.py")
    _write(script, "\n".join([
        "import os, shutil, sys, time",
        "if os.path.exists(%r):" % (armed,),
        "    time.sleep(120)",
        "shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)",
        ""]))
    _write(os.path.join(root, ".gitattributes"), "hang.txt filter=hang\n")
    _write(os.path.join(root, "hang.txt"), "held by the filter\n")
    _git(root, "add", ".gitattributes", "hang.txt")
    _git(root, "commit", "-q", "-m", "a file whose checkout can be made to hang")
    _git(root, "config", "filter.hang.smudge",
         '"%s" "%s"' % (py, script.replace("\\", "/")))


def _teardown_events(call):
    """`(events, result)` - `call()` made with the teardown, the drain and the
    removal each recording its name as it is reached, in order. The drain
    recorded is `drain_to_eof`, the one `_run_in` asks."""
    events = []
    real = (M._proc_group.tear_down, M._proc_group.drain_to_eof,
            M._remove_throwaway)

    def tear(proc):
        events.append("kill")
        return real[0](proc)

    def drain(proc):
        events.append("drain")
        return real[1](proc)

    def remove(*args, **kwargs):
        events.append("remove")
        return real[2](*args, **kwargs)
    M._proc_group.tear_down, M._proc_group.drain_to_eof = tear, drain
    M._remove_throwaway = remove
    try:
        return events, call()
    finally:
        (M._proc_group.tear_down, M._proc_group.drain_to_eof,
         M._remove_throwaway) = real


def _killed_build_cases(check):
    """`skb1`: a build of the throwaway that times out is torn down whole and
    waited for, and only then removed; `skb2`: the removal gets past the lock
    `git worktree add` holds on a tree it never finished.

    The build is made to time out whatever the runner's speed: HEAD carries a
    file under a smudge filter that sleeps far past the build's own timeout,
    so the checkout `git worktree add` starts in a git process of its own
    blocks inside it until it is killed. Only the build is given that short
    timeout; every git read before it keeps the helper's own deadline, so a
    loaded runner cannot spend the proof's time before the build starts.
    Before the fix that process and the filter outlived the killed
    `git worktree add`, still inside the throwaway while it was removed, and
    the lock it left refused a single `--force`: exit 4 with the tree still
    listed."""
    py = sys.executable.replace("\\", "/")
    root, man = _red_repo("stamp-killed-build-",
                          _red_test("import mine", "mine.v == 2"))
    armed = os.path.join(_harness.fixture_root("stamp-killed-build-arm-"), "armed")
    _write(armed, "")
    _hanging_file(root, armed)
    real_build = M._build_throwaway
    built = []

    def build_on_its_floor(where, path, tests, timeout=None):
        built.append(timeout)
        return real_build(where, path, tests, timeout=1)
    M._build_throwaway = build_on_its_floor
    try:
        events, (code, got) = _teardown_events(
            lambda: _red(root, man, [py, "tests/test_mine.py"]))
    finally:
        M._build_throwaway = real_build
    block = got.get("redFirst") or {}
    tw = got.get("throwaway") or {}
    # Counted as records, never searched as text: under a red-first proof
    # this fixture itself sits in a directory carrying THROWAWAY_PREFIX.
    listed = len(_wt.parse_list(_worktrees(root)))
    check("skb1 a build of the throwaway that times out is `could-not-prove` "
          "saying so, its process group is killed and drained BEFORE the "
          "removal - nothing it started is left writing into the tree - and "
          "the tree its lock was left on is removed from disk and from git's "
          "list: exit=%r events=%r builds=%r status=%r removed=%r worktrees=%r "
          "basis=%r"
          % (code, events, built, block.get("status"), tw.get("removed"),
             listed, block.get("basis", "")[:200]),
          code == M.E_CANNOT_PROVE
          # Two builds, made at once: the baseline's throwaway and the one the
          # task leg runs in. Each is killed and drained before either removal.
          and len(built) == 2
          and sorted(events[:-2]) == ["drain", "drain", "kill", "kill"]
          and events[-2:] == ["remove", "remove"]
          and block.get("status") == M.RED_CANNOT
          and "could not build the throwaway tree: the run timed out"
          in block.get("basis", "")
          and tw.get("removed") is True
          and not os.path.exists(tw.get("path") or "")
          and len(tw.get("trees") or []) == 2
          and not any(os.path.exists(t) for t in tw.get("trees") or [])
          and listed == 1)
    # A POSIX kill is SIGTERM first, and git answers it by removing the tree
    # it was building, lock and all; `taskkill /F` gives it no such chance.
    # So skb1 meets the lock only on Windows, and skb2 leaves one by hand.
    locked_root = _seeded_repo("stamp-locked-")
    holder = os.path.join(_harness.fixture_root("stamp-locked-holder-"),
                          M.THROWAWAY_PREFIX + "locked")
    path = os.path.join(holder, "tree")
    _git(locked_root, "worktree", "add", "--detach", "--quiet", path, "HEAD")
    _git(locked_root, "worktree", "lock", "--reason", "initializing", path)
    removed = M._remove_throwaway(locked_root, holder, path)
    locked_listed = len(_wt.parse_list(_worktrees(locked_root)))
    check("skb2 a throwaway left LOCKED the way a killed `git worktree add` "
          "leaves it is still removed, from disk and from git's list - one "
          "`--force` does not remove a locked worktree: removed=%r worktrees=%r"
          % (removed, locked_listed),
          removed is True and not os.path.exists(holder)
          and locked_listed == 1)


def _killed_reset_cases(check):
    """`skb3`: a reset of the throwaway that hangs AFTER a build that
    succeeded is torn down whole and drained, and only then removed; `skb4`:
    each of the reset's git calls is made as a process group.

    The build passes the file through, and only then is the filter armed and
    the file deleted from the throwaway - a reset rewrites no file it finds
    unchanged, so without the deletion it would never call the filter. The one
    reset made while armed gets a short timeout of its own and disarms the
    filter when it returns, so exactly one reset hangs whatever the runner's
    speed; every other git call keeps the helper's own deadline. Made with
    the reset ungrouped, the timeout kills the reset's own git alone, no
    teardown is reached, and the filter is left sleeping in a tree being
    removed."""
    py = sys.executable.replace("\\", "/")
    root, man = _red_repo("stamp-killed-reset-",
                          _red_test("import mine", "mine.v == 2"))
    armed = os.path.join(_harness.fixture_root("stamp-killed-reset-arm-"), "armed")
    _hanging_file(root, armed)
    real_build, real_git = M._build_throwaway, M._git
    resets = []
    # The baseline's throwaway and the task leg's are built at once, so only
    # the first build to finish arms the filter, and only that tree's reset is
    # given the short timeout: the other tree keeps its file, so its reset
    # never calls the filter.
    armed_tree = []

    def build_then_arm(*args, **kwargs):
        made = real_build(*args, **kwargs)
        if made[1] is None and not armed_tree:
            armed_tree.append(args[1])
            os.remove(os.path.join(args[1], "hang.txt"))
            _write(armed, "")
        return made

    def reset_on_its_floor(where, args, **kwargs):
        if not (args and args[0] == "checkout" and os.path.exists(armed)
                and armed_tree and where == armed_tree[0]):
            return real_git(where, args, **kwargs)
        resets.append(kwargs.get("group", False))
        try:
            return real_git(where, args, **dict(kwargs, timeout=1))
        finally:
            os.remove(armed)
    M._build_throwaway, M._git = build_then_arm, reset_on_its_floor
    try:
        events, (code, got) = _teardown_events(
            lambda: _red(root, man, [py, "tests/test_mine.py"]))
    finally:
        M._build_throwaway, M._git = real_build, real_git
    block = got.get("redFirst") or {}
    tw = got.get("throwaway") or {}
    listed = len(_wt.parse_list(_worktrees(root)))
    check("skb3 a reset of the throwaway that hangs in a filter after the "
          "build succeeded is `could-not-prove`, its process group is killed "
          "and drained BEFORE the removal, and the throwaway is removed from "
          "disk and from git's list: exit=%r events=%r armed resets=%r "
          "status=%r removed=%r worktrees=%r basis=%r"
          % (code, events, resets, block.get("status"), tw.get("removed"),
             listed, block.get("basis", "")[:240]),
          code == M.E_CANNOT_PROVE
          and resets == [True]
          and events == ["kill", "drain", "remove", "remove"]
          and block.get("status") == M.RED_CANNOT
          and tw.get("removed") is True
          and len(tw.get("trees") or []) == 2
          and not any(os.path.exists(t) for t in tw.get("trees") or [])
          and listed == 1)

    seeded = _seeded_repo("stamp-reset-grouped-")
    calls = []

    def recording(where, args, **kwargs):
        calls.append((args[0], kwargs.get("group", False)))
        return real_git(where, args, **kwargs)
    M._git = recording
    try:
        problem = M._isolate(seeded, time.time() + _AMPLE_DEADLINE)
    finally:
        M._git = real_git
    check("skb4 the reset's git calls - `checkout -f` and `clean` - are "
          "each made as a process group, so a timeout tears down whatever "
          "either one started: problem=%r calls=%r" % (problem, calls),
          problem is None
          and calls == [("checkout", True), ("clean", True)])


def _timed_out_problem(where, reached_eof, root_stopped):
    """The problem `_run_in` reports for a run that outlives its timeout, with
    the teardown swapped for one that confirms without killing and the drain
    for one that answers `reached_eof` - stopping the root first when
    `root_stopped` - so each thing a confirmation needs can be withheld
    alone. The root is stopped in a `finally` either way."""
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    real = (M._proc_group.tear_down, M._proc_group.drain_to_eof)
    started = []

    def confirms(proc):
        started.append(proc)
        return True

    def answers(proc):
        if root_stopped:
            proc.kill()
            proc.communicate()
        return "", reached_eof
    M._proc_group.tear_down, M._proc_group.drain_to_eof = confirms, answers
    try:
        return M._run_in(where, sleeper, timeout=1, env=dict(os.environ))[2]
    finally:
        M._proc_group.tear_down, M._proc_group.drain_to_eof = real
        for proc in started:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()


def _run_confirmation_cases(check):
    """`srn1`-`srn3`: a run torn down on its timeout is said confirmed only
    when the teardown confirmed it, the drain reached the end of the pipe, and
    the root has exited - the drain withheld, then the root, then neither."""
    where = _harness.fixture_root("stamp-run-confirm-")
    unconfirmed = "was torn down (not confirmed)"
    no_eof = _timed_out_problem(where, reached_eof=False, root_stopped=True)
    check("srn1 a drain that never reached the end of the pipe - something "
          "outside the killed tree still holds it - leaves the teardown "
          "unconfirmed even with the root gone: %r" % (no_eof,),
          (no_eof or "").endswith(unconfirmed))
    alive = _timed_out_problem(where, reached_eof=True, root_stopped=False)
    check("srn2 a root still running after a drain that answered complete "
          "leaves the teardown unconfirmed, said as such: %r" % (alive,),
          (alive or "").endswith(unconfirmed))
    # The allow case: it fails only when the confirmation is withheld always.
    whole = _timed_out_problem(where, reached_eof=True, root_stopped=True)
    check("srn3 THE ALLOW CASE: with the teardown confirmed, the pipe drained "
          "and the root gone, the teardown is said confirmed: %r" % (whole,),
          (whole or "").startswith("the run timed out after")
          and whole.endswith("its process group was torn down"))


def _holder_cases(check):
    """The throwaway's temp directory, when the configured one is inside the repo."""
    root = _seeded_repo("stamp-holder-")
    inside = os.path.join(root, "untracked-tmp")
    os.makedirs(inside)
    outside = _harness.fixture_root("stamp-holder-out-")
    # Two outside homes, each with the Temp the Windows branch names, so which
    # of them answers says which the branch put first.
    local = _harness.fixture_root("stamp-holder-local-")
    system = _harness.fixture_root("stamp-holder-system-")
    for base in (local, system):
        os.makedirs(os.path.join(base, "Temp"))
    all_inside = {"TMPDIR": inside, "TEMP": inside, "TMP": inside}
    windows = dict(all_inside, LOCALAPPDATA=local, SystemRoot=system)
    held = tempfile.tempdir
    try:
        tempfile.tempdir = outside
        preferred = M.holder_base(root, "nt", {"TEMP": outside})
        tempfile.tempdir = inside
        fallback = M.holder_base(root, "nt", {"TEMP": outside})
        platform_only = M.holder_base(root, "nt", windows)
        env_first = M.holder_base(root, "nt", dict(windows, TEMP=outside))
        posix = M.holder_base(root, "posix", dict(all_inside, LOCALAPPDATA=local))
    finally:
        tempfile.tempdir = held
    real_root = os.path.realpath(root) + os.sep
    check("sr191 on Windows too, a temp directory inside the repository is passed "
          "over for one outside it, while an outside one is still used first: "
          "%r" % ((preferred, fallback),),
          preferred == outside and fallback is not None
          and not (os.path.realpath(fallback) + os.sep).startswith(real_root))
    check("sr192 on Windows with the temp directory and every temp variable "
          "inside the repository, the per-user Temp under LOCALAPPDATA answers, "
          "ahead of the system one: %r" % (platform_only,),
          platform_only == os.path.join(local, "Temp"))
    check("sr193 THE ALLOW CASE: on Windows an outside TEMP still answers before "
          "the platform's own directories: %r" % (env_first,),
          env_first == outside)
    posix_dirs = M._platform_temp_dirs("posix", {"LOCALAPPDATA": local,
                                                 "SystemRoot": system})
    check("sr194 THE ALLOW CASE: off Windows the Windows entries are never "
          "consulted, even with LOCALAPPDATA set: %r" % ((posix_dirs, posix),),
          posix_dirs == ["/tmp", "/var/tmp"]
          and posix != os.path.join(local, "Temp"))


# What `npm test` prints when its script reached no test runner at all, with
# npm's update notice after it. No tally reader and no error reader matches
# any of it, and none of it is a jest or vitest summary either, so the case
# keeps holding when those runners get readers of their own.
_UNREAD_NPM = (
    "\n> app@1.0.0 test\n> ./scripts/run-suite.sh\n\n"
    "the suite script stopped before it started a runner\n"
    "npm notice\n"
    "npm notice New major version of npm available! 10.8.2 -> 11.6.1\n"
    "npm notice Changelog: https://github.com/npm/cli/releases/tag/v11.6.1\n"
    "npm notice To update run: npm install -g npm@11.6.1\n"
    "npm notice\n")


# A pnpm workspace as the field ran it: jest run inside apps/api prints the
# failing suite relative to that package, while the task declares it from the
# repository root, and a sibling package carries a file at the same
# package-relative path - the shape that left every tdd outcome unproved.
_MONO_FILES = (
    ("package.json", '{"private": true}\n'),
    ("pnpm-workspace.yaml", "packages:\n  - apps/*\n"),
    ("apps/api/package.json", '{"name": "api", "scripts": {"test": "jest"}}\n'),
    ("apps/web/package.json", '{"name": "web", "scripts": {"test": "jest"}}\n'))


def _monorepo_cases(check):
    new, sibling, printed = ("apps/api/test/app.spec.ts", "apps/web/test/app.spec.ts",
                             "test/app.spec.ts")
    text = _jest_fail(printed, ["math", "adds two numbers"])
    head_green = {"code": 0, "problem": None,
                  "text": " PASS  test/app.spec.ts\nTests:       1 passed, 1 total\n"}
    fix_green = {"code": 0, "problem": None,
                 "text": " PASS  test/app.spec.ts\nTests:       2 passed, 2 total\n"}
    root = _harness.fixture_root("stamp-monorepo-")
    try:
        for rel, body in _MONO_FILES + ((new, _JS_NEW), (sibling, _JS_OTHER)):
            path = os.path.join(root, *rel.split("/"))
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            _write(path, body)
        ctx = {"root": root, "implementation": ["apps/api/src/add.ts"],
               "tests": [new], "cases": [], "symbols": [], "dropped": [],
               "new": [new], "head_defs": {}, "head_modules": {}, "path": None,
               "head_files": [rel for rel, _b in _MONO_FILES]
               + ["apps/api/src/add.ts", sibling],
               "head_js": M.js_test_definitions({sibling: _JS_OTHER})}

        def verdict(cmd, problem=None):
            run = {"cmd": cmd, "code": 1, "text": text, "problem": problem,
                   "second": None, "head": head_green, "fix": fix_green}
            code, _v, block, _n = M.red_verdict(run, ctx)
            return code, block or {}
        in_pkg = verdict(["pnpm", "-C", "apps/api", "test"])
        in_cd = verdict(["sh", "-c", "cd apps/api && npx jest"])
        other_pkg = verdict(["pnpm", "-C", "apps/web", "test"])
        unnamed = verdict(["pnpm", "--filter", "api", "test"])
        not_run = verdict(["pnpm", "-C", "apps/api", "test"],
                          problem="node_modules is missing")
    finally:
        _harness.remove_tree(root)
    check("mr1 a jest case failing in a workspace package, printed relative to "
          "the package the command ran in (`pnpm -C apps/api`, `cd apps/api &&`), "
          "is credited to the declared root-relative file and the verdict is "
          "proved: %r" % ((in_pkg[0], in_pkg[1].get("status"), in_cd[0],
                           in_pkg[1].get("basis", "")[:300]),),
          in_pkg[0] == M.E_PROVED and in_pkg[1].get("status") == M.RED_PROVED
          and in_cd[0] == M.E_PROVED and in_cd[1].get("status") == M.RED_PROVED)
    check("mr2 THE QUIET TWIN: the same printed path from a command run in the "
          "sibling package resolves to its undeclared file and is not credited, "
          "and with no run directory named the sibling's same-path file refuses "
          "it: %r" % ((other_pkg[0], unnamed[0]),),
          other_pkg[0] == M.E_CANNOT_PROVE and unnamed[0] == M.E_CANNOT_PROVE
          and "none is the task's own" in other_pkg[1].get("basis", "")
          and "none is the task's own" in unnamed[1].get("basis", ""))
    lead = ("could-not-prove branch `%s` - the change that would make the proof "
            "possible: ")
    owed = (
        (not_run[1].get("basis", ""), "not-run",
         "make the declared test command run in a throwaway tree at HEAD"),
        (other_pkg[1].get("basis", ""), "not-own",
         "put the new case in a declared test file (apps/api/test/app.spec.ts)"),
        (unnamed[1].get("basis", ""), "not-own",
         "run the test command in the declared file's package (`pnpm -C "
         "<package> test`"),
        (_unread_basis(1, _UNREAD_NPM, ["npm", "test"]), "no-tally",
         "declare a test command whose runner prints a tally"))
    got = [(branch, basis.count(lead % (branch,) + change))
           for basis, branch, change in owed]
    check("mr3 each could-not-prove basis names its branch and the one change "
          "that would make the proof possible, once: %r" % (got,),
          got == [(branch, 1) for _b, branch, _c in owed]
          and all(M.CANNOT_CHANGES.values()))
    _root_twin_cases(check)
    _command_dir_cases(check)


def _root_twin_cases(check):
    """A runner-printed package-relative path is refused when the root package
    holds a file at that same path - the runner may have run there - and still
    credited when the root is no package or holds no such file."""
    declared, printed = "apps/api/test/app.spec.ts", "test/app.spec.ts"
    root = _harness.fixture_root("stamp-root-twin-")
    bare = _harness.fixture_root("stamp-root-twin-bare-")
    try:
        for top, files in ((root, _MONO_FILES),
                           (bare, _MONO_FILES[2:])):
            for rel, body in files:
                path = os.path.join(top, *rel.split("/"))
                if not os.path.isdir(os.path.dirname(path)):
                    os.makedirs(os.path.dirname(path))
                _write(path, body)
        cmd = ["npx", "jest"]
        twin = M.package_declared(printed, [declared], cmd, [root],
                                  [declared, printed, "apps/api/package.json"])
        no_twin = M.package_declared(printed, [declared], cmd, [root],
                                     [declared, "apps/api/package.json"])
        not_pkg = M.package_declared(printed, [declared], cmd, [bare],
                                     [declared, printed, "apps/api/package.json"])
    finally:
        _harness.remove_tree(root)
        _harness.remove_tree(bare)
    check("mr4 RED-FIRST: a declared file whose package-relative path also "
          "exists at the root package is refused as ambiguous: %r" % (twin,),
          twin is None)
    check("mr4-twin (quiet twins) the same path with no root-level file, or "
          "with the root no package, is credited to the declared file: %r"
          % ((no_twin, not_pkg),),
          no_twin == declared and not_pkg == declared)


def _command_dir_cases(check):
    """`command_dir` reads a run-directory flag only where it belongs to the
    package manager - before its run subcommand - never the runner's own."""
    runner_own = M.command_dir(["pnpm", "run", "test", "--", "--dir", "x"])
    after_script = M.command_dir(["pnpm", "test", "--dir", "x"])
    pm_own = M.command_dir(["pnpm", "--dir", "x", "run", "test"])
    pm_eq = M.command_dir(["npm", "--prefix=apps/api", "test", "--", "-C", "y"])
    filtered = M.command_dir(["pnpm", "--filter", "api", "-C", "apps/api", "test"])
    check("mr5 RED-FIRST: `pnpm run test -- --dir x` yields no command_dir from "
          "the runner's own --dir, nor does a --dir after the script: %r"
          % ((runner_own, after_script),),
          runner_own is None and after_script is None)
    npm_after = M.command_dir(["npm", "run", "test", "--prefix", "packages/api"])
    npm_after_eq = M.command_dir(["npm", "test", "--prefix=packages/api"])
    npm_after_c = M.command_dir(["npm", "run", "test", "-C", "packages/api"])
    npm_runner_own = M.command_dir(["npm", "run", "test", "--", "--prefix", "x"])
    pnpm_after = M.command_dir(["pnpm", "run", "test", "--prefix", "x"])
    yarn_after = M.command_dir(["yarn", "test", "--cwd", "x"])
    check("mr6 RED-FIRST: npm reads --prefix / -C after the script name, as "
          "packages/api: %r" % ((npm_after, npm_after_eq, npm_after_c),),
          npm_after == "packages/api" and npm_after_eq == "packages/api"
          and npm_after_c == "packages/api")
    check("mr6-twin (quiet twin) npm leaves a --prefix after `--` to the "
          "script, and pnpm / yarn keep reading none after their script: %r"
          % ((npm_runner_own, pnpm_after, yarn_after),),
          npm_runner_own is None and pnpm_after is None and yarn_after is None)
    check("mr5-twin (quiet twin) the package manager's own flag before its "
          "subcommand is still read: %r" % ((pm_own, pm_eq, filtered),),
          pm_own == "x" and pm_eq == "apps/api" and filtered == "apps/api")


def _unread_basis(code, text, cmd):
    """The basis `red_verdict` writes for a run made with no HEAD baseline."""
    run = {"cmd": cmd, "code": code, "text": text, "problem": None,
           "second": None, "head": None, "fix": None}
    ctx = {"root": None, "implementation": [], "tests": ["tests/test_mine.py"],
           "cases": [], "symbols": [], "dropped": [], "new": [],
           "head_files": None, "head_defs": None, "head_modules": None,
           "path": None}
    return (M.red_verdict(run, ctx)[2] or {}).get("basis", "")


def _decisive_cases(check):
    verdict = M.classify_run(1, _UNREAD_NPM, ["npm", "test"])[0]
    basis = _unread_basis(1, _UNREAD_NPM, ["npm", "test"])
    quoted = [ln for ln in _UNREAD_NPM.splitlines() if ln.strip() and ln in basis]
    check("sr195 a run no tally or error reader matches, ending in npm's update "
          "notice, gets a basis that says no reader matched and quotes none of "
          "its lines as the decisive one - position is not a cause: verdict %r, "
          "quoted %r, basis %r" % (verdict, quoted, basis),
          verdict == M.V_NO_TALLY and not quoted
          and "no tally or error reader matched" in basis)
    pytest_basis = _unread_basis(1, _PYTEST_FULL, [sys.executable, "-m", "pytest"])
    tally_line = "========================= 2 failed, 1 passed in 0.01s " \
                 "=========================="
    check("sr196 THE ALLOW CASE for sr195: a run whose pytest tally is read still "
          "quotes that tally line as decisive, and says nothing of an unread run: "
          "%r" % (pytest_basis,),
          (" - %s; could-not-prove branch `baseline`" % (tally_line,)) in pytest_basis
          and pytest_basis.endswith("; run without nothing")
          and "reader matched" not in pytest_basis)
    traceback = ("Traceback (most recent call last):\n"
                 "  File \"tests/test_mine.py\", line 1, in <module>\n"
                 "ModuleNotFoundError: No module named 'mine'\n"
                 "npm notice New major version of npm available! 10.8.2 -> 11.6.1\n")
    error_basis = _unread_basis(1, traceback, ["npm", "test"])
    check("sr197 THE ALLOW CASE for sr195: a run whose final Error line is read "
          "still quotes that line as decisive, not the banner printed after it: "
          "%r" % (error_basis,),
          ": ModuleNotFoundError: No module named 'mine'; " in error_basis
          and "npm notice" not in error_basis
          and "reader matched" not in error_basis)


# What jest 30 prints, under `npx jest`, for one test whose `expect` failed: a
# `FAIL <path>` header, the case's bullet, the matcher hint under it, and the
# `Tests:` summary. The command is a wrapper and names no runner, so only the
# output can say this was jest.
_JEST_ASSERT = (
    " FAIL  tests/add.test.js\n"
    "  ● adds two numbers\n\n"
    "    expect(received).toBe(expected) // Object.is equality\n\n"
    "    Expected: 3\n"
    "    Received: -1\n\n"
    "      3 | test('adds two numbers', () => {\n"
    "    > 4 |   expect(add(1, 2)).toBe(3);\n"
    "        |                     ^\n\n"
    "      at Object.toBe (tests/add.test.js:4:21)\n\n"
    "Test Suites: 1 failed, 1 total\n"
    "Tests:       1 failed, 1 total\n"
    "Snapshots:   0 total\n"
    "Time:        0.31 s\n"
    "Ran all test suites.\n")
# ...and for a suite that never loaded: no case ran, so the only bullet is the
# failed-to-run heading, with its cause on the line under it.
_JEST_NO_SUITE = (
    " FAIL  tests/add.test.js\n"
    "  ● Test suite failed to run\n\n"
    "    Cannot find module '../src/add' from 'tests/add.test.js'\n\n"
    "Test Suites: 1 failed, 1 total\n"
    "Tests:       0 total\n"
    "Snapshots:   0 total\n"
    "Time:        0.2 s\n"
    "Ran all test suites.\n")


# jest 30.5.2's own output for the same failure, captured with FORCE_COLOR=1 set
# (observed 2026-10-07, `npx jest@30.5.2`): every summary word and bullet is
# wrapped in a terminal escape, the shape a runner forced into colour through a
# pipe actually prints, and `_decisive_line` has to read through it rather than
# quote it raw.
_JEST_ASSERT_COLORED = (
    "\x1b[0m\x1b[7m\x1b[1m\x1b[31m FAIL \x1b[39m\x1b[22m\x1b[27m\x1b[0m "
    "\x1b[2m./\x1b[22m\x1b[1madd.test.js\x1b[22m\n"
    "\x1b[1m\x1b[31m  \x1b[1m● \x1b[22m\x1b[1madds two numbers\x1b[39m"
    "\x1b[22m\n\n"
    "    \x1b[2mexpect(\x1b[22m\x1b[31mreceived\x1b[39m\x1b[2m).\x1b[22mtoBe"
    "\x1b[2m(\x1b[22m\x1b[32mexpected\x1b[39m\x1b[2m) // Object.is equality"
    "\x1b[22m\n\n"
    "    Expected: \x1b[32m4\x1b[39m\n"
    "    Received: \x1b[31m3\x1b[39m\n\n"
    "\x1b[1mTest Suites: \x1b[22m\x1b[1m\x1b[31m1 failed\x1b[39m\x1b[22m, "
    "1 total\n"
    "\x1b[1mTests:       \x1b[22m\x1b[1m\x1b[31m1 failed\x1b[39m\x1b[22m, "
    "1 total\n"
    "\x1b[1mSnapshots:   \x1b[22m0 total\n"
    "\x1b[1mTime:\x1b[22m        0.275 s, estimated 1 s\n"
    "\x1b[2mRan all test suites\x1b[22m\x1b[2m matching \x1b[22madd.test.js"
    "\x1b[2m.\x1b[22m\n")


def _jest_cases(check):
    cmd = ["npx", "jest"]
    verdict, tally = M.classify_run(1, _JEST_ASSERT, cmd)
    cases = [(c.get("label"), c.get("assertion"))
             for c in M.failing_cases(_JEST_ASSERT)]
    check("sr198 a jest `expect` failure under `npx jest` reads as red, its tally "
          "jest's own `Tests:` line, with the bullet's case named and its "
          "assertion flag true - it read as no-tally: %r %r %r"
          % (verdict, tally, cases),
          verdict == M.V_RED and (tally or {}).get("runner") == "jest"
          and (tally or {}).get("collected") == 1
          and (tally or {}).get("assertions") == 1
          and cases == [("adds two numbers", True)])
    verdict_s, tally_s = M.classify_run(1, _JEST_NO_SUITE, cmd)
    cases_s = [(c.get("label"), c.get("assertion"))
               for c in M.failing_cases(_JEST_NO_SUITE)]
    code_s, _v, block_s, _n = M.red_verdict(
        {"cmd": cmd, "code": 1, "text": _JEST_NO_SUITE, "problem": None,
         "second": None, "head": None, "fix": None},
        {"root": None, "implementation": [], "tests": ["tests/add.test.js"],
         "cases": [], "symbols": [], "dropped": [], "new": [],
         "head_files": None, "head_defs": None, "head_modules": None,
         "path": None})
    basis_s = (block_s or {}).get("basis", "")
    check("sr199 THE ALLOW CASE for sr198: a jest suite that failed to run is "
          "named, with its assertion flag false and counted as a failure no case "
          "ran, so the run is a collection error and red stays could-not-prove, "
          "quoting jest's own summary line: %r %r %r exit=%r %r"
          % (verdict_s, tally_s, cases_s, code_s, basis_s),
          verdict_s == M.V_COLLECT and (tally_s or {}).get("runner") == "jest"
          and (tally_s or {}).get("failed") == 1
          and cases_s == [("Test suite failed to run", False)]
          and code_s == M.E_CANNOT_PROVE
          and ": Tests:       0 total;" in basis_s)
    verdict_c, tally_c = M.classify_run(1, _JEST_ASSERT_COLORED, cmd)
    cases_c = [(c.get("label"), c.get("assertion"))
               for c in M.failing_cases(_JEST_ASSERT_COLORED)]
    basis_c = _unread_basis(1, _JEST_ASSERT_COLORED, cmd)
    check("sr200 a coloured jest red (FORCE_COLOR=1) still reads as red, its "
          "tally and bullet read the same as the plain run: %r %r %r"
          % (verdict_c, tally_c, cases_c),
          verdict_c == M.V_RED and (tally_c or {}).get("runner") == "jest"
          and (tally_c or {}).get("collected") == 1
          and (tally_c or {}).get("assertions") == 1
          and cases_c == [("adds two numbers", True)])
    check("sr201 ...and the basis it writes quotes the decisive line PLAIN - no "
          "terminal escape byte in it, even though the run's own output carried "
          "nothing but coloured lines: %r" % (basis_c,),
          "Tests:       1 failed, 1 total" in basis_c and "\x1b" not in basis_c)
    phase_tree = _harness.fixture_root("stamp-label-phase-")
    task_tree = _harness.fixture_root("stamp-label-task-")
    inner = os.path.join(phase_tree, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.join(phase_tree, ".git"))
    os.makedirs(os.path.dirname(inner))
    _excl, label_out, _note = M.recorder_exclusion(task_tree, inner)
    _excl2, label_in, _note2 = M.recorder_exclusion(
        phase_tree, inner)
    check("sr210 a manifest outside the project is labelled by its place in its "
          "own checkout, never absolute, and the label reads back inside the "
          "project: %r %r" % (label_out, label_in),
          label_out == "docs/audit/audit-plan.json"
          and not os.path.isabs(label_out)
          and M.stored_manifest(task_tree, label_out)
          == os.path.join(os.path.abspath(task_tree), "docs", "audit",
                          "audit-plan.json"))
    win_project = "C:\\Users\\runner\\proj"
    win_got = M.stored_manifest(win_project, "docs/audit/audit-plan.json",
                                pathmod=ntpath)
    check("sr210b a posix label joins onto a Windows-shaped project as ONE "
          "native path, no forward slash left in it: %r" % (win_got,),
          win_got == "C:\\Users\\runner\\proj\\docs\\audit\\audit-plan.json")
    check("sr210c ...and an absolute label is returned as it came: %r"
          % (M.stored_manifest(win_project, "D:\\x\\p.json", pathmod=ntpath),),
          M.stored_manifest(win_project, "D:\\x\\p.json", pathmod=ntpath)
          == "D:\\x\\p.json")
    check("sr211 THE ALLOW TWIN: a manifest inside the project keeps its "
          "project-relative label: %r" % (label_in,),
          label_in == "docs/audit/audit-plan.json")


# A jest test file as a task adds it: a comment and strings holding brackets and
# quotes that a text-level reading would misnest, a regex literal holding a
# paren, a template literal with a substitution, a `.each` whose title is a
# format jest fills in at run time, and a loop building titles from a template
# beside the literal test in the same describe.
_JS_NEW = "\n".join([
    "import { add } from '../src/add';",
    "// a comment with an apostrophe isn't a string ( {",
    "describe('math', () => {",
    "  const shape = /^\\(x\\)$/;",
    "  test('adds two numbers', () => {",
    "    expect(add(1, 2)).toBe(3); /* ) */",
    "    expect(`${add(1, {a: 1}.a)}`).toMatch(shape);",
    "  });",
    "  it.each([[1, 2]])('doubles %i', (a, b) => {",
    "    expect(add(a, a)).toBe(b);",
    "  });",
    "  for (const n of [1]) test(`loop ${n} done`, () => expect(n).toBe(n));",
    "});",
    "test(\"top ( level\", () => { expect('}').toBe('}'); });",
    ""])
# The same test file at HEAD, laid out differently and commented, which is no
# change to any test body.
_JS_HEAD_SAME = _JS_NEW.replace("expect(add(1, 2)).toBe(3); /* ) */",
                                "expect(add(1, 2))\n      .toBe(3); // layout")
_JS_EDITED = _JS_NEW.replace("toBe(3);", "toBe(4);")
_JS_OTHER = "test('something else', () => { expect(1).toBe(1); });\n"


def _jest_fail(path, chain, hint="expect(received).toBe(expected) // Object.is equality"):
    """What jest prints for one failing `expect` in `path`, its bullet the title
    chain joined the way jest joins it."""
    return (" FAIL  %s\n  ● %s\n\n    %s\n\n    Expected: 3\n    Received: -1\n\n"
            "Test Suites: 1 failed, 1 total\nTests:       1 failed, 1 passed, "
            "2 total\nSnapshots:   0 total\nTime:        0.31 s\n"
            % (path, " › ".join(chain), hint))


def _jest_credit(text, tests, wt, head, cmd=("npx", "jest")):
    """`credit_problem` of every assertion failure jest named in `text`, against
    `head` (`{rel: text}` of HEAD's test files; None when they could not be read)."""
    scope = {"tests": tests, "cmd": list(cmd), "roots": ("/repo",), "wt": wt,
             "head_defs": {}, "head_modules": {}, "others": (),
             "head_js": None if head is None else M.js_test_definitions(head)}
    return [M.credit_problem(f, "jest", scope)
            for f in M.failing_cases(text, "jest") if f["assertion"]]


def _jest_credit_cases(check):
    new = "tests/add.test.js"
    adds = _jest_fail(new, ["math", "adds two numbers"])
    head_green = {"code": 0, "problem": None,
                  "text": " PASS  tests/other.test.js\nTests:       1 passed, 1 total\n"}
    fix_green = {"code": 0, "problem": None,
                 "text": " PASS  tests/add.test.js\nTests:       2 passed, 2 total\n"}
    run = {"cmd": ["npx", "jest"], "code": 1, "text": adds, "problem": None,
           "second": None, "head": head_green, "fix": fix_green}
    root = _harness.fixture_root("stamp-jest-credit-")
    try:
        os.makedirs(os.path.join(root, "tests"))
        _write(os.path.join(root, new), _JS_NEW)
        ctx = {"root": root, "implementation": ["src/add.js"], "tests": [new],
               "cases": [], "symbols": [], "dropped": [], "new": [new],
               "head_files": ["src/add.js", "tests/other.test.js"],
               "head_defs": {}, "head_modules": {}, "path": None,
               "head_js": M.js_test_definitions({"tests/other.test.js": _JS_OTHER})}
        code, _v, block, _n = M.red_verdict(run, ctx)
        undefined = dict(run, text=_jest_fail(new, ["math", "subtracts"]))
        code_u, _v, block_u, _n = M.red_verdict(undefined, ctx)
        bare = dict(run, text=_jest_fail(new, ["adds two numbers"]))
        code_b, _v, block_b, _n = M.red_verdict(bare, ctx)
    finally:
        _harness.remove_tree(root)
    basis, basis_u, basis_b = [(b or {}).get("basis", "")
                               for b in (block, block_u, block_b)]
    check("sj1 a failing jest case whose title chain is new in a declared test file "
          "is credited to the task, and red proves it end to end: %r %r"
          % (code, basis),
          code == M.E_PROVED and "adds two numbers" in basis)
    check("sj2 THE DENY TWIN for sj1: the same file, a title chain it does not "
          "define - a describe-free bullet naming only the test's title, or a "
          "title under the describe that the file never writes - is not credited, "
          "so red stays could-not-prove: %r %r %r %r"
          % (code_u, basis_u, code_b, basis_b),
          code_u == M.E_CANNOT_PROVE and code_b == M.E_CANNOT_PROVE
          and "defines no test" in basis_u and "defines no test" in basis_b)
    wt = {new: _JS_NEW}
    same = _jest_credit(adds, [new], wt, {new: _JS_HEAD_SAME})
    edited = _jest_credit(adds, [new], {new: _JS_EDITED}, {new: _JS_HEAD_SAME})
    copied = _jest_credit(adds, [new], wt, {"tests/old.test.js": _JS_HEAD_SAME})
    unread = _jest_credit(adds, [new], wt, None)
    check("sj3 a failing jest case whose title chain and body are identical in "
          "HEAD's copy of a test file - layout and comments aside - is not "
          "credited, nor is one copied from another HEAD test file, nor any when "
          "HEAD's files could not be read; the same chain with a body the task "
          "edited is credited: same %r edited %r copied %r unread %r"
          % (same, edited, copied, unread),
          len(same) == 1 and same[0] and "HEAD's tests/add.test.js" in same[0]
          and edited == [None]
          and len(copied) == 1 and copied[0]
          and "HEAD's tests/old.test.js" in copied[0]
          and len(unread) == 1 and unread[0] and "could not be read" in unread[0])
    other = _jest_credit(_jest_fail("tests/other.test.js",
                                    ["math", "adds two numbers"]),
                         [new], {new: _JS_NEW}, {})
    nested = "packages/app/tests/add.test.js"
    suffix = _jest_credit(adds, [nested], {nested: _JS_NEW}, {})
    twice = _jest_credit(adds, [nested, "packages/lib/tests/add.test.js"],
                         {nested: _JS_NEW,
                          "packages/lib/tests/add.test.js": _JS_NEW}, {})
    check("sj4 a failure jest locates in a test file the task does not declare is "
          "not credited, nor one whose path is the tail of two declared files; "
          "THE ALLOW TWIN: the same failure in a declared file, printed relative "
          "to a package root, is located by its suffix and credited: other %r "
          "suffix %r twice %r" % (other, suffix, twice),
          len(other) == 1 and other[0] and "no declared test file" in other[0]
          and suffix == [None]
          and len(twice) == 1 and twice[0] and "no declared test file" in twice[0])
    each = _jest_credit(_jest_fail(new, ["math", "doubles 1"]), [new], wt, {})
    loop = _jest_credit(_jest_fail(new, ["math", "loop 1 done"]), [new], wt, {})
    top = _jest_credit(_jest_fail(new, ["top ( level"]), [new], wt, {})
    broken = "test('adds two numbers', () => { expect(1).toBe(1);\n"
    closed = _jest_credit(adds, [new], wt, {"tests/broken.test.js": broken})
    elsewhere = _jest_credit(adds, [new], wt, {"tests/broken.test.js":
                                               broken.replace("adds two", "x")})
    unbalanced = _jest_credit(adds, [new], {new: _JS_NEW + "})"}, {})
    check("sj5 a jest title built at run time (`.each`) is refused credit by name, "
          "a HEAD test file the reader cannot balance refuses a case whose title "
          "it holds, and an unbalanced declared file credits nothing; THE ALLOW "
          "TWINS: a literal title holding a bracket is credited, and an "
          "unreadable HEAD file NOT holding the title refuses nothing - and a "
          "template title built in a loop is refused while the literal test "
          "beside it stays credited (sj1): each %r loop %r top %r closed %r "
          "elsewhere %r unbalanced %r"
          % (each, loop, top, closed, elsewhere, unbalanced),
          len(each) == 1 and each[0] and "run time" in each[0]
          and len(loop) == 1 and loop[0] and "run time" in loop[0]
          and top == [None]
          and len(closed) == 1 and closed[0]
          and "tests/broken.test.js" in closed[0]
          and elsewhere == [None]
          and len(unbalanced) == 1 and unbalanced[0]
          and "could not be read as" in unbalanced[0])


# A jest-shaped runner, so a `red` over a jest project runs with no npm. Where
# its cwd has a `node_modules` it writes into `node_modules/.cache`, the way a
# real runner keeps its cache. It answers as jest 30 was observed to (the
# design note in stamp-verification.py):
# a named file that is empty fails to run, exit 1; no named file on disk is
# `No tests found, exiting with code 1`, exit 0 only under --passWithNoTests.
# A test is `test('<title>', () => { expect(<v() | int>).toBe(<int>); });`
# inside one `describe`, and `v()` is the value `src/mine.py` assigns. Its
# source is ASCII - the bullet and the chain separator are built with `chr()`
# when the runner runs - so a locale that cannot encode them still
# writes the file, and its output is written as UTF-8 bytes, so the sweep's
# cp1252 pass reads the same bullets. `sd10` holds the source to ASCII.
_FAKE_JEST = r'''import os, re, sys
TEST = re.compile(r"test\('([^']+)', \(\) => \{ expect\((v\(\)|\d+)\)\.toBe\((\d+)\); \}\);")
DESCRIBE = re.compile(r"describe\('([^']+)'")
BULLET, CHAIN = chr(0x25CF), chr(0x203A)
def value(word):
    if word != "v()":
        return int(word)
    with open(os.path.join("src", "mine.py")) as fh:
        return int(fh.read().split("=")[1])
out = []
if os.path.isdir("node_modules"):
    os.makedirs(os.path.join("node_modules", ".cache", "fakejest"), exist_ok=True)
    open(os.path.join("node_modules", ".cache", "fakejest", "ran"), "w").close()
targets = [a for a in sys.argv[1:] if not a.startswith("-") and os.path.isfile(a)]
if not targets:
    code = 0 if "--passWithNoTests" in sys.argv else 1
    out.append("No tests found, exiting with code %d" % (code,))
    out.append("Run with `--passWithNoTests` to exit with code 0")
    sys.stdout.buffer.write(("\n".join(out) + "\n").encode("utf-8"))
    sys.exit(code)
passed = failed = suites_bad = 0
for rel in targets:
    with open(rel) as fh:
        text = fh.read()
    if not text.strip():
        suites_bad += 1
        out += [" FAIL  %s" % (rel,), "  %s Test suite failed to run" % (BULLET,), "",
                "    Your test suite must contain at least one test.", ""]
        continue
    outer = DESCRIBE.search(text).group(1)
    block = []
    for title, got, want in TEST.findall(text):
        if value(got) == int(want):
            passed += 1
            continue
        failed += 1
        block += ["  %s %s %s %s" % (BULLET, outer, CHAIN, title), "",
                  "    expect(received).toBe(expected) // Object.is equality", "",
                  "    Expected: %s" % (want,), "    Received: %s" % (value(got),), ""]
    if block:
        suites_bad += 1
    out += [" %s  %s" % ("FAIL" if block else "PASS", rel)] + block
counts = ", ".join("%d %s" % (n, w) for n, w in ((failed, "failed"), (passed, "passed")) if n)
out.append("Test Suites: %d failed, %d total" % (suites_bad, len(targets)))
out.append("Tests:       %s%d total" % (counts + ", " if counts else "", failed + passed))
sys.stdout.buffer.write(("\n".join(out) + "\n").encode("utf-8"))
sys.exit(1 if suites_bad else 0)
'''
# ...and a pytest-shaped one, which is what the sweep has where pytest is not
# installed: an empty file collects nothing and exits 5 with `no tests ran`.
# A test is `def test_<name>():` over `    assert v() == <int>`. Its file is
# named `pytest`, so the command names the runner the way a real one does.
_FAKE_PYTEST = r'''import os, re, sys
TEST = re.compile(r"^def (test_\w+)\(\):\n    assert v\(\) == (\d+)$", re.M)
with open(os.path.join("src", "mine.py")) as fh:
    have = int(fh.read().split("=")[1])
out, passed, failed = [], 0, 0
for rel in [a for a in sys.argv[1:] if not a.startswith("-")]:
    with open(rel) as fh:
        for name, want in TEST.findall(fh.read()):
            if have == int(want):
                passed += 1
                continue
            failed += 1
            out.append("FAILED %s::%s - assert %d == %s" % (rel, name, have, want))
counts = ", ".join("%d %s" % (n, w) for n, w in ((failed, "failed"), (passed, "passed")) if n)
out.append("=== %s in 0.01s ===" % (counts or "no tests ran",))
sys.stdout.write("\n".join(out) + "\n")
sys.exit(1 if failed else (0 if passed else 5))
'''


def _js_test(outer, cases):
    """A test file `_FAKE_JEST` reads: one `describe(outer)` over `(title,
    got, want)` cases."""
    return "\n".join(["describe('%s', () => {" % (outer,)] + [
        "  test('%s', () => { expect(%s).toBe(%s); });" % case for case in cases]
        + ["});", ""])


def _fake_runner(prefix, name, source):
    """The absolute path of a fake runner script, outside every fixture tree."""
    path = os.path.join(_harness.fixture_root(prefix), name)
    _write(path, source)
    return path


def _new_file_repo(prefix, head_files, wt_files, new):
    """A repository whose HEAD holds `v = 1` and `head_files`, and whose working
    tree holds the fix (`v = 2`) and `wt_files`, the task declaring `src/mine.py`
    and the test file `new` - which HEAD does not have."""
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tests"))
    for rel, text in head_files.items():
        _write(os.path.join(root, *rel.split("/")), text)
        _git(root, "add", rel)
    if head_files:
        _git(root, "commit", "-q", "-m", "tests")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    for rel, text in wt_files.items():
        _write(os.path.join(root, *rel.split("/")), text)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["src/mine.py", new]
    task["tests"] = {"mode": "tdd", "add": ["%s: v is two" % (new,)]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _new_file_cases(check):
    py = sys.executable
    jest = _fake_runner("stamp-fake-jest-", "jest.py", _FAKE_JEST)
    new_js = "tests/new.test.js"
    old_green = {"tests/old.test.js": _js_test("old", [("old holds", "1", "1")])}
    adds = {new_js: _js_test("mine", [("v is two", "v()", "2")])}
    got = {}
    for how, cmd in (("naming only the new file", [py, jest, new_js]),
                     ("naming HEAD's green file and the new one",
                      [py, jest, "tests/old.test.js", new_js])):
        root, man = _new_file_repo("stamp-red-newjs-", old_green, adds, new_js)
        code, payload = _red(root, man, cmd)
        got[how] = (code, (payload.get("redFirst") or {}).get("basis")
                    or payload.get("note") or payload,
                    (payload.get("baseline") or {}).get("absent"))
    check("sb1 a jest-shaped runner that fails an empty suite: a task adding a new "
          "failing test file gets a green baseline - HEAD's run made with the new "
          "file ABSENT, never an empty stub - and the red is proved, the basis "
          "saying the file was left absent: %r" % (got,),
          all(code == M.E_PROVED and "left absent" in str(basis)
              and "Test suite failed to run" not in str(basis)
              and absent == [new_js]
              for code, basis, absent in got.values()) and len(got) == 2)

    pytest = _fake_runner("stamp-fake-pytest-", "pytest", _FAKE_PYTEST)
    new_py = "tests/test_new.py"
    root_p, man_p = _new_file_repo(
        "stamp-red-newpy-", {}, {new_py: "def test_two():\n    assert v() == 2\n"},
        new_py)
    code_p, payload_p = _red(root_p, man_p, [py, pytest, new_py])
    basis_p = (payload_p.get("redFirst") or {}).get("basis", json.dumps(payload_p))
    base_p = payload_p.get("baseline") or {}
    head_p = (payload_p.get("run") or {}).get("head") or {}
    check("sb2 THE ALLOW CASE for sb1: a pytest task adding a new test file keeps "
          "today's baseline - the file laid over as an empty stub, HEAD's run "
          "exiting 5 with no tests ran and accepted as green - and is proved: "
          "exit=%r baseline=%r head exit=%r %s"
          % (code_p, base_p, head_p.get("exit"), basis_p[:300]),
          code_p == M.E_PROVED and "laid over as empty files" in basis_p
          and "left absent" not in basis_p
          and base_p.get("stubbed") == [new_py] and base_p.get("absent") == []
          and head_p.get("exit") == 5)

    old_red = {"tests/old.test.js": _js_test("old", [("v is already two", "v()", "2")])}
    root_r, man_r = _new_file_repo("stamp-red-newjs-red-", old_red, adds, new_js)
    code_r, payload_r = _red(root_r, man_r, [py, jest, "tests/old.test.js", new_js])
    basis_r = (payload_r.get("redFirst") or {}).get("basis", json.dumps(payload_r))
    head_r = "\n".join(((payload_r.get("run") or {}).get("head") or {})
                       .get("outputTail") or [])
    check("sb3 THE ALLOW CASE for sb1, the over-fire direction: with the new file "
          "absent, a baseline whose remaining target is red at HEAD still answers "
          "could-not-prove - the red read off HEAD's own failing case, not off an "
          "empty suite: exit=%r absent=%r head=%r %s"
          % (code_r, (payload_r.get("baseline") or {}).get("absent"), head_r,
             basis_r[:300]),
          code_r == M.E_CANNOT_PROVE and "already red" in basis_r
          and (payload_r.get("baseline") or {}).get("absent") == [new_js]
          and "old › v is already two" in head_r
          and "Test suite failed to run" not in head_r)


def _none_found_cases(check):
    new_js = ["tests/new.test.js"]
    sentence = "No tests found, exiting with code 1\n"
    failing = (sentence + " FAIL  tests/old.test.js\n  ● old › holds\n\n"
               "    expect(received).toBe(expected) // Object.is equality\n\n"
               "Test Suites: 1 failed, 1 total\nTests:       1 failed, 1 total\n")
    refused = M.baseline_problem({"code": 1, "text": failing, "problem": None,
                                  "absent": new_js}, ["npx", "jest"])
    check("sb4 jest's no-test-file sentence beside a tally counting a failure is "
          "NOT a green baseline, a file left absent or not - the sentence alone "
          "never vouches for a run that failed: %r" % (refused,),
          refused is not None and "not green" in refused)
    got = dict((how, M.baseline_problem(dict(head, problem=None), ["npx", "jest"]))
               for how, head in (
                   ("the sentence alone", {"code": 1, "text": sentence,
                                           "absent": new_js}),
                   ("the sentence and a tally counting nothing",
                    {"code": 1, "text": sentence + "Tests:       0 total\n",
                     "absent": new_js}),
                   ("vitest's sentence", {"code": 1, "absent": new_js,
                                          "text": "No test files found, exiting "
                                                  "with code 1\n"})))
    no_absent = M.baseline_problem({"code": 1, "text": sentence, "problem": None,
                                    "absent": []}, ["npx", "jest"])
    check("sb5 THE ALLOW CASE for sb4: with a file left absent, the sentence alone, "
          "or beside a tally counting nothing, IS a green baseline under jest and "
          "vitest alike - and with no file left absent it is not, a path that "
          "matched nothing being a misnamed one: %r absent-none %r"
          % (got, no_absent),
          all(v is None for v in got.values()) and len(got) == 3
          and no_absent is not None)


# --- dependencies: the project's ignored node_modules linked into the throwaway ---
# The throwaway holds tracked files only. These fixtures keep the jest-shaped
# runner INSIDE an ignored `node_modules`, reached through a `.bin` link the way
# npm lays one out, so a run can start only when the helper links that directory
# in - and a sentinel beside it shows the removal unlinked rather than descended.
def _deps_repo(prefix, wt_cases, head_extra=None, deps=True):
    """A repository ignoring `node_modules/`, HEAD at `v = 1` and the working tree
    at `v = 2` with a new `tests/new.test.js` holding `wt_cases`; with `deps`, an
    ignored `node_modules` holding the runner, a `.bin/jest` link to it and a
    sentinel file. Returns `(root, man, cmd)`."""
    new_js = "tests/new.test.js"
    head = {".gitignore": "node_modules/\n"}
    head.update(head_extra or {})
    root, man = _new_file_repo(prefix, head,
                               {new_js: _js_test("mine", wt_cases)}, new_js)
    if deps:
        _deps_dir(root)
    return root, man, [sys.executable, "node_modules/.bin/jest", new_js]


def _deps_dir(base):
    """`base/node_modules` with the fake runner, its `.bin` link and a sentinel."""
    nm = os.path.join(base, "node_modules")
    os.makedirs(os.path.join(nm, "fakejest"))
    os.makedirs(os.path.join(nm, ".bin"))
    _write(os.path.join(nm, "fakejest", "jest.py"), _FAKE_JEST)
    _write(os.path.join(nm, "sentinel.txt"), "the shared tree's dependency\n")
    os.makedirs(os.path.join(nm, ".cache"))
    os.symlink(os.path.join("..", "fakejest", "jest.py"),
               os.path.join(nm, ".bin", "jest"))
    return nm


def _deps_basis(payload):
    return ((payload.get("redFirst") or {}).get("basis") or payload.get("note")
            or json.dumps(payload))


def _deps_cases(check):
    root, man, cmd = _deps_repo("stamp-red-deps-", [("v is two", "v()", "2")],
                                head_extra={".npmrc": "fund=false\n"})
    code, payload = _red(root, man, cmd)
    basis = _deps_basis(payload)
    nm = os.path.join(root, "node_modules")
    kept = [rel for rel in ("sentinel.txt", "fakejest/jest.py", ".bin/jest")
            if os.path.lexists(os.path.join(nm, *rel.split("/")))]
    cache = os.listdir(os.path.join(nm, ".cache"))
    check("sd1 with --deps-from defaulting to --project, an ignored node_modules "
          "holding a jest-shaped runner is linked into the throwaway and a new "
          "failing test answers proved - without the link the runner is absent "
          "there and the answer was could-not-prove; the basis names the linked "
          "directory and the TRACKED .npmrc as carried with HEAD, and the removal "
          "left every file behind the links in place, the runner's write into "
          "node_modules/.cache staying in the throwaway: exit=%r kept=%r "
          "source cache=%r %s" % (code, kept, cache, basis[:600]),
          code == M.E_PROVED and "linked" in basis and "node_modules" in basis
          and ".npmrc" in basis and "carried" in basis
          and kept == ["sentinel.txt", "fakejest/jest.py", ".bin/jest"]
          and cache == []
          and (payload.get("dependencies") or {}).get("linked") == ["node_modules"]
          and (payload.get("throwaway") or {}).get("removed") is True)

    outside = _harness.fixture_root("stamp-red-deps-store-")
    _write(os.path.join(outside, "index.js"), "module.exports = 1;\n")
    root_w, man_w, cmd_w = _deps_repo("stamp-red-deps-ws-", [("v is two", "v()", "2")])
    os.makedirs(os.path.join(root_w, "packages", "ws"))
    _write(os.path.join(root_w, "packages", "ws", "index.js"), "x\n")
    _git(root_w, "add", "packages/ws/index.js")
    _git(root_w, "commit", "-q", "-m", "a workspace package")
    os.symlink(os.path.join(root_w, "packages", "ws"),
               os.path.join(root_w, "node_modules", "ws"))
    code_w, payload_w = _red(root_w, man_w, cmd_w)
    basis_w = _deps_basis(payload_w)
    run_w = payload_w.get("run") or {}
    skipped_w = (payload_w.get("dependencies") or {}).get("skipped") or []
    check("sd2 a node_modules holding an entry that links into the shared working "
          "tree (a workspace package) is NOT LINKED, its reason naming the entry "
          "in the skipped list the basis prints, and the run is still made - "
          "here the runner lived in that node_modules, so the throwaway lacks it "
          "and the answer is could-not-prove for that reason, not a refusal: "
          "exit=%r skipped=%r head=%r %s"
          % (code_w, skipped_w, run_w.get("head"), basis_w[:600]),
          code_w == M.E_CANNOT_PROVE
          and [s[0] for s in skipped_w] == ["node_modules"]
          and "node_modules/ws" in skipped_w[0][1]
          and "not linked: node_modules (" in basis_w
          and run_w.get("head") is not None
          and (payload_w.get("dependencies") or {}).get("linked") == [])

    root_s, man_s, cmd_s = _deps_repo("stamp-red-deps-st-", [("v is two", "v()", "2")])
    os.symlink(outside, os.path.join(root_s, "node_modules", "stored"))
    code_s, payload_s = _judged(root_s, man_s, cmd_s, "sd3")
    basis_s = _deps_basis(payload_s)
    check("sd3 THE ALLOW CASE for sd2: an entry linking OUTSIDE the project (a "
          "package store), and the `.bin` link resolving inside node_modules "
          "itself, leave node_modules linked by the dependency plan, and the red "
          "its runs recorded is proved - the refusal reads where a link lands, "
          "not that it is a link: exit=%r %s" % (code_s, basis_s[:600]),
          code_s == M.E_PROVED and "workspace" not in basis_s
          and "dependencies linked from the project root" in basis_s
          and "node_modules" in basis_s)

    root_g, man_g, cmd_g = _deps_repo("stamp-red-deps-green-", [("one is one", "1", "1")])
    _write(os.path.join(root_g, ".npmrc"), "fund=false\n")
    os.makedirs(os.path.join(root_g, "scratch", "node_modules", "x"))
    # Outside the tree on purpose: a value under the root is already dropped as
    # a path into the shared tree, and would pass this case without the new rule.
    userrc = os.path.join(_harness.fixture_root("stamp-red-deps-rc-"), "npmrc")
    code_g, payload_g = _with_env("NPM_CONFIG_USERCONFIG", userrc,
                                  lambda: _red(root_g, man_g, cmd_g))
    note = _deps_basis(payload_g)
    dropped = (payload_g.get("environment") or {}).get("dropped") or []
    check("sd4 THE ALLOW CASE: a test that passes without the fix stays not red "
          "(exit 1) with dependencies linked, and the note names the linked "
          "directory, the source path a runner may write back through, the cache "
          "directories kept in the throwaway, a node_modules whose parent HEAD "
          "lacks as not linked, and the untracked project .npmrc as "
          "dropped, with NPM_CONFIG_USERCONFIG dropped from the environment: "
          "exit=%r dropped=%r %s" % (code_g, dropped, note[:800]),
          code_g == M.E_NOT_RED and "linked" in note
          and "the project's own node_modules" in note
          and not any(r in note for r in (root_g, os.path.realpath(root_g)))
          and ".cache" in note and ".npmrc" in note and "dropped" in note
          and "not linked: scratch/node_modules (its parent directory is not at "
              "HEAD)" in note
          and "NPM_CONFIG_USERCONFIG" in dropped)

    root_p, man_p, cmd_p = _deps_repo("stamp-red-deps-from-",
                                      [("v is two", "v()", "2")], deps=False)
    source = _harness.fixture_root("stamp-red-deps-source-")
    _harness.git(None, "init", "-q", source, prefix=("git",))
    _write(os.path.join(source, ".gitignore"), "node_modules/\n")
    _deps_dir(source)
    code_n, payload_n = _red(root_p, man_p, cmd_p)
    code_f, payload_f = _red(root_p, man_p, cmd_p, "--deps-from", source)
    check("sd5 --deps-from names another checkout holding node_modules: a project "
          "with none of its own proves the red from it, and without the flag the "
          "same run is could-not-prove: without=%r with=%r %s"
          % (code_n, code_f, _deps_basis(payload_f)[:600]),
          code_n == M.E_CANNOT_PROVE and code_f == M.E_PROVED
          and "linked from the project root" in _deps_basis(payload_f)
          and not any(s in _deps_basis(payload_f)
                      for s in (source, os.path.realpath(source))))


# A unittest suite and an in-repo `.venv` git ignores, whose site-packages
# holds an editable install's `.pth` - the shape `pip install -e .` leaves.
_UNIT_HEAD = ("import os, sys, unittest\n"
              "sys.path.insert(0, os.path.join(os.path.dirname("
              "os.path.abspath(__file__)), '..', 'src'))\n"
              "import mine\n\n\n"
              "class Mine(unittest.TestCase):\n"
              "    def test_v_is_set(self):\n"
              "        self.assertTrue(mine.v >= 1)\n")
_UNIT_NEW = _UNIT_HEAD + ("\n    def test_v_is_two(self):\n"
                          "        self.assertEqual(mine.v, 2)\n")


def _venv_repo(prefix, pth_target):
    """`(root, man, cmd)` - HEAD at `v = 1` with a green unittest file, the
    working tree at `v = 2` with a new case, and an ignored `.venv` whose
    site-packages holds an editable `.pth` naming `pth_target`, which is
    "<root>" for the repository itself."""
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tests"))
    _write(os.path.join(root, ".gitignore"), ".venv/\n")
    _write(os.path.join(root, "tests", "test_mine.py"), _UNIT_HEAD)
    _git(root, "add", ".gitignore", "tests/test_mine.py")
    _git(root, "commit", "-q", "-m", "tests")
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(root, "tests", "test_mine.py"), _UNIT_NEW)
    site = os.path.join(root, ".venv", "lib", "python3.12", "site-packages")
    os.makedirs(site)
    _write(os.path.join(site, "__editable__.proj-0.1.pth"),
           pth_target.replace("<root>", root) + "\n")
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["src/mine.py", "tests/test_mine.py"]
    task["tests"] = {"mode": "tdd", "add": ["tests/test_mine.py: test_v_is_two"]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man, [sys.executable, "-m", "unittest", "-v", "tests.test_mine"]


def _venv_cases(check):
    root, man, cmd = _venv_repo("stamp-red-venv-in-", "<root>")
    code, payload = _red(root, man, cmd)
    deps = payload.get("dependencies") or {}
    basis = _deps_basis(payload)
    check("sd6 an in-repo .venv whose site-packages holds an editable `.pth` "
          "naming the project, under a unittest command run by the system "
          "python, still proves: the .venv is not linked, its reason naming the "
          "`.pth`, and the run the command never needed it for is made: "
          "exit=%r deps=%r %s" % (code, deps, basis[:600]),
          code == M.E_PROVED and deps.get("linked") == []
          and [s[0] for s in deps.get("skipped") or []] == [".venv"]
          and "__editable__.proj-0.1.pth" in (deps.get("skipped") or [["", ""]])[0][1]
          and "not linked: .venv (" in basis)
    outside = _harness.fixture_root("stamp-red-venv-elsewhere-")
    root_o, man_o, cmd_o = _venv_repo("stamp-red-venv-out-", outside)
    code_o, payload_o = _red(root_o, man_o, cmd_o)
    deps_o = payload_o.get("dependencies") or {}
    check("sd7 THE ALLOW CASE for sd6: a .venv whose `.pth` names a path outside "
          "the project is linked as before - the skip reads where an entry "
          "lands, not that a `.pth` exists - and the red still proves: "
          "exit=%r deps=%r" % (code_o, deps_o),
          code_o == M.E_PROVED and deps_o.get("linked") == [".venv"]
          and deps_o.get("skipped") == [])


def _encoding_cases(check):
    """The fake runners are files this suite writes and then runs, so their
    source has to survive a locale that cannot encode a jest bullet - the
    windows-latest default is cp1252 - and so does every fixture `_write`
    lays down."""
    loud = dict((name, sorted(set(c for c in src if ord(c) > 127)))
                for name, src in (("_FAKE_JEST", _FAKE_JEST),
                                  ("_FAKE_PYTEST", _FAKE_PYTEST)))
    check("sd10 the fake runners' sources are ASCII, the bullet and the chain "
          "separator built when the runner runs - a literal one cannot be "
          "written under a locale with no code for it, which raised while the "
          "sd-deps and sb-new-file fixtures were being built: %r" % (loud,),
          loud == {"_FAKE_JEST": [], "_FAKE_PYTEST": []}
          and "chr(0x25CF)" in _FAKE_JEST)
    root = _harness.fixture_root("stamp-encoding-")
    try:
        # No newline: text mode writes one as CRLF on windows, which is no
        # question about encoding.
        text = "  %s mine %s v is two" % (chr(0x25CF), chr(0x203A))
        path = os.path.join(root, "out.txt")
        try:
            _write(path, text)
            with open(path, "rb") as fh:
                got = fh.read()
        except UnicodeError as exc:
            got = "raised %r" % (exc,)
    finally:
        _harness.remove_tree(root)
    check("sd11 `_write` lays text down as UTF-8 whatever the locale, so a "
          "fixture holding a character the locale lacks is written rather than "
          "raised on, in the bytes the helper reads back - this can go red only "
          "where the locale is not UTF-8, which is the windows leg: %r" % (got,),
          got == text.encode("utf-8"))


def _scan(source, rels, roots, deadline):
    """`workspace_links` under the deadline, or the exception it raised named."""
    try:
        return M.workspace_links(source, rels, roots, deadline)
    except Exception as exc:
        return "raised %r" % (exc,)


def _scan_cases(check):
    root = _harness.fixture_root("stamp-scan-")
    os.makedirs(os.path.join(root, "packages", "ws"))
    nm = os.path.join(root, "node_modules")
    os.makedirs(os.path.join(nm, "@scope"))
    os.makedirs(os.path.join(nm, "pkg", "deep", "deeper"))
    pkg = os.path.join(root, "packages", "ws")
    os.symlink(pkg, os.path.join(nm, "ws"))
    os.symlink(pkg, os.path.join(nm, "@scope", "ws"))
    # Neither of these is an entry shape a workspace or an editable install
    # leaves, so a scan bounded to those shapes does not open them.
    os.symlink(pkg, os.path.join(nm, "pkg", "deep", "deeper", "inner"))
    _write(os.path.join(nm, "pkg", "deep", "stray.pth"), pkg + "\n")
    site = os.path.join(root, ".venv", "lib", "python3.12", "site-packages")
    os.makedirs(os.path.join(site, "lib"))
    _write(os.path.join(site, "__editable__.x-1.pth"), pkg + "\n")
    _write(os.path.join(site, "lib", "nested.pth"), pkg + "\n")
    roots = [root, os.path.realpath(root)]
    got = _scan(root, ["node_modules", ".venv"], roots, time.time() + _AMPLE_DEADLINE)
    found = sorted(e for e, _t in got[0]) if isinstance(got, tuple) else got
    check("sd8 the workspace-link scan reads only the entry shapes that can be "
          "links: top-level and scoped entries, and `.pth` or `__editable__` "
          "files directly under site-packages - a link deep inside a package and "
          "a `.pth` outside site-packages are never opened: %r" % (found,),
          found == [".venv/lib/python3.12/site-packages/__editable__.x-1.pth",
                    "node_modules/@scope/ws", "node_modules/ws"]
          and got[1] is None)
    late = _scan(root, ["node_modules", ".venv"], roots, time.time() - 1)
    check("sd9 THE ALLOW CASE for sd8, the bound in time: a scan started past "
          "the deadline answers with a timeout problem and no list, and one "
          "with time left (sd8) answers with no problem: %r" % (late,),
          isinstance(late, tuple) and late[0] is None
          and "timed out" in (late[1] or ""))



# --- dependencies on Windows: no symlink privilege, and git's own spelling ---
# CI's Windows runner holds the symlink privilege, so a refusal is simulated:
# the probe is handed a symlink that raises, the junction maker is replaced by a
# directory symlink standing in for it, and `_is_junction` by a check that knows
# which stand-ins were made. What CANNOT be simulated off Windows is
# `_winapi.CreateJunction` itself and how git and `shutil.rmtree` treat a real
# junction - which is why the helper removes its own before either runs.
def _refused(src, dst, target_is_directory=False):
    raise OSError(1314, "A required privilege is not held by the client")


def _windows_cases(check):
    fn = getattr(M, "native_top", None)
    nt = fn("C:/Users/runner/AppData/Local/Temp/repo", ntpath) if fn else None
    check("sw1 git's forward-slashed --show-toplevel is respelled natively, so a "
          "path joined onto it is the one a caller holding the Windows spelling "
          "compares against (the comparison sd4 and sd5 make), and a POSIX path "
          "is left as it is: %r" % (nt,),
          fn is not None and nt == "C:\\Users\\runner\\AppData\\Local\\Temp\\repo"
          and ntpath.join(nt, "node_modules")
          == "C:\\Users\\runner\\AppData\\Local\\Temp\\repo\\node_modules"
          and fn("/tmp/a/repo", posixpath) == "/tmp/a/repo")

    root = _harness.fixture_root("stamp-sw-plan-")
    _harness.git(None, "init", "-q", root, prefix=("git",))
    _write(os.path.join(root, ".gitignore"), "node_modules/\n")
    _deps_dir(root)
    seen = []
    plan = None
    if fn is not None:
        M.native_top = lambda text, pathmod=None: seen.append(text) or fn(text, pathmod)
        try:
            plan, _p = M.dependency_plan(root, root, time.time() + _AMPLE_DEADLINE)
        finally:
            M.native_top = fn
    check("sw2 the dependency plan's source is git's toplevel passed through "
          "native_top - the spelling every path in the basis is joined onto - "
          "and the plan names the link kind it will use: seen=%r plan=%r"
          % (seen, plan and {k: plan[k] for k in ("source", "kind")}),
          len(seen) == 1 and plan is not None and plan["source"] == fn(seen[0])
          and plan.get("kind") == getattr(M, "LINK_SYMLINK", None))

    kind = getattr(M, "link_kind", None)
    probe = _harness.fixture_root("stamp-sw-probe-")
    got = ((kind(probe, "nt", _refused), kind(probe, "posix", _refused),
            kind(probe, "nt")) if kind else None)
    check("sw3 a refused symlink on Windows selects junctions; the same refusal "
          "elsewhere keeps the symlink kind, whose own link then reports it as "
          "before; and a symlink that works on Windows stays a symlink - the "
          "probe leaves nothing behind: %r left=%r" % (got, os.listdir(probe)),
          got == (getattr(M, "LINK_JUNCTION", None), getattr(M, "LINK_SYMLINK", 0),
                  getattr(M, "LINK_SYMLINK", 0))
          and os.listdir(probe) == [])

    src_root = _harness.fixture_root("stamp-sw-src-")
    nm = _deps_dir(src_root)
    dst_root = _harness.fixture_root("stamp-sw-dst-")
    made = {"junction": [], "file": []}

    def stand_in(entry, target):
        made["junction"].append(os.path.basename(entry))
        os.symlink(entry, target, target_is_directory=True)

    def as_file(entry, target):
        made["file"].append(os.path.basename(entry))
        M._hard_link_or_copy(entry, target)

    problem = "link_dependencies takes no ops"
    words = ""
    sentinel = os.path.join(dst_root, "node_modules", "sentinel.txt")
    if kind is not None:
        jplan = {"source": src_root, "linked": ["node_modules"],
                 "kind": M.LINK_JUNCTION}
        problem = M.link_dependencies(dst_root, jplan,
                                      {"symlink": _refused, "junction": stand_in,
                                       "file": as_file})
        words = M.deps_clause(dict(jplan, skipped=[], npmrc=["none"]))
    check("sw4 with the junction kind every directory entry goes to the junction "
          "maker and every file to a hard link, none to the refused symlink, the "
          "cache directory linked by neither, and the basis names the kind: "
          "problem=%r made=%r %s" % (problem, made, words[:300]),
          problem is None and made == {"junction": [".bin", "fakejest"],
                                       "file": ["sentinel.txt"]}
          and os.path.isfile(sentinel)
          and os.stat(sentinel).st_nlink == 2
          and "junction" in words and "privilege" in words)

    removed = None
    if kind is not None:
        stand_ins = set(os.path.join(dst_root, "node_modules", n)
                        for n in made["junction"])
        removed = M.unlink_junctions(dst_root, jplan,
                                     lambda p: p in stand_ins)
    dst_nm = os.path.join(dst_root, "node_modules")
    left = sorted(os.listdir(dst_nm)) if os.path.isdir(dst_nm) else None
    check("sw5 unlink_junctions removes each junction the helper made in the "
          "throwaway and nothing behind it - the source's runner survives - "
          "while a hard-linked file is left to git's reset: problem=%r left=%r"
          % (removed, left),
          kind is not None and removed is None and left == ["sentinel.txt"]
          and os.path.isfile(os.path.join(nm, "fakejest", "jest.py")))

    posix_left = None
    if kind is not None:
        other = _harness.fixture_root("stamp-sw-posix-")
        M.link_dependencies(other, {"source": src_root, "linked": ["node_modules"],
                                    "kind": M.LINK_SYMLINK})
        M.unlink_junctions(other, {"linked": ["node_modules"]})
        posix_left = sorted(os.listdir(os.path.join(other, "node_modules")))
    check("sw6 THE ALLOW CASE for sw5: symlinks are never read as junctions, so "
          "the POSIX path keeps every link for git's reset to unlink, exactly as "
          "before: %r" % (posix_left,),
          posix_left == [".bin", "fakejest", "sentinel.txt"])

    root_j, man_j, cmd_j = _deps_repo("stamp-red-deps-junction-",
                                      [("v is two", "v()", "2")])
    jmade = []
    lines = []
    code_j = None
    if kind is not None:
        def j_stand_in(entry, target):
            jmade.append(target)
            os.symlink(entry, target, target_is_directory=True)

        held = (M._probe_link_kind, M.LINK_OPS, M._is_junction)
        M._probe_link_kind = lambda: M.LINK_JUNCTION
        M.LINK_OPS = dict(held[1], junction=j_stand_in, symlink=_refused)
        M._is_junction = lambda p: p in jmade and os.path.lexists(p)
        try:
            code_j = M.main(["red", "--project", root_j, "--manifest", man_j,
                             "--task", "P1.1", "--json", "--"] + cmd_j,
                            out=lines.append)
        finally:
            M._probe_link_kind, M.LINK_OPS, M._is_junction = held
    try:
        payload_j = json.loads("\n".join(lines))
    except ValueError:
        payload_j = {}
    basis_j = _deps_basis(payload_j)
    nm_j = os.path.join(root_j, "node_modules")
    check("sw7 a red run on an account with no symlink privilege (simulated) still "
          "proves through junctions and hard links, the basis naming the kind; "
          "each junction was made and removed by the helper, the source's "
          "runner and sentinel survive, and the sentinel's hard link went with "
          "the throwaway: exit=%r made=%d nlink=%r %s"
          % (code_j, len(jmade),
             os.stat(os.path.join(nm_j, "sentinel.txt")).st_nlink, basis_j[:500]),
          code_j == M.E_PROVED and "junction" in basis_j and len(jmade) >= 2
          and not any(os.path.lexists(p) for p in jmade)
          and os.path.isfile(os.path.join(nm_j, "fakejest", "jest.py"))
          and os.stat(os.path.join(nm_j, "sentinel.txt")).st_nlink == 1
          and (payload_j.get("throwaway") or {}).get("removed") is True)


def _colon_name_refusal():
    """Why a file named with a leading `:` cannot be made here, or None."""
    probe = _harness.fixture_root("stamp-colon-probe-")
    try:
        open(os.path.join(probe, ":probe"), "w").close()
        return None
    except OSError as exc:
        return "%s: %s" % (type(exc).__name__, exc)


def _edge_cases(check):
    """The junction, probe, root-spelling and pathspec edges of `red`."""
    root_k, man_k, cmd_k = _deps_repo("stamp-red-unremovable-",
                                      [("v is two", "v()", "2")])
    lines = []
    held = M.unlink_junctions
    M.unlink_junctions = lambda path, plan, is_junction=None: (
        "could not remove the junction %s: simulated" % (path,))
    try:
        code_k = M.main(["red", "--project", root_k, "--manifest", man_k,
                         "--task", "P1.1", "--json", "--"] + cmd_k,
                        out=lines.append)
    finally:
        M.unlink_junctions = held
    try:
        thrown = json.loads("\n".join(lines)).get("throwaway") or {}
    except ValueError:
        thrown = {}
    holder = os.path.dirname(thrown.get("path") or "")
    kept = bool(holder) and os.path.isdir(holder)
    # Every throwaway the proof made is left, not only the one `path` names:
    # the baseline's has a holder of its own, listed in `trees`.
    for tree in [thrown.get("path") or ""] + list(thrown.get("trees") or []):
        if tree and os.path.isdir(os.path.dirname(tree)):
            _harness.remove_tree(os.path.dirname(tree))
    subprocess.run(["git", "-C", root_k, "worktree", "prune"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # sw7 is the other direction: junctions that do come out leave
    # `removed` true, so a removal skipped unconditionally is red there.
    check("sw8 a junction the helper cannot remove skips the throwaway's "
          "removal - git is not trusted to tell it from a directory - and is "
          "reported: exit %r, removed %r, problem %r, throwaway still there %r"
          % (code_k, thrown.get("removed"), thrown.get("problem"), kept),
          code_k == M.E_LEFT_BEHIND and thrown.get("removed") is False
          and "simulated" in (thrown.get("problem") or "") and kept)

    asked = []

    def counted(prefix=None):
        asked.append(prefix)
        raise OSError(28, "No space left on device")

    probe = getattr(M, "_probe_link_kind")
    try:
        got = (probe("posix", counted), len(asked), probe("nt", counted),
               len(asked), probe("nt"))
    except (TypeError, OSError) as exc:
        got = ("raised %s: %s" % (type(exc).__name__, exc),)
    check("sw9 the link-kind probe makes nothing off Windows, where a symlink is "
          "the only kind; on Windows a scratch directory that cannot be made "
          "answers junctions instead of raising, and one that can is probed "
          "(a working symlink stays a symlink): %r" % (got,),
          got == (M.LINK_SYMLINK, 0, M.LINK_JUNCTION, 1, M.LINK_SYMLINK))

    root_r, man_r, cmd_r = _deps_repo("stamp-red-root-", [("v is two", "v()", "2")],
                                      deps=False)
    real_root = os.path.realpath(root_r)
    head_part, tail_part = real_root.replace(os.sep, "/").rsplit("/", 1)
    spelled = "%s//%s/." % (head_part, tail_part)
    git_held = M._git

    def toplevel(where, args, **kw):
        if args == ["rev-parse", "--show-toplevel"]:
            return 0, spelled
        return git_held(where, args, **kw)

    M._git = toplevel
    try:
        args = M.build_parser().parse_args(
            ["red", "--project", root_r, "--manifest", man_r, "--task", "P1.1"])
        scope, problem = M._red_scope(args, cmd_r, time.time() + _AMPLE_DEADLINE)
    finally:
        M._git = git_held
    check("sw10 red's root is git's toplevel in this platform's own spelling - "
          "handed one with doubled and forward separators and a trailing `.`, "
          "the scope's root is the normalised path: %r -> %r (%r)"
          % (spelled, scope and scope.get("root"), problem),
          problem is None and scope.get("root") == real_root)

    refused = _colon_name_refusal()
    if refused is not None:
        _harness.skip(check, "sw11", "a file name beginning with ':' cannot be "
                      "made here (%s)" % (refused,), True)
        return
    root_c = _harness.fixture_root("stamp-colon-")
    _harness.git(None, "init", "-q", root_c, prefix=("git",))
    _write(os.path.join(root_c, ":colon_test.py"), "x = 1\n")
    _write(os.path.join(root_c, "colon_test.py"), "x = 2\n")
    _git(root_c, "add", "-A")
    _git(root_c, "commit", "-q", "-m", "base")
    _git(root_c, "rm", "-q", "colon_test.py")
    _git(root_c, "commit", "-q", "-m", "only the colon name")
    got_c = M._at_head(root_c, [":colon_test.py", "colon_test.py"],
                       time.time() + _AMPLE_DEADLINE)
    check("sw11 a declared path beginning with ':' is asked of git literally: "
          "HEAD holds it, and the name it would mean as pathspec magic, which "
          "HEAD no longer holds, is not reported present: %r" % (got_c,),
          got_c == (set([":colon_test.py"]), None))


# --- a missing module, read off each runner's own spelling of it ---
# What each runner prints when a test imports a module that does not exist yet.
# vitest 4.1.10's line was captured on 2026-10-11 from `vitest run` over a test
# importing `../src/add` with no such file (the importer printed absolute);
# Vite's own import analysis prints the `Failed to resolve import` shape; jest
# prints the `from '<importer>'` shape `_JEST_NO_SUITE` carries; node's ESM
# loader prints `ERR_MODULE_NOT_FOUND` with both paths absolute.
def _vitest_missing(spec, importer):
    return (" FAIL  tests/add.test.js [ tests/add.test.js ]\n"
            "Error: Cannot find module '%s' imported from %s\n\n"
            " Test Files  1 failed (1)\n      Tests  no tests\n" % (spec, importer))


def _vite_missing(spec):
    return (" FAIL  tests/add.test.js [ tests/add.test.js ]\n"
            "Error: Failed to resolve import \"%s\" from \"tests/add.test.js\". "
            "Does the file exist?\n\n"
            " Test Files  1 failed (1)\n      Tests  no tests\n" % (spec,))


def _jest_missing(spec):
    return _JEST_NO_SUITE.replace("'../src/add'", "'%s'" % (spec,))


def _node_missing(target, importer):
    return ("node:internal/modules/esm/resolve:275\n"
            "    throw new ERR_MODULE_NOT_FOUND(\n          ^\n\n"
            "Error [ERR_MODULE_NOT_FOUND]: Cannot find module '%s' imported from "
            "%s\n    at finalizeResolution (node:internal/modules/esm/resolve:"
            "275:11)\n" % (target, importer))


def _missing_module_cases(check):
    root = _seeded_repo("stamp-missing-")
    # The throwaway's path HOLDS A SPACE: a runner prints the importer as it
    # is, unquoted to the end of its line, so a reading that stops at the
    # first space loses the file on any machine whose temp directory has one.
    tree = os.path.join(_harness.fixture_root("stamp-missing-tree-"), "the tree")
    for rel in ("src/add.js", "src/sum.mjs"):
        _write(os.path.join(root, *rel.split("/")),
               "export function add(a, b) { return a + b; }\n")
    passing = " Test Files  1 passed (1)\n      Tests  1 passed (1)\n"
    ctx = {"root": root, "implementation": ["src/add.js", "src/sum.mjs"],
           "tests": ["tests/add.test.js", "tests/run.mjs"], "cases": [],
           "symbols": [], "dropped": [], "new": [], "absent": [],
           "head_files": None, "head_defs": None, "head_modules": None,
           "head_js": None, "path": tree}

    def grade(cmd, text, second_text=passing):
        run = {"cmd": cmd, "code": 1, "text": text, "problem": None,
               "head": {"code": 0, "text": "", "problem": None},
               "second": {"code": 0, "text": second_text, "problem": None},
               "fix": None}
        code, _v, block, _n = M.red_verdict(run, ctx)
        return code, (block or {}).get("basis", "")

    vitest = ["npx", "vitest", "run"]
    importer = tree + "/tests/add.test.js"
    shapes = [
        ("vitest", vitest, _vitest_missing("../src/add", importer),
         _vitest_missing("../src/other", importer)),
        ("vite", vitest, _vite_missing("../src/add"), _vite_missing("../src/other")),
        ("jest", ["npx", "jest"], _jest_missing("../src/add"),
         _jest_missing("../src/other")),
        ("node", ["node", "tests/run.mjs"],
         _node_missing(tree + "/src/sum.mjs", tree + "/tests/run.mjs"),
         _node_missing(tree + "/src/other.mjs", tree + "/tests/run.mjs")),
    ]
    got = dict((name, (grade(cmd, hit), grade(cmd, miss)))
               for name, cmd, hit, miss in shapes)
    check("sm1 a missing-module failure whose path resolves to a declared "
          "implementation file new at HEAD is a missing-symbol red, read off "
          "each runner's own spelling - vitest's `imported from`, Vite's "
          "`Failed to resolve import`, jest's `from '<importer>'`, node's "
          "ERR_MODULE_NOT_FOUND - and the basis names the file: %r"
          % (dict((k, (v[0][0], v[0][1][:200])) for k, v in got.items()
                  if v[0][0] != M.E_PROVED),),
          all(v[0][0] == M.E_PROVED and ("src/add.js" in v[0][1]
                                         or "src/sum.mjs" in v[0][1])
              and "second run" in v[0][1] for v in got.values()))
    check("sm2 THE DENY TWIN for sm1: the same line naming a path no declared "
          "file answers stays could-not-prove, for every runner: %r"
          % (dict((k, v[1][0]) for k, v in got.items()),),
          all(v[1][0] == M.E_CANNOT_PROVE for v in got.values()))
    stays = grade(vitest, _vitest_missing("../src/add", importer),
                  second_text=_vitest_missing("../src/add", importer))
    check("sm3 THE DENY TWIN for sm1: a missing module the working tree's "
          "implementation does not supply - the second run still prints it - "
          "stays could-not-prove: %r" % (stays,),
          stays[0] == M.E_CANNOT_PROVE)


def _export_missing_cases(check):
    """A module that IS found, whose named export is not: node's and vite's
    own wording for it (`missing_subjects`'s "export" row), read as
    `--introduces` evidence straight off the export name - no `report_module`
    file resolution owed, since the specifier already resolved."""
    root = _harness.fixture_root("stamp-export-missing-")
    try:
        os.makedirs(os.path.join(root, "src"))
        _write(os.path.join(root, "src", "math.mjs"),
               "export function subtract(a, b) { return a - b; }\n")
        ctx = {"root": root, "implementation": ["src/math.mjs"],
               "tests": ["tests/math.test.mjs"], "cases": [],
               "symbols": ["subtract"], "dropped": [], "new": [], "absent": [],
               "head_files": None, "head_defs": None, "head_modules": None,
               "head_js": None, "path": None}
        missing = ("FAIL tests/math.test.mjs\n"
                   "SyntaxError: The requested module './math.mjs' does not "
                   "provide an export named 'subtract'\n")
        run = {"cmd": ["npx", "vitest", "run"], "code": 1, "text": missing,
               "problem": None, "head": {"code": 0, "text": "", "problem": None},
               "second": {"code": 0, "text": "Tests  1 passed (1)\n",
                         "problem": None},
               "fix": None}
        code, _v, block, _n = M.red_verdict(run, ctx)
        other = M.red_verdict(
            dict(run, text=missing.replace("subtract", "divide")), ctx)[0]
    finally:
        _harness.remove_tree(root)
    basis = (block or {}).get("basis", "")
    check("se1 a module found whose export is not - node's/vite's \"does not "
          "provide an export named\" wording - is read as --introduces "
          "evidence for the symbol it names, proved by a second run that no "
          "longer prints it: exit=%r %r" % (code, basis[-200:]),
          code == M.E_PROVED and "subtract" in basis and "second run" in basis)
    check("se2 THE DENY TWIN for se1: the error naming a DIFFERENT export than "
          "the one --introduces declares stays could-not-prove: %r" % (other,),
          other != M.E_PROVED)
    rollup = ('Error: "subtract" is not exported by "src/math.mjs", imported '
              'by "tests/math.test.mjs".\n')
    reports = M.missing_reports(rollup, "vitest")
    reports_other = M.missing_reports(rollup.replace("subtract", "divide"),
                                      "vitest")
    reports_none = M.missing_reports("Error: all fine, nothing exported\n",
                                     "vitest")
    check("se3 a rollup 'is not exported by' message is read as a missing "
          "export (the \"x\" is not exported by \"y\" wording names x and the "
          "module y): %r" % (reports,),
          len(reports) == 1 and reports[0].get("name") == "subtract"
          and reports[0].get("spec") == "src/math.mjs")
    check("se4 THE DENY TWIN for se3: text without that wording reads no "
          "missing export, and a different export name is carried as that "
          "name (%r) so the symbol check can refuse it: %r"
          % (reports_other, reports_none),
          reports_none == [] and len(reports_other) == 1
          and reports_other[0].get("name") == "divide")


# A playwright spec file: `test.describe`/`test` calls read by the SAME
# tokenizer jest's and vitest's files are (`js_test_cases`), since playwright
# imports its own `test` the same way and calls it the same way.
_PW_SPEC_NEW = "\n".join([
    "import { test, expect } from '@playwright/test';",
    "test.describe('math', () => {",
    "  test('adds numbers', async () => {",
    "    expect(1 + 2).toBe(3);",
    "  });",
    "});", ""])


def _pw_stats(unexpected=0, expected=0, flaky=0, skipped=0):
    return {"expected": expected, "unexpected": unexpected, "flaky": flaky,
            "skipped": skipped}


def _pw_json(chain=("math", "adds numbers"), file_rel="tests/example.spec.ts",
            status="unexpected",
            message="Error: expect(received).toBe(expected)"):
    """A playwright JSON reporter document (`--reporter=json`) naming one test
    under nested suites, failed when `status` is `"unexpected"`."""
    spec_title = chain[-1]
    suite_titles = chain[:-1]
    node = {"title": spec_title, "file": file_rel,
            "tests": [{"status": status,
                       "results": [{"status": "failed" if status == "unexpected"
                                    else "passed",
                                    "errors": ([{"message": message}]
                                              if status == "unexpected" else [])}]}]}
    suites = [{"specs": [node]}]
    for title in reversed(suite_titles):
        suites = [{"title": title, "suites": suites, "specs": []}]
    return json.dumps({"suites": suites,
                       "stats": _pw_stats(unexpected=1 if status == "unexpected" else 0,
                                          expected=0 if status == "unexpected" else 1)})


def _playwright_credit_cases(check):
    """A failing playwright run proves red end to end: its JSON reporter read,
    the failing spec located by file and title chain in a declared test file
    exactly as a jest or vitest case is (`JS_RUNNERS`), and credited because
    the working tree defines that chain."""
    new = "tests/example.spec.ts"
    text = _pw_json()
    empty_green = json.dumps({"suites": [], "stats": _pw_stats()})
    run = {"cmd": ["npx", "playwright", "test", "--reporter=json"], "code": 1,
           "text": text, "problem": None,
           "head": {"code": 0, "text": empty_green, "problem": None},
           "second": None,
           "fix": {"code": 0, "text": json.dumps(
               {"suites": [], "stats": _pw_stats(expected=1)}), "problem": None}}
    root = _harness.fixture_root("stamp-pw-credit-")
    try:
        os.makedirs(os.path.join(root, "tests"))
        _write(os.path.join(root, new), _PW_SPEC_NEW)
        ctx = {"root": root, "implementation": ["src/add.ts"], "tests": [new],
               "cases": [], "symbols": [], "dropped": [], "new": [new],
               "head_files": ["src/add.ts"], "head_defs": {}, "head_modules": {},
               "path": None, "head_js": M.js_test_definitions({})}
        code, _v, block, _n = M.red_verdict(run, ctx)
        line_text = (
            "  tests/example.spec.ts:4:7 › math › adds numbers\n\n"
            "     Error: expect(received).toBe(expected)\n\n"
            "  1 failed\n")
        run_line = dict(run, text=line_text)
        code_line, _v, block_line, _n = M.red_verdict(run_line, ctx)
    finally:
        _harness.remove_tree(root)
    basis = (block or {}).get("basis", "")
    check("sp1 a playwright JSON reporter's failing spec, new in a declared "
          "test file, is credited to the task and red proves it end to end: "
          "exit=%r %r" % (code, basis[-220:]),
          code == M.E_PROVED and "adds numbers" in basis)
    basis_line = (block_line or {}).get("basis", "")
    check("sp2 THE DENY TWIN for sp1: the SAME failure read off playwright's "
          "line/list reporter instead of its JSON one is not proved - that "
          "reporter carries no per-failure assertion detail, so the basis says "
          "the JSON reporter is needed: exit=%r %r" % (code_line, basis_line[-260:]),
          code_line == M.E_CANNOT_PROVE and "--reporter=json" in basis_line)

    # Mutating the shared reader must change the helper's verdict, and the
    # module must hold no reading of its own to fall back on.
    mid = _pw_json()
    shared = _runner_output._PW_ASSERTION
    before = M.classify_run(1, mid, None)[0]
    _runner_output._PW_ASSERTION = _runner_output.re.compile(r"^\Z(?!x)x")
    try:
        mutated = M.classify_run(1, mid, None)[0]
    finally:
        _runner_output._PW_ASSERTION = shared
    own = [n for n in ("_PW_LINE_ENTRY", "_VITEST_JSON_ASSERTION", "_PW_ASSERTION",
                       "red_read_tally", "red_failing_cases", "_json_blob",
                       "playwright_line_cases", "vitest_json_cases")
           if hasattr(M, n)]
    check("sp3 stamp-verification defines no Playwright or vitest pattern of "
          "its own - its red reading is the _runner_output reader's answer (a "
          "mutation of the shared reader changes the helper's verdict): "
          "before=%r mutated=%r own=%r" % (before, mutated, own),
          before == M.V_RED and mutated != M.V_RED and not own)


# What playwright 1.56.0 prints, captured, for `playwright test <path>` where
# the path names a spec that does not exist yet: exit 1, and under
# `--reporter=json` a document with no suites, nothing counted and the sentence
# in `errors`.
_PW_NONE_SENTENCE = ("Error: No tests found.\nMake sure that arguments are "
                     "regular expressions matching test files.\nYou may need "
                     "to escape symbols like \"$\" or \"*\" and quote the "
                     "arguments.")


def _pw_none_found_json(unexpected=0):
    return json.dumps({
        "config": {"version": "1.56.0"}, "suites": [],
        "errors": [{"message": _PW_NONE_SENTENCE, "stack": _PW_NONE_SENTENCE}],
        "stats": {"startTime": "2026-10-17T23:09:21.774Z", "duration": 5.1,
                  "expected": 0, "skipped": 0, "unexpected": unexpected,
                  "flaky": 0}}, indent=2)


def _playwright_none_found_cases(check):
    """A spec the task adds does not exist at HEAD, so playwright's HEAD run
    answers with its own `No tests found.` and exit 1 - the runner's counterpart
    of jest's and vitest's sentence. That is the red state of a new spec, not a
    baseline that was already broken."""
    new = "tests/example.spec.ts"
    cmd = ["npx", "playwright", "test", "--reporter=json", new]
    json_head = {"code": 1, "text": _pw_none_found_json(), "problem": None,
                 "absent": [new]}
    line_head = dict(json_head, text=_PW_NONE_SENTENCE + "\n")
    got = dict((how, M.baseline_problem(head, cmd))
               for how, head in (("json reporter", json_head),
                                 ("line reporter", line_head)))
    no_absent = M.baseline_problem(dict(json_head, absent=[]), cmd)
    broken = M.baseline_problem(
        dict(json_head, text=_pw_json(file_rel="tests/old.spec.ts")), cmd)
    mixed = json.loads(_pw_json(file_rel="tests/old.spec.ts"))
    mixed["errors"] = json.loads(_pw_none_found_json())["errors"]
    counted = M.baseline_problem(dict(json_head, text=json.dumps(mixed)), cmd)

    run = {"cmd": cmd, "code": 1, "text": _pw_json(), "problem": None,
           "head": json_head, "second": None,
           "fix": {"code": 0, "text": json.dumps(
               {"suites": [], "stats": _pw_stats(expected=1)}), "problem": None}}
    root = _harness.fixture_root("stamp-pw-none-found-")
    try:
        os.makedirs(os.path.join(root, "tests"))
        _write(os.path.join(root, new), _PW_SPEC_NEW)
        ctx = {"root": root, "implementation": ["src/add.ts"], "tests": [new],
               "cases": [], "symbols": [], "dropped": [], "new": [new],
               "head_files": ["src/add.ts"], "head_defs": {}, "head_modules": {},
               "path": None, "head_js": M.js_test_definitions({})}
        code, _v, block, _n = M.red_verdict(run, ctx)
    finally:
        _harness.remove_tree(root)
    basis = (block or {}).get("basis", "")
    check("pn1 a new Playwright spec whose HEAD run prints real Playwright "
          "no-tests-found output is read as red and proves once the spec "
          "passes on the work: exit=%r %r" % (code, basis[-220:]),
          code == M.E_PROVED and "adds numbers" in basis)
    check("pn2 playwright's no-tests-found sentence, under either reporter, is "
          "a green baseline when the spec is absent at HEAD: %r" % (got,),
          all(v is None for v in got.values()) and len(got) == 2)
    check("pn3 THE DENY TWIN for pn2: the sentence with no file left absent is "
          "a misnamed path, not a baseline (%r); a HEAD run counting a failure "
          "is not green (%r); and neither is a document that carries the "
          "sentence beside a counted failure (%r)"
          % (no_absent, broken, counted),
          no_absent is not None and broken is not None
          and "not green" in broken
          and counted is not None and "not green" in counted)


_VITEST_JSON_SPEC_NEW = "\n".join([
    "import { describe, it, expect } from 'vitest';",
    "describe('math', () => {",
    "  it('adds', () => {",
    "    expect(1 + 2).toBe(3);",
    "  });",
    "});", ""])


def _vitest_json(chain=("math", "adds"), file_rel="tests/add.test.ts",
                 failed=True):
    assertion = {"status": "failed" if failed else "passed",
                "ancestorTitles": list(chain[:-1]), "title": chain[-1],
                "failureMessages": (["AssertionError: expected 1 to be 2"]
                                    if failed else [])}
    return json.dumps({
        "numTotalTests": 1, "numFailedTests": 1 if failed else 0,
        "numPassedTests": 0 if failed else 1,
        "testResults": [{"name": file_rel, "assertionResults": [assertion]}]})


def _vitest_json_credit_cases(check):
    """`vitest --reporter=json`'s own schema (jest-compatible: `testResults` /
    `assertionResults`) read and credited the same way its line reporter is -
    `_runner_output.read_tally` carries no row for it at all, which is the
    "two vitest runs were unparsed" cause this widens."""
    new = "tests/add.test.ts"
    text = _vitest_json()
    run = {"cmd": ["npx", "vitest", "run", "--reporter=json"], "code": 1,
           "text": text, "problem": None,
           "head": {"code": 0, "text": _vitest_json(failed=False), "problem": None},
           "second": None,
           "fix": {"code": 0, "text": _vitest_json(failed=False), "problem": None}}
    root = _harness.fixture_root("stamp-vitest-json-credit-")
    try:
        os.makedirs(os.path.join(root, "tests"))
        _write(os.path.join(root, new), _VITEST_JSON_SPEC_NEW)
        ctx = {"root": root, "implementation": ["src/add.ts"], "tests": [new],
               "cases": [], "symbols": [], "dropped": [], "new": [new],
               "head_files": ["src/add.ts"], "head_defs": {}, "head_modules": {},
               "path": None, "head_js": M.js_test_definitions({})}
        code, _v, block, _n = M.red_verdict(run, ctx)
        line_run = dict(run, text=" FAIL  tests/add.test.ts > math > adds\n"
                                 "AssertionError: expected 1 to be 2\n"
                                 "Tests  1 failed | 0 passed (1)\n")
        code_line, _v, block_line, _n = M.red_verdict(line_run, ctx)
    finally:
        _harness.remove_tree(root)
    basis = (block or {}).get("basis", "")
    check("sv-json1 a vitest JSON reporter's failing assertion, new in a "
          "declared test file, is credited to the task and red proves it end "
          "to end: exit=%r %r" % (code, basis[-220:]),
          code == M.E_PROVED and "adds" in basis)
    basis_line = (block_line or {}).get("basis", "")
    check("sv-json2 THE ALLOW TWIN for sv-json1: the SAME failure read off "
          "vitest's line reporter instead of its JSON one proves too - both "
          "reporters of one runner credit the same declared test file: "
          "exit=%r %r" % (code_line, basis_line[-220:]),
          code_line == M.E_PROVED and "adds" in basis_line)


def _could_not_start_cases(check):
    """A run `red` could not even START - the executable named after `--` is
    not on PATH, the sandbox refused it - is `could-not-prove`, never `red`:
    there is no output to misread as one."""
    run = {"cmd": ["no-such-runner-binary-xyz"], "code": None, "text": "",
          "problem": "the command could not start: [Errno 2] No such file "
                     "or directory: 'no-such-runner-binary-xyz'",
          "second": None, "head": None, "fix": None}
    ctx = {"root": None, "implementation": [], "tests": ["tests/test_mine.py"],
          "cases": [], "symbols": [], "dropped": [], "new": [],
          "head_files": None, "head_defs": None, "head_modules": None,
          "path": None}
    code, verdict, block, note = M.red_verdict(run, ctx)
    check("scs1 a run that could not start is could-not-prove, never red: it "
          "carries no output a tally or a case could be read from: %r %r"
          % (code, (block or {}).get("status")),
          code == M.E_CANNOT_PROVE and block is not None
          and block.get("status") == M.RED_CANNOT and note is None
          and "could not start" in block["basis"])


# --- a house suite whose body aborts on the task's new name ---
# What `_harness.run` prints when the body raises: every case before it, the
# abort as one more FAIL line carrying `<Error>: <message>`, and the tally. The
# fixture prints it without the traceback the harness sends to stderr, so the
# only place the error is written is the FAIL line itself.
_ABORT = _runner_output.HOUSE_ESCAPES[1] + " - every case after this point did NOT run"


def _aborting_test(call):
    body = ["import os, sys", _PATH_LINE, "import mine",
            "print('PASS old1')",
            "try:",
            "    ok = %s == 2" % (call,),
            "    lines = ['%s new1' % ('PASS' if ok else 'FAIL')]",
            "    passed = 2 if ok else 1",
            "except Exception as exc:",
            "    lines = ['FAIL %s (%%s: %%s)' %% (type(exc).__name__, exc)]"
            % (_ABORT,),
            "    passed = 1",
            "print('\\n'.join(lines))",
            "print(%r %% ('ALL PASS' if passed == 2 else 'SELFTEST FAILED', "
            "passed, 2))" % (_TALLY,),
            "sys.exit(0 if passed == 2 else 1)"]
    return "\n".join(body) + "\n"


def _node_words_of(value):
    return M._node_words(value)


def _house_abort_cases(check):
    py = sys.executable
    fix = {"src/mine.py": "v = 2\n\n\ndef new_fn():\n    return 2\n"}
    root, man = _red_repo("stamp-abort-", _aborting_test("mine.new_fn()"),
                          extra=fix)
    code, got = _red(root, man, [py, "tests/test_mine.py"], "--derive-introduces")
    basis = (got.get("redFirst") or {}).get("basis", "")
    check("sh1 a house suite printing SELFTEST FAILED: N-1/N because its body "
          "aborted on an AttributeError naming the symbol the task introduces "
          "(derived from the diff) is a missing-symbol red, proved: exit=%r %r"
          % (code, basis[:300]),
          code == M.E_PROVED and "new_fn" in basis
          and "AttributeError" in basis)
    root_u, man_u = _red_repo("stamp-abort-other-",
                              _aborting_test("mine.unrelated_fn()"), extra=fix)
    code_u, got_u = _red(root_u, man_u, [py, "tests/test_mine.py"],
                         "--derive-introduces")
    check("sh2 THE DENY TWIN for sh1: the same abort naming a name the task "
          "does not introduce stays could-not-prove: exit=%r %r"
          % (code_u, (got_u.get("redFirst") or {}).get("basis", "")[:240]),
          code_u == M.E_CANNOT_PROVE
          and (got_u.get("redFirst") or {}).get("status") == "could-not-prove")
    root_t, man_t = _red_repo("stamp-abort-kw-",
                              _aborting_test("mine.scaled(scale=1)"))
    _write(os.path.join(root_t, "src", "mine.py"),
           "v = 1\n\n\ndef scaled():\n    return 1\n")
    _git(root_t, "add", "src/mine.py")
    _git(root_t, "commit", "-q", "-m", "scaled without the keyword")
    _write(os.path.join(root_t, "src", "mine.py"),
           "v = 2\n\n\ndef scaled(scale=1):\n    return 2 * scale\n")
    code_t, got_t = _red(root_t, man_t, [py, "tests/test_mine.py"],
                         "--introduces", "scale")
    check("sh3 ...and a TypeError naming the introduced name - a keyword the "
          "task adds, given by --introduces - aborts the same way and is the "
          "same red: exit=%r %r"
          % (code_t, (got_t.get("redFirst") or {}).get("basis", "")[:300]),
          code_t == M.E_PROVED
          and "TypeError" in (got_t.get("redFirst") or {}).get("basis", ""))


def _owner_module_cases(check):
    """An AttributeError names the module it was raised on, and the name is
    judged introduced from THAT module's own bindings: a sibling file of the
    task that happens to hold the same word as a local says nothing about it."""
    py = sys.executable
    root, man = _red_repo(
        "stamp-owner-", _aborting_test("mine.new_fn()"),
        extra={"src/other.py": "def helper():\n    new_fn = 1\n    return new_fn\n"},
        files=["src/mine.py", "src/other.py", "tests/test_mine.py"])
    _write(os.path.join(root, "src", "mine.py"), "v = 1\n")
    _git(root, "add", "src/other.py")
    _git(root, "commit", "-q", "-m", "a sibling holding new_fn as a local")
    _write(os.path.join(root, "src", "mine.py"),
           "v = 2\n\n\ndef new_fn():\n    return 2\n")
    code, got = _red(root, man, [py, "tests/test_mine.py"], "--introduces",
                     "new_fn")
    block = got.get("redFirst") or {}
    check("sh5 an AttributeError naming module X is judged introduced from X's "
          "module-level bindings, so a same-named local in a sibling file does "
          "not veto the proof (exit=%r %s)" % (code, block.get("basis", "")[:240]),
          code == M.E_PROVED and block.get("status") == "proved"
          and "AttributeError" in block.get("basis", ""))


def _crlf_abort_cases(check):
    line = ("FAIL %s (AttributeError: module 'mine' has no attribute 'new_fn')"
            % (_ABORT,))
    text = "PASS old1\n%s\nSELFTEST FAILED: 1/2 cases passed\n" % (line,)
    lf = M.missing_reports(text, "house")
    crlf = M.missing_reports(text.replace("\n", "\r\n"), "house")
    check("sh4 a house abort printed with CRLF line ends - what a Windows "
          "interpreter writes to a pipe - is read as the LF one is, to the "
          "same class and message: %r" % (crlf,),
          [(r["cls"], r["message"]) for r in crlf]
          == [(r["cls"], r["message"]) for r in lf] and len(lf) == 1)


# --- an inline suite: the test and the implementation in one file ---
_INLINE_HEAD = "\n".join([
    "import sys", "", "",
    "def value():", "    return 1", "", "",
    "def _cases(results):", "    results.append(('old1', value() >= 1))", "", "",
    "if __name__ == '__main__':",
    "    results = []",
    "    _cases(results)",
    "    for label, ok in results:",
    "        print('%s %s' % ('PASS' if ok else 'FAIL', label))",
    "    n = sum(1 for _l, ok in results if ok)",
    "    print(%r %% ('ALL PASS' if n == len(results) else 'SELFTEST FAILED', "
    "n, len(results)))" % (_TALLY,),
    "    sys.exit(0 if n == len(results) else 1)", ""])
# The fix and its case, each in its own hunk: `value` returns the new value, and
# `_cases` asserts it.
_INLINE_WT = _INLINE_HEAD.replace("    return 1", "    return 2").replace(
    "    results.append(('old1', value() >= 1))",
    "    results.append(('old1', value() >= 1))\n"
    "    results.append(('new1', value() == 2))")
# The same fix with its case written outside any test definition.
_INLINE_LOOSE = _INLINE_HEAD.replace("    return 1", "    return 2").replace(
    "    _cases(results)\n",
    "    _cases(results)\n    results.append(('new1', value() == 2))\n")


def _inline_repo(prefix, wt_text):
    root = _seeded_repo(prefix)
    os.makedirs(os.path.join(root, "tools"))
    _write(os.path.join(root, "tools", "inline.py"), _INLINE_HEAD)
    _git(root, "add", "tools/inline.py")
    _git(root, "commit", "-q", "-m", "inline")
    _write(os.path.join(root, "tools", "inline.py"), wt_text)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = ["tools/inline.py"]
    task["tests"] = {"mode": "tdd", "add": ["tools/inline.py: value is two"]}
    man = os.path.join(_harness.fixture_root(prefix + "man-"), "audit-plan.json")
    _write(man, json.dumps(manifest))
    return root, man


def _inline_suite_cases(check):
    py = sys.executable
    root, man = _inline_repo("stamp-inline-", _INLINE_WT)
    code, got = _red(root, man, [py, "tools/inline.py"])
    basis = (got.get("redFirst") or {}).get("basis", "")
    check("si1 an inline suite - its test file is its implementation file - is "
          "red-proved by laying HEAD plus only its added test hunks over the "
          "throwaway, and the basis says so: exit=%r %r note=%r"
          % (code, basis[:300], got.get("note")),
          code == M.E_PROVED and "inline" in basis and "new1" in basis)
    root_l, man_l = _inline_repo("stamp-inline-loose-", _INLINE_LOOSE)
    code_l, got_l = _red(root_l, man_l, [py, "tools/inline.py"])
    block_l = got_l.get("redFirst") or {}
    check("si2 ...and one whose added case lies in no test definition, so no "
          "test-only copy can be made, is could-not-prove with the inline "
          "reason - never the green 'fix the test' no-block answer: exit=%r %r"
          % (code_l, block_l or got_l.get("note")),
          code_l == M.E_CANNOT_PROVE and block_l.get("status") == "could-not-prove"
          and "inline" in block_l.get("basis", ""))
    root_p, man_p = _inline_repo("stamp-inline-pass-", _INLINE_WT.replace(
        "('new1', value() == 2)", "('new1', value() >= 1)"))
    code_p, got_p = _red(root_p, man_p, [py, "tools/inline.py"])
    block_p = got_p.get("redFirst") or {}
    check("si4 an inline suite whose test-only copy PASSES on HEAD's code is "
          "could-not-prove naming the split, not the green no-block answer - "
          "the split is read from definition names and may be misread: "
          "exit=%r %r" % (code_p, block_p or got_p.get("note")),
          code_p == M.E_CANNOT_PROVE and block_p.get("status") == "could-not-prove"
          and "misread split" in block_p.get("basis", ""))
    head_lines, wt_lines = _INLINE_HEAD.splitlines(True), _INLINE_WT.splitlines(True)
    text, held, applied, problem, pulled = M.inline_test_text(_INLINE_HEAD,
                                                              _INLINE_WT)
    check("si3 the test-only copy is HEAD with the test hunk applied and the "
          "implementation hunk held back: one of each, `value` still returns 1, "
          "the new case is present, and the fix - an edit of a body HEAD has - "
          "is never pulled in: %r"
          % ((held, applied, problem, pulled, text and text[:120]),),
          problem is None and held == 1 and applied == 1 and pulled == []
          and "    return 1\n" in text and "('new1', value() == 2)" in text
          and len(head_lines) + 1 == len(wt_lines))
    shapes = [("si5 an LF HEAD blob against a CRLF working file (autocrlf=true)",
               _INLINE_HEAD, _INLINE_WT.replace("\n", "\r\n")),
              ("si6 a CRLF HEAD blob against a CRLF working file (autocrlf=false)",
               _INLINE_HEAD.replace("\n", "\r\n"),
               _INLINE_WT.replace("\n", "\r\n")),
              ("si7 an LF HEAD blob against an LF working file", _INLINE_HEAD,
               _INLINE_WT)]
    for label, blob, wt in shapes:
        root_s = _harness.fixture_root("stamp-inline-ends-")
        _harness.git(None, "init", "-q", root_s, prefix=("git",))
        _git(root_s, "config", "core.autocrlf", "false")
        with open(os.path.join(root_s, "f.py"), "wb") as fh:
            fh.write(blob.encode("utf-8"))
        _git(root_s, "add", "f.py")
        _git(root_s, "commit", "-q", "-m", "f")
        with open(os.path.join(root_s, "f.py"), "wb") as fh:
            fh.write(wt.encode("utf-8"))
        head_s, now_s = M._head_text(root_s, "f.py"), M._wt_text(root_s, "f.py")
        text_s, held_s, applied_s, problem_s = M.inline_test_text(head_s, now_s)[:4]
        changed_s = M.changed_source(root_s, "f.py")[0]
        _git(root_s, "checkout", "--", "f.py")
        with open(os.path.join(root_s, "f.py"), "wb") as fh:
            fh.write(blob.encode("utf-8"))
        same_s = M.changed_source(root_s, "f.py")[0]
        check("%s splits into exactly the changed hunks - one test hunk applied, "
              "one held, the fix still at HEAD - and an unchanged copy is not "
              "reported changed: %r" % (label, (held_s, applied_s, problem_s,
                                                changed_s, same_s)),
              head_s == now_s.replace("    return 2", "    return 1").replace(
                  "    results.append(('new1', value() == 2))\n", "")
              and problem_s is None and held_s == 1 and applied_s == 1
              and "    return 1\n" in text_s and "\r" not in text_s
              and changed_s is True and same_s is False)
    ends_root = _harness.fixture_root("stamp-inline-write-")
    ends_dst = os.path.join(ends_root, "w.py")
    pairs = []
    for on_disk in (b"a = 1\r\nb = 2\r\n", b"a = 1\nb = 2\n"):
        with open(ends_dst, "wb") as fh:
            fh.write(on_disk)
        pairs.append(M._in_endings_of(ends_dst, "a = 9\nb = 2\n"))
    check("si8 a test-only copy is written in the line ends the file under it "
          "already uses, so the fixture on disk keeps its bytes: %r" % (pairs,),
          pairs == ["a = 9\r\nb = 2\r\n", "a = 9\nb = 2\n"])


# An inline suite with its regions held apart by padding definitions, so each
# edit below is its own hunk however much context a hunk carries: the imports at
# the top, a slot for a new helper, the fix in `value`, and the test in `_cases`.
def _pad(name):
    return ["def %s():" % name, "    return %r" % name, "", ""]


_CLOSURE_HEAD = "\n".join(
    ["import sys", "", ""] + _pad("pad_a") + _pad("pad_b")
    + ["# helpers", "", ""] + _pad("pad_c") + _pad("pad_d")
    + ["def value():", "    return 1", "", ""] + _pad("pad_e") + _pad("pad_f")
    + ["def _cases(results):", "    results.append(('old1', value() >= 1))", "", ""]
    + _INLINE_HEAD.split("\n")[_INLINE_HEAD.split("\n").index(
        "if __name__ == '__main__':"):])
_CLOSURE_FIX = _CLOSURE_HEAD.replace("    return 1", "    return 2")


def _closure_case(cond):
    """The fixture with the fix applied and a new case `new1` asserting `cond`."""
    return _CLOSURE_FIX.replace(
        "    results.append(('old1', value() >= 1))",
        "    results.append(('old1', value() >= 1))\n"
        "    results.append(('new1', %s))" % (cond,))


# The new case needs a new top-level import and a new helper, which calls a
# second new helper; a third nobody references sits in the same hunk, and must
# stay at HEAD.
_CLOSURE_WT = _closure_case("_doubled(value()) == 4 and json.dumps(1) == '1'").replace(
    "import sys\n", "import sys\nimport json\n").replace(
    "# helpers\n", "# helpers\ndef _add(a, b):\n    return a + b\n\n\n"
    "def _doubled(n):\n    return _add(n, n)\n\n\ndef _spare():\n    return 0\n")
# A new top-level statement rebinding a name HEAD already binds is the fix
# however it is spelled, so it is never pulled in.
_CLOSURE_REBIND = _closure_case("value() == 2").replace(
    "def pad_f():", "value = lambda: 2\n\n\ndef pad_f():")
# A name bound at run time, which no reading of the source can tie to a hunk.
_CLOSURE_GHOST = _closure_case("_ghost() == 2").replace(
    "# helpers\n", "# helpers\nglobals()['_ghost'] = lambda: value()\n")
# A new helper written in the same hunk as the fix: pulling it in would apply
# the fix too, so it is held, and the case using it cannot run.
_CLOSURE_TANGLED = _closure_case("_tripled(1) == 3 and value() == 2").replace(
    "    return 2\n", "    return 2\n\n\ndef _tripled(n):\n    return n * 3\n")
# The fix IS the new definition the case calls: pulling it in turns the split
# green, so it is held back again and the red is read off the missing name.
_CLOSURE_SUBJECT = _closure_case("slug() == 'a-b'").replace(
    "# helpers\n", "# helpers\ndef slug():\n    return 'a-b'\n")


def _inline_closure_cases(check):
    py = sys.executable
    root, man = _inline_repo("stamp-inline-closure-", _CLOSURE_WT)
    code, got = _red(root, man, [py, "tools/inline.py"])
    block = got.get("redFirst") or {}
    basis = block.get("basis", "")
    check("si9 an inline suite whose new case needs a new top-level import and a "
          "new helper is PROVED on the case's own assertion - the import and "
          "helper hunks pulled in beside the test hunk, the fix held at HEAD - "
          "and the basis names the hunks it pulled in and not the helper no "
          "applied hunk references: exit=%r %r note=%r"
          % (code, basis[:600], got.get("note")),
          code == M.E_PROVED and block.get("status") == "proved"
          and "new1" in basis and "NameError" not in basis
          and "pulled in" in basis and "import json" in basis
          and "_doubled" in basis and "_spare" not in basis)
    root_g, man_g = _inline_repo("stamp-inline-ghost-", _CLOSURE_GHOST)
    code_g, got_g = _red(root_g, man_g, [py, "tools/inline.py"])
    block_g = got_g.get("redFirst") or {}
    basis_g = block_g.get("basis", "")
    check("si10 ...and where the referenced name is bound by no definition a "
          "hunk carries, the closure cannot resolve it: could-not-prove, and the "
          "basis names the unresolved symbol off the NameError rather than "
          "saying no test was collected: exit=%r %r"
          % (code_g, basis_g[:600] or got_g.get("note")),
          code_g == M.E_CANNOT_PROVE and block_g.get("status") == "could-not-prove"
          and "_ghost" in basis_g and "unresolved" in basis_g
          and "no test was collected" not in basis_g)
    root_t, man_t = _inline_repo("stamp-inline-tangled-", _CLOSURE_TANGLED)
    code_t, got_t = _red(root_t, man_t, [py, "tools/inline.py"])
    block_t = got_t.get("redFirst") or {}
    basis_t = block_t.get("basis", "")
    check("si11 ...and a new helper defined in the hunk that also carries the "
          "fix is not pulled in - that would apply the fix and turn the split "
          "green - so the answer is could-not-prove naming that helper as "
          "unresolved, never a misread split: exit=%r %r"
          % (code_t, basis_t[:600] or got_t.get("note")),
          code_t == M.E_CANNOT_PROVE and block_t.get("status") == "could-not-prove"
          and "_tripled" in basis_t and "unresolved" in basis_t
          and "misread split" not in basis_t
          and "no test was collected" not in basis_t)
    root_s, man_s = _inline_repo("stamp-inline-subject-", _CLOSURE_SUBJECT)
    code_s, got_s = _red(root_s, man_s, [py, "tools/inline.py"],
                         "--introduces", "slug")
    block_s = got_s.get("redFirst") or {}
    basis_s = block_s.get("basis", "")
    check("si12 ...and when the definition pulled in is the fix itself - the run "
          "with it passes - it is held back again and the red is proved on the "
          "missing name under --introduces, as it was before any hunk was pulled "
          "in, never answered as a misread split: exit=%r %r"
          % (code_s, basis_s[:600] or got_s.get("note")),
          code_s == M.E_PROVED and block_s.get("status") == "proved"
          and "'slug'" in basis_s and "held back" in basis_s
          and "misread split" not in basis_s)
    text, held, applied, problem, pulled = M.inline_test_text(_CLOSURE_HEAD,
                                                              _CLOSURE_WT)
    plain = M.inline_test_text(_CLOSURE_HEAD, _CLOSURE_WT, pull=False)
    rebind = M.inline_test_text(_CLOSURE_HEAD, _CLOSURE_REBIND)
    check("si13 the copy pulls in exactly the import, the helper the case calls "
          "and the helper THAT one calls - one statement at a time, so the "
          "unreferenced helper in the same hunk stays out and the fix stays at "
          "HEAD - while the copy with nothing pulled in is the plain split, and "
          "a new statement rebinding a name HEAD binds is never pulled in: "
          "%r %r %r" % ((held, applied, problem, pulled), plain[1:5], rebind[1:5]),
          problem is None and applied == 1 and held == 2
          and [p.split(" (line ")[0] for p in pulled]
          == ["import json", "def _add(a, b):", "def _doubled(n):"]
          and text.count("import json\n") == 1 and text.count("def _add(") == 1
          and text.count("def _doubled(") == 1 and "def _spare(" not in text
          and text.count("    return 1\n") == 1 and "    return 2\n" not in text
          and plain[4] == [] and plain[1] == 3 and "import json" not in plain[0]
          and rebind[4] == [] and rebind[3] is None and rebind[1] == 2
          and "value = lambda" not in rebind[0])
    root_n, man_n = _red_repo("stamp-inline-nonline-",
                              _red_test("import mine", "mine_undefined == 2"))
    code_n, got_n = _red(root_n, man_n, [py, "tests/test_mine.py"])
    basis_n = (got_n.get("redFirst") or {}).get("basis", "")
    check("si14 ...and a NameError in a suite that is NOT inline keeps the "
          "collection reason - the unresolved-name wording is the inline split's "
          "alone: exit=%r %r" % (code_n, basis_n[:400]),
          code_n == M.E_CANNOT_PROVE and "no test was collected" in basis_n
          and "unresolved" not in basis_n and "mine_undefined" in basis_n)


# --- a staged suite: the legs run only the blocks holding the task's new cases ---
def _blocks_suite(blocks, helpers=()):
    """A staged house suite. `blocks` is `[(label, function, [(case, cond)],
    [helpers it calls])]`, `helpers` `[(function, [(case, cond)])]` - a function
    no STAGES row names. `--stage LABEL` runs the named blocks and a label the
    suite lacks is the one failing case the harness spells."""
    body = ["import os, sys", _PATH_LINE, "import mine", "results = []", "",
            "def check(label, cond, detail=''):", "    ok = bool(cond)",
            "    results.append(ok)",
            "    print('%s %s' % ('PASS' if ok else 'FAIL', label))", ""]
    for fn, cases in helpers:
        body += ["def %s(check):" % (fn,)] + [
            "    check(%r, %s)" % (c, cond) for c, cond in cases] + ["    pass", ""]
    for _label, fn, cases, called in blocks:
        body += ["def %s(check):" % (fn,)]
        body += ["    check(%r, %s)" % (c, cond) for c, cond in cases]
        body += ["    %s(check)" % (h,) for h in called]
        body += ["    pass", ""]
    body.append("STAGES = (%s)" % "".join("(%r, %r), " % (label, fn)
                                           for label, fn, _c, _h in blocks))
    body += ["argv = sys.argv[1:]",
             "only = [argv[i + 1] for i, a in enumerate(argv[:-1]) "
             "if a == '--stage']",
             "unknown = [o for o in only if o not in [l for l, _f in STAGES]]",
             "if unknown:", "    results.append(False)",
             "    print('FAIL %s: %%r' %% (unknown,))" % (_harness.UNKNOWN_STAGE,),
             "for label, fn in STAGES:",
             "    if not only or label in only:", "        globals()[fn](check)",
             "n = sum(results)",
             "print(%r %% ('ALL PASS' if n == len(results) else 'SELFTEST FAILED',"
             " n, len(results)))" % (_TALLY,),
             "sys.exit(0 if n == len(results) else 1)"]
    return "\n".join(body) + "\n"


def _head_blocks():
    """The three blocks HEAD holds, one passing case each."""
    return [("aa", "_a_cases", [("a1", "mine.v >= 1")], []),
            ("bb", "_b_cases", [("b1", "mine.v >= 1")], []),
            ("cc", "_c_cases", [("c1", "mine.v >= 1")], [])]


def _tally_of(block):
    """`(collected, failed)` of the house tally in one run's output tail."""
    tally = _runner_output.read_tally("\n".join(block or []))
    return (None, None) if tally is None else (tally["collected"], tally["failed"])


def _suites_repo(prefix, pairs, sweep=False):
    """`_red_repo` over several suites: `pairs` is `[(rel, head text, working-tree
    text)]`, the first `tests/test_mine.py`. Every suite is committed at HEAD
    with its head text and holds its working-tree text after; `sweep` commits the
    stand-in sweep beside them, for a case that runs the command whole."""
    root, man = _red_repo(prefix, pairs[0][2], head_test=pairs[0][1],
                          files=["src/mine.py"] + [rel for rel, _h, _w in pairs])
    paths = [rel for rel, _h, _w in pairs[1:]]
    for rel, head_text, _w in pairs[1:]:
        _write(os.path.join(root, *rel.split("/")), head_text)
    if sweep:
        os.makedirs(os.path.join(root, "tools"))
        _write(os.path.join(root, "tools", "sweep-selftests.py"), _FAKE_SWEEP)
        paths.append("tools/sweep-selftests.py")
    _git(root, "add", *paths)
    _git(root, "commit", "-q", "-m", "suites", "--", *paths)
    for rel, _h, wt_text in pairs[1:]:
        _write(os.path.join(root, *rel.split("/")), wt_text)
    return root, man


def _narrow_cases(check):
    """The red-first command over a staged suite: only the blocks holding the
    task's new cases run, in the baseline and the task leg alike, and the basis
    says whether it ran blocks or the whole command."""
    py = sys.executable
    sweep = [py, "tools/sweep-selftests.py", "tests/test_mine.py"]
    direct = [py, "tests/test_mine.py", "--selftest"]
    head = _blocks_suite(_head_blocks())
    wt_b = _head_blocks()
    wt_b[1] = ("bb", "_b_cases", [("b1", "mine.v >= 1"), ("b2", "mine.v == 2")], [])
    root, man = _red_repo("stamp-narrow-", _blocks_suite(wt_b), head_test=head)
    code, got = _red(root, man, sweep, "--fix-by-gate")
    block = got.get("redFirst") or {}
    argv = (got.get("run") or {}).get("argv")
    owes = got.get(M.FIX_LEG_OWES) or {}
    check("nb1 a sweep over a staged suite whose one new case sits in block `bb` "
          "runs only that block in the task leg: the leg's collected count is "
          "that block's alone and the red is proved: exit=%r argv=%r tail=%r %r"
          % (code, argv, _tally_of((got.get("run") or {}).get("outputTail")),
             block or got.get("note") or got),
          code == M.E_PROVED and block.get("status") == "proved"
          and argv == [py, "tests/test_mine.py", "--selftest", "--stage", "bb"]
          and _tally_of(got["run"]["outputTail"]) == (2, 1))
    check("nb2 ...the basis names the block, the suite and the new case, and "
          "follows with the deadline clause: %r" % (block.get("basis"),),
          "ran blocks bb of tests/test_mine.py, the blocks holding the task's "
          "new cases b2" in block.get("basis", "")
          and "; deadline: " in block.get("basis", "")
          and block["basis"].index("ran blocks") < block["basis"].index("; deadline: "))
    check("nb3 ...and what it owes the task gate is the narrowed leg's count, "
          "on the one suite as one file graded red: %r" % (owes,),
          owes.get("collected") == 2 and owes.get("files") == 1
          and owes.get("redFiles") == {"tests/test_mine.py": 2})
    wins = (got.get("baseline") or {})
    check("nb4 the same `--stage` command is what the baseline ran: HEAD's own "
          "run of it is block `bb` alone, green: %r"
          % ((got.get("run") or {}).get("head"),),
          _tally_of(((got.get("run") or {}).get("head") or {}).get("outputTail"))
          == (1, 0) and wins.get("newStages") == [])

    # The suite run directly, and the fix run it owes: narrowed as well.
    code_d, got_d = _red(root, man, direct)
    block_d = got_d.get("redFirst") or {}
    run_d = got_d.get("run") or {}
    check("nb5 the suite run with `--selftest` alone is narrowed the same way, "
          "and the fix run the proof makes passes the same blocks whole: "
          "exit=%r argv=%r fix=%r"
          % (code_d, run_d.get("argv"), (run_d.get("fix") or {}).get("outputTail")),
          code_d == M.E_PROVED and block_d.get("status") == "proved"
          and run_d.get("argv") == direct + ["--stage", "bb"]
          and _tally_of((run_d.get("fix") or {}).get("outputTail")) == (2, 0))

    # A case added in a helper two blocks call runs in each of them, so both
    # blocks run and the third does not; a helper no block calls is the twin.
    shared = _head_blocks()
    shared[0] = ("aa", "_a_cases", [("a1", "mine.v >= 1")], ["_shared"])
    shared[1] = ("bb", "_b_cases", [("b1", "mine.v >= 1")], ["_shared"])
    root_h, man_h = _red_repo(
        "stamp-narrow-helper-",
        _blocks_suite(shared, [("_shared", [("h1", "mine.v == 2")])]),
        head_test=_blocks_suite(shared, [("_shared", [])]))
    code_h, got_h = _red(root_h, man_h, direct)
    block_h = got_h.get("redFirst") or {}
    check("nb6 a new case in a helper two blocks call runs those two blocks and "
          "not the third, and the basis names them: exit=%r argv=%r %r"
          % (code_h, (got_h.get("run") or {}).get("argv"),
             block_h.get("basis") or got_h.get("note")),
          code_h == M.E_PROVED and (got_h.get("run") or {}).get("argv")
          == direct + ["--stage", "aa", "--stage", "bb"]
          and "ran blocks aa, bb of tests/test_mine.py" in block_h.get("basis", "")
          and "ran the whole command" not in block_h.get("basis", ""))
    unreached = _head_blocks()
    root_u, man_u = _red_repo(
        "stamp-narrow-unreached-",
        _blocks_suite(unreached, [("_shared", [("h1", "mine.v == 2")])]),
        head_test=_blocks_suite(unreached, [("_shared", [])]))
    code_u, got_u = _red(root_u, man_u, direct)
    block_u = got_u.get("redFirst") or {}
    check("nb6u THE TWIN: a new case in a helper no block calls runs the whole "
          "command, no block named (the clause is `nm19`'s): exit=%r argv=%r %r"
          % (code_u, (got_u.get("run") or {}).get("argv"),
             block_u.get("basis") or got_u.get("note")),
          (got_u.get("run") or {}).get("argv") == direct
          and "ran blocks" not in json.dumps(got_u))

    # A block the task adds: HEAD has no such label, which is not red there.
    wt_d = _head_blocks() + [("dd", "_d_cases", [("d1", "mine.v == 2")], [])]
    root_n, man_n = _red_repo("stamp-narrow-new-", _blocks_suite(wt_d),
                              head_test=head)
    code_n, got_n = _red(root_n, man_n, sweep)
    block_n = got_n.get("redFirst") or {}
    check("nb7 a task adding block `dd` runs that block alone, and HEAD's "
          "unknown-stage failure reads as not red there: exit=%r argv=%r %r"
          % (code_n, (got_n.get("run") or {}).get("argv"),
             block_n.get("basis") or got_n.get("note")),
          code_n == M.E_PROVED and block_n.get("status") == "proved"
          and (got_n.get("run") or {}).get("argv")
          == [py, "tests/test_mine.py", "--selftest", "--stage", "dd"]
          and "new at HEAD" in block_n.get("basis", "")
          and (got_n.get("baseline") or {}).get("newStages") == ["dd"])

    # Not a staged suite: the command is unchanged, the deadline clause the
    # existing one, and nothing is said about blocks.
    root_p, man_p = _red_repo("stamp-narrow-plain-",
                              _red_test("import mine", "mine.v == 2"))
    plain = [py, "tests/test_mine.py"]
    code_p, got_p = _red(root_p, man_p, plain)
    block_p = got_p.get("redFirst") or {}
    check("nb8 a command that is not a sweep or a staged suite runs as given, with "
          "no word about blocks and the default deadline's reason: exit=%r %r"
          % (code_p, block_p.get("basis") or got_p.get("note")),
          code_p == M.E_PROVED and (got_p.get("run") or {}).get("argv") == plain
          and "ran blocks" not in block_p.get("basis", "")
          and "ran the whole command" not in block_p.get("basis", "")
          and "; deadline: %ds, the default - the command is not a sweep naming "
              "suites" % (M.DEFAULT_TIMEOUT,) in block_p.get("basis", ""))

    # Several suites: the legs run each suite's blocks that hold a new case.
    other = _head_blocks()
    other[2] = ("cc", "_c_cases", [("c1", "mine.v >= 1"), ("c2", "mine.v == 2")], [])
    pairs = [("tests/test_mine.py", head, _blocks_suite(wt_b)),
             ("tests/test_other.py", head, _blocks_suite(other))]
    both = [py, "tools/sweep-selftests.py", "tests/test_mine.py",
            "tests/test_other.py"]
    root_t, man_t = _suites_repo("stamp-narrow-two-", pairs)
    code_t, got_t = _red(root_t, man_t, both)
    block_t, run_t = got_t.get("redFirst") or {}, got_t.get("run") or {}
    two_argv = [py, "tests/test_mine.py", "--selftest", "--stage", "bb",
                py, "tests/test_other.py", "--selftest", "--stage", "cc"]
    check("nb9 a sweep naming two staged suites with a new case in one block each "
          "runs only those two blocks, one suite after the other, and proves the "
          "red: the task leg reads both suites' cases, the one failing in each, "
          "HEAD's run is green over the same blocks and the fix run passes both "
          "whole: exit=%r argv=%r task=%r head=%r fix=%r %r"
          % (code_t, run_t.get("argv"), _tally_of(run_t.get("outputTail")),
             _tally_of((run_t.get("head") or {}).get("outputTail")),
             _tally_of((run_t.get("fix") or {}).get("outputTail")),
             block_t or got_t.get("note") or got_t),
          code_t == M.E_PROVED and block_t.get("status") == "proved"
          and run_t.get("argv") == two_argv
          and _tally_of(run_t.get("outputTail")) == (4, 2)
          and _tally_of((run_t.get("head") or {}).get("outputTail")) == (2, 0)
          and _tally_of((run_t.get("fix") or {}).get("outputTail")) == (4, 0))
    check("nb10 ...the basis names the blocks run in each suite and the legs ran "
          "no other block: %r" % (block_t.get("basis"),),
          "ran blocks bb of tests/test_mine.py, the blocks holding the task's new "
          "cases b2; ran blocks cc of tests/test_other.py, the blocks holding the "
          "task's new cases c2" in block_t.get("basis", "")
          and "; deadline: " in block_t.get("basis", ""))
    code_f, got_f = _red(root_t, man_t, both, "--fix-by-gate")
    owes_f = got_f.get(M.FIX_LEG_OWES) or {}
    check("nb11 a fix left to the gate owes each suite it graded red its own count, "
          "over the two files the proof ran: %r %r" % (code_f, owes_f),
          code_f == M.E_PROVED and owes_f.get("collected") == 4
          and owes_f.get("files") == 2
          and owes_f.get("redFiles") == {"tests/test_mine.py": 2,
                                         "tests/test_other.py": 2})

    # One suite's new case in a helper no block calls: the whole sweep runs.
    shared_h = _head_blocks()
    pairs_h = [("tests/test_mine.py", head, _blocks_suite(wt_b)),
               ("tests/test_other.py", _blocks_suite(shared_h, [("_shared", [])]),
                _blocks_suite(shared_h, [("_shared", [("h1", "mine.v == 2")])]))]
    root_w, man_w = _suites_repo("stamp-narrow-two-helper-", pairs_h, sweep=True)
    code_w, got_w = _red(root_w, man_w, both)
    block_w = got_w.get("redFirst") or {}
    check("nb12 two suites of which the second's new case sits in a helper no block "
          "calls run the whole sweep, and the basis names the second: exit=%r "
          "argv=%r %r" % (code_w, (got_w.get("run") or {}).get("argv"),
                          block_w.get("basis") or got_w.get("note")),
          code_w == M.E_PROVED and (got_w.get("run") or {}).get("argv") == both
          and "ran the whole command: case h1 sits in _shared, which no STAGES row "
              "reaches, so it could not be placed in a block (in "
              "tests/test_other.py)" in block_w.get("basis", "")
          and "ran blocks" not in block_w.get("basis", ""))

    # Three suites of which one holds the new cases: the others are not run.
    pairs_3 = [("tests/test_mine.py", head, _blocks_suite(wt_b)),
               ("tests/test_other.py", head, head),
               ("tests/test_third.py", head, head)]
    cmd_3 = both + ["tests/test_third.py"]
    root_3, man_3 = _suites_repo("stamp-narrow-three-", pairs_3)
    code_3, got_3 = _red(root_3, man_3, cmd_3)
    block_3, run_3 = got_3.get("redFirst") or {}, got_3.get("run") or {}
    check("nb13 a sweep naming three suites of which one holds new cases runs only "
          "that suite's block, and the basis names the two it did not run: exit=%r "
          "argv=%r %r" % (code_3, run_3.get("argv"),
                          block_3.get("basis") or got_3.get("note")),
          code_3 == M.E_PROVED and block_3.get("status") == "proved"
          and run_3.get("argv") == [py, "tests/test_mine.py", "--selftest",
                                    "--stage", "bb"]
          and "not run, holding no new case: tests/test_other.py, "
              "tests/test_third.py" in block_3.get("basis", ""))


def _narrow_unit_cases(check):
    """`narrow_command`'s decisions, read off texts alone."""
    py = "python3"
    direct = [py, "tests/a.py", "--selftest"]
    head = _blocks_suite(_head_blocks())
    grown = _head_blocks()
    grown[2] = ("cc", "_c_cases", [("c1", "mine.v >= 1"), ("c2", "True")], [])
    wt = _blocks_suite(grown)
    got = M.narrow_command(direct, {"tests/a.py": head}, {"tests/a.py": wt})
    check("nm1 one new case in `cc` narrows to `cc`: %r" % (got,),
          got["narrowed"] and got["cmd"] == direct + ["--stage", "cc"]
          and got["blocks"] == ["cc"])
    both = {"tests/a.py": wt, "tests/b.py": wt}
    got = M.narrow_command(direct, {"tests/a.py": head, "tests/b.py": head}, both)
    check("nm2 new cases in a second declared staged suite the command does not "
          "name are run by that suite's own blocks after the command's, and the "
          "clause names it as added and says why: %r" % (got,),
          got["narrowed"] and [r["suite"] for r in got["runs"]]
          == ["tests/a.py", "tests/b.py"]
          and got["blocks"] == ["cc", "cc"]
          and M.suite_argvs(got["cmd"]) == [direct + ["--stage", "cc"],
                                            [py, "tests/b.py", "--selftest",
                                             "--stage", "cc"]]
          and "ran blocks cc of tests/b.py, the blocks holding the task's new "
              "cases c2, added because it holds new cases the command did not "
              "name" in got["clause"]
          and "tests/a.py, the blocks holding the task's new cases c2, added"
              not in got["clause"])
    # The same new case in a suite the task does not declare is not in
    # `wt_texts`, so there is nothing to add and nothing else to narrow by.
    got = M.narrow_command(direct, {"tests/a.py": head, "tests/b.py": head},
                           {"tests/a.py": head})
    check("nm17 a new case only in a suite the task does not declare runs the "
          "whole command with the clause it always had: %r" % (got,),
          not got["narrowed"] and got["cmd"] == direct
          and "the task's test files add no check(...) case to read"
          in got["clause"])
    got = M.narrow_command(direct, {"tests/b.py": head}, {"tests/b.py": wt})
    check("nm18 a new case in a declared suite while the command's own suite is "
          "not declared runs the whole command and says so: %r" % (got,),
          not got["narrowed"] and "not one of the task's declared test files"
          in got["clause"])
    shared_x = _head_blocks()
    got = M.narrow_command(
        direct, {"tests/a.py": head,
                 "tests/x.py": _blocks_suite(shared_x, [("_shared", [])])},
        {"tests/a.py": wt, "tests/x.py": _blocks_suite(
            shared_x, [("_shared", [("h1", "True")])])})
    check("nm19 a declared suite the command does not name whose new case sits "
          "in a helper no block calls runs the whole command, and the clause "
          "names that suite and the problem: %r" % (got,),
          not got["narrowed"] and got["cmd"] == direct
          and "case h1 sits in _shared, which no STAGES row reaches"
          in got["clause"]
          and "(in tests/x.py)" in got["clause"])
    reached_x = _head_blocks()
    reached_x[0] = ("aa", "_a_cases", [("a1", "mine.v >= 1")], ["_shared"])
    got = M.narrow_command(
        direct, {"tests/a.py": head,
                 "tests/x.py": _blocks_suite(reached_x, [("_shared", [])])},
        {"tests/a.py": wt, "tests/x.py": _blocks_suite(
            reached_x, [("_shared", [("h1", "True")])])})
    check("nm19r THE TWIN: the same new case in a helper one block calls is "
          "placed in that block, and the declared suite runs it alone: %r"
          % (got,),
          got["narrowed"] and [r["blocks"] for r in got["runs"]]
          == [["cc"], ["aa"]] and "ran blocks aa of tests/x.py" in got["clause"])
    got = M.narrow_command(direct, {"tests/a.py": head}, {"tests/a.py": head})
    check("nm3 no new case runs the whole command and says none was read: %r" % (got,),
          not got["narrowed"] and "add no check(...) case" in got["clause"])
    got = M.narrow_command(direct, None, {"tests/a.py": wt})
    check("nm4 HEAD's text unread runs the whole command: %r" % (got,),
          not got["narrowed"] and "could not be read" in got["clause"])
    flagged = [py, "tools/sweep-selftests.py", "--jobs", "1", "tests/a.py"]
    got = M.narrow_command(flagged, {"tests/a.py": head}, {"tests/a.py": wt})
    two = [py, "tools/sweep-selftests.py", "tests/a.py", "tests/b.py"]
    got2 = M.narrow_command(two, {"tests/a.py": head}, {"tests/a.py": wt})
    check("nm5 a sweep carrying an option runs whole, and one naming a second "
          "suite that holds no new case runs the first's blocks and says the "
          "second was not run: %r %r" % (got["clause"], got2["clause"]),
          not got["narrowed"] and "options" in got["clause"]
          and got2["narrowed"] and got2["cmd"] == direct + ["--stage", "cc"]
          and "not run, holding no new case: tests/b.py" in got2["clause"])
    got = M.narrow_command([py, "tests/a.py", "--selftest", "--stage", "aa"],
                           {"tests/a.py": head}, {"tests/a.py": wt})
    check("nm6 a command that already names a stage is not narrowed again and "
          "says nothing: %r" % (got,),
          not got["narrowed"] and got["clause"] == "")
    twice = _head_blocks()
    twice[0] = ("aa", "_a_cases", [("a1", "mine.v >= 1")], [])
    twice.append(("dd", "_c_cases", [], []))
    got = M.narrow_command(direct, {"tests/a.py": head},
                           {"tests/a.py": _blocks_suite(twice[:2] + [
                               ("cc", "_c_cases", [("c1", "mine.v >= 1"),
                                                   ("c2", "True")], [])]
                               ).replace("STAGES = (", "STAGES = (('dd', '_c_cases'), ")})
    check("nm7 a function two STAGES rows name puts every one of its blocks in the "
          "run, in table order: %r" % (got,),
          got["narrowed"] and got["blocks"] == ["dd", "cc"])
    # Several suites: each one holding new cases runs its own blocks.
    grown_b = _head_blocks()
    grown_b[0] = ("aa", "_a_cases", [("a1", "mine.v >= 1"), ("a2", "True")], [])
    wt_b = _blocks_suite(grown_b)
    heads = {"tests/a.py": head, "tests/b.py": head}
    sweep_ab = [py, "tools/sweep-selftests.py", "tests/a.py", "tests/b.py"]
    got = M.narrow_command(sweep_ab, heads, {"tests/a.py": wt, "tests/b.py": wt_b})
    check("nm10 new cases in two staged suites narrow each to its own blocks, in "
          "the order the sweep names them, and the legs' command is the two "
          "argvs one after the other: %r" % (got,),
          got["narrowed"] and [r["suite"] for r in got["runs"]]
          == ["tests/a.py", "tests/b.py"]
          and M.suite_argvs(got["cmd"]) == [direct + ["--stage", "cc"],
                                            [py, "tests/b.py", "--selftest",
                                             "--stage", "aa"]]
          and "ran blocks cc of tests/a.py" in got["clause"]
          and "; ran blocks aa of tests/b.py" in got["clause"]
          and "not run" not in got["clause"])
    three = sweep_ab + ["tests/c.py"]
    got = M.narrow_command(three, dict(heads, **{"tests/c.py": head}),
                           {"tests/a.py": wt, "tests/b.py": head, "tests/c.py": head})
    check("nm11 three suites of which one holds new cases run that suite's blocks "
          "alone, and the basis names the two it did not run: %r" % (got,),
          got["narrowed"] and M.suite_argvs(got["cmd"]) == [direct + ["--stage", "cc"]]
          and "not run, holding no new case: tests/b.py, tests/c.py" in got["clause"])
    shared = _head_blocks()
    got = M.narrow_command(
        sweep_ab, {"tests/a.py": head, "tests/b.py": _blocks_suite(shared, [("_shared", [])])},
        {"tests/a.py": wt, "tests/b.py": _blocks_suite(
            shared, [("_shared", [("h1", "True")])])})
    check("nm12 a new case in a helper no block calls, in the second of two "
          "suites, runs the whole command and the basis names that suite: %r"
          % (got,),
          not got["narrowed"] and got["cmd"] == sweep_ab
          and "case h1 sits in _shared" in got["clause"]
          and "(in tests/b.py)" in got["clause"])
    got = M.narrow_command(sweep_ab, heads, {
        "tests/a.py": wt, "tests/b.py": "def _x(check):\n    check('n1', True)\n"})
    check("nm13 a suite with new cases and no STAGES table forces the whole "
          "command and is named: %r" % (got,),
          not got["narrowed"] and "tests/b.py holds no STAGES table" in got["clause"])

    # The merged run of several suites reads as one house run.
    red_out = "FAIL x1\nSELFTEST FAILED: 1/2 cases passed\n"
    green_out = "PASS y1\nALL PASS: 3/3 cases passed\n"
    runs = [(direct, "tests/a.py", 1, red_out), (direct, "tests/b.py", 0, green_out)]
    code, merged = M.merge_suite_runs(runs)
    tally = _runner_output.read_tally(merged)
    split = M.split_suite_runs(merged)
    check("nm14 a red suite before a green one keeps the merged run red: the exit "
          "is the red one's, the tally is the sum over both, and each suite's own "
          "output is read back out of it: %r %r" % (code, merged),
          code == 1 and tally["collected"] == 5 and tally["failed"] == 1
          and split == {"tests/a.py": red_out, "tests/b.py": green_out})
    code, merged = M.merge_suite_runs(
        [(direct, "tests/a.py", 0, green_out), (direct, "tests/b.py", 0, green_out)])
    tally = _runner_output.read_tally(merged)
    check("nm15 two green suites merge to exit 0 and a tally with nothing failed: %r"
          % (merged,), code == 0 and tally["collected"] == 6 and tally["failed"] == 0)
    code, merged = M.merge_suite_runs(
        [(direct, "tests/a.py", 0, green_out), (direct, "tests/b.py", 2, "boom\n")])
    check("nm16 a suite that printed no tally leaves the merge without a combined "
          "one, so its crash is not read as a pass: %r" % (merged,),
          code == 2 and merged.count("cases passed") == 1)

    dyn = "def _x_cases(check):\n    check('a %s' % 1, True)\n    check(name, True)\n"
    seen = M.check_calls(dyn)
    check("nm8 a `%%`-formatted label reads by its leftmost literal and a label "
          "built at run time is counted under no literal: %r" % (seen,),
          seen == {("_x_cases", "a %s"): 1, ("_x_cases", None): 1}
          and M.new_check_calls(dyn, dyn) == []
          and M.new_check_calls(None, dyn) == [("_x_cases", None), ("_x_cases", "a %s")]
          and M.new_check_calls("def (", dyn) is None)
    check("nm9 a STAGES table with a row that is not two string literals is no "
          "table: %r" % (M.stage_rows("STAGES = (('a', f),)\n"),),
          M.stage_rows("STAGES = (('a', f),)\n") is None
          and M.stage_rows("STAGES = (('a', 'f'), ('b', 'g'))\n")
          == [("a", "f"), ("b", "g")])


# --- a stage the task's own test files add: new at HEAD, not red there ---
def _staged_test(stages):
    """A staged house suite. `stages` is `[(label, [(case, cond)])]`; `--stage
    LABEL` runs the named blocks, and a label the suite does not hold is ONE
    failing case spelled as the harness spells its unknown-stage check."""
    body = ["import os, sys", _PATH_LINE, "import mine", "argv = sys.argv[1:]",
            "only = [argv[i + 1] for i, a in enumerate(argv[:-1]) "
            "if a == '--stage']",
            "results = []"]
    for label, cases in stages:
        body.append("if not only or %r in only:" % (label,))
        for case, cond in cases:
            body += ["    ok = bool(%s)" % (cond,), "    results.append(ok)",
                     "    print('%%s %s' %% ('PASS' if ok else 'FAIL'))" % (case,)]
    body += ["unknown = [o for o in only if o not in %r]"
             % ([label for label, _c in stages],),
             "if unknown:",
             "    results.append(False)",
             "    print('FAIL %s: %%r' %% (unknown,))" % (_harness.UNKNOWN_STAGE,),
             "n = sum(results)",
             "print(%r %% ('ALL PASS' if n == len(results) else 'SELFTEST FAILED',"
             " n, len(results)))" % (_TALLY,),
             "sys.exit(0 if n == len(results) else 1)"]
    return "\n".join(body) + "\n"


def _new_stage_cases(check):
    """A task whose new cases sit in a NEW stage, named by `--stage` after the
    `--`: at HEAD that label does not exist, so HEAD's run fails on the
    unknown-stage check alone - which is the stage being new, read exactly
    as a brand-new test file is, and only when nothing else at HEAD failed
    and the task's own test files are what introduce the label."""
    py = sys.executable
    old = ("aa", [("old1", "mine.v >= 1")])
    root, man = _red_repo("stamp-newstage-", _staged_test(
        [old, ("zz", [("new1", "mine.v == 2")])]), head_test=_staged_test([old]))
    code, got = _judged(root, man, [py, "tests/test_mine.py", "--stage", "zz"], "ns1")
    block = got.get("redFirst") or {}
    check("ns1 a task adding stage `zz`, its one case red on HEAD's code and "
          "green on the fix, PROVES - HEAD's run failing only the unknown-stage "
          "check for `zz` is the stage being new, and the basis says so: "
          "exit=%r %r" % (code, block or got.get("note") or got),
          code == M.E_PROVED and block.get("status") == "proved"
          and "new1" in block.get("basis", "")
          and "`zz`" in block.get("basis", "")
          and "new at HEAD" in block.get("basis", ""))

    red_zz = ("zz", [("old2", "mine.v == 2")])
    root_r, man_r = _red_repo("stamp-newstage-red-", _staged_test(
        [old, ("zz", [("old2", "mine.v == 2"), ("new1", "mine.v == 2")])]),
        head_test=_staged_test([old, red_zz]))
    code_r, got_r = _judged(root_r, man_r, [py, "tests/test_mine.py", "--stage", "zz"],
                            "ns2")
    block_r = got_r.get("redFirst") or {}
    check("ns2 the same command where HEAD ALREADY holds a red `zz` still grades "
          "already-red - the label exists at HEAD, so its red is HEAD's: "
          "exit=%r %r" % (code_r, block_r or got_r),
          code_r == M.E_CANNOT_PROVE and block_r.get("status") == "could-not-prove"
          and M.NARROW in block_r.get("basis", ""))

    root_m, man_m = _red_repo("stamp-newstage-mixed-", _staged_test(
        [("aa", [("old1", "mine.v == 2")]), ("zz", [("new1", "mine.v == 2")])]),
        head_test=_staged_test([("aa", [("old1", "mine.v == 2")])]))
    code_m, got_m = _judged(root_m, man_m, [py, "tests/test_mine.py", "--stage", "zz",
                                            "--stage", "aa"], "ns3")
    block_m = got_m.get("redFirst") or {}
    check("ns3 a new `zz` beside a stage HEAD runs RED is still already-red: "
          "the unknown-stage check is not the ONLY thing HEAD's run failed: "
          "exit=%r %r" % (code_m, block_m or got_m),
          code_m == M.E_CANNOT_PROVE and block_m.get("status") == "could-not-prove"
          and M.NARROW in block_m.get("basis", ""))

    code_t, got_t = _judged(root, man, [py, "tests/test_mine.py", "--stage", "qq"],
                            "ns4")
    block_t = got_t.get("redFirst") or {}
    check("ns4 a label the task's test files do not introduce - a typo, unknown "
          "in the working tree too - is not read as a new stage: exit=%r %r"
          % (code_t, block_t or got_t),
          code_t == M.E_CANNOT_PROVE and block_t.get("status") == "could-not-prove"
          and M.NARROW in block_t.get("basis", ""))

    # A sibling declared test file that already holds the label as a plain string
    # at HEAD must not make the other file's new stage read as old.
    root_s, man_s = _red_repo("stamp-newstage-sibling-", _staged_test(
        [old, ("zz", [("new1", "mine.v == 2")])]), head_test=_staged_test([old]))
    _write(os.path.join(root_s, "tests", "test_other.py"), "NAMES = ['zz']\n")
    _git(root_s, "add", "tests/test_other.py")
    _git(root_s, "commit", "-q", "-m", "sibling")
    with open(man_s, encoding="utf-8") as fh:
        manifest_s = json.loads(fh.read())
    task_s = manifest_s["phases"][0]["tasks"][0]
    task_s["files"] = task_s["files"] + ["tests/test_other.py"]
    task_s["tests"]["add"] = ["tests/test_mine.py: v is two",
                              "tests/test_other.py: names"]
    _write(man_s, json.dumps(manifest_s))
    code_s, got_s = _judged(root_s, man_s, [py, "tests/test_mine.py", "--stage", "zz"],
                            "ns5")
    block_s = got_s.get("redFirst") or {}
    check("ns5 a stage new in one test file is recognised as new even when another "
          "declared test file carries the same name as a string literal, and the "
          "proof is judged from the task's own run: exit=%r %r"
          % (code_s, block_s or got_s.get("note") or got_s),
          code_s == M.E_PROVED and block_s.get("status") == "proved"
          and "new1" in block_s.get("basis", "")
          and "new at HEAD" in block_s.get("basis", "")
          and got_s.get("baseline", {}).get("newStages") == ["zz"])


def _new_stage_unit_cases(check):
    """How the unknown-stage check is read, and which labels count as new."""
    said = _harness.unknown_stage_label(["zz", "yy"])
    check("nu1 the harness's unknown-stage label parses back to the labels it "
          "names; a label with a detail appended, or any other label, is not "
          "one: %r" % (said,),
          M.unknown_stage_labels(said) == ["zz", "yy"]
          and M.unknown_stage_labels(said + " (why)") is None
          and M.unknown_stage_labels("new1 v is two") is None
          and M.unknown_stage_labels(_harness.UNKNOWN_STAGE + ": []") is None)
    done = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--selftest", "--stage",
         "no-such-zz"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        universal_newlines=True, encoding="utf-8",
        timeout=_harness.stage_timeout())
    failing = _runner_output.failing_cases(done.stdout, "house")
    check("nu2 THIS suite's own unknown-stage check is the one the helper reads: "
          "run with a label it lacks, its one failing case parses to that label: "
          "%r" % ([f["label"] for f in failing],),
          done.returncode == 1 and len(failing) == 1
          and M.unknown_stage_labels(failing[0]["label"]) == ["no-such-zz"])
    head = {"tests/t.py": "STAGES = (('aa', '_a'),)\n# zz in a comment\n"}
    wt = {"tests/t.py": "STAGES = (('aa', '_a'), ('zz', '_z'))\n"}
    cmd = ["python3", "tests/t.py", "--selftest", "--stage", "zz", "--stage", "aa",
           "--stage", "qq"]
    check("nu3 a label is new when a declared test file's working-tree copy holds "
          "it as a string and none of HEAD's copies does - a comment is not a "
          "stage, a label at HEAD is not new, an unreadable HEAD makes none new: "
          "%r" % (M.new_stages(cmd, head, wt),),
          M.new_stages(cmd, head, wt) == ["zz"]
          and M.new_stages(cmd, None, wt) == []
          and M.new_stages(cmd, {"tests/t.py": "def ("}, wt) == []
          and M.new_stages(cmd, wt, wt) == [])
    head2 = {"tests/t.py": "STAGES = (('aa', '_a'),)\n",
             "tests/u.py": "NAMES = ['zz']\n"}
    wt2 = {"tests/t.py": "STAGES = (('aa', '_a'), ('zz', '_z'))\n",
           "tests/u.py": "NAMES = ['zz']\n"}
    wt3 = {"tests/t.py": "STAGES = (('aa', '_a'),)\n",
           "tests/u.py": "NAMES = ['zz']\n"}
    check("nu4 a stage new in one test file is recognised as new even when another "
          "declared test file carries the same name as a string literal, and the "
          "proof is judged from the task's own run - read per file: %r"
          % (M.new_stages(cmd, head2, wt2),),
          M.new_stages(cmd, head2, wt2) == ["zz"]
          and M.new_stages(cmd, head2, wt3) == []
          and M.new_stages(cmd, {"tests/u.py": "NAMES = ['zz']\n"}, wt2)
          == ["aa", "zz"])


# --- a leg whose exact inputs did not change is replayed, not rerun -----------
def _leg_store_cases(check):
    """The store's own rules, with a stand-in for the run: replayed on equal
    inputs, rerun on any change, never written from a run whose inputs moved
    under it or whose run did not finish, newest N kept, a bad entry a miss."""
    store = _harness.fixture_root("stamp-legs-store-")
    calls = []

    def run_one():
        calls.append(1)
        return ({"code": 1, "text": "out\n", "problem": None, "seconds": 3.5},
                ["tests/x.py"])

    base = {"head": "a" * 40, "leg": "baseline", "argv": ["t"]}
    rec1, copied1 = M.reuse_or_run(store, lambda: dict(base), run_one)
    rec2, copied2 = M.reuse_or_run(store, lambda: dict(base), run_one)
    reused = rec2.get("reused") or {}
    check("lr1 the same inputs twice make ONE run: the second call replays the "
          "first's code, text and copied files, says it was reused under the "
          "key the inputs hash to and when it was recorded, and costs no "
          "seconds, while the first carries no `reused` word: %r %r"
          % (rec1, rec2),
          len(calls) == 1 and "reused" not in rec1
          and (rec2["code"], rec2["text"], rec2["problem"]) == (1, "out\n", None)
          and copied1 == copied2 == ["tests/x.py"]
          and rec2["seconds"] == 0.0 and reused.get("seconds") == 3.5
          and reused.get("key") == M.leg_key(base)
          and isinstance(reused.get("recordedAt"), str) and reused["recordedAt"])

    # THE OTHER DIRECTION: every changed field is a miss. One variant per field,
    # each in a store of its own so a hit on an earlier variant cannot answer.
    stale = []
    for field, other in (("head", "b" * 40), ("leg", "task"), ("argv", ["u"]),
                         ("extra", 1)):
        calls[:] = []
        shared = _harness.fixture_root("stamp-legs-var-")
        M.reuse_or_run(shared, lambda: dict(base), run_one)
        M.reuse_or_run(shared, lambda: dict(base, **{field: other}), run_one)
        if len(calls) != 2:
            stale.append(field)
    check("lr2 a changed input reruns the leg, whichever field moved: %r"
          % (stale,), not stale)

    # An input that moves WHILE the leg runs: the key read after differs from the
    # one before, so the result belongs to neither and is not kept.
    moved = _harness.fixture_root("stamp-legs-moved-")
    reads = iter([{"head": "c" * 40}, {"head": "d" * 40}])
    calls[:] = []
    M.reuse_or_run(moved, lambda: next(reads), run_one)
    first_inputs = {"head": "c" * 40}
    M.reuse_or_run(moved, lambda: dict(first_inputs), run_one)
    check("lr3 a leg whose inputs moved while it ran is NOT written: the next "
          "call with the first inputs runs again (calls=%r), and its own result "
          "is kept after that: %r" % (len(calls), os.listdir(moved)),
          len(calls) == 2 and len(os.listdir(moved)) == 1)

    # A run that did not finish is not a result of its inputs.
    timed = _harness.fixture_root("stamp-legs-timed-")
    calls[:] = []

    def run_timed():
        calls.append(1)
        return ({"code": None, "text": "", "problem": "the run timed out: no "
                 "time was left of the deadline", "seconds": 0.0}, [])

    M.reuse_or_run(timed, lambda: dict(base), run_timed, allowed=lambda: 9.0)
    M.reuse_or_run(timed, lambda: dict(base), run_timed, allowed=lambda: 9.0)
    check("lr4 a leg whose deadline was spent before it ran is not kept and so "
          "not replayed: calls=%r files=%r" % (len(calls), os.listdir(timed)),
          len(calls) == 2 and os.listdir(timed) == [])

    # A RUN KILLED AT ITS TIMEOUT is kept as one, and once it timed out twice
    # the same inputs with no more time are answered with it rather than run
    # again; more time runs it, and so do other inputs.
    killed = _harness.fixture_root("stamp-legs-killed-")
    calls[:] = []

    def run_killed():
        calls.append(1)
        return ({"code": None, "text": "", "problem": "the run timed out after "
                 "480 s and its process group was torn down", "seconds": 480.0},
                [])

    def ask(store, seconds, inputs=None, **kw):
        return M.reuse_or_run(store, lambda: dict(inputs or base), run_killed,
                              allowed=lambda: seconds, **kw)[0]

    first = ask(killed, 480.0)
    second = ask(killed, 470.0)
    again = ask(killed, 470.0)
    other = ask(killed, 470.0, inputs=dict(base, argv=["u"]))
    more = ask(killed, 900.0)
    check("lr4t a leg killed at its timeout is measured once more before it is "
          "trusted, then not run again over the same inputs with no more time "
          "- the answer says it timed out twice on these same inputs - while "
          "other inputs, or more time, run it: calls=%r %r"
          % (len(calls), again.get("problem")),
          len(calls) == 4 and first.get("code") is None
          and "timedOut" not in second
          and again.get("code") is None and "timedOut" in again
          and "timed out 2 times on these same inputs" in str(again.get("problem"))
          and "timedOut" not in other and "timedOut" not in more)

    # ONE TIMEOUT UNDER LOAD IS NOT TRUSTED: a run the machine starved times
    # out once and the next ask, given the same seconds, finishes - and that
    # finished run is what is kept, never the timeout.
    starved = _harness.fixture_root("stamp-legs-starved-")
    calls[:] = []
    ask(starved, 480.0)
    recovered = M.reuse_or_run(starved, lambda: dict(base), run_one,
                               allowed=lambda: 480.0)[0]
    after = M.reuse_or_run(starved, lambda: dict(base), run_one,
                           allowed=lambda: 480.0)[0]
    check("lr4c a timeout seen once is measured again with the same seconds: "
          "the run that finishes is the answer and the one kept, and the "
          "timeout never answers: calls=%r %r %r" % (len(calls), recovered,
                                                     after),
          len(calls) == 2 and "timedOut" not in recovered
          and recovered.get("code") == 1 and "reused" in after)

    # THE SECONDS A TIMEOUT KEEPS ARE READ AFTER THE BUILD: `ready` stands for
    # the throwaway's build, which here takes 300 of a 480-second deadline, so
    # the run had 180 s; a later ask with 470 s from its start runs again.
    built = _harness.fixture_root("stamp-legs-built-")
    calls[:] = []
    clock = {"left": 480.0}

    def build():
        clock["left"] -= 300.0
    for _round in range(2):
        clock["left"] = 480.0
        M.reuse_or_run(built, lambda: dict(base), run_killed, ready=build,
                       allowed=lambda: clock["left"])
    kept = M._timeout_entry(built, M.leg_key(base))
    clock["left"] = 470.0
    late = M.reuse_or_run(built, lambda: dict(base), run_killed,
                          allowed=lambda: clock["left"])[0]
    check("lr4b a timeout keeps the seconds its run had after the build - "
          "not the deadline before it - so an ask whose run would have more "
          "runs again: kept=%r calls=%r" % (kept, len(calls)),
          kept is not None and kept[0] == 180.0 and kept[1] == 2
          and len(calls) == 3 and "timedOut" not in late)

    fixed = _harness.fixture_root("stamp-legs-fixed-")
    calls[:] = []
    for _round in range(3):
        M.reuse_or_run(M.leg_store_for(fixed, "fix"), lambda: dict(base),
                       run_killed, allowed=lambda: 480.0)
    M.reuse_or_run(M.leg_store_for(fixed, "fix"), lambda: dict(base, leg="f2"),
                   run_one)
    M.reuse_or_run(M.leg_store_for(fixed, "fix"), lambda: dict(base, leg="f2"),
                   run_one)
    check("lr4u a leg whose result is never replayed keeps nothing - neither "
          "its timeout nor its pass - and every ask runs it; another leg keeps "
          "its store: calls=%r files=%r" % (len(calls), os.listdir(fixed)),
          len(calls) == 5 and os.listdir(fixed) == []
          and M.leg_store_for(fixed, "task") == fixed)

    # Newest N: the oldest entry goes, the newest stays.
    ring = _harness.fixture_root("stamp-legs-ring-")
    total = M.LEG_STORE_KEEP + 3
    for i in range(total):
        M.reuse_or_run(ring, lambda i=i: {"n": i}, run_one)
        path = os.path.join(ring, M.leg_key({"n": i}) + ".json")
        os.utime(path, (1000000 + i, 1000000 + i))
    calls[:] = []
    M.reuse_or_run(ring, lambda: {"n": total - 1}, run_one)
    newest_kept = not calls
    M.reuse_or_run(ring, lambda: {"n": 0}, run_one)
    check("lr5 the store keeps the newest %d legs: %d files after %d writes, the "
          "newest replays and the oldest reruns: %r"
          % (M.LEG_STORE_KEEP, len(os.listdir(ring)), total, len(calls)),
          newest_kept and len(calls) == 1
          and len(os.listdir(ring)) == M.LEG_STORE_KEEP)

    # No store: every call runs, nothing raises.
    calls[:] = []
    M.reuse_or_run(None, lambda: dict(base), run_one)
    M.reuse_or_run(None, lambda: dict(base), run_one)
    gone = os.path.join(store, "not-here")
    M.reuse_or_run(gone, lambda: dict(base), run_one)
    check("lr6 with no store - none given, or one that is not a directory - "
          "every call runs: calls=%r" % (len(calls),), len(calls) == 3)

    # A bad entry is a miss and is replaced, not replayed and not fatal.
    bad = _harness.fixture_root("stamp-legs-bad-")
    M.reuse_or_run(bad, lambda: dict(base), run_one)
    entry = os.path.join(bad, M.leg_key(base) + ".json")
    results = []
    for text in ("not json {", json.dumps({"key": "other", "code": 1, "text": "x",
                                           "copied": []}),
                 json.dumps({"key": M.leg_key(base), "code": "one", "text": 3})):
        with open(entry, "w", encoding="utf-8") as fh:
            fh.write(text)
        calls[:] = []
        M.reuse_or_run(bad, lambda: dict(base), run_one)
        results.append(len(calls))
    calls[:] = []
    M.reuse_or_run(bad, lambda: dict(base), run_one)
    check("lr7 an entry that is not JSON, names another key or holds the wrong "
          "types is a miss that reruns the leg (runs %r), and the rewritten "
          "entry then replays (runs after: %d)" % (results, len(calls)),
          results == [1, 1, 1] and not calls)


def _leg_inputs_cases(check):
    """What a leg reads, field by field: moving any one of them moves the key."""
    root = _harness.fixture_root("stamp-legs-inputs-")
    os.makedirs(os.path.join(root, "tests"))
    os.makedirs(os.path.join(root, "src"))
    _write(os.path.join(root, "tests", "t.py"), "one\n")
    _write(os.path.join(root, "src", "a.py"), "alpha\n")
    deps = {"source": root, "linked": ["node_modules"], "skipped": [],
            "npmrc": ["none"]}
    env = {"PATH": "/bin", "K": "v"}
    texts = {"tests/t.py": "inline one"}
    args = {"root": root, "head": "a" * 40, "tag": "task",
            "cmd": ["python3", "tests/t.py"], "rels": ["tests/t.py"],
            "stubs": ["tests/new.py"], "absent": ["tests/gone.js"], "texts": texts,
            "deps": deps, "env": env}

    def key(**over):
        got = dict(args, **over)
        return M.leg_key(M.leg_inputs(
            got["root"], got["head"], got["tag"], got["cmd"], got["rels"],
            got["stubs"], got["absent"], got["texts"], got["deps"], got["env"]))

    base = key()
    variants = {
        "head": key(head="b" * 40), "tag": key(tag="fix"),
        "cmd": key(cmd=["python3", "tests/u.py"]),
        "rels": key(rels=["tests/t.py", "src/a.py"]),
        "stubs": key(stubs=[]), "absent": key(absent=[]),
        "texts": key(texts={"tests/t.py": "inline two"}),
        "deps": key(deps=dict(deps, linked=[])),
        "npmrc": key(deps=dict(deps, npmrc=["copied"])),
        "env": key(env=dict(env, K="w"))}
    _write(os.path.join(root, "tests", "t.py"), "two\n")
    variants["laid-over bytes"] = key()
    _write(os.path.join(root, "tests", "t.py"), "one\n")
    held_digest, held_py = M.helper_code_digest, M._python_version
    try:
        M.helper_code_digest = lambda: "another helper"
        variants["helper code"] = key()
    finally:
        M.helper_code_digest = held_digest
    try:
        M._python_version = lambda: "0.0.0 elsewhere"
        variants["interpreter"] = key()
    finally:
        M._python_version = held_py
    unmoved = [name for name, k in variants.items() if k == base]
    check("lr8 every input the design names is IN the key - a leg is replayed "
          "only when the head, argv, leg name, the laid-over files' bytes, "
          "stubs, absent files, inline overlays, dependency plan, helper code, "
          "interpreter and environment are all the same; a field left out "
          "reuses a stale leg. Fields that did not move the key: %r" % (unmoved,),
          not unmoved and key() == base and len(set(variants.values())) == len(variants))
    check("lr9 a file a leg lays over that the working tree lacks reads as "
          "absent, not as its last bytes: %r"
          % (M.leg_inputs(root, "a" * 40, "task", ["t"], ["nope.py"], [], [], {},
                          deps, env).get("laid"),),
          (M.leg_inputs(root, "a" * 40, "task", ["t"], ["nope.py"], [], [], {},
                        deps, env).get("laid") or {}).get("nope.py") is None
          and "nope.py" in (M.leg_inputs(root, "a" * 40, "task", ["t"],
                                         ["nope.py"], [], [], {}, deps,
                                         env).get("laid") or {}))
    unread = [h for h in (None, "", "HEAD", "not a commit\n")
              if M.leg_inputs(root, h, "task", ["t"], [], [], [], {}, deps,
                              env) is not None]
    check("lr19 a head that is not a commit id - a throwaway whose HEAD could "
          "not be read - gives no inputs, so its leg is run and kept under no "
          "key; heads that gave inputs: %r" % (unread,),
          unread == [] and M.leg_inputs(root, "a" * 64, "task", ["t"], [], [],
                                        [], {}, deps, env) is not None)

    # The task leg runs HEAD's implementation under the task's tests, so only the
    # tests' CODE decides what it prints: a comment-only edit keeps its key, a
    # code edit moves it. The other legs, and a file that is not Python or does
    # not tokenize, stay on bytes - each half is a mutation of the other.
    def leg_key_over(tag, rel, text):
        _write(os.path.join(root, *rel.split("/")), text)
        return M.leg_key(M.leg_inputs(root, "a" * 40, tag, ["t"], [rel], [], [],
                                      {}, deps, env))

    plain = "x = 1\n\ndef f():\n    return x\n"
    noted = ("# a reviewer's note\nx = 1  # why one\n\ndef f():\n"
             "    # inside\n    return x\n")
    coded = "x = 2\n\ndef f():\n    return x\n"
    task_plain = leg_key_over("task", "tests/t.py", plain)
    task_noted = leg_key_over("task", "tests/t.py", noted)
    task_coded = leg_key_over("task", "tests/t.py", coded)
    fix_plain = leg_key_over("fix", "tests/t.py", plain)
    fix_noted = leg_key_over("fix", "tests/t.py", noted)
    js_plain = leg_key_over("task", "tests/t.js", "let x = 1;\n")
    js_noted = leg_key_over("task", "tests/t.js", "// a note\nlet x = 1;\n")
    broken = "s = '''never closed\n"
    bad_plain = leg_key_over("task", "tests/b.py", broken)
    bad_noted = leg_key_over("task", "tests/b.py", broken + "# a note\n")
    _write(os.path.join(root, "tests", "t.py"), "one\n")
    check("lr15 the task leg's key reads the test file's code, not its comments: "
          "a comment-only edit keeps it (%s), a code edit moves it (%s); the fix "
          "leg still reads bytes (%s), and so does a file that is not Python "
          "(%s) or does not tokenize (%s)"
          % (task_plain == task_noted, task_plain != task_coded,
             fix_plain != fix_noted, js_plain != js_noted, bad_plain != bad_noted),
          task_plain == task_noted and task_plain != task_coded
          and fix_plain != fix_noted and js_plain != js_noted
          and bad_plain != bad_noted)


def _leg_reuse_cases(check):
    """`red` end to end: the second proof of one tree replays the baseline and
    task legs and makes the fix run again, which is never replayed; an edit to
    the test reruns the task and fix legs and still replays the baseline; an
    edit to the implementation alone reruns only the fix leg."""
    py = sys.executable
    root, man = _red_repo("stamp-reuse-", _red_test("import mine", "mine.v == 2"))
    made = []
    built = []
    real_run, real_build = M._isolated_run, M._build_throwaway

    def counting_run(top, path, rels, cmd, deadline, timeout, env, scratch, tag,
                     stubs=(), deps=None, texts=None, started=None):
        made.append(tag)
        return real_run(top, path, rels, cmd, deadline, timeout, env, scratch,
                        tag, stubs=stubs, deps=deps, texts=texts, started=started)

    def counting_build(top, path, tests, timeout=120):
        built.append(path)
        return real_build(top, path, tests, timeout=timeout)

    def proof():
        made[:] = []
        built[:] = []
        M._isolated_run, M._build_throwaway = counting_run, counting_build
        try:
            code, got = _red(root, man, [py, "tests/test_mine.py"])
        finally:
            M._isolated_run, M._build_throwaway = real_run, real_build
        legs = dict((l.get("leg"), l) for l in got.get("legs") or []
                    if isinstance(l, dict))
        return code, got, legs, _in_leg_order(made), list(built)

    code1, got1, legs1, made1, built1 = proof()
    code2, got2, legs2, made2, built2 = proof()
    block1, block2 = got1.get("redFirst") or {}, got2.get("redFirst") or {}
    # Two throwaways on the first proof: the baseline runs in one of its own,
    # beside the task leg (`_concurrent_legs`). The fix leg is never replayed
    # (`UNREPLAYED_LEGS`), so the second proof makes it again, in the one
    # throwaway it needs.
    check("lr10 a second proof over the same tree replays the baseline and task "
          "legs and makes only the fix run, which is never replayed - first "
          "made %r and built %d, second made %r and built %d - and reaches the "
          "same verdict and the same basis: %r / %r"
          % (made1, len(built1), made2, len(built2), block1, block2),
          code1 == code2 == M.E_PROVED and made1 == ["baseline", "task", "fix"]
          and len(built1) == 2 and made2 == ["fix"] and len(built2) == 1
          and block1.get("status") == block2.get("status") == "proved"
          and block1.get("basis") == block2.get("basis"))
    say = legs2.get("baseline", {})
    check("lr11 each replayed leg says so in the payload's `legs` - not run, "
          "reused, its key, when it was recorded, zero seconds and the seconds "
          "it first cost - the fix leg is a run, and the first proof's legs "
          "carry no reuse: %r %r %r"
          % (legs2.get("baseline"), legs2.get("fix"), legs1.get("baseline")),
          all(legs2.get(n, {}).get("reused") is True
              and legs2[n].get("ran") is False and legs2[n].get("seconds") == 0.0
              and legs2[n].get("key") and legs2[n].get("recordedAt")
              for n in ("baseline", "task"))
          and "reused" not in legs2.get("fix", {"reused": True})
          and legs2["fix"].get("ran") is True
          and "reused" in say.get("why", "") and say.get("key", "?")[:8] in say.get("why", "")
          and isinstance(say.get("recordedSeconds"), float)
          and all("reused" not in l for l in legs1.values())
          and (got2.get("run") or {}).get("seconds") == 0.0)
    store = os.path.join(root, ".git", M.LEG_STORE_DIR)
    check("lr12 the store lives under git's common directory, holds the "
          "baseline and task legs and no fix leg, and is no throwaway: it is "
          "not in the working tree, `leftovers` is empty (its name starts with "
          "the throwaways' prefix) and git lists no worktree but the main one: "
          "%r %r %r"
          % (sorted(os.listdir(store)), got2.get("leftovers"), _worktrees(root)),
          M.LEG_STORE_DIR.startswith(M.THROWAWAY_PREFIX)
          and not got2.get("leftovers")
          and len(os.listdir(store)) == 2
          and len(_wt.parse_list(_worktrees(root))) == 1
          and M.LEG_STORE_DIR not in os.listdir(root))

    # The test file's bytes move: baseline reads none of them and replays; the
    # task and fix legs lay it over and rerun.
    _write(os.path.join(root, "tests", "test_mine.py"),
           _red_test("import mine", "mine.v == 2 and True"))
    code3, got3, legs3, made3, built3 = proof()
    check("lr13 an edit to the declared test reruns the task and fix legs and "
          "REPLAYS the baseline (it lays nothing over): made %r, built %d, "
          "reused %r"
          % (made3, len(built3), sorted(n for n, l in legs3.items()
                                        if l.get("reused"))),
          code3 == M.E_PROVED and made3 == ["task", "fix"] and len(built3) == 1
          and legs3["baseline"].get("reused") is True
          and not legs3["task"].get("reused") and not legs3["fix"].get("reused"))

    # An edit to the implementation alone: only the fix leg lays it over.
    _write(os.path.join(root, "src", "mine.py"), "v = 2  # edited\n")
    code4, got4, legs4, made4, built4 = proof()
    check("lr14 an edit to the implementation alone reruns ONLY the fix leg - "
          "the task leg runs HEAD's implementation, so it replays: made %r, "
          "reused %r"
          % (made4, sorted(n for n, l in legs4.items() if l.get("reused"))),
          code4 == M.E_PROVED and made4 == ["fix"] and len(built4) == 1
          and legs4["baseline"].get("reused") is True
          and legs4["task"].get("reused") is True
          and not legs4["fix"].get("reused"))

    # A comment-only edit to the declared test: the task leg runs HEAD's
    # implementation under the test's code, which did not move, so it replays;
    # the fix leg still reads the file's bytes and reruns.
    _write(os.path.join(root, "tests", "test_mine.py"),
           "# a reviewer's note, and nothing else\n"
           + _red_test("import mine", "mine.v == 2 and True"))
    code5, got5, legs5, made5, built5 = proof()
    basis5 = (got5.get("redFirst") or {}).get("basis") or ""
    check("lr16 a comment-only edit to the declared test does NOT rerun the task "
          "leg - made %r, reused %r - and the basis names what the task leg was "
          "keyed on (the tests' code without comments, its digest) and the limit "
          "of that reading (a test reading its own comments or line numbers): %r"
          % (made5, sorted(n for n, l in legs5.items() if l.get("reused")),
             basis5),
          code5 == M.E_PROVED and made5 == ["fix"]
          and legs5["task"].get("reused") is True
          and not legs5["fix"].get("reused")
          and "code without comments" in basis5 and "line numbers" in basis5)
    _moved_head_cases(check)


def _moved_head_cases(check):
    """A leg is kept under the commit it ran on. HEAD moving after `red` read it
    and before a throwaway is built leaves the throwaway on the new commit while
    the leg was looked up under the old one, so neither key is the leg's and
    none is kept."""
    py = sys.executable
    root, man = _red_repo("stamp-moved-head-",
                          _red_test("import mine", "mine.v == 2"))
    real_build = M._build_throwaway
    moved = []

    def build_after_a_commit(top, path, tests, timeout=120):
        if not moved:
            _write(os.path.join(top, "other.txt"), "a sibling's commit\n")
            _git(top, "add", "other.txt")
            _git(top, "commit", "-q", "-m", "moved")
            moved.append(1)
        return real_build(top, path, tests, timeout=timeout)

    M._build_throwaway = build_after_a_commit
    try:
        code, got, made = _counted_red(root, man, [py, "tests/test_mine.py"])
    finally:
        M._build_throwaway = real_build
    store = os.path.join(root, ".git", M.LEG_STORE_DIR)
    kept = sorted(os.listdir(store)) if os.path.isdir(store) else []
    check("lr17 a proof during which HEAD moved keeps no leg: the legs ran on "
          "the throwaway's commit, not the one read before it existed - made "
          "%r, HEAD moved %r, store %r, exit=%r"
          % (made, bool(moved), kept, code),
          moved and made[:2] == ["baseline", "task"] and kept == [])
    # ALLOW: the same proof with HEAD still, so a key that never matches its
    # own leg - nothing ever kept - fails here.
    code_s, got_s, made_s = _counted_red(root, man, [py, "tests/test_mine.py"])
    kept_s = sorted(os.listdir(store)) if os.path.isdir(store) else []
    check("lr18 ALLOW: the next proof, HEAD unmoved, keeps its baseline and task "
          "legs: made %r, store %r, exit=%r" % (made_s, kept_s, code_s),
          made_s == ["baseline", "task", "fix"] and len(kept_s) == 2)


def _in_leg_order(made):
    """`made` with the baseline and task tags - made at once, so recorded in
    whichever order their two threads reached the call - put baseline first;
    every other tag keeps the place it was made in, so a fix run made before
    either of them still shows there."""
    slots = [i for i, tag in enumerate(made) if tag in ("baseline", "task")]
    out = list(made)
    for i, tag in zip(slots, sorted(made[i] for i in slots)):
        out[i] = tag
    return out


def _counted_red(root, man, cmd, *extra):
    """`(exit, payload, tags)` - `_red` with the tag of every run `red` made
    recorded in order (`_in_leg_order`), through the real `_isolated_run`."""
    made = []
    real_run = M._isolated_run

    def counting_run(top, path, rels, run_cmd, deadline, timeout, env, scratch,
                     tag, stubs=(), deps=None, texts=None, started=None):
        made.append(tag)
        return real_run(top, path, rels, run_cmd, deadline, timeout, env,
                        scratch, tag, stubs=stubs, deps=deps, texts=texts,
                        started=started)
    M._isolated_run = counting_run
    try:
        code, got = _red(root, man, cmd, *extra)
    finally:
        M._isolated_run = real_run
    return code, got, _in_leg_order(made)


def _fix_by_gate_cases(check):
    """`red --fix-by-gate`: the fix leg is the task gate's, so the helper makes
    no fix run, keeps the word `proved` and says in the block whose run the
    fix leg is - and a block saying so is filable only with that run bound."""
    py = sys.executable
    cmd = [py, "tests/test_mine.py"]
    root, man = _red_repo("stamp-fix-gate-", _red_test("import mine", "mine.v == 2"))
    # What `red` sized its deadline for, asked of the call itself.
    sized_for = []
    real_sized = M.sized_deadline

    def spied_sized(*a, **k):
        sized_for.append(k.get("runs"))
        return real_sized(*a, **k)
    M.sized_deadline = spied_sized
    try:
        code, got, made = _counted_red(root, man, cmd, "--fix-by-gate")
    finally:
        M.sized_deadline = real_sized
    block = got.get("redFirst") or {}
    legs = dict((l.get("leg"), l) for l in got.get("legs") or []
                if isinstance(l, dict))
    fix = legs.get("fix", {})
    check("fg1 red --fix-by-gate runs no fix leg - the runs made are %r - and "
          "writes `fixLeg: task-gate` with status proved, the block's own three "
          "fields kept beside it: exit=%r %r"
          % (made, code, block),
          code == M.E_PROVED and made == ["baseline", "task"]
          and got.get("verdict") == "red"
          and block.get("status") == "proved"
          and block.get("fixLeg") == "task-gate"
          and set(block) == set(("status", "basis", "at", "fixLeg")))
    basis = block.get("basis", "")
    check("fg2 ...its basis opens the way every helper basis does, so the filing "
          "side still recognises it (`_HELPER_BASIS`), and says the fix leg is "
          "the task gate's rather than claiming a fix run it never made: %r"
          % (basis,),
          bool(_filed_returns._HELPER_BASIS.match(basis))
          and "fix leg is the task gate's" in basis
          and "each passing with the working tree's implementation" not in basis)
    check("fg3 ...the payload's `legs` names the fix leg as not run, seconds "
          "None, the reason naming the task gate - not a zero and not a reuse - "
          "and `printed` still carries the labels, read off the task run: %r %r"
          % (fix, got.get("printed")),
          [l.get("leg") for l in got.get("legs") or []]
          == ["baseline", "task", "fix"]
          and fix.get("ran") is False and fix.get("seconds") is None
          and "task gate" in str(fix.get("why") or "")
          and "reused" not in fix
          and got.get("printed") == ["old1", "new1"])
    owes = got.get(M.FIX_LEG_OWES)
    check("fg9 ...and the payload states what a gate run must show to stand for "
          "the fix leg it left: the task leg's collected count (old1 and new1, "
          "two) and no red sweep file, under the key the drive reads: %r"
          % (owes,),
          M.FIX_LEG_OWES == "fixLegOwes"
          and isinstance(owes, dict) and owes.get("collected") == 2
          and owes.get("redFiles") == {})
    # THE OTHER DIRECTION: without the flag the same tree still owes, and makes,
    # its fix run - and the leg store held no fix leg for it to replay, since
    # none was run. A flag that leaked into every proof, or a skipped leg stored
    # as if it had passed, would leave `made` empty and the block carrying the
    # field.
    code_n, got_n, made_n = _counted_red(root, man, cmd)
    block_n = got_n.get("redFirst") or {}
    check("fg4 the same tree proved WITHOUT the flag makes the fix run (baseline "
          "and task replayed from the store) and its block carries no `fixLeg`: "
          "made %r, exit=%r %r" % (made_n, code_n, block_n),
          code_n == M.E_PROVED and made_n == ["fix"]
          and block_n.get("status") == "proved"
          and set(block_n) == set(("status", "basis", "at")))
    # The other direction of fg9: a proof that made its own fix leg owes a
    # gate nothing, so a key on every payload could not be told from one
    # written for a fix leg left to the gate.
    check("fg10 ...and a proof that made its own fix leg states nothing a gate "
          "owes it: %r" % (got_n.get(M.FIX_LEG_OWES, "absent"),),
          got_n.get(M.FIX_LEG_OWES) is None)
    root_g, man_g = _red_repo("stamp-fix-gate-green-",
                              _red_test("import mine", "mine.v >= 1"))
    code_g, got_g, made_g = _counted_red(root_g, man_g, cmd, "--fix-by-gate")
    check("fg5 the flag proves nothing by itself: a test that passes without the "
          "fix is still not red under it, with no block to file and no fix run: "
          "exit=%r %r made %r"
          % (code_g, got_g.get("redFirst"), made_g),
          code_g == M.E_NOT_RED and got_g.get("redFirst") is None
          and "fix" not in made_g)
    _fix_by_gate_deadline_cases(check, sized_for)


def _fix_by_gate_deadline_cases(check, sized_for):
    """Under --fix-by-gate a proof makes two runs, so its deadline is sized, and
    its fit judged, for those two - not for the three a whole proof makes."""
    py = sys.executable
    cmd = [py, "tools/sweep-selftests.py", "tests/a.py"]
    costs = {"tests/a.py": 100.0}
    two = ("baseline", "task")
    whole = M.sized_deadline(cmd, costs, None, None, 20)
    by_gate = M.sized_deadline(cmd, costs, None, None, 20, runs=two)
    wall = (whole.get("wall") or {}).get("wall") or 0
    check("fg6 a deadline sized for the runs a --fix-by-gate proof makes is the "
          "factor times two runs' wall time, not three, and its basis names the "
          "baseline and task runs only: %r" % ((whole, by_gate),),
          wall > 0
          and whole["seconds"] == min(M.TIMEOUT_PER_COST * 3 * wall, M.MAX_TIMEOUT)
          and by_gate["seconds"] == min(M.TIMEOUT_PER_COST * 2 * wall,
                                        M.MAX_TIMEOUT)
          and by_gate["need"] == 2 * wall
          and "fix" not in by_gate["why"] and "fix" in whole["why"])
    # Fit is judged for the same runs: a deadline two runs fit and three do
    # not refuses only the whole proof.
    tight = dict(by_gate, seconds=int(2.5 * wall))
    tight_whole = dict(whole, seconds=int(2.5 * wall))
    check("fg7 ...and fit is judged for those runs: a deadline two runs fit and "
          "three do not refuses only the whole proof: %r"
          % ((M.fit_problem(tight), M.fit_problem(tight_whole)),),
          M.fit_problem(tight) is None
          and "baseline, task and fix" in str(M.fit_problem(tight_whole)))
    check("fg8 `red --fix-by-gate` sizes its deadline for the baseline and task "
          "runs it makes: %r" % (sized_for,),
          sized_for == [two])


# How long a leg of the rendezvous suite waits for the other leg to start. A
# helper running the legs one after the other makes the baseline wait all of
# it and see nothing; legs started together see each other within the time a
# throwaway takes to reset, which this bounds generously for a loaded machine.
_RENDEZVOUS = 30.0


def _rendezvous_test(witness, mine, other, cases):
    """A suite that stamps `<mine>.start` and `<mine>.where` (the tree it runs
    in), waits up to `_RENDEZVOUS` seconds for `<other>.start`, appends `1` to
    `<mine>.saw` when it appeared and `0` when it did not, then stamps
    `<mine>.end`. Every stamp is appended, so the fix leg - which runs the
    task's file again - adds a second line rather than overwriting the task
    leg's first."""
    prelude = "\n".join([
        "import mine",
        "import time",
        "W = %r" % (witness,),
        "def put(name, text):",
        "    with open(os.path.join(W, name), 'a') as fh:",
        "        fh.write(text + '\\n')",
        "put(%r, repr(time.time()))" % (mine + ".start",),
        "put(%r, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))"
        % (mine + ".where",),
        "until = time.time() + %r" % (_RENDEZVOUS,),
        "seen = False",
        "while not seen and time.time() < until:",
        "    seen = os.path.exists(os.path.join(W, %r))" % (other + ".start",),
        "    if not seen:",
        "        time.sleep(0.05)",
        "put(%r, '1' if seen else '0')" % (mine + ".saw",),
        "put(%r, repr(time.time()))" % (mine + ".end",)])
    return _house_test(prelude, cases)


def _witness_lines(witness, name):
    """Every complete line of a witness file, or [] when it was never written."""
    try:
        with open(os.path.join(witness, name), encoding="utf-8") as fh:
            return fh.read().split("\n")[:-1]
    except OSError:
        return []


def _concurrent_legs_cases(check):
    """The baseline and task legs run at once, each in a throwaway of its own,
    and the fix leg after both: observed through a suite whose two legs wait
    for each other, so legs made one after the other leave the baseline
    waiting for a task leg that has not started."""
    py = sys.executable
    witness = _harness.fixture_root("stamp-concurrent-witness-")
    head = _rendezvous_test(witness, "baseline", "task",
                            [("old1", "mine.v >= 1")])
    wt = _rendezvous_test(witness, "task", "baseline",
                          [("old1", "True"), ("new1", "mine.v == 2")])
    root, man = _red_repo("stamp-concurrent-", wt, head_test=head)
    code, got = _red(root, man, [py, "tests/test_mine.py"])
    saw_b = _witness_lines(witness, "baseline.saw")
    saw_t = _witness_lines(witness, "task.saw")
    where_b = _witness_lines(witness, "baseline.where")
    where_t = _witness_lines(witness, "task.where")
    check("cl1 the baseline and task legs run AT ONCE, each in a throwaway of "
          "its own: each saw the other start (baseline %r, task %r) and they "
          "ran in two trees %r / %r: exit=%r"
          % (saw_b, saw_t, where_b, where_t, code),
          code == M.E_PROVED and saw_b[:1] == ["1"] and saw_t[:1] == ["1"]
          and len(where_b) == 1 and len(where_t) >= 1
          and where_b[0] != where_t[0])
    legs = got.get("legs") if isinstance(got.get("legs"), list) else []
    by_name = dict((l.get("leg"), l) for l in legs if isinstance(l, dict))
    check("cl2 ...and both are reported: `legs` names baseline, task and fix in "
          "that order, each run with its own seconds, and `run.seconds` is the "
          "task leg's: %r %r" % (legs, got.get("run")),
          [l.get("leg") for l in legs] == ["baseline", "task", "fix"]
          and all(l.get("ran") is True and isinstance(l.get("seconds"), float)
                  for l in legs)
          and (got.get("run") or {}).get("seconds")
          == by_name.get("task", {}).get("seconds")
          and (got.get("redFirst") or {}).get("status") == "proved")
    # The fix leg reads the working tree's implementation and is judged against
    # both runs before it, so it starts only after both ended: its start (the
    # task file's second stamp) is no earlier than either leg's end.
    starts_t = _witness_lines(witness, "task.start")
    ends = (_witness_lines(witness, "baseline.end")[:1]
            + _witness_lines(witness, "task.end")[:1])
    check("cl3 the fix leg runs after both concurrent legs ended - its start "
          "%r, their ends %r" % (starts_t[1:2], ends),
          len(starts_t) == 2 and len(ends) == 2
          and float(starts_t[1]) >= max(float(e) for e in ends))
    check("cl4 both throwaways are gone after the proof: `leftovers` is empty "
          "and git lists no worktree but the main one: %r %r"
          % (got.get("leftovers"), _worktrees(root)),
          not got.get("leftovers")
          and len(_wt.parse_list(_worktrees(root))) == 1)


def _stopped_aside(store, work, argv, gate=None):
    """`(aside, seen)` - an `aside` for `_concurrent_legs` that makes one leg
    through `reuse_or_run` into `store`, running `argv` in `work` with the
    `started` it is handed; `seen` collects each process it started. With
    `gate` (an event) the run waits for it before starting its command, which
    is how a stop that lands before the command starts is staged."""
    seen = []

    def aside(started):
        def stopped_leg_run():
            if gate is not None:
                gate.wait(30)
                # The main thread marks the stop the moment its leg raises;
                # this wait only lets that happen before the command starts.
                time.sleep(0.5)

            def spy(proc):
                seen.append(proc)
                return started(proc)
            return M._timed_run(work, argv, time.time() + 120, 120,
                                dict(os.environ), started=spy), []
        return M.reuse_or_run(store, lambda: {"head": "a" * 40, "leg": "baseline",
                                              "argv": list(argv)}, stopped_leg_run)
    return aside, seen


def _interrupted_leg_cases(check):
    """An interrupt on the main thread while the baseline leg runs on its own
    thread tears that run down - and a torn-down run is not a result of its
    inputs, so the leg store keeps nothing of it. Kept, it would be replayed
    as a finished baseline at that HEAD by every later proof."""
    py = sys.executable
    hold = [py, "-c", "import time; time.sleep(60)"]

    def interrupt_after(seen):
        def interrupt_once_started():
            until = time.time() + 30
            while not seen and time.time() < until:
                time.sleep(0.05)
            time.sleep(0.3)
            raise KeyboardInterrupt("staged")
        return interrupt_once_started

    store = _harness.fixture_root("stamp-legs-stop-")
    work = _harness.fixture_root("stamp-legs-stop-work-")
    aside, seen = _stopped_aside(store, work, hold)
    raised = False
    began = time.time()
    try:
        M._concurrent_legs(aside, interrupt_after(seen))
    except KeyboardInterrupt:
        raised = True
    check("il1 an interrupt during the concurrent legs leaves the leg store "
          "empty: the baseline's run, torn down on its own thread, is not kept "
          "as a finished leg - interrupt raised %r, its run started %r, store "
          "%r, %.1fs" % (raised, len(seen), os.listdir(store), time.time() - began),
          raised and len(seen) == 1 and os.listdir(store) == []
          and seen[0].poll() is not None)

    # The stop lands before the baseline's command starts - while its thread
    # still builds its tree - so `started` tears the run down the moment it
    # exists. That run is no result either.
    store_b = _harness.fixture_root("stamp-legs-stop-early-")
    gate = threading.Event()
    aside_b, seen_b = _stopped_aside(store_b, work, hold, gate=gate)

    def here_b():
        gate.set()
        raise KeyboardInterrupt("staged early")
    raised_b = False
    try:
        M._concurrent_legs(aside_b, here_b)
    except KeyboardInterrupt:
        raised_b = True
    check("il2 ...and so does one landing before the baseline's command "
          "started, which `started` tears down the moment it starts: interrupt "
          "raised %r, runs started %r, store %r"
          % (raised_b, len(seen_b), os.listdir(store_b)),
          raised_b and len(seen_b) == 1 and os.listdir(store_b) == [])

    # ALLOW, the other direction: a pair of legs that both finish keeps the
    # baseline, so a store that keeps nothing at all fails here.
    store_c = _harness.fixture_root("stamp-legs-stop-allow-")
    aside_c, seen_c = _stopped_aside(store_c, work,
                                     [py, "-c", "raise SystemExit(1)"])
    (record, _copied), mine = M._concurrent_legs(aside_c, lambda: "here")
    check("il3 ALLOW: legs that both finish keep the baseline's run: exit %r, "
          "store %r" % (record.get("code"), os.listdir(store_c)),
          mine == "here" and record.get("code") == 1
          and record.get("problem") is None and len(os.listdir(store_c)) == 1)

    # What `_run_in` answers when `started` says the run was torn down: no exit
    # code and the stop as its problem - and a `started` saying it was not
    # (or answering nothing, as a caller of old does) keeps the exit code.
    quick = [py, "-c", "print('out'); raise SystemExit(3)"]
    stopped = M._run_in(work, quick, 60, dict(os.environ),
                        started=lambda proc: (lambda: True))
    kept = M._run_in(work, quick, 60, dict(os.environ),
                     started=lambda proc: (lambda: False))
    bare = M._run_in(work, quick, 60, dict(os.environ), started=lambda proc: None)
    check("il4 `_run_in` answers a run `started` marks as torn down with no exit "
          "code and the stop as its problem, its output kept; unmarked runs "
          "keep their exit: %r %r %r" % (stopped, kept, bare),
          stopped[0] is None and stopped[2] == M.STOPPED_RUN
          and "out" in stopped[1]
          and kept[0] == 3 and kept[2] is None and bare[0] == 3 and bare[2] is None)
    _spawn_window_case(check, work, hold)


def _spawn_window_case(check, work, hold):
    """`il5`: a stop that lands after a leg's process exists but before
    `_run_in` holds it still tears that process down before the interrupt is
    raised on.

    The window is the one cl5 caught on the task leg, which runs on the main
    thread: a signal's exception is raised there between any two bytecodes,
    so one landing inside `Popen` past the fork, or on its return, left a
    process no hand held, in a session of its own, outliving the helper. It
    is staged here, not waited for: a `Popen` that signals the thread it runs
    on the moment the process exists, which is the main thread for a spawn
    made there and the spawning thread for one made off it."""
    label = ("il5 a stop that lands while a leg is between spawning its "
             "process and holding it still tears that process down before the "
             "interrupt is raised on")
    if not hasattr(signal, "pthread_kill") or os.name == "nt":
        _harness.skip(check, label, "posix",
                      "no thread-directed POSIX signal on this platform")
        return
    real = subprocess.Popen
    made = []

    def signalling_popen(*args, **kwargs):
        proc = real(*args, **kwargs)
        made.append(proc)
        signal.pthread_kill(threading.get_ident(), signal.SIGTERM)
        return proc
    try:
        previous = _proc_group.arm_interrupt()
    except ValueError as exc:
        _harness.could_not_run(check, label, "the interrupt handlers could not "
                               "be armed off the main thread: %s" % (exc,))
        return
    raised = None
    returned = None
    subprocess.Popen = signalling_popen
    try:
        try:
            returned = M._run_in(work, hold, 60, dict(os.environ))
        except KeyboardInterrupt as exc:
            raised = str(exc)
    finally:
        subprocess.Popen = real
        _proc_group.disarm_interrupt(previous)
    # Read before anything is stopped here: `poll()` is None only for a run
    # the helper neither tore down nor waited for.
    alive = [proc.pid for proc in made if proc.poll() is None]
    for proc in made:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    check("%s: interrupt raised %r, returned %r, processes made %r, alive "
          "after `_run_in` raised %r" % (label, raised, returned,
                                         [p.pid for p in made], alive),
          raised == "SIGTERM" and returned is None and len(made) == 1
          and alive == [])


def _unreached_leg_cases(check):
    """A leg that never reached its command - no time left, the reset failed -
    is listed as a leg that did not run, with its problem as the reason: a leg
    not run is not a leg of zero seconds. A leg whose command started and was
    then timed out did run, and stays listed so."""
    scratch = tempfile.mkdtemp(prefix="stamp-unreached-")
    try:
        ample = M.DEFAULT_TIMEOUT
        no_time, _c = M._isolated_run(scratch, scratch, [], ["true"],
                                      time.time() - ample, ample, {}, scratch, "t")
        no_reset, _c = M._isolated_run(scratch, scratch, [], ["true"],
                                       time.time() + ample, ample, {}, scratch, "t")
    finally:
        _harness.remove_tree(scratch)
    started = {"code": None, "text": "", "seconds": 31.5,
               "problem": "the run timed out: the command ran 30 seconds"}
    done = {"code": 1, "text": "x", "seconds": 4.2, "problem": None}
    legs = dict((l["leg"], l) for l in M.red_legs(
        {"baseline": no_time, "task": no_reset, "fix": started}, None))
    check("ul1 a leg stopped for want of time is listed ran false with the "
          "problem as `why`, not as a run of zero seconds: %r" % (legs["baseline"],),
          legs["baseline"].get("ran") is False
          and "no time was left" in str(legs["baseline"].get("why"))
          and legs["baseline"].get("seconds") is None)
    check("ul2 ...and so is one whose reset failed, with git's reason: %r"
          % (legs["task"],),
          legs["task"].get("ran") is False
          and "could not reset" in str(legs["task"].get("why"))
          and legs["task"].get("seconds") is None)
    # ALLOW: a command that started and was timed out ran; reading every
    # run with no exit code as not run would erase its seconds.
    check("ul3 ALLOW: a leg whose command started and timed out stays a run, "
          "with the seconds it took: %r" % (legs["fix"],),
          legs["fix"].get("ran") is True and legs["fix"].get("seconds") == 31.5)
    ran = dict((l["leg"], l) for l in M.red_legs({"baseline": done}, None))
    check("ul4 ALLOW: a leg that ran to an exit is a run with its seconds: %r"
          % (ran["baseline"],),
          ran["baseline"].get("ran") is True
          and ran["baseline"].get("seconds") == 4.2)


# Every block, in replay order. A full run starts one process per block, a few
# at a time, and replays their cases in this order (`_harness.staged_main`);
# `--stage LABEL` narrows a run to the blocks it names, run in this process,
# which is what lets a red-first proof in a throwaway tree fit its deadline.
STAGES = (
    ("su-env", "_su_env_cases"),
    ("sd-deps", "_deps_cases"),
    ("sd-venv", "_venv_cases"),
    ("sb-new-file", "_new_file_cases"),
    ("su-readers", "_su_readers_cases"),
    ("sr-killed-build", "_killed_build_cases"),
    ("sr-killed-reset", "_killed_reset_cases"),
    ("sr-run-confirm", "_run_confirmation_cases"),
    ("su-records", "_su_records_cases"),
    ("sr-red", "_red_cases"),
    ("sr-monorepo", "_monorepo_cases"),
    ("sr-leg-store", "_leg_store_cases"),
    ("sr-leg-inputs", "_leg_inputs_cases"),
    ("sr-leg-reuse", "_leg_reuse_cases"),
    ("sr-fix-by-gate", "_fix_by_gate_cases"),
    ("sr-concurrent-legs", "_concurrent_legs_cases"),
    ("sr-interrupted-legs", "_interrupted_leg_cases"),
    ("sr-unreached-legs", "_unreached_leg_cases"),
    ("sr-introduces", "_introduces_cases"),
    ("sh-house-abort", "_house_abort_cases"),
    ("sh-owner-module", "_owner_module_cases"),
    ("si-inline", "_inline_suite_cases"),
    ("si-inline-closure", "_inline_closure_cases"),
    ("sr-directory", "_directory_scope_cases"),
    ("sr-support", "_support_module_cases"),
    ("su-wording", "_su_wording_cases"),
    ("sr-process", "_process_cases"),
    ("sr-sigterm", "_sigterm_cases"),
    ("su-verdict", "_su_verdict_cases"),
    ("sr-own", "_own_case_cases"),
    ("sr-label", "_label_cases"),
    ("sr-specific", "_specific_cases"),
    ("sr-green", "_green_baseline_cases"),
    ("sr-wrapper", "_wrapper_cases"),
    ("sr-unittest", "_unittest_cases"),
    ("sr-red-baseline", "_red_baseline_cases"),
    ("sr-round5", "_round5_cases"),
    ("sr-every-run-isolated", "_every_run_cases"),
    ("sr-reach", "_reach_cases"),
    ("sr-moved", "_moved_cases"),
    ("sr-binding", "_binding_cases"),
    ("sr-final", "_final_pass_cases"),
    ("sr-budget", "_budget_cases"),
    ("sl-block", "_success_line_cases"),
    ("sdr-block", "_drive_red_cases"),
    ("swc-block", "_sweep_cases"),
    ("swd-block", "_sweep_deadline_cases"),
    ("su-sweep-table", "_su_sweep_table_cases"),
    ("swn-block", "_sweep_new_suite_cases"),
    ("sr-narrow", "_narrow_cases"),
    ("sr-narrow-units", "_narrow_unit_cases"),
)


# The subject blocks: groups of cases that each took less than a block process
# costs to start, run in ONE process each. A block is a subject, not a
# function - its members run in order, each under `_harness.stage` with the
# label it had as a block of its own, so a member whose fixture raises is
# named and the members after it still run. Each member is called by name
# (the lambda), because `_harness.stage_reach` reads which case functions a
# block reaches off its calls.


def _su_readers_cases(check):
    """What a runner's output reads as: tallies, failing cases, missing modules
    and names, and each runner's own spelling of them."""
    _harness.stage(check, "sr-tally", lambda c: _tally_cases(c))
    _harness.stage(check, "sr-decisive", lambda c: _decisive_cases(c))
    _harness.stage(check, "sr-jest", lambda c: _jest_cases(c))
    _harness.stage(check, "sj-credit", lambda c: _jest_credit_cases(c))
    _harness.stage(check, "sb-none-found", lambda c: _none_found_cases(c))
    _harness.stage(check, "sm-missing-module", lambda c: _missing_module_cases(c))
    _harness.stage(check, "sm-export-missing", lambda c: _export_missing_cases(c))
    _harness.stage(check, "sr-playwright", lambda c: _playwright_credit_cases(c))
    _harness.stage(check, "sr-playwright-none-found", lambda c: _playwright_none_found_cases(c))
    _harness.stage(check, "sr-vitest-json", lambda c: _vitest_json_credit_cases(c))
    _harness.stage(check, "sr-could-not-start", lambda c: _could_not_start_cases(c))
    _harness.stage(check, "sh-crlf-abort", lambda c: _crlf_abort_cases(c))
    _harness.stage(check, "sr-pytest-command", lambda c: _pytest_command_cases(c))
    _harness.stage(check, "sr-command", lambda c: _command_cases(c))


def _su_verdict_cases(check):
    """The judge and what feeds it: the green baseline, located failures, new
    stages, which runner's tally counts, HEAD's file list and the runs'
    bytecode setting."""
    _harness.stage(check, "sr-baseline-units", lambda c: _baseline_unit_cases(c))
    _harness.stage(check, "sr-round5-units", lambda c: _round5_unit_cases(c))
    _harness.stage(check, "sr-located", lambda c: _located_cases(c))
    _harness.stage(check, "sr-new-stage-units", lambda c: _new_stage_unit_cases(c))
    _harness.stage(check, "sr-runner", lambda c: _runner_cases(c))
    _harness.stage(check, "sr-exact", lambda c: _exact_cases(c))
    _harness.stage(check, "sr-mixed", lambda c: _mixed_cases(c))


def _su_sweep_table_cases(check):
    """The sweep's cost table read as time: slot-seconds against wall seconds,
    and a figure read only on the platform it was taken on."""
    _harness.stage(check, "swt-wall", lambda c: _wall_cases(c))
    _harness.stage(check, "swp-platform", lambda c: _platform_cases(c))


def _su_env_cases(check):
    """The host the helper runs on and the throwaway it leaves there: the
    scrubbed environment, temp directories, git's spelling of paths and
    listings, line endings, junctions, encodings, leftovers and removal."""
    _harness.stage(check, "sd-encoding", lambda c: _encoding_cases(c))
    _harness.stage(check, "sd-scan", lambda c: _scan_cases(c))
    _harness.stage(check, "sw-windows", lambda c: _windows_cases(c))
    _harness.stage(check, "sw-edges", lambda c: _edge_cases(c))
    _harness.stage(check, "sr-holder", lambda c: _holder_cases(c))
    _harness.stage(check, "sr-leftover", lambda c: _leftover_cases(c))
    _harness.stage(check, "sr-listing", lambda c: _listing_cases(c))
    _harness.stage(check, "sr-remove-retry", lambda c: _remove_retry_cases(c))
    _harness.stage(check, "sr-killed-release", lambda c: _killed_release_cases(c))
    _harness.stage(check, "sr-release-wiring", lambda c: _release_wiring_cases(c))
    _harness.stage(check, "sr-crlf", lambda c: _crlf_cases(c))
    _harness.stage(check, "sr-env", lambda c: _env_cases(c))
    _harness.stage(check, "sr-seed", lambda c: _seeded_repo_cases(c))


def _su_wording_cases(check):
    """What the helper says: the `--case` wording, case titles and ids, and the
    sandbox description's words."""
    _harness.stage(check, "sr-wording", lambda c: _wording_cases(c))
    _harness.stage(check, "ct-block", lambda c: _case_title_cases(c))
    _harness.stage(check, "sr-label-id", lambda c: _label_id_cases(c))
    _harness.stage(check, "sr-sandbox-words", lambda c: _sandbox_words_cases(c))


def _su_records_cases(check):
    """The stamp itself: `take`, `compare`, the recorder's exclusions and nested
    checkouts."""
    _harness.stage(check, "sv-take", lambda c: _take_cases(c))
    _harness.stage(check, "sv-compare", lambda c: _compare_cases(c))
    _harness.stage(check, "sv-shape", lambda c: _shape_cases(c))
    _harness.stage(check, "sv-recorder", lambda c: _recorder_cases(c))
    _harness.stage(check, "sv-nested", lambda c: _nested_record_cases(c))
    _harness.stage(check, "sv-nested-drive", lambda c: _nested_drive_cases(c))
    _harness.stage(check, "sv-recorder-dirty", lambda c: _recorder_dirty_cases(c))
    _harness.stage(check, "sv-nested-files", lambda c: _nested_files_cases(c))


def _case_title_cases(check):
    """`--case NAME` reads a printed title with `title_names_clause`, and with
    nothing wider. It is the helper's reading only: a declared test is bound to
    its case by id (`case_binding_gaps`), not by this match."""
    clause = "the red-first helper reads a title"
    labels = [clause, clause + " (detail 2/2)", clause + "s", clause + " extra",
              "something else entirely", ""]
    cases = [(lab,
              M._is_named({"id": None, "label": lab}, clause),
              _filed_returns.title_names_clause(lab, clause))
             for lab in labels]
    disagree = [lab for lab, named, read in cases if named != read]
    check("the red-first helper's `--case` match is `title_names_clause`'s answer "
          "on every label, and a title only starting with the clause, a "
          "paraphrase and an empty one do not match (%r)" % (cases,),
          not disagree and [c[1] for c in cases] == [True, True, False, False, False, False]
          and M._filed_returns.title_names_clause is _filed_returns.title_names_clause)


def _drive_red_cases(check):
    """`red` as the step driver runs it after a writer session - the arguments
    `drive-phase.py`'s `red_args` builds, the same builder `submit` uses - on
    the session's UNCOMMITTED change proves red exactly as the executor's own
    call does, leaves the shared tree as it was, and reports the digest of the
    task's test files the drive locks."""
    py = sys.executable
    cmd = [py, "tests/test_mine.py"]
    root, man = _red_repo("stamp-drive-red-", _red_test("import mine", "mine.v == 2"))
    try:
        drive = _loader.load_script("drive-phase.py", "drive_phase_red_args",
                                    cache=False)
        argv = drive.red_args(root, man, "P1.1", cmd)
        why = None
    except Exception as exc:                                   # noqa: BLE001
        argv, why = None, "%s: %s" % (type(exc).__name__, exc)
    exec_code, exec_got = _red(root, man, cmd)
    before = _snapshot(root)
    drive_code, drive_text = _run(argv) if argv else (None, why)
    after = _snapshot(root)
    try:
        drive_got = json.loads(drive_text)
    except (TypeError, ValueError):
        drive_got = {}
    exec_block = exec_got.get("redFirst") or {}
    drive_block = drive_got.get("redFirst") or {}
    with open(os.path.join(root, "tests", "test_mine.py"), "rb") as fh:
        want = "sha256:" + hashlib.sha256(fh.read()).hexdigest()
    digest = drive_got.get("testDigest") or {}
    check("sdr1 red run by the drive on the writer's uncommitted change proves red "
          "exactly as when an executor ran it - one exit, one verdict, one status, "
          "the same split of HEAD and copied files and the same printed labels - "
          "and the shared tree is untouched by it: %r"
          % ((exec_code, drive_code, exec_block, drive_block, why),),
          exec_code == M.E_PROVED and drive_code == exec_code
          and exec_block.get("status") == drive_block.get("status") == "proved"
          and exec_got.get("verdict") == drive_got.get("verdict") == "red"
          and exec_got.get("atHead") == drive_got.get("atHead")
          and exec_got.get("copied") == drive_got.get("copied")
          and exec_got.get("printed") == drive_got.get("printed")
          and before == after
          and "--derive-introduces" in (argv or []) and argv[:1] == ["red"])
    check("sdr2 ...and its payload carries the sha256 of each declared test file "
          "as the run read it, beside a digest over them, outside the block the "
          "return carries (which keeps its own three fields): %r" % (digest,),
          digest.get("files") == [{"path": "tests/test_mine.py", "sha256": want}]
          and re.match(r"^sha256:[0-9a-f]{64}$", str(digest.get("sha256") or ""))
          and set(drive_block) == set(("status", "basis", "at")))


# --- a sweep-shaped command: the suites it names, and the time they were recorded to take ---
# The sweep prints a green file as ONE line and a red file's whole output, so a
# fix run that passes carries no runner tally at all - only its own summary.
# This stand-in prints exactly those shapes (the real output, captured, is in
# `_SWEEP_GREEN` and `_SWEEP_RED`), because the real sweep resolves its files
# against the repository it lives in and cannot be pointed at a fixture.
_TALLY_RE = r"(\d+)/(\d+) cases " + "passed"
_FAKE_SWEEP = """\
import re, subprocess, sys
rows, bad, cases = [], [], 0
for rel in [a for a in sys.argv[1:] if a.endswith(".py")]:
    proc = subprocess.run([sys.executable, rel], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True)
    found = re.findall(%r, proc.stdout)
    n = int(found[-1][1]) if found else 0
    rows.append(rel)
    if proc.returncode == 0:
        cases += n
        print("  ok      %%s  %%d cases  [0.1s]" %% (rel, n))
    else:
        bad.append((rel, proc.returncode, proc.stdout))
        print("  FAILED  %%s  exited %%d  [0.1s]" %% (rel, proc.returncode))
print()
for rel, code, out in bad:
    print("--- %%s: exited %%d ---" %% (rel, code))
    print(out)
for rel, code, _out in bad:
    print("FAIL  %%s: exited %%d" %% (rel, code))
print("%%d/%%d files ok, %%d cases" %% (len(rows) - len(bad), len(rows), cases))
sys.exit(1 if bad else 0)
""" % (_TALLY_RE,)

def _sweep_row(path, count):
    """One green file as the sweep prints it."""
    return "  ok      %-58s %d cases  [0.3s]\n" % (path, count)


def _sweep_total(ok, files, count):
    """The sweep's last line; built, because the line is a contract CI reads and
    a spelled one in a fixture reads as a claim about this repository."""
    return "%d/%d files ok, %d cases\n" % (ok, files, count)


# The shapes `tools/sweep-selftests.py` printed for two suites, header notes cut.
_SWEEP_GREEN = ("budget: 8 slots; 0 staged suites hold up to 6 each (none); per-file "
                "timeout 300s, up to 300s for a file the cost table times as heavy\n"
                "sweep: 2 files, 8 workers\n"
                + _sweep_row("tools/check-example-pins.py", 24)
                + _sweep_row("tools/release.py", 43) + "\n"
                + _sweep_total(2, 2, 67))
_SWEEP_RED = ("sweep: 2 files, 8 workers\n"
              + _sweep_row("tools/check-example-pins.py", 18)
              + "  FAILED  %-58s exited 1  [0.2s]\n\n" % ("tools/release.py",)
              + "--- tools/release.py: exited 1 ---\n"
              "AttributeError: module 'release_example_pins' has no attribute "
              "'repin_examples'\n"
              "FAIL selftest body raised before reaching the end\n\n"
              "SELFTEST FAILED: 0/1 cases " + "passed\n\n"
              "FAIL  tools/release.py: exited 1\n"
              + _sweep_total(1, 2, 18))
_COSTS_REL = ".github/sweep-costs.json"


def _sweep_repo(prefix, wt_test, costs=None, sweep=None, platform=None):
    """`_red_repo` with the stand-in sweep (`sweep`, or the quick one) and a cost
    table COMMITTED at HEAD, so the throwaway holds them; `costs=None` leaves the
    table out. The table says it was recorded here (`sys.platform`) unless
    `platform` names another machine, since a figure is read as this host's
    time only when it was taken on this host's platform."""
    root, man = _red_repo(prefix, wt_test)
    extra = {"tools/sweep-selftests.py": sweep or _FAKE_SWEEP}
    if costs is not None:
        extra[_COSTS_REL] = json.dumps({"costs": costs, "workers": 1,
                                        "platform": platform or sys.platform})
    paths = sorted(extra)
    for rel in paths:
        dst = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        _write(dst, extra[rel])
    _git(root, "add", *paths)
    _git(root, "commit", "-q", "-m", "sweep", "--", *paths)
    return root, man


def _sweep_cases(check):
    py = sys.executable
    cmd = [py, "tools/sweep-selftests.py", "tests/test_mine.py"]
    root, man = _sweep_repo("stamp-sweep-pass-", _red_test("import mine", "mine.v == 2"))
    code, got = _red(root, man, cmd)
    block = got.get("redFirst") or {}
    check("swc1 a sweep-shaped command whose suite passes in the task tree and whose "
          "new case is red at HEAD reads proved - the fix run's only output is the "
          "sweep's own green summary, which is a pass, not an unread run: %r"
          % ((code, block.get("status"), (block.get("basis") or "")[:300]),),
          code == M.E_PROVED and block.get("status") == "proved")

    bad_root, bad_man = _sweep_repo("stamp-sweep-fail-",
                                    _red_test("import mine", "mine.v == 3"))
    bad_code, bad = _judged(bad_root, bad_man, cmd, "swc2")
    bad_block = bad.get("redFirst") or {}
    basis = bad_block.get("basis") or ""
    check("swc2 the same command with a suite that still fails in the task tree "
          "reads could-not-prove, and the basis names the failing FILE as the "
          "sweep printed it: %r" % ((bad_code, bad_block.get("status"), basis[:400]),),
          bad_code == M.E_CANNOT_PROVE and bad_block.get("status") == "could-not-prove"
          and "the sweep failed tests/test_mine.py (exited 1)" in basis)

    # The deny and allow lines for the reader, on text rather than a run: a
    # weakening that accepts any exit 0 as a pass turns the deny lines red.
    ok = M.fix_problem({"code": 0, "text": _SWEEP_GREEN, "problem": None},
                       cmd, {"collected": 1}, "")
    no_summary = M.fix_problem({"code": 0, "text": "all done\n", "problem": None},
                               cmd, {"collected": 1}, "")
    short = M.fix_problem({"code": 0, "problem": None, "text":
                           _sweep_row("a.py", 1) + "\n" + _sweep_total(1, 2, 1)},
                          cmd, {"collected": 1}, "")
    empty = M.fix_problem({"code": 0, "text": _sweep_total(0, 0, 0),
                           "problem": None}, cmd, {"collected": 1}, "")
    check("swc3 a clean sweep summary is a pass (%r); exit 0 with no sweep summary, "
          "with a summary short of its files, or with no file swept is not"
          % (ok,),
          ok is None and no_summary is not None and short is not None
          and empty is not None)

    # A sweep run on Windows prints through a pipe whose bytes keep `\r\n`, and
    # the run is decoded as it came: the same verdicts must come off that text.
    crlf_ok = M.fix_problem({"code": 0, "text": _SWEEP_GREEN.replace("\n", "\r\n"),
                             "problem": None}, cmd, {"collected": 1}, "")
    crlf_red = M.fix_problem({"code": 1, "text": _SWEEP_RED.replace("\n", "\r\n"),
                              "problem": None}, cmd, {"collected": 1}, "") or ""
    check("swc3b the sweep's output with Windows line ends reads as its LF text "
          "does: the green summary is a pass, and a red run's reason names the "
          "file the sweep failed: %r / %r" % (crlf_ok, crlf_red[:300]),
          crlf_ok is None
          and "the sweep failed tools/release.py (exited 1)" in crlf_red)

    green = _runner_output.sweep_tally(_SWEEP_GREEN)
    check("swc4 the tally of a green sweep is its summary's cases and no failure, "
          "a red sweep has none (its failing file's own tally is what is read), "
          "and `read_run_tally` falls back to it only when no runner printed one: %r"
          % (green,),
          green == {"runner": _runner_output.SWEEP_RUNNER, "collected": 67,
                    "failed": 0, "assertions": 0, "files": 2}
          and _runner_output.sweep_tally(_SWEEP_RED) is None
          and _runner_output.sweep_tally(_sweep_total(0, 0, 0)) is None
          and _runner_output.read_run_tally(_SWEEP_GREEN, cmd) == green
          and _runner_output.read_run_tally(_SWEEP_RED, cmd)["runner"] == "house")

    # tests.add 2: the time held back for the fix run comes from the cost table.
    costs = {"tests/a.py": 12.4, "tests/b.py": 30.0, "tests/z.py": 99.0}
    sweep = ["tools/sweep-selftests.py"]
    budget = M.sweep_budget([py] + sweep + ["tests/a.py", "./tests/b.py", "tests/c.py",
                                            "--jobs", "4"], costs, None, 480)
    # The suites named run side by side on the workers the command gives, so
    # one run takes the longest of them, not their sum.
    check("swc5 a sweep-shaped command's fix-run budget is the wall time one run "
          "of the suites it names takes on the workers it gives - the longest of "
          "them side by side, rounded up, not their summed slot-seconds - and a "
          "suite with no recorded cost is listed as having none rather than "
          "given a figure: %r" % (budget,),
          budget is not None and budget["reserve"] == 30
          and budget["costed"] == {"tests/a.py": 12.4, "tests/b.py": 30.0}
          and budget["uncosted"] == ["tests/c.py"])
    capped = M.sweep_budget([py] + sweep + ["tests/z.py"], costs, None, 100)
    none_costed = M.sweep_budget([py] + sweep + ["tests/c.py"], costs, None, 480)
    unread = M.sweep_budget([py] + sweep + ["tests/a.py"], {}, "no table", 480)
    check("swc6 the budget never takes more than half the deadline from the runs "
          "before the fix run, a command whose suites all lack a cost holds "
          "nothing back and says so, an unreadable table says why, and a command "
          "that is not the sweep has no budget: %r"
          % ((capped, none_costed, unread),),
          capped["reserve"] == 50 and capped["recorded"] == 99
          and none_costed["reserve"] == 0 and none_costed["uncosted"] == ["tests/c.py"]
          and unread["reserve"] == 0 and unread["problem"] == "no table"
          and M.sweep_budget([py, "tests/test_mine.py"], costs, None, 480) is None
          and M.sweep_budget([py] + sweep, costs, None, 480) is None)
    clause = M.budget_clause(budget)
    check("swc7 the basis says how much time was held back, from which table, for "
          "which suites, and which suite has no recorded cost: %r" % (clause,),
          "held back 30s" in clause and _COSTS_REL in clause
          and "tests/a.py" in clause and "no recorded cost for tests/c.py" in clause
          and M.budget_clause(None) == ""
          and "no time held back, no recorded cost for tests/c.py"
          in M.budget_clause(none_costed)
          and "no table" in M.budget_clause(unread))

    cost_root, cost_man = _sweep_repo("stamp-sweep-cost-",
                                      _red_test("import mine", "mine.v == 2"),
                                      costs={"tests/test_mine.py": 7.0})
    _c, costed = _judged(cost_root, cost_man, cmd, "swc8.0")
    free_root, free_man = _sweep_repo("stamp-sweep-nocost-",
                                      _red_test("import mine", "mine.v == 2"),
                                      costs={"tests/other.py": 7.0})
    _c, free = _judged(free_root, free_man, cmd, "swc8.1")
    cost_basis = (costed.get("redFirst") or {}).get("basis") or ""
    free_basis = (free.get("redFirst") or {}).get("basis") or ""
    check("swc8 end to end, the basis of a proved sweep red carries the held-back "
          "time read from the fixture's own cost table, and a suite that table "
          "does not time is reported as having none: %r"
          % ((cost_basis[-260:], free_basis[-260:]),),
          "held back 7s" in cost_basis and "no recorded cost" not in cost_basis
          and "no recorded cost for tests/test_mine.py" in free_basis
          and (costed.get("redFirst") or {}).get("status") == "proved")

    # What the clause says is also what the runs got: the stages before the fix
    # run end `reserve` seconds earlier, and with no cost to read all end together.
    real = M._isolated_run

    def deadlines(repo, manifest):
        seen = {}

        def spy(*args, **kwargs):
            seen[args[8]] = args[4]
            return real(*args, **kwargs)
        M._isolated_run = spy
        try:
            _red(repo, manifest, cmd)
        finally:
            M._isolated_run = real
        return seen
    held = deadlines(cost_root, cost_man)
    flat = deadlines(free_root, free_man)
    check("swc9 the runs before the fix run end the recorded cost earlier than the "
          "fix run does - baseline and task alike - and a command whose suites "
          "have no recorded cost gives every run one deadline: %r"
          % ((sorted(held), sorted(flat)),),
          sorted(held) == sorted(flat) == ["baseline", "fix", "task"]
          and round(held["fix"] - held["task"], 3) == 7
          and held["task"] == held["baseline"]
          and flat["fix"] == flat["task"] == flat["baseline"])


# A stand-in sweep that takes longer than the deadline the fixtures give the
# default, so only a deadline sized from the command's recorded cost lets it end.
_SLOW_SECONDS = 4
_SLOW_SWEEP = "import time\ntime.sleep(%d)\n" % (_SLOW_SECONDS,) + _FAKE_SWEEP
# The default the end-to-end cases patch in: shorter than one slow run. The
# cost below sizes the deadline to just under the helper's own default - the
# sweep's per-cost factor over the wall time of every run a proof makes - so
# the runs that must finish under it are given about as long as a real proof
# would be.
_SHORT_DEFAULT = 3
# The runs a proof makes, written here rather than read off the module, so the
# module's own count is checked against it (swt1) instead of trusted.
_PROOF_RUNS = ("baseline", "task", "fix")
_SLOW_COST = M.DEFAULT_TIMEOUT // (M.TIMEOUT_PER_COST * len(_PROOF_RUNS))


def _red_with_default(root, man, cmd, default, *extra):
    """`_red` with the module's default deadline set to `default` for the call."""
    held = M.DEFAULT_TIMEOUT
    M.DEFAULT_TIMEOUT = default
    try:
        return _red(root, man, cmd, *extra)
    finally:
        M.DEFAULT_TIMEOUT = held


def _sweep_deadline_cases(check):
    """The deadline `red` works to is sized from the command it is handed, and
    the basis says which deadline it used and where that came from; a stage the
    task adds is red for its cases at HEAD, said as that."""
    py = sys.executable
    cmd = [py, "tools/sweep-selftests.py", "tests/test_mine.py"]
    wt = _red_test("import mine", "mine.v == 2")

    costed_root, costed_man = _sweep_repo(
        "stamp-swd-costed-", wt, costs={"tests/test_mine.py": _SLOW_COST},
        sweep=_SLOW_SWEEP)
    code, got = _red_with_default(costed_root, costed_man, cmd, _SHORT_DEFAULT)
    block = got.get("redFirst") or {}
    basis = block.get("basis") or ""
    wanted = M.TIMEOUT_PER_COST * len(_PROOF_RUNS) * _SLOW_COST
    check("swd1 a sweep command whose suite is recorded as costing more than the "
          "default deadline allows runs to the end under a deadline sized from "
          "that cost - the sweep takes %ds a run and the default is %ds - and the "
          "basis names the %ds it used and the table it came from: %r"
          % (_SLOW_SECONDS, _SHORT_DEFAULT, wanted,
             (code, block.get("status"), basis[-420:])),
          code == M.E_PROVED and block.get("status") == "proved"
          and "deadline: %ds" % (wanted,) in basis and _COSTS_REL in basis
          and "tests/test_mine.py" in basis)

    free_root, free_man = _sweep_repo(
        "stamp-swd-free-", wt, costs={"tests/other.py": _SLOW_COST},
        sweep=_SLOW_SWEEP)
    code_f, free = _red_with_default(free_root, free_man, cmd, _SHORT_DEFAULT)
    block_f = free.get("redFirst") or {}
    basis_f = block_f.get("basis") or ""
    # The over-fire direction: a command the table does not time must keep the
    # default, so the slow run is cut off at it. A deadline sized from some other
    # suite's cost, or from a made-up one, would let it finish and read proved.
    check("swd2 a sweep command naming a suite the cost table does not time keeps "
          "the default deadline, which the slow run outlasts - could-not-prove - "
          "and the basis says the deadline was the default and why: %r"
          % ((code_f, block_f.get("status"), basis_f[-420:]),),
          code_f == M.E_CANNOT_PROVE and block_f.get("status") == "could-not-prove"
          and "deadline: %ds, the default" % (_SHORT_DEFAULT,) in basis_f
          and "no recorded cost for tests/test_mine.py" in basis_f)

    costs = {"tests/a.py": 12.4, "tests/b.py": 30.0, "tests/big.py": 5000.0}
    sweep = ["tools/sweep-selftests.py"]
    plain = M.sized_deadline([py] + sweep + ["tests/a.py", "tests/b.py", "--jobs", "4"],
                             costs, None, None, 20)
    capped = M.sized_deadline([py] + sweep + ["tests/big.py"], costs, None, None, 20)
    small = M.sized_deadline([py] + sweep + ["tests/a.py"], costs, None, None, 480)
    given = M.sized_deadline([py] + sweep + ["tests/a.py"], costs, None, 7, 20)
    other = M.sized_deadline([py, "tests/test_mine.py"], costs, None, None, 20)
    unread = M.sized_deadline([py] + sweep + ["tests/a.py"], {}, "no table", None, 20)
    whole = M.sized_deadline([py] + sweep, costs, None, None, 20)
    # Side by side on the workers the command gives, one run takes the longer
    # suite's figure; a proof makes every run `_PROOF_RUNS` names, and the sweep
    # allows a job its per-cost factor over that.
    check("swd3 the sized deadline is the sweep's per-cost factor times the wall "
          "time of every run a proof makes - one run of the suites named on the "
          "workers the command gives, not their summed slot-seconds - never under "
          "the default, never over what the host's Bash limit leaves, and a "
          "--timeout given wins over all of it: %r"
          % ((plain, capped, small, given),),
          plain["seconds"] == M.TIMEOUT_PER_COST * len(_PROOF_RUNS) * 30
          and capped["seconds"] == M.MAX_TIMEOUT
          and "capped" in M.deadline_clause(capped)
          and small["seconds"] == 480
          and given["seconds"] == 7 and "--timeout" in M.deadline_clause(given))
    check("swd4 a command that is not a sweep, a whole-tree sweep naming no suite, "
          "and an unreadable table each keep the default, and each clause says "
          "why - none leaves it unsaid: %r" % ((other, whole, unread),),
          other["seconds"] == whole["seconds"] == unread["seconds"] == 20
          and "deadline: 20s, the default" in M.deadline_clause(other)
          and "deadline: 20s, the default" in M.deadline_clause(whole)
          and "no table" in M.deadline_clause(unread))

    spec = importlib.util.spec_from_file_location(
        "sweep_selftests_deadline",
        os.path.join(_output.REPO_ROOT, "tools", "sweep-selftests.py"))
    sweep_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sweep_mod)
    table, table_problem = sweep_mod.load_costs(sweep_mod.COSTS_PATH)
    # Asked as a host of the platform the table was recorded on, which it
    # names (`_platform_cases` holds that it is windows), so the reading is
    # compared figure for figure rather than refused as another machine's.
    loaded, loaded_e = _called("load_sweep_costs", _output.REPO_ROOT, host="win32")
    ours, ours_problem = loaded or ({}, loaded_e)
    mine = {"tests/x.py": 41.0}
    one_cmd = [py] + sweep + ["tests/x.py"]
    one, one_error = _called("sweep_wall", one_cmd, mine)
    allowed = sweep_mod.file_timeout("tests/x.py", mine, floor=1)
    check("swd5 the factor is the sweep's own (%r vs %r), the factor over one "
          "run of a one-file sweep is what the sweep allows that file when it "
          "holds one slot, the deadline is that allowance for every run a proof "
          "makes, and this module reads the same table the sweep does (%d entries "
          "each way): %r"
          % (M.TIMEOUT_PER_COST, getattr(sweep_mod, "TIMEOUT_PER_COST", None),
             len(ours), (table_problem, ours_problem, one, one_error, allowed)),
          M.TIMEOUT_PER_COST == getattr(sweep_mod, "TIMEOUT_PER_COST", None)
          and table_problem is None and ours_problem is None
          and dict((k, float(v)) for k, v in ours.items()) == table
          and one is not None and M.TIMEOUT_PER_COST * one["wall"] == allowed
          and M.sized_deadline(one_cmd, mine, None, None, 1)["seconds"]
          == len(_PROOF_RUNS) * allowed)

    # The deadline above and every timeout the sweep gives are read off this
    # table, so it has to be what the recorder writes. Written again from its
    # own figures - each file's, and each block's of a suite the sweep runs
    # block by block - its platform and workers, it must come back byte for
    # byte. A table left as it was when the recorder changed what a figure
    # means still carries the old `about` text, or lacks the `blocks` object,
    # and fails here until it is recorded again from the windows CI logs
    # (`--costs-from-log`).
    with io.open(sweep_mod.COSTS_PATH, encoding="utf-8") as fh:
        committed = fh.read()
    doc = json.loads(committed)
    per_block = doc.get("blocks") or {}
    again_box = tempfile.mkdtemp(prefix="stamp-swd-table-")
    try:
        again = os.path.join(again_box, "sweep-costs.json")
        sweep_mod.record_costs(
            again, [{"path": p, "seconds": s, "block_seconds": per_block.get(p)}
                    for p, s in sorted(table.items())],
            set(table), doc.get("workers"), platform=doc.get("platform"))
        with io.open(again, encoding="utf-8") as fh:
            rewritten = fh.read()
    finally:
        _harness.remove_tree(again_box)
    check("swd7 the committed cost table is byte for byte what the sweep's "
          "recorder writes for its own figures, platform and workers - so it "
          "was last written by the recorder that times a staged suite block "
          "by block, not left over from before it: about %r vs %r, %d suites "
          "with block figures"
          % (doc.get("about", "")[:90],
             json.loads(rewritten).get("about", "")[:90], len(per_block)),
          table_problem is None and rewritten == committed)

    old = ("aa", [("old1", "mine.v >= 1")])
    root, man = _red_repo("stamp-swd-stage-", _staged_test(
        [old, ("zz", [("new1", "mine.v == 2")])]), head_test=_staged_test([old]))
    code_s, got_s = _red(root, man, [py, "tests/test_mine.py", "--stage", "zz"])
    block_s = got_s.get("redFirst") or {}
    basis_s = block_s.get("basis") or ""
    check("swd6 a stage the task adds, which HEAD's file lacks, is not a refusal: "
          "HEAD's run failing only the unknown-stage check reads as the stage's "
          "cases not existing at HEAD, which is red for those cases, and the basis "
          "says exactly that: %r" % ((code_s, block_s.get("status"), basis_s[:420]),),
          code_s == M.E_PROVED and block_s.get("status") == "proved"
          and "its cases did not exist at HEAD, which is red for them" in basis_s
          and "`zz`" in basis_s)


# --- slot-seconds are not wall seconds, and a proof that cannot fit runs nothing --
# The cost table's figures are slot-seconds, and the sweep runs a suite's blocks
# side by side, so one run's wall time is the busiest slot of its schedule. The
# deadline is sized from that, and a proof whose runs cannot fit it - or a run
# left less than it needs - is refused before it starts. No case here waits on
# a short deadline: the figures come from recorded costs, and the one case
# about time running short moves a fake clock.
def _called(name, *args, **kwargs):
    """`(value, None)` from `M.<name>(...)`, or `(None, "Error: text")` when the
    module lacks the name or the call raises - so a case on a reading the
    module does not have fails as an assertion, never as a block that crashed."""
    try:
        return getattr(M, name)(*args, **kwargs), None
    except Exception as exc:                                   # noqa: BLE001
        return None, "%s: %s" % (type(exc).__name__, exc)


def _spied_red(root, man, cmd, *extra, after=None):
    """`(code, payload, {tag: deadline})` - `_red` with every `_isolated_run`
    recorded by its tag and the deadline it was handed; `after(tag, deadline)`
    is called once each run returns."""
    real, seen = M._isolated_run, {}

    def spy(*args, **kwargs):
        seen[args[8]] = args[4]
        got = real(*args, **kwargs)
        if after is not None:
            after(args[8], args[4])
        return got
    M._isolated_run = spy
    try:
        code, got = _red(root, man, cmd, *extra)
    finally:
        M._isolated_run = real
    return code, got, seen


# How late swt5 starts its baseline leg behind the task leg.
_BASELINE_LAG = 2.0


def _clock_jump_after_both(offset, run_wall):
    """swt5's `after` for `_spied_red`: once the baseline and task runs have
    both returned - from either thread, in either order - moves the fake
    clock (`offset[0]`) once, to half of `run_wall` short of where the fix
    run's held-back wall time begins, the end of the deadline those two ran
    under. Never before both: the clock is the whole process's."""
    lock = threading.Lock()
    returned = {}

    def jump(tag, deadline):
        with lock:
            if tag not in ("baseline", "task") or "jumped" in returned:
                return
            returned[tag] = deadline
            if "baseline" in returned and "task" in returned:
                returned["jumped"] = True
                offset[0] += (returned["task"] + run_wall - M.time.time()) \
                    - run_wall // 2
    return jump


def _wall_cases(check):
    py = sys.executable
    sweep = [py, "tools/sweep-selftests.py"]
    costs = {"tests/s.py": 200.0, "tests/f.py": 30.0}
    blocks = {"tests/s.py": {"a": 50.0, "b": 50.0, "c": 50.0, "d": 50.0}}
    four = sweep + ["tests/s.py", "--jobs", "4"]
    wide, wide_e = _called("sweep_wall", four, costs, blocks)
    serial, serial_e = _called("sweep_wall", sweep + ["tests/s.py", "--jobs=1"],
                               costs, blocks)
    whole, whole_e = _called("sweep_wall", four, costs, {})
    budget = M.sweep_budget(four, costs, None, 480, blocks=blocks) \
        if not wide_e else None
    sized, sized_e = _called("sized_deadline", four, costs, None, None, 20,
                             blocks=blocks)
    # The second direction is the serial run: on one worker the wall time IS
    # the summed figure, so a reading that never sums would go red there.
    check("swt1 slot-seconds are not read as wall seconds: equal recorded blocks "
          "on as many workers take one block's time, not the suite's summed "
          "figure; on one worker they take the sum; a suite the table times "
          "only whole is one job; the fix run holds back one run's wall time, "
          "and the proof needs that for each of its runs: %r"
          % ((wide, serial, whole, budget, sized,
              wide_e or serial_e or whole_e or sized_e),),
          wide is not None and wide["wall"] == 50 and wide["recorded"] == 200
          and wide["jobs"] == 4
          and serial is not None and serial["wall"] == 200
          and whole is not None and whole["wall"] == 200
          and budget is not None and budget["reserve"] == 50
          and sized is not None and sized.get("need") == 50 * len(_PROOF_RUNS)
          and tuple(getattr(M, "PROOF_RUNS", ())) == _PROOF_RUNS)

    spec = importlib.util.spec_from_file_location(
        "sweep_selftests_wall",
        os.path.join(_output.REPO_ROOT, "tools", "sweep-selftests.py"))
    sweep_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sweep_mod)
    with io.open(sweep_mod.COSTS_PATH, encoding="utf-8") as fh:
        doc = json.load(fh)
    table, per_block = doc["costs"], doc.get("blocks") or {}
    suite = max(per_block, key=lambda p: (len(per_block[p]), p)) if per_block else None
    pairs = []
    for workers in range(1, 9):
        if suite is None:
            break
        labels = list(per_block[suite])
        units = sweep_mod.unit_costs([suite], table, {suite: labels}, per_block)
        parts = sweep_mod.shard_units([suite], table, workers, {suite: labels},
                                      per_block)
        theirs = max(sum(units[u] for u in part) for part in parts)
        ours, ours_e = _called("schedule_wall",
                               _called("sweep_units", [suite], table, per_block)[0]
                               or [], workers)
        pairs.append((workers, round(theirs, 6),
                      None if ours is None else round(ours, 6), ours_e))
    check("swt2 a run's wall time is read the way the sweep schedules it - its "
          "own split of the committed table's most-blocked suite (%s), costliest "
          "first onto the least-loaded slot, ends on the same busiest slot at "
          "every worker count: %r" % (suite, pairs),
          suite is not None and len(pairs) == 8
          and all(theirs == ours for _w, theirs, ours, _e in pairs))
    envs = [{}, {"CI": "true"}, {"CI": " TRUE "}, {"CI": "false"}]
    jobs = [((cpus, e.get("CI")),
             (_called("sweep_jobs", sweep + ["tests/s.py"], environ=e,
                      cpus=cpus)[0] or (None,))[0],
             sweep_mod.default_jobs(cpus=cpus, environ=e))
            for cpus in range(1, 12) for e in envs]
    given = [_called("sweep_jobs", sweep + ["tests/s.py"] + flag, environ={},
                     cpus=10)[0] for flag in (["--jobs", "3"], ["--jobs=3"],
                                              ["--jobs", "0"], ["--jobs", "x"])]
    check("swt3 the workers a run is read over are the sweep's: its default for "
          "every core count, on a CI runner and off one, and the --jobs the "
          "command gives in either spelling - a value the sweep could not use "
          "falls back to the default: disagree %r, given %r"
          % ([j for j in jobs if j[1] != j[2]], given),
          jobs and all(j[1] == j[2] for j in jobs)
          and [g and g[0] for g in given] == [3, 3, 8, 8])

    wt = _red_test("import mine", "mine.v == 2")
    cmd = sweep + ["tests/test_mine.py"]
    huge = float(M.MAX_TIMEOUT)
    big_root, big_man = _sweep_repo("stamp-swt-huge-", wt,
                                    costs={"tests/test_mine.py": huge})
    code_h, got_h, seen_h = _spied_red(big_root, big_man, cmd)
    block_h = got_h.get("redFirst") or {}
    basis_h = block_h.get("basis") or ""
    need_h = len(_PROOF_RUNS) * M.MAX_TIMEOUT
    small_root, small_man = _sweep_repo("stamp-swt-given-", wt,
                                        costs={"tests/test_mine.py": 7.0})
    short = str(7 * len(_PROOF_RUNS) - 1)
    code_g, got_g, seen_g = _spied_red(small_root, small_man, cmd, "--timeout", short)
    block_g = got_g.get("redFirst") or {}
    basis_g = block_g.get("basis") or ""
    check("swt4 a proof whose runs cannot fit the deadline is refused before any "
          "run starts - sized from the table and capped, or given by --timeout - "
          "as could-not-prove with a basis naming the wall time the runs need and "
          "the deadline, never as a run that timed out: %r"
          % ((code_h, sorted(seen_h), basis_h[:300], code_g, sorted(seen_g),
              basis_g[:300]),),
          code_h == M.E_CANNOT_PROVE and block_h.get("status") == "could-not-prove"
          and seen_h == {} and "no run was started" in basis_h
          and "%ds of wall time" % (need_h,) in basis_h
          and "the deadline is %ds" % (M.MAX_TIMEOUT,) in basis_h
          and "timed out" not in basis_h
          and code_g == M.E_CANNOT_PROVE and seen_g == {}
          and "%ds of wall time" % (7 * len(_PROOF_RUNS),) in basis_g
          and "the deadline is %ss" % (short,) in basis_g
          and "timed out" not in basis_g)

    # A FAKE CLOCK, not a short deadline: once the baseline and task runs have
    # BOTH returned, the helper's clock is moved to half a run's wall time
    # before the one deadline ends, so the fix run would start with less than
    # it needs. The two start together under one deadline, and the clock is
    # the whole process's: moved when the task run alone returned, it starved
    # a baseline still building or resetting its throwaway - on a slow git,
    # windows - which no real clock does.
    run_wall = 40
    root, man = _sweep_repo("stamp-swt-short-", wt,
                            costs={"tests/test_mine.py": float(run_wall)})
    real_time, offset = M.time, [0.0]
    M.time = types.SimpleNamespace(
        time=lambda: real_time.time() + offset[0], monotonic=real_time.monotonic,
        sleep=real_time.sleep)
    jump = _clock_jump_after_both(offset, run_wall)
    # The baseline made late on every platform, so the case always meets the
    # order the windows runner met: the task run returning first.
    real_iso = M._isolated_run

    def baseline_late(*args, **kwargs):
        if args[8] == "baseline":
            real_time.sleep(_BASELINE_LAG)
        return real_iso(*args, **kwargs)
    M._isolated_run = baseline_late
    try:
        code_s, got_s, seen_s = _spied_red(root, man, cmd, after=jump)
    finally:
        M.time = real_time
        M._isolated_run = real_iso
    block_s = got_s.get("redFirst") or {}
    basis_s = block_s.get("basis") or ""
    check("swt5 a fix run left less than the wall time it needs is not started, "
          "and the basis says so - its need and what was left - rather than "
          "reporting a timeout the helper caused: %r"
          % ((code_s, sorted(seen_s), basis_s[:400]),),
          code_s == M.E_CANNOT_PROVE and block_s.get("status") == "could-not-prove"
          and sorted(seen_s) == ["baseline", "task"]
          and "the fix run was not started" in basis_s
          and "needs about %ds of wall time" % (run_wall,) in basis_s
          and "timed out" not in basis_s)

    wall40 = {"wall": 40, "recorded": 40, "costed": {"tests/t.py": 40.0},
              "jobs": 1, "jobsFrom": "its --jobs"}
    fits = [_called("fit_problem", {"seconds": s, "need": n, "wall": w})
            for s, n, w in ((120, 120, wall40), (119, 120, wall40),
                            (20, None, None))]
    starts = [_called("start_problem", owed, b, left)
              for owed, b, left in ((["baseline", "task"], wall40, 80),
                                    (["baseline", "task"], wall40, 79),
                                    (["fix"], wall40, 40), (["fix"], wall40, 39),
                                    (["fix"], None, 0),
                                    (["fix"], dict(wall40, wall=0), 0))]
    code_f, got_f, seen_f = _spied_red(small_root, small_man, cmd)
    block_f = got_f.get("redFirst") or {}
    # The over-fire direction: a refusal that fired on every sweep would turn
    # this red, which is why a proof that fits is asserted whole.
    check("swt6 a proof that fits is unchanged: runs that fit the deadline "
          "exactly, or that nothing measured, are not refused, a run left its "
          "need is started, and end to end the baseline, the task's run and the "
          "fix run are all made and the red is proved: %r"
          % ((fits, starts, code_f, sorted(seen_f), block_f.get("status")),),
          [f[0] is None and f[1] is None for f in fits] == [True, False, True]
          and [s[0] is None and s[1] is None for s in starts]
          == [True, False, True, False, True, True]
          and code_f == M.E_PROVED and block_f.get("status") == "proved"
          and sorted(seen_f) == ["baseline", "fix", "task"]
          and round(seen_f["fix"] - seen_f["task"], 3) == 7)


# --- a figure is this host's time only when it was taken on this host's platform --
# The table is recorded on the CI runner that binds, and its figures are that
# machine's slot-seconds; a host of another platform reading them as its own
# time sizes a deadline - and refuses a proof before it starts - from seconds
# nobody measured here. The fixture tables name their platform, and every case
# names the host it asks as, so no reading depends on the machine running it.
_FOREIGN = "macos-14" if sys.platform == "win32" else "windows-2025"


def _costs_root(doc):
    """A scratch root holding `doc` as its cost table; the caller removes it."""
    root = tempfile.mkdtemp(prefix="stamp-swp-table-")
    dst = os.path.join(root, *_COSTS_REL.split("/"))
    os.makedirs(os.path.dirname(dst))
    _write(dst, json.dumps(doc))
    return root


def _platform_cases(check):
    py = sys.executable
    sweep = [py, "tools/sweep-selftests.py"]
    names = ("windows-2025", "windows-latest", "win32", "macos-14", "darwin",
             "ubuntu-24.04", "linux", "plan9", "", None)
    families = [_called("platform_family", n)[0] for n in names]
    check("swp1 a recorded platform is read as the host family it names - a CI "
          "runner's label and sys.platform's spelling alike - and a name that "
          "names no known family reads as none, never as this host's: %r"
          % (list(zip(names, families)),),
          families == ["win32", "win32", "win32", "darwin", "darwin",
                       "linux", "linux", None, None, None])

    costs = {"tests/big.py": 5000.0, "tests/a.py": 30.0}
    windows = {"platform": "windows-2025", "workers": 4, "costs": costs}
    roots = [_costs_root(windows), _costs_root({"workers": 4, "costs": costs})]
    try:
        there = _called("load_sweep_costs", roots[0], host="darwin")
        home = _called("load_sweep_costs", roots[0], host="win32")
        unnamed = _called("load_sweep_costs", roots[1], host="win32")
    finally:
        for root in roots:
            _harness.remove_tree(root)
    there_v, home_v, unnamed_v = [r[0] or ({}, r[1]) for r in (there, home, unnamed)]
    cmd = sweep + ["tests/big.py"]
    sized_there = M.sized_deadline(cmd, there_v[0], there_v[1], None, 20)
    sized_home = M.sized_deadline(cmd, home_v[0], home_v[1], None, 20)
    clause_there = M.deadline_clause(sized_there)
    clause_unnamed = M.deadline_clause(
        M.sized_deadline(cmd, unnamed_v[0], unnamed_v[1], None, 20))
    # Two names that both read as no family are not one platform.
    unknown, unknown_e = _called("foreign_table_problem", {"platform": "plan9"},
                                 "plan9")
    # The red direction is a windows table on a darwin host; the other is the
    # same table on a windows host, which must still be sized from its figure
    # and refused when it cannot fit - a reader that dropped every table would
    # turn that half red.
    check("swp2 a windows-recorded table on a darwin host is not read as this "
          "host's time: no figure is taken, the deadline is the default, no "
          "proof is refused on the other machine's need, and the clause names "
          "the platform and workers it was recorded on and this host; on a "
          "windows host the same table is sized from its figure as before, and "
          "a table naming no platform says so: %r"
          % ((there, home, unnamed, sized_there, clause_there, sized_home,
              clause_unnamed, unknown, unknown_e),),
          there_v[0] == {} and sized_there["seconds"] == 20
          and sized_there.get("need") is None
          and M.fit_problem(sized_there) is None
          and "windows-2025" in clause_there and "4 workers" in clause_there
          and "darwin" in clause_there and "not this host's" in clause_there
          and home_v[1] is None and home_v[0] == costs
          and sized_home["seconds"] == M.MAX_TIMEOUT
          and M.fit_problem(sized_home) is not None
          and unnamed_v[0] == {} and "names no platform" in clause_unnamed
          and unknown_e is None and unknown is not None)

    wt = _red_test("import mine", "mine.v == 2")
    root, man = _sweep_repo("stamp-swp-foreign-", wt, platform=_FOREIGN,
                            costs={"tests/test_mine.py": float(M.MAX_TIMEOUT)})
    code, got, seen = _spied_red(root, man, sweep + ["tests/test_mine.py"])
    block = got.get("redFirst") or {}
    basis = block.get("basis") or ""
    check("swp3 end to end, a proof whose suite another platform's table times "
          "past the cap is not refused on that figure: every run is made, the "
          "red is proved, and the basis says the figures are %s's and not this "
          "host's: %r" % (_FOREIGN, (code, sorted(seen), basis[-420:])),
          code == M.E_PROVED and block.get("status") == "proved"
          and sorted(seen) == ["baseline", "fix", "task"]
          and _FOREIGN in basis and "not this host's" in basis
          and "no run was started" not in basis)

    with io.open(os.path.join(_output.REPO_ROOT, *_COSTS_REL.split("/")),
                 encoding="utf-8") as fh:
        doc = json.load(fh)
    drive = "tests/test_drive_phase.py"
    committed = []
    for host in ("win32", "darwin"):
        loaded = _called("load_sweep_costs", _output.REPO_ROOT, host=host)
        table, problem = loaded[0] or ({}, loaded[1])
        sized = M.sized_deadline(sweep + [drive], table, problem, None, 20)
        committed.append((host, drive in table, sized.get("need"),
                          M.deadline_clause(sized)[:200]))
    check("swp4 the committed table is kept as CI's: it was recorded on windows, "
          "the platform that binds, with its workers named, a windows host sizes "
          "%s from its figure, and a darwin host is told the figure is "
          "another platform's rather than handed it as its own time: %r"
          % (drive, (doc.get("platform"), doc.get("workers"), committed)),
          _called("platform_family", doc.get("platform"))[0] == "win32"
          and isinstance(doc.get("workers"), int)
          and committed[0][1] and committed[0][2] is not None
          and not committed[1][1] and committed[1][2] is None
          and "not this host's" in committed[1][3])


# --- a brand-new suite under the sweep's own grading -------------------------
# The stand-in above counts a file that prints no contract as ok, so it cannot
# show what the real sweep does with the empty stub HEAD's run puts where a new
# suite will be: it grades that file red. This one is the real sweep - its run,
# its grade and its table - loaded from this checkout and pointed at the
# fixture through `sweep(..., repo=)`; only the CLI around it is left out,
# because that resolves its files against the repository it lives in.
_REAL_SWEEP = """\
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("sweep_selftests_real", %r)
real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(real)
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
paths = [a for a in sys.argv[1:] if a.endswith(".py")]
sys.exit(real.render(real.sweep(paths, jobs=1, repo=here), 1))
""" % (os.path.join(_output.REPO_ROOT, "tools", "sweep-selftests.py"),)
_NEW_SUITE = "tests/test_new.py"
# HEAD's own suite: green at HEAD and in the task tree, so the only red a run
# can show is the new file's.
_OLD_SUITE = _red_test("import mine", "mine.v >= 1", label="old1")


def _shrinking_test():
    """A suite holding `old1` always and two more cases only on HEAD's code: on
    the fix it passes with one case where the task run counted three, so two
    failing cases went missing rather than turning green."""
    return "\n".join([
        "import os, sys", _PATH_LINE, "import mine",
        "cases = [('old1', True)]",
        "if mine.v == 1:",
        "    cases += [('new1', False), ('new2', False)]",
        "for label, ok in cases:",
        "    print('%s %s' % ('PASS' if ok else 'FAIL', label))",
        "n = sum(1 for _l, ok in cases if ok)",
        "print(%r %% ('ALL PASS' if n == len(cases) else 'SELFTEST FAILED',"
        " n, len(cases)))" % (_TALLY,),
        "sys.exit(0 if n == len(cases) else 1)"]) + "\n"


def _new_suite_repo(prefix, files, head_extra=None, wt_extra=None, head_test=None):
    """`_red_repo` with the real sweep committed at HEAD beside `head_extra`, the
    task tree's `wt_extra` written over it, and a task declaring `files` whose
    tests are the suites among them."""
    root, man = _red_repo(prefix, head_test or _OLD_SUITE,
                          head_test=head_test or _OLD_SUITE)
    committed = dict(head_extra or {})
    committed["tools/sweep-selftests.py"] = _REAL_SWEEP
    paths = sorted(committed)
    for rel in paths:
        dst = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        _write(dst, committed[rel])
    _git(root, "add", *paths)
    _git(root, "commit", "-q", "-m", "sweep", "--", *paths)
    for rel, text in (wt_extra or {}).items():
        _write(os.path.join(root, *rel.split("/")), text)
    manifest = json.loads(json.dumps(MANIFEST))
    task = manifest["phases"][0]["tasks"][0]
    task["files"] = list(files)
    task["tests"] = {"mode": "tdd", "add": ["%s: v is two" % (rel,) for rel in files
                                            if rel.startswith("tests/")]}
    _write(man, json.dumps(manifest))
    return root, man


def _sweep_new_suite_cases(check):
    """A suite file the task adds is absent at HEAD, and the stub HEAD's run puts
    in its place prints no contract, which the real sweep grades red. That red is
    every one of the file's cases not existing at HEAD - red for them, as a stage
    HEAD's file lacks is - and is said so; a file that DID exist at HEAD and
    printed no contract there is still a baseline that is not green."""
    py = sys.executable
    new = _house_test("import mine", [("new1", "mine.v == 2")])
    root, man = _new_suite_repo("stamp-swn-only-", ["src/mine.py", _NEW_SUITE],
                                wt_extra={_NEW_SUITE: new})
    probe = os.path.join(root, "tests", "test_probe_stub.py")
    _write(probe, "")
    stub = subprocess.run([py, "tools/sweep-selftests.py", "tests/test_probe_stub.py"],
                          cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          universal_newlines=True)
    os.remove(probe)
    check("swn0 the fixture's sweep is the real one: an empty suite file is graded "
          "red for printing no contract, which the stand-in above counts as ok: "
          "exit=%r %r" % (stub.returncode, stub.stdout[-300:]),
          stub.returncode == 1 and "no --selftest" in stub.stdout)

    code, got = _red(root, man, [py, "tools/sweep-selftests.py", _NEW_SUITE])
    block = got.get("redFirst") or {}
    basis = block.get("basis") or ""
    check("swn1 a task whose only suite is a file absent at HEAD, run through the "
          "real sweep, reads proved - HEAD's run grading the stub red for no "
          "contract is that file's cases not existing at HEAD - and the basis "
          "names the file and says so: %r"
          % ((code, block.get("status"), basis[:500]),),
          code == M.E_PROVED and block.get("status") == "proved"
          and "%s did not exist at HEAD" % (_NEW_SUITE,) in basis
          and "red for every case it adds" in basis)

    both_root, both_man = _new_suite_repo(
        "stamp-swn-both-", ["src/mine.py", "tests/test_mine.py", _NEW_SUITE],
        wt_extra={_NEW_SUITE: new})
    both_code, both = _judged(both_root, both_man, [py, "tools/sweep-selftests.py",
                                                    "tests/test_mine.py", _NEW_SUITE],
                              "swn2")
    both_block = both.get("redFirst") or {}
    both_basis = both_block.get("basis") or ""
    check("swn2 ...and beside a suite HEAD already has, which stays green in every "
          "run, the new file is still the one red at HEAD and the proof holds: %r"
          % ((both_code, both_block.get("status"), both_basis[:500]),),
          both_code == M.E_PROVED and both_block.get("status") == "proved"
          and "%s did not exist at HEAD" % (_NEW_SUITE,) in both_basis)

    # The over-fire direction: reading every no-contract file at HEAD as new
    # would prove a red against a baseline that was simply not green. The second
    # run sets such a file BESIDE a truly new one, so the new one's stub cannot
    # vouch for a file HEAD has.
    silent = "tests/test_silent.py"
    old_root, old_man = _new_suite_repo(
        "stamp-swn-silent-", ["src/mine.py", _NEW_SUITE],
        head_extra={_NEW_SUITE: "print('no contract here')\n"},
        wt_extra={_NEW_SUITE: new})
    old_code, old = _judged(old_root, old_man, [py, "tools/sweep-selftests.py",
                                                _NEW_SUITE], "swn3.0")
    mix_root, mix_man = _new_suite_repo(
        "stamp-swn-mixed-", ["src/mine.py", _NEW_SUITE, silent],
        head_extra={silent: "print('no contract here')\n"},
        wt_extra={_NEW_SUITE: new, silent: _house_test("import mine",
                                                       [("s1", "mine.v >= 1")])})
    mix_code, mix = _judged(mix_root, mix_man, [py, "tools/sweep-selftests.py",
                                                _NEW_SUITE, silent], "swn3.1")
    got = [(c, (b.get("redFirst") or {}).get("status"),
            (b.get("redFirst") or {}).get("basis") or "")
           for c, b in ((old_code, old), (mix_code, mix))]
    check("swn3 a suite file that EXISTED at HEAD and printed no contract there is "
          "not read as new, alone or beside a file that is: HEAD's run is not "
          "green, so the verdict is could-not-prove and the basis does not call "
          "the file absent: %r" % ([(c, s, b[:400]) for c, s, b in got],),
          all(c == M.E_CANNOT_PROVE and s == "could-not-prove"
              and "did not exist at HEAD" not in b
              and "HEAD's own tests on HEAD's code are not green" in b
              for c, s, b in got))

    shrink_root, shrink_man = _new_suite_repo(
        "stamp-swn-shrink-", ["src/mine.py", "tests/test_b.py"],
        head_test=_house_test("import mine", [("a%d" % i, "mine.v >= 1")
                                              for i in range(18)]),
        head_extra={"tests/test_b.py": _house_test("import mine", [("old1", "True")])},
        wt_extra={"tests/test_b.py": _shrinking_test()})
    s_code, shrunk = _judged(shrink_root, shrink_man, [py, "tools/sweep-selftests.py",
                                                      "tests/test_mine.py",
                                                      "tests/test_b.py"], "swn4")
    s_block = shrunk.get("redFirst") or {}
    s_basis = s_block.get("basis") or ""
    check("swn4 the fix run's count of cases is read for the file that was red, not "
          "summed over every file swept: tests/test_b.py ran three cases red and "
          "passes with one, and the green suite beside it cannot cover the two "
          "that went missing - could-not-prove, naming the file: %r"
          % ((s_code, s_block.get("status"), s_basis[:500]),),
          s_code == M.E_CANNOT_PROVE and s_block.get("status") == "could-not-prove"
          and "tests/test_b.py" in s_basis)

    # The per-file reading on text: the red file in `_SWEEP_RED` printed one case,
    # and the fix run's row for it is what is set against that, never the total.
    sweep = [py, "tools/sweep-selftests.py", "tools/check-example-pins.py",
             "tools/release.py"]
    green = {"code": 0, "problem": None, "text": _SWEEP_GREEN}
    lost = {"code": 0, "problem": None, "text":
            _sweep_row("tools/check-example-pins.py", 60)
            + _sweep_row("tools/release.py", 0) + "\n" + _sweep_total(2, 2, 60)}
    quiet = {"code": 0, "problem": None,
             "text": "sweep: 2 files, 8 workers\n\n" + _sweep_total(2, 2, 67)}
    one_red = ("sweep: 1 files, 8 workers\n"
               + "  FAILED  %-58s exited 1  [0.2s]\n\n" % ("tools/release.py",)
               + "--- tools/release.py: exited 1 ---\n"
               + "FAIL rp1 a case\n" + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n\n"
               + "FAIL  tools/release.py: exited 1\n" + _sweep_total(0, 1, 0))
    one_quiet = {"code": 0, "problem": None,
                 "text": "sweep: 1 files, 8 workers\n\n" + _sweep_total(1, 1, 2)}
    one_short = dict(one_quiet, text="sweep: 1 files, 8 workers\n\n"
                     + _sweep_total(1, 1, 1))
    one = [py, "tools/sweep-selftests.py", "tools/release.py"]
    check("swn6 a quiet sweep of ONE file reads its summary as that file's row: "
          "two cases red then two passing is a pass, one passing is not: %r"
          % ((M.fix_problem(one_quiet, one, {"collected": 2}, one_red),
              M.fix_problem(one_short, one, {"collected": 2}, one_red)),),
          M.fix_problem(one_quiet, one, {"collected": 2}, one_red) is None
          and "tools/release.py ran %d case(s) red and %d in the fix run" % (2, 1)
          in (M.fix_problem(one_short, one, {"collected": 2}, one_red) or ""))
    kept = M.fix_problem(green, sweep, {"collected": 1}, _SWEEP_RED)
    kept_crlf = M.fix_problem(dict(green, text=_SWEEP_GREEN.replace("\n", "\r\n")),
                              sweep, {"collected": 1}, _SWEEP_RED.replace("\n", "\r\n"))
    gone = M.fix_problem(lost, sweep, {"collected": 1}, _SWEEP_RED) or ""
    unread = M.fix_problem(quiet, sweep, {"collected": 1}, _SWEEP_RED) or ""
    check("swn5 each red file's own count is read from the fix run's row for it: "
          "the row's count at or above the red run's is a pass, LF or CRLF; a row "
          "below it is not, though the total covers it; and a quiet sweep of two "
          "files, which prints no row, says it could not read one rather than "
          "falling back to the total: %r"
          % ((kept, kept_crlf, gone[:200], unread[:200]),),
          kept is None and kept_crlf is None
          and "tools/release.py ran %d case(s) red and %d in the fix run" % (1, 0) in gone
          and "no count of its own for tools/release.py" in unread)

    # What the excusal reads, on text: the reason the sweep's `grade` gives a file
    # with no contract (pinned against the real sweep by swn0 and swn1), on files
    # that are all stubbed-new, from a command that runs the sweep.
    def sweep_head(why, path=_NEW_SUITE):
        return {"code": 1, "problem": None, "text":
                "  FAILED  %-58s %s\n\n--- %s: %s ---\n(no output)\n\n"
                "FAIL  %s: %s\n" % (path, why, path, why, path, why)
                + _sweep_total(0, 1, 0)}
    no_contract = M.SWEEP_NO_CONTRACT + " (every test and tool the sweep runs must carry one)"
    sw = [py, "tools/sweep-selftests.py", _NEW_SUITE]
    read = {
        "stub, no contract": M.new_suite_baseline(sweep_head(no_contract), sw, [_NEW_SUITE]),
        "stub, CRLF": M.new_suite_baseline(
            dict(sweep_head(no_contract), text=sweep_head(no_contract)["text"]
                 .replace("\n", "\r\n")), sw, [_NEW_SUITE]),
        "stub, exited 1": M.new_suite_baseline(sweep_head("exited 1"), sw, [_NEW_SUITE]),
        "not stubbed": M.new_suite_baseline(sweep_head(no_contract), sw, []),
        "another file": M.new_suite_baseline(sweep_head(no_contract, "tests/test_x.py"),
                                             sw, [_NEW_SUITE]),
        "not the sweep": M.new_suite_baseline(sweep_head(no_contract),
                                              [py, _NEW_SUITE], [_NEW_SUITE]),
        "exit 0": M.new_suite_baseline(dict(sweep_head(no_contract), code=0), sw,
                                       [_NEW_SUITE]),
    }
    check("swn7 a HEAD run is read as new suites only when it is the sweep's, red, "
          "and every file it graded red is a stubbed-new one graded for no "
          "contract - LF or CRLF; a stub red for another reason, a file not "
          "stubbed and a command that is not the sweep are each not: %r" % (read,),
          read["stub, no contract"] == read["stub, CRLF"] == [_NEW_SUITE]
          and all(read[k] is None for k in ("stub, exited 1", "not stubbed",
                                             "another file", "not the sweep",
                                             "exit 0")))


def _cli(argv, stdin_text=None):
    """`(exit, stdout)` of this command run as the main loop runs it: a process,
    with the session's own variables dropped."""
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")
    done = subprocess.run(
        [sys.executable, _loader.script_path("stamp-verification.py")] + argv,
        env=env, input=stdin_text or "", stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _success_line_cases(check):
    """Each action's success in one line - the stamp and the red-first block
    carried whole, since a caller parses them back - and `--verbose`, a stale
    stamp and a red that was not proved, in full."""
    repo = _seeded_repo("stamp-sl-")
    code, short = _cli(["take", "--project", repo, "--files", "src/mine.py"])
    lines = short.splitlines()
    stamp, problem = _tree_stamp.parse_stamp(short)
    check("sl1 `take` prints ONE line, and it is the stamp token itself, whole "
          "- a cut token would not parse back, so it is the one success line "
          "allowed past the byte bound: %r" % (short[:120],),
          code == 0 and len(lines) == 1 and problem is None
          and lines[0].startswith(_tree_stamp.STAMP_TOKEN)
          and stamp.get("scope") == ["src/mine.py"])
    vcode, verbose = _cli(["take", "--project", repo, "--files", "src/mine.py",
                           "--verbose"])
    held = _run(["take", "--project", repo, "--files", "src/mine.py"])[1]
    check("sl2 ...and `--verbose` prints the fields with their bases, byte for "
          "byte what `take` always printed, ending on the same token: %r"
          % (verbose[:120],),
          vcode == 0 and verbose == held + "\n"
          and verbose.splitlines()[-1].strip() == lines[0])
    ccode, current = _cli(["compare", "--project", repo], stdin_text=short)
    check("sl3 `compare` on an untouched tree prints ONE line within the byte "
          "bound, naming the verdict: %r" % (current,),
          ccode == 0 and len(current.splitlines()) == 1
          and len(current.rstrip("\n").encode("utf-8")) <= 200
          and _tree_stamp.CURRENT in current)
    _write(os.path.join(repo, "src", "mine.py"), "v = 2\n")
    stale = _cli(["compare", "--project", repo], stdin_text=short)
    check("sl4 a STALE stamp prints in full, naming the field that moved, "
          "`--verbose` or not - the deny twin of sl3: %r" % (stale[1][:120],),
          stale[0] == M.E_STALE and "scopeDigest" in stale[1]
          and len(stale[1].splitlines()) > 1
          and stale == _cli(["compare", "--project", repo, "--verbose"],
                            stdin_text=short))
    py = sys.executable
    root, man = _red_repo("stamp-sl-red-",
                          _red_test("import mine", "mine.v == 2"))
    rcode, red = _cli(["red", "--project", root, "--manifest", man, "--task",
                       "P1.1", "--", py, "tests/test_mine.py"])
    block_line = red.rstrip("\n").split(" redFirst: ")[-1]
    check("sl5 a PROVED red prints ONE line: the verdict, then the redFirst "
          "block whole, which parses back as the return carries it: %r"
          % (red[:160],),
          rcode == M.E_PROVED and len(red.splitlines()) == 1
          and red.startswith("red-first: red ")
          and json.loads(block_line).get("status") == "proved")
    root_n, man_n = _red_repo("stamp-sl-notred-",
                              _red_test("import mine", "mine.v >= 1"))
    not_red = _cli(["red", "--project", root_n, "--manifest", man_n, "--task",
                    "P1.1", "--", py, "tests/test_mine.py"])
    check("sl6 a red that was NOT proved prints in full - the deny twin of "
          "sl5: %r" % (not_red[1][:160],),
          not_red[0] != M.E_PROVED and len(not_red[1].splitlines()) > 1)


# --- the recorded runs ------------------------------------------------------------
# What `red` handed the judge for each shape case `_judged` grades, captured from
# that case's own real proof before it was converted: `head`, `task`, `fix` and
# `second` are the exit code and the output of each run `red` made, as
# `(code, text)`, and a run it did not make is absent. Captured, never written by
# hand - a transcript no runner prints would prove a shape that cannot occur. Two
# things were changed on the way in: the throwaway's directory, which names the
# machine that made it, reads `<holder>`; and a tally line is built from
# `_TALLY`, as every tally in this file is. The unittest transcripts were printed
# by Python 3.14, caret lines and all.
#
# Each dialect is still proved by a real run, which is where a runner changing
# what it prints shows up: the house harness by sr1 and sr50, a staged house suite
# by swd6, unittest run as a script and its failfast by sr102, `python -m
# unittest` by sr167, an `sh -c` wrapper by sr160, the jest-shaped runner linked in
# from node_modules by sd1, the stand-in sweep by swc1 and the real sweep by swn1.
_U_EQ = "=" * 70 + "\n"
_U_DASH = "-" * 70 + "\n"
_RUN_NS1_FIX = ("PASS new1\n"
                + _TALLY % ("ALL PASS", 1, 1) + "\n")
_RUN_NS1_HEAD = ("FAIL --stage names a block of this suite: ['zz']\n"
                 + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
_RUN_NS1_TASK = ("FAIL new1\n"
                 + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
_RUN_NS4_HEAD = ("FAIL --stage names a block of this suite: ['qq']\n"
                 + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
_RUN_SR127_0_HEAD = ("PASS the next value is read\n"
                  + _TALLY % ("ALL PASS", 1, 1) + "\n")
_RUN_SR107_0_TASK = ("FAIL the old broken case (saw 1)\n"
                     "PASS the new pass\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
_RUN_SR109_0_TASK = ("test_a_p (__main__.T.test_a_p) ... ok\n"
                     "test_b_f (__main__.T.test_b_f) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_b_f (__main__.T.test_b_f)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 8, in test_b_f\n'
                     "    self.assertEqual(mine.v, 7)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 7\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")
_RUN_SR117_HEAD = ("FAIL the old broken case (saw 1)\n"
                   + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
_RUN_SR121_HEAD = ("test_a_p (__main__.T.test_a_p) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_a_p (__main__.T.test_a_p)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_mine.py", line 6, in test_a_p\n'
                   "    self.assertEqual(mine.v, 5)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 5\n"
                   "\n"
                   + _U_DASH
                   + "Ran 1 test in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR127_0_TASK = ("FAIL the next value is read\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
_RUN_SR128_TASK = ("PASS the old one holds\n"
                   "FAIL the new case the fix does not fix\n"
                   + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
_RUN_SR145_HEAD = ("test_value_is_two (tests.test_old.Old.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (tests.test_old.Old.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 1 test in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR146_FIX = ("test_new (tests.test_new.New.test_new) ... ok\n"
                  "test_value_is_two (test_old.Old.test_value_is_two) ... ok\n"
                  "\n"
                  + _U_DASH
                  + "Ran 2 tests in 0.000s\n"
                  "\n"
                  "OK\n")
_RUN_SR146_HEAD = ("\n"
                   + _U_DASH
                   + "Ran 0 tests in 0.000s\n"
                   "\n"
                   "NO TESTS RAN\n")
_RUN_SR147_HEAD = ("test_value_is_two (test_old.Old.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (test_old.Old.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 1 test in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR147_TASK = ("test_new (test_new.New.test_new) ... ok\n"
                   "test_value_is_two (test_old.Old.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (test_old.Old.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 2 tests in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR148_TASK = ("test_new (tests.test_new.New.test_new) ... ok\n"
                   "test_value_is_two (tests.test_old.Old.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (tests.test_old.Old.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 2 tests in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR157_FIX = ("test_new (tests.test_new.New.test_new) ... ok\n"
                  "test_value_is_two (tests.test_old.Old.test_value_is_two) ... ok\n"
                  "\n"
                  + _U_DASH
                  + "Ran 2 tests in 0.000s\n"
                  "\n"
                  "OK\n")
_RUN_SR164_FIX = ("test_value_is_two (tests.test_moved.Old.test_value_is_two) ... ok\n"
                  "\n"
                  + _U_DASH
                  + "Ran 1 test in 0.000s\n"
                  "\n"
                  "OK\n")
_RUN_SR164_TASK = ("test_value_is_two (tests.test_moved.Old.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (tests.test_moved.Old.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_moved.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 1 test in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR168_TASK = ("test_new (tests.test_new.New.test_new) ... ok\n"
                   "test_value_is_two (test_old.Old.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (test_old.Old.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/../legacy/test_old.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 2 tests in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR169_FIX = ("test_value_is_two (tests.test_new.New.test_value_is_two) ... ok\n"
                  "\n"
                  + _U_DASH
                  + "Ran 1 test in 0.000s\n"
                  "\n"
                  "OK\n")
_RUN_SR169_TASK = ("test_value_is_two (tests.test_new.New.test_value_is_two) ... FAIL\n"
                   "\n"
                   + _U_EQ
                   + "FAIL: test_value_is_two (tests.test_new.New.test_value_is_two)\n"
                   + _U_DASH
                   + "Traceback (most recent call last):\n"
                   '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                   "    self.assertEqual(mine.v, 2)\n"
                   "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                   "AssertionError: 1 != 2\n"
                   "\n"
                   + _U_DASH
                   + "Ran 1 test in 0.000s\n"
                   "\n"
                   "FAILED (failures=1)\n")
_RUN_SR179_FIX = ("PASS old1\n"
                  + _TALLY % ("ALL PASS", 1, 1) + "\n")
_RUN_SR179_TASK = ("FAIL old1\n"
                   + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")
_RUN_SR18_0_TASK = ("Traceback (most recent call last):\n"
                    '  File "<holder>/tree/tests/test_mine.py", line 3, in <module>\n'
                    "    from newmod import helper_fn\n"
                    "ModuleNotFoundError: No module named 'newmod'\n")
_RUN_SR51_0_FIX = ("ERROR: /tmp/nope is not a directory\n"
                   "ERROR tests/data.json - the path is missing\n"
                   "PASS the old value is at least one\n"
                   "PASS the new value is two, as the fix sets it, read as 2\n"
                   + _TALLY % ("ALL PASS", 2, 2) + "\n")
_RUN_SR51_0_HEAD = ("PASS the old value is at least one\n"
                    + _TALLY % ("ALL PASS", 1, 1) + "\n")
_RUN_SR51_0_TASK = ("ERROR: /tmp/nope is not a directory\n"
                    "ERROR tests/data.json - the path is missing\n"
                    "PASS the old value is at least one\n"
                    "FAIL the new value is two, as the fix sets it, read as 1 (saw 1)\n"
                    + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
_RUN_SR52_0_FIX = ("PASS the old value is at least one\n"
                   "PASS nv2 the new value is two\n"
                   + _TALLY % ("ALL PASS", 2, 2) + "\n")
_RUN_SR52_0_TASK = ("PASS the old value is at least one\n"
                    "FAIL nv2 the new value is two (saw 1)\n"
                    + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
_RUN_SR81_FIX = ("PASS a is b\n"
                 "PASS the new rule is honoured\n"
                 + _TALLY % ("ALL PASS", 2, 2) + "\n")
_RUN_SR81_HEAD = ("PASS a is b\n"
                  + _TALLY % ("ALL PASS", 1, 1) + "\n")
_RUN_SR81_TASK = ("PASS a is b\n"
                  "FAIL the new rule is honoured (saw 1)\n"
                  + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")
_RUN_SR88_HEAD = ("PASS the old one holds\n"
                  + _TALLY % ("ALL PASS", 1, 1) + "\n")
_RUN_SR93_0_HEAD = ("test_old (__main__.T.test_old) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 1 test in 0.000s\n"
                    "\n"
                    "OK\n")
_RUN_SWC2_HEAD = ("  ok      tests/test_mine.py  %d cases  [0.1s]\n" % (1,)
                  + "\n"
                  + _sweep_total(1, 1, 1))
_RUN_SWC2_TASK = ("  FAILED  tests/test_mine.py  exited 1  [0.1s]\n"
                  "\n"
                  "--- tests/test_mine.py: exited 1 ---\n"
                  "PASS old1\n"
                  "FAIL new1\n"
                  + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n"
                  + "\n"
                  "FAIL  tests/test_mine.py: exited 1\n"
                  + _sweep_total(0, 1, 0))
_RUN_SWC8_0_FIX = ("  ok      tests/test_mine.py  %d cases  [0.1s]\n" % (2,)
                   + "\n"
                   + _sweep_total(1, 1, 2))
_RUN_SWN4_HEAD = ("sweep: 2 files, 1 workers\n"
                  + "  ok      tests/test_b.py                                            %d cases  [0.1s]\n" % (1,)
                  + "  ok      tests/test_mine.py                                         %d cases  [0.1s]\n" % (18,)
                  + "\n"
                  + _sweep_total(2, 2, 19))

_RECORDED = {
    # -- house --
    "sr99": {
        "head": (1, ("FAIL the object <object object at 0x102d9c320> is kept (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")),
        "task": (1, ("FAIL the object <object object at 0x100638320> is kept (saw 1)\n"
                     "PASS the new pass\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
    },
    "sr117": {
        "head": (1, _RUN_SR117_HEAD),
        "task": (1, ("PASS the old broken case\n"
                     "FAIL the renamed broken case (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
    },
    "sr118": {
        "head": (1, _RUN_SR117_HEAD),
        "task": (1, ("FAIL the old broken case (saw 1)\n"
                     "FAIL the new failing case (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
    },
    "sr119": {
        "head": (1, ("FAIL the old broken case (saw 1)\n"
                     "FAIL the old broken case (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
        "task": (1, ("FAIL the renamed case (saw 1)\n"
                     "FAIL the old broken case (saw 1)\n"
                     "PASS the old broken case\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 3) + "\n")),
    },
    "sr120": {
        "head": (1, ("FAIL the value (saw 1)\n"
                     "FAIL the value (as read) (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
        "task": (1, ("FAIL the renamed case (saw 1)\n"
                     "PASS the value\n"
                     "FAIL the value (as read) (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 3) + "\n")),
    },
    "sr126": {
        "head": (1, ("FAIL the value is two (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")),
        "task": (1, ("FAIL the value is two (saw 1)\n"
                     "FAIL the legacy field is kept (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
    },
    "sr179": {
        "head": (0, ""),
        "task": (1, _RUN_SR179_TASK),
        "fix": (0, _RUN_SR179_FIX),
    },
    "sr180": {
        "head": (0, ""),
        "task": (1, _RUN_SR179_TASK),
        "fix": (0, _RUN_SR179_FIX),
    },
    "sr181": {
        "head": (0, ""),
        "task": (1, _RUN_NS1_TASK),
        "fix": (0, _RUN_NS1_FIX),
    },
    "sr107.0": {
        "head": (1, _RUN_SR117_HEAD),
        "task": (1, _RUN_SR107_0_TASK),
    },
    "sr107.1": {
        "head": (1, _RUN_SR117_HEAD),
        "task": (1, _RUN_SR107_0_TASK),
    },
    "sr51.0": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, _RUN_SR51_0_TASK),
        "fix": (0, _RUN_SR51_0_FIX),
    },
    "sr51.1": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, _RUN_SR51_0_TASK),
        "fix": (0, _RUN_SR51_0_FIX),
    },
    "sr51.2": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, _RUN_SR51_0_TASK),
        "fix": (0, _RUN_SR51_0_FIX),
    },
    "sr52.0": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, _RUN_SR52_0_TASK),
        "fix": (0, _RUN_SR52_0_FIX),
    },
    "sr52.1": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, _RUN_SR52_0_TASK),
        "fix": (0, _RUN_SR52_0_FIX),
    },
    "sr52.2": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, _RUN_SR52_0_TASK),
        "fix": (0, _RUN_SR52_0_FIX),
    },
    "sr74": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, ("FAIL the table row is read\n"
                     "PASS the old value is at least one\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, ("PASS the table row is read\n"
                    "PASS the old value is at least one\n"
                    + _TALLY % ("ALL PASS", 2, 2) + "\n")),
    },
    "sr88": {
        "head": (0, _RUN_SR88_HEAD),
        "task": (1, ("PASS the old one holds\n"
                     "FAIL the dict row is read\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, ("PASS the old one holds\n"
                    "PASS the dict row is read\n"
                    + _TALLY % ("ALL PASS", 2, 2) + "\n")),
    },
    "sr127.0": {
        "head": (0, _RUN_SR127_0_HEAD),
        "task": (1, _RUN_SR127_0_TASK),
        "fix": (0, _RUN_SR127_0_HEAD),
    },
    "sr127.1": {
        "head": (0, _RUN_SR127_0_HEAD),
        "task": (1, _RUN_SR127_0_TASK),
        "fix": (0, _RUN_SR127_0_HEAD),
    },
    "sr127.2": {
        "head": (0, ("PASS the file under <holder>/baseline-tmp-qqk91_7n/lbl-ou0_76jo is read\n"
                     + _TALLY % ("ALL PASS", 1, 1) + "\n")),
        "task": (1, ("FAIL the file under <holder>/task-tmp-_3l_aiyg/lbl-5qksiy_x is read\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")),
        "fix": (0, ("PASS the file under <holder>/fix-tmp-trgbuu_t/lbl-0gpflwsh is read\n"
                    + _TALLY % ("ALL PASS", 1, 1) + "\n")),
    },
    "sr128": {
        "head": (0, _RUN_SR88_HEAD),
        "task": (1, _RUN_SR128_TASK),
        "fix": (1, _RUN_SR128_TASK),
    },
    "sr16": {
        "head": (0, _RUN_SR179_FIX),
        "task": (1, ('  File "<holder>/tree/tests/test_mine.py", line 8\n'
                     "    ok = bool(helper_fn() == 2 ))\n"
                     "                                ^\n"
                     "SyntaxError: unmatched ')'\n")),
    },
    "sr18.0": {
        "head": (0, _RUN_SR179_FIX),
        "task": (1, _RUN_SR18_0_TASK),
    },
    "sr18.1": {
        "head": (0, _RUN_SR179_FIX),
        "task": (1, _RUN_SR18_0_TASK),
    },
    "sr20": {
        "head": (0, _RUN_SR179_FIX),
        "task": (1, _RUN_SR18_0_TASK),
        "second": (1, ("Traceback (most recent call last):\n"
                       '  File "<holder>/tree/tests/test_mine.py", line 4, in <module>\n'
                       "    import nothere_mod\n"
                       "ModuleNotFoundError: No module named 'nothere_mod'\n")),
    },
    "sr81": {
        "head": (0, _RUN_SR81_HEAD),
        "task": (1, _RUN_SR81_TASK),
        "fix": (0, _RUN_SR81_FIX),
    },
    "sr82": {
        "head": (0, _RUN_SR81_HEAD),
        "task": (1, _RUN_SR81_TASK),
        "fix": (0, _RUN_SR81_FIX),
    },
    "sr83": {
        "head": (0, _RUN_SR81_HEAD),
        "task": (1, ("PASS a is b\n"
                     "FAIL the new rule is honoured\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, _RUN_SR81_FIX),
    },
    "sr84": {
        "head": (0, _RUN_SR81_HEAD),
        "task": (1, ("PASS a is b\n"
                     "FAIL the new rule is honoured (saw False)\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, _RUN_SR81_FIX),
    },
    "sr57": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, ("PASS the old value is at least one\n"
                     "FAIL the fix sets the next value (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, ("PASS the old value is at least one\n"
                    "PASS the fix sets the next value\n"
                    + _TALLY % ("ALL PASS", 2, 2) + "\n")),
    },
    "sr58": {
        "head": (0, ("PASS a is b\n"
                     "PASS the old value is at least one\n"
                     + _TALLY % ("ALL PASS", 2, 2) + "\n")),
        "task": (1, ("PASS a is b\n"
                     "PASS the old value is at least one\n"
                     "FAIL the next value is 1 once fixed (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 2, 3) + "\n")),
        "fix": (0, ("PASS a is b\n"
                    "PASS the old value is at least one\n"
                    "PASS the next value is 2 once fixed\n"
                    + _TALLY % ("ALL PASS", 3, 3) + "\n")),
    },
    "sr60": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, ("PASS the old value is at least one\n"
                     "FAIL the value is two after the fix (line one\n"
                     "line two)\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, ("PASS the old value is at least one\n"
                    "PASS the value is two after the fix\n"
                    + _TALLY % ("ALL PASS", 2, 2) + "\n")),
    },
    "sr93.2": {
        "head": (0, (".\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "OK\n")),
        "task": (1, ("F.\n"
                     + _U_EQ
                     + "FAIL: test_new (__main__.T.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 8, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.001s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("..\n"
                    + _U_DASH
                    + "Ran 2 tests in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr70": {
        "head": (0, ""),
        "task": (1, (".F\n"
                     + _U_EQ
                     + "FAIL: test_old (__main__.T.test_old)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 6, in test_old\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n"
                     "FAIL zz9 the harness names a failing case\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
    },
    "sr71": {
        "head": (0, ""),
        "task": (1, (".F\n"
                     + _U_EQ
                     + "FAIL: test_old (__main__.T.test_old)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 6, in test_old\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n"
                     "FAIL zz9 the harness names a failing case\n")),
        "fix": (0, ("..\n"
                    + _U_DASH
                    + "Ran 2 tests in 0.000s\n"
                    "\n"
                    "OK\n"
                    "FAIL zz9 the harness names a failing case\n")),
    },
    "sr67": {
        "head": (0, ("PASS the value\n"
                     + _TALLY % ("ALL PASS", 1, 1) + "\n")),
        "task": (1, ("PASS the value\n"
                     "FAIL the value (as read) (saw 1)\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
        "fix": (0, ("PASS the value\n"
                    "PASS the value (as read)\n"
                    + _TALLY % ("ALL PASS", 2, 2) + "\n")),
    },
    "sr56": {
        "head": (0, _RUN_SR51_0_HEAD),
        "task": (1, ("FAIL: test_new_rule (test_u.T)\n"
                     "----\n"
                     "Ran 3 tests in 0.001s\n"
                     "\n"
                     "FAILED (failures=1)\n"
                     "FAIL the old value is at least one (saw 1)\n"
                     "PASS the gate reports the unittest failure it ran\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 2) + "\n")),
    },
    # -- stage --
    "ns1": {
        "head": (1, _RUN_NS1_HEAD),
        "task": (1, _RUN_NS1_TASK),
        "fix": (0, _RUN_NS1_FIX),
    },
    "ns2": {
        "head": (1, ("FAIL old2\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n")),
        "task": (1, ("FAIL old2\n"
                     "FAIL new1\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
    },
    "ns3": {
        "head": (1, ("FAIL old1\n"
                     "FAIL --stage names a block of this suite: ['zz']\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
        "task": (1, ("FAIL old1\n"
                     "FAIL new1\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 2) + "\n")),
    },
    "ns4": {
        "head": (1, _RUN_NS4_HEAD),
        "task": (1, _RUN_NS4_HEAD),
    },
    "ns5": {
        "head": (1, _RUN_NS1_HEAD),
        "task": (1, _RUN_NS1_TASK),
        "fix": (0, _RUN_NS1_FIX),
    },
    # -- script-unittest --
    "sr121": {
        "head": (1, _RUN_SR121_HEAD),
        "task": (1, ("test_a_p (__main__.T.test_a_p) ... FAIL\n"
                     "test_b_f (__main__.T.test_b_f) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_a_p (__main__.T.test_a_p)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 6, in test_a_p\n'
                     "    self.assertEqual(mine.v, 5)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 5\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_b_f (__main__.T.test_b_f)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 8, in test_b_f\n'
                     "    self.assertEqual(mine.v, 7)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 7\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=2)\n")),
    },
    "sr138": {
        "head": (0, ""),
        "task": (1, ("test_new (__main__.New.test_new) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new (__main__.New.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_new.py", line 6, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_new (__main__.New.test_new) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 1 test in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr110": {
        "head": (1, ("test_old (__main__.T.test_old) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_old (__main__.T.test_old)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 6, in test_old\n'
                     "    self.assertEqual(mine.v, 3)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 3\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "task": (1, ("test_new (__main__.T.test_new) ... FAIL\n"
                     "test_old (__main__.T.test_old) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new (__main__.T.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 8, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_old (__main__.T.test_old)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 6, in test_old\n'
                     "    self.assertEqual(mine.v, 3)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 3\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.001s\n"
                     "\n"
                     "FAILED (failures=2)\n")),
    },
    "sr93.0": {
        "head": (0, _RUN_SR93_0_HEAD),
        "task": (1, ("test_new (__main__.T.test_new) ... FAIL\n"
                     "test_old (__main__.T.test_old) ... ok\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new (__main__.T.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 8, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_new (__main__.T.test_new) ... ok\n"
                    "test_old (__main__.T.test_old) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 2 tests in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr93.1": {
        "head": (0, _RUN_SR93_0_HEAD),
        "task": (1, ("test_old (__main__.T.test_old) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_old (__main__.T.test_old)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 6, in test_old\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, _RUN_SR93_0_HEAD),
    },
    "sr103": {
        "head": (0, ("test_x (__main__.A.test_x) ... ok\n"
                     "test_x (__main__.B.test_x) ... ok\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "OK\n")),
        "task": (1, ("test_x (__main__.A.test_x) ... ok\n"
                     "test_x (__main__.B.test_x) ... ok\n"
                     "test_new (__main__.C.test_new) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new (__main__.C.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_mine.py", line 9, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 3 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_x (__main__.A.test_x) ... ok\n"
                    "test_x (__main__.B.test_x) ... ok\n"
                    "test_new (__main__.C.test_new) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 3 tests in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    # -- failfast --
    "sr109.0": {
        "head": (1, _RUN_SR121_HEAD),
        "task": (1, _RUN_SR109_0_TASK),
    },
    "sr109.1": {
        "head": (1, _RUN_SR121_HEAD),
        "task": (1, _RUN_SR109_0_TASK),
    },
    "sr109.2": {
        "head": (1, _RUN_SR121_HEAD),
        "task": (1, _RUN_SR109_0_TASK),
    },
    "sr109.3": {
        "head": (1, _RUN_SR121_HEAD),
        "task": (1, _RUN_SR109_0_TASK),
    },
    # -- unittest --
    "sr145": {
        "head": (1, _RUN_SR145_HEAD),
        "task": (1, ("test_new (tests.test_new.New.test_new) ... ok\n"
                     "test_value_is_two (tests.test_old.Old.test_value_is_two) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (tests.test_old.Old.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.001s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
    },
    "sr146": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_new (tests.test_new.New.test_new) ... ok\n"
                     "test_value_is_two (test_old.Old.test_value_is_two) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (test_old.Old.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, _RUN_SR146_FIX),
    },
    "sr148": {
        "head": (1, _RUN_SR145_HEAD),
        "task": (1, _RUN_SR148_TASK),
    },
    "sr153": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_new (tests.test_new.New.test_new) ... ok\n"
                     "test_value_is_two (tests.test_new.New.test_value_is_two) ... FAIL\n"
                     "test_value_is_two (test_old.Old.test_value_is_two) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (tests.test_new.New.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (test_old.Old.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 3 tests in 0.001s\n"
                     "\n"
                     "FAILED (failures=2)\n")),
        "fix": (0, ("test_new (tests.test_new.New.test_new) ... ok\n"
                    "test_value_is_two (tests.test_new.New.test_value_is_two) ... ok\n"
                    "test_value_is_two (test_old.Old.test_value_is_two) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 3 tests in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr149": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_new (tests.test_new.New.test_new) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new (tests.test_new.New.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_new.py", line 6, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_new (tests.test_new.New.test_new) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 1 test in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr157": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR148_TASK),
        "fix": (0, _RUN_SR157_FIX),
    },
    "sr158": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR148_TASK),
        "fix": (0, _RUN_SR157_FIX),
    },
    "sr159": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_new (tests.test_new.New.test_new) ... ok\n"
                     "test_value_is_two (tests.test_new.New.test_value_is_two) ... FAIL\n"
                     "test_value_is_two (tests.test_new.Other.test_value_is_two) ... ok\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (tests.test_new.New.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 3 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_new (tests.test_new.New.test_new) ... ok\n"
                    "test_value_is_two (tests.test_new.New.test_value_is_two) ... ok\n"
                    "test_value_is_two (tests.test_new.Other.test_value_is_two) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 3 tests in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr161": {
        "head": (0, ("test_value_is_two (test_old.Old.test_value_is_two) ... ok\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "OK\n")),
        "task": (1, ("test_new (test_new.New.test_new) ... FAIL\n"
                     "test_value_is_two (test_old.Old.test_value_is_two) ... ok\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new (test_new.New.test_new)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_new.py", line 6, in test_new\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 2 tests in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_new (test_new.New.test_new) ... ok\n"
                    "test_value_is_two (test_old.Old.test_value_is_two) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 2 tests in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr150": {
        "head": (0, ("test_value_is_two (tests.test_old.Old.test_value_is_two) ... ok\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "OK\n")),
        "task": (1, _RUN_SR148_TASK),
        "fix": (0, _RUN_SR157_FIX),
    },
    "sr164": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR164_TASK),
        "fix": (0, _RUN_SR164_FIX),
    },
    "sr165": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR164_TASK),
        "fix": (0, _RUN_SR164_FIX),
    },
    "sr166": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_value_is_two (tests.test_new.Old.test_value_is_two) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (tests.test_new.Old.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_new.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.000s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_value_is_two (tests.test_new.Old.test_value_is_two) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 1 test in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr168": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR168_TASK),
        "fix": (0, _RUN_SR146_FIX),
    },
    "sr169": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR169_TASK),
        "fix": (0, _RUN_SR169_FIX),
    },
    "sr170": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR169_TASK),
        "fix": (0, _RUN_SR169_FIX),
    },
    "sr175": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_new_two (tests.test_new.New.test_new_two) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_new_two (tests.test_new.New.test_new_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_new.py", line 6, in test_new_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.001s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, ("test_new_two (tests.test_new.New.test_new_two) ... ok\n"
                    "\n"
                    + _U_DASH
                    + "Ran 1 test in 0.000s\n"
                    "\n"
                    "OK\n")),
    },
    "sr176": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, ("test_value_is_two (tests.test_new.New.test_value_is_two) ... FAIL\n"
                     "\n"
                     + _U_EQ
                     + "FAIL: test_value_is_two (tests.test_new.New.test_value_is_two)\n"
                     + _U_DASH
                     + "Traceback (most recent call last):\n"
                     '  File "<holder>/tree/tests/test_old.py", line 6, in test_value_is_two\n'
                     "    self.assertEqual(mine.v, 2)\n"
                     "    ~~~~~~~~~~~~~~~~^^^^^^^^^^^\n"
                     "AssertionError: 1 != 2\n"
                     "\n"
                     + _U_DASH
                     + "Ran 1 test in 0.003s\n"
                     "\n"
                     "FAILED (failures=1)\n")),
        "fix": (0, _RUN_SR169_FIX),
    },
    "sr177": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR169_TASK),
        "fix": (0, _RUN_SR169_FIX),
    },
    "sr184": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR169_TASK),
        "fix": (0, _RUN_SR169_FIX),
    },
    "sr185": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR169_TASK),
        "fix": (0, _RUN_SR169_FIX),
    },
    "sr178": {
        "head": (5, _RUN_SR146_HEAD),
        "task": (1, _RUN_SR168_TASK),
        "fix": (0, _RUN_SR146_FIX),
    },
    "sr136": {
        "head": (1, _RUN_SR147_HEAD),
        "task": (1, _RUN_SR147_TASK),
    },
    "sr137": {
        "head": (1, _RUN_SR147_HEAD),
        "task": (1, _RUN_SR147_TASK),
    },
    # -- sh --
    "sr147": {
        "head": (1, _RUN_SR147_HEAD),
        "task": (1, _RUN_SR147_TASK),
    },
    "sr109.4": {
        "head": (1, _RUN_SR121_HEAD),
        "task": (1, _RUN_SR109_0_TASK),
    },
    # -- jest --
    "sd3": {
        "head": (1, ("No tests found, exiting with code 1\n"
                     "Run with `--passWithNoTests` to exit with code 0\n")),
        "task": (1, (" FAIL  tests/new.test.js\n"
                     "  ● mine › v is two\n"
                     "\n"
                     "    expect(received).toBe(expected) // Object.is equality\n"
                     "\n"
                     "    Expected: 2\n"
                     "    Received: 1\n"
                     "\n"
                     "Test Suites: 1 failed, 1 total\n"
                     "Tests:       1 failed, 1 total\n")),
        "fix": (0, (" PASS  tests/new.test.js\n"
                    "Test Suites: 0 failed, 1 total\n"
                    "Tests:       1 passed, 1 total\n")),
    },
    # -- sweep --
    "swc2": {
        "head": (0, _RUN_SWC2_HEAD),
        "task": (1, _RUN_SWC2_TASK),
        "fix": (1, _RUN_SWC2_TASK),
    },
    "swc8.0": {
        "head": (0, _RUN_SWC2_HEAD),
        "task": (1, _RUN_SWC2_TASK),
        "fix": (0, _RUN_SWC8_0_FIX),
    },
    "swc8.1": {
        "head": (0, _RUN_SWC2_HEAD),
        "task": (1, _RUN_SWC2_TASK),
        "fix": (0, _RUN_SWC8_0_FIX),
    },
    "swn2": {
        "head": (1, ("sweep: 2 files, 1 workers\n"
                     + "  ok      tests/test_mine.py                                         %d cases  [0.1s]\n" % (1,)
                     + "  FAILED  tests/test_new.py                                          no --selftest (every test and tool the sweep runs must carry one)  [0.1s]\n"
                     "\n"
                     "--- tests/test_new.py: no --selftest (every test and tool the sweep runs must carry one) ---\n"
                     "(no output)\n"
                     "\n"
                     "FAIL  tests/test_new.py: no --selftest (every test and tool the sweep runs must carry one)\n"
                     + _sweep_total(1, 2, 1))),
        "task": (1, ("sweep: 2 files, 1 workers\n"
                     + "  ok      tests/test_mine.py                                         %d cases  [0.1s]\n" % (1,)
                     + "  FAILED  tests/test_new.py                                          exited 1  [0.1s]\n"
                     "\n"
                     "--- tests/test_new.py: exited 1 ---\n"
                     "FAIL new1\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n"
                     + "\n"
                     "FAIL  tests/test_new.py: exited 1\n"
                     + _sweep_total(1, 2, 1))),
        "fix": (0, ("sweep: 2 files, 1 workers\n"
                    + "  ok      tests/test_mine.py                                         %d cases  [0.1s]\n" % (1,)
                    + "  ok      tests/test_new.py                                          %d cases  [0.1s]\n" % (1,)
                    + "\n"
                    + _sweep_total(2, 2, 2))),
    },
    "swn3.0": {
        "head": (1, ("sweep: 1 files, 1 workers\n"
                     "  FAILED  tests/test_new.py                                          no --selftest (every test and tool the sweep runs must carry one)  [0.1s]\n"
                     "\n"
                     "--- tests/test_new.py: no --selftest (every test and tool the sweep runs must carry one) ---\n"
                     "no contract here\n"
                     "\n"
                     "FAIL  tests/test_new.py: no --selftest (every test and tool the sweep runs must carry one)\n"
                     + _sweep_total(0, 1, 0))),
        "task": (1, ("sweep: 1 files, 1 workers\n"
                     "  FAILED  tests/test_new.py                                          exited 1  [0.1s]\n"
                     "\n"
                     "--- tests/test_new.py: exited 1 ---\n"
                     "FAIL new1\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n"
                     + "\n"
                     "FAIL  tests/test_new.py: exited 1\n"
                     + _sweep_total(0, 1, 0))),
    },
    "swn3.1": {
        "head": (1, ("sweep: 2 files, 1 workers\n"
                     "  FAILED  tests/test_new.py                                          no --selftest (every test and tool the sweep runs must carry one)  [0.1s]\n"
                     "  FAILED  tests/test_silent.py                                       no --selftest (every test and tool the sweep runs must carry one)  [0.1s]\n"
                     "\n"
                     "--- tests/test_new.py: no --selftest (every test and tool the sweep runs must carry one) ---\n"
                     "(no output)\n"
                     "\n"
                     "--- tests/test_silent.py: no --selftest (every test and tool the sweep runs must carry one) ---\n"
                     "no contract here\n"
                     "\n"
                     "FAIL  tests/test_new.py: no --selftest (every test and tool the sweep runs must carry one)\n"
                     "FAIL  tests/test_silent.py: no --selftest (every test and tool the sweep runs must carry one)\n"
                     + _sweep_total(0, 2, 0))),
        "task": (1, ("sweep: 2 files, 1 workers\n"
                     "  FAILED  tests/test_new.py                                          exited 1  [0.1s]\n"
                     + "  ok      tests/test_silent.py                                       %d cases  [0.1s]\n" % (1,)
                     + "\n"
                     "--- tests/test_new.py: exited 1 ---\n"
                     "FAIL new1\n"
                     + _TALLY % ("SELFTEST FAILED", 0, 1) + "\n"
                     + "\n"
                     "FAIL  tests/test_new.py: exited 1\n"
                     + _sweep_total(1, 2, 1))),
    },
    "swn4": {
        "head": (0, _RUN_SWN4_HEAD),
        "task": (1, ("sweep: 2 files, 1 workers\n"
                     "  FAILED  tests/test_b.py                                            exited 1  [0.1s]\n"
                     + "  ok      tests/test_mine.py                                         %d cases  [0.1s]\n" % (18,)
                     + "\n"
                     "--- tests/test_b.py: exited 1 ---\n"
                     "PASS old1\n"
                     "FAIL new1\n"
                     "FAIL new2\n"
                     + _TALLY % ("SELFTEST FAILED", 1, 3) + "\n"
                     + "\n"
                     "FAIL  tests/test_b.py: exited 1\n"
                     + _sweep_total(1, 2, 18))),
        "fix": (0, _RUN_SWN4_HEAD),
    },
}


if __name__ == "__main__":
    safe_stdio()
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "stamp-verification-stages-"))
