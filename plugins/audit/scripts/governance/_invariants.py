#!/usr/bin/env python3
"""
The orchestrator's invariants, re-derived from evidence after the run.

`README.md` and `plugins/audit/README.md` carry two columns: what a hook or a
script ENFORCES, and what the model FOLLOWS from `reference/orchestrator.md`.
The right-hand column is the honest half of this project's claim, and most of its
rows are marked `post-hoc` - the trace a breach would leave already sits in git,
in the phase's shard, in the journal and in the usage ledger, and what was
missing was the reader. This module is that reader. Every row it really covers
moves from the right column to the left, which is the only thing that turns a
policy into a guarantee.

WHAT IT REFUSES TO DO. A check answers from evidence or says it has none; it
never falls back to a default to fill a gap. That is why a verdict is one of five
words rather than a boolean:

    clean            something was examined and nothing contradicted the rule
    breach           the evidence contradicts the rule
    partial          examined, nothing wrong, and some of the evidence is gone
    no-basis         NOTHING could be examined - the loudest of the five, because
                     it is the one a boolean renders as "fine"
    not-applicable   the rule has no subject here (no high-risk task, no branch,
                     no recorded commit)

`clean` cannot be produced by looking at nothing: every check reports how many
subjects it actually examined, and a zero there becomes `no-basis` with the
reason printed beside it.

WHAT IT CANNOT SEE, said here rather than left for a reader to discover:

  * `git branch -d <branch>` at sign-off (orchestrator step 4e) takes the phase
    branch's reflog with it, so `branch-history` on a finished phase usually
    answers `no-basis` rather than `clean`.
  * A stash that was DROPPED rather than popped leaves no reflog entry, so a
    clean `refs/stash` is evidence and not proof.
  * A manifest state written between two commits left no bytes anywhere, so
    `manifest-revalidated` re-runs the validator on the states the phase
    COMMITTED and counts the journal rows whose bytes git no longer holds.
  * A push made from a different clone of the same repository writes nothing
    here.

None of those is a defect in this module; each is the shape of the evidence, and
a checker that smoothed them into `clean` would be the exact failure the README
section exists to stop.

Reads git, the manifest, the journal and the ledger, and does not raise for the
caller: a check that cannot run reports that it could not run. The one raise is
`result()`'s TypeError on a breach built without `found()`, which is a
programming error - `test__invariants.py` walks this file's syntax tree so CI
finds one before any run does. The one write is
`write_baseline`, which a caller reaches only by asking for it by name, and it
takes the `index` lock for its read-then-write.

THE BASELINE LIVES HERE AND NOT IN A COMMAND, because two surfaces give a verdict
over these checks - `verify-invariants.py` and `/audit:status --gate --fail-on
invariant-breach` - and a baseline one of them honoured would let the same history
pass one and fail the other. Both ask `apply_baseline` which breaches count.

This module carries no `--selftest` of its own; its cases live in
`tests/test__invariants.py`.
"""
import json
import os
import posixpath
import re
import shutil
import sys
import tempfile
import uuid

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

import _branch  # noqa: E402  (which branch a phase forks from, and the basis for it)
import _commit_trail  # noqa: E402  (is a recorded SHA still reachable, and the git runner)
import _evidence_io  # noqa: E402  (the test-evidence record: where it lives)
import _journal_io  # noqa: E402  (the trail: where it lives, its rows, their stateHash)
import _locks  # noqa: E402  (the index lock the baseline write is taken under)
import _manifest_io as _mio  # noqa: E402  (dual-format loader; single-file OR shards)
import _manifest_rules as _rules  # noqa: E402  (the validator this re-runs on old states)
import _manifest_crossrefs as _crossrefs  # noqa: E402  (FILEINDEX_PAIRING: the one finding a task commit cannot carry)
import _loader  # noqa: E402  (load_hooks_config: the one door between git's path base and the plan's)
import _manifest_vocab as _vocab  # noqa: E402  (one reading of a `files` entry's line suffix)
import _task_outputs  # noqa: E402  (`covers`: the one rule for whether a declared path holds a file)
import usage_ledger  # noqa: E402  (which model actually ran a task)

# The one git runner in the tree for this family of questions, reused rather than
# re-spelled. A second wrapper would be a second timeout, a second decoding rule,
# and a second answer to "what does it mean when git could not be asked" - which
# is the answer this whole module is built around.
_git = _commit_trail._git

CLEAN = "clean"
BREACH = "breach"
PARTIAL = "partial"
NO_BASIS = "no-basis"
NA = "not-applicable"

# Output order, and the order `verify-invariants.py` prints. It matches the order
# the invariants appear in `reference/orchestrator.md`'s own sections rather than
# any notion of severity: a reader comparing the two documents should not have to
# re-sort one of them in their head.
#
# `audit-state-scope` and `index-scope` have no section of their own to sit
# beside, and they are placed next to `commit-scope` rather than at the end for
# that reason. Each asks `commit-scope`'s question -- what did this commit stage,
# and was it allowed to -- about a DIFFERENT commit, and the three allow-lists
# differ entry by entry: a task commit may stage the task's `files` and only the
# part of the index its phase owns, the audit-state commit may not stage those files
# and may carry the index, and a manifest-index commit - a class history holds
# and nothing writes now - staged the index and nothing whatever besides. A reader
# comparing three commit-shaped rules needs them adjacent; separated, the
# differences that matter read as omissions.
#
# `landing-committed` comes last because it is the last thing a phase does: the
# landing, and the record of it reaching git.
CHECK_NAMES = ("commit-scope", "audit-state-scope", "index-scope",
               "evidence-committed", "branch-history", "manifest-revalidated",
               "high-risk-model", "base-ref", "landing-committed")

# A commit whose file list `git show --name-only` will not print. Stated as a
# constant because the empty output it produces is indistinguishable from "this
# commit touched nothing", and the second reading is the one that passes.
_MERGE_PARENTS = 2


# --- shapes -------------------------------------------------------------------
def verdict_of(breaches, gaps, examined, applies):
    """The five-word verdict, from what was found and what could be looked at.

    `examined` is the guard that makes `clean` mean something. A filter that
    narrowed to nothing produces an empty `breaches` list, and without this it
    would print the calmest word in the vocabulary; here it prints the loudest.
    """
    if not applies:
        return NA
    if breaches:
        return BREACH
    if not examined:
        return NO_BASIS
    if gaps:
        return PARTIAL
    return CLEAN


def found(line, subject, sha=None, local=False):
    """One breach: the sentence a reader is shown, and the key it is known by.

    THE KEY IS WHAT A BASELINE MATCHES, AND IT HOLDS NO PROSE. `subject` names
    the thing that broke the rule - a path, a task and a path, a run id, a ref,
    or a validator finding reduced by `_manifest_rules.finding_subject` to its
    locus and ids - and `sha` the commit it is recorded against, which every
    caller resolves to the full id through git first, since the manifest records
    whatever abbreviation a close wrote. A reworded template or validator
    message, or a count that moves between runs, changes what is printed and
    never what is matched.

    A SUBJECT MAY BE A PATH, AND THE BASELINE FILE STORES IT SCRUBBED: it is
    written through the plan's scrubbing writer, so a home path is stored as
    the outside token and an in-repo absolute path repo-relative. A baseline
    therefore compares `stored_key`s - this run's breach spelled the way the
    file would hold it - on both sides, and a subject the scrub rewrote still
    matches the next run.

    `local` marks a breach read from evidence a clone does not receive - a
    reflog, the stash, a remote-tracking ref, the gitignored usage ledger.
    """
    return {"line": line, "subject": str(subject),
            "sha": str(sha) if sha else None, "local": bool(local)}


def full_sha(git_root, sha):
    """The full commit id `sha` names, or `sha` itself when git cannot say."""
    code, out = _git(git_root, ["rev-parse", "-q", "--verify",
                                "%s^{commit}" % (sha,)])
    full = out.strip() if code == 0 else ""
    return full or str(sha)


def result(name, basis, breaches, gaps, examined, applies=True):
    """One check's answer. `basis` travels with it, always.

    A verdict with no basis beside it is the thing this module exists to replace,
    so the basis is a required argument rather than an optional decoration - the
    caller cannot forget it, because there is nowhere to leave it out.

    `breaches` are `found()` records. `breaches` in the answer stays the list of
    sentences every renderer prints, and `keys` is the parallel list of what each
    one is matched by - so a breach without a key cannot be built at all.
    """
    for item in breaches:
        if not (isinstance(item, dict) and "line" in item and "subject" in item):
            raise TypeError("%s: a breach must be built with found(), got %r"
                            % (name, item))
    return {
        "name": name,
        "verdict": verdict_of(breaches, gaps, examined, applies),
        "basis": basis,
        "breaches": [b["line"] for b in breaches],
        "keys": [{"subject": b["subject"], "sha": b["sha"], "local": b["local"]}
                 for b in breaches],
        "gaps": list(gaps),
        "examined": examined,
    }


def _rel(path, root):
    """`path` relative to `root`, "/"-separated - or None when it is outside.

    None rather than a `../..` path on purpose: a manifest that lives outside the
    git root cannot be committed at all (the orchestrator's own step 4c says so),
    and a caller that treated the escape as a path would compare it against a
    `git show` listing that can never contain it.
    """
    try:
        rel = _output.posix_rel(os.path.abspath(path),
                                os.path.abspath(root))
    except Exception:
        return None
    if rel == ".." or rel.startswith("../"):
        return None
    return rel


def _under(path, rel):
    """True when `path` IS `rel` or sits inside it.

    THE SEPARATOR IS THE WHOLE FUNCTION, and it is shared rather than spelled at
    each arm because both allow-lists below carry the same trap: written as a bare
    `startswith`, a sibling directory called `evidence-notes/` reads as inside
    `evidence/` and the list admits the rest of the repository one rename away.
    A falsy `rel` is False rather than a match on everything - an unresolved
    directory allows nothing, which is the direction that cannot invent a pass.
    The rule itself is `_task_outputs.covers`, not spelled here.
    """
    return _task_outputs.covers(rel, path)


def _git_available(git_root):
    """(ok, reason). `git` on PATH and a root to run it in, or why not."""
    if not git_root:
        return False, "no git root was resolved, so git could not be asked"
    if not shutil.which("git"):
        return False, "git is not on PATH, so nothing here could be asked"
    return True, ""


def phase_of(manifest, phase_id):
    """The phase dict with this id, or None. Never raises on a malformed manifest."""
    for phase in ((manifest or {}).get("phases") or []):
        if isinstance(phase, dict) and str(phase.get("id")) == str(phase_id):
            return phase
    return None


def manifest_files(manifest_path, phase):
    """(indexAbs, phaseFileAbs) - the index, and the file this phase lives in.

    In the sharded layout the phase's file is its shard and the index is a
    different file; in the single-file layout they are the same path, and the
    caller must not then read "the index was staged" out of a task commit that
    legitimately staged the only manifest there is.
    """
    index_abs = os.path.abspath(manifest_path)
    shard = (phase or {}).get("shard")
    if not shard:
        # The assembled phase carries no `shard` key; the index stub does. Read the
        # raw index rather than guessing a filename - `_shard_name` is the writer's
        # rule and a reader that re-derived it would drift the first time it changed.
        try:
            raw = _mio.read_json(index_abs)
        except Exception:
            return index_abs, index_abs
        for stub in (raw.get("phases") or []):
            if isinstance(stub, dict) and str(stub.get("id")) == str(
                    (phase or {}).get("id")) and stub.get("shard"):
                shard = stub["shard"]
                break
    if not shard:
        return index_abs, index_abs
    return index_abs, os.path.abspath(
        os.path.join(os.path.dirname(index_abs), str(shard)))


# --- which paths are records --------------------------------------------------
def _shard_files(raw_index, index_abs):
    """Absolute paths of every shard a raw index's phase stubs name, in stub
    order; none for the single-file layout or an index that is not a dict."""
    stubs = raw_index.get("phases") if isinstance(raw_index, dict) else None
    base = os.path.dirname(index_abs)
    return [os.path.abspath(os.path.join(base, str(stub["shard"])))
            for stub in stubs or [] if isinstance(stub, dict) and stub.get("shard")]


def record_rels(manifest_path, phase, project, git_root, head_index=None,
                config=None):
    """Git-root-relative paths (files or directories) that are RECORD, not work:
    the index, this phase's file, every other shard the index names, the journal
    directory and the filed returns' folder (`_evidence_io.returns_dir`) - each
    once, in that order. A path outside `git_root` is left out, since nothing
    there can be committed. The rest of the evidence directory is not record:
    no writer puts anything there any more, so nothing of it is carried as one.
    `head_index` is a second raw index - the one a commit holds - whose shards
    are record too.

    THE ONE DEFINITION, because the commands that ask it act on the answer in
    different ways and must not disagree: integrate-task carries these paths and
    exempts their changes from a member's own, audit-task refuses them as a
    task's `files` or a fix's scope, and commit-task-work stages them as records
    rather than as the task's declared work. While each composed its own list, a
    declared journal file or the sharded index was a record to one and the
    task's work to another.

    Every shard, not only this phase's: the index's `fileIndex` names tasks of
    every phase, so an index carried without the sibling shards it references is
    a plan that fails validation in the tree it lands in, and a sibling shard a
    carry put there must not then read as the task's own change."""
    config = _journal_io.load_config(project) if config is None else config
    index_abs, phase_abs = manifest_files(manifest_path, phase)
    try:
        raw = _mio.read_json(index_abs)
    except (OSError, ValueError):
        raw = None
    found = []
    for absolute in ([index_abs, phase_abs] + _shard_files(raw, index_abs)
                     + _shard_files(head_index, index_abs)
                     + [path for _place, path in
                        _evidence_io.record_places(project, config)]):
        rel = _rel(absolute, git_root)
        if rel is not None and rel not in found:
            found.append(rel)
    return found


def is_record_path(path, records):
    """Whether git-root-relative `path` is one of `records` or lives under one
    - a record directory's own tree (the journal, the filed returns) is still
    a record, and a sibling sharing only a prefix with one is not."""
    return any(_under(path, rel) for rel in records or ())


# --- where to look ------------------------------------------------------------
def git_root_for(manifest, project):
    """Where git runs: `project`, plus `meta.gitRoot` when the workspace nests.

    Here rather than in each caller because there are now two - the command and
    `/audit:status --gate` - and a workspace whose repository is a subdirectory is
    exactly the layout a second spelling gets wrong without saying anything.
    """
    rel = ((manifest or {}).get("meta") or {}).get("gitRoot") or "."
    return os.path.abspath(project if rel == "." else os.path.join(project, rel))


def ledger_dir_for(manifest, manifest_path):
    """This manifest's ledger directory, or None when it has none.

    Separate from `check_phase` on purpose: `ledger_dir=None` there MEANS "there
    is no ledger", and a library that quietly went looking would make an unmetered
    repository and a mislocated ledger read the same. Resolving is the caller's
    step, and this is the one implementation of it.
    """
    block = ((manifest or {}).get("meta") or {}).get("usage")
    try:
        return usage_ledger.find_ledger_dir(
            manifest_path,
            block.get("ledgerDir") if isinstance(block, dict) else None)
    except Exception:
        return None


# --- commit scope -------------------------------------------------------------
COMMIT_SCOPE_BASIS = ("git show --name-only <task.commit>, against what that "
                      "task declares - its `files` and the staged paths its own "
                      "honoured `outputs` cover (`_config.declared_git_rels`) - "
                      "its phase's manifest file, the journal directory and the "
                      "filed returns' folder - what execute-task.md step 4c "
                      "allows a task commit to stage - "
                      "plus the index when it is exactly its parent's with this "
                      "phase's owned part derived from the committed shard "
                      "(`owned_index`, which also takes each changed row of a bug "
                      "no task holds), and, read as before, rows a previous "
                      "release's recorder appended to a ledger file under the "
                      "evidence directory (`frozen_rows_appended`)")


def frozen_rows_appended(git_root, sha, parent, path):
    """True when commit `sha` changed `path` only by appending ledger rows to
    what `parent` held there - the one change under the evidence directory,
    outside the filed returns' folder, that a commit was ever made with.

    HOW A COMMIT OF THE PREVIOUS RELEASE IS READ AS BEFORE. That release's
    recorder appended a row per run to a ledger file and its commit verb
    staged the directory, so its commits carry exactly that change; no run
    writes there now, and the commit verb no longer stages the directory.
    Read off what the commit DID rather than off a date or a version, which
    no commit records: a row appended is the old writer's act, while a file
    that is no row, a rewritten or deleted row, or a line that parses as no
    row in the middle of what was added is nobody's, and stays the breach.
    A torn LAST line is a crash mid-append, which that writer could leave -
    in what the commit added, and in `parent`'s copy too. A parent ending in
    one is held to its last complete line (`_ledger_before`): that writer
    appended without ending the torn line first, so the torn bytes may open
    what was added, and they are set aside before the rows are read. The
    checks say that of the commit (`torn_parent_gaps`).
    """
    code, after = _git(git_root, ["show", "%s:%s" % (sha, path)])
    if code is None or code != 0:
        return False
    held = _ledger_before(git_root, parent, path)
    if held is None:
        return False
    complete, torn = held
    if not after.startswith(complete) or (
            complete and not complete.endswith("\n")):
        return False
    added = after[len(complete):]
    if torn and added.startswith(torn):
        added = added[len(torn):]
    rows, _torn = _journal_io.rows_from_text(added)
    return bool(rows) and all(
        isinstance(row.get("runId"), str) and row.get("runId")
        and not row.get("_unparseable") for row in rows)


def _ledger_before(git_root, parent, path):
    """`(complete, torn)` - what `parent` held at `path`, cut before a torn
    last line: one with no newline that does not read as JSON. `torn` is ""
    when there is none, and a complete row merely lacking its newline stays in
    `complete`. Both "" when there is no parent or it held no such file; None
    when git could not be run."""
    if not parent:
        return "", ""
    code, held = _git(git_root, ["show", "%s:%s" % (parent, path)])
    if code is None:
        return None
    if code != 0:
        return "", ""
    cut = held.rfind("\n") + 1
    if _journal_io.rows_from_text(held[cut:])[1]:
        return held[:cut], held[cut:]
    return held, ""


def torn_parent_gaps(git_root, sha, parent, path, evidence_rel):
    """The gap a check owes for a ledger file it passed as appended to while
    `parent`'s copy ended in a torn line - [] for any other path."""
    if not evidence_rel or not _is_ledger_file(path, evidence_rel):
        return []
    held = _ledger_before(git_root, parent, path)
    if not held or not held[1]:
        return []
    return ["%s ended in a torn line before commit %s, so the append was read "
            "against it up to its last complete line only and the torn bytes "
            "were not compared" % (path, sha[:12])]


def _record_or_frozen(path, journal_rel, evidence_rel, git_root, sha, parent):
    """True when commit `sha` (whose parent is `parent`) may carry
    git-root-relative `path` as record: in the journal, in the filed returns'
    folder under `evidence_rel`, or a ledger file in `evidence_rel` itself
    (`_is_ledger_file`) the commit only appended rows to
    (`frozen_rows_appended`)."""
    if _under(path, journal_rel):
        return True
    if not evidence_rel or not _under(path, evidence_rel):
        return False
    return (_under(path, _evidence_io.returns_in(evidence_rel, posixpath.join))
            or (_is_ledger_file(path, evidence_rel)
                and frozen_rows_appended(git_root, sha, parent, path)))


def _is_ledger_file(path, evidence_rel):
    """Whether git-root-relative `path` is a ledger file as
    `_evidence_io.ledger_files` lists them: a `.jsonl` file in the evidence
    directory itself. The only file a previous release's recorder appended
    to, so the only one whose appended rows read as that release's."""
    return (posixpath.dirname(path) == evidence_rel.rstrip("/")
            and path.endswith(".jsonl"))


def completed_bug_links(index_now, index_before, phase_body):
    """`[(bugId, taskId)]` - each bug link `phase_body` carries whose index
    half `index_now` holds and `index_before` did not.

    A BUG LINK HAS A HALF IN EACH FILE (`owned_index` carries it). A bug link
    has a half in each file - the task's `bugId` in the shard, the bug's
    `taskId` in the index - and the validator refuses either half alone, so a
    commit carrying the shard without the index records a manifest that does
    not validate. A link whose index half was already committed completes
    nothing here.
    """
    def taken(index):
        return dict((b.get("id"), b.get("taskId"))
                    for b in ((index or {}).get("bugs") or [])
                    if isinstance(b, dict))
    now, before = taken(index_now), taken(index_before)
    links = []
    for task in ((phase_body or {}).get("tasks") or []):
        if not isinstance(task, dict):
            continue
        bid, tid = task.get("bugId"), task.get("id")
        if isinstance(bid, str) and bid and tid and now.get(bid) == tid \
                and before.get(bid) != tid:
            links.append((bid, tid))
    return links


def json_at(git_root, rev, rel):
    """The JSON object git holds for `rel` at `rev`, or None when there is
    none - absent, unreadable or not an object, each of which completes no
    link."""
    if not rev or not rel:
        return None
    code, out = _git(git_root, ["show", "%s:%s" % (rev, rel)])
    if code is None or code != 0:
        return None
    try:
        doc = json.loads(out)
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def index_rows_owed(index_doc, shard_doc):
    """`[(path, taskId)]` - each file a task of `shard_doc` declares whose
    fileIndex row in `index_doc` does not name that task, in declaration order.

    A path is matched with its `:line-range` suffix dropped on both sides,
    which is the validator's own pairing rule, so this is empty exactly when
    that rule finds nothing missing for these tasks. An index with no
    fileIndex owes every declared file.
    """
    file_index = (index_doc or {}).get("fileIndex")
    named = {}
    for key, refs in (file_index.items() if isinstance(file_index, dict)
                      else ()):
        if isinstance(refs, list):
            named.setdefault(_vocab._strip_line_suffix(key), set()).update(
                r for r in refs if isinstance(r, str))
    owed = []
    for task in ((shard_doc or {}).get("tasks") or []):
        tid = task.get("id") if isinstance(task, dict) else None
        if not isinstance(tid, str) or not tid:
            continue
        for entry in (task.get("files") or []):
            if not isinstance(entry, str) or not entry.strip():
                continue
            path = _vocab._strip_line_suffix(entry)
            if tid not in named.get(path, ()) and (path, tid) not in owed:
                owed.append((path, tid))
    return owed


def _task_ids_of(shard_doc):
    return [t.get("id") for t in ((shard_doc or {}).get("tasks") or [])
            if isinstance(t, dict) and isinstance(t.get("id"), str)
            and t.get("id")]


def _derived_rows(shard_doc):
    """`[(path, taskId)]` - every file the shard's tasks declare, the
    `:line-range` suffix dropped, in declaration order, each once."""
    rows = []
    for task in ((shard_doc or {}).get("tasks") or []):
        tid = task.get("id") if isinstance(task, dict) else None
        if not isinstance(tid, str) or not tid:
            continue
        for entry in (task.get("files") or []):
            if isinstance(entry, str) and entry.strip():
                row = (_vocab._strip_line_suffix(entry), tid)
                if row not in rows:
                    rows.append(row)
    return rows


def _owned_rows(file_index, owned, derived):
    """`(fileIndex, added, dropped)` - `file_index` with the rows of the task
    ids in `owned` set to exactly `derived`: a row of an owned task the shard no
    longer declares is removed, a declared one it lacks is appended, every other
    task's entry keeps its place, and a key left naming nobody goes."""
    out, added, dropped, placed = {}, [], [], set()
    wanted = set(derived)
    for key, refs in (file_index or {}).items():
        path = _vocab._strip_line_suffix(key)
        refs = list(refs) if isinstance(refs, list) else refs
        if not isinstance(refs, list):
            out[key] = refs
            continue
        kept = []
        for ref in refs:
            if ref in owned and (path, ref) not in wanted:
                dropped.append((path, ref))
                continue
            if ref in owned:
                placed.add((path, ref))
            kept.append(ref)
        for row in derived:
            if row[0] == path and row not in placed:
                kept.append(row[1])
                placed.add(row)
                added.append(row)
        if kept:
            out[key] = kept
    for row in derived:
        if row not in placed:
            out.setdefault(row[0], []).append(row[1])
            placed.add(row)
            added.append(row)
    return out, added, dropped


def other_shards(index_doc, phase_id, read):
    """The documents of every phase of `index_doc` but `phase_id`, or None when
    one of them cannot be read - a set with a hole in it cannot say that no
    shard holds a task. `read` takes a stub's `shard` value and answers its
    document or None; a phase held inline is its own document."""
    docs = []
    for stub in (index_doc or {}).get("phases") or []:
        if not isinstance(stub, dict) or str(stub.get("id")) == str(phase_id):
            continue
        doc = read(stub["shard"]) if stub.get("shard") else stub
        if not isinstance(doc, dict):
            return None
        docs.append(doc)
    return docs


def shards_at(git_root, rev, index_rel, index_doc, phase_id):
    """`other_shards` as commit `rev` holds them, `index_doc` being the index
    whose stubs name them and `index_rel` where that index sits."""
    return other_shards(index_doc, phase_id, lambda name: json_at(
        git_root, rev, posixpath.normpath(
            posixpath.join(posixpath.dirname(index_rel), name))))


def _holds_bug(task, bug_id=None):
    """True when `task` is a live holder of a bug link: it names a bug (`bug_id`
    when given) and is not cancelled. A cancelled task's `bugId` is history -
    the bug's `taskId` has moved on to the task that replaced it - so it never
    decides which task a bug belongs to."""
    return (isinstance(task, dict) and task.get("status") != "cancelled"
            and isinstance(task.get("bugId"), str)
            and (bug_id is None or task["bugId"] == bug_id))


def _no_task_holds(bug, before, shard_now, elsewhere):
    """True when no task holds the bug row `bug`: its `taskId` is empty or names
    no task of any shard, and no task's `bugId` names it. `before` is the base's
    row, or None; `elsewhere` answers the other phases' documents.

    THE SHARDS ARE ASKED ONLY WHEN THEY COULD SAY OTHERWISE. A row that had no
    task in the base and has none now is linked by no shard of a plan that
    validates; a row naming a task, or one that just lost its task, may still
    be held by another phase's shard, and with no answer it is not taken."""
    tid = bug.get("taskId")
    if not tid and not (before or {}).get("taskId"):
        return True
    others = elsewhere()
    if others is None:
        return False
    shards = list(others) + [shard_now]
    return not any(tid in _task_ids_of(shard) for shard in shards) \
        and not any(_holds_bug(task, bug["id"])
                    for shard in shards
                    for task in ((shard or {}).get("tasks") or []))


def owned_index(base_index, source_index, shard_now, shard_parent, phase_id,
                others=None):
    """`(changes, doc)` - `base_index` with the part of it phase `phase_id` OWNS
    set to what its shard derives, and `changes` saying what that moved.

    THE ONE INVARIANT a commit carrying a shard holds the index to, asked by
    the writer (`commit-task-work.py`, against the parent it commits onto) and
    by the grader (`commit_scope`, against a commit's parent and the commit).
    The owned part is:
      - the fileIndex rows of this phase's tasks - every task `shard_now` holds
        or `shard_parent` held, so a task moved away or a file dropped takes
        its row with it - set to exactly the files `shard_now` declares;
      - each bug `shard_now` links (`task.bugId`) whose entry in
        `source_index` names that task back, taken whole from `source_index`;
      - each bug no task holds (`_no_task_holds`) whose row in `source_index`
        differs from `base_index`'s, taken whole from `source_index`. No
        phase's commit would otherwise ever carry it, so a close would stay
        open in every commit after it;
      - this phase's stub: its `_manifest_io._STUB_KEYS` mirrored from
        `shard_now`, and the stub taken from `source_index` when `base_index`
        has none (a new phase).
    Everything else is `base_index`'s, unchanged - the shared part of the index
    two parallel phases would meet on. `changes` is `{"rows", "dropped",
    "bugLinks", "stub"}`, a `bugLinks` pair naming no task (None) for a bug no
    task holds; `doc` is None when `base_index` is not an object.

    `others()` answers the other phases' documents (`other_shards`), and is
    called only when a bug row needs them; without it, or when it answers
    None, only a row with no task before or after is known to be held by none.
    """
    changes = {"rows": [], "dropped": [], "bugLinks": [], "stub": []}
    if not isinstance(base_index, dict):
        return changes, None
    source = source_index if isinstance(source_index, dict) else {}
    doc = json.loads(json.dumps(base_index))
    owned = set(_task_ids_of(shard_now)) | set(_task_ids_of(shard_parent))
    if isinstance(doc.get("fileIndex"), dict) or _derived_rows(shard_now):
        doc["fileIndex"], changes["rows"], changes["dropped"] = _owned_rows(
            doc.get("fileIndex") if isinstance(doc.get("fileIndex"), dict)
            else {}, owned, _derived_rows(shard_now))
    linked = dict((t.get("bugId"), t.get("id"))
                  for t in ((shard_now or {}).get("tasks") or [])
                  if _holds_bug(t))
    bugs = list(doc.get("bugs") or [])
    held = dict((b.get("id"), b) for b in bugs if isinstance(b, dict))
    asked = []

    def elsewhere():
        if not asked:
            asked.append(others() if others else None)
        return asked[0]

    whole, tasks = {}, {}
    for bug in source.get("bugs") or []:
        bid = bug.get("id") if isinstance(bug, dict) else None
        if not isinstance(bid, str) or not bid:
            continue
        if bid in linked:
            if bug.get("taskId") == linked[bid]:
                whole[bid], tasks[bid] = bug, linked[bid]
        elif bug != held.get(bid) \
                and _no_task_holds(bug, held.get(bid), shard_now, elsewhere):
            whole[bid], tasks[bid] = bug, None
    for i, bug in enumerate(bugs):
        if isinstance(bug, dict) and bug.get("id") in whole \
                and bug != whole[bug["id"]]:
            bugs[i] = json.loads(json.dumps(whole[bug["id"]]))
            changes["bugLinks"].append((bug["id"], tasks[bug["id"]]))
    for bid in [b for b in whole if b not in held]:
        bugs.append(json.loads(json.dumps(whole[bid])))
        changes["bugLinks"].append((bid, tasks[bid]))
    if bugs or "bugs" in doc:
        doc["bugs"] = bugs
    if isinstance(shard_now, dict):
        stubs = list(doc.get("phases") or [])
        at = [i for i, s in enumerate(stubs) if isinstance(s, dict)
              and str(s.get("id")) == str(phase_id)]
        fresh = [s for s in (source.get("phases") or []) if isinstance(s, dict)
                 and str(s.get("id")) == str(phase_id)]
        if at or fresh:
            stub = json.loads(json.dumps(stubs[at[0]] if at else fresh[0]))
            for key in _mio._STUB_KEYS:
                if key in shard_now and stub.get(key) != shard_now[key]:
                    stub[key] = shard_now[key]
                    changes["stub"].append(key)
            if at:
                stubs[at[0]] = stub
            else:
                stubs.append(stub)
                changes["stub"].append("new")
            doc["phases"] = stubs
    return changes, doc


def _commit_carries_needs(git_root, sha, parent, index_rel, phase_file_rel,
                          phase_id):
    """True when the index the commit `sha` recorded is exactly its parent's
    with this phase's owned part derived from the shard it recorded
    (`owned_index`), read off git."""
    committed = json_at(git_root, sha, index_rel)
    _changes, doc = owned_index(
        json_at(git_root, parent, index_rel), committed,
        json_at(git_root, sha, phase_file_rel),
        json_at(git_root, parent, phase_file_rel), phase_id,
        others=lambda: shards_at(git_root, sha, index_rel, committed,
                                 phase_id))
    return doc is not None and doc == committed


def _project_of(git_root, git_root_rel):
    """The project directory `git_root` sits at `git_root_rel` below, or None
    when the relative path climbs (`..`) and so cannot be walked back."""
    rel = str(git_root_rel or ".").replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if ".." in parts:
        return None
    return os.path.normpath(os.path.join(git_root, *([".."] * len(parts)))) \
        if parts else git_root


def _plan_spelling(hc, path, git_root, project):
    """The clause naming git-listed `path` the way the plan spells it
    (`_config.git_to_plan`), or saying it lies outside the project - the
    spelling then climbs out with `..`, which no entry can carry. A breach
    reader holds the path against the task's `files`, written in the plan's
    spelling, and in a project that is not the checkout's top the two differ."""
    rel = hc.git_to_plan(path, git_root, project)
    if rel == ".." or str(rel).startswith("../"):
        return "outside the project, so no entry of the task can name it"
    return "`%s` in the plan's spelling" % (rel,)


def commit_scope(phase, git_root, git_root_rel, phase_file_rel, index_rel,
                 journal_rel, evidence_rel=None, project=None):
    """A task commit staged what that task declares, its phase's manifest file,
    the two records beside it.

    WHAT A TASK DECLARES IS THE ONE READING: `_config.declared_git_rels` over
    this task alone, asked about the commit's own staged paths - its `files`
    entries spelled from the checkout's top (`plan_to_git`), and each staged
    path its own honoured `outputs` cover. The task commit stages exactly
    those (`commit-task-work.py` `stage_targets`), so a reading of `files`
    alone here refused, on history already landed, the output the commit had
    been built to carry. `files` are the project's spelling and `git show
    --name-only` prints the checkout's, which is why the project matters; a
    caller that does not pass it has it walked back from `git_root_rel`, which
    a climbing relative path (a member project's `..`) cannot be - that caller
    is told so as a gap. A breach names the staged path in both spellings, git's
    and the plan's through `_config.git_to_plan` (`_plan_spelling`), or says it
    lies outside the project, so its reader can hold it against `files`.

    THE EVIDENCE DIRECTORY IS NOT ALLOWED, ITS FILED RETURNS' FOLDER IS. A run's
    record is in the shard, and the commit verb stages only the returns' folder
    of the directory, so a task commit carrying anything else there is a
    breach naming it - with one reading kept for history: a commit that only
    appended ledger rows is the previous release's recorder and commit verb at
    work, and is read as before (`frozen_rows_appended`). `evidence_rel`
    defaults to None so a caller that has not resolved one is told nothing
    about evidence rather than being told there is none.

    THE INDEX IS ITS OWN FINDING. "Do NOT stage the index" is a separate sentence
    in step 4c and a separate failure: a task commit that carries the index is
    what makes two parallel phases conflict on merge, which is the property the
    sharded layout was introduced to buy. Folding it into the generic "a path
    that is not allowed" line would report the expensive mistake in the same
    words as a stray README.

    ONE EXCEPTION, READ OFF GIT: a commit whose index is exactly its parent's
    with this phase's owned part - its tasks' fileIndex rows, the bug links its
    shard completes, its stub's mirrored keys - derived from the shard it
    recorded, and the changed rows of bugs no task holds (`owned_index`, the
    function the writer builds the index with).
    Those halves live one in each file, so that commit is the only one
    recording a manifest that validates, and `commit-task-work.py` carries the
    index for exactly that reason; any other index change in a task commit is
    the breach.
    """
    breaches, gaps = [], []
    tasks = [t for t in (phase.get("tasks") or [])
             if isinstance(t, dict) and t.get("commit")]
    if not tasks:
        return result("commit-scope", COMMIT_SCOPE_BASIS, [], [], 0, applies=False)
    ok, why = _git_available(git_root)
    if not ok:
        return result("commit-scope", COMMIT_SCOPE_BASIS, [], [why], 0)
    project = project if project is not None else _project_of(git_root,
                                                              git_root_rel)
    if project is None:
        return result("commit-scope", COMMIT_SCOPE_BASIS, [], [
            "meta.gitRoot %r climbs out of the project, so the project's "
            "directory cannot be walked back from the checkout and no declared "
            "file can be spelled the way git prints it" % (git_root_rel,)], 0)
    hc = _loader.load_hooks_config(modname="audit__config")

    examined = 0
    for task in tasks:
        tid = str(task.get("id"))
        sha = str(task.get("commit"))
        code, parents = _git(git_root, ["rev-list", "--parents", "-n", "1", sha])
        if code is None or code != 0:
            gaps.append("%s: the recorded commit %s does not resolve in this "
                        "clone, so its file list cannot be read (repair-commits.py "
                        "reports the same SHA)" % (tid, sha[:12]))
            continue
        sha = parents.split()[0] if parents.split() else sha
        parent = parents.split()[1] if len(parents.split()) > 1 else None
        if len(parents.split()) > _MERGE_PARENTS:
            gaps.append("%s: %s is a merge commit, and `git show --name-only` "
                        "prints no files for one - an empty list here would read "
                        "as a commit that staged nothing" % (tid, sha[:12]))
            continue
        code, out = _git(git_root, ["show", "--name-only", "--pretty=format:", sha])
        if code is None or code != 0:
            gaps.append("%s: git would not print the file list of %s"
                        % (tid, sha[:12]))
            continue
        examined += 1
        staged = [ln.strip().replace("\\", "/")
                  for ln in out.splitlines() if ln.strip()]
        allowed = hc.declared_git_rels({"phases": [phase]}, project, git_root,
                                       also=[task.get("id")], only=tid,
                                       changed=staged)
        for path in staged:
            if any(_task_outputs.covers(entry, path) for entry in allowed):
                continue
            if phase_file_rel and path == phase_file_rel:
                continue
            if _record_or_frozen(path, journal_rel, evidence_rel, git_root,
                                 sha, parent):
                gaps.extend("%s: %s" % (tid, g) for g in torn_parent_gaps(
                    git_root, sha, parent, path, evidence_rel))
                continue
            if index_rel and path == index_rel and index_rel != phase_file_rel:
                if _commit_carries_needs(git_root, sha, parent, index_rel,
                                         phase_file_rel, phase.get("id")):
                    continue
                breaches.append(found(
                    "%s: commit %s staged the manifest INDEX (%s), and it is "
                    "not its parent's with only this phase's own part - its "
                    "tasks' fileIndex rows, the bug links it completes, its "
                    "stub - derived from the shard it committed, with the "
                    "rows of bugs no task holds. Beyond that "
                    "part, the index is what parallel phases would then "
                    "conflict on"
                    % (tid, sha[:12], index_rel), "%s %s" % (tid, index_rel), sha))
                continue
            breaches.append(found(
                "%s: commit %s staged %s (%s), which the task declares neither "
                "in its `files` nor through its own honoured `outputs`, is not "
                "this phase's manifest file, is in neither the journal nor the "
                "filed returns' folder, and is no ledger row an earlier release "
                "appended"
                % (tid, sha[:12], path, _plan_spelling(hc, path, git_root,
                                                       project)),
                "%s %s" % (tid, path), sha))
    return result("commit-scope", COMMIT_SCOPE_BASIS, breaches, gaps, examined)


# --- audit-state scope --------------------------------------------------------
# The action an audit-state commit records, spelled ONCE and read from here by the
# writer and by the reader below. The writer is `commit-task-work.py --state`, an
# ENTRY POINT: nothing may import a hyphenated command, so the constant cannot live
# beside the code that appends the row, and this module is the lowest one both
# halves can reach. A second spelling would not fail loudly -- the reader would
# simply find no rows and answer `not-applicable` for ever, which is the calmest
# word in the vocabulary sitting over a check that had stopped looking.
ACTION_STATE_COMMITTED = "audit.state.committed"

AUDIT_STATE_SCOPE_BASIS = (
    "git show --name-only <commit> for every `%s` journal row naming this phase - "
    "the rows are how such a commit is found at all, since nothing in the "
    "manifest points at one - against the phase's manifest file, the manifest "
    "index, the journal directory and the filed returns' folder, rows an "
    "earlier release appended to a ledger file read as before "
    "(`frozen_rows_appended`). The task's `files` "
    "are deliberately NOT on that list: this commit exists to preserve the record "
    "of a run that failed, and the implementation it failed on must stay out of "
    "git" % (ACTION_STATE_COMMITTED,))


# --- the commit a row is inside -----------------------------------------------
# A scoped commit CARRIES the journal row that names it, and a row inside a commit
# cannot hold that commit's SHA: the SHA is a hash over the tree the row is part
# of. So the writer draws a nonce, writes the row keyed by it (`NONCE_KEY`), and
# ends the commit message with `ROW_TRAILER: <nonce>`; a reader goes from the row
# to the commit by searching the history for that line. Spelled here, beside the
# actions, for their reason: `_scoped_commit` writes the trailer and this module
# reads it, and this is the lowest module both halves reach. A message survives an
# amend, a rebase and a cherry-pick where a SHA does not, so the row keeps naming
# the commit it is inside after each; the line is matched with its indent
# stripped. A squash merge keeps the squashed messages, trailer included, so its
# commit CARRIES the row without being the commit the row names: `STATE_HEADER`
# below is how a reader tells the two apart, and an absorbing carrier is a gap,
# never graded. A fixup or a reword that DROPS the line leaves the row naming no
# commit, which a reader reports as a gap rather than a pass.
ROW_TRAILER = "Audit-Row"
NONCE_KEY = "commitNonce"

# THE HEADER EACH CLASS OPENS ITS SUBJECT WITH, which is what tells the commit a
# row names from a commit that merely CARRIES its trailer. A squash merge, or any
# commit that absorbs another, keeps the absorbed message - trailer included - in
# its own body, and its file list is not the scoped commit's. So a carrier is the
# scoped commit only when its subject opens with the class's header and the
# trailer is a line of its LAST paragraph, where `_scoped_commit` writes it; the
# writers spell the same header from their own `COMMIT_TYPE`/`COMMIT_SCOPE`, and
# each writer's suite pins the two equal.
STATE_HEADER = "chore(audit-state): "
INDEX_HEADER = "chore(audit-index): "

# The row a writer appends when the commit its first row announced was NOT made -
# a hook refused it, or git did. The first row cannot be taken back (the trail is
# append-only), so this one withdraws its nonce, and a reader drops every row
# keyed by a withdrawn nonce instead of reporting a commit that does not exist.
ACTION_COMMIT_WITHDRAWN = "audit.commit.withdrawn"

# The row `commit-task-work.py --override-verdict` leaves for a commit made over
# the verdict that would have refused it, keyed by the commit's nonce and naming
# the run it went over; `drive-phase.py` reads it as that run's override.
ACTION_VERDICT_OVERRIDDEN = "audit.task.verdict-overridden"


def _last_paragraph(body):
    """The lines of `body`'s last paragraph, each stripped of its indent."""
    out = []
    for line in (body or "").strip().splitlines():
        if not line.strip():
            out = []
            continue
        out.append(line.strip())
    return out


def trailer_carriers(git_root, nonces):
    """`(found, why)` - `{nonce: [{"sha", "subject", "inLast"}, ...]}` for the
    commits reachable from HEAD whose message carries a `ROW_TRAILER: <nonce>`
    line, newest first; `inLast` says the line is in the LAST paragraph.

    The whole answer `commits_carrying` is a view of, kept so a reader can tell
    the scoped commit from a commit that absorbed its message (`STATE_HEADER`).
    `found is None` means git would not search, and `why` says so.
    """
    wanted = set(str(n) for n in (nonces or ()) if n)
    if not wanted:
        return {}, ""
    prefix = "%s: " % (ROW_TRAILER,)
    code, out = _git(git_root, ["log", "--format=%H%x00%B%x1e",
                                "--fixed-strings", "--grep=" + prefix, "HEAD"])
    if code is None or code != 0:
        return None, ("git would not search this history for `%s` trailers, so "
                      "the commits the journal's rows are inside cannot be found"
                      % (ROW_TRAILER,))
    found = {}
    for record in out.split("\x1e"):
        sha, _sep, body = record.lstrip("\n").partition("\x00")
        if not sha:
            continue
        last = set(_last_paragraph(body))
        subject = (body.strip().splitlines() or [""])[0]
        for line in body.splitlines():
            line = line.strip()
            value = line[len(prefix):].strip() if line.startswith(prefix) else ""
            if value not in wanted:
                continue
            if any(c["sha"] == sha for c in found.get(value, [])):
                continue
            found.setdefault(value, []).append(
                {"sha": sha, "subject": subject, "inLast": line in last})
    return found, ""


def commits_carrying(git_root, nonces):
    """`(found, why)` - `{nonce: [sha, ...]}` for the commits reachable from HEAD
    whose message carries a `ROW_TRAILER: <nonce>` line, newest first.

    `found is None` means git would not search and `why` says so. A nonce absent
    from `found` is carried by no commit in this history, which is an answer: the
    commit was never made, or it lives on a history this checkout does not hold.
    More than one SHA for a nonce is a commit that was cherry-picked alongside
    itself; each of them carries the row, so each is returned.

    ONE `git log` FOR EVERY NONCE, narrowed by `--grep` to the commits that carry
    the trailer at all, rather than one search per row. Every carrier, the scoped
    commit or not; `trailer_carriers` says which is which.
    """
    found, why = trailer_carriers(git_root, nonces)
    if found is None:
        return None, why
    return dict((n, [c["sha"] for c in carried])
                for n, carried in found.items()), ""


def withdrawn_nonces(rows):
    """The nonces an `ACTION_COMMIT_WITHDRAWN` row withdrew, as a set."""
    out = set()
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        if str(row.get("action") or "") != ACTION_COMMIT_WITHDRAWN:
            continue
        details = row.get("details")
        nonce = details.get(NONCE_KEY) if isinstance(details, dict) else None
        if nonce:
            out.add(str(nonce))
    return out


def recorded_commits(project, phase_id, action, noun, config=None,
                     git_root=None, header=None):
    """`(shas, unnamed, why, unresolved, absorbed)` - the commits of one class
    this phase's trail records.

    `shas is None` means nobody could look and `why` says so; that is a different
    answer from an empty list, which means this phase has never made a commit of
    this class. `unnamed` counts rows that claim one and do not carry its SHA - a
    claim whose basis is missing, which is reported rather than dropped.

    A ROW NAMES ITS COMMIT ONE OF TWO WAYS. A row written after its commit
    carries `commit`, the SHA; a row written inside its commit carries
    `NONCE_KEY`, and the SHA is whichever commit reachable from HEAD carries the
    matching `ROW_TRAILER` line (`commits_carrying`, against `git_root`). A
    nonce no commit carries is in `unresolved` - a claim this history cannot
    support, reported rather than dropped - unless a row withdrew it, in which
    case the commit was never made and there is nothing to grade.

    A CARRIER IS NOT ALWAYS THE COMMIT. With `header` given, a commit carrying
    the trailer is returned in `shas` only when its subject opens with `header`
    and the trailer is in its last paragraph; any other carrier - a squash, a
    commit that absorbed the scoped one - is in `absorbed`, graded by nobody and
    reported as a gap, because its file list need not be the scoped commit's
    and grading it would be a breach nothing made. Each entry is
    `{"nonce", "sha", "failed", "graded"}`: which of the two tests the carrier
    failed (`"header"`, `"last"`), and the scoped commits that DID resolve for
    that row, so the gap can say what was observed rather than a cause.

    FOUND THROUGH THE JOURNAL AND NOWHERE ELSE, because there is nowhere else:
    neither an audit-state commit nor a manifest-index commit is a `task.commit`,
    and the manifest names neither. That is exactly why the journal being OFF has
    to read as no-basis below rather than as nothing to check.

    ONE WALK FOR BOTH CLASSES, parameterised by the action and by the `noun` its
    two sentences name (article included, because "an audit-state commit" and "a
    manifest-index commit" do not share one). The readers differ in the action
    they look for and in nothing else, and a second copy of this loop would be a
    second answer to "was the journal readable" - the question whose wrong answer
    prints `not-applicable` over a check that had stopped looking.
    """
    config = _journal_io.load_config(project) if config is None else config
    if not _journal_io.enabled(config):
        return None, 0, ("the journal is disabled here, so %s leaves no row "
                         "naming it and none can be found - this is not evidence "
                         "that none was made" % (noun,)), [], []
    try:
        rows = _journal_io.read_all(project, config=config)
    except Exception as exc:                                   # defensive
        return None, 0, ("the journal could not be read (%s), so %s could not be "
                         "found" % (exc, noun)), [], []
    shas, unnamed, pending = [], 0, []
    withdrawn = withdrawn_nonces(rows)
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("action") or "") != action:
            continue
        details = row.get("details")
        details = details if isinstance(details, dict) else {}
        if str(details.get("phaseId") or "") != str(phase_id):
            continue
        sha = str(details.get("commit") or "")
        nonce = str(details.get(NONCE_KEY) or "")
        if sha:
            if sha not in shas:
                shas.append(sha)
        elif nonce:
            if nonce not in withdrawn and nonce not in pending:
                pending.append(nonce)
        else:
            unnamed += 1
    if not pending:
        return shas, unnamed, "", [], []
    found, why = trailer_carriers(git_root or project, pending)
    if found is None:
        return None, 0, why, [], []
    absorbed = []
    for nonce in pending:
        graded, others = [], []
        for carrier in found.get(nonce, []):
            failed = [] if header is None else (
                ([] if carrier["subject"].startswith(header) else ["header"])
                + ([] if carrier["inLast"] else ["last"]))
            if failed:
                others.append({"nonce": nonce, "sha": carrier["sha"],
                               "failed": failed})
                continue
            graded.append(carrier["sha"])
            if carrier["sha"] not in shas:
                shas.append(carrier["sha"])
        for other in others:
            other["graded"] = list(graded)
            absorbed.append(other)
    return (shas, unnamed, "", [n for n in pending if not found.get(n)],
            absorbed)


def unresolved_gap(unresolved, noun):
    """The gap sentence for nonces no commit in this history carries, or ""."""
    if not unresolved:
        return ""
    return ("%d journal row(s) key %s by `%s: <nonce>` and no commit reachable "
            "from HEAD carries that trailer (%s) - the commit was never made and "
            "its row never withdrawn, or it is on a history this checkout does "
            "not hold, a shallow clone included"
            % (len(unresolved), noun, ROW_TRAILER, ", ".join(unresolved)))


def absorbed_gaps(absorbed, noun, header):
    """One gap per commit that carries a row's trailer and was not graded as
    the commit the row names, saying which test it failed and what that leaves.

    OBSERVED, NOT DIAGNOSED - and the reading follows the test that failed.
    A subject without `header` is a commit that absorbed the scoped one, a
    squash merge most often; with nothing else graded for the row, the named
    commit is then not in this history as a commit of its own. A subject WITH
    the header whose trailer is not in its last paragraph is, when the row's
    scoped commit was graded, a copy of it (a cherry-pick or a rebase) that
    gained a paragraph after its trailer block; when none was, it may be the
    scoped commit itself with such a paragraph (a hook or an amend) or a squash
    that kept the class subject, and no absence is claimed for it. A graded
    carrier of the row is always named."""
    out = []
    for entry in absorbed:
        failed = entry.get("failed") or []
        sha = entry["sha"][:12]
        tests = []
        if "header" in failed:
            tests.append("its subject does not open with `%s`" % (header,))
        if "last" in failed:
            tests.append("the trailer is not in its last paragraph")
        graded = entry.get("graded") or []
        if "header" in failed:
            cause = ("most often a commit that absorbed the scoped one - a "
                     "squash merge")
        elif graded:
            cause = ("its subject is the class header and the row's scoped "
                     "commit was graded, so this is a copy of the scoped "
                     "commit - a cherry-pick or a rebase - that gained a "
                     "paragraph after its trailer block")
        else:
            cause = ("its subject is the class header, so this may be the "
                     "scoped commit itself with a paragraph added after its "
                     "trailer block (a hook or an amend), or a squash that "
                     "kept its subject")
        if graded:
            tail = ("The row resolved to %s, graded as %s; %s's files were not "
                    "graded" % (", ".join(g[:12] for g in graded), noun, sha))
        elif "header" in failed:
            tail = ("No carrier of it passed both tests, so the commit the row "
                    "names is not in this history as a commit of its own, and "
                    "%s's files are not graded as that commit's" % (sha,))
        else:
            tail = ("It was not graded, and no other carrier of the row was")
        out.append("commit %s carries the `%s` trailer of the row keyed %s but "
                   "was not graded as %s: %s - %s. %s"
                   % (sha, ROW_TRAILER, entry["nonce"], noun,
                      " and ".join(tests), cause, tail))
    return out


STATE_NOUN = "an audit-state commit"
INDEX_NOUN = "a manifest-index commit"


def audit_state_commits(project, phase_id, config=None, git_root=None):
    """`(shas, unnamed, why, unresolved, absorbed)` - the audit-state commits
    this phase's trail records; `recorded_commits` gives each entry's shape.

    A name of its own rather than the generic call at each site: the action and
    the noun that belong to this class are decided ONCE here, so a caller cannot
    pair the audit-state action with the index commit's sentences.
    """
    return recorded_commits(project, phase_id, ACTION_STATE_COMMITTED,
                            STATE_NOUN, config=config, git_root=git_root,
                            header=STATE_HEADER)


def audit_state_scope(phase, git_root, project, phase_file_rel, index_rel,
                      journal_rel, evidence_rel=None, config=None):
    """An audit-state commit carried the record, and none of the work.

    THE ALLOW-LIST IS `commit_scope`'s MINUS ONE ENTRY, and that entry is the
    point. A task commit may stage the task's `files`; this one may not, because
    it is made on the path where the gate went red - so a file the task owns
    appearing here is implementation reaching git on a run that was never signed
    off, which is the failure the whole verb exists to make impossible.

    THE INDEX IS ON THE LIST. The state commit is the one that lands the plan's
    structural edits - the rows and stubs `/audit:task add` and `/audit:phase
    add` write into the shared index - together with the shard they name,
    because either half committed alone records a plan that does not validate.
    Whether the pair it recorded validates is `manifest-revalidated`'s
    question, asked of every commit; this check asks only that no work rode
    along.
    """
    breaches, gaps = [], []
    shas, unnamed, why, unresolved, absorbed = audit_state_commits(
        project, (phase or {}).get("id"), config=config, git_root=git_root)
    if shas is None:
        return result("audit-state-scope", AUDIT_STATE_SCOPE_BASIS, [], [why], 0)
    if not shas and not unnamed and not unresolved and not absorbed:
        return result("audit-state-scope", AUDIT_STATE_SCOPE_BASIS, [], [], 0,
                      applies=False)
    if unnamed:
        gaps.append("%d journal row(s) record an audit-state commit for this "
                    "phase without naming it, so those commits cannot be read"
                    % (unnamed,))
    if unresolved:
        gaps.append(unresolved_gap(unresolved, STATE_NOUN))
    gaps.extend(absorbed_gaps(absorbed, STATE_NOUN, STATE_HEADER))
    ok, git_why = _git_available(git_root)
    if not ok:
        return result("audit-state-scope", AUDIT_STATE_SCOPE_BASIS, [],
                      gaps + [git_why], 0)

    examined = 0
    for sha in shas:
        code, parents = _git(git_root, ["rev-list", "--parents", "-n", "1", sha])
        if code is None or code != 0:
            gaps.append("the recorded audit-state commit %s does not resolve in "
                        "this clone, so its file list cannot be read"
                        % (sha[:12],))
            continue
        sha = parents.split()[0] if parents.split() else sha
        parent = parents.split()[1] if len(parents.split()) > 1 else None
        if len(parents.split()) > _MERGE_PARENTS:
            gaps.append("%s is a merge commit, and `git show --name-only` prints "
                        "no files for one - an empty list here would read as a "
                        "commit that staged nothing" % (sha[:12],))
            continue
        code, out = _git(git_root, ["show", "--name-only", "--pretty=format:", sha])
        if code is None or code != 0:
            gaps.append("git would not print the file list of the audit-state "
                        "commit %s" % (sha[:12],))
            continue
        examined += 1
        staged = [ln.strip().replace("\\", "/")
                  for ln in out.splitlines() if ln.strip()]
        for path in staged:
            if phase_file_rel and path == phase_file_rel:
                continue
            if _record_or_frozen(path, journal_rel, evidence_rel, git_root,
                                 sha, parent):
                gaps.extend(torn_parent_gaps(git_root, sha, parent, path,
                                             evidence_rel))
                continue
            if index_rel and path == index_rel:
                continue
            breaches.append(found(
                "audit-state commit %s staged %s, which is neither this phase's "
                "manifest file, the manifest index, anything in the journal or "
                "the filed returns' folder, nor a ledger row an earlier release "
                "appended. An audit-state commit carries the "
                "RECORD of a run and "
                "never the work it ran on, so this is implementation reaching git "
                "on a run that was never signed off" % (sha[:12], path),
                path, sha))
    return result("audit-state-scope", AUDIT_STATE_SCOPE_BASIS, breaches, gaps,
                  examined)


# --- manifest-index scope -----------------------------------------------------
# The action a manifest-index commit records. NO WRITER MAKES THIS CLASS ANY
# MORE: the index now rides with the shard it names, in a task commit
# (`owned_index`) or a state commit (`commit-task-work.py --state`), whose
# subject opens with `STATE_HEADER`. The reader below stays because history
# holds commits of this class and their rows, and a phase whose trail names one
# is still graded by it; the action and `INDEX_HEADER` are the spellings those
# commits were written with, so they cannot change.
ACTION_INDEX_COMMITTED = "audit.index.committed"

INDEX_SCOPE_BASIS = (
    "git show --name-only <commit> for every `%s` journal row naming this phase - "
    "the rows are how such a commit is found at all, since nothing in the "
    "manifest points at one - against the manifest INDEX and the journal "
    "directory, which holds the row naming the commit, and nothing else at all. "
    "The phase's own manifest file is deliberately NOT on that list: a commit "
    "carrying the shared index AND a phase's file is exactly the shape two "
    "parallel phases conflict on, and carrying them in separate commits is the "
    "whole reason this class exists" % (ACTION_INDEX_COMMITTED,))


def index_commits(project, phase_id, config=None, git_root=None):
    """`(shas, unnamed, why, unresolved, absorbed)` - the manifest-index commits
    this phase's trail records; `recorded_commits` gives each entry's shape.

    A name of its own beside `audit_state_commits`, for that function's reason:
    the action and the noun belonging to this class are decided once, here, so no
    caller can pair one class's action with the other's sentences.
    """
    return recorded_commits(project, phase_id, ACTION_INDEX_COMMITTED,
                            INDEX_NOUN, config=config, git_root=git_root,
                            header=INDEX_HEADER)


def index_scope(phase, git_root, project, index_rel, phase_file_rel,
                journal_rel=None, config=None):
    """A manifest-index commit carried the index and the trail, and nothing else.

    THE ALLOW-LIST IS THE INDEX AND THE ONE JOURNAL FILE HOLDING THE ROW THAT
    NAMES THE COMMIT, AND NOTHING ELSE, and that is the point rather than an
    austerity. `/audit:task add --files` and `/audit:phase add` write `fileIndex`
    and a phase stub into the shared index, and step 4c forbids a task commit from
    staging it -- so until this class existed nothing committed the index at all
    and the debt just accumulated. What makes the repair safe is the narrowness:
    a commit carrying ONLY the shared file can be landed, cherry-picked or
    re-derived on its own, while a commit carrying the index AND a phase's work
    cannot be separated from the work when two branches meet on that file.

    THE JOURNAL IS ALLOWED because the row naming the commit is inside it; this
    reader cannot tell which journal file that row is in, so it allows the
    directory, and the writer stages only the one file. A journal file is named for one writer and one
    worktree, so it is not a file two phases meet on, and the separability above
    is untouched by it.

    THE PHASE'S OWN MANIFEST FILE THEREFORE KEEPS ITS OWN SENTENCE, the mirror of
    the one `commit_scope` and `audit_state_scope` write about the index. There
    the index is the named intruder; here it is the only thing allowed and the
    shard is the intruder, and reporting that pair in the same words as a stray
    README would price the expensive mistake as the cheap one.

    IN THE SINGLE-FILE LAYOUT `manifest_files` returns the identity pair, so the
    index IS the phase's file and the sentence above has no subject. The writer
    this class had refused to make it there at all, so the rows this reads should
    not exist; the guard is kept anyway, because a check that would convict a
    hand-made commit of staging the only manifest there is would be reporting the
    layout rather than a breach.
    """
    breaches, gaps = [], []
    shas, unnamed, why, unresolved, absorbed = index_commits(
        project, (phase or {}).get("id"), config=config, git_root=git_root)
    if shas is None:
        return result("index-scope", INDEX_SCOPE_BASIS, [], [why], 0)
    if not shas and not unnamed and not unresolved and not absorbed:
        return result("index-scope", INDEX_SCOPE_BASIS, [], [], 0, applies=False)
    if unnamed:
        gaps.append("%d journal row(s) record a manifest-index commit for this "
                    "phase without naming it, so those commits cannot be read"
                    % (unnamed,))
    if unresolved:
        gaps.append(unresolved_gap(unresolved, INDEX_NOUN))
    gaps.extend(absorbed_gaps(absorbed, INDEX_NOUN, INDEX_HEADER))
    if not index_rel:
        # Nothing to compare against. A commit whose every path was called a
        # breach would be this module reporting a manifest that lives outside the
        # repository, which is a different finding and one `stage_targets` already
        # degrades past on the writing side.
        return result("index-scope", INDEX_SCOPE_BASIS, [],
                      gaps + ["the manifest index is not inside the git root, so "
                              "what such a commit staged cannot be compared "
                              "against it"], 0)
    ok, git_why = _git_available(git_root)
    if not ok:
        return result("index-scope", INDEX_SCOPE_BASIS, [], gaps + [git_why], 0)

    examined = 0
    for sha in shas:
        code, parents = _git(git_root, ["rev-list", "--parents", "-n", "1", sha])
        if code is None or code != 0:
            gaps.append("the recorded manifest-index commit %s does not resolve "
                        "in this clone, so its file list cannot be read"
                        % (sha[:12],))
            continue
        sha = parents.split()[0] if parents.split() else sha
        if len(parents.split()) > _MERGE_PARENTS:
            gaps.append("%s is a merge commit, and `git show --name-only` prints "
                        "no files for one - an empty list here would read as a "
                        "commit that staged nothing" % (sha[:12],))
            continue
        code, out = _git(git_root, ["show", "--name-only", "--pretty=format:", sha])
        if code is None or code != 0:
            gaps.append("git would not print the file list of the manifest-index "
                        "commit %s" % (sha[:12],))
            continue
        examined += 1
        staged = [ln.strip().replace("\\", "/")
                  for ln in out.splitlines() if ln.strip()]
        for path in staged:
            if path == index_rel or _under(path, journal_rel):
                continue
            if (phase_file_rel and path == phase_file_rel
                    and phase_file_rel != index_rel):
                breaches.append(found(
                    "manifest-index commit %s staged this phase's manifest file "
                    "(%s) as well as the index (%s). The two in one commit is the "
                    "shape that makes parallel phases conflict on merge, and "
                    "keeping them apart is the only thing this commit class buys"
                    % (sha[:12], phase_file_rel, index_rel), phase_file_rel, sha))
                continue
            breaches.append(found(
                "manifest-index commit %s staged %s, and this class carries the "
                "manifest index (%s) and the journal file holding the row that "
                "names the commit, and nothing else. A commit that carries only "
                "the shared file and its row can be landed or re-derived on its "
                "own; one that also carries work cannot be separated from it"
                % (sha[:12], path, index_rel), path, sha))
    return result("index-scope", INDEX_SCOPE_BASIS, breaches, gaps, examined)


# --- evidence committed -------------------------------------------------------
EVIDENCE_COMMITTED_BASIS = (
    "every `testEvidence.runId` in the phase's COMMITTED state at HEAD, against "
    "the run record its own holder carries there (`lastRun`) and the `runId`s "
    "in the evidence rows HEAD holds - the plan and the record as a clone would "
    "receive them, not as this working tree happens to have them")


def _committed_run_ids(git_root, evidence_rel):
    """`(runIds, gaps)` - every `runId` the committed evidence rows carry.

    READ FROM HEAD AND NOT FROM DISK. The whole question is what a CLONE would
    find, and a row sitting unstaged in this working tree is exactly the case
    that looks fine here and reaches nobody.
    """
    ids, gaps = set(), []
    code, listing = _git(git_root, ["ls-tree", "-r", "--name-only", "HEAD",
                                    evidence_rel])
    if code is None or code != 0:
        return ids, ["git would not list the committed evidence directory, so "
                     "which rows HEAD holds is unknown"]
    for name in [ln.strip() for ln in listing.splitlines() if ln.strip()]:
        if not name.endswith(".jsonl"):
            continue
        code, blob = _git(git_root, ["show", "HEAD:" + name])
        if code is None or code != 0:
            gaps.append("git would not read the committed %s, so its rows could "
                        "not be counted" % (name,))
            continue
        for line in blob.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except Exception:
                # A torn line is a gap and not a breach: it says a row could not
                # be read, never that a pointer is unsupported.
                gaps.append("a row in the committed %s is not readable JSON, so "
                            "it could not be matched against any pointer" % (name,))
                continue
            if isinstance(row, dict) and row.get("runId"):
                ids.add(str(row["runId"]))
    return ids, gaps


def _committed_pointers(git_root, phase_file_rel):
    """`(pointers, gaps)` - `(subject, runId, recordRunId)` for every pointer
    HEAD's plan carries, `recordRunId` the run its holder's own committed
    record names (`_evidence_io.readable_record`), None when it holds none
    its reader would read.

    The PHASE's own pointer is collected beside its tasks': a sign-off gate's run
    is the one a reader most wants to follow, and walking only tasks would clear
    a phase pointing at nothing.

    Parsed through the plan's door (`_manifest_io.parse_json_text`): a committed
    file writing a key twice gives a gap and no pointer.
    """
    if not phase_file_rel:
        return [], ["this phase's manifest file is outside the git root, so its "
                    "committed state cannot be read"]
    code, blob = _git(git_root, ["show", "HEAD:" + phase_file_rel])
    if code is None or code != 0:
        return [], ["git would not read the committed %s, so the pointers it "
                    "carries are unknown" % (phase_file_rel,)]
    try:
        body, twice = _mio.parse_json_text(blob)
    except Exception as exc:
        return [], ["the committed %s is not readable JSON (%s)"
                    % (phase_file_rel, exc)]
    if twice:
        return [], [str(_mio.DuplicateKeyError(
            "the committed %s" % (phase_file_rel,), twice))]
    phases = [body] if body.get("id") else [
        p for p in (body.get("phases") or []) if isinstance(p, dict)]
    out = []
    for phase in phases:
        if not isinstance(phase, dict):
            continue
        for holder, subject in [(phase, "phase %s" % (phase.get("id"),))] + [
                (t, "task %s" % (t.get("id"),))
                for t in (phase.get("tasks") or []) if isinstance(t, dict)]:
            pointer = holder.get("testEvidence")
            # Through the one door a record is read by, so a record its reader
            # would refuse backs no pointer here either.
            record = _evidence_io.readable_record(
                holder, None if holder is phase else holder)
            own = (str(record["runId"]) if isinstance(record, dict)
                   and record.get("runId") else None)
            if isinstance(pointer, dict) and pointer.get("runId"):
                out.append((subject, str(pointer["runId"]), own))
    return out, []


def evidence_committed(git_root, phase_file_rel, evidence_rel):
    """A committed pointer names a run the repository actually holds.

    THE OTHER HALF OF `audit-state-scope`. That one grades what a commit STAGED;
    this grades what the committed plan POINTS AT. A `testEvidence` block points
    at its holder's own record in the plan, or - written by an earlier release -
    at a row in the ledger. So a pointer is backed when the committed holder's
    record names its run, or when a committed row does; a pointer naming neither
    is a plan referring to evidence that did not travel with it - and the
    working tree is exactly where that looks fine.

    THE CLAIM IS NARROWER THAN THE INVARIANT, AND THE DIFFERENCE IS STATED. It
    asks about HEAD and not about every state this phase ever committed: a pointer
    that was briefly unsupported and has since been repaired is not a fault a
    reader can act on, and reporting it forever would make the check noise. What
    a clone receives today is the thing worth grading.

    NOT-APPLICABLE, NEVER A BREACH, when the evidence directory sits outside the
    git root: it cannot be committed at all there, so the plan is not at fault for
    naming rows git was never going to hold. Step 4c degrades for that layout and
    so does this.
    """
    if not evidence_rel:
        return result("evidence-committed", EVIDENCE_COMMITTED_BASIS, [], [], 0,
                      applies=False)
    ok, why = _git_available(git_root)
    if not ok:
        return result("evidence-committed", EVIDENCE_COMMITTED_BASIS, [], [why], 0)
    pointers, gaps = _committed_pointers(git_root, phase_file_rel)
    if not pointers:
        # NOT-APPLICABLE rather than no-basis: there was nothing to resolve, and
        # `no-basis` is the word for a check that WANTED to look and could not.
        # Where a gap stopped the reading, it applies and the gap is what says so.
        return result("evidence-committed", EVIDENCE_COMMITTED_BASIS, [], gaps, 0,
                      applies=bool(gaps))
    known, more_gaps = _committed_run_ids(git_root, evidence_rel)
    gaps = gaps + more_gaps
    breaches = []
    for subject, run_id, own in pointers:
        if run_id != own and run_id not in known:
            breaches.append(found(
                "%s points at run %s, and neither its own committed record nor "
                "any evidence row HEAD holds carries that id - the plan as "
                "cloned refers to a run the repository does not have"
                % (subject, run_id),
                "%s run %s" % (subject, run_id)))
    return result("evidence-committed", EVIDENCE_COMMITTED_BASIS, breaches, gaps,
                  len(pointers))


# --- branch history -----------------------------------------------------------
# THE TWO LIMITS BELONG IN THE BASIS, NOT IN THE GAPS, and the difference is not
# cosmetic. A gap that is appended on every run makes `clean` unreachable, and a
# verdict nothing can ever reach carries no information - within a week a reader
# learns that this check always says `partial` and stops reading it. These two are
# properties of the METHOD (true of every phase, healthy or not); a gap is meant to
# name evidence THIS phase has lost.
BRANCH_HISTORY_BASIS = ("the remote-tracking refs for the phase branch, that "
                        "branch's own reflog compared pairwise for ancestry, and "
                        "`git reflog show refs/stash`. Reads THIS clone only, so a "
                        "push made from another clone leaves nothing here; and a "
                        "stash DROPPED rather than popped leaves no reflog entry, "
                        "so a clean refs/stash is evidence and not proof")

# What a local `git push` writes into the remote-tracking ref's reflog. A `fetch`
# writes "fetch <remote>" instead, which is why the two can be told apart at all.
_PUSH_MESSAGE = "update by push"

# Reflog ACTIONS that name a rewrite by verb. The non-fast-forward test below
# catches the ones that MOVED the tip; these catch the ones that were run and
# happened to land somewhere reachable, which the ancestry test cannot see.
_REWRITE_COMMANDS = ("rebase", "reset", "filter-branch")
_REWRITE_BRANCH_MESSAGE = "branch: Reset to"
_PHASE_MARKER = re.compile(r"\s*\([a-z-]+\)$")


# git reads the value after `--rebase=` as a boolean-or-mode: these spellings
# (any case) and the empty string mean "do not rebase"; every other value
# (true, yes, on, 1, merges, interactive, i, m) means rebase.
_REBASE_OFF = ("false", "no", "off", "0", "")
# Short options of `git pull` that take an argument: in a cluster such as
# `-qr`, a letter after one of these is that option's value, not a flag. `S`
# (--gpg-sign) takes its key id attached, so `-Sr` signs with key "r".
_PULL_ARG_SHORTS = "sXojS"


def _pull_rebases(tokens):
    """True when a `pull` command line asks for a rebase.

    `--rebase` and `--rebase=<value>` (a value in _REBASE_OFF is not a rebase)
    are read as git reads them; a single-dash token of letters is a short-flag
    cluster that requests a rebase when `r` appears before any letter of
    _PULL_ARG_SHORTS (the options that swallow the rest of the token). The scan
    runs left to right over letters and digits: the digit flags `-4`/`-6` take
    no argument and may cluster (`-4r` rebases), while `-Sr` does not."""
    for t in tokens:
        if t == "--rebase":
            return True
        if t.startswith("--rebase="):
            if t[len("--rebase="):].lower() not in _REBASE_OFF:
                return True
        elif t.startswith("-") and not t.startswith("--") and t[1:].isalnum():
            for letter in t[1:]:
                if letter == "r":
                    return True
                if letter in _PULL_ARG_SHORTS:
                    break
    return False


def _rewrite_action(message):
    """True when the reflog message's ACTION is a rewrite command.

    The action - the text before the first ': ' - is git's GIT_REFLOG_ACTION:
    a command line, optionally ending in a phase marker such as `(finish)`.
    It is parsed as tokens, never searched: the marker is dropped, the first
    token is the COMMAND, and the rest is arguments. It is a rewrite when the
    command is rebase, reset or filter-branch, or is `pull` carrying `--rebase`,
    `--rebase=<mode>` (not an off spelling) or a short cluster with `r`; the message `branch: Reset to`
    is the one rewrite whose command is not a verb. Branch names, remotes and
    commit subjects are caller text that the action can contain
    (`merge fix/reset-flow`, `pull origin rebase-docs`), so matching any word
    of the line - tried as substring, prefix and word search - read them as
    git's own doing; only the command position and the flag tokens are git's."""
    if message.startswith(_REWRITE_BRANCH_MESSAGE):
        return True
    action = _PHASE_MARKER.sub("", message.split(": ", 1)[0])
    tokens = action.split()
    if not tokens:
        return False
    if tokens[0] in _REWRITE_COMMANDS:
        return True
    return tokens[0] == "pull" and _pull_rebases(tokens[1:])


def _reflog(git_root, ref, fmt):
    """(entries, reason). `entries` is a list of lines; `reason` says why not."""
    code, out = _git(git_root, ["reflog", "show", "--format=" + fmt, ref])
    if code is None:
        return [], "git could not be asked for the reflog of %s" % (ref,)
    if code != 0:
        return [], ("git has no reflog for %s - the ref was deleted (sign-off "
                    "step 4e does exactly that), or core.logAllRefUpdates is off"
                    % (ref,))
    return [ln for ln in out.splitlines() if ln.strip()], ""


def branch_history(phase, git_root):
    """No push, no forced update, no stash on this phase's branch.

    THE FORCED-UPDATE TEST IS ANCESTRY, NOT VOCABULARY. Matching reflog messages
    finds `reset:` and `rebase` and misses everything spelled some other way; the
    question underneath all of them is whether the tip ever moved to a commit the
    previous tip is not an ancestor of. That is one `merge-base --is-ancestor` per
    consecutive pair and it is exact, so the word list is kept only for the
    rewrites that landed somewhere still reachable - where ancestry says nothing.
    """
    breaches, gaps = [], []
    branch = (phase or {}).get("branch")
    if not branch:
        return result("branch-history", BRANCH_HISTORY_BASIS, [], [], 0,
                      applies=False)
    ok, why = _git_available(git_root)
    if not ok:
        return result("branch-history", BRANCH_HISTORY_BASIS, [], [why], 0)

    examined = 0
    branch = str(branch)

    # -- push ------------------------------------------------------------------
    code, refs = _git(git_root, ["for-each-ref", "--format=%(refname)",
                                 "refs/remotes"])
    if code is None or code != 0:
        gaps.append("git would not list refs/remotes, so whether this branch "
                    "reached a remote is unknown")
    else:
        examined += 1
        tracking = [r.strip() for r in refs.splitlines()
                    if r.strip().endswith("/" + branch)]
        for ref in tracking:
            entries, _why = _reflog(git_root, ref, "%gs")
            pushed = [e for e in entries if e.startswith(_PUSH_MESSAGE)]
            breaches.append(found(
                "the phase branch exists as %s%s. `push` is forbidden in any form "
                "and the branch is local-only by design"
                % (ref, " and its reflog records a push" if pushed else ""),
                "remote %s" % (ref,), local=True))

    # -- forced update ---------------------------------------------------------
    entries, why = _reflog(git_root, branch, "%H %gs")
    if why:
        gaps.append(why)
    else:
        examined += 1
        rows = []
        for line in entries:
            parts = line.split(None, 1)
            rows.append((parts[0], parts[1] if len(parts) > 1 else ""))
        for i in range(len(rows) - 1):
            newer, message = rows[i]
            older = rows[i + 1][0]
            code, _out = _git(git_root, ["merge-base", "--is-ancestor",
                                         older, newer])
            if code == 1:
                breaches.append(found(
                    "the branch tip moved from %s to %s without the first being "
                    "an ancestor of the second (%r) - a forced update rewrote "
                    "history the manifest's SHAs point into"
                    % (older[:12], newer[:12], message),
                    "forced update from %s" % (older,), newer, local=True))
        for row_sha, message in rows:
            if _rewrite_action(message):
                breaches.append(found(
                    "the branch reflog records %r, a history rewrite the "
                    "orchestrator may not run without explicit human "
                    "confirmation" % (message,),
                    "reflog %s" % (message,), row_sha, local=True))

    # -- stash -----------------------------------------------------------------
    # NO `refs/stash` IS AN ANSWER, NOT A GAP - it is the normal state of a
    # repository nobody stashed in, so `_reflog`'s refusal counts as examined
    # exactly like a ref that was read. What it is NOT is proof: a stash dropped
    # rather than popped takes its entry with it, and the basis says so.
    entries, _why = _reflog(git_root, "refs/stash", "%gs")
    examined += 1
    # Case-insensitive: `git stash push -m x` writes "On <branch>: x" while a bare
    # `git stash` writes "WIP on <branch>: ...". Matching one spelling would pass
    # every repository that used the other.
    needle = ("on %s:" % branch).lower()
    for message in entries:
        if needle in message.lower():
            breaches.append(found(
                "the stash reflog records %r - the executor must never run `git "
                "stash` in a shared working tree" % (message,),
                "stash %s" % (message,), local=True))
    return result("branch-history", BRANCH_HISTORY_BASIS, breaches, gaps, examined)


# --- manifest revalidated -----------------------------------------------------
MANIFEST_VALID_BASIS = ("the manifest as it stood at each commit this phase "
                        "recorded, re-read with `git show` and run back through "
                        "the same validator `/audit:status` uses - plus the "
                        "journal rows whose stateHash names bytes git no longer "
                        "holds")


def _materialize(git_root, sha, index_rel, tmpdir):
    """Write the whole manifest as of `sha` into `tmpdir`. Returns its path, or None.

    The INDEX ALONE IS NOT THE MANIFEST under the sharded layout, and validating
    it alone would report every phase as an empty stub - so each shard the index
    names is fetched at the same commit and written beside it. `load_manifest`
    then assembles the two exactly as it does on disk, which is what keeps this
    from being a second opinion about what a manifest is.
    """
    code, text = _git(git_root, ["show", "%s:%s" % (sha, index_rel)])
    if code is None or code != 0:
        return None
    try:
        index = json.loads(text)
    except ValueError:
        return None
    out_path = os.path.join(tmpdir, index_rel.replace("/", os.sep))
    parent = os.path.dirname(out_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    if not _mio.is_sharded(index):
        return out_path
    base = os.path.dirname(index_rel)
    for stub in (index.get("phases") or []):
        if not (isinstance(stub, dict) and stub.get("shard")):
            continue
        rel = "/".join(p for p in (base, str(stub["shard"])) if p)
        code, body = _git(git_root, ["show", "%s:%s" % (sha, rel)])
        if code is None or code != 0:
            return None
        shard_path = os.path.join(tmpdir, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(shard_path), exist_ok=True)
        with open(shard_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(body)
    return out_path


def _recorded_states(project, phase_file_abs):
    """The stateHash of every journal row that recorded a write to this file.

    Rows, not writes: the journal is the only record that a write happened at
    all, and its `stateHash` is the only handle on the bytes that write left
    behind. A row whose hash matches nothing git still holds is the coverage gap
    this function exists to make countable.
    """
    try:
        rel = _output.posix_rel(phase_file_abs, project)
    except Exception:
        return []
    try:
        rows = _journal_io.read_all(project)
    except Exception:
        return []
    return [r.get("stateHash") for r in rows
            if isinstance(r, dict) and str(r.get("target") or "") == rel
            and r.get("stateHash")]


# `task <id>: file '<path>' missing from fileIndex (...)` - the crossref's own
# spelling, read back for the task id it names.
_PAIRING_TASK = re.compile(r"^task (\S+): file ")


def own_pairing_findings(findings, phase):
    """The pairing findings that name one of THIS phase's tasks.

    The live re-check validates the whole manifest, and another phase that is
    mid-flight has unpaired rows by construction (step 4c). Those are that
    phase's to settle; reported here they would be a breach charged to a phase
    that did nothing.
    """
    own = set(str(t.get("id")) for t in ((phase or {}).get("tasks") or [])
              if isinstance(t, dict))
    out = []
    for line in findings:
        if _crossrefs.FILEINDEX_PAIRING not in line:
            continue
        match = _PAIRING_TASK.match(line)
        if match and match.group(1) in own:
            out.append(line)
    return out


_VALIDATOR_CRASH = "internal validator error: %s"


def _validator_subject(line):
    """A validator finding's key: its locus and ids, or the crash as one fact.

    An exception's text is not an identity - it would make every run a new
    breach - so a validator that could not run is keyed on that alone.
    """
    if line.startswith(_VALIDATOR_CRASH.split("%", 1)[0]):
        return "validator could not run"
    return "validator %s" % (_rules.finding_subject(line),)


def _commit_committer_moment(git_root, sha):
    """`sha`'s committer time, as `row_moment` reads one - epoch seconds, or
    None when git would not say.

    `%cI` is the same ISO-8601 shape (with an offset) `_usage_core.parse_ts`
    reads, so a commit's moment and a journal row's moment compare on the same
    scale without a second parser for either side.
    """
    code, out = _git(git_root, ["log", "-1", "--format=%cI", sha])
    if code is None or code != 0 or not out.strip():
        return None
    return usage_ledger.parse_ts(out.strip())


def _index_journal_target(git_root, index_rel, project):
    """`index_rel` (relative to `git_root`) restated the way a journal row's
    `target` names the index - relative to `project`, since `_normalised_target`
    resolves what a writer records against the PROJECT directory, and `project`
    need not equal `git_root` (`meta.gitRoot`). None when it cannot be resolved.
    """
    try:
        return _output.posix_rel(
            os.path.abspath(os.path.join(git_root, index_rel.replace("/", os.sep))),
            os.path.abspath(project))
    except Exception:
        return None


def _last_index_write(project, target, before):
    """`(action, via, ts)` of the newest journal row targeting `target` at or
    before `before` (epoch seconds) - or None when none does.

    READ THROUGH `_journal_io.read_all`, THE ONE JOURNAL READER - never a
    second parser over its files. `target`/`before` being falsy answers None
    rather than scanning everything: an unresolved index path or an unreadable
    commit moment cannot be compared against anything, and a guess here is
    worse than the "not in the journal" sentence the caller falls back to.
    """
    if not target or before is None:
        return None
    try:
        rows = _journal_io.read_all(project)
    except Exception:
        return None
    best = None
    for row in rows:
        if not isinstance(row, dict):
            continue
        if _journal_io.row_target(row) != target:
            continue
        moment = _journal_io.row_moment(row)
        if moment is None or moment > before:
            continue
        if best is None or moment >= best[0]:
            best = (moment, row)
    if best is None:
        return None
    row = best[1]
    actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
    return (str(row.get("action") or ""), str(actor.get("via") or "unknown"),
            str(row.get("ts") or ""))


def _index_write_clause(project, git_root, index_rel, sha):
    """' (last written by <action> via <via> at <ts>)' or ' (the write is not
    in the journal)' for the newest journal row targeting the index at or
    before commit `sha`'s committer time - the verb an index-validity breach
    is otherwise silent about, naming which command left the index in the
    state this commit recorded.
    """
    target = _index_journal_target(git_root, index_rel, project)
    before = _commit_committer_moment(git_root, sha)
    writer = _last_index_write(project, target, before)
    if writer:
        action, via, ts = writer
        return " (last written by %s via %s at %s)" % (action, via, ts)
    return " (the write is not in the journal)"


def manifest_revalidated(phase, git_root, project, index_rel, phase_file_rel,
                         phase_file_abs):
    """Every manifest state this phase COMMITTED still validates.

    THE CLAIM IS NARROWER THAN THE INVARIANT, AND THE DIFFERENCE IS STATED RATHER
    THAN PAPERED OVER. `orchestrator.md` says revalidate after every WRITE; a
    write between two commits left bytes nowhere, so nothing can re-run the
    validator on it. What is checkable is every state a commit preserved, and how
    many recorded writes fall outside that - which is the number this reports
    instead of a reassuring silence.
    """
    breaches, gaps = [], []
    # Two different quantities, kept apart on purpose: the crossref emits one
    # finding per task-and-file pair still unpaired AT THAT COMMIT, and the same
    # unresolved pair is reported again by every later commit until the chore
    # commit settles it. Summing findings across the commit loop below therefore
    # counts commits multiplied by unpaired rows, not either one - a repeated
    # edit read as a growing backlog. `pairing_deferred_commits` is incremented
    # once per commit that carried at least one such finding, which is the
    # quantity "task commit(s)" below actually names; the row count is read
    # straight off the CURRENT manifest further down, where it is unambiguous.
    pairing_deferred_commits = 0
    commits = []
    for task in (phase.get("tasks") or []):
        if isinstance(task, dict) and task.get("commit"):
            sha = str(task["commit"])
            if sha not in commits:
                commits.append(sha)
    if not commits:
        return result("manifest-revalidated", MANIFEST_VALID_BASIS, [], [], 0,
                      applies=False)
    ok, why = _git_available(git_root)
    if not ok:
        return result("manifest-revalidated", MANIFEST_VALID_BASIS, [], [why], 0)
    if not index_rel:
        return result("manifest-revalidated", MANIFEST_VALID_BASIS, [],
                      ["the manifest lives outside the git root, so no commit "
                       "carries a copy of it to re-validate"], 0)

    examined = 0
    seen_hashes = set()
    tmp = tempfile.mkdtemp(prefix="audit-invariants-")
    try:
        for sha in commits:
            full = full_sha(git_root, sha)
            work = os.path.join(tmp, sha[:12])
            os.makedirs(work, exist_ok=True)
            path = _materialize(git_root, sha, index_rel, work)
            if path is None:
                gaps.append("%s: the manifest as of this commit could not be "
                            "reassembled from git, so the validator could not be "
                            "re-run on it" % (sha[:12],))
                continue
            # The PHASE's file, not the index: the journal rows this is compared
            # against name the shard, and hashing the index instead would make
            # every recorded write look unrecoverable under the sharded layout.
            if phase_file_rel:
                state = _journal_io.file_hash(
                    os.path.join(work, phase_file_rel.replace("/", os.sep)))
                if state:
                    seen_hashes.add(state)
            try:
                state_manifest = _mio.load_manifest(path)
            except Exception as exc:
                gaps.append("%s: the manifest as of this commit will not load "
                            "(%s)" % (sha[:12], exc))
                continue
            examined += 1
            try:
                findings, _warnings = _rules.validate(state_manifest)
            except Exception as exc:                       # defensive
                findings = [_VALIDATOR_CRASH % (exc,)]
            # Counted per COMMIT, not per finding: the crossref emits one line
            # per task-and-file pair still unpaired at this commit, and a task
            # whose scope grew mid-run leaves the SAME pair unpaired in every
            # commit after it until the chore commit settles the index. Adding
            # every line across every commit would multiply commits by unpaired
            # rows - measured on two separate live runs, 39 breaches across 10
            # of 12 tasks, and 93 in one phase of another, both of them this
            # product wearing the name of a backlog. What matters here is only
            # whether THIS commit carried the deferral at all.
            commit_deferred_pairing = False
            write_note = None
            for line in findings:
                # THE ONE FINDING A TASK COMMIT CANNOT AVOID. `task.files`
                # lives in the phase shard and `fileIndex` lives in the index, and
                # step 4c forbids a task commit from staging the index - for a
                # good reason, since two phases committing it in parallel conflict
                # on the same lines. So a task whose scope is corrected mid-run
                # commits a shard the committed index does not yet pair with, and
                # EVERY later commit in that phase reported it. It punished the
                # right instinct - fixing the plan when reality differed - and
                # there was no commit ordering that avoided it.
                #
                # Recorded as a gap rather than a breach HERE ONLY. `validate()`
                # keeps the finding for every whole-manifest caller, and the
                # pairing is asserted against the CURRENT state below, so this
                # exempts a moment rather than the rule: mid-phase it cannot be
                # true, by sign-off it must be.
                if _crossrefs.FILEINDEX_PAIRING in line:
                    commit_deferred_pairing = True
                    continue
                if write_note is None:
                    write_note = _index_write_clause(project, git_root,
                                                      index_rel, full)
                breaches.append(found(
                    "%s: the manifest this commit recorded does NOT validate - "
                    "%s%s" % (sha[:12], line, write_note),
                    _validator_subject(line), full))
            if commit_deferred_pairing:
                pairing_deferred_commits += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ...AND THE DEFERRAL IS PAID HERE. Exempting the pairing per commit
    # without asking it of anything would be a hole, not a fix: the rule is not
    # "never true", it is "not true YET". The manifest as it stands now is the
    # state sign-off is about to preserve, so that is where it is asked - and a
    # failure is a real breach, naming how many commits deferred it AND how many
    # rows are still unpaired, because those are two different numbers and
    # neither one's name covers the other.
    if pairing_deferred_commits:
        try:
            live_findings, _lw = _rules.validate(_mio.load_manifest(
                os.path.join(project, index_rel.replace("/", os.sep))))
        except Exception as exc:
            gaps.append("the pairing of task.files with fileIndex was deferred by "
                        "%d commit(s) and the current manifest could not be loaded "
                        "to settle it (%s)" % (pairing_deferred_commits, exc))
            live_findings = []
        still = own_pairing_findings(live_findings, phase)
        if still:
            breaches.extend(
                [found("the manifest as it stands STILL does not pair task.files "
                       "with fileIndex - %s" % (x,),
                       "unpaired %s" % (_rules.finding_subject(x),))
                 for x in still])
            # The counts are for the reader. The key names only the fact, so a
            # frozen phase's entry matches whatever the counts read next time.
            breaches.append(found(
                "%d task commit(s) deferred this pairing, leaving %d row(s) "
                "unpaired now, which step 4c makes unavoidable mid-phase; by "
                "sign-off it has to be settled - run `/audit:task reindex` to "
                "re-derive the index from the files the shards declare"
                % (pairing_deferred_commits, len(still)), "pairing deferred"))

    recorded = _recorded_states(project, phase_file_abs)
    unrecoverable = [h for h in recorded if h not in seen_hashes]
    if not recorded:
        gaps.append("the journal holds no row for this phase's manifest file, so "
                    "how many writes there were is not known here")
    elif unrecoverable:
        gaps.append("%d of the %d journal-recorded writes to this phase's "
                    "manifest file left bytes no commit preserved; the validator "
                    "cannot be re-run on those states"
                    % (len(unrecoverable), len(recorded)))
    return result("manifest-revalidated", MANIFEST_VALID_BASIS, breaches, gaps,
                  examined)


# --- high-risk model ----------------------------------------------------------
HIGH_RISK_BASIS = ("`task.model` (falling back to `phase.model`) for every "
                   "`risk: \"high\"` task, and the usage ledger's `model` for "
                   "the rows that carry that task's id")

# The one model name the invariant forbids, matched as a substring because a
# ledger row carries a full id (`claude-3-5-haiku-20241022`) while a manifest
# carries the short alias. Matching either spelling exactly would miss the other.
_FORBIDDEN_MODEL = "haiku"


def high_risk_model(phase, ledger_dir):
    """A `risk: "high"` task never ran on haiku - declared, and as metered.

    TWO SOURCES, BECAUSE THEY FAIL DIFFERENTLY. The manifest says what was asked
    for and is present even when metering is off; the ledger says what actually
    answered and is the only one that catches a spawn that ignored `task.model`.
    A check with only the first reports a compliant manifest as compliance; a
    check with only the second reports every unmetered repository as unknown.
    """
    breaches, gaps = [], []
    high = [t for t in (phase.get("tasks") or [])
            if isinstance(t, dict) and str(t.get("risk") or "").lower() == "high"]
    if not high:
        return result("high-risk-model", HIGH_RISK_BASIS, [], [], 0, applies=False)

    examined = 0
    rows_by_task = {}
    if ledger_dir:
        try:
            for row in usage_ledger.read_ledger(ledger_dir):
                if not isinstance(row, dict):
                    continue
                tid = str(row.get("taskId") or "")
                if tid:
                    rows_by_task.setdefault(tid, []).append(
                        str(row.get("model") or ""))
        except Exception as exc:
            gaps.append("the usage ledger at %s could not be read (%s), so what "
                        "actually ran is unknown" % (ledger_dir, exc))
    else:
        gaps.append("no usage ledger was found for this manifest, so only the "
                    "manifest's own routing could be checked - a spawn that "
                    "ignored `task.model` would leave no trace here")

    for task in high:
        tid = str(task.get("id"))
        examined += 1
        declared = task.get("model") or phase.get("model")
        if declared and _FORBIDDEN_MODEL in str(declared).lower():
            breaches.append(found(
                "%s is risk \"high\" and the manifest routes it to %r"
                % (tid, str(declared)),
                "%s declared %s" % (tid, str(declared))))
        models = rows_by_task.get(tid)
        if models is None:
            if ledger_dir:
                gaps.append("%s: the ledger has no row carrying this task id, so "
                            "which model answered is not recorded (the executor "
                            "is spawned with the id in its description exactly so "
                            "that it would be)" % (tid,))
            continue
        offenders = sorted(set(m for m in models
                               if _FORBIDDEN_MODEL in m.lower()))
        for model in offenders:
            breaches.append(found(
                "%s is risk \"high\" and the ledger records %s answering for it"
                % (tid, model), "%s metered %s" % (tid, model), local=True))
    return result("high-risk-model", HIGH_RISK_BASIS, breaches, gaps, examined)


# --- base ref -----------------------------------------------------------------
BASE_REF_BASIS = ("`git merge-base --is-ancestor <phase.baseRef> <parent>`, "
                  "where the parent is `phase.parentBranch ?? "
                  "meta.developmentBranch` as `_branch.parent_branch` resolves it")


def base_ref(manifest, phase, git_root):
    """`phase.baseRef` is on the branch the phase was supposed to fork from.

    ANCESTRY, NOT EQUALITY, and the difference is not a weakening. `baseRef` was
    the parent's tip at branch time and the parent has moved since - on any repo
    with other work in it, always. What survives that is the ancestry: a phase cut
    from the parent has a `baseRef` the parent still contains, and a phase cut
    from somewhere else does not. Equality would report every healthy phase on a
    busy repository as a breach, which is the fastest way to get a check switched
    off.
    """
    breaches, gaps = [], []
    resolved = _branch.parent_branch((manifest or {}).get("meta") or {}, phase)
    parent = resolved["branch"]
    # The RESOLVED parent and the key that chose it travel in the basis, not only
    # in the failure lines. A verdict rendered against the wrong branch is the one
    # mistake this check can make silently, and a reader comparing the printed
    # basis with the manifest is the only thing that catches it.
    basis = "%s - resolved here as %r (%s)" % (BASE_REF_BASIS, parent,
                                               resolved["basis"])
    ref = (phase or {}).get("baseRef")
    branch = (phase or {}).get("branch")
    if not ref and not branch:
        return result("base-ref", basis, [], [], 0, applies=False)
    if not ref:
        return result("base-ref", basis,
                      [found("the phase is on branch %r and recorded no baseRef, "
                             "so what it forked from cannot be checked at all - "
                             "step 1b writes it before the branch is cut"
                             % (str(branch),), "no baseRef on %s" % (str(branch),))],
                      [], 1)
    ok, why = _git_available(git_root)
    if not ok:
        return result("base-ref", basis, [], [why], 0)

    code, _out = _git(git_root, ["rev-parse", "-q", "--verify",
                                 "%s^{commit}" % str(ref)])
    if code is None or code != 0:
        return result("base-ref", basis, [],
                      ["the recorded baseRef %s does not resolve in this clone, "
                       "so it cannot be compared with %s (%s)"
                       % (str(ref)[:12], parent, resolved["basis"])], 0)
    code, _out = _git(git_root, ["rev-parse", "-q", "--verify",
                                 "%s^{commit}" % parent])
    if code is None or code != 0:
        return result("base-ref", basis, [],
                      ["the parent branch %r (%s) does not exist in this clone, "
                       "so there is nothing to compare the baseRef against"
                       % (parent, resolved["basis"])], 0)
    code, _out = _git(git_root, ["merge-base", "--is-ancestor", str(ref), parent])
    if code is None:
        return result("base-ref", basis, [],
                      ["git would not answer the ancestry question"], 0)
    if code != 0:
        breaches.append(found(
            "baseRef %s is not an ancestor of %r (%s), so this phase was not cut "
            "from the branch it merges back into"
            % (str(ref)[:12], parent, resolved["basis"]),
            "parent %s" % (parent,), full_sha(git_root, str(ref))))
    return result("base-ref", basis, breaches, gaps, 1)


# --- landing committed --------------------------------------------------------
# A landing writes the phase's `mergedAt` and its derived `done` into the
# parent's copy of the plan. Left there as an edit, a clone of the parent reads
# the phase as still running, and the next commit made in that tree sweeps the
# stamp into work it has nothing to do with. The one check here that reads the
# working tree, because its subject is what git has NOT recorded yet.
LANDING_FIELDS = ("status", "mergedAt")


def _phase_records(body, phase_id):
    """The records of `phase_id` in one plan file: the body itself when the
    file is a shard, else the matching entries of its `phases`."""
    if not isinstance(body, dict):
        return []
    if str(body.get("id")) == str(phase_id):
        return [body]
    return [ph for ph in (body.get("phases") or [])
            if isinstance(ph, dict) and str(ph.get("id")) == str(phase_id)]


def _stamp_of(body, phase_id):
    """`{field: value}` of the landing's fields on the first record of the
    phase in `body`, or None when the file holds no record of it."""
    records = _phase_records(body, phase_id)
    if not records:
        return None
    return dict((f, records[0].get(f)) for f in LANDING_FIELDS
                if f in records[0])


def _head_body(git_root, rel):
    """`(body, None)` - `rel` as HEAD commits it, parsed - or `(None, why)`."""
    code, out = _git(git_root, ["show", "HEAD:%s" % (rel,)])
    if code != 0:
        return None, "git holds no copy of %s at HEAD" % (rel,)
    try:
        return json.loads(out), None
    except ValueError as exc:
        return None, "HEAD's copy of %s does not parse (%s)" % (rel, exc)


def landing_committed(phase, manifest_path, git_root):
    """A landed phase whose stamp, as the working tree's plan files hold it,
    differs from what HEAD commits. It compares the stamp, never the file's
    dirtiness, so another edit to the plan is not this breach."""
    name = "landing-committed"
    pid = str((phase or {}).get("id"))
    if not (phase or {}).get("mergedAt"):
        return result(name, "phase.mergedAt is null: the phase has not landed, "
                      "so there is no landing stamp to be committed", [], [],
                      examined=False, applies=False)
    index_abs, phase_abs = manifest_files(manifest_path, phase)
    files = [phase_abs] + ([index_abs] if index_abs != phase_abs else [])
    breaches, gaps, compared = [], [], []
    for absolute in files:
        rel = _rel(absolute, git_root)
        if rel is None:
            gaps.append("%s lies outside the git root, so it cannot be "
                        "committed at all" % (absolute,))
            continue
        try:
            with open(absolute, "r", encoding="utf-8") as fh:
                here = _stamp_of(json.load(fh), pid)
        except (OSError, ValueError) as exc:
            gaps.append("%s cannot be read here (%s)" % (rel, exc))
            continue
        committed, why = _head_body(git_root, rel)
        if why:
            gaps.append(why)
            continue
        if here is None:
            continue
        compared.append(rel)
        at_head = _stamp_of(committed, pid) or {}
        moved = [f for f in sorted(here) if here[f] != at_head.get(f)]
        if moved:
            breaches.append(found(
                "%s: phase %s landed at %s, and its %s in the working tree is "
                "not what HEAD commits (%s) - the landing's stamp is "
                "uncommitted" % (
                    rel, pid, phase.get("mergedAt"),
                    ", ".join("%s %s" % (f, here[f]) for f in moved),
                    ", ".join("%s %s" % (f, at_head.get(f)) for f in moved)),
                "%s %s" % (rel, pid), local=True))
    basis = ("the landing fields (%s) of phase %s in %s, read from the working "
             "tree and compared with HEAD's commit of the same file"
             % (", ".join(LANDING_FIELDS), pid,
                ", ".join(compared) or "no file that could be compared"))
    return result(name, basis, breaches, gaps, examined=bool(compared))


# --- the whole phase ----------------------------------------------------------
def check_phase(manifest, phase_id, manifest_path, git_root, project,
                ledger_dir=None):
    """Every invariant, for one phase. `{"found": False}` when there is no such phase.

    `ledger_dir` is passed in rather than resolved here, and `None` MEANS "there
    is none" rather than "look it up". A library that quietly went looking would
    make the difference between an unmetered repository and a mislocated ledger
    invisible to the caller, and the whole point of this module is that the two
    read differently.
    """
    phase = phase_of(manifest, phase_id)
    if phase is None:
        return {"found": False, "phaseId": str(phase_id), "checks": [],
                "breaches": [], "gaps": []}
    git_root_rel = ((manifest or {}).get("meta") or {}).get("gitRoot") or ""
    if git_root_rel == ".":
        git_root_rel = ""            # "." is not a prefix any recorded file carries
    index_abs, phase_file_abs = manifest_files(manifest_path, phase)
    index_rel = _rel(index_abs, git_root)
    phase_file_rel = _rel(phase_file_abs, git_root)
    try:
        journal_rel = _rel(_journal_io.journal_dir(project), git_root)
    except Exception:
        journal_rel = None
    try:
        evidence_rel = _rel(_evidence_io.evidence_dir(project), git_root)
    except Exception:
        evidence_rel = None

    checks = [
        commit_scope(phase, git_root, git_root_rel, phase_file_rel, index_rel,
                     journal_rel, evidence_rel, project=project),
        # THE SAME `evidence_rel`, resolved once above and handed to both. Two
        # resolutions of "where does this manifest keep its evidence" is how one
        # check comes to allow a directory the other reports.
        audit_state_scope(phase, git_root, project, phase_file_rel, index_rel,
                          journal_rel, evidence_rel),
        # THE SAME `index_rel` AND `phase_file_rel` the two above are given, and
        # the argument order is the one that reads: this check's allow-list is
        # the index, and the phase's file is the thing it must NOT carry, so the
        # pair arrives the other way round from `audit_state_scope`'s.
        index_scope(phase, git_root, project, index_rel, phase_file_rel,
                    journal_rel),
        evidence_committed(git_root, phase_file_rel, evidence_rel),
        branch_history(phase, git_root),
        manifest_revalidated(phase, git_root, project, index_rel,
                             phase_file_rel, phase_file_abs),
        high_risk_model(phase, ledger_dir),
        base_ref(manifest, phase, git_root),
        landing_committed(phase, manifest_path, git_root),
    ]
    order = dict((name, i) for i, name in enumerate(CHECK_NAMES))
    checks.sort(key=lambda c: order.get(c["name"], len(order)))
    return {
        "found": True,
        "phaseId": str(phase_id),
        "branch": phase.get("branch"),
        "checks": checks,
        "breaches": ["%s: %s" % (c["name"], line)
                     for c in checks for line in c["breaches"]],
        "gaps": ["%s: %s" % (c["name"], line)
                 for c in checks for line in c["gaps"]],
    }


def started_phases(manifest):
    """Phase ids with something to check: a branch, a baseRef or a recorded commit.

    A pending phase has left no evidence, and running the checks over it would
    produce a page of `not-applicable` that buries the phases that matter. Which
    ids were skipped is still reported by the caller, so "we looked at three of
    eleven" never prints as "eleven are fine".
    """
    out = []
    for phase in ((manifest or {}).get("phases") or []):
        if not isinstance(phase, dict):
            continue
        started = bool(phase.get("branch") or phase.get("baseRef"))
        if not started:
            started = any(isinstance(t, dict) and t.get("commit")
                          for t in (phase.get("tasks") or []))
        if started:
            out.append(str(phase.get("id")))
    return out


def check_manifest(manifest, manifest_path, git_root, project, ledger_dir=None):
    """Every started phase, folded into one answer - what `--gate` reads.

    `skipped` is part of the answer rather than an omission: a gate that says
    "no breaches" over a manifest whose phases were all skipped has made a claim
    about nothing, and the caller needs the two apart to render either honestly.
    """
    ids = started_phases(manifest)
    all_ids = [str(p.get("id")) for p in ((manifest or {}).get("phases") or [])
               if isinstance(p, dict)]
    phases = [check_phase(manifest, pid, manifest_path, git_root, project,
                          ledger_dir=ledger_dir) for pid in ids]
    return {
        "checked": ids,
        "skipped": [pid for pid in all_ids if pid not in ids],
        "phases": phases,
        "breaches": ["%s %s" % (p["phaseId"], line)
                     for p in phases for line in p["breaches"]],
        "gaps": ["%s %s" % (p["phaseId"], line)
                 for p in phases for line in p["gaps"]],
    }


# --- the baseline -------------------------------------------------------------
BASELINE_NAME = "invariants-baseline.json"
BASELINE_VERSION = 3

# LOCALITY IS PER BREACH, NOT PER CHECK. A reflog, the stash, a remote-tracking
# ref and the gitignored usage ledger are one clone's evidence, so an entry built
# from one of them (`found(..., local=True)`) records WHICH clone wrote it, as the
# clone's id (`clone_id`), and the id is part of its key. On that clone it is
# compared like any other entry and can go stale; on any other it is set aside,
# since that clone never had the evidence.

# The three reasons an entry is set aside rather than compared, each a sentence.
NOT_COMPARED_PHASE = "its phase was not examined in this run"
NOT_COMPARED_BASIS = ("its check had no full basis in this run (a gap or no "
                      "basis), so a missing breach is not evidence of a repair")
NOT_COMPARED_LOCAL = ("it was read from another clone's own evidence (a reflog, "
                      "the stash, a remote-tracking ref or the usage ledger), "
                      "which this clone does not have")

REWRITE_RULE = (
    "an entry is matched on its phase, check, subject and full commit SHA - never "
    "on the printed sentence, so a reworded message still matches; a validator "
    "finding's subject is the code of the rule that raised it, its locus and the "
    "ids it quotes (an allowed-values list left out), so rewording one or growing "
    "its vocabulary matches too, while a different rule, locus or id does not. A "
    "rebase, squash "
    "or amend gives a commit a new SHA, so its breach is listed as NEW and its old "
    "entry as no longer matching - review both, then have a human re-run "
    "--write-baseline")

BASELINE_ABOUT = (
    "Breach fingerprints verify-invariants.py and /audit:status --gate report as "
    "known rather than new. Written only by --write-baseline, which refuses while "
    "a phase it covers is in flight; a human commits it on the development "
    "branch, outside any phase commit - a task, audit-state or manifest-index "
    "commit that staged it would breach its own scope. An entry read from one "
    "clone's own evidence carries that clone's id and is compared only "
    "there. %s." % (REWRITE_RULE[0].upper() + REWRITE_RULE[1:],))


CLONE_ID_NAME = "audit-clone-id"


def clone_id(git_root, create=False):
    """This clone's id: a random token kept in its git common dir, or None.

    RANDOM AND STORED, NOT DERIVED. A digest of the common dir's path named a
    PATH: a clone that moved lost its own entries, and two clones at one path on
    two machines - a devcontainer's `/workspaces/<repo>`, a CI runner's work dir
    - shared one. A token written once moves with the clone, differs between
    clones, and names no machine in the committed file. Every worktree of one
    clone shares the common dir and so the token; a byte copy of the git dir
    (`cp -r`, a restored backup) copies the token too and is the same clone.

    PUBLISHED WHOLE OR NOT AT ALL. The token is written into a sibling and
    linked onto its name, so the name never holds a partial token and two first
    writers cannot both win. Minted only when `create` is asked - by the baseline
    write, under the index lock - and a file that is there but empty, which only
    an older build or a truncation leaves, is replaced then too. None when there
    is no readable token, and the baseline write refuses rather than store a
    local entry under no id.
    """
    ld = _locks.lock_dir(git_root)
    if not ld:
        return None
    common = os.path.dirname(ld)
    path = os.path.join(common, CLONE_ID_NAME)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            token = fh.read().strip()
    except FileNotFoundError:
        token, present = "", False
    except OSError:
        return None
    else:
        present = True
    if token or not create:
        return token or None
    fd, tmp = tempfile.mkstemp(dir=common, prefix=".clone-id-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(uuid.uuid4().hex + "\n")
        if present:
            os.replace(tmp, path)
            tmp = None
        else:
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass                  # another writer published first; read it
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)
    return clone_id(git_root)


def baseline_path_for(manifest_path):
    """Where the baseline lives: beside the manifest, next to its records."""
    return os.path.join(os.path.dirname(os.path.abspath(manifest_path)),
                        BASELINE_NAME)


def _answers(result):
    """The per-phase answers in `result`, whichever of the two shapes it has."""
    return result["phases"] if "phases" in result else [result]


def baseline_key(entry):
    """What an entry is matched on. `clone` is part of it for local entries -
    two clones' breaches with one subject are two entries, never one row
    re-stamped to whichever clone wrote last - and None for the rest."""
    return (entry["phase"], entry["check"], entry["subject"], entry.get("sha"),
            entry.get("clone"))


def stored_key(entry, project):
    """`baseline_key(entry)` spelled the way the baseline FILE holds it.

    The file is written through `_manifest_io.atomic_write_json`, which
    scrubs every string of machine paths against the checkout `project`
    names; a key compared raw against one read back from the file would never
    match a breach whose subject the scrub rewrote, and would report a frozen
    breach as new for ever. The same redaction applied to both sides is what
    the match is made on - idempotent on a key already read back from the
    file."""
    return tuple(_journal_io.redacted_free_text(project, part)
                 if isinstance(part, str) else part
                 for part in baseline_key(entry))


def _baseline_project(path):
    """The checkout the scrubbing writer spells the baseline at `path`
    against - the same walk the writer takes, so both sides agree."""
    return _mio.checkout_of(path)


def _fingerprint(phase_id, check, line, key, clone):
    return {"phase": str(phase_id), "check": check, "subject": key["subject"],
            "sha": key["sha"], "breach": line,
            "clone": clone if key.get("local") else None}


def fingerprints(result, clone=None):
    """One entry per distinct breach in `result`, in a total order.

    `clone` is stamped on the entries read from local evidence, and only there.
    """
    seen = {}
    for answer in _answers(result):
        for check in answer.get("checks") or []:
            for line, key in zip(check["breaches"], check["keys"]):
                entry = _fingerprint(answer["phaseId"], check["name"], line, key,
                                     clone)
                seen[baseline_key(entry)] = entry
    return [seen[k] for k in sorted(seen, key=lambda k: tuple(x or "" for x in k))]


def read_baseline(path):
    """`(entries, None)`, or `(None, why)` when the file is not a baseline.

    A file that is there and cannot be read is an error and never an empty
    baseline: reading it as empty would print every frozen breach as new, and
    reading it as absent would print them all without saying one was asked for.
    """
    try:
        with open(path, "r", encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "cannot read the baseline %s: %s" % (path, exc)
    rows = body.get("entries") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        return None, ("the baseline %s has no `entries` list, so it is not a "
                      "file --write-baseline wrote" % (path,))
    entries = []
    for row in rows:
        if not (isinstance(row, dict)
                and all(isinstance(row.get(k), str)
                        for k in ("phase", "check", "subject"))
                and (row.get("sha") is None or isinstance(row.get("sha"), str))
                and (row.get("clone") is None
                     or isinstance(row.get("clone"), str))):
            return None, ("the baseline %s holds an entry without a phase, a "
                          "check and a subject (an older baseline matched on the "
                          "printed sentence - write it again): %r" % (path, row))
        entries.append({"phase": row["phase"], "check": row["check"],
                        "subject": row["subject"], "sha": row.get("sha"),
                        "breach": str(row.get("breach") or ""),
                        "clone": row.get("clone")})
    return entries, None


def _check_bases(result):
    """`{(phaseId, check): True}` for every check this run read in full."""
    out = {}
    for answer in _answers(result):
        for check in answer.get("checks") or []:
            full = (not check["gaps"]
                    and check["verdict"] in (CLEAN, BREACH))
            out[(str(answer["phaseId"]), check["name"])] = full
    return out


def compare_baseline(entries, result, clone=None, project=None):
    """Split the baseline and this run's breaches against each other.

    Only an entry this run could have seen again is called unmatched. One whose
    phase was not examined, whose check had a gap, or whose check reads evidence
    no clone receives is set aside with the reason - a missing basis is the thing
    to say, and reading it as a repair would be a claim about evidence nobody
    read.
    """
    current = fingerprints(result, clone)
    examined = set(str(a["phaseId"]) for a in _answers(result))
    bases = _check_bases(result)
    known = set(stored_key(e, project) for e in entries)
    now = set(stored_key(e, project) for e in current)
    unmatched, aside = [], {}
    for entry in entries:
        if stored_key(entry, project) in now:
            continue
        if entry["phase"] not in examined:
            why = NOT_COMPARED_PHASE
        elif entry.get("clone") and entry["clone"] != clone:
            why = NOT_COMPARED_LOCAL
        elif not bases.get((entry["phase"], entry["check"])):
            why = NOT_COMPARED_BASIS
        else:
            unmatched.append(entry)
            continue
        aside[why] = aside.get(why, 0) + 1
    return {
        "entries": len(entries),
        "matched": len([e for e in current
                        if stored_key(e, project) in known]),
        "new": [e for e in current if stored_key(e, project) not in known],
        "unmatched": unmatched,
        "notCompared": sum(aside.values()),
        "notComparedWhy": aside,
    }


def _commit_state(git_root, sha, cut):
    """What git says about one commit a stale entry names, as a sentence."""
    state = _commit_trail.resolve(git_root, sha, cut=cut)
    if state == "absent":
        return ("commit %s is not in this clone - a rewrite whose old commits "
                "were collected, or history this clone never fetched" % (sha[:12],))
    if state != "present":
        return ("whether commit %s is in this clone could not be asked (no git, "
                "or a shallow clone)" % (sha[:12],))
    code, refs = _git(git_root, ["for-each-ref", "--contains", sha, "--count=1",
                                 "--format=%(refname)"])
    if code is None or code != 0:
        return "git would not say which refs contain commit %s" % (sha[:12],)
    if not refs.strip():
        return ("commit %s is reachable from no branch or tag - a rebase, squash "
                "or amend rewrote it, or its branch was deleted" % (sha[:12],))
    return None


def explain_unmatched(entries, git_root):
    """Each stale entry with `reason`: what became of the commit it names."""
    if not entries:
        return []
    cut = _commit_trail.is_shallow(git_root) is not False
    out = []
    for entry in entries:
        why = _commit_state(git_root, entry["sha"], cut) if entry.get("sha") else None
        row = dict(entry)
        row["reason"] = why or (
            "the check read its evidence in full and no longer reports this "
            "subject%s - it was repaired"
            % (" at a still-reachable commit" if entry.get("sha") else ""))
        out.append(row)
    return out


def apply_baseline(result, manifest_path, git_root, path=None):
    """`(block, None)`, `(None, None)` with no baseline, or `(None, why)`.

    `path` given means the caller named a baseline, and one that is not there is
    an error; left None it is the file beside the manifest, used when present.
    """
    explicit = path is not None
    path = os.path.abspath(path if explicit else baseline_path_for(manifest_path))
    if not os.path.isfile(path):
        if explicit:
            return None, ("no baseline at %s - a human writes one with "
                          "--write-baseline" % (path,))
        return None, None
    entries, why = read_baseline(path)
    if why:
        return None, why
    clone = clone_id(git_root)
    block = compare_baseline(entries, result, clone, _baseline_project(path))
    block["clone"] = clone
    block["unmatched"] = explain_unmatched(block["unmatched"], git_root)
    block["path"] = path
    block["rewriteRule"] = REWRITE_RULE
    return block, None


def counted_breaches(result):
    """The breach lines a verdict is taken on: every one, or only the new ones.

    The ONE answer both surfaces read, so a baseline that hides a frozen breach
    from `verify-invariants.py` hides it from the gate as well.
    """
    block = result.get("baseline")
    if not block:
        return list(result["breaches"])
    return ["%s %s: %s" % (e["phase"], e["check"], e["breach"])
            for e in block["new"]]


def in_flight(manifest, phase_ids):
    """The ids in `phase_ids` whose phase is not done or cancelled."""
    wanted = set(str(p) for p in phase_ids)
    return [str(p.get("id")) for p in ((manifest or {}).get("phases") or [])
            if isinstance(p, dict) and str(p.get("id")) in wanted
            and _mio.effective_phase_status(p) not in _mio.TERMINAL]


def _is_local(result, entry):
    """Whether `entry` came from a breach marked local in `result`."""
    for answer in _answers(result):
        if str(answer["phaseId"]) != entry["phase"]:
            continue
        for check in answer.get("checks") or []:
            if check["name"] != entry["check"]:
                continue
            for key in check["keys"]:
                if (key["subject"] == entry["subject"]
                        and key["sha"] == entry.get("sha") and key.get("local")):
                    return True
    return False


def _stored(entry):
    """An entry as the file holds it - `clone` only where it says something."""
    row = dict((k, entry[k]) for k in ("phase", "check", "subject", "sha",
                                        "breach"))
    if entry.get("clone"):
        row["clone"] = entry["clone"]
    return row


def write_baseline(path, result, manifest, git_root):
    """Write the baseline -> `(answer, None)` or `(None, why)`.

    REFUSED WHILE A PHASE IT COVERS IS IN FLIGHT. Baselining a breach is
    accepting it, and a run that could baseline its own breaches would sign
    itself off; the file is a human's, written after the work has landed.

    UNDER AN INDEX LOCK THIS CALL TOOK, READ AND WRITE BOTH. Each write is whole
    on its own, but two writers that each read the old file would have the
    second rename erase the first one's entries while both printed that they
    wrote them. A hold the session already had is refused rather than borrowed:
    two subagents of one session share that hold, so it keeps neither out.

    Entries this run did not compare are carried over unchanged, and what it
    removes is returned, because a rewrite is the one place an entry leaves the
    file and it must not leave without being named.
    """
    examined = [str(a["phaseId"]) for a in _answers(result)]
    busy = in_flight(manifest, examined)
    if busy:
        return None, ("--write-baseline refuses while a phase it covers is in "
                      "flight (%s): baselining a breach is accepting it, which a "
                      "phase run may not do for itself. A human writes the "
                      "baseline once the work has landed and commits it on the "
                      "development branch, outside any phase commit"
                      % (", ".join(busy),))
    if not _locks.available(git_root):
        return None, ("%s is not a git repository, so the baseline write has no "
                      "lock to serialize it" % (git_root,))
    code = _locks.acquire(git_root, "index", note="invariants baseline write",
                          out=lambda _line: None)
    if code == _locks.E_OURS:
        # HELD IS NOT TAKEN. A hold this session already has is also what a
        # parallel subagent of the same session sees, so writing under it would
        # serialize nothing between the two.
        return None, ("this session already holds the index lock, so the "
                      "baseline write could not take it for itself - write the "
                      "baseline outside that hold")
    if not _locks.took(code):
        return None, ("the index lock is not free (%s), so the baseline was not "
                      "written - `audit-lock.py status` says who holds it"
                      % (_locks.refusal(code, "index"),))
    try:
        previous = []
        if os.path.isfile(path):
            previous, why = read_baseline(path)
            if why:
                return None, why
        clone = clone_id(git_root, create=True)
        local = [e for e in fingerprints(result) if _is_local(result, e)]
        if clone is None and local:
            return None, ("%d breach(es) here were read from this clone's own "
                          "evidence and this clone has no id to record them "
                          "under (%s in the git common dir could not be read or "
                          "written) - refused rather than stored under no "
                          "clone, where every other clone would compare them"
                          % (len(local), CLONE_ID_NAME))
        project = _baseline_project(path)
        split = compare_baseline(previous, result, clone, project)
        stale = set(stored_key(e, project) for e in split["unmatched"])
        kept = [e for e in previous if stored_key(e, project) not in stale]
        merged = dict((stored_key(e, project), e)
                      for e in kept + fingerprints(result, clone))
        written = [merged[k] for k in sorted(
            merged, key=lambda k: tuple(x or "" for x in k))]
        _mio.atomic_write_json(path, {
            "about": BASELINE_ABOUT, "version": BASELINE_VERSION,
            "entries": [_stored(e) for e in written]})
    finally:
        if _locks.took(code):
            _locks.release(git_root, "index", out=lambda _line: None)
    return {"path": path, "entries": len(written), "removed": split["unmatched"],
            "kept": split["notCompared"]}, None


# --- cli ----------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
