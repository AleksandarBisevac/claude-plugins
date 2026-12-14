#!/usr/bin/env python3
"""
The half of this plugin that writes to a repository, driven against a REAL one.

    tools/check-git-pipeline.py             # the gate
    tools/check-git-pipeline.py --keep      # ...and leave the fixture, path printed
    tools/check-git-pipeline.py --json      # machine-readable
    tools/check-git-pipeline.py --selftest  # this file's own cases

WHY THIS EXISTS. Nothing in the gate set ever created a git repository. `verify.sh`
and the CI steps it replaced between them ran the renderer, the validators, `--gate`,
the usage views and four hooks through the launcher - all of it against a manifest, a transcript or a
synthetic project directory, and none of it against a codebase with history. The
worked example under `examples/` is manifest data and rendered output: no source, no
commits, nothing to fork.

So an entire column of this product had never been executed by a gate. The commit
trail, the branch resolution, `guard-history-rewrite`'s ancestry question, the
journal's git anchor, the ledger's author - every one of them reads git, and every
one of them FAILS OPEN when git cannot be asked. That is the correct behaviour and it
is also why their absence was invisible: on a fixture with no `.git`, a check that
cannot run and a check that found nothing print the same thing.

`repair-commits.py` carries the receipt in its own source: `project_of` walks upward
for `.git` "instead of the manifest's own directory - which is what this did until it
was run against a real repo". That bug was found by a human driving the pipeline by
hand. This is that hand, in the gate set.

IT IS ALSO WHERE THE REMAINING HOOKS ARE WIRED. The steps of verify.sh's `e2e` slice
(`sh tools/verify.sh --list` prints them) drive four hooks through
`py-launch.sh` and say exactly why that is not optional - the selftests call
`decide()` directly and cannot prove the launcher, the stdin contract or the emitted
JSON. The hooks left out were `journal-writes`, `meter-usage`, `guard-history-rewrite`,
`guard-bash-writes` and `detect-plan-skip`, and the first two are the ones the
product's own adjectives rest on: "auditable" and "measurable". All five run here,
and three of them are here rather than beside the other four because their evidence
IS a repository - a ledger author from `git config`, a dirty set from
`git status --porcelain`, an ancestry question from `merge-base --is-ancestor`.
`remind-tdd.py` is wired in the `e2e` slice (its "the TDD nudge, through the
launcher" step) beside the other launcher steps rather than here, and belongs there because it needs NO repository: its evidence is its own
state file, keyed by session id. Every hook `hooks.json` registers is therefore
driven through the launcher by one side or the other, and none is a remainder.

WHAT THIS DOES NOT COVER, AND IT IS SAID HERE RATHER THAN IMPLIED. The pipeline has
two halves. The deterministic half is commands and hooks, and it is what runs below.
The other half is Claude - the explorer, the executor, the reviewer - and no gate can
drive it: there is no fixture that makes a model's output reproducible, and a check
that pretended otherwise would be asserting the shape of a prompt. A green run here
says the machinery around the model works on a real repository. It says nothing about
the model.

THE FIXTURE IS ISOLATED FROM THE MACHINE'S GIT, deliberately and by more than one
variable. `git config user.name` falls back to `~/.gitconfig`, so a fixture that only
sets a repo-local identity still answers with whoever is running the gate - measured
here, `resolve-branch` composed a branch carrying the developer's initials and the
case would have passed for the wrong reason, then failed on a runner with no identity
at all. Every lookup that could reach outside the fixture is pinned: the global and
system config files, `HOME` and its Windows spellings, and the session id the journal
puts in its own filenames.

Exit codes: 0 every check passed - 1 a check failed, or the fixture could not be
built, or nothing ran - 2 usage error.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

# The path bootstrap, adapted: this file lives in tools/, outside scripts/, so the
# anchor is found by the known layout rather than by walking up for `_output.py`.
# Same shape as `tools/bench-hooks.py`, and for the same reason.
_here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_here)
_scripts = os.path.join(REPO, "plugins", "audit", "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)

import _output  # noqa: E402

_output.install_path()

HOOKS_DIR = os.path.join(REPO, "plugins", "audit", "hooks")
SCRIPTS_DIR = _scripts
def _sh_arg(path):
    """A path as a POSIX shell is handed one: "/" separators, on every platform.

    `py-launch.sh` finds its own directory by splitting `$0` on "/" - the only
    separator a POSIX shell has. `hooks.json` always spells the launcher with one,
    because it interpolates `${CLAUDE_PLUGIN_ROOT}/hooks/py-launch.sh`. A native
    Windows path has none, so the launcher would fall back to `.` and resolve every
    hook against the CALLER's directory instead of its own - which is the fixture
    root here, where no hook exists. The failure is silent in the sense that
    matters: each hook exits nonzero without deciding, and a runner reading
    "no decision" as "the guard allowed it" would call the whole pipeline green.

    Backslashes are replaced UNCONDITIONALLY rather than only `os.sep`. With
    `os.sep` this function is the identity on POSIX, so the case below could not
    ask it anything and would be green here whatever the body did - which is the
    shape of a check that only ever fails on the platform nobody runs locally.
    The same trade every `_config.slashed()` call in `hooks/` already takes.
    """
    return path.replace("\\", "/")


LAUNCHER = _sh_arg(os.path.join(HOOKS_DIR, "py-launch.sh"))

# The fixture's identity. A name whose initials are unambiguous, and a domain that
# can never resolve: `.invalid` is reserved for exactly this by RFC 2606, so no
# machine anywhere can be tricked into contacting it.
FIXTURE_NAME = "Ada Lovelace"
FIXTURE_EMAIL = "ada@example.invalid"
FIXTURE_INITIALS = "al"
FIXTURE_BRANCH = "main"

# The one source file the fixture's task names. Not a `.py`: every python-module
# basename written under `tools/` has to name a file that exists
# (`_refs.tool_basename_drift()`), and a fixture's invented name would be a
# violation of it. A `.ts` is also what the starter manifest's example task uses.
FIXTURE_SRC = "src/cart.ts"

MANIFEST_REL = "docs/audit/audit-plan.json"

# A SHA that is 40 legal hex characters and names nothing. Assembled rather than
# written so it cannot be mistaken for a real commit anybody could look up.
ABSENT_SHA = "0" * 40


# --- the fixture --------------------------------------------------------------
def fixture_env(root):
    """The environment every subprocess in this run gets.

    PINNED, NOT INHERITED, and the list is the argument. `git config user.name`
    reads the repo, then `~/.gitconfig`, then `/etc/gitconfig`; the journal names
    its files after `$CLAUDE_CODE_SESSION_ID` when that is set. Leave any of them
    ambient and a case passes on the machine that wrote it because of a value that
    machine happened to have - which is not a passing case, it is an unasked
    question with a tick beside it.

    `GIT_CONFIG_GLOBAL`/`GIT_CONFIG_SYSTEM` point at a path inside the fixture that
    is never created: git reads a missing config file as an empty one. `HOME` and
    the two Windows spellings are set as well, because those variables are what an
    older git consults and this runs on both CI platforms.
    """
    env = dict(os.environ)
    nowhere = os.path.join(root, "no-such-gitconfig")
    env.update({
        "HOME": root,
        "USERPROFILE": root,
        "GIT_CONFIG_GLOBAL": nowhere,
        "GIT_CONFIG_SYSTEM": nowhere,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": FIXTURE_NAME,
        "GIT_AUTHOR_EMAIL": FIXTURE_EMAIL,
        "GIT_COMMITTER_NAME": FIXTURE_NAME,
        "GIT_COMMITTER_EMAIL": FIXTURE_EMAIL,
        "CLAUDE_PROJECT_DIR": root,
    })
    # Not set to a fixture value - REMOVED. The journal embeds this id in its own
    # filenames, and a run that inherited the developer's would produce a different
    # tree from a run on CI.
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    return env


def run(argv, cwd, env, stdin=None):
    """`(returncode, output)` for one subprocess. stdout and stderr, in order.

    Output is kept on a NON-ZERO exit, which is the whole reason this is a helper:
    every command driven here - the validators, `--gate`, `repair-commits` in report
    mode - exits non-zero BY DESIGN and writes its answer to stdout. A runner that
    returned stderr alone on failure would throw away the thing being asserted.
    """
    try:
        out = subprocess.run(argv, cwd=cwd, env=env,
                             input=stdin.encode("utf-8") if stdin else None,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             timeout=120)
    except Exception as exc:
        return None, "could not be run: %s" % (exc,)
    return out.returncode, out.stdout.decode("utf-8", "replace")


def git(fx, *args):
    """`(returncode, output)` for one git command inside the fixture."""
    return run([fx["git"]] + list(args), fx["root"], fx["env"])


def git_old(fx, *args):
    """`git` with the commit dated in the past - a commit that EXISTED before the call
    a check brackets, as the history a merge or rebase brings in really does. The
    journal hook tells such a commit from one the call made by that date."""
    env = dict(fx["env"], GIT_COMMITTER_DATE="2020-01-01T00:00:00+0000",
               GIT_AUTHOR_DATE="2020-01-01T00:00:00+0000")
    return run([fx["git"]] + list(args), fx["root"], env)


def script(fx, name, *args):
    """Run one of the plugin's commands, resolved by basename under `scripts/`."""
    path = _resolve_script(name)
    if path is None:
        return None, "no script named %r under scripts/" % (name,)
    return run([sys.executable, path] + list(args), fx["root"], fx["env"])


def _resolve_script(name):
    """Full path of a `scripts/` command by basename, or None.

    By basename because the folders under `scripts/` are labels and not namespaces -
    the same resolution `_loader` and `hooks/_config.find_script()` use, so a command
    moved into another domain directory does not break this file.
    """
    for rel, path in _output.py_files(SCRIPTS_DIR):
        if os.path.basename(rel) == name:
            return path
    return None


def hook(fx, name, mode, payload):
    """Drive one hook THROUGH `py-launch.sh`, exactly as `hooks.json` does.

    Not `python3 hooks/<name>`: the launcher, the stdin contract and the emitted
    JSON shape are precisely what a selftest calling `decide()` cannot prove, which
    is what the launcher steps of verify.sh's `e2e` slice say about themselves.
    """
    return run([fx["sh"], LAUNCHER, name, mode], fx["root"], fx["env"],
               stdin=json.dumps(payload))


def manifest_body(commit=None, task_status="in_progress", completed=None):
    """The fixture's manifest. Small, and valid against `_manifest_rules`.

    A template with a `{initials}` placeholder on purpose: the legacy
    `meta.branchPrefix` shape has nowhere for an identity to land, so a fixture
    using it could not tell a branch composed from the repo's git identity from one
    composed without it.
    """
    return {
        "meta": {
            "version": 2, "repo": "git-fixture",
            "title": "a real repository, for the gate set",
            "developmentBranch": FIXTURE_BRANCH,
            "branch": {"template": "{type}/{initials}/{phase}-{slug}",
                       "defaultType": "feature", "types": ["feature", "fix"]},
            "buildCommands": {},
        },
        "phases": [{
            "id": "P1", "title": "phase", "status": "in_progress",
            "blockedBy": [], "testGate": [],
            "tasks": [{
                "id": "P1.1", "title": "task", "status": task_status,
                "files": [FIXTURE_SRC], "blockedBy": [], "dependsOn": [],
                "commit": commit, "attempts": 1, "maxAttempts": 3,
                # A finished task carries the moment it finished, as
                # `audit-task done` writes it - the journal's record of a
                # completion is keyed by it.
                "completedAt": (completed or "2026-01-01T00:00:00Z")
                if task_status == "done" else None,
            }],
        }],
        "fileIndex": {FIXTURE_SRC: ["P1.1"]},
        "bugs": [], "proposals": [],
    }


def write_manifest(fx, body):
    path = os.path.join(fx["root"], MANIFEST_REL)
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(body, indent=1, sort_keys=True))


def read_manifest(fx):
    path = os.path.join(fx["root"], MANIFEST_REL)
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


# The names `py-launch.sh` tries, in its order. Copied from its `for py in ...` line
# because the launcher is shell and cannot be imported; case k16 in the selftest
# below holds the two together.
LAUNCHER_INTERPRETERS = ("python3", "python", "py")


def interpreter_problem(env, cwd):
    """None when a Python the launcher could pick runs, else the sentence saying why not.

    Every hook check goes through `py-launch.sh`, which resolves its interpreter from
    PATH - not the one running this file. A `python3` that resolves but cannot run (a
    Store shim, a dangling symlink, a half-removed install) makes the launcher print
    its "cannot run" prompt or stay silent, and the checks that read a decision or a
    journal row then fail one by one with `decision='ask'` or `rows=0`: red rows in
    bulk, none of which says the interpreter is the fault. This asks the question once,
    first, and names each candidate.

    The probe is stricter than the launcher's own `-c ''`: it must PRINT something. The
    launcher cannot tell an interpreter that exits 0 without running from one that ran
    (its header says so), and a gate that took silence for a working interpreter would
    be the one place that blindness is not allowed.
    """
    seen = []
    for name in LAUNCHER_INTERPRETERS:
        found = shutil.which(name, path=env.get("PATH"))
        if not found:
            seen.append("%s: not on PATH" % name)
            continue
        code, out = run([found, "-c", "import sys; sys.stdout.write('ran')"],
                        cwd, env)
        if code == 0 and (out or "").strip() == "ran":
            return None
        seen.append("%s (%s): %s" % (
            name, found,
            "exit %s, output %r" % (code, (out or "").strip()[:80])))
    return ("no Python interpreter that `py-launch.sh` could pick will run - %s. "
            "The hook checks drive the launcher, so every one of them would fail "
            "without naming the interpreter; repair or remove the broken one "
            "first" % "; ".join(seen))


def build_fixture(root):
    """A real git repository with source, a commit and a branch.

    `{"root", "head", "git", "sh", "env", "problem"}` - and `problem` is set instead
    of raising, because a half-built fixture must never be handed to the checks. A
    check run against a repository whose first commit failed would report the
    plugin as broken, and the finding would name the wrong thing entirely.

    Every git call's exit code is read. `git init` followed by
    `symbolic-ref HEAD` rather than `init -b`: the flag arrived in git 2.28 and the
    branch name is asserted below, so buying it with a version floor would be a
    version floor bought for a fixture.
    """
    git_bin = shutil.which("git")
    sh_bin = shutil.which("sh")
    if not git_bin:
        return {"problem": "git is not on PATH, so the half of the pipeline that "
                           "writes to a repository cannot be exercised at all - "
                           "reported rather than skipped"}
    if not sh_bin:
        return {"problem": "no POSIX sh on PATH, so `py-launch.sh` cannot be "
                           "driven - the hook wiring is what this proves, and "
                           "unproven is not the same answer as proven"}
    fx = {"root": root, "git": git_bin, "sh": sh_bin, "env": fixture_env(root),
          "head": None, "problem": None}
    broken = interpreter_problem(fx["env"], root)
    if broken:
        return {"problem": broken}

    for rel in ("src", "docs/audit"):
        os.makedirs(os.path.join(root, rel.replace("/", os.sep)))
    with io.open(os.path.join(root, FIXTURE_SRC.replace("/", os.sep)), "w",
                 encoding="utf-8") as fh:
        fh.write("export const cart = 1;\n")
    write_manifest(fx, manifest_body())

    steps = (
        ("init", ("init", "-q")),
        # The default branch, without depending on `init -b`.
        ("branch", ("symbolic-ref", "HEAD", "refs/heads/" + FIXTURE_BRANCH)),
        # Line endings pinned: on Windows an autocrlf checkout commits LF while the
        # working file is CRLF, and the journal's git anchor compares BYTES.
        ("autocrlf", ("config", "core.autocrlf", "false")),
        ("name", ("config", "user.name", FIXTURE_NAME)),
        ("email", ("config", "user.email", FIXTURE_EMAIL)),
        ("add", ("add", "-A")),
        ("commit", ("commit", "-q", "-m", "seed the fixture")),
    )
    for label, args in steps:
        code, out = git(fx, *args)
        if code != 0:
            return {"problem": "building the fixture failed at `git %s`: %s"
                               % (label, (out or "").strip()[:300])}
    code, out = git(fx, "rev-parse", "HEAD")
    if code != 0 or not out.strip():
        return {"problem": "the fixture has no HEAD after its first commit, so "
                           "there is no history to fork: %s" % (out or "").strip()}
    fx["head"] = out.strip()
    # g8-g10 exercise the per-call recorder, which records only with
    # journal.enabled true. Written after the seed commit and left out of it:
    # g15 grades that commit's scope, and a config it carried is a breach.
    os.makedirs(os.path.join(root, ".claude"))
    with io.open(os.path.join(root, ".claude", "audit.config.json"), "w",
                 encoding="utf-8") as fh:
        fh.write(u'{"journal": {"enabled": true}}\n')
    return fx


# --- the checks ---------------------------------------------------------------
# Each takes the fixture and returns `(ok, detail)`. `detail` is printed on a
# failure AND recorded on a pass, so a green run still shows what it saw - a check
# whose evidence is invisible on success is a check nobody can audit later.
def check_branch_identity(fx):
    """`resolve-branch.py` reads the repository's git identity."""
    code, out = script(fx, "resolve-branch.py", MANIFEST_REL, "--phase", "P1",
                       "--json")
    if code != 0:
        return False, "exit %r: %s" % (code, out.strip()[:300])
    try:
        ans = json.loads(out)
    except Exception as exc:
        return False, "output is not JSON (%s): %s" % (exc, out.strip()[:200])
    want = "feature/%s/p1-phase" % FIXTURE_INITIALS
    ok = (ans.get("initialsSource") == "git user.name"
          and ans.get("branch") == want
          and ans.get("parent") == FIXTURE_BRANCH)
    return ok, ("initialsSource=%r branch=%r parent=%r (wanted branch %r)"
                % (ans.get("initialsSource"), ans.get("branch"),
                   ans.get("parent"), want))


def check_trail_resolves(fx):
    """A recorded commit that really exists is reported as resolving."""
    write_manifest(fx, manifest_body(commit=fx["head"]))
    code, out = script(fx, "repair-commits.py", MANIFEST_REL, "--json")
    if code != 0:
        return False, "exit %r: %s" % (code, out.strip()[:300])
    try:
        ans = json.loads(out)
    except Exception as exc:
        return False, "output is not JSON (%s): %s" % (exc, out.strip()[:200])
    ok = (ans.get("recorded") == 1 and ans.get("lost") == []
          and ans.get("unchecked") == [])
    return ok, ("recorded=%r lost=%r unchecked=%r"
                % (ans.get("recorded"), ans.get("lost"), ans.get("unchecked")))


def check_trail_missing(fx):
    """A fabricated SHA is `missing` and not `unchecked`.

    THE DISTINCTION IS THE POINT. `unchecked` is what a shallow clone produces -
    git was asked and could not answer past the graft boundary - and folding the
    two together is a real failure class: the doctor's remedy for `missing` NULLS the
    recorded SHAs, so a clone that could not answer would have destroyed a trail
    that was intact. A repository this gate creates itself is never shallow, so
    `missing` is the answer that proves the accusation path is reachable at all.
    """
    write_manifest(fx, manifest_body(commit=ABSENT_SHA))
    code, out = script(fx, "repair-commits.py", MANIFEST_REL, "--json")
    if code != 1:
        return False, "expected exit 1 in report mode, got %r: %s" % (
            code, out.strip()[:300])
    try:
        ans = json.loads(out)
    except Exception as exc:
        return False, "output is not JSON (%s): %s" % (exc, out.strip()[:200])
    missing = [r.get("taskId") for r in ans.get("missing") or []]
    ok = (missing == ["P1.1"] and ans.get("unchecked") == []
          and ans.get("unreachable") == [])
    return ok, ("missing=%r unreachable=%r unchecked=%r"
                % (missing, ans.get("unreachable"), ans.get("unchecked")))


def check_trail_repair(fx):
    """`--apply` clears the SHA and leaves a journal row saying what was lost."""
    code, out = script(fx, "repair-commits.py", MANIFEST_REL, "--apply")
    if code != 0:
        return False, "exit %r: %s" % (code, out.strip()[:300])
    body = read_manifest(fx)
    cleared = body and body["phases"][0]["tasks"][0].get("commit") is None
    rows = journal_rows(fx)
    repaired = [r for r in rows if r.get("action") == "trail.repair"]
    was = [c.get("from") for r in repaired
           for c in ((r.get("details") or {}).get("changes") or [])]
    ok = bool(cleared) and len(repaired) == 1 and was == [ABSENT_SHA]
    return ok, ("commit cleared=%r trail.repair rows=%d, recording from=%r"
                % (cleared, len(repaired), was))


def check_rewrite_allows_plain_reset(fx):
    """`git reset --hard` with NO ref is allowed while a SHA is recorded.

    THE SECOND-DIRECTION CASE, and the one that decides whether this guard survives
    contact with a human. A guard that refused every `reset --hard` would fire on
    abandoning a botched task attempt - correct work - and a guard that fires on
    correct work gets switched off, after which it protects nothing. The guard's own
    docstring says so; nothing ran it against a repository to find out.
    """
    write_manifest(fx, manifest_body(commit=fx["head"]))
    code, out = hook(fx, "guard-history-rewrite.py", "ask", bash_payload(
        fx, "git reset --hard"))
    ok = code == 0 and out.strip() == ""
    return ok, "exit %r, output %r" % (code, out.strip()[:200])


def check_rewrite_denies_orphaning_reset(fx):
    """A reset that orphans the recorded tip is refused, naming the task.

    Needs TWO commits and a real ancestry question - `merge-base --is-ancestor` -
    which is precisely what no fixture in the gate set could ask.
    """
    code, _out = git(fx, "commit", "-q", "--allow-empty", "-m", "a second commit")
    if code != 0:
        return False, "the fixture could not take a second commit"
    code, out = git(fx, "rev-parse", "HEAD")
    if code != 0:
        return False, "the fixture has no new HEAD"
    write_manifest(fx, manifest_body(commit=out.strip()))
    code, out = hook(fx, "guard-history-rewrite.py", "ask", bash_payload(
        fx, "git reset --hard HEAD~1"))
    decision, reason = decision_of(out)
    ok = code == 0 and decision == "deny" and "P1.1" in (reason or "")
    return ok, "exit %r decision=%r reason=%r" % (code, decision,
                                                  (reason or "")[:160])


def check_rewrite_denies_force_push(fx):
    """A force-push is refused while any SHA is recorded."""
    code, out = hook(fx, "guard-history-rewrite.py", "ask", bash_payload(
        fx, "git push --force origin " + FIXTURE_BRANCH))
    decision, reason = decision_of(out)
    ok = code == 0 and decision == "deny"
    return ok, "exit %r decision=%r reason=%r" % (code, decision,
                                                  (reason or "")[:160])


def check_journal_default_records_light_row(fx):
    """`journal-writes.py` through the launcher under the DEFAULT config: the same
    two passes and the same edit leave one light `manifest.edit` row - its
    `stateHash`, no field diff - and no pre-image file.

    The fixture's config turns per-call recording on for the checks after this
    one; it is set aside here so the hook reads what a project that never wrote
    the key reads, and put back under `finally`."""
    cfg = os.path.join(fx["root"], ".claude", "audit.config.json")
    aside = cfg + ".aside"
    state = os.path.join(fx["root"], ".claude", "state")
    reset_journal(fx)
    os.replace(cfg, aside)
    try:
        write_manifest(fx, manifest_body(task_status="in_progress"))
        target = os.path.join(fx["root"], MANIFEST_REL.replace("/", os.sep))
        codes = [hook(fx, "journal-writes.py", "open",
                      edit_payload(fx, target, "PreToolUse"))[0]]
        write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
        codes.append(hook(fx, "journal-writes.py", "open",
                          edit_payload(fx, target, "PostToolUse"))[0])
        slots = sorted(n for n in (os.listdir(state) if os.path.isdir(state)
                                   else [])
                       if n.startswith("journal-preimage-"))
        rows = journal_rows(fx)
    finally:
        os.replace(aside, cfg)
    shapes = [(r.get("action"), sorted(r.get("details") or {}),
               (r.get("details") or {}).get("mode"), bool(r.get("stateHash")))
              for r in rows]
    ok = (codes == [0, 0] and slots == []
          and shapes == [("manifest.edit", ["basis", "mode"], "light", True)])
    return ok, "exits %r, rows %r, pre-images %r" % (codes, shapes, slots)


def check_journal_wiring(fx):
    """`journal-writes.py` through the launcher: both passes, and the chained rows.

    Two hooks carry the product's own adjectives - this one is "auditable" -
    and neither was driven through `py-launch.sh` by anything. The Pre pass caches
    the manifest's bytes and the Post pass diffs them, so a hook whose wiring was
    broken in either direction would simply write nothing, which is what a hook that
    is not registered also does.
    """
    reset_journal(fx)
    write_manifest(fx, manifest_body(task_status="in_progress"))
    target = os.path.join(fx["root"], MANIFEST_REL.replace("/", os.sep))
    code, out = hook(fx, "journal-writes.py", "open",
                     edit_payload(fx, target, "PreToolUse"))
    if code != 0:
        return False, "the Pre pass exited %r: %s" % (code, out.strip()[:200])
    # The edit the two passes bracket. This is the orchestrator's job in a real
    # run, and the row's content is a diff of before and after - so the fixture has
    # to actually change the file between them.
    write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
    code, out = hook(fx, "journal-writes.py", "open",
                     edit_payload(fx, target, "PostToolUse"))
    if code != 0:
        return False, "the Post pass exited %r: %s" % (code, out.strip()[:200])
    rows = journal_rows(fx)
    actions = [r.get("action") for r in rows]
    recorded = [r.get("summary") for r in rows if r.get("action") == "task.commit"]
    ok = (actions == ["manifest.edit", "task.complete", "task.commit"]
          and len(recorded) == 1 and fx["head"][:12] in (recorded[0] or ""))
    return ok, "actions=%r task.commit summary=%r" % (actions, recorded)


def _bash_round(fx, command, act):
    """One Bash call bracketed by the hook's two passes, as the harness runs it:
    Pre seeds the baseline, `act` is the call, Post derives the rows."""
    # A SESSION OF ITS OWN: the sweep lane seeds a baseline only when the session
    # has no slot yet, and the other checks share "git-fixture" - so a shared id
    # would diff against whatever state an earlier check left, not against this
    # call's starting point.
    _bash_round.n = getattr(_bash_round, "n", 0) + 1
    pre = dict(bash_payload(fx, command), session_id="round-%d" % _bash_round.n)
    code, out = hook(fx, "journal-writes.py", "open", pre)
    if code != 0:
        return None, "the Pre pass exited %r: %s" % (code, out.strip()[:200])
    act()
    post = dict(pre, hook_event_name="PostToolUse")
    code, out = hook(fx, "journal-writes.py", "open", post)
    if code != 0:
        return None, "the Post pass exited %r: %s" % (code, out.strip()[:200])
    return journal_rows(fx), ""


def _completions(rows):
    """The task.complete rows, and what the manifest.edit rows said they withheld."""
    done = [r for r in rows if r.get("action") == "task.complete"]
    held = [r for r in rows if r.get("action") == "manifest.edit"
            and "not repeated" in (r.get("summary") or "")]
    return done, held


def _open_task(fx):
    write_manifest(fx, manifest_body(task_status="in_progress"))
    git(fx, "add", "-A")
    git_old(fx, "commit", "-q", "-m", "fixture: the task open")
    return git(fx, "rev-parse", "HEAD")[1].strip()


def _finish_recorded_on(fx, branch, base):
    """The task finished on `branch`, RECORDED there by the hook the way a phase
    run records it, and the journal committed with the work - which is what a
    merge then brings in. Back on the fixture branch afterwards."""
    git(fx, "checkout", "-q", "-b", branch)
    rows, why = _bash_round(fx, "audit-task done (on the branch)", lambda: write_manifest(
        fx, manifest_body(commit=base, task_status="done")))
    if rows is None:
        return why
    git(fx, "add", "-A")
    git_old(fx, "commit", "-q", "-m", "the task finished and recorded on its branch")
    git(fx, "checkout", "-q", FIXTURE_BRANCH)
    return ""


def _land_and_count(fx, command, act):
    """(ok, detail) for a call that brings the recorded completion in: exactly ONE
    task.complete in the whole trail afterwards - the branch's - and the call's own
    row saying it did not repeat it."""
    rows, why = _bash_round(fx, command, act)
    if rows is None:
        return False, why
    done, held = _completions(rows)
    return (len(done) == 1 and len(held) == 1), (
        "task.complete rows=%d, rows that withheld one=%d; actions=%r"
        % (len(done), len(held), [r.get("action") for r in rows][-6:]))


def _derive_and_count(fx, command, act):
    """(ok, detail) for a call that makes the completion itself: exactly one
    task.complete, derived by this call, and nothing withheld."""
    rows, why = _bash_round(fx, command, act)
    if rows is None:
        return False, why
    done, held = _completions(rows)
    return (len(done) == 1 and not held), (
        "task.complete rows=%d, rows that withheld one=%d; actions=%r"
        % (len(done), len(held), [r.get("action") for r in rows]))


def _cleanup(fx, found, *branches, files=()):
    git(fx, "merge", "--abort")
    git(fx, "rebase", "--abort")
    git(fx, "cherry-pick", "--abort")
    git(fx, "checkout", "-q", "-f", FIXTURE_BRANCH)
    git(fx, "reset", "--hard", "-q", found)
    for b in branches:
        git(fx, "branch", "-D", b)
    for name in files:
        path = os.path.join(fx["root"], name)
        if os.path.exists(path):
            os.remove(path)
    reset_journal(fx)


def _write_file(fx, name, text):
    with io.open(os.path.join(fx["root"], name), "w", encoding="utf-8") as fh:
        fh.write(text)


# --- a completion that ARRIVED is not recorded twice -----------------------------
# The sweep lane diffs the plan whenever a Bash call moves it, and a merge moves it
# by the whole of another branch's history. What says whether a completion was
# already recorded is the trail the merge brings in with it, so every case below
# records the completion on its branch first, as a phase run does.

def check_journal_merge_derives_no_second_completion(fx):
    """A fast-forward merge brings the branch's recorded completion in."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    branch = "feature/finished-elsewhere"
    try:
        base = _open_task(fx)
        reset_journal(fx)
        why = _finish_recorded_on(fx, branch, base)
        if why:
            return False, why
        return _land_and_count(fx, "git merge --ff-only " + branch,
                               lambda: git(fx, "merge", "-q", "--ff-only", branch))
    finally:
        _cleanup(fx, found, branch)


def check_journal_true_merge_derives_no_second_completion(fx):
    """...and so does a merge that makes a merge commit."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    branch = "feature/finished-true-merge"
    try:
        base = _open_task(fx)
        reset_journal(fx)
        why = _finish_recorded_on(fx, branch, base)
        if why:
            return False, why
        _write_file(fx, "parent.txt", "parent moved\n")
        git(fx, "add", "parent.txt")
        git_old(fx, "commit", "-q", "-m", "the parent moves on")
        return _land_and_count(fx, "git merge --no-ff " + branch,
                               lambda: git(fx, "merge", "-q", "--no-ff", "--no-edit",
                                           branch))
    finally:
        _cleanup(fx, found, branch, files=("parent.txt",))


def check_journal_conflicted_merge_derives_no_second_completion(fx):
    """...and a merge that stops on a conflict in another file, the measured shape."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    branch = "feature/finished-and-conflicting"
    try:
        _write_file(fx, "side.txt", "base\n")
        base = _open_task(fx)
        reset_journal(fx)
        git(fx, "checkout", "-q", "-b", branch)
        _write_file(fx, "side.txt", "branch\n")
        git(fx, "checkout", "-q", FIXTURE_BRANCH)
        git(fx, "branch", "-D", branch)
        why = _finish_recorded_on(fx, branch, base)
        if why:
            return False, why
        git(fx, "checkout", "-q", branch)
        _write_file(fx, "side.txt", "branch\n")
        git(fx, "add", "side.txt")
        git_old(fx, "commit", "-q", "-m", "the branch moved the same file")
        git(fx, "checkout", "-q", FIXTURE_BRANCH)
        _write_file(fx, "side.txt", "parent\n")
        git(fx, "add", "side.txt")
        git_old(fx, "commit", "-q", "-m", "the parent moved the same file")
        return _land_and_count(fx, "git merge " + branch,
                               lambda: git(fx, "merge", "-q", "--no-edit", branch))
    finally:
        _cleanup(fx, found, branch, files=("side.txt",))


def check_journal_rebase_onto_finished_upstream_derives_none(fx):
    """...and a rebase - here `pull --rebase -q`, flags and all - onto an upstream
    that finished and recorded the task."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    upstream, mine = "feature/finished-upstream", "feature/mine-to-rebase"
    try:
        base = _open_task(fx)
        reset_journal(fx)
        why = _finish_recorded_on(fx, upstream, base)
        if why:
            return False, why
        git(fx, "checkout", "-q", "-b", mine)
        _write_file(fx, "mine.txt", "my own work\n")
        git(fx, "add", "mine.txt")
        git_old(fx, "commit", "-q", "-m", "work of my own")
        return _land_and_count(fx, "git pull --rebase -q . " + upstream,
                               lambda: git(fx, "pull", "--rebase", "-q", ".", upstream))
    finally:
        _cleanup(fx, found, upstream, mine, files=("mine.txt",))


# --- a completion MADE in the call is always recorded ----------------------------

def check_journal_local_commit_still_derives(fx):
    """A completion made and committed in one call - a commit brings nothing in."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    try:
        _open_task(fx)
        reset_journal(fx)

        def act():
            write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
            git(fx, "add", "-A")
            git(fx, "commit", "-q", "-m", "finish the task here")
        return _derive_and_count(fx, "audit-task done && git commit", act)
    finally:
        _cleanup(fx, found)


def check_journal_backdated_commit_still_derives(fx):
    """...even when that commit is DATED in the past - `--committer-date-is-author-
    date`, a pinned GIT_COMMITTER_DATE: when a commit says it was made is not
    whether its completion was recorded."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    try:
        _open_task(fx)
        reset_journal(fx)

        def act():
            write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
            git(fx, "add", "-A")
            git_old(fx, "commit", "-q", "-m", "finish the task, backdated")
        return _derive_and_count(fx, "audit-task done && git commit (backdated)", act)
    finally:
        _cleanup(fx, found)


def check_journal_commit_then_rebase_still_derives(fx):
    """...and when the same call then rebases it onto an upstream that moved."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    feature = "feature/finish-and-rebase"
    try:
        _open_task(fx)
        git(fx, "branch", feature)
        _write_file(fx, "upstream.txt", "upstream moved\n")
        git(fx, "add", "upstream.txt")
        git_old(fx, "commit", "-q", "-m", "upstream moves on")
        git(fx, "checkout", "-q", feature)
        reset_journal(fx)

        def act():
            write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
            git(fx, "add", "-A")
            git(fx, "commit", "-q", "-m", "finish the task")
            git(fx, "rebase", "-q", FIXTURE_BRANCH)
        return _derive_and_count(fx, "git commit && git rebase", act)
    finally:
        _cleanup(fx, found, feature, files=("upstream.txt",))


def check_journal_unrelated_old_completion_still_derives(fx):
    """...and when a merged branch brings in the RECORD of an old, unrelated
    completion of the same task: a different record, so this call's own is not
    taken for it. The branch recorded the task done long ago and reopened it."""
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    other = "feature/stale-completion"
    try:
        base = _open_task(fx)
        reset_journal(fx)
        git(fx, "checkout", "-q", "-b", other)
        rows, why = _bash_round(fx, "audit-task done (long ago)", lambda: write_manifest(
            fx, manifest_body(commit=base, task_status="done",
                              completed="2020-01-01T00:00:00Z")))
        if rows is None:
            return False, why
        write_manifest(fx, manifest_body(task_status="in_progress"))
        git(fx, "add", "-A")
        git_old(fx, "commit", "-q", "-m", "done long ago, recorded, then reopened")
        git(fx, "checkout", "-q", FIXTURE_BRANCH)

        def act():
            write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
            git(fx, "add", "-A")
            git(fx, "commit", "-q", "-m", "finish the task here")
            git(fx, "merge", "-q", "--no-edit", other)
        rows, why = _bash_round(fx, "git commit && git merge", act)
        if rows is None:
            return False, why
        done, held = _completions(rows)
        mine = [r for r in done
                if (r.get("details") or {}).get("completedAt") != "2020-01-01T00:00:00Z"]
        return (len(mine) == 1 and not held), (
            "this call's task.complete rows=%d, rows that withheld one=%d; all "
            "task.complete=%d" % (len(mine), len(held), len(done)))
    finally:
        _cleanup(fx, found, other)


def check_journal_anchor_holds(fx):
    """Committing the journal does not itself produce a finding.

    THE SECOND-DIRECTION CASE FOR `check_journal_anchor_fires`, and it is narrower
    than it first looks - said here because a label that overclaims is worse than a
    check that is narrow. `verify()` runs ONE porcelain over the journal directory
    and pays the per-file anchor only for files that are tracked AND dirty; a clean
    committed file is byte-identical to HEAD, so the prefix holds trivially and
    `_git_anchor_finding` is never reached. What this proves is that the batching
    keeps a clean committed journal green - which is the failure a guard that fired
    on every commit would have, and the one that gets a check switched off.
    """
    for args in (("add", "-A"), ("commit", "-q", "-m", "commit the journal")):
        code, out = git(fx, *args)
        if code != 0:
            return False, "could not commit the journal: %s" % (out or "")[:200]
    code, out = script(fx, "audit-journal.py", "verify", "--project", ".")
    ok = code == 0 and "chain cleanly" in out
    return ok, "exit %r: %s" % (code, out.strip()[:200])


def check_journal_anchor_fires(fx):
    """Removing a COMMITTED row is caught by the git anchor, and only by it.

    The forgery this anchor exists for is "rewrite the file and recompute every
    hash", which the chain alone cannot see. Truncating a committed row is the
    cheapest way to break the anchor WITHOUT breaking the chain: the rows that
    remain still hash to their predecessors, so exactly one finding should come
    back and it should be the anchor. Counting them is the assertion - a mutation
    that broke both would pass a check that only looked for the word.

    Unreachable outside a real repository: `_git_anchor_finding` fails open on "not
    a repository" and on "untracked", so on every fixture the gate set had before
    this one it returned None and the check was invisible.
    """
    path = journal_files(fx)[:1]
    if not path:
        return False, "the fixture has no journal file to tamper with"
    lines = io.open(path[0], encoding="utf-8").read().splitlines()
    if len(lines) < 2:
        return False, "the journal has too few rows to truncate one meaningfully"
    try:
        with io.open(path[0], "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[:-1]) + "\n")
        code, out = script(fx, "audit-journal.py", "verify", "--project", ".")
    finally:
        # Put it back whatever happened. This is the only check that damages the
        # fixture on purpose, and the ones after it read the same tree - a raise
        # between the two writes would hand them a journal this check broke and
        # they would report the plugin for it.
        with io.open(path[0], "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    findings = [ln for ln in out.splitlines() if ln.startswith("FINDING:")]
    anchored = [ln for ln in findings if "committed past changed" in ln]
    ok = code == 1 and len(findings) == 1 and len(anchored) == 1
    return ok, ("exit %r, %d finding(s): %s"
                % (code, len(findings),
                   _output.some_of(findings, render=repr)))


def check_journal_anchor_answers(fx):
    """A tree the anchor CAN read is reported as read - nothing left unanchored.

    THE SECOND DIRECTION FOR THE THIRD ANSWER, and the one that decides whether
    it can ship. `could-not-ask` exists so a bug inside the anchor cannot look
    like a clean file; the cost of getting it wrong is the opposite claim - a run
    announcing it could not look at a repository it read perfectly well - and a
    report that says that about a healthy tree is a report people stop reading.
    Every journal file here is tracked and committed by the check before it, so
    every one of them has to come back as a question that was PUT.

    Unreachable outside a real repository: with no `.git` every file is honestly
    unanchored, which is the state this check cannot tell a bug from.
    """
    code, out = script(fx, "audit-journal.py", "verify", "--project", ".",
                       "--json")
    try:
        rep = (json.loads(out) or {}).get("journal") or {}
    except ValueError:
        return False, "verify --json did not parse: %s" % (out.strip()[:200],)
    files = rep.get("files") or []
    states = sorted(set(f.get("anchor") for f in files))
    unanchored = rep.get("unanchored")
    ok = (code == 0 and files != [] and (unanchored or []) == []
          and states == ["asked"])
    return ok, ("exit %r, %d file(s), states %r, unanchored %r"
                % (code, len(files), states, unanchored))


def check_journal_anchor_pointer(fx):
    """The command the anchor's finding prints really produces what it compared.

    THE DEFECT WAS A SUBJECT THE POINTER NEVER LANDED ON. The finding said
    `git show HEAD:<name>`, which git resolves from the REPOSITORY ROOT, while
    the anchor read the copy beside the file - a different object for every
    journal that is not at the root, which is every journal - and under the
    archive seam the copy it compared sits one directory further up still. A
    reader following the printed command got an error or somebody else's file.

    Nothing that reads the string can catch that, so this RUNS it: the invocation
    the finding carries must exit 0 and hand back exactly the bytes git holds for
    that path, and the bare spelling it replaced must fail. Restores the file
    whatever happens - every check after this one reads the same tree.
    """
    paths = journal_files(fx)[:1]
    if not paths:
        return False, "the fixture has no journal file to tamper with"
    rel = _output.posix_rel(paths[0], fx["root"])
    lines = io.open(paths[0], encoding="utf-8").read().splitlines()
    if len(lines) < 2:
        return False, "the journal has too few rows to truncate one meaningfully"
    try:
        with io.open(paths[0], "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[:-1]) + "\n")
        _code, out = script(fx, "audit-journal.py", "verify", "--project", ".")
    finally:
        with io.open(paths[0], "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    said = [ln for ln in out.splitlines() if "committed past changed" in ln]
    if not said:
        return False, "no anchor finding to read a pointer out of: %s" % (
            out.strip()[:200],)
    opened = said[0].rfind("(git -C ")
    closed = said[0].find(")", opened) if opened >= 0 else -1
    if opened < 0 or closed < 0:
        return False, "the finding carries no runnable pointer: %r" % (said[0],)
    pointer = said[0][opened + 1:closed]
    # Split on the one separator the builder puts there, never on spaces: a
    # fixture directory with a space in it would otherwise turn this check into
    # a check about the machine it ran on.
    where, _sep, spec = pointer[len("git -C "):].rpartition(" show ")
    shown = run([fx["git"], "-C", where, "show", spec], fx["root"], fx["env"])
    wanted = git(fx, "show", "HEAD:%s" % (rel,))
    bare = git(fx, "show", "HEAD:%s" % (os.path.basename(rel),))
    ok = (shown[0] == 0 and wanted[0] == 0 and shown[1] == wanted[1]
          and shown[1] != "" and bare[0] != 0)
    return ok, ("pointer %r -> exit %r, same bytes as HEAD:%s %r, bare "
                "spelling exit %r"
                % (pointer, shown[0], rel, shown[1] == wanted[1], bare[0]))


def check_journal_file_deleted(fx):
    """Deleting a COMMITTED journal file is a finding that names the file.

    THE RED TEAM'S CASE, DRIVEN. `rm` one committed journal file, `git status`
    prints `D`, and before this existed `verify()` came back `ok` with `rows: 0`
    and an empty file list while the doctor called the chain intact. Nothing was
    lying: the chain grades rows within a file and the anchor grades one file
    against its committed past, and both walk the files that are ON DISK, so a
    file that is gone was in neither question. `SECURITY.md` said the act was
    "deliberately loud rather than silent" and it was the quietest of the three.

    Unreachable outside a real repository twice over: the check asks git what the
    INDEX holds, and it is bounded by whether the file was committed at all. It
    runs after g9, which is what put the journal in a commit.

    The count is the assertion, not the word: a change that turned the deletion
    into two findings, or that broke the chain as a side effect, would pass a
    check that only looked for a phrase.
    """
    paths = journal_files(fx)[:1]
    if not paths:
        return False, "the fixture has no journal file to delete"
    name = _output.posix_rel(paths[0], fx["root"])
    body = io.open(paths[0], "rb").read()
    try:
        os.remove(paths[0])
        code, out = script(fx, "audit-journal.py", "verify", "--project", ".")
    finally:
        # Put it back whatever happened - every check after this one reads the
        # same tree, and a raise between the two writes would hand them a journal
        # this check deleted.
        with io.open(paths[0], "wb") as fh:
            fh.write(body)
    findings = [ln for ln in out.splitlines() if ln.startswith("FINDING:")]
    named = [ln for ln in findings
             if name in ln and "NOT in the working tree" in ln]
    ok = code == 1 and len(findings) == 1 and len(named) == 1
    return ok, ("exit %r, %d finding(s): %s"
                % (code, len(findings), _output.some_of(findings, render=repr)))


def check_meter_wiring(fx):
    """`meter-usage.py` through the launcher, and the ledger's author is git's.

    The other of the two hooks with an adjective riding on it - this one is what "measurable" rests on. The author is the
    assertion that needs the repository: `resolve_author` asks
    `git config --get user.email` and falls back to `$USER`, so on a fixture with
    no `.git` the row carries whoever ran the gate and the check would be green for
    a reason that has nothing to do with the code.
    """
    path = write_transcript(fx, "meter-1")
    code, out = hook(fx, "meter-usage.py", "open", {
        "hook_event_name": "SessionEnd", "session_id": "meter-1",
        "cwd": fx["root"], "transcript_path": path})
    if code != 0:
        return False, "exit %r: %s" % (code, out.strip()[:200])
    rows = ledger_rows(fx)
    said = ""
    try:
        said = (json.loads(out) or {}).get("systemMessage") or ""
    except Exception:
        said = ""
    ok = (len(rows) == 1 and rows[0].get("author") == FIXTURE_EMAIL
          and rows[0].get("in") == 300 and rows[0].get("out") == 130
          and "this session" in said)
    return ok, ("rows=%d author=%r in/out=%r/%r said=%r"
                % (len(rows), rows[0].get("author") if rows else None,
                   rows[0].get("in") if rows else None,
                   rows[0].get("out") if rows else None, said[:80]))


def check_meter_does_not_double_count(fx):
    """A second Stop over the same transcript adds nothing.

    The cursor is a FILE OFFSET under the ledger directory, and a lost cursor
    re-scans from zero. Counted rather than looked for: "a row exists" is true
    whether the ledger holds one or two.
    """
    before = ledger_rows(fx)
    path = os.path.join(fx["root"], "transcripts", "meter-1.jsonl")
    code, out = hook(fx, "meter-usage.py", "open", {
        "hook_event_name": "Stop", "session_id": "meter-1",
        "cwd": fx["root"], "transcript_path": path})
    after = ledger_rows(fx)
    ok = code == 0 and len(after) == len(before) and len(after) == 1
    return ok, ("rows before=%d after=%d, exit %r, output %r"
                % (len(before), len(after), code, out.strip()[:120]))


def check_bash_writes_wiring(fx):
    """`guard-bash-writes.py` notices a shell write by diffing real `git status`.

    THE HOOK WHOSE EVIDENCE IS `git status` ITSELF. It snapshots the dirty set on
    one call and compares it on the next, so a fixture with no repository gives it
    nothing to diff and it stays silent - the same silence a hook that is not wired
    at all produces. Two calls are needed for the same reason: the first has no
    baseline to be new against.

    The warning is an `additionalContext` injection and never a decision, which is
    also asserted: a PostToolUse hook cannot undo a write, and one that emitted a
    permission decision here would be claiming a power it does not have.
    """
    baseline = {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                "session_id": "bash-writes", "cwd": fx["root"],
                "tool_input": {"command": "ls -la"}}
    code, _out = hook(fx, "guard-bash-writes.py", "open", baseline)
    if code != 0:
        return False, "the baseline call exited %r" % (code,)
    # A shell write the plan gate never saw: not through Edit, not exempt, and
    # inside a task's own file list.
    with io.open(os.path.join(fx["root"], FIXTURE_SRC.replace("/", os.sep)), "a",
                 encoding="utf-8") as fh:
        fh.write("export const sneaked = 2;\n")
    code, out = hook(fx, "guard-bash-writes.py", "open", dict(
        baseline, tool_input={"command": "printf x >> " + FIXTURE_SRC}))
    said = ""
    try:
        block = (json.loads(out) or {}).get("hookSpecificOutput") or {}
        said = block.get("additionalContext") or ""
    except Exception:
        said = ""
    decision, _reason = decision_of(out)
    ok = (code == 0 and os.path.basename(FIXTURE_SRC) in said
          and decision is None)
    return ok, ("exit %r decision=%r additionalContext=%r"
                % (code, decision, said[:160]))


def check_prompt_hook_wiring(fx):
    """`detect-plan-skip.py` arms the bypass through the launcher.

    The UserPromptSubmit lane, which nothing in the gate set drove. It is the one
    hook that writes state on a PROMPT rather than on a tool call, so a wiring
    break here is invisible in every other check: the bypass simply never arms and
    the plan gate goes on denying, which looks like the gate working.
    """
    state = os.path.join(fx["root"], ".claude", "state")
    before = set(os.listdir(state)) if os.path.isdir(state) else set()
    code, out = hook(fx, "detect-plan-skip.py", "open", {
        "hook_event_name": "UserPromptSubmit", "session_id": "prompt-1",
        "cwd": fx["root"], "prompt": "tidy this up #no-plan"})
    after = set(os.listdir(state)) if os.path.isdir(state) else set()
    armed = sorted(n for n in (after - before) if n.startswith("plan-bypass-"))
    said = ""
    try:
        said = (json.loads(out) or {}).get("systemMessage") or ""
    except Exception:
        said = ""
    ok = code == 0 and len(armed) == 1 and "bypass" in said.lower()
    return ok, "exit %r armed=%r said=%r" % (code, armed, said[:120])


def check_invariants_have_a_basis(fx):
    """`verify-invariants.py` EXAMINES commit scope rather than reporting no basis.

    Every verdict this command prints carries the evidence it rests on, and on a
    project with no history the honest answer to most of them is `no-basis`. That
    is exactly why running it there proves nothing: the command would print a clean
    page whether or not the check underneath it worked. `commit-scope` reads
    `git show --name-only` against a recorded SHA, so it has a subject here.
    """
    write_manifest(fx, manifest_body(commit=fx["head"], task_status="done"))
    # `--verbose`: the per-check lines this reads are the long form; run as a
    # command, a clean answer is otherwise one line.
    code, out = script(fx, "verify-invariants.py", MANIFEST_REL, "--all",
                       "--project", ".", "--verbose")
    scope = [ln.strip() for ln in out.splitlines()
             if ln.strip().startswith("commit-scope")]
    ok = (code == 0 and len(scope) == 1 and "no-basis" not in scope[0]
          and "examined" in scope[0])
    return ok, "exit %r, commit-scope line %r" % (code, scope[:1])


# ONE FIXTURE, IN ORDER, and that is a decision rather than an accident. Building a
# repository per check would be honest and slower, and the order carries real
# meaning: `g6` needs a SECOND commit for there to be an ancestry question at all,
# `g9` needs the journal `g8` wrote, and `g10` needs `g9`'s commit to have happened.
# What the order costs is that a reordering breaks checks silently, so each one
# above says what it needs and what it leaves behind, and the only check that
# damages the tree puts it back under `finally`.
# --- the worktree/merge half, against a real repository -----------------------
# These four are the only place `close-phase.py` and `manage-worktrees.py` meet real
# git. Their selftests drive an injected runner and can prove every branch of the
# planners; what they cannot prove is that GIT behaves the way the plan assumed, and
# three of the assumptions in `reference/orchestrator.md` were wrong for years.
#
# Each builds its own worktree and puts the tree back under `finally`, so they may
# run in any order and leave nothing for the checks after them.

WT_BRANCH = "feature/wt/p9-parallel"


def _wt_manifest(branch=WT_BRANCH, phase_id="P9"):
    """A manifest whose one phase has already been branched, which is the state
    sign-off actually meets - `phase.branch` set, `mergedAt` still null."""
    body = manifest_body()
    body["phases"].append({
        "id": phase_id, "title": "parallel", "status": "in_progress",
        "blockedBy": [], "testGate": [], "branch": branch,
        "baseRef": None, "mergedAt": None, "tasks": [],
    })
    return body


def _wt_add(fx, path, branch):
    """A linked worktree on a NEW branch cut from the development branch."""
    return git(fx, "worktree", "add", "-q", path, "-b", branch, FIXTURE_BRANCH)


def _wt_drop(fx, path, branch):
    """Put the tree back: remove the worktree, delete the branch, clear records."""
    git(fx, "worktree", "remove", "--force", path)
    git(fx, "branch", "-D", branch)
    git(fx, "worktree", "prune")


def check_close_phase_from_worktree(fx):
    """THE ONE THE OLD PROSE COULD NOT DO. Sign-off inside a linked worktree, with
    the development branch checked out in the main tree.

    `reference/phase-signoff.md` step 5c said `git switch <parent>`, and from here
    that is `fatal: '<parent>' is already used by worktree at '<main tree>'`, exit
    128 - so the documented sign-off was unavailable on exactly the runs
    `/audit:worktree` recommends. This asserts the merge LANDS, and asserts the old
    command still fails, because a check that only proved the new path would not
    say why the new path exists.
    """
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-p9")
    # SETTLE THE MAIN TREE BEFORE CUTTING THE BRANCH, and the order is the whole
    # point. Earlier checks leave it dirty on purpose - `g13` writes a file
    # precisely to prove the shell-write guard sees it - and this plugin refuses to
    # merge into a worktree with uncommitted changes, so settling is necessary. But
    # settling AFTER the worktree exists puts a commit on the parent the phase
    # branch does not have, which is a divergence: the check then exits 3 for its
    # own fixture's reason. `finally` resets to `fx["head"]`, so neither travels.
    git(fx, "add", "-A")
    git(fx, "commit", "-q", "-m", "fixture: settle the tree before the merge")
    code, out = _wt_add(fx, wt, WT_BRANCH)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    try:
        with io.open(os.path.join(wt, "b.txt"), "w", encoding="utf-8") as fh:
            fh.write("work\n")
        run([fx["git"], "add", "-A"], wt, fx["env"])
        run([fx["git"], "commit", "-q", "-m", "task work"], wt, fx["env"])
        _, before = git(fx, "rev-parse", FIXTURE_BRANCH)
        switch_code, switch_out = run(
            [fx["git"], "switch", FIXTURE_BRANCH], wt, fx["env"])
        # THE MANIFEST GOES IN THE WORKTREE, NOT IN THE MAIN TREE. Writing it at
        # `fx["root"]` leaves the parent's worktree dirty, and this plugin refuses
        # to merge into a dirty tree - so the check would exit 1 on its own fixture
        # and read as the feature being broken. The run's `--project .` is the
        # worktree, which is the copy it must find.
        wt_manifest = os.path.join(wt, MANIFEST_REL.replace("/", os.sep))
        with io.open(wt_manifest, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(_wt_manifest(), indent=1, sort_keys=True))
        path = _resolve_script("close-phase.py")
        if path is None:
            return False, "no close-phase.py under scripts/"
        code, out = run([sys.executable, path, MANIFEST_REL, "P9",
                         "--project", ".", "--keep-worktree", "--keep-branch"],
                        wt, fx["env"])
        _, after = git(fx, "rev-parse", FIXTURE_BRANCH)
        contained, _ = git(fx, "merge-base", "--is-ancestor", WT_BRANCH,
                           FIXTURE_BRANCH)
        return (switch_code != 0 and code == 0 and contained == 0
                and after.strip() != before.strip()), (
            "git switch from the worktree exited %r (%s); close-phase exited %r; "
            "%s moved %s -> %s; contained=%r; %s"
            % (switch_code, (switch_out or "").strip().split("\n")[0][:60],
               code, FIXTURE_BRANCH, before.strip()[:8], after.strip()[:8],
               contained, (out or "").strip().replace("\n", " | ")[:200]))
    finally:
        _wt_drop(fx, wt, WT_BRANCH)
        git(fx, "reset", "--hard", "-q", fx["head"])
        write_manifest(fx, manifest_body())


def check_close_phase_names_parked_proposals(fx):
    """A phase branch that PARKED new work is told, when it lands, what to
    materialize and where.

    Phases are minted on the development branch, so a phase branch defers new
    work as a proposal; the moment that branch merges is the moment the proposal
    becomes materializable, and sign-off is the only step that knows the moment.
    Asserted end to end because the list is read from the copy the merge LANDED
    in, which only a real merge produces.
    """
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-p9-parked")
    git(fx, "add", "-A")
    git(fx, "commit", "-q", "-m", "fixture: settle the tree before the merge")
    code, out = _wt_add(fx, wt, WT_BRANCH)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    try:
        body = _wt_manifest()
        body["proposals"] = [{
            "id": "PROP-1-abc", "name": "Found on the branch", "status": "proposed",
            "branch": WT_BRANCH, "materializedAs": None, "materializedAt": None,
            "payload": {"phase": {"id": "P10", "title": "Found on the branch",
                                  "status": "pending", "tasks": []}}}]
        wt_manifest = os.path.join(wt, MANIFEST_REL.replace("/", os.sep))
        with io.open(wt_manifest, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(body, indent=1, sort_keys=True))
        run([fx["git"], "add", "-A"], wt, fx["env"])
        run([fx["git"], "commit", "-q", "-m", "park a proposal"], wt, fx["env"])
        path = _resolve_script("close-phase.py")
        if path is None:
            return False, "no close-phase.py under scripts/"
        code, out = run([sys.executable, path, MANIFEST_REL, "P9",
                         "--project", ".", "--keep-worktree", "--keep-branch"],
                        wt, fx["env"])
        text = out or ""
        return (code == 0 and "/audit:propose materialize PROP-1-abc" in text
                and ("on %s" % FIXTURE_BRANCH) in text), (
            "close-phase exited %r; output: %s"
            % (code, text.strip().replace("\n", " | ")[:300]))
    finally:
        _wt_drop(fx, wt, WT_BRANCH)
        git(fx, "reset", "--hard", "-q", fx["head"])
        write_manifest(fx, manifest_body())


def _land_worktree_signoff(fx, sharded):
    """A phase signed off ON ITS BRANCH lands and is cleaned up in ONE run from the
    parent's tree - the only tree a linked worktree can be removed from - and the
    dry-run before it previews that same cleanup.

    The parent's copy of the plan predates the sign-off: the verdict was committed
    on the phase branch, and the merge is what brings it in. Judged against that
    pre-merge copy, the cleanup was refused as "sign-off has not passed" for a
    phase that had signed off, and the second run it forced moved `mergedAt` to its
    own moment. Asserted end to end, because only a real merge lands the verdict;
    `sharded` puts the phase in its own shard, where the verdict actually lives.
    """
    import _manifest_io as _mio

    def put(root, body):
        path = os.path.join(root, MANIFEST_REL.replace("/", os.sep))
        if sharded:
            _mio.save_sharded(path, body)
        else:
            with io.open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(body, indent=1, sort_keys=True))

    def p9_at(root):
        plan = _mio.load_manifest(os.path.join(root, MANIFEST_REL.replace("/", os.sep)))
        return [p for p in plan["phases"] if p["id"] == "P9"][0]

    branch = "feature/wt/p9-signed" + ("-sh" if sharded else "")
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-signed" + ("-sh" if sharded else ""))
    put(fx["root"], _wt_manifest(branch=branch))
    git(fx, "add", "-A")
    git(fx, "commit", "-q", "-m", "fixture: the parent's plan, before the sign-off")
    # Through `/audit:worktree add`, as the run it models does: the provenance marker
    # it writes is what lets sign-off remove the worktree at all.
    code, out = script(fx, "manage-worktrees.py", "add", MANIFEST_REL, "P9",
                       "--project", ".", "--path", wt)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    try:
        signed = _wt_manifest(branch=branch)
        signed["phases"][-1].update(
            review={"status": "passed"},
            tasks=[{"id": "P9.1", "title": "t", "status": "done"}])
        put(wt, signed)
        run([fx["git"], "add", "-A"], wt, fx["env"])
        run([fx["git"], "commit", "-q", "-m", "sign-off on the branch"], wt, fx["env"])
        codep, outp = script(fx, "close-phase.py", MANIFEST_REL, "P9", "--project", ".",
                             "--dry-run")
        previewed = (codep == 0 and "sign-off has not passed" not in (outp or "")
                     and "worktree remove" in (outp or ""))
        code, out = script(fx, "close-phase.py", MANIFEST_REL, "P9", "--project", ".")
        _, listing = git(fx, "worktree", "list")
        gone = wt not in (listing or "")
        deleted, _ = git(fx, "rev-parse", "--verify", "-q", "refs/heads/" + branch)
        first = p9_at(fx["root"])
        # A SECOND APART: `mergedAt` has one-second resolution, so a re-run inside
        # the same second would keep the value by coincidence and prove nothing.
        time.sleep(1.1)
        code2, out2 = script(fx, "close-phase.py", MANIFEST_REL, "P9", "--project", ".")
        second = p9_at(fx["root"])
        return (previewed and code == 0 and gone and deleted != 0
                and bool(first.get("mergedAt"))
                and "sign-off has not passed" not in (out or "")
                and code2 == 0 and "nothing left to do" in (out2 or "")
                and second.get("mergedAt") == first.get("mergedAt")), (
            "preview ok=%r; first run exit %r, worktree gone=%r, branch deleted=%r, "
            "mergedAt=%r; re-run exit %r kept mergedAt=%r; output: %s"
            % (previewed, code, gone, deleted != 0, first.get("mergedAt"), code2,
               second.get("mergedAt") == first.get("mergedAt"),
               ((outp or "") + " || RUN: " + (out or "") + " || RE-RUN: "
                + (out2 or "")).strip().replace("\n", " | ")[-500:]))
    finally:
        if os.path.isdir(wt):
            git(fx, "worktree", "remove", "--force", wt)
        git(fx, "branch", "-D", branch)
        git(fx, "worktree", "prune")
        git(fx, "reset", "--hard", "-q", fx["head"])
        git(fx, "clean", "-fdq")
        write_manifest(fx, manifest_body())


def check_close_phase_lands_worktree_signoff_from_parent(fx):
    """The landing on a single-file plan; `_land_worktree_signoff` says why."""
    return _land_worktree_signoff(fx, sharded=False)


def check_close_phase_lands_worktree_signoff_sharded(fx):
    """...and on a sharded one, where the verdict lives in the phase's shard."""
    return _land_worktree_signoff(fx, sharded=True)


def _landing_commit_only(fx, before):
    """`(ok, said)` - whether the commits `FIXTURE_BRANCH` gained since `before`
    are exactly the landing's one stamp commit, an audit-state commit whose
    parent is `before`: the record of the landing, and no merge."""
    _, log = git(fx, "log", "--format=%P %s", "%s..%s" % (before, FIXTURE_BRANCH))
    rows = [ln for ln in (log or "").splitlines() if ln.strip()]
    ok = (len(rows) == 1 and rows[0].split(" ", 1)[0] == before
          and "chore(audit-state): phase P9 - landed on " in rows[0])
    return ok, "; ".join(r[:90] for r in rows) or "no commit"


def _unland(fx, before):
    """Take `FIXTURE_BRANCH` back to `before` and keep the files as they stand:
    the stamp commit is undone, never the work, so the checks after this one
    meet the tree this one met."""
    git(fx, "reset", "-q", "--mixed", before)


def _commit_plan(fx, body):
    """`(orig, before)` - the plan written AND committed on `FIXTURE_BRANCH`, as a
    real landing meets it: sign-off and every task close are commits, so the
    parent's tree holds no pending edit of the plan. `orig` is the head to
    `_unland` to afterwards; `before` is the baseline the stamp commit is counted
    from. Left uncommitted, the stamp commit would have to carry the whole plan
    edit with it, which is the sweep the landing commit refuses."""
    _, orig = git(fx, "rev-parse", FIXTURE_BRANCH)
    write_manifest(fx, body)
    git(fx, "add", MANIFEST_REL)
    git(fx, "commit", "-q", "-m", "the plan as sign-off left it")
    _, before = git(fx, "rev-parse", FIXTURE_BRANCH)
    return orig.strip(), before.strip()


def check_close_phase_already_contained(fx):
    """A phase that already landed makes NO merge write and exits 0 - its one
    git write is the commit of the stamp it records in the parent's tree.

    The two write paths disagree here and that is why it is asked first: measured,
    `git merge --ff-only` calls this state `Already up to date.` exit 0 while
    `git fetch . <b>:<p>` calls it `! [rejected] (non-fast-forward)` exit 1 -
    byte-identical to a real divergence. The assertion is on the OUTPUT as well as
    the code: a run that reported a conflict about a landed phase would still exit
    0 if only the code were read.
    """
    branch = "feature/wt/p9-landed"
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-landed")
    code, out = _wt_add(fx, wt, branch)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    orig = None
    try:
        orig, before = _commit_plan(fx, _wt_manifest(branch=branch))
        code, out = script(fx, "close-phase.py", MANIFEST_REL, "P9",
                           "--project", ".", "--keep-worktree", "--keep-branch")
        only, said = _landing_commit_only(fx, before)
        return (code == 0 and "non-fast-forward" not in (out or "")
                and "already-contained" in (out or "") and only), (
            "exit %r; %s gained only the stamp commit=%r (%s); output: %s"
            % (code, FIXTURE_BRANCH, only, said,
               (out or "").strip().split("\n")[0][:80]))
    finally:
        _wt_drop(fx, wt, branch)
        if orig:
            _unland(fx, orig)
        write_manifest(fx, manifest_body())


def check_close_phase_deletes_after_no_checkout_merge(fx):
    """The branch really goes after a merge into a parent checked out NOWHERE.

    This is the topology `merge_plan` calls `no-checkout`, and it is the ordinary one
    on a machine where you work on feature branches: the development branch has no
    worktree of its own. Measured on a real repository, `git branch -d` then refuses
    with `error: the branch '<b>' is not fully merged` — because it grades from HEAD,
    and HEAD is by construction not the parent here — AFTER the worktree has already
    been removed. The result was an orphan branch, an exit 1 for a merge that landed,
    and an accusation about a branch this plugin had just proven contained.

    Asked end to end rather than as a planner case, because the whole point is what
    git does with the argv, not what the plan says.
    """
    branch = "feature/wt/p9-nocheckout"
    parent = "develop-nocheckout"
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-nock")
    code, out = git(fx, "branch", parent, FIXTURE_BRANCH)
    if code != 0:
        return False, "could not create the parent branch: %s" % (out or "").strip()
    code, out = _wt_add(fx, wt, branch)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    try:
        with io.open(os.path.join(wt, "n.txt"), "w", encoding="utf-8") as fh:
            fh.write("phase work\n")
        run([fx["git"], "add", "-A"], wt, fx["env"])
        run([fx["git"], "commit", "-q", "-m", "phase work"], wt, fx["env"])
        # The worktree goes FIRST, by hand, so this case is about the branch alone.
        # Left standing it holds the branch and the deletion is blocked behind the
        # removal — a correct refusal, and one that would hide the thing being
        # asked here.
        git(fx, "worktree", "remove", wt)
        body = _wt_manifest(branch=branch)
        body["phases"][-1]["parentBranch"] = parent
        # Signed off, because the cleanup half is gated on settlement and this case
        # is about what the deletion RUNS, not about whether it is allowed to.
        body["phases"][-1]["status"] = "done"
        write_manifest(fx, body)
        code, out = script(fx, "close-phase.py", MANIFEST_REL, "P9",
                           "--project", ".")
        gone, _ = git(fx, "rev-parse", "--verify", "--quiet",
                      "refs/heads/%s" % (branch,))
        contained, _ = git(fx, "merge-base", "--is-ancestor", parent, parent)
        _, landed = git(fx, "log", "--oneline", "-1", parent)
        return (code == 0 and gone != 0 and "phase work" in (landed or "")), (
            "exit %r; branch still present=%r; %s tip=%r; output: %s"
            % (code, gone == 0, parent, (landed or "").strip()[:40],
               (out or "").strip().split("\n")[0][:70]))
    finally:
        _wt_drop(fx, wt, branch)
        git(fx, "branch", "-D", parent)
        write_manifest(fx, manifest_body())


def check_close_phase_stamps_already_contained(fx):
    """An already-landed phase is STAMPED, not merely cleaned up.

    The gate on the write used to be "this run performed a merge", which is false on
    exactly this path - and the cleanup beside it gates on the VERIFIED containment,
    so the half that deletes and the half that records disagreed about one phase.
    The reachable version of this is the re-run `orchestrator.md` asks a human to
    make after merging by hand under `meta.merge.auto: false`: worktree removed,
    branch deleted, `mergedAt` still null, and `phase_settled` then refuses for ever
    so no later sweep can reap anything.

    Asked against a real repository rather than in the suite, because the field is
    written by `main()` into a manifest on disk and the suite drives `close()`.
    """
    branch = "feature/wt/p9-stamp"
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-stamp")
    code, out = _wt_add(fx, wt, branch)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    orig = None
    try:
        orig, head = _commit_plan(fx, _wt_manifest(branch=branch))
        before = [p for p in read_manifest(fx)["phases"] if p["id"] == "P9"]
        code, out = script(fx, "close-phase.py", MANIFEST_REL, "P9",
                           "--project", ".", "--keep-worktree", "--keep-branch")
        after = [p for p in read_manifest(fx)["phases"] if p["id"] == "P9"]
        stamped = after and after[0].get("mergedAt")
        # ...AND COMMITTED where it was written: HEAD's own copy of the plan
        # carries the stamp, so the parent's tree holds no edit of the landing.
        _, shown = git(fx, "show", "%s:%s" % (FIXTURE_BRANCH, MANIFEST_REL))
        try:
            committed = [p for p in json.loads(shown)["phases"]
                         if p["id"] == "P9"][0].get("mergedAt")
        except (ValueError, KeyError, IndexError):
            committed = None
        only, said = _landing_commit_only(fx, head)
        return (code == 0 and before and not before[0].get("mergedAt")
                and bool(stamped) and committed == stamped and only), (
            "exit %r; mergedAt before=%r after=%r committed=%r; %s; output: %s"
            % (code, before[0].get("mergedAt") if before else "<no phase>",
               stamped, committed, said,
               (out or "").strip().split("\n")[0][:70]))
    finally:
        _wt_drop(fx, wt, branch)
        if orig:
            _unland(fx, orig)
        write_manifest(fx, manifest_body())


def check_close_phase_leaves_foreign_pending(fx):
    """A SHARED PARENT TREE: another session's uncommitted plan edit sits beside
    the landing. The audit-state commit stages the whole plan file, so a stamp
    commit there would carry that edit under a subject saying the phase landed.
    The stamp is written and left uncommitted (`landingCommitSkipped`), the
    parent's HEAD does not move, and the other edit is still there, unchanged.
    A landing record in no commit is NOT settled: the run exits 1 and says so,
    naming this phase's stamp, so the phase that wrote it is the one that stops.
    """
    branch = "feature/wt/p9-foreign"
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-foreign")
    code, out = _wt_add(fx, wt, branch)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    orig = None
    try:
        orig, before = _commit_plan(fx, _wt_manifest(branch=branch))
        body = read_manifest(fx)
        body.setdefault("meta", {})["foreignEdit"] = "another session's"
        write_manifest(fx, body)
        code, out = script(fx, "close-phase.py", MANIFEST_REL, "P9", "--project",
                           ".", "--keep-worktree", "--keep-branch", "--json")
        try:
            answer = json.loads(out or "")
        except ValueError:
            answer = {}
        _, head = git(fx, "rev-parse", FIXTURE_BRANCH)
        now = read_manifest(fx)
        kept = (now.get("meta") or {}).get("foreignEdit") == "another session's"
        stamped = [p for p in now["phases"] if p["id"] == "P9"][0].get("mergedAt")
        skipped = answer.get("landingCommitSkipped") or ""
        unsettled = [w for w in answer.get("landingUnsettled") or []
                     if "the stamp of P9 is not committed" in w]
        return (code == 1 and head.strip() == before and kept and bool(stamped)
                and MANIFEST_REL in skipped and bool(unsettled)), (
            "exit %r; head moved=%r; foreign edit kept=%r; mergedAt=%r; "
            "landingCommitSkipped=%r; landingCommits=%r; landingUnsettled=%r"
            % (code, head.strip() != before, kept, stamped, skipped[:120],
               answer.get("landingCommits"), answer.get("landingUnsettled")))
    finally:
        _wt_drop(fx, wt, branch)
        if orig:
            _unland(fx, orig)
        write_manifest(fx, manifest_body())


def check_close_phase_refuses_diverged(fx):
    """The parent moved during the phase: exit 3, and NOTHING written.

    Its own sentinel because it is the normal case on a team repository and the
    orchestrator has a human question attached to it - `--no-ff`, or stop. Folded
    into 1 it would be indistinguishable from "the tree was dirty".
    """
    branch = "feature/wt/p9-diverged"
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-div")
    code, out = _wt_add(fx, wt, branch)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    try:
        with io.open(os.path.join(wt, "c.txt"), "w", encoding="utf-8") as fh:
            fh.write("theirs\n")
        run([fx["git"], "add", "-A"], wt, fx["env"])
        run([fx["git"], "commit", "-q", "-m", "phase work"], wt, fx["env"])
        # ...and the development branch advances too, so neither is an ancestor.
        # THE MANIFEST IS COMMITTED, not merely written: an uncommitted manifest
        # leaves the parent's worktree dirty, this plugin refuses to merge into a
        # dirty tree, and the check would exit 1 for its own fixture's reason
        # rather than for the divergence it is asserting.
        write_manifest(fx, _wt_manifest(branch=branch))
        with io.open(os.path.join(fx["root"], "d.txt"), "w",
                     encoding="utf-8") as fh:
            fh.write("ours\n")
        git(fx, "add", "-A")
        git(fx, "commit", "-q", "-m", "development moved on")
        _, before = git(fx, "rev-parse", FIXTURE_BRANCH)
        code, out = script(fx, "close-phase.py", MANIFEST_REL, "P9",
                           "--project", ".")
        _, after = git(fx, "rev-parse", FIXTURE_BRANCH)
        return (code == 3 and before.strip() == after.strip()), (
            "exit %r (want 3); %s unchanged=%r; %s"
            % (code, FIXTURE_BRANCH, before.strip() == after.strip(),
               (out or "").strip().split("\n")[-1][:70]))
    finally:
        _wt_drop(fx, wt, branch)
        git(fx, "reset", "--hard", "-q", fx["head"])
        write_manifest(fx, manifest_body())


def check_sweep_leaves_strangers(fx):
    """A worktree the plan does not name survives `--apply`, and is reported.

    The safety property of the sweep, asserted where it is real: a filter would make
    the same decision and say nothing about it, and a silent skip over somebody
    else's worktree is indistinguishable from not having looked.
    """
    stranger = "somebody/else"
    wt = os.path.join(os.path.dirname(fx["root"]),
                      os.path.basename(fx["root"]) + "-stranger")
    code, out = _wt_add(fx, wt, stranger)
    if code != 0:
        return False, "could not create the worktree: %s" % (out or "").strip()
    try:
        code, out = script(fx, "manage-worktrees.py", "sweep", MANIFEST_REL,
                           "--project", ".", "--apply", "--remove-worktrees",
                           "--delete-branches")
        still_there = os.path.isdir(wt)
        _, listed = git(fx, "worktree", "list")
        return (still_there and stranger in (listed or "")
                and "not this plan's" in (out or "")), (
            "exit %r; the stranger's directory survived=%r; named in the "
            "output=%r" % (code, still_there, "not this plan's" in (out or "")))
    finally:
        _wt_drop(fx, wt, stranger)


def check_sweep_only_reaps_what_it_created(fx):
    """TWO WORKTREES, IDENTICAL BUT FOR ONE FILE. Both are named by the plan, both
    sit on a settled phase, both hold a branch contained in the parent, both are
    clean. One was created by `manage-worktrees.py add` and carries the provenance
    marker; the other was created by hand with `git worktree add`.

    The sweep must take the first and leave the second, and no other signal in the
    repository can tell them apart - which is exactly why the rule cannot be derived
    from branch names and merge state, and why a flag that adopted "strangers" on
    those two signals was deleting other people's working copies.
    """
    ours = os.path.join(os.path.dirname(fx["root"]),
                        os.path.basename(fx["root"]) + "-ours")
    theirs = os.path.join(os.path.dirname(fx["root"]),
                          os.path.basename(fx["root"]) + "-theirs")
    b_ours, b_theirs = "feature/wt/p9-ours", "feature/wt/p8-theirs"
    git(fx, "add", "-A")
    git(fx, "commit", "-q", "-m", "fixture: settle the tree before the sweep")
    body = manifest_body()
    for pid, branch in (("P9", b_ours), ("P8", b_theirs)):
        body["phases"].append({
            "id": pid, "title": "parallel", "status": "done",
            "blockedBy": [], "testGate": [], "branch": branch,
            "baseRef": None, "mergedAt": "2026-01-01T00:00:00Z", "tasks": [],
        })
    write_manifest(fx, body)
    git(fx, "add", "-A")
    git(fx, "commit", "-q", "-m", "fixture: the plan both worktrees belong to")
    code, out = script(fx, "manage-worktrees.py", "add", MANIFEST_REL, "P9",
                       "--project", ".", "--path", ours)
    if code != 0:
        return False, "the plugin could not create its own worktree: %s" \
                      % (out or "").strip()[:200]
    hand, hand_out = _wt_add(fx, theirs, b_theirs)
    if hand != 0:
        return False, "could not create the hand-made worktree: %s" \
                      % (hand_out or "").strip()
    try:
        code, out = script(fx, "manage-worktrees.py", "sweep", MANIFEST_REL,
                           "--project", ".", "--apply", "--remove-worktrees",
                           "--delete-branches")
        return (not os.path.isdir(ours) and os.path.isdir(theirs)), (
            "exit %r; the plugin's own worktree survived=%r (want False); the "
            "hand-made one survived=%r (want True)"
            % (code, os.path.isdir(ours), os.path.isdir(theirs)))
    finally:
        _wt_drop(fx, ours, b_ours)
        _wt_drop(fx, theirs, b_theirs)
        git(fx, "reset", "--hard", "-q", fx["head"])
        write_manifest(fx, manifest_body())


# --- the shared index, against a real repository ------------------------------
SHARD_REL = "docs/audit/phases/P1.json"


def _sharded(fx):
    """Rewrite the fixture's plan into the SHARDED layout, in place.

    The single-file fixture cannot exercise this at all: there the manifest IS the
    index, `manifest_files()` returns the identity pair and the command refuses by
    design. The layout is therefore built here rather than the check being written
    against the fixture the other twenty use.
    """
    body = manifest_body()
    phase = body["phases"][0]
    index = dict(body)
    index["meta"] = dict(body["meta"])
    index["phases"] = [{"id": phase["id"], "title": phase["title"],
                        "shard": "phases/P1.json", "status": phase["status"]}]
    shard_dir = os.path.join(fx["root"], "docs", "audit", "phases")
    if not os.path.isdir(shard_dir):
        os.makedirs(shard_dir)
    write_manifest(fx, index)
    with io.open(os.path.join(fx["root"], SHARD_REL.replace("/", os.sep)), "w",
                 encoding="utf-8") as fh:
        fh.write(json.dumps(phase, indent=1, sort_keys=True))
    return index


def _widen_p11(fx, path="src/widened.ts"):
    """What `/audit:task scope` leaves: `path` declared by P1.1 in the shard
    AND its fileIndex row in the index, neither committed - both halves, since
    a row no shard declares is not the phase's to carry and the commit leaves
    it out."""
    index = read_manifest(fx)
    index["fileIndex"][path] = ["P1.1"]
    write_manifest(fx, index)
    shard_path = os.path.join(fx["root"], SHARD_REL.replace("/", os.sep))
    with io.open(shard_path, encoding="utf-8") as fh:
        shard = json.load(fh)
    for task in shard.get("tasks") or []:
        if task.get("id") == "P1.1":
            task["files"] = list(task.get("files") or []) + [path]
    with io.open(shard_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(shard, indent=1, sort_keys=True))


def check_state_commit_carries_index_and_shard(fx):
    """A state commit lands the shared index and the shard it names together,
    and leaves a source file beside them behind.

    THE CLAIM IS ABOUT GIT AND CANNOT BE MADE ANYWHERE ELSE. The command's own
    suite proves the allow-list and the refusals; what only a real repository can
    say is that `commit-task-work.py --state` produces a commit whose entire file
    list is the index, the shard and the one journal file holding the row naming
    the commit, while a source file modified in the same tree at the same moment
    stays uncommitted and no journal file is left dirty. Both halves are
    asserted, because "the index is in the commit" also passes for a commit that
    swept in everything.

    AND THE ROW STILL NAMES ITS COMMIT AFTER A REAL REBASE. The row is inside the
    commit, so it names it by the nonce the commit's `Audit-Row` trailer carries
    rather than by a SHA; the rebased commit has a new SHA and the same message,
    and `git log --grep` finds that one and only that one.
    """
    before = git(fx, "rev-parse", "HEAD")[1].strip()
    stray = "src/stray-beside-the-record.ts"
    try:
        _sharded(fx)
        git(fx, "add", "-A")
        git(fx, "commit", "-q", "-m", "fixture: the sharded layout")
        settled = git(fx, "rev-parse", "HEAD")[1].strip()

        _widen_p11(fx)
        stray_path = os.path.join(fx["root"], stray.replace("/", os.sep))
        if not os.path.isdir(os.path.dirname(stray_path)):
            os.makedirs(os.path.dirname(stray_path))
        with io.open(stray_path, "w", encoding="utf-8") as fh:
            fh.write("export const stray = 1\n")

        code, out = script(fx, "commit-task-work.py", MANIFEST_REL, "P1",
                           "--state", "--project", ".")
        head = git(fx, "rev-parse", "HEAD")[1].strip()
        carried = [ln.strip() for ln in
                   git(fx, "show", "--name-only", "--pretty=format:",
                       head)[1].splitlines() if ln.strip()]
        porcelain = git(fx, "status", "--porcelain")[1].splitlines()
        dirty = [ln for ln in porcelain if ln.strip().endswith(stray)]
        trail_dirty = [ln for ln in porcelain if "docs/audit/journal/" in ln]
        trail = [p for p in carried if p.startswith("docs/audit/journal/")]
        prefix = "Audit-Row: "
        nonces = [ln[len(prefix):].strip() for ln in
                  git(fx, "log", "-1", "--format=%B", head)[1].splitlines()
                  if ln.startswith(prefix)]
        ok = (code == 0 and head != settled
              and sorted(carried) == sorted([MANIFEST_REL, SHARD_REL] + trail)
              and len(trail) == 1 and len(dirty) == 1 and trail_dirty == []
              and len(nonces) == 1)
        if not ok:
            return False, ("exit %r; the commit carried %r (want [%r, %r] and "
                           "one journal file); the stray is still dirty=%r "
                           "(want one line); journal left dirty=%r (want none); "
                           "trailer %r; output %r"
                           % (code, carried, MANIFEST_REL, SHARD_REL, dirty,
                              trail_dirty, nonces, (out or "").strip()[:200]))
        os.remove(stray_path)

        # A REAL REBASE: a commit slid in beneath the state commit.
        git(fx, "checkout", "-q", "--detach", settled)
        with io.open(os.path.join(fx["root"], "rebase-base.txt"), "w",
                     encoding="utf-8") as fh:
            fh.write("a commit the rebase replays onto\n")
        git(fx, "add", "--", "rebase-base.txt")
        git(fx, "commit", "-q", "-m", "fixture: new base", "--",
            "rebase-base.txt")
        new_base = git(fx, "rev-parse", "HEAD")[1].strip()
        if new_base == settled:
            return False, "the fixture could not make the commit to rebase onto"
        git(fx, "checkout", "-q", "-")
        code, rebase_out = git(fx, "rebase", "-q", "--autostash", "--onto",
                               new_base, settled)
        rebased = git(fx, "rev-parse", "HEAD")[1].strip()
        found = [ln.strip() for ln in
                 git(fx, "log", "--format=%H", "--fixed-strings",
                     "--grep=%s%s" % (prefix, nonces[0]))[1].splitlines()
                 if ln.strip()]
        # AND THROUGH THE PRODUCT'S OWN READER, which is what grades the commit:
        # its record separator and trailer parsing, run over a history git
        # really rewrote rather than one amended in-process.
        import _invariants
        read = _invariants.audit_state_commits(fx["root"], "P1",
                                               git_root=fx["root"])
        ok = (code == 0 and rebased != head and found == [rebased]
              and read[0] == [rebased] and read[3] == [])
        return ok, ("the state commit %s was rebased to %s (exit %r: %s); `git "
                    "log --grep` for its trailer found %r and the reader "
                    "resolved %r (want exactly the rebased commit from both)"
                    % (head[:12], rebased[:12], code,
                       (rebase_out or "").strip()[:200], found, read[0]))
    finally:
        git(fx, "reset", "--hard", "-q", before)
        from _suite import remove_tree   # tools/_suite.py says why it is here
        remove_tree(os.path.join(fx["root"], "docs", "audit", "phases"))
        write_manifest(fx, manifest_body())


def check_squashed_state_commit_is_a_gap(fx):
    """A real `git merge --squash` of a branch holding a work commit and a
    state commit is reported as a gap naming the squash, never as a breach."""
    return _squashed_state_commit(fx, scoped_first=False)


def check_squash_ending_in_the_trailer_is_a_gap(fx):
    """...and so is one of a branch holding the state commit FIRST and work
    after it, whose squash message therefore ENDS with the state commit's
    trailer: only the subject header tells that squash from the commit it
    absorbed."""
    return _squashed_state_commit(fx, scoped_first=True)


def _squashed_state_commit(fx, scoped_first):
    """The squash check, the scoped commit made before or after the work.

    THE CLAIM ONLY GIT CAN MAKE: that the squash message git writes carries the
    state commit's trailer, so the row resolves to the squash commit - whose
    file list holds the work too - and that audit-state-scope then declines to
    grade that commit as the state commit it absorbed. The branch is graded
    clean first, so the gap is the squash's and not the fixture's.
    """
    import _invariants
    before = git(fx, "rev-parse", "HEAD")[1].strip()
    work = "src/squashed-work.ts"
    try:
        _sharded(fx)
        git(fx, "add", "-A")
        git(fx, "commit", "-q", "-m", "fixture: the sharded layout")
        git(fx, "checkout", "-q", "-b", "squash-side")

        def the_work():
            with io.open(os.path.join(fx["root"], work.replace("/", os.sep)),
                         "w", encoding="utf-8") as fh:
                fh.write("export const work = 1\n")
            git(fx, "add", "--", work)
            git(fx, "commit", "-q", "-m", "fix(P1.1): audit - the work")

        if not scoped_first:
            the_work()
        _widen_p11(fx)
        code, out = script(fx, "commit-task-work.py", MANIFEST_REL, "P1",
                           "--state", "--project", ".")
        if scoped_first:
            the_work()

        def scope():
            manifest = _invariants._mio.load_manifest(
                os.path.join(fx["root"], MANIFEST_REL))
            return [c for c in _invariants.check_phase(
                manifest, "P1", os.path.join(fx["root"], MANIFEST_REL),
                fx["root"], fx["root"])["checks"]
                if c["name"] == "audit-state-scope"][0]

        on_side = scope()
        git(fx, "checkout", "-q", FIXTURE_BRANCH)
        git(fx, "merge", "-q", "--squash", "squash-side")
        git(fx, "commit", "-q", "--no-edit")
        squash = git(fx, "rev-parse", "HEAD")[1].strip()
        body = git(fx, "log", "-1", "--format=%B")[1].strip().splitlines()
        ends = bool(body) and body[-1].strip().startswith("Audit-Row: ")
        after = scope()
        ok = (code == 0 and on_side["verdict"] == _invariants.CLEAN
              and ends == scoped_first
              and after["breaches"] == [] and after["examined"] == 0
              and any(squash[:12] in g for g in after["gaps"]))
        return ok, ("state commit exit %r (%s); on the branch %r; squash "
                    "message ends with the trailer %r; after the squash %s: %r "
                    "breaches %r gaps %r"
                    % (code, (out or "").strip()[:120], on_side["verdict"], ends,
                       squash[:12], after["verdict"], after["breaches"],
                       after["gaps"]))
    finally:
        git(fx, "checkout", "-q", "-f", FIXTURE_BRANCH)
        git(fx, "reset", "--hard", "-q", before)
        git(fx, "branch", "-D", "squash-side")
        from _suite import remove_tree   # tools/_suite.py says why it is here
        remove_tree(os.path.join(fx["root"], "docs", "audit", "phases"))
        path = os.path.join(fx["root"], work.replace("/", os.sep))
        if os.path.exists(path):
            os.remove(path)
        write_manifest(fx, manifest_body())
        reset_journal(fx)


def _ledger_append(fx, rel, run_id, ts, task, session):
    """One run appended to the ledger file `rel`, chained by the product's own
    `chain_onto`, and anchored by a journal row naming the file - the pair
    earlier releases wrote for each recorded run. No command of the plugin
    appends a ledger row now (`_evidence_io.append_row` says so), so a ledger
    two branches appended to is one an earlier release wrote. The row's
    `scope` is `task`; the merge reads rows, not scopes. `session` names the
    journal file the anchor lands in, so two branches anchor in two files and
    only the ledger conflicts."""
    import _evidence_io
    import _journal_io
    path = os.path.join(fx["root"], rel.replace("/", os.sep))
    directory = os.path.dirname(path)
    if not os.path.isdir(directory):
        os.makedirs(directory)
    tail = [r for r in _journal_io.read_file(path)[0]
            if not r.get("_unparseable")] if os.path.exists(path) else []
    row = _evidence_io.chain_onto(
        {"v": 1, "runId": run_id, "ts": ts, "scope": "task", "taskId": task,
         "phaseId": "P1", "status": "passed", "steps": [], "failed": []},
        tail, os.path.basename(path))
    with io.open(path, "a", encoding="utf-8") as fh:
        fh.write(_journal_io.canonical(row) + "\n")
    # Dated NOW, as a real anchor row is: the fixture is fast enough that the
    # merge's own row can land in the same second as these, and then `verify`
    # has to choose between them by what they say, not by file order.
    return _journal_io.append(fx["root"], {
        "action": _evidence_io.ACTION_RECORDED, "target": rel,
        "summary": "run %s recorded" % (run_id,),
        "actor": {"sessionId": session, "via": "fixture"}})


def _git_rel(fx, path):
    return _output.posix_rel(path, fx["root"])


def check_evidence_ledger_merge(fx):
    """A ledger file two branches appended to conflicts in a real `git merge`,
    and `audit-journal.py merge --file` resolves it from the index stages.

    THE CLAIM ONLY GIT CAN MAKE: that the two stages git leaves for a ledger
    file are what the verb reads, and that the file it writes verifies as a
    chain and completes the merge. Both branches append at the SAME second on
    different tasks, so the result also rests on the tie being ordered rather
    than refused.

    AND THAT THE MERGE COMMIT HOLDS THE LEDGER'S ANCHOR. The verb names the
    journal file its `evidence.merge` row landed in; staged with the ledger,
    a fresh CLONE at the merge commit reports no drift on the re-chained
    file - without that row the clone's newest row for the file would record
    one side's bytes.
    """
    import _evidence_io
    import _journal_io
    found = git(fx, "rev-parse", "HEAD")[1].strip()
    rel = "docs/audit/evidence/2026-06.s-pipe.jsonl"
    clone = tempfile.mkdtemp(prefix="audit-ledger-clone-")
    try:
        anchors = [_ledger_append(fx, rel, "run-base", "2026-06-01T10:00:00Z",
                                  "P1.1", "s-base")]
        git(fx, "add", "--", rel, *[_git_rel(fx, a) for a in anchors if a])
        git(fx, "commit", "-q", "-m", "fixture: a ledger file")
        git(fx, "checkout", "-q", "-b", "ledger-side")
        side = _ledger_append(fx, rel, "run-side", "2026-06-02T10:00:00Z",
                              "P1.2", "s-side")
        git(fx, "add", "--", rel, _git_rel(fx, side))
        git(fx, "commit", "-q", "-m", "fixture: the side branch's run")
        git(fx, "checkout", "-q", FIXTURE_BRANCH)
        mine = _ledger_append(fx, rel, "run-main", "2026-06-02T10:00:00Z",
                              "P1.1", "s-main")
        git(fx, "add", "--", rel, _git_rel(fx, mine))
        git(fx, "commit", "-q", "-m", "fixture: this branch's run")
        code, out = git(fx, "merge", "-q", "--no-edit", "ledger-side")
        if code == 0:
            return False, "the fixture did not conflict: %s" % (out or "")[:200]
        code, out = script(fx, "audit-journal.py", "merge", "--file", rel,
                           "--project", ".", "--json")
        try:
            payload = json.loads(out or "")
        except ValueError:
            payload = {}
        anchor = payload.get("recordedIn")
        rows = [r for r in _journal_io.read_file(os.path.join(
            fx["root"], rel.replace("/", os.sep)))[0]
            if not r.get("_unparseable")]
        verdict = _evidence_io.verify_rows(rows, os.path.basename(rel))
        git(fx, "add", "--", rel, *([anchor] if anchor else []))
        done, done_out = git(fx, "commit", "-q", "--no-edit")
        head = git(fx, "rev-parse", "HEAD")[1].strip()
        git(fx, "clone", "-q", "--no-hardlinks", fx["root"], clone)
        git(fx, "-C", clone, "checkout", "-q", head)
        drift = [w for w in _journal_io.verify(clone)["warnings"]
                 if rel in w and "changed since" in w]
        ok = (code == 0 and [r.get("runId") for r in rows][:1] == ["run-base"]
              and sorted(r.get("runId") for r in rows)
              == ["run-base", "run-main", "run-side"]
              and not verdict["findings"] and done == 0
              and payload.get("recorded") is True and bool(anchor)
              and drift == [])
        return ok, ("merge exit %r (%s); recorded %r in %r; rows %r; chain "
                    "findings %r; the merge commit exit %r (%s); drift in a "
                    "clone at it %r"
                    % (code, (out or "").strip()[:160], payload.get("recorded"),
                       anchor, [r.get("runId") for r in rows],
                       verdict["findings"], done,
                       (done_out or "").strip()[:120], drift))
    finally:
        from _suite import remove_tree   # tools/_suite.py says why it is here
        remove_tree(clone)
        _cleanup(fx, found, "ledger-side", files=(rel,))


# --- a committed journal row stays committed ----------------------------------
JOURNAL_REL = "docs/audit/journal"


def _committed_rows(fx):
    """Every journal line any commit reachable from a ref or a HEAD holds, as bytes
    of text - a rewritten row is therefore a different line from the one it was.
    `archive/` sits under the journal directory, so a moved file is still read.
    A git that does not answer raises: an unread history is not an empty one."""
    code, out = git(fx, "rev-list", "--all", "--", JOURNAL_REL)
    if code != 0:
        raise ValueError("git rev-list exited %r: %s" % (code, out.strip()[:200]))
    rows = set()
    for commit in out.split():
        rows |= _rows_at(fx, commit)
    return rows


def _rows_at(fx, commit):
    code, out = git(fx, "ls-tree", "-r", "--name-only", commit, "--", JOURNAL_REL)
    if code != 0:
        raise ValueError("git ls-tree exited %r: %s" % (code, out.strip()[:200]))
    rows = set()
    for rel in out.splitlines():
        if not rel.endswith(".jsonl"):
            continue
        code, text = git(fx, "show", "%s:%s" % (commit, rel))
        if code != 0:
            raise ValueError("git show exited %r for %s:%s" % (code, commit, rel))
        rows.update(line for line in text.splitlines() if line.startswith("{"))
    return rows


def _must(step, answer):
    """The output of a `(code, output)` step that has to succeed for the check to
    mean anything; raising names the step instead of grading what never ran."""
    code, out = answer
    if code != 0:
        raise ValueError("%s exited %r: %s" % (step, code, (out or "").strip()[-300:]))
    return out


def _put_text(root, rel, text):
    path = os.path.join(root, rel.replace("/", os.sep))
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def check_committed_journal_rows_survive(fx):
    """Rows committed while a phase is driven, signed off, merged and its trees
    removed are all still in the development branch's tip at the end.

    The verbs a drive uses are run, not `drive-phase.py` itself: the state
    commit, the task tree's add, record refresh, integration and removal, and
    `close-phase.py`. A task's own commit (`commit-task-work.py` on a task id)
    is not run; the work is committed by git directly.

    The rows are collected from git after each stage, so a row whose only commit
    a later step orphans or whose file a later commit drops is still on the list
    it is checked against. The task tree is moved by `advance_task_tree`, with
    both shapes of record path in it: one the base holds, which is checked out
    at the base, and one it does not, which is taken out of the index and
    removed before the head is checked out.

    Three stages must gain a row, and the check fails when one gains none: the
    drive's first state commit, the state commit the task tree is left behind, and
    the sign-off's state commit - each commits a row of its own, and a stage that
    committed none would be asserting survival of nothing. The other three may gain
    none and are not held to it: "before" runs ahead of every verb, "drive: task
    tree moved" moves rows an earlier stage already committed (what it must not
    lose is held by `short` and `left`), and "merge and worktree removal" brings
    onto the development branch rows the sign-off stage already harvested.
    """
    import _manifest_io as _mio
    import _worktrees

    branch = "feature/wt/p9-rows"
    near = os.path.join(os.path.dirname(fx["root"]), os.path.basename(fx["root"]))
    wt, tree = near + "-rows", near + "-rows-task"
    seen, gained = set(), []

    def at(root, *args):
        return run([fx["git"]] + list(args), root, fx["env"])

    def harvest(stage):
        new = _committed_rows(fx) - seen
        seen.update(new)
        gained.append((stage, len(new)))

    integrate = [sys.executable, _resolve_script("integrate-task.py"),
                 MANIFEST_REL, "P9.1", "--project", "."]

    def plan(root, status, review=None):
        body = _wt_manifest(branch=branch)
        phase = body["phases"][-1]
        phase["tasks"] = [{"id": "P9.1", "title": "t", "status": status,
                           "files": ["src/p9.txt"]}]
        if review:
            phase["review"] = {"status": review}
        body["fileIndex"]["src/p9.txt"] = ["P9.1"]
        _mio.save_sharded(os.path.join(root, MANIFEST_REL.replace("/", os.sep)), body)

    def state_commit(stage):
        _must(stage, run([sys.executable, _resolve_script("commit-task-work.py"),
                          MANIFEST_REL, "P9", "--state", "--project", "."],
                         wt, fx["env"]))

    def other_writer(summary):
        _must("append", run(
            [sys.executable, _resolve_script("audit-journal.py"), "--project", ".",
             "append", "--action", "note", "--summary", summary,
             "--session", "second-writer"], wt, fx["env"]))
        _must("add", at(wt, "add", "--", JOURNAL_REL))
        _must("commit", at(wt, "commit", "-q", "-m", summary))

    try:
        reset_journal(fx)
        plan(fx["root"], "pending")
        _must("add", git(fx, "add", "-A"))
        _must("commit", git(fx, "commit", "-q", "--allow-empty", "-m",
                            "fixture: the plan before the drive"))
        _must("worktree add", script(fx, "manage-worktrees.py", "add", MANIFEST_REL,
                                     "P9", "--project", ".", "--path", wt))
        harvest("before")

        # THE DRIVE: the phase tree records the task as started, a task tree is cut
        # there, and the phase moves on while the task's work is in it.
        plan(wt, "in_progress")
        state_commit("the first state commit")
        harvest("drive: state commit")
        base = _must("rev-parse", at(wt, "rev-parse", "HEAD")).strip()
        _must("task-add", run(
            [sys.executable, _resolve_script("manage-worktrees.py"), "task-add",
             MANIFEST_REL, "P9.1", "--base", base, "--path", tree, "--project", "."],
            wt, fx["env"]))
        held = sorted(r for r in at(wt, "ls-files", "--", JOURNAL_REL)[1].split())
        other_writer("a second writer's row, before the move")
        plan(wt, "in_progress", review="pending")
        state_commit("the state commit the tree is behind")
        harvest("drive: phase head moved")
        head = _must("rev-parse", at(wt, "rev-parse", "HEAD")).strip()

        # The drive's refresh of the records into the task tree, then the move.
        _must("refresh-records", run(integrate + ["--refresh-records"], wt,
                                     fx["env"]))
        records = at(wt, "ls-files", "--", JOURNAL_REL)[1].split()
        added = sorted(set(records) - set(held))
        _must("add in the task tree", at(tree, "add", "--", JOURNAL_REL))
        _put_text(tree, "src/p9.txt", u"the task's work\n")
        moved = _worktrees.advance_task_tree(
            tree, "P9.1", head,
            # The plan and the journal both live there, and both are records.
            is_record=lambda rel: rel.startswith("docs/audit/"))
        if not (moved["advanced"] and held and added):
            return False, ("the task tree was not moved over both record shapes: "
                           "advanced=%r held=%r added=%r refusal=%r error=%r"
                           % (moved["advanced"], held, added, moved["refusal"],
                              moved["error"]))
        left = at(tree, "status", "--porcelain", "--", JOURNAL_REL)[1].strip()
        on_disk = set()
        for rel in records:
            path = os.path.join(tree, rel.replace("/", os.sep))
            if os.path.isfile(path):
                with io.open(path, encoding="utf-8") as fh:
                    on_disk.update(fh.read().splitlines())
        short = len(_rows_at(fx, head) - on_disk)
        harvest("drive: task tree moved")

        # The work lands in the phase tree, and the task tree is removed.
        _must("integrate", run(integrate, wt, fx["env"]))
        _must("add", at(wt, "add", "--", "src/p9.txt"))
        _must("commit", at(wt, "commit", "-q", "-m", "task work"))
        # Forced: the tree still holds the work that was just carried out of it.
        _must("task-remove", script(fx, "manage-worktrees.py", "task-remove",
                                    MANIFEST_REL, "P9.1", "--force",
                                    "--project", "."))

        # SIGN-OFF on the branch, then the merge and the phase tree's removal.
        other_writer("the sign-off's row")
        plan(wt, "done", review="passed")
        state_commit("the sign-off's state commit")
        harvest("sign-off")
        _must("close-phase", script(fx, "close-phase.py", MANIFEST_REL, "P9",
                                    "--project", "."))
        harvest("merge and worktree removal")

        final = _rows_at(fx, FIXTURE_BRANCH)
        lost = sorted(seen - final)
        removed = not os.path.isdir(wt) and not os.path.isdir(tree)
        empty = [stage for stage, count in gained
                 if not count and stage in ("drive: state commit",
                                            "drive: phase head moved", "sign-off")]
        return (not lost and not empty and not left and not short and removed), (
            "%d committed row(s), %d missing from %s, first: %s; stages that "
            "committed no row: %r; new rows by stage: %r; record paths left dirty "
            "by the move: %r; head rows the moved tree lacks: %d; both trees removed=%r"
            % (len(seen), len(lost), FIXTURE_BRANCH, (lost or ["none"])[0][:200],
               empty, gained, left, short, removed))
    finally:
        for path in (tree, wt):
            if os.path.isdir(path):
                git(fx, "worktree", "remove", "--force", path)
        git(fx, "branch", "-D", branch)
        git(fx, "worktree", "prune")
        git(fx, "reset", "--hard", "-q", fx["head"])
        git(fx, "clean", "-fdq")
        write_manifest(fx, manifest_body())


CHECKS = (
    ("g1  branch resolution reads the repository's git identity",
     check_branch_identity),
    ("g2  a recorded commit that exists is reported as resolving",
     check_trail_resolves),
    ("g3  a fabricated SHA is `missing`, not `unchecked`", check_trail_missing),
    ("g4  --apply clears it and journals what was lost", check_trail_repair),
    ("g5  `git reset --hard` with no ref is ALLOWED",
     check_rewrite_allows_plain_reset),
    ("g6  a reset that orphans the recorded tip is refused",
     check_rewrite_denies_orphaning_reset),
    ("g7  a force-push is refused while a SHA is recorded",
     check_rewrite_denies_force_push),
    ("g8z journal-writes under the DEFAULT config: both passes, one light row "
     "and no pre-image",
     check_journal_default_records_light_row),
    ("g8  journal-writes is WIRED: both passes, three chained rows",
     check_journal_wiring),
    ("g9  committing the journal is not itself a finding",
     check_journal_anchor_holds),
    ("g10 removing a committed row fires the git anchor, and only it",
     check_journal_anchor_fires),
    ("g10c ALLOW: a repository the anchor CAN read leaves nothing unanchored - "
     "the third answer must not fire on a tree it read",
     check_journal_anchor_answers),
    ("g10d the pointer the anchor's finding prints, RUN, produces what the "
     "anchor compared against", check_journal_anchor_pointer),
    ("g10b deleting a committed journal file is a finding that names it - the "
     "act the chain and the anchor both walk past", check_journal_file_deleted),
    ("g8b a merge brings the branch's RECORDED completion in and records it no "
     "second time", check_journal_merge_derives_no_second_completion),
    ("g8c ...a merge that makes a merge commit, the same",
     check_journal_true_merge_derives_no_second_completion),
    ("g8d ...a merge stopped on a conflict elsewhere, the same",
     check_journal_conflicted_merge_derives_no_second_completion),
    ("g8e ...a `pull --rebase -q` onto the recorded upstream, the same",
     check_journal_rebase_onto_finished_upstream_derives_none),
    ("g8f a completion made and committed in one call is recorded",
     check_journal_local_commit_still_derives),
    ("g8g ...even when its commit is dated in the past",
     check_journal_backdated_commit_still_derives),
    ("g8h ...and when the same call then rebases it",
     check_journal_commit_then_rebase_still_derives),
    ("g8i ...and when a merged branch carries an old, unrelated completion of the "
     "same task", check_journal_unrelated_old_completion_still_derives),
    ("g11 meter-usage is WIRED: a ledger row, authored by git's identity",
     check_meter_wiring),
    ("g12 ...and a second pass over one transcript adds nothing",
     check_meter_does_not_double_count),
    ("g13 guard-bash-writes is WIRED: a shell write is seen in `git status`",
     check_bash_writes_wiring),
    ("g14 detect-plan-skip is WIRED: a prompt arms the bypass",
     check_prompt_hook_wiring),
    ("g15 the invariants have a basis to examine, not `no-basis`",
     check_invariants_have_a_basis),
    ("g16 sign-off lands the phase from INSIDE a worktree, where `git switch "
     "<parent>` cannot run at all", check_close_phase_from_worktree),
    ("g16b ...and a branch that parked new work is told, once it lands, which "
     "proposals to materialize and on which branch",
     check_close_phase_names_parked_proposals),
    ("g16c a phase signed off ON its branch lands and is cleaned up in ONE run from "
     "the parent's tree, its dry-run previews that, and a re-run says it landed "
     "and keeps its mergedAt", check_close_phase_lands_worktree_signoff_from_parent),
    ("g16d ...and the same on the SHARDED layout, where the verdict lives in the "
     "phase's shard", check_close_phase_lands_worktree_signoff_sharded),
    ("g17 an already-landed phase makes no merge write - its one commit is the "
     "stamp's - and is not reported as a conflict",
     check_close_phase_already_contained),
    ("g17b ...and it is STAMPED, so a phase merged by hand is not left unsettled "
     "with its worktree already gone - and the stamp is COMMITTED in the parent's "
     "tree, never left there as an edit", check_close_phase_stamps_already_contained),
    ("g17d a shared parent tree holding another session's pending plan edit "
     "gets the stamp left uncommitted (landingCommitSkipped), the landing NOT "
     "settled (exit 1): HEAD does not move and the edit is untouched",
     check_close_phase_leaves_foreign_pending),
    ("g17c a merge into a parent checked out NOWHERE still deletes the branch - "
     "`git branch -d` grades from HEAD and refuses this one",
     check_close_phase_deletes_after_no_checkout_merge),
    ("g18 a parent that moved during the phase is exit 3, and nothing is written",
     check_close_phase_refuses_diverged),
    ("g19 a sweep leaves a worktree this plan does not name, and says so",
     check_sweep_leaves_strangers),
    ("g20 the sweep reaps the worktree the plugin created and leaves the "
     "hand-made one beside it", check_sweep_only_reaps_what_it_created),
    ("g21 a state commit lands the shared index, the shard it names and the "
     "row naming it, leaves a source file behind, and the row still names it "
     "after a real rebase",
     check_state_commit_carries_index_and_shard),
    ("g22 a ledger file two branches appended to conflicts in a real merge, and "
     "`audit-journal.py merge` resolves it from the index into a chain that "
     "verifies and completes the merge",
     check_evidence_ledger_merge),
    ("g23 a state commit squash-merged together with work is a gap naming the "
     "squash commit, never a breach over the work it absorbed",
     check_squashed_state_commit_is_a_gap),
    ("g24 ...and so is a squash of the state commit FIRST and work after it, "
     "whose message ends with the trailer - only the subject header stops it",
     check_squash_ending_in_the_trailer_is_a_gap),
    ("g25 every journal row committed during a drive, a sign-off, the merge and "
     "the worktree removals - the task tree's record-path reset included - is "
     "still on the development branch at the end",
     check_committed_journal_rows_survive),
)


# --- reading what the run produced --------------------------------------------
def journal_files(fx):
    root = os.path.join(fx["root"], "docs", "audit", "journal")
    out = []
    for base, _dirs, names in os.walk(root):
        for name in sorted(names):
            if name.endswith(".jsonl"):
                out.append(os.path.join(base, name))
    return sorted(out)


def _read_jsonl(paths):
    """Every row across `paths`, in file then line order. A line that will not parse
    is DROPPED and the drop is visible in the count, which every caller asserts on -
    a silent skip inside a reader is how a check comes to assert about half a file."""
    rows = []
    for path in paths:
        try:
            text = io.open(path, encoding="utf-8").read()
        except OSError:
            continue
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def journal_rows(fx):
    return _read_jsonl(journal_files(fx))


def reset_journal(fx):
    """Empty the journal directory so a check counts only its own rows.

    THE CAREFUL REMOVAL EVEN THOUGH THIS TREE HOLDS NO OBJECTS. What is
    under here is the journal's own text, and a plain removal would take it on
    either platform. The rule this file now answers to is per MODULE and not per
    directory, and that is the point of it: "which of these trees has a `.git` in
    it" is the judgement every removal call site used to ask and it came back wrong
    more than once. On a tree with no read-only file the helper's second half never runs, so
    uniformity inside a repository-building tool costs nothing and removes the
    judgement.
    """
    from _suite import remove_tree   # tools/_suite.py says why the import is here
    remove_tree(os.path.join(fx["root"], "docs", "audit", "journal"))


def ledger_rows(fx):
    root = os.path.join(fx["root"], ".claude", "usage")
    paths = []
    for name in sorted(os.listdir(root) if os.path.isdir(root) else []):
        if name.endswith(".jsonl"):
            paths.append(os.path.join(root, name))
    return _read_jsonl(paths)


def write_transcript(fx, session):
    """A transcript with two priced assistant turns. Returns its path.

    The counts are chosen so the two turns cannot be confused with one: a scan that
    read only the first, or read the file twice, produces a different total either
    way.
    """
    root = os.path.join(fx["root"], "transcripts")
    if not os.path.isdir(root):
        os.makedirs(root)
    path = os.path.join(root, session + ".jsonl")
    turns = [
        {"type": "assistant", "timestamp": "2026-08-24T10:00:00Z",
         "gitBranch": FIXTURE_BRANCH,
         "message": {"id": "m1", "model": "claude-opus-5",
                     "usage": {"input_tokens": 100, "output_tokens": 50,
                               "cache_creation_input_tokens": 0,
                               "cache_read_input_tokens": 0}}},
        {"type": "assistant", "timestamp": "2026-08-24T10:05:00Z",
         "gitBranch": FIXTURE_BRANCH,
         "message": {"id": "m2", "model": "claude-opus-5",
                     "usage": {"input_tokens": 200, "output_tokens": 80,
                               "cache_creation_input_tokens": 0,
                               "cache_read_input_tokens": 0}}},
    ]
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(t) for t in turns) + "\n")
    return path


def bash_payload(fx, command):
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash",
            "session_id": "git-fixture", "cwd": fx["root"],
            "tool_input": {"command": command}}


def edit_payload(fx, target, event):
    return {"hook_event_name": event, "tool_name": "Edit",
            "session_id": "git-fixture", "cwd": fx["root"],
            "tool_input": {"file_path": target,
                           "old_string": "in_progress", "new_string": "done"}}


def decision_of(text):
    """`(permissionDecision, reason)` from a hook's stdout, or `(None, None)`.

    Silence is `(None, None)` and so is unparseable output, which the callers tell
    apart by also reading the raw text: a guard that started printing a traceback
    would otherwise look exactly like a guard that allowed the call.
    """
    try:
        block = (json.loads(text) or {}).get("hookSpecificOutput") or {}
    except Exception:
        return None, None
    return block.get("permissionDecision"), block.get("permissionDecisionReason")


# --- running ------------------------------------------------------------------
def run_checks(fx, checks=None):
    """`[{"name", "ok", "detail"}]` for every check, in order.

    A check that RAISES becomes a failing row rather than aborting the run: the
    remaining checks are independent, and a runner that stopped at the first
    exception would report one defect where there were four. The exception text is
    the detail, so nothing is swallowed.
    """
    out = []
    for name, fn in (checks if checks is not None else CHECKS):
        try:
            ok, detail = fn(fx)
        except Exception as exc:
            ok, detail = False, "raised %s: %s" % (type(exc).__name__, exc)
        out.append({"name": name, "ok": bool(ok), "detail": detail})
    return out


def render(result, stream=None):
    """Print the verdict. Returns the exit code."""
    out = stream if stream is not None else sys.stdout
    if result.get("problem"):
        out.write("git pipeline: NOT CHECKED - %s\n" % result["problem"])
        return 1
    rows = result["checks"]
    failed = [r for r in rows if not r["ok"]]
    out.write("git pipeline: %d check(s) against a real repository at %s\n"
              % (len(rows), result["root"]))
    for row in rows:
        out.write("  %-4s %s\n" % ("ok" if row["ok"] else "FAIL", row["name"]))
        if not row["ok"]:
            out.write("       %s\n" % (row["detail"],))
    if not rows:
        # A filter that narrowed to nothing must not read as a clean run. This is
        # unreachable from `CHECKS` and reachable from a caller passing its own.
        out.write("  NOTHING RAN, which is not the same answer as nothing wrong\n")
        return 1
    if failed:
        out.write("BROKEN: %d of %d check(s) failed\n" % (len(failed), len(rows)))
        return 1
    out.write("OK: the deterministic half of the pipeline works on a real "
              "repository.\n")
    out.write("    The Claude-driven half - explorer, executor, reviewer - is not "
              "gateable and is not claimed here.\n")
    return 0


def main(argv):
    if "-h" in argv or "--help" in argv:
        sys.stdout.write(__doc__.strip() + "\n")
        return 0
    keep = "--keep" in argv
    root = tempfile.mkdtemp(prefix="audit-git-fixture-")
    try:
        fx = build_fixture(root)
        if fx.get("problem"):
            result = {"problem": fx["problem"], "root": root, "checks": []}
        else:
            result = {"problem": None, "root": root, "checks": run_checks(fx)}
        if "--json" in argv:
            print(json.dumps(result, indent=1, sort_keys=True))
            return 1 if (result["problem"]
                         or not result["checks"]
                         or any(not r["ok"] for r in result["checks"])) else 0
        code = render(result)
        if keep:
            print("fixture kept at %s" % root)
        return code
    finally:
        if not keep:
            # `root` IS a git repository with commits in it, so its loose
            # objects are read-only and `shutil.rmtree` cannot unlink them on
            # windows - with `ignore_errors=True` it would leave `.git/objects/**`
            # in the system temp and say nothing at all.
            from _suite import remove_tree   # tools/_suite.py says why here
            remove_tree(root)


# --- selftest -----------------------------------------------------------------
def _cases(check):
    # The detail is what FAILED, not what the function is for: a red case whose
    # detail is a docstring tells the reader nothing they did not already have.
    check("k1 THE LIVE CLAIM: the deterministic half of the pipeline runs against "
          "a real git repository. Every check below is about this runner; this one "
          "is about the product, and it is the reason the file exists",
          _live_run()["ok"], _live_run()["text"])

    # The runner's own fail-loud paths. Each of these is a way for this gate to
    # report nothing while looking healthy, which is the only way a gate can lie.
    text = io.StringIO()
    code = render({"problem": None, "root": "/nowhere", "checks": []}, text)
    check("k2 a run with NO checks is a FAILURE, not a clean sheet - a filter that "
          "narrowed to nothing must never be spelled the way 'nothing wrong' is: "
          "%r" % (text.getvalue().strip()[-60:],),
          code == 1 and "NOTHING RAN" in text.getvalue())

    text = io.StringIO()
    code = render({"problem": "git is not on PATH", "root": "/nowhere",
                   "checks": []}, text)
    check("k3 a fixture that could not be BUILT is reported as not checked, and "
          "fails - 'the repository could not be made' and 'the pipeline is fine' "
          "are the two answers this must never merge",
          code == 1 and "NOT CHECKED" in text.getvalue())

    # A check that raises must become one failing row, not an aborted run. Driven
    # with a fabricated check list, so the real ones are not disturbed.
    def _boom(_fx):
        raise ValueError("a probe blew up")

    def _fine(_fx):
        return True, "nothing to say"

    rows = run_checks({}, (("x1 explodes", _boom), ("x2 is fine", _fine)))
    check("k4 a check that RAISES becomes one failing row and the rest still run - "
          "a runner that stopped at the first exception would report one defect "
          "where there were four: %r" % ([(r["name"], r["ok"]) for r in rows],),
          [r["ok"] for r in rows] == [False, True]
          and "a probe blew up" in rows[0]["detail"])

    text = io.StringIO()
    code = render({"problem": None, "root": "/nowhere", "checks": rows}, text)
    check("k5 ...and the verdict names the failing check and carries its detail, "
          "rather than a count somebody has to go looking for",
          code == 1 and "x1 explodes" in text.getvalue()
          and "a probe blew up" in text.getvalue())

    # The second direction for k2/k3/k5: an all-green run must NOT print any of
    # those sentinels. Without this, a renderer that always said BROKEN would pass
    # every case above.
    text = io.StringIO()
    code = render({"problem": None, "root": "/nowhere",
                   "checks": [{"name": "x3", "ok": True, "detail": "d"}]}, text)
    check("k6 an all-green run exits 0, says the limit it does NOT cover, and "
          "carries none of the failure sentinels - the case a renderer that always "
          "failed would break: %r" % (text.getvalue().strip()[-70:],),
          code == 0 and "not gateable" in text.getvalue()
          and "BROKEN" not in text.getvalue()
          and "NOTHING RAN" not in text.getvalue())

    # The isolation, asserted rather than assumed. This is the variable that made a
    # case pass for the wrong reason on the machine that wrote it.
    env = fixture_env("/tmp/x")
    _pinned = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM",
               "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
               "GIT_COMMITTER_EMAIL", "HOME", "USERPROFILE")
    # The detail lists the keys THIS case pins, not everything with GIT in its
    # name: the inherited environment carries a token variable, and printing the
    # whole family into a CI log to describe four of them is a bad trade.
    check("k7 the fixture environment pins every lookup that could reach the "
          "machine's own git or session, and REMOVES the session id rather than "
          "setting it: %r" % ([k for k in _pinned if k in env],),
          env["HOME"] == "/tmp/x" and env["USERPROFILE"] == "/tmp/x"
          and env["GIT_CONFIG_GLOBAL"].startswith("/tmp/x")
          and env["GIT_CONFIG_SYSTEM"].startswith("/tmp/x")
          and env["GIT_AUTHOR_EMAIL"] == FIXTURE_EMAIL
          and "CLAUDE_CODE_SESSION_ID" not in env)

    check("k8 ...and the pinned config paths name a file the fixture never "
          "creates, which git reads as empty - pointing them at a file that "
          "exists would substitute one ambient config for another",
          not os.path.exists(fixture_env("/tmp/x")["GIT_CONFIG_GLOBAL"]))

    check("k9 every check in the table has a distinct id and a callable, so the "
          "table cannot silently lose one to a copied line",
          len(set(n.split()[0] for n, _f in CHECKS)) == len(CHECKS)
          and all(callable(f) for _n, f in CHECKS))

    check("k10 every command this drives resolves to a file that exists - a "
          "renamed script would otherwise fail every check at once and name none "
          "of them",
          all(_resolve_script(n) is not None
              for n in ("resolve-branch.py", "repair-commits.py",
                        "audit-journal.py", "verify-invariants.py"))
          and os.path.isfile(LAUNCHER))

    # The Windows spelling is built from a literal backslash, NOT from `os.sep`,
    # so this case asks the same question on both platforms. The second half is
    # the reason the first one matters: it reads the separator out of `hooks.json`
    # instead of restating it, so the tool keeps driving the launcher the way the
    # product does even if that command line is ever rewritten.
    _bs = chr(92)
    _win = "C:" + _bs + "plug" + _bs + "hooks" + _bs + "py-launch.sh"
    _hooks_json = io.open(os.path.join(HOOKS_DIR, "hooks.json"),
                          encoding="utf-8").read()
    check("k12 the launcher is handed to `sh` spelled the way `hooks.json` "
          "spells it - `py-launch.sh` splits $0 on \"/\" to find its own "
          "directory, so a native Windows path sends it looking for every hook "
          "in the CALLER's directory and every guard exits without deciding: %r"
          % (_sh_arg(_win),),
          _sh_arg(_win) == "C:/plug/hooks/py-launch.sh"
          and _bs not in _sh_arg(_win)
          and "/hooks/py-launch.sh" in _hooks_json
          and LAUNCHER.endswith("/hooks/py-launch.sh"))

    check("k11 a hook's silence and a hook's decision are told apart, and so is "
          "output that is not JSON at all - a guard printing a traceback must not "
          "read as a guard that allowed the call",
          decision_of("") == (None, None)
          and decision_of("Traceback (most recent call last):") == (None, None)
          and decision_of(json.dumps({"hookSpecificOutput": {
              "permissionDecision": "deny",
              "permissionDecisionReason": "because"}})) == ("deny", "because"))

    _interpreter_cases(check)
    _shim_cases(check)


def _shim_cases(check):
    """The fake interpreters k13-k15 stand on, asked about apart from the checks
    that use them: a shim that does not behave on the platform it was written for
    turns those cases red for a reason that names the shim nowhere."""
    nt_fail = _shim_spec("python3", 7, True)
    nt_pass = _passthrough_spec("python", "C:\\Py 3\\python.exe", True)
    check("k18 the nt shims are batch files a PATHEXT lookup finds and `cmd` runs - "
          "a `.cmd` name, CRLF line ends on every line, the exit code asked for "
          "(7, not a fixed 1) and a forwarder that quotes its target (a path with a "
          "space) and passes `%%*` on: %r %r" % (nt_fail, nt_pass),
          nt_fail == ("python3.cmd", "@exit /b 7\r\n")
          and nt_pass == ("python.cmd", '@"C:\\Py 3\\python.exe" %*\r\n')
          and all(b.count("\n") == b.count("\r\n") for _, b in (nt_fail, nt_pass)))

    posix_fail = _shim_spec("python3", 7, False)
    posix_pass = _passthrough_spec("python", "/opt/py 3/python", False)
    check("k19 ...and the posix shims are untouched by the nt branch - no extension "
          "(PATH lookup there is by exact name), a shebang, LF only, `exec` with "
          "the arguments forwarded: %r %r" % (posix_fail, posix_pass),
          posix_fail == ("python3", "#!/bin/sh\nexit 7\n")
          and posix_pass == ("python", '#!/bin/sh\nexec "/opt/py 3/python" "$@"\n'))

    root = tempfile.mkdtemp(prefix="audit-git-shim-selftest-")
    try:
        names = ("python3", "py")
        d = _shim_dir(root, 7, names)
        want = dict(_shim_spec(n, 7, os.name == "nt") for n in names)
        got = {}
        for entry in sorted(os.listdir(d)):
            with io.open(os.path.join(d, entry), "rb") as fh:
                got[entry] = fh.read().decode("utf-8")
        check("k20 `_shim_dir` writes one file per name and each is byte for byte "
              "what the spec says for THIS platform - read back in binary, so a "
              "newline translated on the way to disk shows: %r" % (sorted(got),),
              got == want and len(got) == len(names))
    finally:
        from _suite import remove_tree   # tools/_suite.py says why here
        remove_tree(root)

    _cmd_shim_run_cases(check)


def _cmd_shim_run_cases(check):
    """k21-k24: the assumptions about Windows that no other platform can check.

    Each is a separate case because they fail separately and the remedy differs:
    k21 is the PATHEXT lookup, k22 is `subprocess` running a batch file from a
    list argv with no shell, k23 and k24 are the argument tail and the exit code
    getting through `cmd`. Values go in the LABEL because a passing case prints no
    detail.
    """
    from _harness import skip
    if os.name != "nt":
        skip(check, "k21-k24",
             "running `.cmd` shims needs `cmd.exe` and a Windows PATHEXT lookup; "
             "k18-k20 cover what can be asked here", True)
        return
    root = tempfile.mkdtemp(prefix="audit-git-cmd-selftest-")
    env = dict(os.environ)
    try:
        fail_dir = _shim_dir(root, 3, ("python3",))
        found = shutil.which("python3", path=fail_dir)
        check("k21 `shutil.which` finds the `.cmd` shim by its bare name on a PATH "
              "holding only that directory, with PATHEXT=%r: found=%r"
              % (os.environ.get("PATHEXT"), found),
              bool(found) and found.lower().endswith(".cmd")
              and os.path.dirname(found).lower() == fail_dir.lower())

        zero_dir = _shim_dir(root, 0, ("python3",))
        zero = shutil.which("python3", path=zero_dir)
        code3, out3 = run([found], root, env) if found else (None, "")
        code0, out0 = run([zero], root, env) if zero else (None, "")
        check("k22 a found `.cmd` runs from a list argv with no shell and its exit "
              "code comes back as written - 3 for the shim built to exit 3, 0 for "
              "the one built to exit 0: codes=%r,%r output=%r,%r"
              % (code3, code0, out3.strip()[:60], out0.strip()[:60]),
              code3 == 3 and code0 == 0)

        pass_dir = tempfile.mkdtemp(prefix="shims-", dir=root)
        _write_shim(pass_dir, _passthrough_spec("python", sys.executable, True))
        via = shutil.which("python", path=pass_dir)
        codea, outa = run([via, "-c", "import sys; sys.stdout.write('ran')"],
                          root, env) if via else (None, "")
        check("k23 the forwarder passes a quoted argument holding a space, a "
              "semicolon and parentheses through `%%*` intact - the probe "
              "`interpreter_problem` sends: found=%r code=%r output=%r"
              % (via, codea, outa.strip()[:60]),
              codea == 0 and outa.strip() == "ran")

        codeb, outb = run([via, "-c", "import sys; sys.exit(5)"],
                          root, env) if via else (None, "")
        check("k24 ...and the exit code of what the forwarder ran is the exit code "
              "of the forwarder (5, not 0): code=%r output=%r"
              % (codeb, outb.strip()[:60]), codeb == 5)
    finally:
        from _suite import remove_tree   # tools/_suite.py says why here
        remove_tree(root)


def _shim_dir(root, exit_code, names=LAUNCHER_INTERPRETERS):
    """A directory holding one fake for each of `names`, each exiting `exit_code`.

    Faithful to the fault rather than to a mock: a real file found by PATH lookup and
    executed, which answers every invocation - `-c`, a script path, anything - the way
    a Store shim or a dangling install does. Exit 0 is the other fake, the one that
    resolves and "works" without running anything.
    """
    d = tempfile.mkdtemp(prefix="shims-", dir=root)
    for name in names:
        _write_shim(d, _shim_spec(name, exit_code, os.name == "nt"))
    return d


# WHAT WINDOWS DOES WITH THESE, from the documentation rather than from memory.
# `shutil.which` consults PATHEXT (falling back to a default list that carries `.CMD`)
# to find a command given without its extension, and reads it from the PROCESS
# environment, not from the `path` it is handed. `subprocess` needs no `shell=True`
# to run a batch file, which the OS launches in a system shell; the arguments are
# then parsed by that shell's rules, so a forwarder's `%*` sees the quoting
# `list2cmdline` produced. `k21`-`k24` ask the real machine each of those; the
# specs below are pure so `k18`-`k20` can pin the bytes everywhere.
def _shim_spec(name, exit_code, nt):
    """`(filename, body)` for a fake `name` that exits `exit_code`.

    `nt` is a parameter, not read from `os.name`, so the Windows spelling is a value
    a case on any platform can compare. The batch file ends its lines CRLF, the
    form Windows tools write, and `k18` counts every line end.
    """
    if nt:
        return name + ".cmd", "@exit /b %d\r\n" % exit_code
    return name, "#!/bin/sh\nexit %d\n" % exit_code


def _passthrough_spec(name, target, nt):
    """`(filename, body)` for a `name` that runs `target` with every argument it was
    given and exits with its status - the working interpreter of `k15` and `k23`."""
    if nt:
        return name + ".cmd", '@"%s" %%*\r\n' % target
    return name, '#!/bin/sh\nexec "%s" "$@"\n' % target


def _write_shim(directory, spec):
    """Write `spec` into `directory` byte for byte (`newline=""`: no translation) and
    make it executable; returns its path."""
    path = os.path.join(directory, spec[0])
    with io.open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(spec[1])
    os.chmod(path, 0o755)
    return path


def _path_with(first, env):
    """`env` with `first` ahead of everything already on PATH."""
    return dict(env, PATH=first + os.pathsep + env.get("PATH", ""))


def _interpreter_cases(check):
    root = tempfile.mkdtemp(prefix="audit-git-interp-selftest-")
    base = dict(os.environ)
    saved_path = os.environ.get("PATH")
    try:
        broken = _shim_dir(root, 1)
        silent = _shim_dir(root, 0)
        env_broken = _path_with(broken, base)
        said = interpreter_problem(env_broken, root)
        check("k13 the case named in the description: a PATH whose python3, python "
              "and py all resolve to an interpreter that cannot run is reported as "
              "an unusable interpreter and never passes - %r"
              % ((said or "")[:90],),
              said is not None and "will run" in said
              and all(n in said for n in LAUNCHER_INTERPRETERS)
              and "exit 1" in said)

        said = interpreter_problem(_path_with(silent, base), root)
        check("k14 ...and an interpreter that resolves and exits 0 WITHOUT running "
              "anything is unusable too - silence must not read as a working "
              "interpreter: %r" % ((said or "")[:90],),
              said is not None and "output ''" in said)

        # The allow case, from the other side: a broken python3 is searched FIRST,
        # and a working `python` (a pass-through to the real interpreter) after it.
        # The launcher falls through a broken candidate to the next name, so must this.
        working = tempfile.mkdtemp(prefix="shims-", dir=root)
        _write_shim(working, _passthrough_spec("python", sys.executable,
                                               os.name == "nt"))
        env_mixed = dict(base, PATH=os.pathsep.join(
            [_shim_dir(root, 1, ("python3",)), working, base.get("PATH", "")]))
        problem = interpreter_problem(env_mixed, root)
        check("k15 ALLOW: a broken python3 AHEAD of a working one is not a problem - "
              "the launcher falls through to the next candidate that answers, so "
              "refusing here would fail a machine whose hooks run: %r" % (problem,),
              problem is None)

        os.environ["PATH"] = broken + os.pathsep + (saved_path or "")
        sub = os.path.join(root, "fixture")
        os.makedirs(sub)
        fx = build_fixture(sub)
        problem = fx.get("problem") or ""
        text = io.StringIO()
        code = render({"problem": fx.get("problem"), "root": sub, "checks": []}, text)
        check("k17 build_fixture stops at the interpreter, before any git work: no "
              "repository is made, the problem names the interpreter, and the "
              "verdict is NOT CHECKED with exit 1 - not a wall of rows blaming the "
              "hooks: %r" % (problem[:70],),
              "will run" in problem and not os.path.exists(os.path.join(sub, ".git"))
              and code == 1 and "NOT CHECKED" in text.getvalue())
    finally:
        if saved_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = saved_path
        from _suite import remove_tree   # tools/_suite.py says why here
        remove_tree(root)

    launcher = io.open(os.path.join(HOOKS_DIR, "py-launch.sh"),
                       encoding="utf-8").read()
    check("k16 the interpreter names probed here are the ones `py-launch.sh` loops "
          "over, in its order - a name added to the launcher and not here would be "
          "a candidate this check never looks at",
          "for py in %s; do" % " ".join(LAUNCHER_INTERPRETERS) in launcher)


# THE LIVE RUN, memoised. Every case above is about the runner and costs nothing;
# k1 builds a real repository and drives the whole pipeline through it, and calling
# it twice would double the wall clock of this suite for one label.
_LIVE = {}


def _live_run():
    """{"ok": bool, "text": str} - the whole gate, run once, against a real repo."""
    if not _LIVE:
        root = tempfile.mkdtemp(prefix="audit-git-fixture-selftest-")
        try:
            fx = build_fixture(root)
            if fx.get("problem"):
                _LIVE.update({"ok": False, "text": fx["problem"]})
            else:
                rows = run_checks(fx)
                bad = [(r["name"], r["detail"]) for r in rows if not r["ok"]]
                _LIVE.update({"ok": not bad and bool(rows), "text": repr(bad)})
        finally:
            # THIS IS THE SITE THAT WAS LIVE RATHER THAN THEORETICAL:
            # the windows leg of CI runs the whole sweep, the sweep runs this
            # file's `--selftest` with the temp roots pinned at a scratch
            # directory, and it refuses a file that left anything in it. A
            # repository removed by a call that cannot unlink a read-only object
            # is exactly that debris.
            from _suite import remove_tree   # tools/_suite.py says why here
            remove_tree(root)
    return _LIVE


def _selftest():
    from _suite import run          # the house runner; tools/_suite.py says why here
    return run(_cases)


if __name__ == "__main__":
    _output.safe_stdio()
    args = sys.argv[1:]
    for _a in args:
        if _a not in ("--selftest", "--json", "--keep", "-h", "--help"):
            sys.stderr.write("usage: check-git-pipeline.py [--json | --keep | "
                             "--selftest]\n")
            raise SystemExit(2)
    if "--selftest" in args:
        raise SystemExit(_selftest())
    raise SystemExit(main(args))
