#!/usr/bin/env python3
"""
Is the setup itself there — an interpreter, a git root, a config, a manifest?

Split out of `audit-doctor.py`. These six checks are the ones every other check
in the doctor is standing on: `check_config` returns the `cfg`/`cfg_mod` pair
the rest take as arguments, `check_git` returns the git root, `check_manifest`
returns the manifest and the path it was read from. That is why they are one
module rather than two — the file's own `# --- checks: environment ---` and
`# --- checks: config & manifest ---` markers are kept below, but the seam
between them is a heading, not a dependency, and nothing else in the doctor can
run before all six have.

It reuses the checks that already exist rather than reimplementing them, which
is also why the three imports below are IMPORTS and not `_load(...)` calls:
`_config_rules`, `_manifest_rules` and `_status_facts` are the library halves
that came out from under `validate-config.py`, `validate-manifest.py` and
`audit-status.py`, and reaching the commands instead is what put four entries in
`_deps.KNOWN_LAYER_DEBT` before those splits.

The manifest rules are what set this module's floor: `_manifest_rules` moved up
a layer when it was cut into five, so its consumers had to sit above it.

This module carries no `--selftest` of its own; its cases live in
`tests/test__doctor_setup.py` - see
`tests/_harness.py`.
"""
import json
import os
import io
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time

# The path bootstrap: byte-identical in every `.py` under `scripts/`, counted by
# `_output.path_preamble_violations()`. It walks UP to the directory holding
# `_output.py` instead of counting `dirname()` calls, so it does not encode how deep
# this file sits and keeps working if the file is moved into a subdirectory.
# `install_path()` then adds that directory AND every subdirectory of it holding a
# `.py`: the folders are LABELS, NOT NAMESPACES, and every sibling below is still
# reached by a bare basename.
_anchor_dir = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_dir, "_output.py")):
    _anchor_up = os.path.dirname(_anchor_dir)
    if _anchor_up == _anchor_dir:
        raise ImportError("audit plugin: walked to the filesystem root from %s "
                          "without finding _output.py - the scripts/ anchor is "
                          "gone and no sibling can be imported" % (__file__,))
    _anchor_dir = _anchor_up
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()

import _doctor_report as _base  # noqa: E402  (Report, the loader, the constants)
import _manifest_rules  # noqa: E402  (the manifest rules - imported, not loaded)
import _status_facts  # noqa: E402  (rollup/readiness/gate facts)
import _manifest_vocab  # noqa: E402  (PROPOSAL_STATUS: the manifest's own words)
import _config_rules  # noqa: E402  (the audit.config.json rules)
import _warning_groups as _wg  # noqa: E402  (the shape a repeated warning prints in)
import _merge_install  # noqa: E402  (what a merge-driver install is, read back)
import _claude_home  # noqa: E402  (Claude Code's own install records, fail-open)

# Thin module-level aliases, not copies: the bodies below were moved out of
# `audit-doctor.py` unchanged, and an alias keeps them reading the same names
# while there is still exactly one definition of each. A case pins the identity.
_load = _base._load
_HOOKS = _base._HOOKS
LAUNCHER_INTERPRETERS = _base.LAUNCHER_INTERPRETERS


# --- checks: environment --------------------------------------------------------
def check_interpreter(rep):
    """Which interpreter the guard hooks will actually resolve.

    py-launch.sh walks python3 -> python -> py with shell builtins only. If none
    resolve, the blocking guards emit a manual-approval prompt rather than failing
    open - loud, but it means the guards are not enforcing anything."""
    found = [name for name in LAUNCHER_INTERPRETERS if shutil.which(name)]
    if not found:
        rep.finding("interpreter",
                    "none of %s is on PATH, so every guard hook falls back to a "
                    "manual-approval prompt and enforces nothing"
                    % ", ".join(LAUNCHER_INTERPRETERS),
                    "install Python 3 and make sure it is on the PATH Claude Code sees")
        return
    launcher = os.path.join(_HOOKS, "py-launch.sh")
    if not os.path.exists(launcher):
        rep.finding("interpreter", "py-launch.sh is missing from %s" % _HOOKS)
        return
    rep.ok("interpreter",
           "hooks will use %s (candidates on PATH: %s)" % (found[0], ", ".join(found)))


# --- the containment layer the guards lean on (P0-S) ----------------------------
# The plugin's secret guards match the TEXT of a tool call; they never observe I/O.
# What actually CONTAINS a read is the harness sandbox, plus the permission system's
# deny rules. Neither belongs to this plugin, and neither was ever checked -- so a
# repo could run with both switched off, every guard green, and nothing saying so.
#
# WHAT THIS CAN OBSERVE, AND WHAT IT CANNOT. Claude Code exposes no environment
# variable carrying sandbox state (`CLAUDECODE` says a subprocess was spawned by it,
# not that the subprocess is sandboxed), and this command is read-only by
# construction, so it may not probe by attempting a write. Settings FILES are the
# whole basis available. Two of the merge layers sit outside them -- managed/MDM
# policy and a `--settings` flag on the command line -- and both outrank everything
# here, so "not declared" is reported as NOT ESTABLISHED and never as "off". That
# distinction is the entire reason this check grades the way it does.
SETTINGS_SCOPES = ("project local", "project", "user")
# The one recommended set of permission rules, named by the path a user's
# checkout of this repository shows it at; the doctor never reads the file.
PERMISSIONS_TEMPLATE = "plugins/audit/templates/permissions-deny.example.json"


def settings_sources(project, home=None):
    """The settings files this check can read, HIGHEST precedence first.

    The order is Claude Code's own, minus the two layers no file can show us."""
    home = home if home is not None else os.path.expanduser("~")
    return (
        (os.path.join(project, ".claude", "settings.local.json"), "project local"),
        (os.path.join(project, ".claude", "settings.json"), "project"),
        (os.path.join(home, ".claude", "settings.json"), "user"),
    )


def read_settings(project, home=None):
    """([(scope, obj)] highest precedence first, ["scope: reason"] unreadable).

    An unparseable settings file is RETURNED as a problem rather than skipped:
    a file the harness also cannot read is silently not applying the very rules
    this check is looking for, and reporting "no rule found" for it would name
    the wrong cause."""
    found, broken = [], []
    for path, scope in settings_sources(project, home=home):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                obj = json.load(fh)
        except Exception as exc:
            broken.append("%s (%s): %s" % (scope, path, exc))
            continue
        if isinstance(obj, dict):
            found.append((scope, obj))
        else:
            broken.append("%s (%s): not a JSON object" % (scope, path))
    return (found, broken)


def sandbox_state(sources):
    """(enabled, scope) for `sandbox.enabled` -- (None, None) when no file says.

    A scalar key does not merge across scopes: the highest-precedence file that
    defines it decides, which is why `sources` arrives in that order. None is a
    THIRD value, not a falsy second one -- "nobody declared it" and "declared
    false" are different facts and the caller grades them differently."""
    for scope, obj in sources:
        sandbox = obj.get("sandbox")
        if isinstance(sandbox, dict) and "enabled" in sandbox:
            return (bool(sandbox["enabled"]), scope)
    return (None, None)


def _is_env_read_deny(rule):
    """True for a deny rule that refuses to READ a dotenv file.

    `Edit(.env*)` is deliberately not enough: it stops a write, and the leak this
    is about is a read. A `!`-prefixed argument is a carve-out: it exempts a path
    from an earlier rule in the same list and refuses nothing itself, so it is
    never counted as the rule this row is looking for."""
    text = str(rule).strip()
    head, sep, rest = text.partition("(")
    if not sep or not rest.endswith(")"):
        return False
    arg = rest[:-1].strip()
    if arg.startswith("!"):
        return False
    return head.strip().lower() in ("read", "grep") and ".env" in arg


def env_deny_rules(sources):
    """Every dotenv READ-deny rule, across every scope. Rule LISTS merge in
    Claude Code rather than overriding, so all of them count, not the first."""
    out = []
    for _scope, obj in sources:
        perms = obj.get("permissions")
        if not isinstance(perms, dict):
            continue
        for rule in perms.get("deny") or []:
            if _is_env_read_deny(rule) and str(rule) not in out:
                out.append(str(rule))
    return out


def check_sandbox(rep, project, home=None):
    """Is the containment layer this plugin's guards assume actually there?

    TWO ROWS, GRADED BY THE DOCTOR'S OWN TAXONOMY rather than by how alarming the
    subject sounds. FINDING means broken now; WARNING means it will bite later.

      * sandbox   - explicitly off is broken now (the guards are text matchers and
                    nothing else is containing anything). Not declared is a
                    WARNING that says what could not be established and why, since
                    a managed policy or a `--settings` flag could be enabling it
                    out of this command's sight. Reporting that as "off" would be
                    a claim with no basis, which is the defect this whole item is
                    about repeating in a new place.
      * env rules - a missing deny rule beside a working sandbox will bite later.
                    A missing deny rule beside an explicitly DISABLED sandbox is
                    broken now, and both halves of that are read off a file: at
                    that point the only thing between a secret and the transcript
                    is a regex over the text of a tool call, which is exactly what
                    the live report walked through. A missing deny rule with the
                    sandbox UNATTESTED is a WARNING - see below.

    WHY THE UNATTESTABLE CASE IS A WARNING AND NOT A FINDING. It was a finding,
    and `/audit:doctor` exits non-zero on one - so a repo that had configured
    neither layer began failing the doctor, in CI, on upgrade, having asked for
    nothing. That is the symptom; it is not the argument. A FINDING here would
    assert that the layer is ABSENT, and absence is precisely what this check
    cannot establish: settings files are the entire basis, managed/MDM policy and
    a `--settings` flag both outrank them, and a read-only diagnostic may not
    probe by writing. "I cannot see either layer" and "neither layer is there"
    are different claims, and grading them the same is this repo's own recurring
    defect - a claim without the basis that would make it true - committed by the
    very check written to name that defect elsewhere. So the WARNING says which
    of the two it is, and points at the fix rather than disappearing.

    Explicitly DISABLED stays a FINDING and must: that one IS established, by the
    file that says so, and softening it would trade one baseless claim for
    another. The suite pins the difference at the exit code, in both directions
    at once.
    """
    sources, broken = read_settings(project, home=home)
    for line in broken:
        rep.warn("settings", "unreadable settings file - the rules in it are not "
                 "applying, here or in the harness: %s" % line,
                 "fix the JSON, or delete the file to fall back to the scope below it")

    enabled, scope = sandbox_state(sources)
    if enabled is False:
        rep.finding("sandbox",
                    "sandbox.enabled is false in %s settings - the only layer that "
                    "can contain a secret read is off, and this plugin's guards "
                    "match the text of a tool call, not I/O" % scope,
                    "set sandbox.enabled true, and sandbox.allowUnsandboxedCommands "
                    "\"forbid\" to close the per-call escape hatch")
    elif enabled is True:
        rep.ok("sandbox", "sandbox.enabled is true in %s settings" % scope)
    else:
        rep.warn("sandbox",
                 "no readable settings file declares `sandbox` - this cannot be "
                 "attested. Claude Code exposes no environment variable for it, "
                 "managed policy and a --settings flag both outrank these files, "
                 "and a read-only diagnostic may not probe by writing",
                 "declare sandbox.enabled in .claude/settings.json so the setup "
                 "states its own posture, or check the /sandbox panel")

    rules = env_deny_rules(sources)
    if rules:
        rep.ok("secret rules",
               "a permission deny rule refuses dotenv reads: %s"
               % ", ".join(rules))
        return
    detail = ("no permission deny rule refuses reading a dotenv file "
              "(looked for Read(...)/Grep(...) naming .env across %s settings)"
              % ", ".join(SETTINGS_SCOPES))
    fix = ("merge %s into .claude/settings.json, keeping its deny entries in "
           "their order (QUICKSTART.md names what it costs); the plugin's own "
           "guard is a text matcher and cannot see a value loaded indirectly "
           "(direnv, dotenv, a test harness)" % PERMISSIONS_TEMPLATE)
    if enabled is True:
        rep.warn("secret rules", detail, fix)
    elif enabled is False:
        rep.finding("secret rules",
                    "%s - and sandbox.enabled is false in %s settings, so "
                    "nothing outside this plugin is containing a secret read"
                    % (detail, scope),
                    fix)
    else:
        rep.warn("secret rules",
                 "%s, and the sandbox could not be established either - so "
                 "neither containment layer is confirmed, for different "
                 "reasons: the deny rule is absent from the files read, the "
                 "sandbox is merely unattested. This plugin's guards match the "
                 "INTENT in a tool call and never the I/O, so those two layers "
                 "are what actually contains a read (SECURITY.md)" % detail,
                 fix)


def check_git_instructions(rep, project, home=None):
    """Where the effective `includeGitInstructions` setting comes from.

    A plugin cannot set this for its users - `plugin.json` carries only `agent`
    and `subagentStatusLine` - so this is read-only, the same contract
    `check_sandbox` already keeps for a scalar setting: the env var outranks
    every settings file, and among the files the highest-precedence one that
    DEFINES the key decides (`settings_sources`'s own order). Reported as OK
    in every branch - this is documentation, not a posture this plugin can
    grade - and the README's cost section names the setting and the
    recommendation; this row only says what is actually in effect, and where
    that reading came from."""
    env = os.environ.get("CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS")
    if env is not None and env.strip().lower() not in ("", "0", "false", "no"):
        rep.ok("git instructions",
               "off (env) - CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS is set, so "
               "Claude Code's built-in git instructions are left out of "
               "every session's context")
        return
    sources, _broken = read_settings(project, home=home)
    for scope, obj in sources:
        if "includeGitInstructions" in obj:
            if obj["includeGitInstructions"] is False:
                rep.ok("git instructions",
                       "off (%s settings) - includeGitInstructions is false, "
                       "so Claude Code's built-in git instructions are left "
                       "out of every session's context" % (scope,))
            else:
                rep.ok("git instructions",
                       "on (%s settings) - includeGitInstructions is set and "
                       "not false, so Claude Code's built-in git instructions "
                       "are present" % (scope,))
            return
    rep.ok("git instructions",
           "on (default) - neither CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS nor "
           "includeGitInstructions is declared anywhere this command can "
           "read, so Claude Code's built-in git instructions are present in "
           "every session")


# --- the plugin's own files -------------------------------------------------------
# WHY THIS PRODUCT OWES THE CHECK MORE THAN MOST. It installs hooks that run on
# every tool call, so "are those files the ones that were published" is the first
# question a careful operator asks, and until this row there was no way to ask it.
#
# WHAT CAN ACTUALLY BE ASKED, which is what decides the shape. There is no
# signature and no shipped digest, and inventing one here would be a manifest this
# plugin wrote about itself - which answers nothing an attacker who could edit the
# files could not also rewrite. What DOES exist is git: a marketplace install of a
# `github` source is a clone, and a clone can be asked whether its tracked files
# still match the commit it is on. A copy Claude Code installed into its plugin
# CACHE is not a clone, but its install record names the commit it was made from
# and the marketplace clone beside it holds that commit, so the cache copy is
# compared with `git archive` of it. Both records are files Claude Code writes and
# does not document, read fail-open. Where none of that is available the row says so and
# claims nothing - an installation this cannot verify is reported as unverifiable,
# never as clean, which is the same rule every other basis in this command follows.
_INTEGRITY_TIMEOUT = 10
_ARCHIVE_TIMEOUT = 60
# What a commit's full name looks like, for the HEAD this row carries. HEAD is
# asked with `--verify -q` and the answer kept only when it has this shape:
# plain `rev-parse HEAD` on an unborn branch whose tree holds an entry named
# `HEAD` (or `head`, where the filesystem folds case) exits 0 and prints the
# word. `_scoped_commit.head_sha` is the one reader of HEAD, and it sits in a
# layer above this module (`_deps.LAYERS`), so its question is asked again here
# rather than imported; `tests/test__doctor_setup.py` holds the two shapes to
# one answer.
_OBJECT_NAME = re.compile(r"\A(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")


def _git_out(argv, cwd):
    """(stdout, None) or (None, why) - one git read, never raising."""
    try:
        proc = subprocess.run(argv, cwd=cwd, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,
                              timeout=_INTEGRITY_TIMEOUT)
    except Exception as exc:
        return (None, exc.__class__.__name__)
    if proc.returncode != 0:
        return (None, (proc.stderr or b"").decode("utf-8", "replace")
                .strip().splitlines()[:1] or ["git exited non-zero"])
    return (proc.stdout.decode("utf-8", "replace"), None)


def _archive_files(clone, sha, sub):
    """`(files, why)` - `{relpath: bytes}` of every regular file under `sub` in
    `git archive <sha>` of `clone`, or None beside git's own refusal."""
    argv = ["git", "-C", clone, "archive", "--format=tar", sha]
    if sub:
        argv += ["--", sub]
    try:
        proc = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=_ARCHIVE_TIMEOUT)
    except Exception as exc:
        return None, exc.__class__.__name__
    if proc.returncode != 0:
        return None, ((proc.stderr or b"").decode("utf-8", "replace").strip()
                      .splitlines()[:1] or ["git archive exited non-zero"])[0]
    prefix = (sub.rstrip("/") + "/") if sub else ""
    files = {}
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            files[member.name[len(prefix):]] = tar.extractfile(member).read()
    return files, None


# Where the code that runs lives: an unpublished file here is named in the row.
_CODE_DIRS = ("hooks", "scripts")


def _header_matches(plugin_root, rel, published):
    """The published source a `__pycache__` file belongs to when its header is
    source-stamped (flags 0) and records that source's mtime and size as the
    cache copy has them, else None. A matching header is exactly the condition
    under which Python EXECUTES the file - and says nothing about the body."""
    parts = rel.split("/")
    if len(parts) < 2 or parts[-2] != "__pycache__" or not parts[-1].endswith(".pyc"):
        return None
    source = "/".join(parts[:-2] + [parts[-1].split(".")[0] + ".py"])
    if source not in published:
        return None
    try:
        with open(os.path.join(plugin_root, *rel.split("/")), "rb") as fh:
            head = fh.read(16)
        st = os.stat(os.path.join(plugin_root, *source.split("/")))
    except OSError:
        return None
    if len(head) < 16 or int.from_bytes(head[4:8], "little") != 0:
        return None
    if (int.from_bytes(head[8:12], "little") == int(st.st_mtime) & 0xFFFFFFFF
            and int.from_bytes(head[12:16], "little") == st.st_size & 0xFFFFFFFF):
        return source
    return None


def _body_matches(plugin_root, rel, source):
    """Whether the bytecode after the header is what THIS interpreter compiles
    from the published source now - a restore inside one second at one size, or
    a `cp -p` of an edited-then-restored file, leaves a matching header over a
    stale body, and only a fresh compile tells the two apart."""
    import marshal
    import py_compile
    import tempfile
    work = tempfile.mkdtemp(prefix="doctor-pyc-")
    try:
        with open(os.path.join(plugin_root, *rel.split("/")), "rb") as fh:
            have = fh.read()[16:]
        # The body embeds the path the source was IMPORTED by, which is not always
        # its plain path (a hook reaching `scripts/` imports `hooks/../scripts/x.py`),
        # so the fresh compile is given that same recorded name. Loading the code
        # object executes nothing, and this is a file Python already runs.
        recorded = marshal.loads(have).co_filename
        fresh = os.path.join(work, "fresh.pyc")
        py_compile.compile(os.path.join(plugin_root, *source.split("/")),
                           cfile=fresh, dfile=recorded, doraise=True)
        with open(fresh, "rb") as fh:
            want = fh.read()[16:]
        return have == want
    except Exception:
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _bytecode_kind(plugin_root, rel, published):
    """`fresh` (header and body match a compile of the published source by this
    interpreter), `header-only` (another interpreter's file with a matching
    header, whose body this one cannot compile to compare), or None - named."""
    source = _header_matches(plugin_root, rel, published)
    if source is None:
        return None
    tag = rel.split("/")[-1].split(".")
    if len(tag) < 3 or tag[1] != sys.implementation.cache_tag:
        return "header-only" if len(tag) >= 3 else None
    return "fresh" if _body_matches(plugin_root, rel, source) else None


def _unpublished(plugin_root, published):
    """`(extras, fresh)` - every file under `_CODE_DIRS` that `published` does not
    hold, sorted, except bytecode Python wrote from a published source that still
    matches it, which is only counted: that is every install's own bytecode, and a
    line naming it on every run is read past. Stale or foreign bytecode is named."""
    extras, fresh, header_only = [], 0, 0
    for sub in _CODE_DIRS:
        for base, dirs, names in os.walk(os.path.join(plugin_root, sub)):
            dirs.sort()
            for name in names:
                rel = os.path.relpath(os.path.join(base, name),
                                      plugin_root).replace(os.sep, "/")
                if rel in published:
                    continue
                kind = _bytecode_kind(plugin_root, rel, published)
                if kind == "fresh":
                    fresh += 1
                elif kind == "header-only":
                    header_only += 1
                else:
                    extras.append(rel)
    return sorted(extras), fresh, header_only


def _rewrite_note(record, project):
    """The sentence naming the install that rewrote a shared cache, or ""."""
    later = record.get("rewrittenBy")
    if not later:
        return ""
    if _claude_home.same_dir(later["project"], project):
        whose = "for this project"
    elif later["project"]:
        whose = "from another project, %s," % (later["project"],)
    else:
        whose = "naming no project"
    return ("a later install %s rewrote the shared cache (%s scope, updated %s), "
            "so its commit is the one compared"
            % (whose, later["scope"], later["lastUpdated"] or "at no recorded time"))


def _unshallow_fix(clone):
    """The fix line when `clone` is shallow, else None: a complete clone that
    lacks a commit gains nothing from being unshallowed."""
    shallow, _why = _git_out(["git", "-C", clone, "rev-parse",
                              "--is-shallow-repository"], clone)
    if (shallow or "").strip() != "true":
        return None
    return ("the marketplace clone is shallow, so fetch its history: git -C %s "
            "fetch --unshallow" % (shlex.quote(clone),))


def cache_integrity(plugin_root, home, project=None):
    """The same question as `plugin_integrity`, for a copy that is not a checkout.

    -> the same shape, plus `basis`, and `fix` when a shallow clone is why there
    is no answer. The record read is `project`'s own, and where a later install
    rewrote the shared directory its commit is compared instead
    (`_claude_home.install_record`). Every file the recorded commit publishes under
    the plugin's directory is compared byte for byte. A file the cache holds and
    the commit does not is not COMPARED - it has nothing to be compared with -
    and it is not harmless either: `__pycache__/*.pyc` beside a published `.py`
    is what Python executes when its recorded source size and mtime match. So
    every such file under `hooks/` and `scripts/`, where the code that runs
    lives, is NAMED in `extras` - except bytecode whose header records its
    published source AND whose body matches a fresh compile of that source by
    this interpreter, counted in `freshBytecode`, and another interpreter's
    bytecode with a matching header, counted apart in `headerOnlyBytecode`
    because its body is not verified. The verdict stays about published files.
    Unverifiable only when a side is missing: no install record, no recorded
    commit, no clone, or a clone that does not hold the commit."""
    out = {"verdict": "unverifiable", "detail": "", "modified": [], "commit": None}
    record, why = _claude_home.install_record(plugin_root, home, project)
    if record is None:
        out["detail"] = ("the installed copy is neither a git checkout nor a copy "
                         "Claude Code's install record names (%s; %s)"
                         % (why, _claude_home.UNDOCUMENTED))
        return out
    sha = (record["rewrittenBy"] or record)["gitCommitSha"]
    rewrite = _rewrite_note(record, project)
    if not sha:
        out["detail"] = ("installed_plugins.json records no commit for %s (%s)"
                         % (plugin_root, _claude_home.UNDOCUMENTED))
        return out
    clone, sub, why = _claude_home.marketplace_source(home, record["marketplace"])
    if clone is None:
        out["detail"] = ("installed_plugins.json records commit %s for this copy, "
                         "but the marketplace clone that would hold it is not "
                         "known: %s (%s)" % (sha[:12], why, _claude_home.UNDOCUMENTED))
        return out
    files, why = _archive_files(clone, sha, sub)
    if files is None or not files:
        out["detail"] = ("the marketplace clone at %s cannot produce commit %s "
                         "that installed_plugins.json records for this copy (%s)"
                         % (clone, sha[:12], why or "no file under %s" % (sub,)))
        if rewrite:
            out["detail"] += "; " + rewrite
        if files is None:
            out["fix"] = _unshallow_fix(clone)
        return out
    changed = []
    for rel in sorted(files):
        try:
            with open(os.path.join(plugin_root, *rel.split("/")), "rb") as fh:
                same = fh.read() == files[rel]
        except OSError:
            same = False
        if not same:
            changed.append(rel)
    extras, fresh, header_only = _unpublished(plugin_root, files)
    out["extras"] = extras
    out["freshBytecode"] = fresh
    out["headerOnlyBytecode"] = header_only
    out["commit"] = sha[:12]
    out["basis"] = ("git archive of %s from the marketplace clone at %s, the "
                    "commit installed_plugins.json records for this copy - %s, "
                    "as is known_marketplaces.json" % (sha[:12], clone,
                                                       _claude_home.UNDOCUMENTED))
    if rewrite:
        out["basis"] += "; " + rewrite
    out["verdict"] = "modified" if changed else "clean"
    out["modified"] = changed
    return out


def plugin_integrity(plugin_root, project=None, home=None):
    """Do the installed plugin's own files still match what its checkout records?

    -> {"verdict", "detail", "modified", "commit"} with verdict one of
       `clean`, `modified`, `dev`, `unverifiable`

    `dev` is its own answer and not a quiet `clean`. When the installed copy IS
    the repository being worked in, "does it match what was published" is not the
    question being asked of it - the working tree is supposed to differ, that is
    what working on it means - and `guard-edits` already carves the same case out
    for the same reason. Reporting an author's own edits as tampering is how a
    check teaches its reader to skip it.

    The comparison is over TRACKED files only, and that is a stated limit rather
    than an oversight: an untracked file inside the plugin directory is not a
    modification of anything published, and git's own answer for it depends on
    ignore rules this check does not own. What it catches is the thing worth
    catching - a shipped file whose bytes are not the shipped bytes.
    """
    out = {"verdict": "unverifiable", "detail": "", "modified": [],
           "commit": None}
    if not shutil.which("git"):
        out["detail"] = ("git is not on PATH, and git is the only record of what "
                         "this copy should contain")
        return out
    top, why = _git_out(["git", "-C", plugin_root, "rev-parse", "--show-toplevel"],
                        plugin_root)
    if top is None:
        return cache_integrity(plugin_root, home or _claude_home.claude_home(),
                               project)
    root = top.strip()
    if project:
        # `guard-edits`' own test, borrowed rather than re-derived: the plugin
        # living inside the consuming repository IS the development case, and the
        # two must agree about it or one of them refuses what the other exempts.
        try:
            here = os.path.realpath(str(project))
            installed = os.path.realpath(str(plugin_root))
            if (os.path.realpath(root) == here or installed == here
                    or installed.startswith(here + os.sep)):
                out["verdict"] = "dev"
                out["detail"] = ("the installed copy is this repository's own "
                                 "working tree")
                return out
        except Exception:
            pass
    head, _why = _git_out(["git", "-C", plugin_root, "rev-parse", "--verify",
                           "-q", "HEAD"], plugin_root)
    head = (head or "").strip()
    out["commit"] = head[:12] if _OBJECT_NAME.match(head) else None
    status, why = _git_out(
        ["git", "-C", plugin_root, "status", "--porcelain", "-uno", "--",
         plugin_root], plugin_root)
    if status is None:
        out["detail"] = ("git could not report on the installed copy (%s)"
                         % (why if isinstance(why, str) else why[0],))
        return out
    changed = [ln[3:].strip() for ln in status.splitlines() if ln.strip()]
    if changed:
        out["verdict"] = "modified"
        out["modified"] = changed
        return out
    out["verdict"] = "clean"
    return out


def check_plugin_files(rep, project, plugin_root=None, integrity=None):
    """Are the plugin's own installed files the ones that were published?

    EVERY VERDICT IS OK OR WARNING, AND A MODIFICATION IS THE LOUDEST WARNING
    RATHER THAN A FINDING. `check_sandbox` settled the same argument on the same
    shape and the reasoning transfers word for word: `/audit:doctor` exits
    non-zero on a finding, so grading this one would fail CI for anyone who has
    deliberately patched their own copy, and for every developer of this plugin
    whose project directory is not the checkout. What the row must do is make the
    difference UNMISSABLE and name the file - which it does, in a sentence nobody
    reads as routine - rather than decide an exit code on evidence that a local
    edit and a tampered install share.
    """
    root = plugin_root or _output.PLUGIN_ROOT
    state = integrity if integrity is not None else plugin_integrity(root, project)
    against = ("the commit its checkout is on" if not state.get("basis")
               else "the commit it was installed from")
    basis = (" (basis: %s)" % state["basis"]) if state.get("basis") else ""
    if state.get("extras"):
        basis += ("; not compared, because the commit does not publish them - and "
                  "bytecode executes: %s" % (_output.some_of(state["extras"]),))
    if state.get("freshBytecode"):
        basis += ("; %d bytecode file(s) not listed whose header records its "
                  "published source and whose body matches a fresh compile of it "
                  "by this interpreter" % (state["freshBytecode"],))
    if state.get("headerOnlyBytecode"):
        basis += ("; %d bytecode file(s) for another interpreter not listed: the "
                  "header records its published source, and the body is not "
                  "verified - this interpreter cannot compile it to compare"
                  % (state["headerOnlyBytecode"],))
    if state["verdict"] == "modified":
        rep.warn("plugin files",
                 "the installed plugin's tracked files do NOT match %s (%s): %s. "
                 "These files run on every tool call, so this is worth answering "
                 "before anything else in this report%s"
                 % (against, state["commit"] or "unknown commit",
                    _output.some_of(state["modified"]), basis),
                 "re-install the plugin (/plugin -> Installed -> update), or if "
                 "the change is yours, commit it so the record says so")
        return state
    if state["verdict"] == "clean":
        rep.ok("plugin files",
               "the installed plugin's tracked files match %s (%s)%s"
               % (against, state["commit"] or "unknown commit", basis))
        return state
    if state["verdict"] == "dev":
        rep.ok("plugin files",
               "%s - so 'matches what was published' is not the question being "
               "asked of it, and the review of the commit is what answers it "
               "here" % state["detail"])
        return state
    rep.warn("plugin files",
             "whether the installed plugin's files are the ones that were "
             "published is NOT ESTABLISHED: %s. This plugin ships hooks that run "
             "on every tool call, so that is worth knowing and this row is not "
             "saying they are fine" % state["detail"],
             state.get("fix") or
             "install it through /plugin from a marketplace source: Claude Code "
             "then records the commit the copy was made from, and keeps the "
             "marketplace clone that holds it, which is what this row compares "
             "against")
    return state


def check_git(rep, project, cfg):
    """The git root the orchestrator will run git against."""
    git_root = os.path.abspath(os.path.join(project, cfg.get("gitRoot") or "."))
    if not shutil.which("git"):
        rep.finding("git", "git is not on PATH; every mutating /audit command will stop")
        return None
    try:
        out = subprocess.run(["git", "-C", git_root, "rev-parse", "--show-toplevel"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             timeout=15)
    except Exception as exc:
        rep.finding("git", "could not run git in %s: %s" % (git_root, exc))
        return None
    if out.returncode != 0:
        rep.finding("git",
                    "%s is not a git repository" % git_root,
                    "set meta.gitRoot (and the gitRoot config key) to the repo's "
                    "path relative to this project, or run from inside the repo")
        return None
    top = out.stdout.decode("utf-8", "replace").strip()
    rep.ok("git", "git root resolves to %s" % top)
    return top


# --- checks: config & manifest --------------------------------------------------
def check_config(rep, project):
    """Config parses, validates, and which plan-gate tier it produces."""
    cfg_mod = _load("_config", "_config.py", _HOOKS)
    path = os.path.join(project, ".claude", "audit.config.json")
    cfg = cfg_mod.load(project)

    if not os.path.exists(path):
        rep.ok("config", "no .claude/audit.config.json - safe defaults are active")
        check_ci_cadence(rep, {}, path)
    elif cfg.get("_configError"):
        rep.finding("config",
                    "%s is present but unreadable (%s), so the project's custom "
                    "patterns, rules and thresholds are NOT applied"
                    % (path, cfg["_configError"]),
                    "fix the JSON; /audit:* commands refuse until it parses")
    else:
        # `_config_rules`, imported at the top rather than `_load(...)`-ed:
        # this file loading `validate-config.py` was one of the edges
        # `_deps.KNOWN_LAYER_DEBT` recorded.
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        findings, warnings = _config_rules.validate_config(raw)
        if findings:
            rep.finding("config", "; ".join(findings),
                        "fix the config, or run /audit:panel to edit it with "
                        "live validation")
        else:
            rep.ok("config", "%s parses and validates" % path)
        for w in warnings:
            rep.warn("config", w)
        check_ci_cadence(rep, raw, path)
    return cfg, cfg_mod


def check_ci_cadence(rep, raw, path):
    """The `ci.cadence` the step driver will act on, and where it came from.

    Read off the config FILE (`raw`), not the hooks' merged config: the driver
    reads the file, and a doctor reading the merge could report a setting the
    driver never sees. The absent key is SAID - a long phase with no cadence
    meets CI only at landing, and a doctor that stays quiet over that reads as a
    clean bill. A cadence the driver refuses to read is a finding, the driver's
    own reason verbatim."""
    cadence, problem = _config_rules.ci_cadence_setting(raw)
    if problem:
        rep.finding("ci cadence", "%s: %s" % (path, problem),
                    "set ci.cadence.closes (a whole number of at least 1) and/or "
                    "ci.cadence.hours (a number above 0), or remove ci.cadence")
        return
    if cadence is None:
        rep.ok("ci cadence", "ci.cadence is not set (%s), so a phase asks CI "
               "about itself at landing only" % (
                   path if os.path.exists(path) else "no config file"))
        return
    triggers = ["every %d task closes" % (cadence["closes"],)
                if cadence["closes"] else None,
                "every %g hours of phase time" % (cadence["hours"],)
                if cadence["hours"] else None]
    rep.ok("ci cadence", "ci.cadence in %s: the driver dispatches %s on ci/<phase> "
           "%s, without waiting, and reads the run at the next close"
           % (path, cadence["workflow"], " or ".join(t for t in triggers if t)))


def check_plan_gate(rep, project, cfg, cfg_mod, manifest_rel):
    """The tier the plan gate is currently in - the question people actually ask.

    When the tier is PINNED (planGate, or the legacy enforce), the line names the
    source: "deny" alone reads like evidence, and the whole point of a pinned
    tier is that the evidence did not choose it. planGate:"observe" beside a
    running phase gets a WARNING - it is the only setting that lowers the gate
    BELOW what the evidence would enforce, and someone who set it weeks ago
    deserves to hear that it is now the thing holding enforcement off."""
    state = cfg_mod.manifest_state(project, manifest_rel)
    mode = cfg_mod.plan_gate_mode(cfg, state)
    knob = cfg_mod.plan_gate_knob(cfg)
    repair = ("repair the plan file named above by hand "
              "(validate-manifest.py names every key written twice), then "
              "run /audit:doctor again")
    pinned = None
    if knob == "observe" and state.get("phaseRunning"):
        rep.warn("plan gate",
                 "observe - planGate: \"observe\" is pinned in "
                 ".claude/audit.config.json while a phase is in_progress, so "
                 "out-of-plan edits are only recorded - BELOW what the "
                 "evidence would enforce",
                 "remove planGate (or set it to \"deny\") to restore "
                 "enforcement while a phase runs")
        return
    if knob:
        pinned = ("%s - planGate: \"%s\" is pinned in .claude/audit.config.json, "
                  "so the tier is fixed regardless of what is running"
                  % (mode, knob))
    elif cfg.get("enforce") is True:
        pinned = ("deny - enforce:true is set (legacy; planGate: \"deny\" says "
                  "the same and wins when both are present), so it denies "
                  "regardless of whether a plan is running")
    if pinned:
        # A pin chooses the tier and says nothing about the plan under it, so
        # a plan that will not read is named beside the pin.
        if state.get("unreadable"):
            rep.warn("plan gate", "%s; the plan in %s cannot be read: %s"
                     % (pinned, manifest_rel, state["unreadable"]), repair)
        else:
            rep.ok("plan gate", pinned)
        return
    if state.get("unreadable"):
        # A plan that will not read holds no phase this line could name, and
        # "start a phase" is no remedy for it: the tier is deny because nothing
        # can be established, and the cause is `plan_gate_cause`'s one copy.
        rep.warn("plan gate",
                 "%s past the free file - %s" % (
                     mode, cfg_mod.plan_gate_cause(cfg, state, manifest_rel)),
                 repair)
        return
    if mode == "observe":
        # The shell-write guard shares this tier and does NOT behave the same way
        # in it: the plan gate records and reports at observe, guard-bash-writes
        # goes silent, because "no in_progress task covers this" is true of every
        # file in a repo with no plan. Said here rather than in a check of its
        # own, so the tier is computed once - and said at all because a quiet
        # guard and a broken guard look identical from the outside.
        rep.ok("plan gate",
               "observe - no manifest at %s, so out-of-plan edits are recorded and "
               "reported once per session, never blocked; the shell-write guard's "
               "plan-coverage class is silent on this tier for the same reason. Run "
               "/audit:init to enforce, or set \"planGate\": \"deny\" to enforce "
               "without a manifest" % manifest_rel)
    elif mode == "warn" and not state.get("hasPhases"):
        rep.ok("plan gate",
               "warn - the manifest at %s holds no phase yet, so out-of-plan "
               "edits are advisory. Add one (/audit:phase add) and run it to "
               "enforce" % manifest_rel)
    elif cfg_mod.plan_gate_step(cfg, state) == "nothing-running":
        stale = state.get("staleClosedPhase")
        due = state.get("signoffDuePhase")
        note = ("" if not stale else
                " (phase %s merged with no sign-off recorded - it no longer "
                "counts as running; run its gate with `run-test-gate.py --record` "
                "(or pass --no-evidence-reason), then `/audit:phase signoff %s` "
                "records the verdict that reads it done)" % (stale, stale))
        # A phase only awaiting sign-off is in_progress on the page and not running
        # by the gate's rule, so the line has to say which of the two it read -
        # "no phase is in_progress" would be false of the plan beside it.
        if due:
            head = ("deny past the free file - no phase has work in flight: "
                    "phase %s (%s) only awaits "
                    "sign-off (every task terminal, no verdict recorded), which does "
                    "not hold the gate - run its gate with `run-test-gate.py "
                    "--record` (or pass --no-evidence-reason), then `/audit:phase "
                    "signoff %s` records it"
                    % (due, state.get("signoffDueStatus"), due))
        else:
            head = ("deny past the free file - the plan in %s holds phases but "
                    "none is in_progress" % manifest_rel)
        rep.ok("plan gate",
               "%s, so an edit past this session's free file is refused before "
               "it lands. Start a phase: /audit:phase add \"<title>\" --outcome "
               "\"<what success is>\", then /audit:phase <id> (or /audit:next)%s"
               % (head, note))
    else:
        rep.ok("plan gate",
               "deny - phase %s has work in progress, so edits are held to the "
               "running plan" % (state.get("runningPhase") or "?",))


def check_manifest(rep, project, cfg):
    """Manifest exists, assembles, validates, and its shards are intact."""
    manifest_rel = cfg.get("manifestPath") or "docs/audit/audit-plan.json"
    path = os.path.join(project, manifest_rel)
    if not os.path.exists(path):
        rep.warn("manifest",
                 "no manifest at %s - the pipeline commands have nothing to run"
                 % manifest_rel,
                 "run /audit:init to generate one, or copy "
                 "templates/audit-plan.starter.json")
        return manifest_rel, None

    mio = _load("_manifest_io", "_manifest_io.py")
    try:
        manifest = mio.load_manifest(path)
    except Exception as exc:
        # The hint follows the refusal's class: a key written twice is a hand
        # delete of one copy, which no shard ref or missing file explains.
        twice = isinstance(exc, getattr(mio, "DuplicateKeyError", ()))
        rep.finding("manifest", "%s cannot be assembled: %s" % (manifest_rel, exc),
                    "delete by hand the copy that is not meant - "
                    "validate-manifest.py names every key written twice in "
                    "the plan" if twice else
                    "check the index's shard refs and that every shard file exists")
        # A missing shard is exactly what makes assembly fail, so the layout check
        # is most useful here rather than skipped. It reads the index directly.
        _check_shards(rep, path, None, mio)
        return manifest_rel, None

    # `_manifest_rules`, imported at the top rather than `_load(...)`-ed here:
    # this file loading `validate-manifest.py` was one of the edges
    # `_deps.KNOWN_LAYER_DEBT` recorded, and the rules now sit in a module every
    # consumer can import the one implementation from.
    findings, warnings = _manifest_rules.validate(manifest)
    n_phases = len(manifest.get("phases") or [])
    # Counted through `_manifest_io` rather than by hand, and the difference is not
    # cosmetic: the hand-rolled `sum(len(p.get("tasks")...))` had no isinstance
    # guard, so a manifest carrying a non-dict PHASE raised AttributeError here -
    # a doctor crashing on exactly the broken input the finding two lines below is
    # busy naming. The number is unchanged wherever it is printed: this line is
    # only read in the `else` branch, i.e. when the validator found nothing, and a
    # valid manifest has no malformed entry for `iter_tasks` to skip.
    n_tasks = sum(1 for _ in mio.iter_tasks(manifest))
    if findings:
        rep.finding("manifest",
                    "%d validator finding(s): %s"
                    % (len(findings), _output.some_of(findings, sep="; ")),
                    "fix them before running a phase - the report renders an "
                    "INVALID MANIFEST banner until they are gone")
    else:
        # Parked proposals are named here because a park-all /audit:init leaves
        # "0 phases, 0 tasks" - which reads as a dead plan unless the line says
        # the work is parked, not missing.
        #
        # THROUGH `_status_facts.is_parked_proposal`, which is the ONE place the
        # word is decided, and not because sharing is tidy. This line carried the
        # rule that was retired -- `proposed` AND a dict payload -- so a
        # payload-less proposed entry was parked for /audit:status and not for
        # /audit:doctor, and one manifest read by both surfaces answered "how
        # many are waiting on a human" twice with two numbers. Requiring the
        # payload counts what `/audit:propose materialize` can act on, which is a
        # different question; a status surface reads the status as written.
        n_parked = sum(1 for x in (manifest.get("proposals") or [])
                       if isinstance(x, dict)
                       and _status_facts.is_parked_proposal(x.get("status")))
        # Same rule as audit-status's legacy footer: a status outside
        # the proposals vocabulary is still tracked work and must be counted.
        #
        # THROUGH `_manifest_vocab.PROPOSAL_STATUS`, and the copy this replaces was
        # not merely redundant -- it was AUTHORITATIVE. This line decides
        # what counts as out-of-vocabulary, so a word added to the real vocabulary
        # would have gone on being reported here as a legacy free-form entry, by
        # the one check whose job is to tell a user their manifest is healthy.
        # `audit-status`'s footer never had the problem: it reads `statusKnown`
        # off `_proposals.proposal_rows`, which asks the same tuple.
        n_legacy = sum(1 for x in (manifest.get("proposals") or [])
                       if isinstance(x, dict)
                       and x.get("status") not in _manifest_vocab.PROPOSAL_STATUS)
        rep.ok("manifest", "%s valid (%d phases, %d tasks%s%s)"
               % (manifest_rel, n_phases, n_tasks,
                  ", %d parked proposal(s)" % n_parked if n_parked else "",
                  ", %d legacy proposal(s)" % n_legacy if n_legacy else ""))
    # Grouped BEFORE the cut, and the order matters: nineteen advisories that
    # differ only in the task they name used to fill this window on their own, so
    # the five rows the doctor has room for said one thing five times and every
    # other warning fell off the end unseen.
    for w in _wg.collapse(warnings, manifest)[:5]:
        rep.warn("manifest", w)

    _check_shards(rep, path, manifest, mio)
    _check_merge_driver(rep, path)
    return manifest_rel, manifest


def _merge_cost(facts):
    """(sentence, conflicted count) - what the layout has cost this repository, read
    off its own merges (`_merge_install.replay_merges`). A zero denominator is said
    as nothing to measure, never as no conflicts: a repository whose merges never
    changed the plan on both sides has not shown that the driver is unneeded."""
    got = _merge_install.replay_merges(facts["toplevel"], facts["manifest_rel"])
    rel = facts["manifest_rel"]
    if got["basis"]:
        return "merge history not measured: %s" % (got["basis"],), 0
    if not got["bothSides"]:
        return ("of the last %d merge(s) scanned, none changed %s on both sides - "
                "nothing to measure" % (got["scanned"], rel)), 0
    n = len(got["conflicted"])
    replay = ("replayed with git merge-tree and git's own line merge, which is what a "
              "clone without the driver runs")
    if not n:
        return ("of the %d recent merge(s) that changed %s on both sides, none "
                "conflicted in it (%s)" % (got["bothSides"], rel, replay)), 0
    return ("%d of the %d recent merge(s) that changed %s on both sides conflicted in "
            "it (%s)" % (n, got["bothSides"], rel, replay)), n


def _check_merge_driver(rep, index_path):
    """Whether THIS clone merges the manifest by record, and what not doing so has
    cost this repository.

    Two of the three pieces `/audit:layout merge-driver install` writes are per
    clone: git config is never committed, and the shim lives in the git dir. So a
    team that committed the `.gitattributes` lines still has clones that merge the
    manifest line by line, and nothing but this says so. The facts come from
    `_merge_install.status_facts` - the verb's own reading - so the doctor cannot
    disagree with `status` about what is installed.

    THE COST IS MEASURED, NOT INFERRED FROM A PHASE COUNT. A threshold ("warn at 50
    phases") is a proxy, and the cost it stands for is merges that stopped on the
    plan - which the history can count. Not installed with no conflicted merge is an
    OK line naming no command, for the reason the single-file layout line names none:
    using the driver is a choice. Not installed with conflicted merges is a WARNING,
    because then the choice is already being paid for.
    """
    facts = _merge_install.status_facts(index_path)
    if "error" in facts:
        return
    fix = "/audit:layout merge-driver install"
    cost, conflicted = _merge_cost(facts)
    if not facts["attributes"] and not facts["configured"]:
        if conflicted:
            rep.warn("merge driver", "not installed, and it is being paid for: %s" % (cost,),
                     fix)
            return
        rep.ok("merge driver", "not installed - the manifest merges line by line, so "
                               "two branches that each add a record conflict on it; %s"
               % (cost,))
        return
    if facts["attributes"] and not facts["configured"]:
        rep.warn("merge driver",
                 ".gitattributes routes %s to the audit-manifest driver and this clone "
                 "does not configure it (merge.audit-manifest.driver is %s), so merges "
                 "here fall back to a line merge; %s" % (facts["manifest_rel"],
                                                        facts["driver_value"] or "unset",
                                                        cost),
                 fix)
        return
    if not facts["attributes"]:
        rep.warn("merge driver",
                 "this clone configures the audit-manifest driver but .gitattributes does "
                 "not route %s to it, so the driver never runs; %s"
                 % (facts["manifest_rel"], cost), fix)
        return
    if not (facts["shim"] and facts["shim_root_exists"]):
        rep.warn("merge driver",
                 "the shim git runs records plugin root %s, which no longer holds the "
                 "driver - merges fall back to a line merge until it is re-installed; %s"
                 % (facts["shim_root"] or "(none)", cost), fix)
        return
    rep.ok("merge driver", "installed - %s merges by record in this clone (shim runs %s); "
                           "without it, %s" % (facts["manifest_rel"], facts["shim_root"], cost))


def _check_shards(rep, index_path, manifest, mio=None):
    """Sharded layout integrity. Moved here from ci.yml so both call one copy.

    THE LAYOUT IS READ FROM `_mio.is_sharded()`, ONCE. This used to test
    `meta.version != 3` instead, which made the doctor the only place in the tree
    with a second reading of the same fact - `audit-task`, `_proposals`,
    `repair-commits`, the panel and `_invariants` all ask the predicate. Two
    readings of one fact can disagree, and the disagreement had nowhere to
    surface: the doctor would have reported a layout no writer was in.

    So the two are now separable, and the case where they disagree is named
    rather than absorbed - see the finding below. `mio` is passed in by
    `check_manifest`, which has already loaded it; the default is for callers
    that have not.
    """
    try:
        with open(index_path, "r", encoding="utf-8") as fh:
            index = json.load(fh)
    except Exception:
        return
    mio = _load("_manifest_io", "_manifest_io.py") if mio is None else mio
    if not mio.is_sharded(index):
        # A version stamp of 3 with no shard ref ANYWHERE is not a layout choice,
        # it is an index whose stubs lost their refs - and reporting it as
        # single-file would be the silent pass, because everything that reads the
        # manifest is already assembling it as one file while the stamp says
        # otherwise. Named separately because the repair is different: restore the
        # refs, not pick a layout.
        if (index.get("meta") or {}).get("version") == 3:
            rep.finding("layout",
                        "meta.version says 3 (sharded) but no phase carries a "
                        "shard ref - the stamp and the phase stubs disagree, and "
                        "the stubs are what every reader goes by",
                        "restore the shard refs from the .bak-<UTC> in "
                        ".claude/audit-backups/, or re-split with /audit:layout sharded")
            return
        rep.ok("layout", "single-file layout - one file, one diff, no index to "
                         "keep in step; the cost is that running one phase loads "
                         "them all, and two worktrees running phases in parallel "
                         "write the same file")
        return
    base = os.path.dirname(os.path.abspath(index_path))
    missing, mismatched = [], []
    for stub in index.get("phases") or []:
        shard = (stub or {}).get("shard")
        if not shard:
            missing.append("%s has no shard ref" % (stub or {}).get("id"))
            continue
        spath = os.path.join(base, shard)
        if not os.path.exists(spath):
            missing.append(shard)
            continue
        try:
            with open(spath, "r", encoding="utf-8") as fh:
                body = json.load(fh)
            if body.get("id") != stub.get("id") or "tasks" not in body:
                mismatched.append(shard)
        except Exception:
            mismatched.append(shard)
    if missing or mismatched:
        rep.finding("layout",
                    "sharded layout broken - missing: %s; mismatched: %s"
                    % (", ".join(missing[:3]) or "none",
                       ", ".join(mismatched[:3]) or "none"),
                    "restore the shard files, or re-split with /audit:layout sharded")
    else:
        rep.ok("layout", "sharded layout intact (%d shards assemble)"
               % len(index.get("phases") or []))


def check_submodules(rep, project, cfg, manifest, git_root):
    """A task file inside a submodule kills the phase at commit time, not before."""
    if not manifest or not git_root:
        return
    gitmodules = os.path.join(git_root, ".gitmodules")
    if not os.path.exists(gitmodules):
        return
    # `_status_facts`, imported at the top rather than `_load(...)`-ed:
    # this file loading `audit-status.py` was one of the edges
    # `_deps.KNOWN_LAYER_DEBT` recorded. Only the FACTS are wanted here — the
    # ~600 lines of human rendering that used to come with them never were.
    try:
        with open(gitmodules, "r", encoding="utf-8") as fh:
            paths = _status_facts.parse_gitmodules(fh.read())
        conflicts = _status_facts.submodule_conflicts(
            manifest, paths, git_root=cfg.get("gitRoot") or "")
    except Exception as exc:
        rep.warn("submodules", "could not check submodules: %s" % exc)
        return
    if conflicts:
        rep.finding("submodules",
                    "%d task file(s) live inside a submodule, which the parent repo "
                    "cannot stage: %s"
                    % (len(conflicts),
                       _output.some_of(["%s -> %s" % (c[0], c[1])
                                        for c in conflicts])),
                    "point meta.gitRoot at the submodule to audit it directly, or "
                    "drop those files from the task(s)")
    else:
        rep.ok("submodules", "no task files inside the %d submodule(s)" % len(paths))


# --- checks: the environment of a task tree ----------------------------------------
WINDOWS_PATH_LIMIT = 260


def _ask_git(git_root, argv):
    """(returncode, stdout), or (None, why) when git could not be run at all. A
    non-zero code is returned, not raised: `git config --get` exits 1 for an UNSET
    key, which is an answer."""
    try:
        proc = subprocess.run(["git", "-C", git_root] + list(argv),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=_INTEGRITY_TIMEOUT)
    except Exception as exc:
        return None, exc.__class__.__name__
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def worktree_setup_command(cfg):
    """`executor.worktreeSetup` from the parsed config `cfg`, trimmed, or None
    when the key is absent or not a non-empty string. The one reading of the
    key outside `manage-worktrees.py`, which also refuses the bad value; the
    doctor and the drive both ask here, so neither decides on a value the other
    reads differently."""
    block = (cfg or {}).get("executor") if isinstance(cfg, dict) else None
    setup = block.get("worktreeSetup") if isinstance(block, dict) else None
    return setup.strip() if isinstance(setup, str) and setup.strip() else None


def check_worktree_env(rep, cfg, git_root, platform=None, ask=None):
    """What a task worktree starts with: its setup, and whether Windows can hold it.

    A tree is a fresh checkout, so it has no installed dependencies unless
    `executor.worktreeSetup` makes them. The absent key is SAID, not skipped: a doctor
    that stays quiet over "no setup" reads as a clean bill for a tree that will fail
    its first import. On Windows the second question is `core.longpaths` -- the root
    plus the longest tracked path against the 260-character limit -- and nothing is
    claimed about it elsewhere.

    `platform` and `ask` are seams (`sys.platform`, a git runner): the Windows branch
    must be testable on the machine that is not Windows.
    """
    ask = ask or _ask_git
    platform = sys.platform if platform is None else platform
    setup = worktree_setup_command(cfg)
    if setup:
        rep.ok("worktree env", "executor.worktreeSetup runs in each task tree "
               "and each base tree: %s (it must make everything the gate needs - "
               "the dependency install and any code generation, an ORM client "
               "generator say - and must not rewrite tracked files: a rewrite is "
               "read as a change the task never declared, an `undeclared-change` "
               "decision)"
               % (setup,))
    else:
        rep.ok("worktree env",
               "executor.worktreeSetup is not set, so a task tree is a bare "
               "checkout: no dependencies are installed in it, and only "
               ".worktreeinclude files are copied in")
    if not str(platform).startswith("win") or not git_root:
        return
    code, text = ask(git_root, ["config", "--get", "core.longpaths"])
    if code is None:
        rep.warn("worktree env", "git would not say whether core.longpaths is set (%s)"
                 % (text,))
        return
    value = text.strip().lower()
    code_ls, listing = ask(git_root, ["ls-files"])
    longest = max((len(p) for p in listing.splitlines()), default=0) if code_ls == 0 else None
    reach = ("; the git root is %d characters and the longest tracked path %d, so a "
             "tree beside it reaches about %d against the %d-character limit"
             % (len(git_root), longest, len(git_root) + 1 + longest,
                WINDOWS_PATH_LIMIT)) if longest is not None else ""
    if code == 0 and value in ("true", "1", "yes", "on"):
        rep.ok("worktree env", "core.longpaths is true%s" % (reach,))
    else:
        rep.warn("worktree env",
                 "core.longpaths is %s on this Windows machine%s"
                 % (value if code == 0 and value else "unset", reach),
                 "git config --global core.longpaths true")


# --- the hooks a wave's trees are judged by -------------------------------------
# A wave's trees are bound to their tasks by a marker only the hooks of a recent
# copy read (`task_binding`). A session runs the copy it started with, so the
# copy that decides is the one Claude Code loads, and two records name it: the
# install record (`installed_plugins.json`) and the copies that stamped
# themselves on a prompt (`running_plugin_stamps`). A stamp that has seen no
# guarded tool call within this bound is history, not a loaded copy; the number
# is the bound `_doctor_trail.IDLE_BOUND_SECONDS` uses for the same question,
# held equal by a case rather than imported (same layer).
LIVE_STAMP_SECONDS = 30 * 60
_BINDING_FILES = (("_config.py", "def task_binding("),
                  ("require-plan.py", "task_binding("))


def _root_carries_binding(root):
    """`(carries, why)` - whether the hooks under plugin root `root` define the
    task-tree binding and the plan gate calls it: True or False read off the two
    files, None beside the reason when either cannot be read."""
    for name, needle in _BINDING_FILES:
        path = os.path.join(root, "hooks", name)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, ValueError) as exc:
            return None, "%s could not be read (%s)" % (path, exc)
        if needle not in text:
            return False, "%s does not contain `task_binding`" % (path,)
    return True, ""


def hooks_task_binding(project, cfg, cfg_mod, home=None, now=None):
    """Do the hooks Claude Code loads for `project` carry the task-tree binding?

    -> {"verdict", "roots", "why"} with verdict one of
      "lacks"          some copy named by a record has hooks without it - `why`
                       names the copy, the record that named it and the file;
      "carries"        at least one copy is named, every one carries it;
      "unestablished"  nothing was named, or a named copy's hooks could not be
                       read. NOT "carries": silence about the copies is not an
                       answer about them, and `why` says what was looked for.

    `cfg_mod` is the hooks' `_config` (the stamp reader lives beside its
    writer); `home` and `now` are seams. Both records are files Claude Code or a
    hook writes, so each is read fail-open and named where it is the basis."""
    home = home or _claude_home.claude_home()
    clock = time.time() if now is None else now
    named, looked = [], []
    copy, why = _claude_home.applicable_copy(home, project)
    if copy and copy.get("installPath"):
        named.append((copy["installPath"], "installed_plugins.json"))
    else:
        looked.append("installed_plugins.json names no copy for this project (%s)"
                      % (why,))
    state_dir = cfg_mod.state_dir(pathlib.Path(project), cfg or {})
    read = cfg_mod.running_plugin_stamps(state_dir)
    live = [s for s in read["stamps"]
            if s.get("root") and clock - s.get("mtime", 0) <= LIVE_STAMP_SECONDS]
    for stamp in live:
        named.append((stamp["root"], "hook run record %s" % (
            cfg_mod.RUNNING_STAMP % stamp["session"],)))
    if not live:
        looked.append("no hook run record in %s is live within %d minutes"
                      % (state_dir, LIVE_STAMP_SECONDS // 60))
    roots, unread, seen = [], [], {}
    for root, source in named:
        key = os.path.realpath(root)
        if key in seen:
            continue
        seen[key] = True
        carries, reason = _root_carries_binding(root)
        roots.append({"root": root, "source": source, "carries": carries,
                      "why": reason})
        if carries is None:
            unread.append(reason)
    lacking = [r for r in roots if r["carries"] is False]
    if lacking:
        return {"verdict": "lacks", "roots": roots, "why": "; ".join(
            "%s (named by %s): %s" % (r["root"], r["source"], r["why"])
            for r in lacking)}
    if roots and not unread:
        return {"verdict": "carries", "roots": roots, "why": ""}
    return {"verdict": "unestablished", "roots": roots,
            "why": "; ".join(unread + looked) or "no copy was named"}


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
