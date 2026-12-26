#!/usr/bin/env python3
"""
The panel's WRITE side: everything a `PUT /api/*` actually does, off panel-server.py.

Split out of panel-server.py. Given a project directory this is the whole
path from a request body to bytes on disk and a row in the journal: the lock that
makes a write safe against a running /audit command (`_acquire_write_lock` /
`_release_write_lock`), the change rows that let the panel say what a save WOULD
change and then prove it changed exactly that (`_flat_paths`, `_config_changes`,
`_composition_changes`, `_fmt_change`), the tamper-evident record of it
(`_journal`), and the four writers themselves -- `write_config` (and the
Settings form's door to it, `write_config_patch` / `apply_config_patch`),
`apply_composition` (with `_reject_unknown` / `apply_composition_patch` /
`_touched_phase_ids` / `_write_back`), plus the two wholesale-replace endpoints
`write_policy` and `write_areas` that go THROUGH them rather than beside them.

Where this module sits: ABOVE _loader / _manifest_io / _areas / _policy /
_panel_settings / _panel_state, and BELOW panel-server. It must never import
panel-server -- one of its cases says so. The DAG is
_panel_state -> _panel_write -> panel-server.

panel-server.py keeps a thin module-level alias for every name moved here, so its
PUT/POST routes and the rest of the suite keep referring to them unchanged.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__panel_write.py`, byte-identical labels and all - see
`tests/_harness.py`. One of them reads panel-server.py's source
and pins all 17 alias lines this module's names are re-exported through, exactly
as written, so a rename on either side is caught rather than absorbed.

BOUNDARY DECISIONS -- names this module shares with the read side:

  * `_atomic_write_json`. The read-side split deliberately left it in
    panel-server; it is the one WRITE the read side never makes, so it moved HERE and is
    aliased back. It stays a wrapper rather than being inlined as
    `_mio.atomic_write_json(...)` at each of its call sites: `indent=2` is this
    panel's byte shape, and spelling it at every call site is that many places for
    one of them to drift. The ESCAPING is not a shape this module holds at all --
    `_manifest_io` chose it once, for every writer in the plugin.

  * `_JOURNAL` / `_journalmod`. The module handle moved to _panel_state, whose
    `journal_state` reads the same journal this writes. It is reached here
    through that module -- `_JOURNAL` is the SAME dict object, not a copy -- so a
    case that swaps a stub module in by mutating it in place is seen by the
    writer, by `journal_state` and by panel-server alike. Two memos would be two
    answers to "is there a journal on this install", and the case pinning the
    identity is below (and its twin is in _panel_state's suite).

  * `read_config` / `_cores` / `_within` / `_config_path` / `_manifest_path` /
    `_read_json` / `_viewer` / `_skills_of` and the lock READERS (`_lock_info`,
    `_audit_lock_dir`) come from _panel_state for the same reason: one memo, one
    answer, one implementation of "where is the manifest" on both sides of a
    save. Taking a lock is NOT among them: that is `_locks`, imported below, and
    a read-side accessor is not a door to a write.

  * The allow-lists (`_META_KEYS` / `_PHASE_KEYS` / `_TASK_KEYS`) come from
    _panel_settings, which is where the shape of a setting is decided.

Stdlib only, Python 3.8 compatible.
"""
import copy
import json
import os
import sys
import tempfile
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

import _manifest_io as _mio   # noqa: E402  (dual-format loader; single-file OR index+shards)
import _areas                 # noqa: E402  (meta.areas registry + shared resolution)
import _policy                # noqa: E402  (the capability policy + its resolution)
import _ui_theme as _theme    # noqa: E402  (the token layer + the theme compiler)
import _panel_settings        # noqa: E402  (settings-form schema + write allow-lists)
import _panel_state           # noqa: E402  (the read side this write path reads through)
# The RULE, not the command that wraps it. Loading `materialize-proposal.py`
# here worked and was still wrong: this file sits below the entry points, so the
# edge pointed upward and `_deps.layer_violations()` said so by name.
import _proposals             # noqa: E402  (the proposal lifecycle + its lock)
import _locks                 # noqa: E402  (take and give back the index lock)
import _ado_parent            # noqa: E402  (where ONE item hangs; the no-declaration marker)
import _ado_tracked           # noqa: E402  (whether ONE item belongs on the board at all)
import _warning_groups as _wg  # noqa: E402  (the shape a repeated warning prints in)
import _priority              # noqa: E402  (what a valid tier is, and who holds tier 1 -
#                                            the SAME function set-priority.py asks)
import _gate_feed             # noqa: E402  (the plan-gate feed's prune rule -
#                                            the SAME rule /audit:logs prune runs)
import _journal_io            # noqa: E402  (repo_relative_or_token: the redactor)
import _machine_paths         # noqa: E402  (executed_value_refusal: a command's own door)
import _branch                # noqa: E402  (where a phase's branch lands)
import _worktrees             # noqa: E402  (the worktree list, the sweep plan, the runner)
import _panel_discovery       # noqa: E402  (the inventory AND the portability verdict on it)
import _config_rules          # noqa: E402  (PORTABILITY_MODES: the enum this reads a tier from)
import _skill_places          # noqa: E402  (which copy of a named skill a session loads)
import _claude_home           # noqa: E402  (the user's Claude home that copy may sit in)

# The write allow-lists: what a composition patch may legally name.
_META_KEYS = _panel_settings._META_KEYS
_PHASE_KEYS = _panel_settings._PHASE_KEYS
_TASK_KEYS = _panel_settings._TASK_KEYS

# The read side, by identity — see the docstring above for why each of these is
# reached rather than reimplemented.
_cores = _panel_state._cores
_within = _panel_state._within
_config_path = _panel_state._config_path
_manifest_path = _panel_state._manifest_path
_read_json = _panel_state._read_json
read_config = _panel_state.read_config
_skills_of = _panel_state._skills_of
_viewer = _panel_state._viewer
_JOURNAL = _panel_state._JOURNAL
_journalmod = _panel_state._journalmod
_audit_lock_dir = _panel_state._audit_lock_dir
_lock_info = _panel_state._lock_info


def _not_a_json_object():
    """The refusal every write endpoint gives a body that is not an object.

    A FUNCTION returning a fresh dict, not a module constant: a shared dict is
    module state a caller could append a finding to, and the next endpoint would
    return it. The same reason `findings` lists are built per call everywhere else
    here.

    It exists because the value was written out four times, byte for byte, at four
    endpoints - and a refusal is a contract with the front end, which reads `ok` and
    renders `findings`. Four copies of one contract is three chances to reword one
    of them and not the others. (The dict KEYS around it are repeated far more often
    and correctly so: `"findings"` at 39 sites is a key name, not a duplicated fact,
    and `out[_FINDINGS]` would be worse to read at every one of them.)
    """
    return {"ok": False, "findings": ["body must be a JSON object"]}


def _atomic_write_json(path, obj):
    """The plugin's one atomic-JSON writer (`_manifest_io.atomic_write_json`),
    which owns the escaping and the machine-path scrub, at this panel's
    `indent` -- and the journal row a scrub that changed something owes.

    Every CLI verb's plan write lands here (`audit-task`'s add, start, done,
    file-return and sign-off, `set-priority`), so this is the one place above
    the journal's layer that sees each redaction as it happens. Returns the
    pointers the scrub rewrote."""
    pointers = _mio.atomic_write_json(path, obj, indent=2)
    if pointers:
        journal_redactions(path, pointers)
    return pointers


def _write_plan_json(path, obj):
    """`_atomic_write_json` under the name a plan writer reads best."""
    return _atomic_write_json(path, obj)


def save_in_layout(path, manifest):
    """Write an assembled `manifest` back in whatever layout `path` holds --
    shards and index, or one file -- and journal what the scrub rewrote.
    Returns the pointers.

    The pointers are asked of the WHOLE manifest before the split, because
    `save_sharded` answers with the files it wrote and the news is about values,
    which sit wherever the split puts them."""
    if not _mio.is_sharded(_mio.read_json(path)):
        return _atomic_write_json(path, manifest)
    pointers = _mio.planned_redactions(path, manifest)
    _mio.save_sharded(path, manifest)
    if pointers:
        journal_redactions(path, pointers)
    return pointers


def journal_redactions(path, pointers):
    """One journal row saying the write of `path` rewrote the values at
    `pointers` to drop a machine path. The `journaled` block; never raises.

    A REWRITE NOBODY IS TOLD ABOUT IS A RECORD CHANGED IN SILENCE: the scrub
    reaches values written long before it existed, and a historic sentence
    edited by a save with no row saying so is exactly what the trail is for.
    The row names the pointers and never the values -- the value is what was
    taken out. A file outside any checkout has no journal to write to, and
    then nothing is said rather than something written elsewhere."""
    project = _mio.checkout_of(path)
    mod = _journalmod()
    if not project or mod is None or not hasattr(mod, "append"):
        return {"journaled": False, "journaledWhy": "unavailable"}
    entry = _mio.redaction_entry(path, pointers)
    try:
        if hasattr(mod, "append_from_cli_why"):
            written, why = mod.append_from_cli_why(project, entry)
        else:
            written, why = mod.append(project, entry), None
    except Exception as exc:
        written, why = False, exc
    return journal_block(project, written, why)


# --- the CLI writers' shared machinery ------------------------------------------
# THREE FUNCTIONS AND A LOCK WRAPPER THAT ARE NOT THE PANEL'S, and they live here
# for the reason every other alias above does: this module is already the shared
# home the manifest-writing COMMANDS reach into (`audit-task.py` takes eight names
# from it). `set-priority.py` needs the same four, and the alternatives were both
# worse than a move — a copy in the second command is two rollbacks that will
# eventually disagree, and reaching `audit-task.py` through `_loader` is an entry
# point loading an entry point, which is the shape `KNOWN_LAYER_DEBT` exists to
# keep at zero new entries.
#
# `prefix` is a parameter on the lock wrapper because the message is the CLI's, not
# this module's: the lock library prints its OWN standard refusal and the caller
# adds only its next step.


# AN ALIAS, NOT A COPY: the walk lives in `_output.project_of_manifest`, a
# module every one of those readers can import, so the evidence ledger, the raw gate log, the report and the
# status read take the same answer the manifest-writing commands do. Two walks
# answering "which project owns this manifest" disagreed once already - one
# fell back to the manifest's own directory, left a `.claude/` there, and the
# other then took `docs/audit` for the project.
project_of_manifest = _output.project_of_manifest


# HOW A MANIFEST-WRITING COMMAND CHOOSES ITS ROOT, AS DATA AND NOT AS PROSE. The
# table used to live in `audit-task._resolve_project`'s docstring, which is the
# one place the code beside it cannot read - so the note below, which has to tell
# an operator WHY this root and not the one they are standing in, would have been
# a second telling of the rule, free to drift from the first the day the order
# changed. `set-priority.py` reaches only the first two rows because its manifest
# positional is required; the clause it prints is still this one.
#
# The KEY is what a caller passes to `project_basis`; the CLAUSE is what an
# operator reads. Order is the rule itself, top-down: keying
# the root off the cwd while the manifest was explicitly named wrote one repo's
# journal row into another's.
PROJECT_BASES = (
    ("--project-dir",
     "--project-dir named it, and an explicit root wins over everything below"),
    ("manifest argument",
     "the manifest argument named it, and the root is that file's first "
     "ancestor holding `.git`, or `.claude/` outside its docs/audit record "
     "directory (the manifest's OWN tree)"),
    ("$CLAUDE_PROJECT_DIR",
     "$CLAUDE_PROJECT_DIR named the session's project and no manifest argument "
     "narrowed it"),
    ("the working directory",
     "nothing named a project, so the working directory answered"),
)

_PROJECT_WHY = dict(PROJECT_BASES)


def project_basis(root, basis):
    """{"root", "basis", "why"} -- a resolved root carrying the row that chose it.

    A ROOT WITH NO CLAUSE IS REFUSED rather than defaulted. The whole point of
    this pair is that the claim travels with what makes it true, and a resolver
    reaching a branch this table does not name is a resolver whose order has
    grown past the table - which the caller's `main` turns into a loud internal
    error, where a bland "resolved somehow" would go unread."""
    if basis not in _PROJECT_WHY:
        raise KeyError("no PROJECT_BASES row named %r" % (basis,))
    return {"root": root, "basis": basis, "why": _PROJECT_WHY[basis]}


def standing_elsewhere(basis, cwd=None, run=None):
    """`basis` plus where the caller stands and the WARNING that owes them --
    {"root", "basis", "why", "standingIn", "diverged", "note"}.

    `note` is None on the ordinary call, which is the whole design: a command
    whose every invocation grows a paragraph is a command whose paragraphs stop
    being read, so the sentence appears only when the tree the operator is
    standing in is not the tree being written.

    A WARNING, AND DELIBERATELY NOT THE OTHER TWO. Silence is what this replaces:
    a `scope --files` run from a linked worktree with the project variable naming
    the main checkout wrote the main checkout's plan, shard, journal and evidence
    and said so nowhere - the only line naming a tree was a note about a file
    "not on disk". A REFUSAL would be wrong in the opposite direction:
    `/audit:worktree` builds exactly this pairing on purpose, and a phase running
    in a linked worktree writing the plan's own checkout is the sanctioned flow,
    so a guard that stopped it would be switched off within a day. What is left
    is the level a reader can act on without stopping - and there is something to
    act on, because the plan gate later reads the in_progress task's `files` from
    whichever manifest it finds, so a widening written to the other checkout does
    not unblock the edit it was made for.

    THE COMPARISON IS `_worktrees.same_tree` AND NOT `==`. git prints the
    RESOLVED path, and on macOS every `tempfile.mkdtemp()` and `/tmp` itself are
    symlinks into `/private` - a spelling comparison calls one directory two and
    fires the warning on every ordinary call there, which is the failure that
    would have stayed green on ubuntu CI.
    """
    here = os.getcwd() if cwd is None else cwd
    tree = _worktrees.tree_root(here, run=run)["root"]
    out = dict(basis)
    out["standingIn"] = tree
    out["diverged"] = bool(tree) and not _worktrees.same_tree(tree,
                                                             basis["root"])
    out["note"] = _wrong_tree_note(basis, tree) if out["diverged"] else None
    return out


PROJECT_BASIS_KEYS = ("root", "basis", "why", "standingIn", "diverged")


def project_basis_key(info):
    """`{"projectBasis": {...}}` for a manifest writer's `--json` block.

    The human note's twin, and shared for the reason the note is: an advisory a
    human is told and a machine is not is an advisory two consumers disagree
    about. UNCONDITIONAL, unlike the note -- there is no call on which no root
    was resolved, and a payload carrying the key only on a divergence would
    leave its reader unable to tell "the same tree" from "a release that does
    not answer this"."""
    return {"projectBasis": dict((k, info[k]) for k in PROJECT_BASIS_KEYS)}


def _wrong_tree_note(basis, tree):
    """The lines `standing_elsewhere` hands a human when the trees differ."""
    return ("WARNING: you are standing in %s, and this writes the plan under "
            "%s -- %s.\n"
            "  The manifest, the phase shard, the journal row and any evidence "
            "this touches are the ones under %s; nothing under %s changes. The "
            "plan gate reads the in_progress task's `files` from whichever "
            "manifest it finds, so a scope widened in the other tree does not "
            "unblock the edit it was made for.\n"
            "  Not a refusal -- /audit:worktree creates this pairing on "
            "purpose. To write THIS tree instead, pass `--project-dir %s` or "
            "name a manifest under it."
            % (tree, basis["root"], basis["why"], basis["root"], tree, tree))


def snapshot(paths):
    """{path: bytes-or-None} for everything a rollback must restore."""
    snap = {}
    for path in paths:
        try:
            with open(path, "rb") as fh:
                snap[path] = fh.read()
        except OSError:
            snap[path] = None
    return snap


def restore(snap):
    """Put every snapshotted file back byte-for-byte (temp + os.replace, the
    same atomicity the write had). A file that did not exist is removed."""
    for path, data in snap.items():
        if data is None:
            try:
                os.remove(path)
            except OSError:
                pass
            continue
        d = os.path.dirname(path) or "."
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            _output.while_shared(lambda: os.replace(tmp, path))
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


# --- the index lock: one answer, for both of this module's writers ---------------
# `acquire_index_lock` serves the commands and `_acquire_write_lock` serves the
# panel's HTTP handlers. They differ in what they hand back and in nothing else,
# and above all not in WHEN the working-tree fallback is used: a panel writing
# under a lockfile beside the manifest while a command holds the shared claim is
# two runs each believing they hold the index, which is the state this lock
# exists to make impossible.
LOCK_NAME = "index"


def _lock_root(project, config):
    """Where this project's index lock is taken. One spelling, because two
    writers here ask for the same claim and a second spelling is a second
    claim."""
    return os.path.join(project, (config or {}).get("gitRoot") or ".")


def _lock_call_failed(exc):
    """The sentence for a lock call that could not be MADE, which is not a lock
    that refused.

    A wrong module, a missing attribute, a bad argument: none of those is a
    holder, and reporting one as contention sends its reader to wait for a run
    that was never there. The fallback below swallowed both answers into one for
    as long as the panel reached the lock through a command entry point the
    library deliberately does not have.
    """
    return ("the %s lock could not be asked for at all (%s) -- nothing was "
            "established about who, if anyone, holds it. That is a fault in "
            "this build rather than another run: no claim was read and no "
            "holder was probed" % (LOCK_NAME, exc))


def _legacy_claim(mpath):
    """Take `<manifestPath>.lock` -> `{"taken", "exists", "held"}`.

    THE DOCUMENTED FALLBACK, AND ONLY WHERE IT IS DOCUMENTED. A project with no
    `.git` has no shared lock dir and never had one, so this guards the single
    clone rather than writing unguarded. It is NOT the answer to a lock that
    refused, nor to a call that failed: in a project that HAS a lock scheme, a
    file beside the manifest coordinates with nothing any command takes.

    `_locks._claim`'s three answers, in this module's vocabulary: `taken` is the
    handle, `exists` says somebody else has it, and neither says the file could
    not be written at all -- which is the fail-open the panel has always taken,
    because an advisory that cannot be written must not stop the work.
    """
    legacy = mpath + ".lock"
    try:
        fd = os.open(legacy, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        return {"taken": True, "exists": False, "held": {"held": True,
                                                         "legacy": legacy}}
    except FileExistsError:
        return {"taken": False, "exists": True, "held": None}
    except OSError:
        return {"taken": False, "exists": False, "held": {"held": False}}


def acquire_index_lock(project, config, mpath, takeover, out, prefix, note):
    """Take the index lock for a whole read-modify-write. Returns a lock handle
    dict, or an int exit code AFTER printing the lock module's own message --
    the standard shape a human already knows from audit-lock.py and the panel;
    the caller adds only its own next step.

    `_locks.acquire`, not a loaded COMMAND. The old spelling built an
    argv for `audit-lock.py` and reached it through the panel's read-side
    accessor, which meant a very real dependency on the lock was attributed by
    `_deps` to whichever module held the literal. A hidden edge is not a retired
    one; this one is an import.

    THE FALLBACK IS ASKED FOR BEFORE THE LOCK, NOT INFERRED AFTER IT. `acquire`
    answers `E_ERR` both for a project that never had a lock scheme and for a
    claim it could not write, so a caller that read the code afterwards could
    not tell "there is nothing to coordinate with" from "coordination failed" --
    and it dropped to the working tree on both. `available()` asks the question
    where it has one answer.
    """
    git_root = _lock_root(project, config)
    if not _locks.available(git_root):
        claim = _legacy_claim(mpath)
        if claim["exists"]:
            out("%s manifest is locked by a running /audit command (%s exists); "
                "try again once it finishes"
                % (prefix, os.path.basename(mpath + ".lock")))
            return _locks.E_LIVE
        return claim["held"]
    # A LOCK THIS SESSION ALREADY HOLDS IS NOT A CONFLICT. The natural flow is
    # take-lock -> several structural writes -> release, which is what the lock is
    # FOR; a script inside that window used to exit 3 saying a pid was running on
    # this host, and the pid was the caller. `borrowed` is the load-bearing half
    # of the handle: the outer holder still needs the lock after this write, so
    # the release below must not give it away.
    #
    # ASKED BY THE LOCK, NOT HERE. This module used to read the claim and compare
    # the identity itself, one call ahead of an `acquire` that never asked - two
    # implementations of one rule, and only one of them was reached by anything
    # that took a lock another way. `E_OURS` is that answer now, and `took()` is
    # what separates proceeding from giving the lock back.
    lines = []
    try:
        code = _locks.acquire(git_root, LOCK_NAME, note=note,
                              takeover=bool(takeover), out=lines.append)
    except Exception as exc:
        # SAID AS ITSELF. A raise here is a defect in this build, and the one
        # thing it may not do is reach the caller wearing contention's clothes.
        out("%s %s" % (prefix, _lock_call_failed(exc)))
        return _locks.E_ERR
    if code == _locks.E_OURS:
        for line in lines:
            out("%s %s" % (prefix, line))
        return {"held": True, "borrowed": True, "mod": _locks,
                "project": git_root}
    if code == 0:
        return {"held": True, "mod": _locks, "project": git_root}
    # EVERY OTHER CODE IS THE LOCK'S OWN ANSWER, PASSED THROUGH. The library has
    # already written the verdict and its basis into `lines`, including the
    # sentence that says an unwritable claim is NOT a report that the lock is
    # held; this adds the one next step that differs per command.
    for line in lines:
        out(line)
    if code == _locks.E_STALE:
        out("%s once a human has confirmed, rerun with --takeover." % prefix)
    return code


def stderr_line(text):
    """Where a line that is NOT part of the payload goes.

    A command whose stdout is one JSON object has nowhere on stdout to say that
    its lock was taken over while it worked: a sentence before the object or
    after it leaves stdout unparseable, and dropping the sentence is how the
    displaced run never found out. Lives here beside `release_index_lock`
    because both writers of the index need it and one copy each is two answers
    to one question.
    """
    sys.stderr.write("%s\n" % (text,))


def release_index_lock(lock, out=None):
    """Give the lock back -> the sentence when the lock DECLINED, else None.

    Never raises: a write that succeeded must not be reported as failed because
    the release did.

    A DECLINED RELEASE IS NEWS AND USED TO BE DROPPED HERE. The lock refuses to
    let a run hand back a claim that is no longer its own, which is the only
    notice a displaced session ever gets that another one has been writing beside
    it - and this function silenced the printer and threw the code away, so the
    command finished and reported success. `out` prints it where the caller has a
    printer; the return value is there for the one that does not.
    """
    if not lock or not lock.get("held"):
        return None
    if lock.get("borrowed"):
        # We never took it, so it is not ours to give back. Releasing here would
        # drop the lock out from under whatever is still holding it, which is a
        # worse bug than the refusal this replaced.
        return None
    try:
        if lock.get("legacy"):
            os.unlink(lock["legacy"])
            return None
        code = lock["mod"].release(lock["project"], LOCK_NAME,
                                   out=lambda *_a, **_k: None)
        if code == 0:
            return None
        said = lock["mod"].release_refusal(code, LOCK_NAME)
    except Exception:
        return None
    if out is not None:
        out(said)
    return said


def write_policy(project, body):
    """`PUT /api/policy` — replace the `policy` block wholesale.

    The panel's Policy tab does NOT save through here. Its Save sends a config
    patch to `PUT /api/config` (`write_config_patch`), built against the block its
    draft was taken from, because a wholesale replace overwrites every rule
    another writer added or changed while the draft was open — and the patch,
    applied to the config read under the write lock, leaves a key it does not name
    as it is on disk. This door stays for a caller that means to state the whole
    block, and it is that caller's job to have read it first.

    Checked HERE before anything is written, so the caller gets
    `policy.skills.default: must be 'allow' or 'deny'` rather than the same fact
    restated across a whole-config validation. The write itself then goes through
    `write_config` — the one config writer — which validates the WHOLE file again,
    takes the lock, writes atomically and journals the change rows. That is also
    what makes the refusal below mechanical rather than a second rule living here:
    a policy denying audit's own components is a validator FINDING, so the write
    path already refuses it, and this check exists to say so in the policy's own
    words before the file is even assembled.
    """
    if not isinstance(body, dict):
        return _not_a_json_object()
    policy = body.get("policy") if "policy" in body else body
    if policy is None:
        policy = {}
    findings, warnings = _policy.validate_policy(policy)
    if findings:
        return {"ok": False, "findings": findings, "warnings": warnings}
    res = write_config(project, mutate=lambda cfg: dict(cfg, policy=policy))
    if res.get("ok"):
        res["warnings"] = list(res.get("warnings") or []) + warnings
    return res


def write_areas(project, body):
    """`PUT /api/areas` — replace `meta.areas` wholesale.

    Wholesale because a registry is a set: dropping an area is as ordinary an edit
    as adding one, and a merge-shaped API gives no way to say "this tag is gone".

    The shape is checked HERE, before anything is written, so the caller gets
    `meta.areas.api.root: must be a non-empty…` instead of the same fact restated
    as a manifest validator finding after a lock has been taken. The write itself
    then goes through `apply_composition`, which is the only writer: it takes the
    lock, re-validates the assembled document, patches the INDEX alone (meta lives
    there — a registry save must not touch a phase shard and manufacture a conflict
    on a branch nobody is on), echoes the change rows and journals them.
    """
    if not isinstance(body, dict):
        return _not_a_json_object()
    # Accept either {"areas": {...}} or the bare registry, since both readings of
    # "PUT the areas" are reasonable and guessing wrong costs a confusing 400.
    areas = body.get("areas") if "areas" in body else body
    if areas is None:
        areas = {}
    findings, warnings = _areas.validate_registry(areas)
    if findings:
        return {"ok": False, "findings": findings, "warnings": warnings}
    res = apply_composition(project, {"meta": {"areas": areas}})
    if res.get("ok"):
        res["warnings"] = list(res.get("warnings") or []) + warnings
    return res


def proposal_action(project, body):
    """`POST /api/proposal` - materialize, drop or revive a parked proposal.

    Calls `_proposals.run` in process - the rule `materialize-proposal.py` and
    `/audit:propose` run too - so the closure, the collision guard and the
    revalidation all happen in the one place that has cases for them. The LOCK is
    the one thing this door adds: the panel's per-call claim, taken here before
    `run` reads the manifest and handed to it as `locked=True`, because a process
    claim's token is carried by every request thread of this server and would let
    a second request write beside the first.

    `plan` is the read-only half, and the tab calls it first so its confirm dialog
    can show what a materialization would pull in BEFORE anything is written.
    """
    # `isinstance`, not `body or {}`. That idiom covers `null`, `[]` and `""` -
    # everything falsy - and lets a TRUTHY non-object straight through to `.get`,
    # which is an AttributeError. `panel-server` wraps only the JSON PARSE in a
    # try/except, so a POST of `"x"` - valid JSON, wrong type - reached this line
    # and took the request handler down instead of being refused. The five sibling
    # endpoints all check the type; this was the one that did not, which is what
    # made the divergence worth a case over the whole set rather than a fix here.
    if not isinstance(body, dict):
        return _not_a_json_object()
    action = body.get("action")
    pid = (body or {}).get("id")
    if action not in ("plan", "materialize", "drop", "revive"):
        return {"ok": False,
                "findings": ["unknown proposal action %r" % (action,)]}
    if not isinstance(pid, str) or not pid.strip():
        return {"ok": False, "findings": ["no proposal id given"]}
    config = read_config(project)
    mpath = _manifest_path(project, config)
    if not mpath or not os.path.isfile(mpath):
        return {"ok": False,
                "findings": ["no manifest to act on - run /audit:init first"]}
    if action == "plan":
        ok, payload = _proposals.run(mpath, action, [pid.strip()],
                                     policy=(body or {}).get("policy"))
    else:
        # THE PANEL'S OWN PER-CALL CLAIM, taken before the run reads anything.
        # `run` taking an ordinary claim here put its token into this server's
        # environment, so a request on the thread beside it was let back in and
        # one of two drops was lost. An empty `touched` set: a proposal writes the
        # index (and a new phase's shard), never a running phase's own.
        lock = _acquire_write_lock(project, config, set())
        if lock.get("blocked"):
            return lock["response"]
        try:
            ok, payload = _proposals.run(
                mpath, action, [pid.strip()],
                policy=(body or {}).get("policy"),
                reason=(body or {}).get("reason"), locked=True)
        finally:
            said = _release_write_lock(lock)
        if said:
            payload.setdefault("warnings", []).append(said)
    if action == "plan":
        # A plan reports refusals IN THE PAYLOAD, so `ok` being false here is data
        # rather than an error: the tab renders "PROP-3 was dropped: …" in its
        # dialog instead of a generic failure. Every other action treats it as one.
        return {"ok": True, "plan": (payload.get("plan")
                                    or {"refused": [], "steps": []})}
    if not ok:
        # The rule's refusals are already worded for a reader (a dropped proposal
        # quotes why it was dropped), so they pass straight through.
        return {"ok": False, "findings": payload.get("findings") or ["refused"]}
    message = payload.get("message")
    lines = message if isinstance(message, list) else [message]
    return {"ok": True, "message": " · ".join(str(x) for x in lines if x),
            "warnings": payload.get("warnings") or []}


SWEEP_VERB_KEYS = (("removeWorktrees", "removeWorktrees"),
                   ("deleteBranches", "deleteBranches"),
                   ("prune", "prune"))

# What each planned step is, as a change row. `target`/`field`/`from`/`to` is the
# shape EVERY other panel write speaks, and the three consumers all dereference it:
# `_fmt_change` builds the journal summary from it, the confirm dialog paints one
# table row per entry, and `appliedDiff` keys dry-run against apply on it.
SWEEP_STEP_WORDS = {
    "worktree-remove": ("worktree", "present", "removed"),
    "branch-delete": ("branch", "present", "deleted"),
    "worktree-prune": ("worktree records", "stale", "pruned"),
}


def _sweep_subject(project, action, step):
    """The name a change row puts in `field`, safe to write into a committed file.

    A worktree lives at `../<repo>-<phaseId>`, i.e. OUTSIDE the repository, so
    `repo_relative_or_token` — correctly — answers its outside token for one, and a
    row reading "outside" names nothing. The BASENAME is what the operator recognises
    and is composed by `default_path` out of the repo name and the phase id, so it
    carries no home directory and no user name. The redactor is still asked first,
    because a worktree somebody made INSIDE the repo should read as its real path.
    """
    if step.get("action") == "branch-delete":
        return str(action.get("branch") or "(unnamed branch)")
    if step.get("action") == "worktree-prune":
        return "(records git reports prunable)"
    path = action.get("path") or ""
    if not path:
        return "(unnamed worktree)"
    mod = _journalmod()
    inside = None
    if mod is not None and hasattr(mod, "repo_relative_or_token"):
        try:
            inside = mod.repo_relative_or_token(project, path)
        except Exception:
            inside = None
    if inside and inside != getattr(mod, "OUTSIDE_TOKEN", "<outside>") \
            and not str(inside).startswith(".."):
        return str(inside)
    return os.path.basename(str(path).rstrip(os.sep)) or "(unnamed worktree)"


def sweep_rows(project, plan):
    """The plan's steps as change rows, in the plan's own order.

    ONE SHAPE, THREE CONSUMERS, and it used to be a list of pre-joined strings.
    `_fmt_change` calls `row.get("target")` on each, so every sweep that
    actually removed something raised inside `_journal`'s blanket `except` and came
    back `journaled: false, journaledWhy: "failed"` — the code that means the journal
    REFUSED the row, so the panel told the operator the audit trail was broken on
    every successful sweep. The same strings made the confirm dialog paint
    `undefined / not set → not set` for an irreversible deletion, and collapsed
    `appliedDiff`'s key to one value so dry-run-vs-apply drift could never be seen.
    """
    out = []
    for action in (plan or {}).get("actions") or []:
        for step in action.get("steps") or []:
            target, before, after = SWEEP_STEP_WORDS.get(
                step.get("action"), ("worktree", "present", str(step.get("action"))))
            out.append({"target": target,
                        "field": _sweep_subject(project, action, step),
                        "from": before, "to": after})
    return out


def sweep_maps(manifest, user_name):
    """{"wanted", "parents", "phases"} -- the sweep's allow-list, each branch's
    parent, and the phase behind each RECORDED branch, from `_branch.plan_branches`.

    The same answer `manage-worktrees.py sweep` builds, so the button and the CLI
    agree about which worktree is this plan's. It used to read recorded branches
    alone, which made the worktree `/audit:worktree add` cut for an unstarted phase
    a stranger here and a row there. `phases` stays recorded-only on purpose, as the
    CLI's does: settlement is asked of a phase that ran, and one with no recorded
    branch has not.
    """
    wanted, parents, phases = {}, {}, {}
    for phase, made in _branch.plan_branches(manifest, user_name):
        if not made["name"]:
            continue
        wanted[made["name"]] = str(phase.get("id"))
        parents[made["name"]] = made["parent"]
        if phase.get("branch"):
            phases[str(phase["branch"])] = phase
    return {"wanted": wanted, "parents": parents, "phases": phases}


def sweep_worktrees(project, body):
    """`POST /api/worktrees/sweep` — the panel's FIRST git write, and the only one.

    THE BOUNDARY THIS MOVES, AND HOW IT IS HELD. Every other git call in the panel
    is a read — `rev-parse`, `config --list`. This one removes directories, so it
    goes through the SAME path as every other panel write rather than beside it:
    the loopback + token guard the handler already applies, the manifest write lock
    (a running `/audit` blocks it, and vice versa), a dry-run half whose rows feed
    the confirm dialog the operator already knows, and a hash-chained journal row.

    IT COMPOSES NO GIT COMMAND OF ITS OWN. The plan comes from
    `_worktrees.sweep_plan` and the argv it carries is executed verbatim; the panel
    contributes the lock and the record and nothing else. A second opinion about
    which worktrees may go, held by the surface with the button on it, is the one
    place that disagreement would be discovered by whoever pressed it.

    `apply` is opt-in per verb, exactly as the CLI is: an `apply` naming no verb is
    refused rather than read as "all of them".
    """
    if not isinstance(body, dict):
        return _not_a_json_object()
    verbs = tuple(name for key, name in SWEEP_VERB_KEYS if body.get(key) is True)
    apply_it = body.get("apply") is True
    if apply_it and not verbs:
        return {"ok": False,
                "findings": ["apply named no verb - removeWorktrees, "
                             "deleteBranches or prune. 'sweep everything' is not "
                             "inferred here any more than it is on the CLI"]}
    config = read_config(project)
    mpath = _manifest_path(project, config)
    if not mpath or not os.path.isfile(mpath):
        return {"ok": False,
                "findings": ["no manifest to sweep against - run /audit:init "
                             "first"]}
    try:
        manifest = _mio.load_manifest(mpath)
    except Exception as exc:
        return {"ok": False, "findings": ["cannot read the manifest: %s" % (exc,)]}
    # Same spelling `_panel_runstate.lock_dir` uses, and the same reason it uses
    # realpath: on macOS the project directory reached through a symlink and the
    # path git prints are different strings for one directory.
    git_root = os.path.realpath(os.path.join(project,
                                             (config or {}).get("gitRoot") or "."))
    if not os.path.isdir(git_root):
        return {"ok": False,
                "findings": ["no git root at %s, so there are no worktrees to "
                             "sweep" % (git_root,)]}

    maps = sweep_maps(manifest, _worktrees.git_user_name(git_root))
    wanted, parents, phases = maps["wanted"], maps["parents"], maps["phases"]
    listing = _worktrees.list_worktrees(git_root)
    if listing["error"]:
        return {"ok": False, "findings": [listing["error"]]}
    trees = listing["trees"]
    # `includeStrangers` was read here and is deliberately gone, with the flag that
    # fed it. The panel is the surface with the button on it, so it is the LAST place
    # that should be able to adopt a worktree this plugin did not create - and a
    # widened scope over a guessed parent is what that flag was.
    obs = _worktrees.observe_for_sweep(git_root, trees, wanted, parents,
                                       phase_by_branch=phases,
                                       terminal=_mio.TERMINAL,
                                       status_of=_mio.effective_phase_status)
    plan = _worktrees.sweep_plan(
        trees, wanted, parents, obs["contained"], obs["dirty"],
        # WHERE THE SERVER IS STANDING, measured rather than skipped. This
        # was `None`, which the planner read as "nowhere" — so a panel started from
        # inside a phase worktree could remove the directory it was being served
        # from, silently, exit 0. `git_root` is the directory every git call here
        # runs with `-C`, so it is the one whose removal matters.
        cwd_tree=(_worktrees.standing_in(trees, git_root)
                  or _worktrees.CWD_OUTSIDE),
        # ...and the verbs as given. The apply path already refuses an empty set;
        # inferring both here made the dry run offer an operator who had unticked
        # both boxes a deletion no reachable apply could then perform.
        verbs=verbs,
        owned_by_path=obs["owned"], settled_by_branch=obs["settled"],
        sha_by_branch=obs["shas"])
    rows = sweep_rows(project, plan)
    if not apply_it:
        # The read-only half, and it returns the SAME rows the confirm dialog
        # renders for a config save: one grammar for "here is what I am about to
        # change", whether the change is a JSON key or a directory.
        return {"ok": True, "applied": rows, "plan": plan, "dryRun": True}

    lock = _acquire_write_lock(project, read_config(project), None)
    if lock.get("blocked"):
        return lock["response"]
    done, failure = [], None
    try:
        for action in plan["actions"]:
            for step in action["steps"]:
                code, out, err = _worktrees._git(git_root, step["argv"])
                if code != 0:
                    failure = (err or out or "git exited %r" % (code,)).strip()
                    break
                done.extend(sweep_rows(project, {"actions": [
                    dict(action, steps=[step])]}))
            if failure:
                break
    finally:
        _lock_said = _release_write_lock(lock)
    result = {"ok": failure is None, "applied": done, "plan": plan,
              "dryRun": False}
    if failure:
        result["findings"] = [failure]
    # A DECLINED RELEASE RIDES WITH THE ANSWER. It does not say the sweep failed
    # - it did not - it says another session held the index while these worktrees
    # were being moved, which the operator needs beside the rows.
    if _lock_said:
        result["warnings"] = [_lock_said]
    result.update(_journal(project, read_config(project), "worktrees.sweep",
                           _output.posix_rel(git_root, project) or ".", done))
    return result


def write_ado(project, body):
    """`PUT /api/ado` — replace `meta.ado` (the connector config) wholesale.

    The `areas` pattern applied to the second API-only meta key. The shape is
    checked HERE, before anything is written — and through the manifest
    validator's OWN `check_ado_meta`, not a local copy, so the panel and the
    CLI cannot disagree about what a valid connector config is. The write then
    goes through `apply_composition`, the one writer: lock, re-validate,
    index-only patch (meta lives there), change rows, journal.

    `{"ado": null}` is a legal PUT — the connector reads off. Item links are
    sync's records, not this config's, and stay untouched.
    """
    vm, _, _, _ = _cores()
    if not isinstance(body, dict):
        return _not_a_json_object()
    ado = body.get("ado") if "ado" in body else body
    findings, warnings = vm.check_ado_meta(ado)
    if findings:
        return {"ok": False, "findings": findings, "warnings": warnings}
    res = apply_composition(project, {"meta": {"ado": ado}})
    if res.get("ok"):
        res["warnings"] = list(res.get("warnings") or []) + warnings
    return res


def prune_gate_events(project, body):
    """`POST /api/gate-events/prune` - clean the feed the Plan gate card renders.

    THE CARD IS WHERE THE ROWS ARE SHOWN, SO THE CONTROL BELONGS THERE. `_gate_feed`
    is the rule and `audit-logs.py` is the other door onto it; the panel adds no
    rule of its own, exactly as `proposal_action` adds none - the classification,
    the one file it may rewrite and the refusal all happen in the place that has
    cases for them, so the button and the command cannot disagree about what a
    prune removes.

    `{"dryRun": true}` is the confirm dialog's half: the same counts, nothing
    written. The client is expected to call it first and show what a prune WOULD
    take, which is the shape the proposal tab already uses.

    NO INDEX LOCK AND NO JOURNAL ROW, and both are decisions. The lock guards the
    manifest, and this touches no part of it. The journal is the manifest's
    tamper-evident trail; this feed is telemetry by its writer's own words
    (`append_gate_event`), so a row in the hash chain for a telemetry prune would
    put something in the evidence that the evidence does not cover.
    """
    if not isinstance(body, dict):
        return _not_a_json_object()
    older = body.get("olderThanDays")
    if older is not None and (isinstance(older, bool)
                              or not isinstance(older, int) or older < 1):
        # Refused rather than coerced or ignored: a threshold nobody can read is
        # the one input here that decides how much history goes.
        return {"ok": False,
                "findings": ["olderThanDays must be a whole number of days, at "
                             "least 1 (got %r)" % (older,)]}
    return _redacted_feed_answer(
        project, _gate_feed.prune(project, read_config(project),
                                  older_than_days=older,
                                  dry_run=bool(body.get("dryRun"))))


def _redacted_feed_answer(project, result):
    """`_gate_feed.prune`'s answer with the feed's own path made safe to paint.

    THE PAGE NOT RENDERING IT IS NOT A REASON TO SHIP IT RAW. `path` is
    `logs_dir()` joined onto the project root, so on a real machine it carries
    the operator's home directory and user name, and it travels in an HTTP
    response on the surface `docs/screenshots/panel-gate.png` is a committed
    render of. The previous release closed this same channel one card up
    (`_panel_runstate._redact_gate_row`, which redacts the events table this
    prune acts on), and a redactor scoped to the cell somebody happened to paint
    fails the moment the next reader looks one field further.

    REDACTED RATHER THAN DROPPED, and the two are not the same answer. The
    counts are a claim and the file they were counted in is the basis that makes
    the claim checkable, so dropping the field would leave the claim with no
    basis at all; `_gate_feed.prune` also documents every field as present on
    every outcome, and a panel answering in a different shape from
    `/audit:logs prune` would be a second contract for one rule.
    `repo_relative_or_token` keeps the basis and loses the machine - and its
    token says something the raw path did not, namely that `logsDir` points
    somewhere this repository does not contain.

    THE FINDINGS CARRY THE SAME BYTES, TWICE. `could not read %s: %s`
    interpolates the path and then an OSError that spells the same filename
    again, so the substitution runs over every finding rather than over the one
    key: the leak is the path, not the field it happens to sit under.

    A REFUSAL FROM `feed_path` NAMES `logsDir` AND LEAVES `path` AT None, so
    there is nothing here to match on. That sentence is `_gate_feed`'s to
    redact; it is left alone rather than half-cleaned, because a redactor that
    guessed at a substring it was not given would be a second rule.
    """
    if not isinstance(result, dict):
        return result
    shown = dict(result)
    raw = result.get("path")
    if not (isinstance(raw, str) and raw):
        return shown
    safe = _journal_io.repo_relative_or_token(project, raw)
    shown["path"] = safe
    findings = result.get("findings")
    if isinstance(findings, list):
        shown["findings"] = [f.replace(raw, safe) if isinstance(f, str) else f
                             for f in findings]
    return shown


# --- write locking ---------------------------------------------------------------
# The panel wears a different identity in each of the three places that need one,
# and confusing which is meant for which is what breaks when one is reused for
# another:
#
#   the LOCK      `_panel_session()` -- a pid, because liveness is the question;
#   the JOURNAL   nothing. `_journal_io` falls through to its persisted
#                 per-checkout writer token, which is what names the committed
#                 file; `via: "panel"` and `kind: "panel"` say who wrote
#                 the row;
#   the CLAIM     `PANEL_JOURNAL_WRITER`, a fixed key -- one panel per project,
#                 so the claim is per project and not per process.
PANEL_JOURNAL_WRITER = "panel"


def _panel_session():
    """This panel's LOCK identity, and nothing else's.

    A pid the OS can vouch for is what lets a crashed panel's lock be judged dead
    rather than waited out for an hour. That is the whole reason it is a pid.

    IT MUST NOT NAME A COMMITTED FILE. This value went to the journal as
    `actor.sessionId` too, and `_journal_io.writer_id()` takes a session id as the
    writer id -- so the trail's own committed file became `<month>.panel-<pid>`,
    a shape this plugin's own PII gate refuses, in the one field with no repair
    path (`genesis_prev()` seeds the chain from those bytes, so a committed name
    cannot be corrected without breaking `verify()` on every clone). It changed on
    every launch as well, scattering a month of panel edits across a file per
    panel process. `_journal` passes no session id at all now."""
    return "panel-%d" % os.getpid()


def _acquire_write_lock(project, config, touched_phases=None):
    """Take the index lock for the duration of a write.

    Returns {"blocked": False, ...} when the caller may proceed, or
    {"blocked": True, "response": <dict to return to the client>}.

    `touched_phases` matters only in the sharded layout: a phase running in
    another worktree owns its own shard, and editing a DIFFERENT phase's shard
    cannot conflict with it. Passing None (single file) means any phase lock
    contends, because there is only one file.

    THE SAME CLAIM THE COMMAND LINE TAKES, through `acquire_index_lock`'s door
    rather than beside it. This asked the panel's READ-side accessor for a
    command entry point instead -- a module that has none -- so every save fell
    through a bare handler onto the working-tree fallback, and a panel write and
    a `/audit` write could each hold something and each believe it was the
    index. Nothing was corrupted by that: both are real locks and each surface
    was consistent with itself. What was lost is the only thing a shared lock
    is for.
    """
    mpath = _manifest_path(project, config)
    # A phase lock on a shard this write does not touch is not our business: that
    # phase owns its own file, and editing a different one cannot collide with it.
    # An abandoned lock does not block either — that is what `live` is for.
    info = _lock_info(_audit_lock_dir(project, config)) or {}
    blocking = [pid for pid, ph in (info.get("phases") or {}).items()
                if (ph or {}).get("live", True)
                and (touched_phases is None or pid in touched_phases)]
    if blocking:
        host = ((info.get("phases") or {}).get(blocking[0]) or {}).get("hostname")
        return {"blocked": True, "response": {
            "ok": False, "locked": True, "lockedPhases": sorted(blocking),
            "findings": ["phase %s is running elsewhere (%s); it cannot be edited "
                         "until that run finishes"
                         % (", ".join(sorted(blocking)), host or "unknown host")]}}

    git_root = _lock_root(project, config)
    if not _locks.available(git_root):
        # The documented third answer, asked where it has one: no repository
        # means no shared lock dir and nothing for the command line to be
        # coordinating through either, so the working-tree file guards this
        # clone. Every other non-zero code is a refusal and lands below.
        claim = _legacy_claim(mpath)
        if claim["exists"]:
            return {"blocked": True, "response": {
                "ok": False, "locked": True,
                "findings": ["manifest is locked by a running /audit command; "
                             "try again once it finishes"]}}
        return dict(claim["held"], blocked=False)
    try:
        # PER CALL: the server answers requests on threads of one process, and
        # a claim re-entered by process or by an inherited token let a second
        # request write beside the first. Each write takes its own claim.
        code = _locks.acquire(git_root, LOCK_NAME, note="panel write",
                              session=_panel_session(), pid=os.getpid(),
                              per_call=True, out=lambda *_a, **_k: None)
    except Exception as exc:
        # NOT `locked`, AND NOT THE FALLBACK. A call that could not be made
        # established nothing about a holder, so the client must not paint this
        # as contention and must not be told to wait for somebody; and dropping
        # to the working-tree file here is what let the two surfaces guard
        # different things without either noticing.
        return {"blocked": True, "response": {
            "ok": False, "locked": False,
            "findings": [_lock_call_failed(exc)]}}
    if code == _locks.E_OURS:
        # BORROWED, EXACTLY AS `acquire_index_lock` MEANS IT. The lock is already
        # this run's, so the write may go ahead - and the handle says the claim
        # was not taken here, which is what stops the release below from handing
        # back a lock the hold around it is still using.
        return {"blocked": False, "held": True, "borrowed": True,
                "project": git_root, "mod": _locks}
    if code == 0:
        return {"blocked": False, "held": True, "project": git_root,
                "mod": _locks}
    # THE PAYLOAD SENTENCE IS `refusal`'s, NEVER THE TERMINAL LINES. `acquire`
    # writes a verdict plus indented detail naming the HOST the live pid runs on
    # and, on two paths, an absolute project directory -- lines for a terminal
    # the operator is already sitting at. This response is painted in a browser
    # and can be copied anywhere, so it gets the sentence built for a payload.
    answer = {"ok": False, "locked": code in (_locks.E_LIVE, _locks.E_STALE),
              "findings": [_locks.refusal(code, LOCK_NAME)]}
    if code == _locks.E_STALE:
        # Never taken over silently: a lock whose holder died is a decision for
        # the person who knows what that run was doing.
        answer["lockStale"] = True
        answer["findings"].append(
            "Release it with: audit-lock.py release %s --project ." % (LOCK_NAME,))
    return {"blocked": True, "response": answer}


def _release_write_lock(lock):
    """Give the lock back -> the sentence when the lock DECLINED, else None.

    Never raises: a write that succeeded must not be reported as failed because
    the release did.

    `release_index_lock`'s two rules, one endpoint over: a BORROWED handle is not
    this call's to give back, and a refusal is a value somebody reads. The refusal
    says another session took this project's index lock while the request was
    writing, which is a fact about everything the response reports - so each
    caller carries it into `warnings` rather than letting it die in a printer.
    """
    if not lock or not lock.get("held"):
        return None
    if lock.get("borrowed"):
        return None
    try:
        if lock.get("legacy"):
            os.unlink(lock["legacy"])
            return None
        mod = lock.get("mod")
        if mod is None:
            return None
        code = mod.release(lock.get("project") or ".", LOCK_NAME,
                           session=_panel_session(), pid=os.getpid(),
                           out=lambda *_a, **_k: None)
        if code == 0:
            return None
        return _locks.release_refusal(code, LOCK_NAME)
    except Exception:
        return None


# --- what a save would change, and the record of it -------------------------------
# One row shape for both writers and for the journal: {target, field, from, to}.
# The panel renders it as "P1.2 · model · sonnet -> opus" before you confirm, the
# server recomputes it from the document on disk and echoes it back as `applied`,
# and the client compares the two. That comparison is the point: it is what turns
# "the save went through" into "the save changed exactly what I was shown", and it
# catches the case a confirm dialog otherwise makes WORSE — a second tab, or an
# /audit run, having moved the manifest under you between render and save.
def _flat_paths(obj, prefix=""):
    """Dotted leaf paths of a JSON object. Lists and empty dicts are leaves.

    A leaf per path rather than per block so `usage.bands.highUSD` reads as one
    change instead of "usage changed" — which is not a sentence anyone can check.
    """
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = "%s.%s" % (prefix, k) if prefix else str(k)
            if isinstance(v, dict) and v:
                out.update(_flat_paths(v, p))
            else:
                out[p] = v
    return out


def _nested_meta_rows(key, was, now):
    """Dotted, presence-aware rows for a NESTED meta key. null/absent flattens to
    no leaves, so configuring rows every leaf in and null-ing rows each one
    away; a transition both sides of which flatten empty (e.g. null -> {})
    still gets one whole-key row rather than silence.

    Takes the key rather than hard-coding it: `meta.ado` and `meta.branch` are the
    same shape of edit, and a second copy differing only in a string prefix is the
    shape that drifts. `_ado_rows` stays as the name `ado-connector.js` documents
    itself against.
    """
    a = _flat_paths(was) if isinstance(was, dict) else {}
    b = _flat_paths(now) if isinstance(now, dict) else {}
    rows = []
    for p in sorted(set(a) | set(b)):
        if (p in a) == (p in b) and a.get(p) == b.get(p):
            continue
        rows.append({"target": "meta", "field": key + "." + p,
                     "from": a.get(p), "to": b.get(p)})
    if not rows:
        rows.append({"target": "meta", "field": key, "from": was, "to": now})
    return rows


def _ado_rows(was, now):
    """`_nested_meta_rows` for `meta.ado` — the name `ado-connector.js` mirrors."""
    return _nested_meta_rows("ado", was, now)


def _config_changes(before, after):
    """Rows for a config save: one per dotted leaf path that actually differs."""
    a, b = _flat_paths(before or {}), _flat_paths(after or {})
    rows = []
    for p in sorted(set(a) | set(b)):
        # Presence as well as value: removing a key whose value was null is a real
        # change — deleting the key is how "use the default" is written — and
        # comparing two `.get()` results alone would call that a no-op.
        if (p in a) == (p in b) and a.get(p) == b.get(p):
            continue
        rows.append({"target": "config", "field": p,
                     "from": a.get(p), "to": b.get(p)})
    return rows


def _composition_changes(manifest, patch):
    """Rows for a composition save, computed BEFORE the patch is applied.

    Read off the ASSEMBLED manifest — the same document the panel rendered its form
    from — so the client's list and this one are two readings of one pair of values.

    A field set back to the value it already had is dropped here, and the client
    drops it too. That symmetry is what makes the mismatch check mean something: a
    row on one side only is news, not a difference of opinion about what counts.

    Unknown ids are skipped rather than reported: `apply_composition_patch` refuses
    them a moment later, with the message that names them.
    """
    rows = []
    meta = manifest.get("meta") if isinstance(manifest.get("meta"), dict) else {}
    for k in _META_KEYS:
        if k in (patch.get("meta") or {}):
            was, now = meta.get(k), patch["meta"][k]
            if was == now:
                continue
            if k in ("ado", "branch"):
                # The NESTED meta keys: dotted, presence-aware rows
                # (_config_changes' rule), so the confirm dialog prints
                # `ado.enabled true -> false` instead of two whole objects.
                rows.extend(_nested_meta_rows(k, was, now))
                continue
            rows.append({"target": "meta", "field": k, "from": was, "to": now})
    by_pid = {p.get("id"): p for p in (manifest.get("phases") or [])
              if isinstance(p, dict)}
    for pid, pv in sorted((patch.get("phases") or {}).items()):
        ph = by_pid.get(pid)
        if ph is None:
            continue
        if "reviewModel" in (pv or {}):
            rev = ph.get("review") if isinstance(ph.get("review"), dict) else {}
            was, now = rev.get("model"), pv["reviewModel"]
            if was != now:
                rows.append({"target": pid, "field": "review model",
                             "from": was, "to": now})
        if _priority.FIELD in (pv or {}):
            # `from` through `_priority.tier_of`, for `_skills_of`'s reason: the
            # dialog must show the value that is IN FORCE, and an invalid stored
            # value is in force as "unprioritised" rather than as itself.
            was, now = _priority.tier_of(ph), pv[_priority.FIELD]
            if was != now:
                rows.append({"target": pid, "field": _priority.FIELD,
                             "from": was, "to": now})
        if _ado_parent.FIELD in (pv or {}):
            # `from` is the MARKER when the phase declares nothing, never None:
            # null is a value here, so a `from` of None would render
            # "use the fallback -> nowhere" as "not set -> not set" and the one
            # row a reader most needs to see would be the row that looks like a
            # no-op. `_ado_parent_of`'s rule, spelled where the row is built
            # because `_panel_composition` is a layer-mate this file may not
            # import.
            was = (ph[_ado_parent.FIELD] if _ado_parent.FIELD in ph
                   else _ado_parent.use_fallback())
            now = pv[_ado_parent.FIELD]
            if was != now:
                rows.append({"target": pid, "field": _ado_parent.FIELD,
                             "from": was, "to": now})
        if _ado_tracked.FIELD in (pv or {}):
            # `from` is the STORED value or None, and here None really is the
            # absence: `adoTracked` is a boolean in the schema, so null is not a
            # value it can carry and the key's absence is the only thing it can
            # mean. That is the whole difference from the row above, and it is
            # why this one does not need a marker - `_ado_tracked_of`'s rule,
            # spelled here for the reason that one is.
            was = ph.get(_ado_tracked.FIELD)
            now = pv[_ado_tracked.FIELD]
            if was != now:
                rows.append({"target": pid, "field": _ado_tracked.FIELD,
                             "from": was, "to": now})
        if "area" in (pv or {}):
            # BOTH SIDES THROUGH `areas_of`, so the row compares what is in force
            # with what would be, in one spelling. Compared as the resolved TAG
            # LIST and not as the stored value: `"api"` and `["api"]` are the same
            # tagging, and a row saying `api -> ['api']` is a change the reader
            # cannot act on. The `to` side is rendered the way it will be STORED,
            # which is the string for one tag - the shape `audit-task` writes.
            was = _areas.areas_of(ph.get("area"))
            tags = _areas.areas_of(pv["area"])
            if was != tags:
                rows.append({"target": pid, "field": "area",
                             "from": (was[0] if len(was) == 1 else was) or None,
                             "to": (tags[0] if len(tags) == 1 else tags) or None})
    # `_mio.tasks_by_id` drops a task carrying no id, where this index used to key
    # it under `None`. Nothing reachable changes: the keys looked up here come out
    # of a JSON object, so they are always strings and could never BE `None` --
    # what goes away is the `None` entry sitting in the index waiting for a caller
    # that could hit it.
    by_tid = _mio.tasks_by_id(manifest)
    for tid, tv in sorted((patch.get("tasks") or {}).items()):
        t = by_tid.get(tid)
        if t is None:
            continue
        for k in _TASK_KEYS:
            if k in (tv or {}):
                # `skills` through the same normaliser the view uses — see
                # _skills_of for why the raw value would be the wrong `from`.
                was = _skills_of(t) if k == "skills" else t.get(k)
                now = tv[k]
                if was != now:
                    rows.append({"target": tid, "field": k,
                                 "from": was, "to": now})
    return rows


def _heal_phase_status(manifest, now=None):
    """Flip 'pending' phases that already hold an in_progress task, in place.

    v0.37 A4: the validator's "task in_progress but its phase is pending"
    warning stays as the backstop for hand edits, but a write THIS code makes
    must not persist an inconsistency it can see -- the phase goes
    in_progress in the SAME write. Returns the change rows
    ({target, field, from, to}) for the phases healed; they are journaled
    with the save and reported to the client apart from `applied`, whose
    contract is "the echo of what the dialog showed" -- and the dialog did
    not show this.

    THE PROMOTION CARRIES A START TIME, and until it did this was the only
    site in the tree that promoted a phase at all: a plan driven from the
    command line left every phase pending for the life of the phase, so the
    moment work began inside it was recorded nowhere. `startedAt` is the
    task-level field of the same name one level up, stamped by the same write
    that moves the status, and it gets a row of its own so the journal records
    a value rather than an implication.

    `now` IS AN ARGUMENT because the two callers already hold one: the task
    verb stamps the task and the phase from a single instant, and a phase whose
    start read a second later than the task it started for would be a record
    nobody could line up. A caller with no instant gets this module's, which is
    the ISO spelling every writer here uses.

    A PHASE THAT ALREADY CARRIES A START KEEPS IT. Only the status is behind on
    a phase somebody hand-edited back to 'pending', and overwriting the stamp
    would move a recorded moment to the moment it was noticed.
    """
    if now is None:
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rows = []
    # The heal is its OWN guard against a second row for the same phase: the
    # moment the status is flipped the phase stops reading 'pending', so the rest
    # of its tasks fall out of this branch. That is what lets the walk be
    # `_mio.iter_tasks` -- one pass over (phase, task) pairs -- instead of a
    # per-phase `any()`, and phases still heal in document order.
    for ph, t in _mio.iter_tasks(manifest):
        if ph.get("status") != "pending" or t.get("status") != "in_progress":
            continue
        ph["status"] = "in_progress"
        rows.append({"target": ph.get("id"), "field": "status",
                     "from": "pending", "to": "in_progress"})
        if not ph.get("startedAt"):
            ph["startedAt"] = now
            rows.append({"target": ph.get("id"), "field": "startedAt",
                         "from": None, "to": now})
    return rows


def _fmt_change(row):
    """One row as the panel prints it, for the journal's one-line summary.

    Every value except a plain string is JSON-spelled, which matters for exactly
    one type and was wrong for it until the journal made it visible: `str(True)` is
    `True`, and the dialog beside it says `true`. Whoever reads this line is
    holding a JSON file, where `True` is not something they can type — the same
    reason the areas validator spells its values in JSON rather than in Python.
    Strings stay bare, because quoting every model name would be noise.

    On a `skills` row, null is not "(unset)": it is the explicit opt-out
    (v0.37 B1), and a journal line that read `skills: [] -> (unset)` would
    record the one deliberate answer as an absence.
    """
    def side(v):
        if v is None:
            return ("null (opted out)" if row.get("field") == "skills"
                    else "(unset)")
        if isinstance(v, str):
            return v
        return json.dumps(v, sort_keys=True)
    return "%s %s: %s -> %s" % (row.get("target"), row.get("field"),
                                side(row.get("from")), side(row.get("to")))


# The (target, field) rows a save writes into something that is EXECUTED: the
# plan's build commands, which every gate entry resolves through, and the
# command each task tree runs on creation. The plan's save keeps such a value
# byte for byte (`_manifest_io.executed_positions`), so its refusal offers a
# spelling that runs rather than a placeholder that would not.
_EXECUTED_ROWS = frozenset([("meta", "buildCommands"),
                            ("config", "executor.worktreeSetup")])


def _machine_path_findings(project, rows):
    """A refusal per change row whose NEW value carries a machine path.

    Every value a panel save writes is one its user typed, so it is caller
    free text and `_journal_io.check_free_text` judges it before anything is
    written - the manifest or config would keep it verbatim, and the journal
    row repeats it; a row in `_EXECUTED_ROWS` is judged by
    `_machine_paths.executed_value_refusal` instead. Only `to` is asked:
    `from` is what is on disk already, and refusing a save over the value it
    replaces would leave no way to remove one."""
    def judged(row):
        key = (row.get("target"), row.get("field"))
        if key in _EXECUTED_ROWS:
            return _machine_paths.executed_value_refusal(
                project, "%s.%s" % key, row.get("to"))
        return _journal_io.check_free_text(project, "%s %s" % key, row.get("to"))
    return [why for why in (judged(r) for r in rows) if why]


def _journal(project, config, action, target, rows, via="panel"):
    """Append one row to the tamper-evident journal. Response fields, not a bool.

    FAIL-SOFT BY CONTRACT, and the contract is the interesting part: a write that
    SUCCEEDED must never be reported as failed because the journal was absent,
    unwritable or broken. Nothing here can raise into a writer.

    Returns `{"journaled": True}`, or False plus a `journaledWhy` that the panel
    needs in order not to lie in either direction:

      "unavailable" — this install has no journal (the module ships with v0.29,
        this call site ships now). The toast then says nothing about logging at
        all: "not logged" would advertise a feature that is not here and make every
        ordinary save read like a failure.
      "failed"      — the journal exists and would not take the row. That one IS
        worth saying out loud, in the same breath as the save: an unlogged change
        and a broken audit trail are not the same news.

    The changes go into `summary` rather than a field of their own: the journal row
    is a fixed shape ({v, ts, actor, action, target, summary, stateHash, prev,
    hash}) and inventing a key here would be this file deciding a format that file
    owns.

    The module handle is _panel_state's memo, reached by identity: the reader
    (`journal_state`) and this writer must agree about whether there is a journal
    on this install, including when a selftest swaps a stub into it.

    NO `sessionId` IN THE ACTOR, and that absence is the fix rather than an
    omission: `_panel_session()`'s docstring says why. Without one `_journal_io`
    names the file from its persisted per-checkout writer token, and `via` is
    what records that the panel wrote the row. `kind: "panel"` is named here
    because the environment cannot say it: the server was started from some
    session's Bash, so `_journal_io.actor_kind` would derive `session`.
    """
    mod = _journalmod()
    if mod is None or not hasattr(mod, "append"):
        return {"journaled": False, "journaledWhy": "unavailable"}
    try:
        entry = {"action": action,
                 "target": target,
                 "summary": "%d change(s): %s" % (
                     len(rows), "; ".join(_fmt_change(r) for r in rows)),
                 "actor": {"author": _viewer(project, config).get("author"),
                           "via": via,
                           "kind": "panel" if via == "panel" else "shell"}}
        # The `_why` sibling when the module has one; a stub standing in
        # for the module may carry only `append`.
        if hasattr(mod, "append_why"):
            written, why = mod.append_why(project, entry)
        else:
            written, why = mod.append(project, entry), None
    except Exception as exc:
        written, why = False, exc
    if written:
        _claim_panel_write(mod, project, config, written)
    return journal_block(project, written, why)


def journal_block(project, written, why):
    """The `journaled` block every writer reports for one append:
    `{"journaled": True}`, or `{"journaled": False, "journaledWhy": "failed",
    "journaledReason"}`.

    `journaledWhy` STAYS THE CODE WORD, because the panel's toast and every
    CLI report branch compare it exactly; `journaledReason` rides beside it,
    so an append that failed is never only the one word. `why` is the
    append's own reason, or the exception that stopped the writer building
    its row - redacted, because an exception quotes paths - or None, which
    is said as such rather than replaced by an invented cause."""
    if written:
        return {"journaled": True}
    if isinstance(why, Exception):
        why = _journal_io.redacted_text(project, "%s: %s"
                                        % (type(why).__name__, why))
    return {"journaled": False, "journaledWhy": "failed",
            "journaledReason": why or "the append returned no file and no "
                                      "reason"}


def _claim_panel_write(mod, project, config, written):
    """Leave the claim `guard-bash-writes` needs, so this append is not read as a
    shell write into the audit trail. Returns the slot, or None.

    The panel server is a DETACHED process this plugin launched, so the guard's
    per-session sidecar can never name what it wrote: the operator's session did
    not write it. It gets a slot of its own under a fixed key, which the guard
    reads alongside the session's.

    THE PATH COMES FROM `append`, never from re-deriving a name here. Which file
    the row landed in is `_journal_io`'s answer -- it changed once already, for
    the reason `_panel_session` explains -- and a second guess at it would be a
    claim about a file that does not exist,
    which is silence dressed as evidence.

    Fail-soft like everything else on this path: a save that succeeded must not be
    reported as failed because the claim could not be left. An older journal
    module has no `record_plugin_write` and returns True rather than a path from
    `append`; both mean there is nothing to claim, not that the write failed."""
    if not isinstance(written, str):
        return None
    recorder = getattr(mod, "record_plugin_write", None)
    if recorder is None:
        return None
    try:
        return recorder(project, config, PANEL_JOURNAL_WRITER, written)
    except Exception:
        return None


# --- writes ---------------------------------------------------------------------
def write_config(project, obj=None, mutate=None, via="panel"):
    """Validate then atomically write .claude/audit.config.json. Returns dict.

    `obj` is a whole config the caller built; `mutate` is a change - a function
    handed the config as it stands and returning the config to write. Either way
    the config compared and written is READ UNDER THE LOCK: a door that built its
    document from a read taken before the lock wrote a copy predating the save it
    waited for, and that save's change was lost while both answered ok. So every
    door that edits one key passes `mutate`.

    `via` names the door in the journal row's actor. It is "panel" for the panel's
    own routes; a command-line door says its own name, so the row does not claim
    the panel wrote what a shell did.
    """
    _, vc, _, _ = _cores()
    if mutate is None and not isinstance(obj, dict):
        return {"ok": False, "findings": ["config must be a JSON object"]}
    if mutate is None:
        # A whole document is refused before any lock, in its own words.
        findings, warnings = vc.validate_config(obj)
        if findings:
            return {"ok": False, "findings": findings, "warnings": warnings}
    path = _config_path(project)
    if not _within(project, path):
        return {"ok": False, "findings": ["refused: path escapes project"]}
    # The config decides where the manifest is and which guards run; writing it
    # under a running phase is the same class of surprise as writing the manifest.
    # The read that locates the lock is not the one the write is built from.
    lock = _acquire_write_lock(project, read_config(project), None)
    if lock.get("blocked"):
        return lock["response"]
    said = None
    try:
        current = read_config(project)
        target = mutate(dict(current)) if mutate is not None else obj
        if not isinstance(target, dict):
            return {"ok": False, "findings": ["config must be a JSON object"]}
        findings, warnings = vc.validate_config(target)
        if findings:
            return {"ok": False, "findings": findings, "warnings": warnings}
        applied = _config_changes(current, target)
        if not applied:
            # Nothing to write. Not an error and not a lie either: the response
            # says `unchanged`, so the panel can say "no changes" rather than
            # "saved" - and no file is touched, so a save with nothing in it
            # cannot rewrite a config someone else edited in the meantime.
            return {"ok": True, "findings": [], "warnings": warnings,
                    "applied": [], "unchanged": True, "journaled": False,
                    "journaledWhy": "unchanged",
                    "path": _output.posix_rel(path, project)}
        machine = _machine_path_findings(project, applied)
        if machine:
            return {"ok": False, "findings": machine, "warnings": warnings}
        # Raw: the user's own settings. A typed machine path is refused at the
        # door above; one already on disk is theirs to change, not this save's.
        _mio.raw_atomic_write_json(path, target, indent=2)
    finally:
        said = _release_write_lock(lock)
    # The config was still written; what the sentence adds is that something else
    # was writing beside it, which is not a reason to report a failure and is not
    # a thing to drop either.
    if said:
        warnings = list(warnings) + [said]
    out = {"ok": True, "findings": [], "warnings": warnings, "applied": applied,
           "path": _output.posix_rel(path, project)}
    # `current`, not the config just written: the actor is resolved under the mode
    # that was in force when they made the change, not one this same save may have
    # altered.
    out.update(_journal(project, current, "config.write", out["path"], applied,
                        via=via))
    return out


# The keys one config patch entry may carry. `pin` is the form's own marker for a
# list that copies a shipped default into the file; it changes nothing written.
_PATCH_ENTRY_KEYS = ("path", "value", "remove", "pin")


def _config_patch_findings(patch):
    """Why a config patch cannot be applied, judged before anything is read.

    A path is a LIST of key segments, never a dotted string: a key may itself hold
    a dot (a model id under `usage.pricing`), and a joined path cannot say where
    such a key ends. An entry either sets a `value` or carries `remove: true`.
    """
    if not isinstance(patch, list):
        return ["config patch must be a list of entries"]
    findings = []
    for i, e in enumerate(patch):
        if not isinstance(e, dict):
            findings.append("config patch entry %d must be an object" % i)
            continue
        extra = sorted(k for k in e if k not in _PATCH_ENTRY_KEYS)
        if extra:
            findings.append("config patch entry %d has unknown key(s) %s"
                            % (i, ", ".join(extra)))
        path = e.get("path")
        if not (isinstance(path, list) and path
                and all(isinstance(k, str) and k for k in path)):
            findings.append("config patch entry %d: path must be a non-empty list "
                            "of non-empty key segments" % i)
        has_value, remove = "value" in e, e.get("remove", False)
        if remove not in (True, False) or has_value == bool(remove):
            findings.append("config patch entry %d must either set a value or "
                            "carry remove: true, not both and not neither" % i)
        if e.get("pin", False) not in (True, False):
            findings.append("config patch entry %d: pin must be a boolean" % i)
    return findings


def _remove_path(cfg, path):
    """Delete one path and every container that delete left empty, upward.

    A path that is not there is a no-op, whichever step is missing or is not an
    object. Mirrors `delPath` in `ui/panel/settings.js`, so a removal leaves the
    file in the shape the form drew.
    """
    chain = [cfg]
    for k in path[:-1]:
        nxt = chain[-1].get(k)
        if not isinstance(nxt, dict):
            return
        chain.append(nxt)
    chain[-1].pop(path[-1], None)
    for depth in range(len(path) - 1, 0, -1):
        if chain[depth]:
            return
        chain[depth - 1].pop(path[depth - 1], None)


def _set_path(cfg, path, value):
    """Write one path, replacing any step that is not an object with a fresh one.

    A path is a statement about shape, so writing `usage.bands.highUSD` says
    `usage.bands` is an object. Mirrors `setPath` in `ui/panel/settings.js`.
    """
    cur = cfg
    for k in path[:-1]:
        if not isinstance(cur.get(k), dict):
            cur[k] = {}
        cur = cur[k]
    cur[path[-1]] = value


def apply_config_patch(config, patch):
    """The config with a (valid) patch applied; `config` is not mutated.

    Removals run before writes, so an entry replacing a branch with a leaf, or a
    leaf with a branch, lands whichever way round the form listed them. Every key
    no entry names keeps the value it was read with - a float such as 5.0 included,
    which a copy that went through a browser's JSON comes back without.
    """
    out = copy.deepcopy(config if isinstance(config, dict) else {})
    for e in patch:
        if e.get("remove"):
            _remove_path(out, e["path"])
    for e in patch:
        if not e.get("remove"):
            _set_path(out, e["path"], copy.deepcopy(e["value"]))
    return out


def write_config_patch(project, body):
    """`PUT /api/config` - apply a form's patch: `{"patch": [...]}`.

    Two forms send one: Settings, and the Policy tab, whose every path starts at
    `policy`. A policy patch is judged by the same whole-config validation as any
    other, which hands the block to `_policy.validate_policy`, so a malformed rule
    is refused here with nothing written, in the policy's own words.

    The form used to send its whole copy of the config, which rewrote keys nobody
    changed: the copy predated anything written after the page loaded and had lost
    the float/int distinction on its way through the browser. A patch names only
    what changed, and it is applied by `write_config(mutate=...)` to the config
    read UNDER the write lock, so a key another writer changed in between keeps
    their value. The file is still re-serialized whole: the stdlib's JSON keeps no
    formatting, which the confirm dialog says before the save.
    """
    if not isinstance(body, dict):
        return {"ok": False, "findings": ["config patch body must be a JSON object"]}
    patch = body.get("patch")
    findings = _config_patch_findings(patch)
    if findings:
        return {"ok": False, "findings": findings}
    return write_config(project, mutate=lambda cfg: apply_config_patch(cfg, patch))

def theme_state(project):
    """`GET /api/theme` — the theme in effect, the vocabulary to edit it with,
    and the default to measure changes against.

    The DEFAULT ships in the payload rather than being re-derived in the
    browser: "what did I change" is theme-minus-default, and a second copy of
    the default in JS is how the two answers start disagreeing."""
    config = read_config(project)
    info = _theme.resolve_theme(project, config)
    stored = info["theme"] or {}
    return {
        "theme": stored,
        "default": _theme.DEFAULT_THEME,
        "groups": [{"key": k, "title": t, "tokens": list(names)}
                   for k, t, names in _theme.THEME_GROUPS],
        "single": sorted(_theme.THEME_SINGLE),
        "source": info["source"],
        "path": (_output.posix_rel(info["path"], project)
                 if info.get("path") else None),
        "name": info["name"],
        "error": info["error"],
        "warnings": _theme.contrast_warnings(stored) if stored else [],
        "layout": _theme.theme_layout(stored),
        "densities": sorted(_theme.DENSITIES),
        # Which themes this project can switch to — files on disk, plus the
        # built-in. A preset IS a saved file here; a registry beside them would
        # be a second list to keep in step.
        "saved": _theme.list_themes(project),
        # The cards a view is allowed to reorder, named by the renderer that
        # draws them. Server-side so the editor lists what EXISTS rather than
        # what somebody typed into a theme file.
        "cards": {"over": ["phases", "gate", "ready", "bugs"]},
        # Which group the editor keeps locked until asked twice. The palette is
        # validated for colour-vision deficiency against these very surfaces,
        # and arbitrary values make a chart two readers see differently — so the
        # unlock is a deliberate act, and the validator's verdict stays visible
        # afterwards. It is never a refusal: the user's decision, 2026-08-16.
        "locked": ["charts"],
    }


def _theme_changes(before, after):
    """Dotted change rows for a theme save, in the shape confirmChanges reads —
    the same vocabulary the config and composition saves answer in.

    EFFECTIVE values on both sides, resolved through the shipped default. A theme
    file names only what its author overrode, so the raw entry for anything else
    is absent — and reporting `from: null` for a token the reader saw a colour in
    made every first-time edit read as a mismatch against the dialog, which shows
    what is on screen. The same absence appears on the `after` side when a token
    is reverted, so both are resolved the same way.
    """
    rows = []
    defaults = _theme.DEFAULT_THEME

    def effective(entry, name, key):
        v = (entry or {}).get(key)
        if v is not None:
            return v
        d = defaults.get(name) or {}
        return d.get(key) if d.get(key) is not None else d.get("$value")

    for name in _theme.THEME_TOKENS:
        b = before.get(name) if isinstance(before, dict) else None
        a = after.get(name) if isinstance(after, dict) else None
        for mode, key in (("light", "$value"), ("dark", "$dark")):
            if name in _theme.THEME_SINGLE and mode == "dark":
                continue
            bv = effective(b, name, key)
            av = effective(a, name, key)
            if bv == av:
                continue
            rows.append({
                # `target`, the key every change row in this protocol uses and
                # the one the panel's dialog and cfTouched dereference. Both
                # sides said `scope` here, so they agreed with each other and
                # with nothing else: the dialog printed a blank target cell.
                "target": "theme",
                "field": "%s · %s" % (name, mode) if name not in _theme.THEME_SINGLE
                         else name,
                "from": bv,
                "to": av,
            })
    return rows


def _layout_changes(before, after):
    """Change rows for the non-token half — the density and the card order read
    as decisions, so they are shown as decisions rather than as JSON."""
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    rows = []
    # NORMALISED BEFORE COMPARING, not only for display. Comparing the raw values
    # made "absent" differ from "comfortable" while the row then printed both as
    # "comfortable" - a change row whose from and to were IDENTICAL, emitted
    # whenever a theme with no density was saved by a panel that sends the
    # default explicitly. Found by the differential test that holds this function
    # equal to the panel's `tLayChanges`: the panel normalises both sides, so the
    # dialog showed nothing and the save reported a row, which is exactly the
    # mismatch `appliedDiff` is there to notice.
    b_density = before.get("density") or "comfortable"
    a_density = after.get("density") or "comfortable"
    if b_density != a_density:
        rows.append({"target": "theme", "field": "layout · density",
                     "from": b_density, "to": a_density})
    bo, ao = before.get("order") or {}, after.get("order") or {}
    for view in sorted(set(list(bo) + list(ao))):
        if bo.get(view) != ao.get(view):
            rows.append({"target": "theme", "field": "layout · order · " + view,
                         "from": ", ".join(bo.get(view) or []) or "(default)",
                         "to": ", ".join(ao.get(view) or []) or "(default)"})
    return rows


def write_theme(project, body):
    """`PUT /api/theme` — write the project's theme file.

    Refused BEFORE anything is written, in the theme's own words (an unknown
    token, a value that is not a value), because a theme reaches a stylesheet
    that gets emailed and published. Contrast is reported as a WARNING and
    written anyway: how readable a reader wants their own panel is their call.

    `reset: true` deletes the file — back to the default look — rather than
    writing a theme that merely happens to equal it, so the next reader sees
    "no project theme" and not "a theme that says nothing".
    """
    if not isinstance(body, dict):
        return _not_a_json_object()
    path = os.path.join(project, ".claude", _theme.THEME_FILENAME)
    before = _theme.resolve_theme(project, read_config(project))["theme"] or {}
    if body.get("reset"):
        try:
            if os.path.isfile(path):
                os.remove(path)
        except Exception as exc:
            return {"ok": False, "findings": ["cannot remove %s: %s" % (path, exc)]}
        rows = _theme_changes(before, {})
        _journal(project, read_config(project), "theme.reset",
                 os.path.join(".claude", _theme.THEME_FILENAME), rows)
        return {"ok": True, "applied": rows, "reset": True,
                "warnings": [], "written": [".claude/" + _theme.THEME_FILENAME]}
    # `use` switches which theme is worn without touching any theme file: it is
    # a one-key config edit (ui.theme), written through the one config writer.
    if body.get("use") is not None:
        want = str(body.get("use") or "").strip()

        def wear(cfg):
            ui = dict(cfg.get("ui") or {})
            if want in ("", "slate-teal"):
                ui.pop("theme", None)          # back to the search order
            else:
                ui["theme"] = want
            if ui:
                cfg["ui"] = ui
            else:
                cfg.pop("ui", None)
            return cfg
        return write_config(project, mutate=wear)
    theme = body.get("theme")
    if not isinstance(theme, dict):
        return {"ok": False, "findings": ["theme must be an object of tokens"]}
    findings, warnings = _theme.validate_theme(theme)
    layout = body.get("layout")
    lf, lw = _theme.validate_layout(layout)
    findings, warnings = list(findings) + lf, list(warnings) + lw
    if findings:
        return {"ok": False, "findings": findings, "warnings": warnings}
    rows = _theme_changes(before, theme) + _layout_changes(
        _theme.theme_layout(before), layout)
    payload = {
        "$schema": "https://design-tokens.org/schema.json",
        "$description": "audit panel/report theme — token values only; the CSS "
                        "is compiled from this and never stored.",
        "name": str(body.get("name") or "custom"),
        "tokens": theme,
    }
    if isinstance(layout, dict) and layout:
        payload["layout"] = layout
    history = body.get("history")
    if isinstance(history, list):
        # Capped where it is written, not where it is read: an unbounded trail
        # in a file somebody commits grows without anyone deciding to keep it.
        payload["history"] = history[-100:]
    save_as = str(body.get("saveAs") or "").strip()
    if save_as:
        # A named copy, and the config pointed at it: "Save as" means "keep this
        # one AND wear it", which is two writes and would be a half-done state
        # if either were skipped.
        slug = "".join(ch if (ch.isalnum() or ch in "-_") else "-"
                       for ch in save_as.lower())[:40].strip("-") or "theme"
        path = os.path.join(project, ".claude", "themes", slug + ".json")
        payload["name"] = save_as
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Raw: a theme is the user's own settings, not a record the plugin wrote.
        _mio.raw_atomic_write_json(path, payload, indent=2)
    except Exception as exc:
        return {"ok": False, "findings": ["cannot write %s: %s" % (path, exc)]}
    # Read it back through the same door every other reader uses: a file that
    # writes but does not resolve is the failure this catches.
    back, err = _theme.load_theme_file(path)
    if err:
        return {"ok": False, "findings": ["written but not readable back: %s" % err]}
    written = [_output.posix_rel(path, project)]
    if save_as:
        res = write_config(project, mutate=lambda cfg: dict(
            cfg, ui=dict(cfg.get("ui") or {}, theme=written[0])))
        if not res.get("ok"):
            return res
    _journal(project, read_config(project), "theme.save", written[0], rows)
    return {"ok": True, "applied": rows, "warnings": warnings,
            "written": written, "theme": back, "savedAs": save_as or None}


def _reject_unknown(patch):
    for top in patch:
        if top not in ("meta", "phases", "tasks"):
            return "unknown patch section %r" % top
    for k in (patch.get("meta") or {}):
        if k not in _META_KEYS:
            return "meta.%s is not editable here" % k
    for _pid, pv in (patch.get("phases") or {}).items():
        for k in (pv or {}):
            if k not in _PHASE_KEYS:
                return "phase.%s is not editable here" % k
    for _tid, tv in (patch.get("tasks") or {}).items():
        for k in (tv or {}):
            if k not in _TASK_KEYS:
                return "task.%s is not editable here" % k
    return None


def _apply_priority(manifest, phase, value):
    """Set or clear one phase's `priority`. Returns None, or a refusal string.

    THE RULE COMES FROM `_priority.tier_one_holder()`, WHICH IS ALSO WHAT
    `set-priority.py` ASKS. The Policy tab is the precedent: the verdict the UI
    shows is produced by the function the hook calls, so the panel cannot promise
    a write the CLI would refuse. Two places deciding what is legal are two rules,
    and the disagreement always surfaces as a save that succeeds in one surface
    and fails in the other.

    `null` is the clear — the same spelling the task `skills` opt-out uses, and
    the one a select can send for "no pin". There is no --force here on purpose:
    the panel offers the choices that are legal, and forcing a second holder of a
    unique tier is a deliberate act that belongs on a command line where the
    consequence can be typed out.
    """
    if value is None:
        phase.pop(_priority.FIELD, None)
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return ("phase %s priority must be a positive integer, or null to "
                "clear it - a tier is a rank starting at 1, and an absent "
                "priority is how a phase says 'unprioritised'"
                % (phase.get("id"),))
    if value == _priority.UNIQUE_TIER:
        others = [p for p in (manifest.get("phases") or [])
                  if isinstance(p, dict) and p is not phase]
        holder = _priority.tier_one_holder(others)
        if holder is not None:
            return ("phase %s cannot take priority %d: %s already holds it, "
                    "and that is the one tier that must be unique. Clear %s "
                    "first, or pick another tier."
                    % (phase.get("id"), _priority.UNIQUE_TIER, holder, holder))
    phase[_priority.FIELD] = value
    return None


def _apply_ado_parent(manifest, phase, value):
    """Set, clear or delete one phase's `adoParent`. None, or a refusal string.

    THREE STORED STATES AND THREE PATCH SPELLINGS, and the middle one is the
    whole reason this is not `_apply_priority` with a different field name:

      the use-fallback marker -> DELETE the key (fall through to
                                 meta.ado.parentWorkItem)
      null                    -> STORE null (hangs under nothing, on purpose)
      an object               -> STORE it, once the shape check has passed

    `null` IS THE ASYMMETRY. Every other nullable field in this patch section
    treats null as the clear, and here it is a value: pruning it would put the
    phase back under `meta.ado.parentWorkItem`, which is the exact override
    `adoParent` exists to undo, and it would do it silently - the panel would
    report a saved change that means the opposite of what was chosen. The pair
    is asserted in ONE case in `test__panel_write.py` so the difference reads as
    deliberate rather than as something discovered.

    THE SHAPE COMES FROM `_ado_parent.declaration_findings`, which is what
    `validate-manifest.py` asks - `_apply_priority`'s arrangement exactly. The
    validator runs again afterwards and would catch a bad declaration anyway;
    what refusing here buys is the message that names the field, instead of a
    wall of manifest findings about a document the operator did not type.

    `manifest` is unused and stays in the signature because every applier in
    this file takes it: `_apply_priority` needs the OTHER phases to answer its
    question, and a sibling that dropped the argument would read as if this rule
    were local when what makes it local is a fact about the rule, not about the
    call.
    """
    if _ado_parent.is_use_fallback(value):
        phase.pop(_ado_parent.FIELD, None)
        return None
    where = "phase %s" % (phase.get("id"),)
    findings, _warnings = _ado_parent.declaration_findings(
        {"id": phase.get("id"), _ado_parent.FIELD: value}, where)
    if findings:
        return "; ".join(findings)
    phase[_ado_parent.FIELD] = value
    return None


def _apply_ado_tracked(manifest, phase, value):
    """Set or clear one phase's `adoTracked`. None, or a refusal string.

    `null` IS THE CLEAR HERE, and that is the OPPOSITE of `_apply_ado_parent`
    one function up - which is why the two are written apart rather than shared.
    There, null is a value ("hangs under nothing, on purpose") and pruning it
    would silently restore the override the key exists to undo. Here the schema
    says `"type": "boolean"`, so null is not a value the field can hold and the
    key's absence is the only thing it can mean: clearing it puts the phase back
    on the default, which is TRACKED, and that is what the operator chose.

    THE SHAPE COMES FROM `_ado_tracked.declared`, which is what every other
    reader of this field asks - `_apply_ado_parent`'s arrangement exactly. It
    refuses `bool` before `int` on purpose, so `adoTracked: 1` is named as the
    typo it is rather than stored as a declaration; a refusal here says which
    field is wrong instead of handing back a wall of validator findings about a
    document the operator did not type.

    `manifest` is unused and stays in the signature for the reason it does on
    every applier in this file: `_apply_priority` needs the OTHER phases to
    answer its question, and a sibling that dropped the argument would read as
    if this rule were local when what makes it local is a fact about the rule.
    """
    if value is None:
        phase.pop(_ado_tracked.FIELD, None)
        return None
    _declared, problem = _ado_tracked.declared(
        {"id": phase.get("id"), _ado_tracked.FIELD: value})
    if problem is not None:
        return problem
    phase[_ado_tracked.FIELD] = value
    return None


def _patched_skill_names(patch):
    """Every skill name a composition patch would WRITE, deduped, in written order.

    `meta.reviewSkill` and each task's `skills` — the two places the form can put
    one. `null` and a non-string contribute nothing: the shape check downstream
    owns those, and refusing them here would give a reader the wrong reason.
    """
    out = []
    values = [(patch.get("meta") or {}).get("reviewSkill")]
    for _tid, tv in sorted((patch.get("tasks") or {}).items()):
        skills = (tv or {}).get("skills")
        values.extend(skills if isinstance(skills, list) else [])
    for value in values:
        if isinstance(value, str) and value.strip() and value.strip() not in out:
            out.append(value.strip())
    return out


def _reject_stranded(project, config, patch, _discover=None):
    """The refusal string when `portability` is strict and a name would not travel.

    PREVENTION AT THE POINT OF CHOICE. The doctor reports this after the fact and
    the gate can fail a build over it, but the panel is where the name is picked,
    and a defect kept out of the manifest never has to be found in it.

    Three things are deliberately NOT refused. A name neither discovery nor the
    resolver has seen is accepted, because an inventory is not a whitelist and
    refusing an unknown name is a different feature with different consequences.
    A name whose verdict is UNKNOWN is accepted, because a refusal needs a basis
    and there is none. And everything is accepted under `warn` and `off` — the
    tier is what the user set, and a panel that ignored it would be worse than one
    that never had the switch.

    THE VERDICT MUST DESCRIBE THE COPY A SESSION LOADS, and
    `_skill_places.loaded_verdict` - the call doctor's portability row makes - is
    that verdict. The scan keeps one copy per name in its own order and reads one
    home, so its verdict can be about the project copy while the launcher loads a
    personal one, or about no copy at all while the launcher finds one under
    another home. Then the loaded file is graded by its tier, and a personal copy
    is refused: accepting on the mismatch would let a name through strict that a
    clone cannot load. A name the resolver finds nowhere has no loaded copy, and
    the scan's is the only one the name can mean.

    Fails OPEN on a scan that raises: this is a write path, and taking somebody's
    edit away because a filesystem walk failed is not a trade this makes.
    """
    if _config_rules.portability_mode(config) != "strict":
        return None
    names = _patched_skill_names(patch)
    if not names:
        return None
    bad = stranded_skills(project, names, _discover)
    if not bad:
        return None
    return stranded_refusal(bad)


def stranded_skills(project, names, _discover=None):
    """`[(name, basis), ...]` for the names a session loads from a place a clone
    does not carry: the shared verdict (`_skill_places.stranded_names`) over this
    machine's inventory and home.

    The tier a caller applies is its own: the panel refuses under strict, the CLI
    writers refuse under strict and warn under warn. Fails OPEN on a scan that
    raises, as `_reject_stranded` says why."""
    try:
        found = (_discover or _panel_discovery.discover)(project) or {}
    except Exception:
        return []
    return _skill_places.stranded_names(
        names, _skill_places.inventory_by_name(found), project,
        _claude_home.claude_home(), _output.PLUGIN_ROOT)


def stranded_refusal(bad, setting="the Settings tab"):
    """The refusal sentence for `stranded_skills`' result, `setting` naming where
    `portability` is changed."""
    named = ["%r - %s" % (name, basis) for name, basis in bad]
    return ("portability is strict and %s would not survive a clone of this "
            "repository: %s. Vendor the skill under .claude/skills/, declare its "
            "plugin in the COMMITTED .claude/settings.json (both keys), or set "
            "portability to 'warn' in %s to record it anyway"
            % ("this name" if len(bad) == 1 else "these names",
               _output.some_of(named, sep="; "), setting))


def apply_composition_patch(manifest, patch):
    """Apply an allow-listed composition patch to `manifest` in place.
    Returns None on success or an error string. Never touches structure."""
    err = _reject_unknown(patch)
    if err:
        return err
    meta = manifest.setdefault("meta", {})
    for k in _META_KEYS:
        if k in (patch.get("meta") or {}):
            meta[k] = patch["meta"][k]
    by_pid = {p.get("id"): p for p in (manifest.get("phases") or [])
              if isinstance(p, dict)}
    for pid, pv in (patch.get("phases") or {}).items():
        ph = by_pid.get(pid)
        if ph is None:
            return "unknown phase %r" % pid
        if "reviewModel" in (pv or {}):
            rev = ph.get("review")
            if not isinstance(rev, dict):
                rev = ph["review"] = {}
            rev["model"] = pv["reviewModel"]
        if _priority.FIELD in (pv or {}):
            err = _apply_priority(manifest, ph, pv[_priority.FIELD])
            if err:
                return err
        if _ado_parent.FIELD in (pv or {}):
            err = _apply_ado_parent(manifest, ph, pv[_ado_parent.FIELD])
            if err:
                return err
        if _ado_tracked.FIELD in (pv or {}):
            err = _apply_ado_tracked(manifest, ph, pv[_ado_tracked.FIELD])
            if err:
                return err
        # THE OTHER HALF OF `meta.areas`. The registry has had an editor
        # since areas existed, and no phase could be put IN an area afterwards -
        # `audit-task add-phase --area` writes it at creation and nothing wrote it
        # again. A registry you can curate while nothing can be assigned to it is
        # half a feature, and the half that is missing is the one every rollup,
        # every per-area total and every doctor area check reads.
        #
        # Written through `_areas.areas_of`, which is the resolution every other
        # surface already shares: it trims, drops empties and DEDUPES, and it is
        # what decides that `["api","api"]` is one tag. A second normalisation
        # here is how one phase comes to count twice in a per-area total.
        if "area" in (pv or {}):
            tags = _areas.areas_of(pv["area"])
            if not tags:
                # An emptied box is "no area", spelled by REMOVING the key: an
                # empty string or an empty list would both validate and both read
                # as "tagged with nothing", which is a different claim from
                # untagged and the one the area fallback treats as considered.
                ph.pop("area", None)
            else:
                # One tag stays a STRING, as `audit-task` writes it: the manifest
                # carries both shapes and a list of one would be a needless
                # difference between two writers of the same field.
                ph["area"] = tags[0] if len(tags) == 1 else tags
    # Same index as `_composition_changes` reads, from the same owner, so the
    # dialog's preview and the write cannot disagree about which task a patch key
    # names. An id-less task is not addressable here and never was: a JSON patch
    # key is a string, so it could never have matched the `None` this used to key.
    by_tid = _mio.tasks_by_id(manifest)
    for tid, tv in (patch.get("tasks") or {}).items():
        t = by_tid.get(tid)
        if t is None:
            return "unknown task %r" % tid
        if "model" in (tv or {}):
            t["model"] = tv["model"]
        if "skills" in (tv or {}):
            sk = tv["skills"]
            # null is a legal VALUE, not a missing one (v0.37 B1): the explicit
            # opt-out that stops the area fallback. It is written as null so the
            # file says what the chips UI said ("none applies").
            if sk is not None and not (isinstance(sk, list)
                                       and all(isinstance(x, str) for x in sk)):
                return ("task %s skills must be an array of strings, or null "
                        "to say 'none applies'" % tid)
            t["skills"] = sk
    return None


def _touched_phase_ids(manifest, patch):
    """Which phases a patch actually changes — named directly, or owning a task."""
    touched = set((patch.get("phases") or {}).keys())
    want = set((patch.get("tasks") or {}).keys())
    if want:
        # `_mio.phase_of_task` answers exactly this question and is deliberately
        # NOT used: it is LAST-wins, so on a duplicate task id it would name one
        # phase, while this needs EVERY phase holding a task by that name. The
        # answer decides which shards get written, and writing a shard that did
        # not need it costs a re-serialize; missing one loses the edit.
        for ph, t in _mio.iter_tasks(manifest):
            if t.get("id") in want:
                touched.add(ph.get("id"))
    return touched


def _write_back(project, mpath, raw_index, assembled, patch, touched,
                healed_ids=()):
    """Persist a patched manifest into whichever layout it is stored in.

    SINGLE FILE: write the assembled dict; it IS the file.

    SHARDED: write only what the patch touched — the body of each touched phase's
    shard, and the index only if `meta` changed. Two reasons this is targeted
    rather than a wholesale `save_sharded`:

      * The index stub is deliberately {id, title, shard} with no body mirror, and
        `_merge_phase` treats the shard as the source of truth. Writing a phase's
        `review.model` into the stub — which is what this used to do — put it
        somewhere the next load discards.
      * Rewriting untouched shards would renormalize files no one edited and
        manufacture merge conflicts against the parallel phase branches the
        sharded layout exists to keep conflict-free.

    Returns the list of written paths, project-relative.
    """
    if not _mio.is_sharded(raw_index):
        _write_plan_json(mpath, assembled)
        return [_output.posix_rel(mpath, project)]

    base = os.path.dirname(os.path.abspath(mpath))
    by_pid = {p.get("id"): p for p in (assembled.get("phases") or [])
              if isinstance(p, dict)}
    written = []
    # A phase whose patch touches ONLY index-only fields gets no shard write. Not
    # an optimisation: rewriting that shard would renormalise a file nobody edited
    # and manufacture a merge conflict against the parallel phase branch running
    # in it, for a value that does not live there.
    # `healed_ids` is subtracted because a heal is a STATUS change and status
    # lives in the shard body: a phase whose patch was priority-only but which
    # the heal also flipped still owes its shard write, and skipping it would
    # drop the heal silently.
    index_only_patch = set(
        pid for pid, pv in (patch.get("phases") or {}).items()
        if (pv or {}) and all(k in _mio.INDEX_ONLY_FIELDS for k in (pv or {}))
    ) - set(healed_ids or ())
    for stub in (raw_index.get("phases") or []):
        if not isinstance(stub, dict) or stub.get("id") not in touched:
            continue
        if stub.get("id") in index_only_patch:
            continue
        patched = by_pid.get(stub.get("id"))
        if patched is None:
            continue
        if "shard" not in stub:
            continue          # inline phase in a sharded index: falls to the index write
        spath = os.path.abspath(os.path.join(base, stub["shard"]))
        if not _within(project, spath):
            raise ValueError("refused: shard path escapes project: %s" % stub["shard"])
        # The stub owns the pointer and every index-only field. Writing
        # `priority` here would put it exactly where
        # `_manifest_io.index_only_in_bodies()` reports it as ignored - a value
        # the panel just promised to save, in a place the next load discards.
        body = _mio.shard_body(patched)[0]
        _write_plan_json(spath, body)
        written.append(_output.posix_rel(spath, project))

    # The INDEX is written for `meta`, and for any index-only field a phase patch
    # touched. Those two are separate reasons and both are needed: a priority
    # written only into the shard would vanish on the next load, and a save that
    # rewrote the index for every phase edit would renormalise a file nobody
    # touched - the merge conflicts the targeted write-back exists to avoid.
    index_only_touched = sorted(
        pid for pid, pv in (patch.get("phases") or {}).items()
        if any(k in (pv or {}) for k in _mio.INDEX_ONLY_FIELDS))
    if patch.get("meta") or index_only_touched:
        idx = dict(raw_index)
        if patch.get("meta"):
            idx["meta"] = assembled.get("meta") or {}
        if index_only_touched:
            idx["phases"] = [_index_only_stub(entry, by_pid)
                             for entry in (raw_index.get("phases") or [])]
        _write_plan_json(mpath, idx)
        written.append(_output.posix_rel(mpath, project))
    return written


def _index_only_stub(entry, by_pid):
    """One index entry with its index-only fields taken from the patched phase.

    A NEW dict per entry rather than a mutation of `raw_index`: the caller reads
    `raw_index` again after the write (and `_write_back` is called inside a lock
    whose failure path restores from disk), so editing it in place would leave a
    half-applied index in memory behind a write that raised.
    """
    if not isinstance(entry, dict):
        return entry
    patched = by_pid.get(entry.get("id"))
    if not isinstance(patched, dict):
        return entry
    out = dict(entry)
    for k in _mio.INDEX_ONLY_FIELDS:
        if k in patched:
            out[k] = patched[k]
        else:
            out.pop(k, None)
    return out


def apply_composition(project, patch):
    """Load manifest, apply an allow-listed patch, validate, write it back.

    Reads through the dual-format loader and patches the ASSEMBLED manifest. It
    used to read the raw index instead, which on a sharded manifest — this repo's
    own, and the shipped example's — meant the phases were stubs with no tasks in
    them: every per-task edit was refused as "unknown task" for a task the panel
    had just listed, phase edits landed in a stub the next load throws away, and
    even a meta-only save failed on a wall of validator findings about stubs
    missing fields they are not supposed to have.

    THE WRITE IS BUILT FROM A READ TAKEN UNDER THE LOCK. The first pass below only
    decides whether there is a write at all and which phases it touches - which
    phase locks may contend - and refuses early, lock-free, what no later read can
    rescue. The second pass reads the manifest again with the lock held and is
    the one written: a save that wrote the first pass's copy wrote a manifest
    predating the save it had waited for, and that save's change was lost while
    both answered ok.
    """
    # The schema LOADED AND BOUND, never the `schema=None` fallback: an
    # unreadable one is then a finding that refuses the save, where the
    # fallback only warned and let it through.
    vm = _cores()[0].bound_validator()
    if not isinstance(patch, dict):
        return {"ok": False, "findings": ["patch must be a JSON object"]}
    config = read_config(project)
    mpath = _manifest_path(project, config)
    if not _within(project, mpath):
        return {"ok": False, "findings": ["refused: manifest path escapes project"]}
    if not os.path.isfile(mpath):
        return {"ok": False, "findings": ["manifest not found: run /audit:init first"]}
    done, first = _composition_pass(project, config, mpath, patch, vm)
    if done is not None:
        return done
    lock = _acquire_write_lock(project, config,
                               first["touched"] if first["sharded"] else None)
    if lock.get("blocked"):
        return lock["response"]
    said = None
    try:
        done, plan = _composition_pass(project, config, mpath, patch, vm)
        if done is not None:
            return done
        if plan["sharded"] and not plan["touched"] <= first["touched"]:
            # The plan moved between the two reads so this save now reaches a
            # phase whose lock was never asked about. Refused rather than
            # written past a phase run that may own that shard.
            return {"ok": False, "findings": [
                "the plan changed while this save waited: it now touches %s, "
                "which it did not when the lock was taken - save again"
                % (", ".join(sorted(plan["touched"] - first["touched"])),)]}
        try:
            written = _write_back(project, mpath, plan["raw_index"],
                                  plan["assembled"], patch, plan["touched"],
                                  [r["target"] for r in plan["healed"]])
        except ValueError as exc:
            return {"ok": False, "findings": [str(exc)]}
    finally:
        said = _release_write_lock(lock)
    warnings = plan["warnings"]
    # As in `write_config`: the patch landed, and the sentence says another
    # session took the index lock while it was landing.
    if said:
        warnings = list(warnings) + [said]
    out = {"ok": True, "findings": [], "warnings": warnings,
           "applied": plan["applied"], "healed": plan["healed"],
           "path": _output.posix_rel(mpath, project),
           "layout": "sharded" if plan["sharded"] else "single",
           "written": written}
    out.update(_journal(project, config, "composition.write",
                        out["path"], plan["applied"] + plan["healed"]))
    return out


def _composition_pass(project, config, mpath, patch, vm):
    """`(response, None)` when the save ends here, or `(None, plan)` - the read
    manifest patched, validated and ready to write, with what it touches."""
    try:
        raw_index = _read_json(mpath)
    except Exception as exc:
        return {"ok": False, "findings": ["cannot parse manifest: %s" % exc]}, None
    if not isinstance(raw_index, dict):
        return {"ok": False, "findings": ["manifest root is not an object"]}, None
    try:
        assembled = _mio.load_manifest(mpath)
    except Exception as exc:
        return {"ok": False, "findings": ["cannot assemble manifest: %s" % exc]}, None
    if not isinstance(assembled, dict):
        return {"ok": False, "findings": ["manifest root is not an object"]}, None

    # Computed against the manifest as it is NOW, before the patch touches it: the
    # `from` half of every row has to be the value on disk, not the value the patch
    # is about to put there.
    applied = _composition_changes(assembled, patch)
    machine = _machine_path_findings(project, applied)
    if machine:
        return {"ok": False, "findings": machine}, None
    err = _reject_stranded(project, config, patch)
    if err:
        return {"ok": False, "findings": ["refused: " + err]}, None
    err = apply_composition_patch(assembled, patch)
    if err:
        return {"ok": False, "findings": ["refused: " + err]}, None
    # The heal rides a real write only (`applied` non-empty): an unchanged
    # save writes no file for it to ride, and the validator warning still
    # names the state for the reader. Validated AFTER healing -- the document
    # judged is the document written.
    healed = _heal_phase_status(assembled) if applied else []
    findings, warnings = vm.validate(assembled)
    # The browser joins these into ONE sentence with a separator (`core.js`
    # renderResult), so a rule that fires once per task arrives there as a
    # paragraph saying one thing nineteen times - the panel's own comment about
    # `staleNote` says why that reads as nineteen problems. `findings` is left
    # alone: it refuses the save, and a refusal is read item by item.
    warnings = _wg.collapse(warnings, assembled)
    sharded = _mio.is_sharded(raw_index)
    if findings:
        return {"ok": False, "findings": findings, "warnings": warnings}, None
    if not applied:
        # A patch whose every field already holds the value it asks for. Writing it
        # would rewrite shards nobody edited — the exact renormalisation the
        # targeted write-back exists to avoid — to record no change at all.
        return {"ok": True, "findings": [], "warnings": warnings, "applied": [],
                "healed": [], "unchanged": True, "journaled": False,
                "journaledWhy": "unchanged", "written": [],
                "path": _output.posix_rel(mpath, project),
                "layout": "sharded" if sharded else "single"}, None
    touched = _touched_phase_ids(assembled, patch)
    # A healed phase joins the write: in the sharded layout its status lives
    # in its own shard, which is only written for touched ids.
    touched.update(r["target"] for r in healed)
    return None, {"raw_index": raw_index, "assembled": assembled,
                  "applied": applied, "healed": healed, "warnings": warnings,
                  "touched": set(touched), "sharded": sharded}


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
