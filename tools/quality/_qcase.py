"""
The shared reading of a benchmark case and candidate, and the one shape every
criterion returns - the contract `BENCHMARK.md` names and every scorer module in
this directory builds on.

A CASE is a directory holding `case.json`; a CANDIDATE is a directory holding
`candidate.json`. Their keys are documented in `tools/quality/README.md`, and
`load_case` / `load_candidate` refuse a record missing a required key rather than
scoring a half-described case.

The candidate is never measured in the tree it ran in: `fresh_tree` clones the
case's repository at the base into a scratch directory and applies the
candidate's patch there, so a run is judged on the change it left against the
base and on nothing else its working directory held. A patch that does not apply
is a result of its own (`apply-failed`), never an empty diff; a patch that
changes nothing (empty, or only bookkeeping) is the base itself, scored like any
other candidate.

BOOKKEEPING IS NEVER THE WORK. A driven run commits its own plan and journal and
may write under `.claude/`; a bare session does neither. Every patch this module
hands out or applies - the candidate's, the reference's, a mutant's - first loses
each file section whose path matches `criteria.json`'s `bookkeeping_globs`
(`drop_bookkeeping`), for both arms alike, so no scorer module ever sees those
files and no criterion can count them for or against either arm.

Every criterion returns `metric(...)`: an id from `criteria.json`, a value, the
kind of value, and the basis it was computed from. A criterion that cannot be
computed returns value None with a basis that says why - the missing basis is the
thing to say, never a default.
"""
import io
import json
import os
import re
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CRITERIA_PATH = os.path.join(HERE, "criteria.json")

CASE_KEYS = ("id", "repo", "base", "task", "files", "reference")
CANDIDATE_KEYS = ("case", "arm", "draw", "patch")

# The kinds a metric's value may be: a share in [0, 1], a pass/fail gate, a
# count, a ratio, or a flag (a count that is never a verdict on its own).
KINDS = ("share", "gate", "count", "ratio", "flag")


class CaseError(ValueError):
    """A case or candidate record that cannot be scored as written."""


def _read_json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _require(record, keys, what, path):
    missing = [k for k in keys if k not in record]
    if missing:
        raise CaseError("%s %s is missing %s" % (what, path, ", ".join(missing)))


def load_case(case_dir):
    """The case record with `dir` added; paths inside it stay relative to `dir`."""
    path = os.path.join(case_dir, "case.json")
    record = _read_json(path)
    _require(record, CASE_KEYS, "case", path)
    record["dir"] = os.path.abspath(case_dir)
    return record


def load_candidate(candidate_dir):
    """The candidate record with `dir` added."""
    path = os.path.join(candidate_dir, "candidate.json")
    record = _read_json(path)
    _require(record, CANDIDATE_KEYS, "candidate", path)
    record["dir"] = os.path.abspath(candidate_dir)
    return record


def case_path(record, rel):
    """A path the record names, resolved against the record's own directory."""
    return rel if os.path.isabs(rel) else os.path.join(record["dir"], rel)


def load_criteria(path=None):
    """The thresholds and the list of criterion ids the scorer may emit."""
    return _read_json(path or CRITERIA_PATH)


def metric(mid, value, kind, basis, items=None):
    """The one shape a criterion returns. `basis` is required and never empty."""
    if kind not in KINDS:
        raise ValueError("metric %s: kind %r is not one of %s" % (mid, kind, KINDS))
    if not basis:
        raise ValueError("metric %s: a value with no basis" % (mid,))
    return {"metric": mid, "value": value, "kind": kind, "basis": basis,
            "items": list(items or [])}


def not_applicable(mid, kind, why):
    """A criterion the case or candidate gives no basis for."""
    return metric(mid, None, kind, "not computed: %s" % (why,))


def run(argv, cwd, timeout=600, env=None):
    """`(exit, output)` of a command, stdout and stderr merged; a timeout is
    exit None with the partial output, never an exception."""
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as exc:
        out = exc.output.decode("utf-8", "replace") if exc.output else ""
        return None, out


def _git(args, cwd, timeout=600):
    return run(["git"] + list(args), cwd, timeout=timeout)


def fresh_tree(case, patch_path=None, scratch=None, globs=None):
    """`(tree, problem)`: a clone of the case's repository at its base, with
    `patch_path` applied and committed when given. `problem` is None on success,
    or the reason the tree could not be built ("apply-failed: ..."). The caller
    removes `tree` with `remove_tree`.

    Without `scratch` the root is a `tempfile.mkdtemp()`: `quality.py` pins
    the temp directory to the one `scratch_parent` accepted before it scores,
    so no tree it builds lies under a project.

    The patch is applied without its bookkeeping sections (`globs`, default
    `criteria.json`'s `bookkeeping_globs`), written to a file beside the tree
    when any was dropped. A patch left with no section - empty, or bookkeeping
    only - applies nothing: the tree is the base, with the same empty
    `candidate` commit on top that every other candidate's tree has, so a
    module reading `HEAD` against the base sees one shape for every candidate."""
    root = scratch or tempfile.mkdtemp(prefix="quality-")
    tree = os.path.join(root, "tree")
    repo = case_path(case, case["repo"])
    code, out = _git(["clone", "--quiet", "--no-checkout", "--shared", repo, tree],
                     root)
    if code != 0:
        return tree, "clone-failed: %s" % (out.strip()[-300:],)
    code, out = _git(["checkout", "--quiet", "--detach", case["base"]], tree)
    if code != 0:
        return tree, "checkout-failed: %s" % (out.strip()[-300:],)
    if patch_path:
        with open(patch_path, "rb") as fh:
            raw = fh.read()
        kept, dropped = drop_bookkeeping(raw, globs)
        if dropped:
            patch_path = os.path.join(root, "patch-without-bookkeeping")
            with open(patch_path, "wb") as fh:
                fh.write(kept)
        if kept.strip():
            code, out = _git(["apply", "--binary", "--index", patch_path], tree)
            if code != 0:
                return tree, "apply-failed: %s" % (out.strip()[-300:],)
        code, out = _git(["-c", "user.name=quality", "-c",
                          "user.email=quality@invalid", "commit", "--quiet",
                          "--no-verify", "--allow-empty", "-m", "candidate"], tree)
        if code != 0:
            return tree, "commit-failed: %s" % (out.strip()[-300:],)
    return tree, None


def remove_tree(tree):
    """Remove a tree `fresh_tree` built, read-only git objects included.

    A failed removal makes both the path and its directory writable before the
    retry: windows refuses to delete a read-only file, and posix refuses to
    unlink any entry of a directory it may not write."""
    root = os.path.dirname(tree)

    def _writable(func, path, _exc):
        os.chmod(os.path.dirname(path), 0o700)
        os.chmod(path, 0o700)
        func(path)
    shutil.rmtree(root, onerror=_writable)


def _diff_path(line):
    """The new path a `diff --git a/<old> b/<new>` line names."""
    parts = line.split(" b/", 1)
    return parts[1] if len(parts) == 2 else line.split()[-1]


def glob_match(path, pattern):
    """Whether repo-relative `path` matches `pattern`, where `**` crosses
    directories and `*` and `?` stay inside one - so `changelog.d/*.md` holds no
    file of a subdirectory, while `docs/audit/**` holds every file under it. A
    `**/` stands for any run of directories, none included, so `**/*.png`
    holds a `.png` at the root as well as one deeper down."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.match("".join(out) + r"\Z", path.replace("\\", "/")) is not None


def matches_any(path, globs):
    return any(glob_match(path, g) for g in globs)


def bookkeeping_globs(criteria=None):
    """The globs naming files a run keeps for itself rather than as its work."""
    return list((criteria or load_criteria())["bookkeeping_globs"])


def drop_bookkeeping(patch, globs=None):
    """`(kept, dropped)`: `patch` (text or bytes, returned as the same type)
    without every `diff --git` section whose new path matches one of `globs`
    (default `bookkeeping_globs()`), and the sorted paths it dropped.

    Nothing dropped returns `patch` unchanged, byte for byte. When every section
    is dropped, `kept` is empty, the text before the first section included: a
    patch of bookkeeping only changes nothing. The split is done on bytes, so a
    text line that is not UTF-8 reaches `git apply` as it was written."""
    globs = bookkeeping_globs() if globs is None else list(globs)
    is_text = not isinstance(patch, bytes)
    data = patch.encode("utf-8") if is_text else patch
    preamble, sections = [], []
    for line in data.splitlines(True):
        if line.startswith(b"diff --git "):
            path = _diff_path(line.rstrip(b"\r\n").decode("utf-8", "replace"))
            sections.append([path, [line]])
        elif sections:
            sections[-1][1].append(line)
        else:
            preamble.append(line)
    dropped = sorted(set(p for p, _lines in sections if matches_any(p, globs)))
    if not dropped:
        return patch, []
    kept_sections = [b"".join(lines) for p, lines in sections
                     if not matches_any(p, globs)]
    kept = b"".join(preamble + kept_sections) if kept_sections else b""
    return (kept.decode("utf-8") if is_text else kept), dropped


_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_patch(text):
    """`{path: {"added": [line numbers in the new file], "removed": [line
    numbers in the old file], "binary": bool, "status": "A"|"M"|"D",
    "hunks": count of `@@` hunks}}` for a unified git diff. Renames are read
    as the new path.

    The `+++` / `---` file headers are read only between a file's `diff --git`
    line and its first hunk: inside a hunk, a removed line whose text is `--`
    (a markdown rule) or an added one whose text is `++` is a content line
    and is counted."""
    files = {}
    current = None
    in_header = False
    old_line = new_line = 0
    for line in text.splitlines():
        if line.startswith("diff --git "):
            path = _diff_path(line)
            current = files.setdefault(path, {"added": [], "removed": [],
                                              "binary": False, "status": "M",
                                              "hunks": 0})
            in_header = True
            continue
        if current is None:
            continue
        if in_header and line.startswith("new file mode"):
            current["status"] = "A"
        elif in_header and line.startswith("deleted file mode"):
            current["status"] = "D"
        elif line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            current["binary"] = True
        elif line.startswith("@@"):
            m = _HUNK.match(line)
            if m:
                old_line, new_line = int(m.group(1)), int(m.group(3))
                current["hunks"] += 1
                in_header = False
        elif in_header and (line.startswith("+++") or line.startswith("---")):
            continue
        elif line.startswith("+"):
            current["added"].append(new_line)
            new_line += 1
        elif line.startswith("-"):
            current["removed"].append(old_line)
            old_line += 1
        elif line.startswith(" "):
            old_line += 1
            new_line += 1
    return files


def read_text(path):
    with io.open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def candidate_patch(candidate, globs=None):
    """The candidate's patch text without its bookkeeping sections - the text
    `fresh_tree` applies, so what a module parses is what the tree holds."""
    text = read_text(case_path(candidate, candidate["patch"]))
    return drop_bookkeeping(text, globs)[0]


def candidate_bookkeeping(candidate, globs=None):
    """The sorted paths `candidate_patch` leaves out of the candidate's patch."""
    text = read_text(case_path(candidate, candidate["patch"]))
    return drop_bookkeeping(text, globs)[1]


def reference_patch(case, globs=None):
    """The reference solution as a patch text, without its bookkeeping sections:
    `reference.patch` when the case carries one, else `git diff --binary
    base..commit` in the case's repository."""
    ref = case["reference"]
    if ref.get("patch"):
        return drop_bookkeeping(read_text(case_path(case, ref["patch"])), globs)[0]
    repo = case_path(case, case["repo"])
    code, out = _git(["diff", "--binary", case["base"], ref["commit"]], repo)
    if code != 0:
        raise CaseError("reference diff failed: %s" % (out.strip()[-300:],))
    return drop_bookkeeping(out, globs)[0]


def is_test_path(path):
    """A file the case treats as a test: under a `tests/` directory, or whose
    name starts `test_`, or ends `_test` before the Python extension."""
    name = os.path.basename(path)
    return ("tests/" in "/" + path or name.startswith("test_")
            or name.endswith("_test" + ".py"))


# --- where scratch trees may live -----------------------------------------------
# The variable naming the directory every scratch tree is made under, when the
# command line names none.
SCRATCH_ENV = "QUALITY_TMP"


def project_marker_above(path):
    """The nearest `.git` (a directory, or the file a linked worktree holds) or
    `.claude` directory at or above `path`, resolved first, or None.

    A tool walking upward from a scratch tree for its project stops at the
    first of these, so a tree built below one is scored as part of that
    project rather than on its own."""
    current = os.path.realpath(path)
    while True:
        git = os.path.join(current, ".git")
        claude = os.path.join(current, ".claude")
        if os.path.exists(git):
            return git
        if os.path.isdir(claude):
            return claude
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def scratch_parent(override=None):
    """The directory every scratch tree is made under: `override`, else
    `$QUALITY_TMP`, else `tempfile.gettempdir()`. Raises CaseError when it is
    not a directory, or when a `.git` or `.claude` lies at or above it,
    naming that path."""
    parent = override or os.environ.get(SCRATCH_ENV) or tempfile.gettempdir()
    if not os.path.isdir(parent):
        raise CaseError("the scratch directory %s is not a directory" % (parent,))
    found = project_marker_above(parent)
    if found:
        raise CaseError("the scratch directory %s lies under %s, so a suite "
                        "walking upward from a scored tree would take that "
                        "for its project; name a directory with no .git or "
                        ".claude above it (--tmp DIR or %s)"
                        % (parent, found, SCRATCH_ENV))
    return parent


# --- what a scorer may do inside a candidate copy -------------------------------
# The programs a candidate's commands must never reach on the operator's
# machine: a redirected HOME does not stop a child starting the real CLI, which
# then acts with the operator's credentials.
REFUSED_PROGRAMS = ("claude", "gh", "az")
REFUSED_EXIT = 97
# The session variables a candidate's commands never see: the scoring session's
# own Claude and plugin state must not steer what the candidate's code does.
DROPPED_ENV_PREFIXES = ("CLAUDE_", "AUDIT_")
DROPPED_ENV_NAMES = ("CLAUDECODE",)
# The names a child's temp directory is read from, posix and windows.
TEMP_ENV_NAMES = ("TMPDIR", "TEMP", "TMP")


def _refusing_scripts(bin_dir):
    """A posix script and a windows `.cmd` for each refused program, each
    exiting `REFUSED_EXIT` with a message on stderr."""
    for name in REFUSED_PROGRAMS:
        posix = os.path.join(bin_dir, name)
        with io.open(posix, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("#!/bin/sh\necho 'quality scorer: %s is refused inside a "
                     "candidate copy' >&2\nexit %d\n" % (name, REFUSED_EXIT))
        os.chmod(posix, 0o755)
        with io.open(posix + ".cmd", "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write("@echo quality scorer: %s is refused inside a candidate copy "
                     "1>&2\n@exit /b %d\n" % (name, REFUSED_EXIT))


def candidate_env(scratch):
    """The environment of every command a scorer runs inside a candidate copy:
    HOME (and USERPROFILE) at `scratch/home`, the temp directory (TMPDIR, TEMP,
    TMP) at `scratch/tmp`, every `CLAUDE_*`, `AUDIT_*` and `CLAUDECODE`
    variable dropped, and PATH opening with `scratch/bin`, which holds refusing
    `claude`, `gh` and `az` scripts. `scratch` is created when absent; the
    caller removes it.

    The temp directory moves with the home: a candidate's suite builds its
    fixtures under it, and the scorer's own may lie under a directory a suite
    walking upward takes for a project."""
    home = os.path.join(scratch, "home")
    bin_dir = os.path.join(scratch, "bin")
    tmp = os.path.join(scratch, "tmp")
    for path in (home, bin_dir, tmp):
        if not os.path.isdir(path):
            os.makedirs(path)
    _refusing_scripts(bin_dir)
    env = dict((k, v) for k, v in os.environ.items()
               if k not in DROPPED_ENV_NAMES
               and not k.upper().startswith(DROPPED_ENV_PREFIXES))
    env["HOME"] = home
    env["USERPROFILE"] = home
    for name in TEMP_ENV_NAMES:
        env[name] = tmp
    env["PATH"] = os.pathsep.join(p for p in (bin_dir, env.get("PATH", "")) if p)
    return env


def write_refusal(root, rel):
    """None when a scorer may write `rel` inside the copy at `root`, else why
    not: a path that is absolute or climbs out, a destination that is a symlink
    or sits under one, or one whose real path leaves the copy. A symlink is
    refused even when it points inside, because writing through it replaces a
    file other than the one named."""
    if os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
        return "refused: outside the copy"
    real_root = os.path.realpath(root)
    current = root
    for part in [p for p in rel.replace("\\", "/").split("/") if p]:
        current = os.path.join(current, part)
        if os.path.islink(current):
            return "refused: symlink"
    real = os.path.realpath(os.path.join(root, rel))
    if not (real == real_root or real.startswith(real_root + os.sep)):
        return "refused: outside the copy"
    return None
