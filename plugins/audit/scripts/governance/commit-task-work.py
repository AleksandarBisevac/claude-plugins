#!/usr/bin/env python3
"""Commit ONE task's work, staging what that task declares and refusing the rest -
or, with `--state`, a phase's record and none of its work.

WHY THIS EXISTS. The successful task commit was the one git operation this plugin
described in prose and did not script. `reference/execute-task.md` step 4c spells
the staging list, the pathspec, the message shape and the exclusions in a
paragraph the model reads at the end of every task, under time pressure, after
the work is already done - and what a paragraph gets in that position is
generalisation. Four scope breaches on one program came from widening two words
of it: a file "obviously" part of the change, a sibling the editor had also
touched, the shared index because the phase file was allowed. Every one of them
is a commit nobody reviewed, made against the record everything else is graded
by.

Prose cannot refuse. This can.

ONE VERB, TWO SCOPED COMMITS. A task commit (`<taskId>`) carries the WORK; a state
commit (`<phaseId> --state`) carries the RECORD of a run and never the work - the
one an interrupted or failed run leaves behind, and the one sign-off and a
landing make. Each derives its own allow-list in a function of its own
(`stage_targets`, `state_targets`) and neither shares a builder, because a
shared builder taking a flag would be one function holding both safety
properties - the shape in which a widened list stops being noticed. What they
do share is `_scoped_commit`: how each path is staged, the two index reads, the
pathspec'd commit, putting the index back on a refusal, and the answer shape,
so the two cannot disagree about what "refused" means.

WHAT A TASK COMMIT STAGES. Exactly the four things step 4c allows, each named in
the output: the task's own `files`, the phase's manifest file (the shard when
sharded), the journal directory and the filed returns' folder of the evidence
directory (`_evidence_io.returns_dir`) - and, beside the shard, the part of the
manifest INDEX the phase owns and nothing else of it. The rest of the evidence
directory holds only the rows earlier releases wrote; no run writes there, so
nothing of it is staged and `_invariants.commit_scope` grades a commit that
carries it.

THE INDEX RIDES WITH THE SHARD IT NAMES - ONE INVARIANT (`_invariants.owned_index`).
The part of the index a phase owns - its tasks' fileIndex rows, the bug links its
shard completes, its stub's mirrored keys - equals what its shard derives; a
changed row of a bug no task holds (`taskId` empty or naming no task of any
shard) rides whole from the working index, since no phase owns it; and
everything else is the parent's, unchanged. Rows are a set: a file a task stopped
declaring, or a task moved to another phase, takes its row with it. So a task
added mid-phase (`/audit:task add` writes both files), a scope widened during the
attempt, or a stamp written into the shard is committed by the next commit with
no other verb run, and an unrelated index edit - another phase's row, a title -
stays in the working tree: the rest of the shared index is what two parallel
phases would meet on. The bytes are built by `stage_and_commit` against the
parent the commit is ACTUALLY made on (`_scoped_commit.blob_builder`), never an
earlier read, so another session's index commit landing in between is kept, not
undone - including its close of a bug no task holds, over which the working row
read at the decision is the older side (`newer_bugs_kept`). The owned part is derived from ONE read of the shard, and the shard is
committed at the bytes of that same read (`_scoped_commit.paired_blobs`), never
restaged from the working file: a shard written while the commit runs - a task
added beside it - stays in the working tree for the next commit, and cannot be
committed without its rows. `_invariants.commit_scope` grades with the same
function from git afterwards. A row the working index lacks as well is refused,
naming `audit-task.py reindex`: the working plan itself does not validate there.

WHAT A STATE COMMIT STAGES. The phase's manifest file, the journal directory, the
filed returns' folder and the index - never a task's `files`, which is the whole
design: a failed task's code is not committed, and a verb that could sweep it in
on the way to preserving a record would be a commit nobody reviewed. The index
is carried WHOLE (the working index, its owned part derived) when every
reference in it is held by the shards as this commit leaves them and it drops no
row a committed shard still declares; otherwise only the phase's owned part is
carried, laid over the parent as in a task commit, and the answer's `indexLeft`
names what was left and which shard to commit first. Either way the phase's own
stub is carried, so a stamp the caller reports committed is. In a sharded plan -
asked of the index file on disk, since the assembled plan carries no stub - it
takes the index lock for the whole commit, because it may commit the file every
structural command writes; a task commit takes none, because the index it
carries is the parent's with its own part derived.

HOW THE EXCLUSION IS ENFORCED RATHER THAN INTENDED. Paths are staged EXPLICITLY
(never `git add -A`), the git index is read BEFORE staging so work somebody else
had already staged cannot ride along, and it is read BACK afterwards and compared
against the same allow-list before anything is committed. A path outside the list
is NAMED in the refusal: "something is staged that should not be" sends a reader
to find it, and finding it is the step that gets skipped.

EACH PATH IS STAGED BY WHAT GIT HOLDS FOR IT - `_scoped_commit.classify`, whose
comment block says what each kind is staged with and why a single `git add --
<path>...` is wrong for it. The consequences a caller sees: the source of a staged
`git mv` or `git rm` is committed as the rename or deletion it is; a tracked file
under a gitignored directory is staged as the tracked file it is; an untracked
declared file git ignores is refused by name before anything is staged, `-f`
being the operator's decision; and a file taken out of the index with `git rm
--cached` and then ignored is committed as the deletion the operator made. A
declared path git holds nowhere - the case the red-first workflow names before
writing it - is reported and passed over.

EXACTLY THE ATTEMPT, NOT MERELY THE DECLARED SCOPE (`attempt_refusal`). A declared
file whose uncommitted change predates the task's start, by the snapshot `start`
recorded, is another run's work and is refused rather than staged; a path that
changed during the attempt and that no in_progress task declares is refused by
name rather than left out in silence. With no snapshot a file's mtime against
`startedAt` decides, and the refusal says so. The plugin's own state under a
`.claude/` - a restore point, the ignore line beside it, the configuration file,
the rows of `_manifest_io.PLUGIN_OWNED_IN_CLAUDE` - is not the task's edit: it is
left out of the commit and named on a line of the output, never refused.

A REFUSAL LEAVES THE INDEX AS IT WAS FOUND. Every refusal reached before staging
touches nothing; every one after it puts the allowed paths' index entries back
from a snapshot (`_scoped_commit.snapshot`), including an entry the operator had
staged at its own bytes, a conflict's stages and an intent-to-add path.

BOUND TO THE VERDICT IT WAS MEASURED UNDER. `reference/execute-task.md` records
the task's gate (`run-test-gate.py --task <id> --record`) before this commit, and
the row it writes carries `testedState.scopeDigest` - `_tree_stamp`'s digest of
the declared files as the gate read them - and `scopeListDigest`, the digest of
the declared list itself. So this refuses unless the task's NEWEST row is
`passed`, was measured under the gate the task declares now, and its digest
still matches the declared files it is about to commit; a changed LIST is told
apart from changed CONTENT in the refusal. Both sides compute the digest through
`_tree_stamp.scope_digest` over the same normalised scope with the same record
paths left out, so a `:line-range` entry, a directory entry and a task that
declares its own manifest file are all compared on the bytes they name. HEAD and
the dirty-path digest are deliberately not compared: a sibling task committing
between this task's gate and its commit moves both, and that is the ordinary
parallel run rather than stale work. A task nothing can measure - a task gate
cleared on purpose (`gateBasis: cleared`), or its own `tests.gate` and its
phase's `testGate` both empty (`_manifest_io.gate_entries`) - commits and says
it is bound to no verdict, in a sentence that says which of the two it is,
unless a red was recorded under its gate after the last green - neither
emptying the gate nor the `empty-gate` row `--record` then writes retires that
red. With no such red, the `empty-gate` row is the gate's recorded answer and
binds it, and the same row under a gate that has entries now is a gate changed
after the measurement and is refused. "Measured under the gate" is the row's
steps, their dropped count, and its `gateDigest` of what each entry resolves to.
`--override-verdict <reason>` commits anyway and leaves a journal row naming the
run it went over and the reason; it is refused while the journal is off, because
an override recorded nowhere is a gate quietly removed.

WHY IT DOES NOT WRITE `task.commit`. The SHA is only knowable after the commit
this makes, and the shard is inside that commit - so writing it here would need a
second commit or an amend, and `orchestrator.md` forbids the amend. The SHA is
printed instead and `/audit:task done <taskId> --commit <sha>` records it, riding
along with the next commit exactly as step 4c already says. Two verbs, one each
for the thing git owns and the thing the plan owns.

THE VERDICT IS INSIDE THE COMMIT TOO. A task commit carries `Audit-Task: <id>`,
and, when the binding bound a run - or the commit goes over the run it refused -
`Audit-Gate: <status> <gate digest>` and `Audit-Run: <runId>` naming THAT run and
no other, plus `Audit-Override: <reason>` over a refused verdict
(`_commit_trail.verdict_trailers`). They are written from the one answer
`verdict_binding` gave, so a commit made in a phase tree after a wave member's
bytes were integrated names the run that graded the phase tree's bytes. A task
no gate measures carries `Audit-Task` alone, which reads as no verdict recorded.
An override reason holding a line break is refused before anything is staged:
git would unfold it into one line, so it could not be carried verbatim.

THE ROW NAMING THE COMMIT IS INSIDE IT. `audit.task.committed` - and, for an
override, the row recording it - is written before the commit, keyed by the
nonce the commit message carries as its `Audit-Row` trailer, and carried by the
commit through the journal directory on the allow-list
(`_scoped_commit.commit_with_rows`). An override whose row cannot be written is
refused before anything is staged, so no commit goes over its gate unrecorded;
a commit refused after the rows were written leaves a row withdrawing them.

NEVER AN EMPTY COMMIT. Nothing staged means no commit and a line saying so,
because a stream of empty commits is how a record stops being read.

Usage:
  commit-task-work.py <manifest> <taskId> [--project DIR] [--subject TEXT]
                      [--override-verdict REASON] [--json] [--verbose]
  commit-task-work.py <manifest> <phaseId> --state [--project DIR]
                      [--subject TEXT] [--takeover] [--json] [--verbose]

Exit codes:
  0  it ran - it committed, or there was nothing to commit and it said which
  1  it could not - git refused, the git index already held paths this commit
     may not carry (each one named), a declared file or a record path is
     ignored, the index could not be read to be put back, the task's newest
     gate verdict does not bind the work being committed, or the shard declares
     a file no index has a row for (each row named)
  2  usage error - the manifest will not load, there is no such task or phase,
     or an override carries no reason or was given with `--state`
  3  `--state` only: the index lock is held by a process that is alive - try
     again after it
  4  `--state` only: the lock is stale; a human confirms the holder is gone,
     then `--takeover`

Three and four are `_locks`' own codes, passed through rather than folded into
one: "wait" and "somebody must look" are different instructions.

This module carries no `--selftest` of its own; its cases live in
`tests/test_commit_task_work.py`.

Stdlib only, Python 3.8 compatible.
"""
import argparse
import json
import os
import pathlib
import re
import shlex
import shutil
import sys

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

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _config_rules  # noqa: E402  (MODEL_ALIASES: a session entry naming an alias names no model)
import _commit_trail  # noqa: E402  (the verdict trailers a task commit carries, written as they are read)
import _evidence_io  # noqa: E402  (where the evidence directory and its returns' folder live)
import _filed_returns  # noqa: E402  (the executor's filed return, for its `claims`)
import _held_reading  # noqa: E402  (held_reading: the declared dirt `start --adopt` refuses)
import _invariants  # noqa: E402  (the git root, the manifest file pair, the under-test)
import _journal_io  # noqa: E402  (where the trail lives, and the append)
import _loader  # noqa: E402  (load_hooks_config: where the start snapshot lives)
import _manifest_io as _mio  # noqa: E402  (dual-format loader; single-file OR shards)
import _manifest_vocab as _vocab  # noqa: E402  (one reading of a `files` entry's line suffix)
import _panel_write  # noqa: E402  (the index lock a state commit takes, the way every structural write takes it)
import _scoped_commit  # noqa: E402  (the staging discipline and the answer shape, shared by both commits)
import _task_outputs  # noqa: E402  (`covers`: the plan spelling of a file under a declared directory)
import _tree_stamp  # noqa: E402  (declared_scope: a writer's record's own files, spelled as the gate spells them)
import _verdict_binding as _vb  # noqa: E402  (the one rule for whether a recorded verdict binds the work)
import usage_ledger as _ul  # noqa: E402  (the usage ledger: which model wrote a task's start)

E_OK, E_FAIL, E_USAGE = 0, 1, 2

# What every line this command prints is stamped with, in both modes. A constant
# because the renderer is `_scoped_commit`'s and takes it as an argument.
PREFIX = "[commit-task-work]"

# The default conventional type when the manifest names none. A TASK commit's type
# is the manifest's to choose (`meta.commit.type`) -- unlike a state commit, whose
# type and scope are fixed literals so `git log` can tell the classes apart --
# because this commit carries implementation and a project's own convention is
# the right one for it. `feat` is not the default: a fallback that claims a feature
# on work nobody described would be a wrong word written by a default.
DEFAULT_COMMIT_TYPE = "chore"

# The word the subject opens with, ahead of anything a caller passes. The state
# commit carries one for the same reason: with the id first the subject after the
# colon IS sentence-case, which commitlint's default `subject-case` refuses along
# with start-case, pascal-case and upper-case. A fixed lowercase word this command
# owns is out of reach of all of them.
SUBJECT_LEAD = "audit"

DEFAULT_SUBJECT = "the task's own files, and the record beside them"

# The labels each allow-list entry is reported under. Written out because a skip is
# REPORTED and never silent, and "the journal directory is outside the repository"
# and "the journal directory does not exist yet" leave the same commit behind while
# being different things to know.
MANIFEST_LABEL = "the phase's manifest file"
JOURNAL_LABEL = "the journal directory"
RETURNS_LABEL = "the filed returns' folder"
DECLARED_LABEL = "the task's declared file"


PLACE_LABELS = {_evidence_io.JOURNAL_PLACE: JOURNAL_LABEL,
                _evidence_io.RETURNS_PLACE: RETURNS_LABEL}


def _record_places(project, config):
    """`[(label, absolute path)]` for each record directory
    `_evidence_io.record_places` names, worded as this command reports them. A
    place this command has no wording for is reported under its own key."""
    return [(PLACE_LABELS.get(place, place), absolute)
            for place, absolute in _evidence_io.record_places(project, config)]


def absent_is_normal(label, config):
    """True when the record directory `label` names being absent is no skip
    worth a line. A journal that is on is created by the row the commit
    writes and carried from there. The filed returns' folder exists once an
    agent's return is filed, and a task run by hand files none, so a project
    without one is the ordinary state, not a degraded commit."""
    if label == JOURNAL_LABEL:
        return _journal_io.enabled(config)
    return label == RETURNS_LABEL

# The action the trail records for this commit. LOCAL to this file, unlike
# `_invariants.ACTION_STATE_COMMITTED` and `ACTION_INDEX_COMMITTED`, and the
# difference is a fact about the readers rather than an inconsistency: those two
# classes are findable ONLY through the journal, so a reader in `_invariants` has
# to share their spelling. A task commit is named by `task.commit` in the plan
# itself, which is what `_invariants.commit_scope` reads, so nothing outside this
# file needs this word and putting it one module down would be a constant with one
# reader.
ACTION_TASK_COMMITTED = "audit.task.committed"

# The three ways this command does nothing, worded APART because they are different
# states of the world and a reader acts on them differently.
NOTHING_UNCOMMITTED = ("nothing uncommitted: this task's files and the records "
                       "beside them are already in git. No commit was made, "
                       "because an empty one records nothing and buries the ones "
                       "that do.")
NOTHING_TO_STAGE = ("there is nothing this commit may carry - the lines above "
                    "say which way each entry went missing. Nothing was staged.")

# The words an ignored declared path is named with. Ends the sentence rather than
# opening it so the path comes first; the decision it hands back is the whole
# content - `-f` is never passed here.
IGNORED_HINT = "ignored; -f is yours to decide"

# Shared with the other scoped commits, re-exported so a reader of this command's
# output finds the sentence it printed here.
INDEX_RESTORED = _scoped_commit.INDEX_RESTORED

# The trail's word for a commit made over a verdict that would have refused it.
# Local for `ACTION_TASK_COMMITTED`'s reason: nothing outside this file reads it.
ACTION_VERDICT_OVERRIDDEN = "audit.task.verdict-overridden"

# The one status a commit is bound to without an override, and the status
# `run-test-gate.py --record` writes for a gate that declares no command (its
# `EMPTY_GATE`; a case pins the two spellings equal) - the binding rule's own
# words, re-exported so a reader of this command's output finds them here.
VERDICT_PASSED = _vb.VERDICT_PASSED
VERDICT_EMPTY_GATE = _vb.VERDICT_EMPTY_GATE

# A task with nothing to measure it. Said on every such commit, because a silent
# commit here reads exactly like one a green gate stood behind.
NO_GATE = ("no gate measures this task - neither its own `tests.gate` nor its "
           "phase's `testGate` declares an entry, so this commit is bound to no "
           "verdict; sign-off rests on review alone")

# A task whose gate was cleared ON PURPOSE (`gateBasis: cleared`). Its own
# sentence, because the phase may still declare entries - `NO_GATE` would be
# false there. `%s` says what grades it at sign-off.
CLEARED_GATE = ("its task gate was cleared on purpose (`gateBasis: cleared`), "
                "so no gate of its own measures it and this commit is bound to "
                "no verdict; %s")

# The command that shows an unreadable ledger line for what it is.
VERIFY_COMMAND = _vb.VERIFY_COMMAND


# --- what this commit may carry -----------------------------------------------
def stage_targets(manifest, phase, task, manifest_path, project, git_root,
                  config=None):
    """The allow-list, resolved: `{"paths", "declared", "work", "kinds",
    "ignored", "ignoredRecords", "skipped", "indexRel", "records", "changed"}`.

    `paths` are git-root-relative and are the ONLY thing anything downstream may
    stage or commit; `declared` is the subset that came from the task's own
    `files` and its own graded `outputs`, kept apart so the refusal can say
    which half of the list a path failed against; `kinds` is `_scoped_commit.classify`'s answer for each of
    `paths`, which is how each is staged; `ignored` and `ignoredRecords` hold the
    declared paths and the record paths git ignores, kept out of `paths` because
    nothing may stage them and apart from each other because their repairs
    differ; `work` is every declared entry inside the git root that is not a
    record, git-root-relative, whatever git makes of it - a declared file not
    written yet is the task's work as much as one already changed, so the
    question of whether a commit carries the work is asked of this list and not
    of `declared`, which holds only what git could stage now; `skipped`
    carries one sentence per entry that could not be reached;
    `indexRel` is the manifest index, carried so the refusal can name it as the
    specific mistake it is rather than as one more stray path.

    THE LIST IS THE SAFETY PROPERTY, exactly as it is in the other two scoped
    commits. Nothing downstream widens it - the staging calls take these paths and
    both index verifications take this same list - so a sibling file the editor
    happened to touch has no route into the commit even while it sits modified in
    the working tree beside them.

    A `:line-range` SUFFIX IS STRIPPED. `files` entries may carry one and git has
    never heard of it; staging `a/b.py:10-20` would either fail or, worse, create
    a pathspec that matches nothing and leave the real file uncommitted.

    THE TASK'S OWN `outputs` ARE ITS WORK TOO. The plan gate opens a write a
    running task's graded `outputs` pattern covers, and `owned_rels` counts
    that path as declared; counted and not staged, it would be neither refused
    nor carried, and the task would close `done` over it. A pattern names no
    path until the run makes one, so the paths are the changed ones `git
    status` lists (`changed`, handed on to `owned_rels`) that the task's own
    honoured patterns cover (`_config.output_git_rels`); a record path stays a
    record.
    """
    config = _journal_io.load_config(project) if config is None else config
    index_abs, phase_file_abs = _invariants.manifest_files(manifest_path, phase)
    candidates, skipped = [], []

    # RECORD RELS COME FIRST, so a declared entry that is a record - the phase's
    # own shard named in a fix task's `files`, a journal file, the index - is
    # recognised as the record it is before the loop below would otherwise read
    # it as the task's own work. A commit grading a record path's changes
    # against the attempt's own edits would refuse a close for changes this
    # task never made - every verb rewrites the phase's shard. Which paths are
    # records is `_invariants.record_rels`, the set integrate-task and
    # audit-task read; the three below are the ones this commit carries.
    head_rel = _invariants._rel(index_abs, git_root)
    head_index = (_invariants.json_at(git_root, "HEAD", head_rel)
                  if head_rel is not None else None)
    records = _invariants.record_rels(manifest_path, phase, project, git_root,
                                      head_index=head_index, config=config)
    record_abs = [(MANIFEST_LABEL, phase_file_abs)] + _record_places(project,
                                                                      config)
    record_rels = []
    for label, absolute in record_abs:
        rel = _invariants._rel(absolute, git_root)
        if rel is None:
            skipped.append("%s lives outside the git root, so it cannot be "
                           "committed - proceeding without it" % (label,))
            continue
        record_rels.append((rel, label, absolute))

    for entry in (task.get("files") or []):
        name = _vocab._strip_line_suffix(entry)
        if not name.strip():
            continue
        absolute = os.path.join(project, str(name))
        rel = _invariants._rel(absolute, git_root)
        if rel is None:
            skipped.append("%s %s lives outside the git root, so it cannot be "
                           "committed at all" % (DECLARED_LABEL, name))
            continue
        if _invariants.is_record_path(rel, [r for r, _label, _abs in record_rels]):
            continue
        if _invariants.is_record_path(rel, records):
            skipped.append("%s %s is a record, not the task's work - the "
                           "manifest index rides a task commit only for the "
                           "part its phase owns, and another phase's shard "
                           "never does - so it is not staged as declared"
                           % (DECLARED_LABEL, name))
            continue
        if rel in [c[0] for c in candidates]:
            continue
        candidates.append((rel, name, os.path.exists(absolute), True))

    changed, why = _scoped_commit.status_paths(git_root)
    if changed is None and task.get("outputs"):
        skipped.append("the task's own `outputs` could not be matched against "
                       "the tree's changes, so none is staged (%s)" % (why,))
    produced = _hooks_config().output_git_rels(
        manifest, project, git_root, changed or (), also=[task.get("id")],
        only=task.get("id"))
    for rel in produced:
        if rel in [c[0] for c in candidates] or _invariants.is_record_path(
                rel, [r for r, _label, _abs in record_rels] + list(records)):
            continue
        name = _hooks_config().git_to_plan(rel, git_root, project)
        candidates.append((rel, name, os.path.exists(os.path.join(git_root, rel)),
                           True))

    for rel, label, absolute in record_rels:
        if not os.path.exists(absolute):
            if not absent_is_normal(label, config):
                skipped.append("%s does not exist yet, so there is nothing of it "
                               "to stage" % (label,))
            continue
        if rel not in [c[0] for c in candidates]:
            candidates.append((rel, label, True, False))

    index_rel = _invariants._rel(index_abs, git_root)
    if index_rel is not None and os.path.abspath(index_abs) == os.path.abspath(
            phase_file_abs):
        # The single-file layout: the manifest IS the index, and step 4c's "do NOT
        # stage the index" is about the SHARDED index a parallel phase would
        # conflict on. Naming it here would refuse the manifest this commit is
        # required to carry.
        index_rel = None

    # ONE CLASSIFICATION FOR THE WHOLE LIST, asked of git in a fixed number of
    # calls rather than one per path, so a task declaring many files does not pay
    # a process apiece.
    kinds = _scoped_commit.classify(
        git_root, [(rel, on_disk) for rel, _name, on_disk, _mine in candidates])
    paths, declared, ignored, ignored_records = [], [], [], []
    for rel, name, on_disk, mine in candidates:
        kind = kinds.get(rel)
        if kind is None and on_disk:
            skipped.append("%s is a directory holding no file git would "
                           "commit - nothing tracked, and nothing untracked "
                           "that git does not ignore - so there is nothing of "
                           "it to commit"
                           % ("%s %s" % (DECLARED_LABEL, name) if mine
                              else name,))
            continue
        if kind is None:
            skipped.append("%s %s is neither in the working tree nor tracked by "
                           "git, so there is nothing of it to commit yet"
                           % (DECLARED_LABEL, name))
            continue
        if kind == _scoped_commit.IGNORED:
            if mine:
                ignored.append(rel)
            else:
                ignored_records.append((name, rel))
            continue
        paths.append(rel)
        if mine:
            declared.append(rel)

    work = [rel for rel, _name, _on_disk, mine in candidates if mine]
    return {"paths": paths, "declared": declared, "work": work,
            "kinds": dict((rel, kinds[rel]) for rel in paths),
            "ignored": ignored, "ignoredRecords": ignored_records,
            "skipped": skipped, "indexRel": index_rel, "records": records,
            "changed": changed}


def with_index(git_root, targets, carry, kept=None):
    """`(targets, blobs)` - `targets` with the index added to `paths` and
    `kinds` when the shard moves something the phase owns of the index, else
    unchanged, and `blobs` (`{rel: build}`) the builders `stage_and_commit`
    runs against the parent the commit is made on: the shard at the bytes its
    index part was derived from, and the index when it rides
    (`_scoped_commit.paired_blobs`).

    THE INDEX BLOB IS THE PARENT'S INDEX WITH THE PHASE'S OWNED PART DERIVED
    FROM ITS SHARD (`_scoped_commit.blob_builder`), never the working file: an
    index edit the shard does not derive stays where it is.

    `kept`, a list the caller owns, is filled by the builder with the ids of
    the bug rows it kept from the parent (`newer_bugs_kept`), so the answer can
    stop saying the commit carries them."""
    if not carry or carry.get("doc") is None:
        return targets, _scoped_commit.paired_blobs(carry, targets["kinds"])
    rel = carry["rel"]
    out = dict(targets)
    out["paths"] = list(targets["paths"]) + [rel]
    out["kinds"] = dict(targets["kinds"])
    out["kinds"][rel] = _scoped_commit.IN_INDEX
    return out, _scoped_commit.paired_blobs(
        carry, out["kinds"], newer_bugs_kept(git_root, carry, kept))


def decided_carry(phase, manifest_path, git_root):
    """`_scoped_commit.index_to_carry`, with `decidedAt`: the commit HEAD was
    at before any of it was read (None on an unborn branch).

    BEFORE, because the working index is read inside: a close committed between
    that read and a later look at HEAD would seem already known, and the older
    working row would be committed over it."""
    code, out, _err = _scoped_commit.run_git(git_root, ["rev-parse", "HEAD"])
    carry = _scoped_commit.index_to_carry(phase, manifest_path, git_root)
    if not carry:
        return carry
    return dict(carry, decidedAt=out.strip() if code == 0 else None)


def _bugs_by_id(index):
    return dict((b.get("id"), b) for b in ((index or {}).get("bugs") or [])
                if isinstance(b, dict))


def without_kept(needs, kept):
    """`needs` with the bug links of the ids in `kept` removed: a row the
    commit left as the parent had it is not one the commit carries, whatever
    the working index said when it was decided."""
    if not kept or not (needs or {}).get("bugLinks"):
        return needs
    gone = set(kept)
    return dict(needs, bugLinks=[link for link in needs["bugLinks"]
                                 if link[0] not in gone])


def newer_bugs_kept(git_root, carry, report=None):
    """`_scoped_commit.blob_builder` over the parent's index, with the parent's
    row kept for a bug this phase's shard does not link that another commit
    moved since `carry["decidedAt"]`.

    A task commit takes no index lock, and the working index was read when the
    commit was decided, so over such a row it is the older side: taking it would
    reopen a bug the other commit closed.

    `report`, when a list, is REPLACED on every call with the sorted ids of the
    rows kept from the parent - empty when none - so it always names the bytes
    of the last build, which is the ones committed."""
    build = _scoped_commit.blob_builder(git_root, carry)

    def kept(head):
        data, why = build(head)
        if data is None:
            return data, why
        doc = json.loads(data.decode("utf-8"))
        landed = _bugs_by_id(_invariants.json_at(git_root, head, carry["rel"]))
        known = _bugs_by_id(_invariants.json_at(
            git_root, carry["decidedAt"], carry["rel"]))
        linked = set(t.get("bugId")
                     for t in ((carry.get("body") or {}).get("tasks") or [])
                     if isinstance(t, dict))
        newer = set(bid for bid, row in _bugs_by_id(doc).items()
                    if bid not in linked and row != landed.get(bid)
                    and landed.get(bid) != known.get(bid))
        if report is not None:
            report[:] = sorted(newer)
        if not newer:
            return data, why
        rows = [landed.get(b.get("id"))
                if isinstance(b, dict) and b.get("id") in newer else b
                for b in doc["bugs"]]
        doc["bugs"] = [b for b in rows if b is not None]
        return _scoped_commit.index_bytes(doc, carry), why
    return kept


def index_lines(needs):
    """The lines saying WHY the index rode along - what of the part the phase
    owns its shard moved - since a commit carrying the shared index is
    otherwise the mistake its own refusal describes."""
    out = []
    if needs.get("rows"):
        out.append("index: carried with the fileIndex row(s) %s the shard "
                   "declares - one without the other records a manifest that "
                   "does not validate"
                   % (_scoped_commit.rows_named(needs["rows"]),))
    if needs.get("dropped"):
        out.append("index: carried without the fileIndex row(s) %s, which this "
                   "phase's tasks no longer declare"
                   % (_scoped_commit.rows_named(needs["dropped"]),))
    for bid, tid in needs.get("bugLinks") or []:
        if tid is None:
            out.append("index: carried with the row of %s, a bug no task "
                       "holds - no phase's commit would otherwise record it"
                       % (bid,))
            continue
        out.append("index: carried, because this shard links %s to %s and the "
                   "index holds that link's other half - one without the other "
                   "records a manifest that does not validate" % (bid, tid))
    if needs.get("stub"):
        out.append("index: carried with this phase's stub mirrored from its "
                   "shard (%s)" % (", ".join(needs["stub"]),))
    return out


def foreign_refusal(foreign, targets):
    """The sentence a staged path outside the allow-list earns, NAMING it.

    THE INDEX IS ITS OWN SENTENCE, for `_invariants.commit_scope`'s reason one
    step later: "do NOT stage the index" is a separate rule and a separate
    failure, and reporting the expensive mistake in the same words as a stray
    README is what makes a reader skim past it.

    Returns None when `foreign` is empty, so the caller's branch reads as a
    question rather than as a string test.
    """
    if not foreign:
        return None
    index_rel = targets.get("indexRel")
    if index_rel and index_rel in foreign:
        return ("the manifest INDEX (%s) is staged, and a task commit may not "
                "carry what somebody staged of it. A task commit carries only "
                "the part of the index its own phase owns, derived from its "
                "shard over the parent's - the rest is what two parallel phases would then "
                "conflict on, which is the whole reason the sharded layout "
                "exists. Unstage it; the phase's `--state` commit carries the "
                "rest" % (index_rel,))
    return ("the git index holds paths this commit may not carry: %s. A task "
            "commit carries that task's declared `files`, its phase's manifest "
            "file, the journal and the filed returns - and refuses rather than "
            "sweeping anything else in. Unstage them, or declare them on the "
            "task with `/audit:task scope <taskId> --files ...` if they really "
            "are its work - and a widened scope is a new declared scope, so "
            "record the gate again before committing" % (", ".join(foreign),))


def ignored_refusal(ignored, ignored_records):
    """The sentence the ignored paths in the allow-list earn, naming each, or None.

    A DECLARED path and a RECORD path are worded apart because the repairs are
    opposite: a declared file may simply not be the task's work, while a record
    this commit is required to carry cannot be dropped - it has to be
    un-ignored.
    """
    parts = []
    if ignored:
        parts.append("%s - %s. A path git ignores is staged only with `git add "
                     "-f`, and this command never passes it; add it yourself if "
                     "it really is this task's work, or drop it from the task's "
                     "`files`" % (", ".join(ignored), IGNORED_HINT))
    if ignored_records:
        parts.append("%s - git ignores it, and it is a record this commit is "
                     "required to carry, so dropping it is not the repair: "
                     "remove the `.gitignore` rule that matches it (`git "
                     "check-ignore -v %s` names the rule)"
                     % ("; ".join("%s (%s)" % (label, rel)
                                  for label, rel in ignored_records),
                        ignored_records[0][1]))
    if not parts:
        return None
    return "%s. Nothing was staged" % (". ".join(parts),)


# --- the attempt this commit carries -------------------------------------------
# The words a declared file's change from before the attempt earns. Constants
# because a case names them: "predates" is the whole finding.
PREDATES = "changed before this attempt began"
MIXED = ("changed before this attempt began AND again during it, so its diff "
         "holds both and this commit cannot carry one half of it")
# The trailer a task commit carries when it holds a file whose change from
# before the attempt is the replaced predecessor's: `Carries-Predecessor:
# <id> (<paths>)`, so the log says whose work the before-half is.
PREDECESSOR_TRAILER = "Carries-Predecessor"
UNDATED_SHARED = ("changed, with no start record or start time to date the "
                  "change against, and another started, unfinished task "
                  "declares it too, so whose change it is cannot be told")
def _declarers(manifest, task, project, git_root, paths):
    """`{task id: status}` for every OTHER task that has spent an attempt, is
    not finished, and declares one of `paths` (git-root relative) - the tasks
    whose unfinished work a change there most likely is."""
    found = {}
    for node in _mio.tasks_by_id(manifest).values():
        if (not isinstance(node, dict) or node.get("id") == task.get("id")
                or node.get("status") not in ("blocked", "in_progress")
                or not (_mio.recorded_attempt(node) or 0)):
            continue
        names = [_vocab._strip_line_suffix(e).strip()
                 for e in node.get("files") or [] if isinstance(e, str)]
        rels = [_invariants._rel(os.path.join(project, n), git_root)
                for n in names if n]
        rels = [r for r in rels if r is not None]
        if any(_scoped_commit.under_any(p, rels) for p in paths):
            found[str(node.get("id"))] = node.get("status")
    return found


def lineage_refusal(manifest, task):
    """Why the task's `replaces` lineage may NOT carry a predecessor's change,
    or None when it may (and None when the task replaces nothing - there is
    no lineage to refuse). The lineage is a claim the successor makes; it
    carries only when the predecessor's own record agrees on all three
    counts:

    - it is `cancelled` - a live predecessor's edit is its own unfinished work;
    - its `supersededBy` names THIS task - `amend` writes both ends, so a
      `replaces` the predecessor does not answer is not amend's lineage;
    - it spent an attempt (`recorded_attempt` >= 1). Of what `amend` keeps on
      the cancelled task - `attempts`, `startedAt`, the cancel reason in
      `outcome.descriptive` - the attempt count is the firmest: `start`
      increments it, the cancel leaves it, and the reason says only that the
      task was amended, never that it ran. A predecessor that never ran made
      no edit, so a change in its file is somebody else's - the owner's, or
      another task's - and attributing it to the predecessor in a trailer
      would be a false entry in the log."""
    lineage = task.get("replaces")
    pred_id = lineage.get("id") if isinstance(lineage, dict) else None
    if not pred_id:
        return None
    pred = _mio.tasks_by_id(manifest).get(pred_id)
    if not isinstance(pred, dict):
        return "%s, which it replaces, is not in the plan" % (pred_id,)
    if pred.get("status") != "cancelled":
        return ("%s, which it replaces, is %s, not cancelled"
                % (pred_id, pred.get("status")))
    if pred.get("supersededBy") != task.get("id"):
        return ("%s, which it replaces, names %s as its successor, not %s"
                % (pred_id, pred.get("supersededBy"), task.get("id")))
    spent = _mio.recorded_attempt(pred)
    if not spent:
        return ("%s, which it replaces, records %s attempt, so it never ran "
                "and made no edit to carry"
                % (pred_id, "no" if spent is None else "a zero"))
    return None


def predecessor_carries(manifest, task, project, git_root, paths):
    """`(predecessor id, [path, ...])` - the paths of `paths` (git-root
    relative) whose change from before this attempt the task's replaced
    predecessor owns: the task names one in `replaces` (the lineage
    `audit-task.py amend` writes), `lineage_refusal` finds that predecessor
    cancelled, superseded by this task and having run, and its own `files`
    declare the path. `(None, [])` when the task replaces nothing or the
    lineage is refused.

    THE PREDECESSOR'S DECLARATION, NOT ITS BYTES: amend drops the predecessor's
    start record with the rest of its run, so nothing dates its edit; that it
    ran, declared the file and was replaced by this task is the evidence, and
    the trailer the commit carries says so in the log."""
    if lineage_refusal(manifest, task) is not None:
        return None, []
    lineage = task.get("replaces")
    pred_id = lineage.get("id") if isinstance(lineage, dict) else None
    pred = _mio.tasks_by_id(manifest).get(pred_id) if pred_id else None
    if not isinstance(pred, dict):
        return None, []
    names = [_vocab._strip_line_suffix(e).strip()
             for e in pred.get("files") or [] if isinstance(e, str)]
    rels = [_invariants._rel(os.path.join(project, n), git_root)
            for n in names if n]
    rels = [r for r in rels if r is not None]
    return str(pred_id), [p for p in paths
                          if _scoped_commit.under_any(p, rels)]


def mixed_ways_past(task, paths):
    """The ways past a mixed file (`MIXED`): adopt it at a start, so the
    start record no longer holds it and the whole file is this attempt's,
    or, when the before-half is a replaced task's, correct that task with
    `amend` so its successor's commit carries the file with a trailer naming
    it. Never a hand commit of the file: that would take the attempt's own
    half with it, leave the task commit nothing to carry, and close the task
    on a commit this verb did not make."""
    return ("adopt %s at a start (`/audit:task start %s --adopt %s --reason "
            "%s`), so the whole file is this attempt's work, then commit - or, "
            "when the change from before the attempt is a task this one "
            "replaces, that lineage (`/audit:task amend`) lets the commit carry "
            "it with a %s trailer naming the predecessor"
            % (_them(paths), task.get("id"),
               shlex.quote(",".join(paths)),
               shlex.quote("<why this change is %s's work>" % task.get("id")),
               PREDECESSOR_TRAILER))


def ways_past(manifest, task, project, git_root, paths, what, adopt=False,
              mpath=None, config=None):
    """The two ways past a change in `paths` (git-root relative) this commit
    will not carry: finish the task that made it, or commit that change on its
    own first. `what` says what the change is, for the commit's message.

    Each is spelled as a command no Bash guard of this plugin refuses (held so
    by the commit suite's remedy cases): a stash would be the shortest "set it
    aside", and the history guard refuses it in any tree holding a plan. The
    commit runs `git -C` the git root, because the paths are the root's and the
    shell may stand anywhere in the project, and its message names whose work
    it is - the declaring tasks when there are any - with nothing to fill in.

    `adopt` adds a third way, for a change in the committing task's own
    declared files: a start that adopts it as this task's work, spelled with
    the plan's names for the paths (`_scoped_commit.declared_work`), and
    leaving out of the `--adopt` value, by name, a path holding a comma and a
    path another started task holds by the reading the start refuses on
    (`_held_reading.held_reading`, over `mpath`'s evidence and `config`)."""
    owners = _declarers(manifest, task, project, git_root, paths)
    named = ", ".join(sorted(owners))
    root = shlex.quote(git_root)
    spelled = " ".join(shlex.quote(p) for p in paths)
    message = shlex.quote("%s: %s in %s, committed on its own before the %s "
                          "commit" % (named or "an earlier run", what,
                                      ", ".join(paths), task.get("id")))
    unblock = " ".join(
        "`/audit:task unblock %s --reason %s`"
        % (o, shlex.quote("finish the change it left in %s"
                          % (", ".join(paths),)))
        for o in sorted(owners) if owners[o] == "blocked")
    text = ("Finish %s%s - or, when the change is work to keep as it stands, "
            "commit it on its own (`git -C %s add -- %s && git -C %s commit -m "
            "%s -- %s`), then commit"
            % (named or "the task that made it",
               (" - unblocking it first (%s)" % (unblock,)) if unblock else "",
               root, spelled, root, message, spelled))
    if not adopt:
        return text
    declared = _scoped_commit.declared_work(task, project, git_root)

    def plan_spelling(path):
        # A file under a declared directory keeps the plan's spelling of
        # that directory, so the pasted path is one the start accepts.
        for name, rel in declared:
            if _task_outputs.covers(rel, path):
                return name.rstrip("/") + path[len(rel.rstrip("/")):]
        return path
    # A path the start's held reading charges to another task is refused by
    # the start, and a comma splits the `--adopt` value, so neither enters the
    # pasted value.
    held, _released = _held_reading.held_reading(
        project, git_root, manifest, task, mpath, config, dirty=list(paths))
    taken = dict((p, sorted(set(h[1] for h in held
                                if _task_outputs.covers(p, h[0])
                                or _task_outputs.covers(h[0], p))))
                 for p in paths)
    spelled_paths = [(p, plan_spelling(p)) for p in paths]
    adoptable = [n for p, n in spelled_paths if not taken[p] and "," not in n]
    comma = [n for p, n in spelled_paths if not taken[p] and "," in n]
    left_out = ["%s (declared by started task %s)" % (n, ", ".join(taken[p]))
                for p, n in spelled_paths if taken[p]]
    notes = ""
    if left_out:
        notes += ("; not adoptable here, another started task declares it: %s"
                  % (", ".join(left_out),))
    if comma:
        notes += ("; no --adopt value is printed for %s, a path holding a "
                  "comma, which the flag splits on" % (", ".join(comma),))
    if not adoptable:
        return text + notes
    return ("%s - or, when the change is this task's own work, adopt it at a "
            "start (`/audit:task start %s --adopt %s --reason %s`), then commit%s"
            % (text, task.get("id"), shlex.quote(",".join(adoptable)),
               shlex.quote("<why this change is %s's work>" % task.get("id")),
               notes))


def predecessor_trailer(attribution):
    """`[line]` - the `PREDECESSOR_TRAILER` line for the predecessor
    `attempt_refusal` let this commit carry a file of, or `[]` for none."""
    carried = (attribution or {}).get("predecessor")
    if not carried:
        return []
    return ["%s: %s (%s)" % (PREDECESSOR_TRAILER, carried["id"],
                             ", ".join(carried["paths"]))]


def _them(paths):
    return "it" if len(paths) == 1 else "them"


def owned_rels(manifest, project, git_root, task, changed=None):
    """Every declared `files` entry of every in_progress task, and of `task`
    itself, git-root relative with the line suffix dropped, and every path of
    `changed` one of those tasks' graded `outputs` patterns covers - the plan
    gate's own reading of both halves (`hooks/_config.declared_git_rels`), so
    a path the gate opened by a task's `files` or `outputs` is never one this
    commit refuses as undeclared. The free-file slot's one edit is not a
    task's declaration and is refused when the attempt changed it.

    `changed` is the tree's changed paths as `git status` prints them, when
    the caller already holds that listing; None hands the listing to the
    shared predicate, which reads the tree itself. A tree git will not list
    counts `files` alone, and `undeclared_changes` then refuses on git's own
    reason."""
    return _hooks_config().declared_git_rels(manifest, project, git_root,
                                             also=[task.get("id")],
                                             changed=changed)


def _hooks_config():
    return _loader.load_hooks_config(modname="audit__config")


def guard_state_dir(project, config):
    """The state directory the bash-write guard records out-of-scope writes
    in."""
    return str(_hooks_config().state_dir(pathlib.Path(project), config or {}))


def attempt_refusal(manifest, task, project, git_root, config, targets,
                    pending, mpath=None):
    """`(refusal, notes, attribution)` - whether this commit would carry
    anything but its attempt.

    TWO WAYS IT COULD, refused apart because the repairs differ. A declared
    file whose change predates the start is another run's work, and staging it
    would sweep it in. A path changed during the attempt that no in_progress
    task covers would be left out in silence, and the commit would reference
    work it does not contain. The start record decides both; with none, each
    file's mtime against `startedAt` does, and the refusal names that basis.
    A task recording more than one attempt with no record is not asked the
    first question: its re-start re-stamped `startedAt`, and its own earlier
    edit would read as older dirt. `mpath` is the manifest whose evidence the
    `--adopt` hint's held reading reads, as the start does."""
    record, _why = _scoped_commit.start_snapshot(task)
    # The marker is in the plan, the record it names in the clone that took
    # it: a clone without that record has none to decide by.
    held = (record is not None
            and _scoped_commit.start_paths(git_root, record)[0] is not None)
    started = task.get("startedAt")
    parts, notes = [], []
    declared = [p for p in pending
                if _scoped_commit.under_any(p, targets["declared"])]
    mine = {"predates": [], "mixed": [], "basis": None}
    if held or (_mio.recorded_attempt(task) or 0) <= 1:
        mine = _scoped_commit.attribute(git_root, declared, record, started)
    if mine["predates"]:
        parts.append("%s %s - %s (basis: %s). %s" % (
            "the declared file" if len(mine["predates"]) == 1
            else "the declared files", ", ".join(mine["predates"]), PREDATES,
            mine["basis"], ways_past(manifest, task, project, git_root,
                                     mine["predates"],
                                     "uncommitted work from before the attempt",
                                     adopt=True, mpath=mpath, config=config)))
    # NOTHING DATES IT, AND ANOTHER STARTED TASK DECLARES IT: with no start
    # record and no `startedAt`, nothing says whether the change is this
    # attempt's, and another started, unfinished declarer is the likeliest
    # author - so it is refused rather than carried on no evidence at all.
    shared = sorted(p for p in mine.get("undated") or []
                    if _declarers(manifest, task, project, git_root, [p]))
    if shared:
        parts.append("%s - %s (basis: %s). %s" % (
            ", ".join(shared), UNDATED_SHARED, mine["basis"],
            ways_past(manifest, task, project, git_root, shared,
                      "uncommitted work no start could date")))
    # A MIXED FILE THE REPLACED PREDECESSOR DECLARED is carried whole: its
    # before-half is the predecessor's, which this task stands in for, and
    # the commit names it in a trailer. Any other mixed file stays refused.
    pred_id, carried = predecessor_carries(manifest, task, project, git_root,
                                           mine["mixed"])
    mixed = [p for p in mine["mixed"] if p not in carried]
    if mixed:
        refused = lineage_refusal(manifest, task)
        parts.append("%s - %s (basis: %s).%s Either %s" % (
            ", ".join(mixed), MIXED, mine["basis"],
            (" The lineage does not carry it: %s." % refused) if refused
            else "",
            mixed_ways_past(task, mixed)))
    if carried:
        notes.append("%s %s changed before this attempt by %s, which this task "
                     "replaces, and during it; the commit carries %s whole with "
                     "a %s trailer" % (", ".join(carried),
                                       "was" if len(carried) == 1 else "were",
                                       pred_id, _them(carried),
                                       PREDECESSOR_TRAILER))
    # THE QUESTION IS `_scoped_commit.undeclared_changes`, ASKED OF THE SAME
    # FUNCTION THE CLOSE AND THE SET-ASIDE ASK. What this commit stages beside
    # the task's files is the only list this reader supplies; the plugin's own
    # state is taken out there, and named on a line of its own below: a path
    # left out of the commit and not said would be the silence this check
    # exists to refuse.
    bookkeeping = (list(targets["paths"]) + list(targets.get("records") or [])
                   + ([targets["indexRel"]] if targets.get("indexRel") else []))
    strays, why = _scoped_commit.undeclared_changes(
        git_root, project, config, record, started,
        owned_rels(manifest, project, git_root, task,
                   changed=targets.get("changed")), bookkeeping)
    if strays is None:
        return why, notes, None
    named = strays["pluginOwned"]
    if named:
        notes.append("plugin-owned state, not the task's edit, left out of "
                     "this commit and not refused: %s"
                     % ("; ".join("%s (%s)" % item for item in named),))
    during = strays["during"]
    if during:
        recorded = set(_hooks_config().out_of_scope_record(
            guard_state_dir(project, config)))
        guarded = [p for p in during if p in recorded]
        parts.append("%s changed during this attempt and no in_progress task "
                     "declares %s (basis: %s), so this commit would leave %s "
                     "out in silence.%s Widen the scope (/audit:task scope %s "
                     "--files <paths>, then record the gate again) or remove %s"
                     % (", ".join(during), _them(during), strays["basis"],
                        _them(during),
                        (" The bash-write guard recorded %s as written outside "
                         "scope this session." % ", ".join(guarded))
                        if guarded else "",
                        task.get("id"), _them(during)))
    undated = strays["undated"]
    if undated and not held and started:
        notes.append("%s could not be dated - no file to read an mtime from - "
                     "so whether this attempt changed %s is not asked"
                     % (", ".join(undated), _them(undated)))
    # CLEAN AT THE START: the strays changed during the attempt that the start
    # snapshot does not hold, so HEAD's bytes are the bytes the attempt began
    # from. A stray dirty then and changed since (`attribute`'s `mixed`) holds an
    # edit that is not the attempt's, and with no snapshot no path is shown
    # clean at the start - so the list is empty, never `during` by default. A
    # caller that puts a path back to HEAD reads this list and no other.
    clean = sorted(strays["cleanAtStart"])
    attribution = {"basis": strays["basis"], "during": during,
                   "predates": strays["predates"],
                   "pluginOwned": sorted(set(path for path, _why in named)),
                   "declaredPredates": mine["predates"],
                   "mixed": mixed, "cleanAtStart": clean,
                   "predecessor": ({"id": pred_id, "paths": carried}
                                   if carried else None)}
    refusal = ("%s. Nothing was staged" % ("; ".join(parts),)) if parts else ""
    return refusal, notes, attribution


# --- the verdict the work was measured under ------------------------------------
def verdict_binding(manifest_path, phase, task, project, config=None,
                    manifest=None):
    """`{"state", "sentence", "row", "notes"}` - whether the task's newest verdict
    binds this commit: `_verdict_binding.binding` over the task's ids, the gate
    that measures it and its declared files. The rule is that module's and is
    shared with `audit-task.py signoff`; what is this command's own is the task's
    words - which gate measures it, the run that would supply a verdict, and the
    sentence for a task no gate measures.

    THE TASK'S ROWS ARE THE ONES CARRYING ITS ID, whatever their `scope`. A task
    with no gate of its own is measured by its phase's under `--task`, and that
    row reads `scope: phase` beside the task id; a sign-off run carries no task
    id and is not this task's verdict.

    WHICH EMPTY GATE IS SAID IN ITS OWN WORDS: a task gate cleared on purpose
    (`gateBasis: cleared`) is graded at sign-off by its phase's `testGate` when
    that has entries, so `NO_GATE`'s "nor its phase's" would be false for it.
    """
    entries, source = _mio.gate_entries(phase, task)
    build = ((manifest or {}).get("meta") or {}).get("buildCommands")
    task_id, phase_id = str(task.get("id")), str(phase.get("id"))
    record = ("run `run-test-gate.py %s %s --task %s --record` on the work, then "
              "commit" % (manifest_path, phase_id, task_id))
    if _mio.gate_cleared(task.get("tests")):
        phase_gate = _mio.declared_gate_entries((phase or {}).get("testGate"))
        no_gate = CLEARED_GATE % (
            "the phase's `testGate` grades it at sign-off" if phase_gate else
            "the phase's `testGate` is empty too, so sign-off rests on review "
            "alone",)
    else:
        no_gate = NO_GATE
    answer = _vb.binding(project, {"taskId": task_id, "phaseId": phase_id},
                         entries, source, list(task.get("files") or []),
                         manifest_path, record, no_gate, config=config,
                         build=build, phase_gate=_mio.declared_gate_entries(
                             (phase or {}).get("testGate")))
    if answer["state"] == "refused" and answer["row"] is not None \
            and not entries:
        answer["sentence"] += ", or commit over it with a reason"
    return answer


def override_row(project, task_id, phase_id, nonce, verdict, reason,
                 config=None):
    """The trail row a commit made over its verdict leaves. Returns the file, or False.

    It names the commit - by `nonce`, the commit's `Audit-Row` trailer, since it
    is written before the commit and carried by it - the run it went over (when
    there was one) and the operator's reason, so the override is findable by
    any of them.
    """
    config = _journal_io.load_config(project) if config is None else config
    details = {_invariants.NONCE_KEY: nonce, "taskId": str(task_id),
               "phaseId": str(phase_id), "reason": reason}
    row = verdict.get("row") or {}
    if row.get("runId"):
        details["runId"] = str(row["runId"])
    return _journal_io.append_from_cli(project, {
        "action": ACTION_VERDICT_OVERRIDDEN,
        "actor": {"sessionId": _journal_io.env_session_id(),
                  "via": "commit-task-work"},
        "target": str(task_id),
        "summary": "%s was committed as the commit carrying `%s` over the "
                   "verdict that refused it: %s"
                   % (task_id, _scoped_commit.row_trailer(nonce),
                      verdict.get("sentence")),
        "details": details,
    }, config=config)


# --- who wrote the work -------------------------------------------------------
# The agent whose spend counts as the task's author: the plugin's executor, by
# the name after any plugin namespace (`audit:audit-executor` in an install).
# A reviewer reads the work and the orchestrator's spend is attributed by time
# window rather than by label, so neither is a writer of it.
EXECUTOR_AGENT_NAME = "audit-executor"


def _is_executor(agent_type):
    return (isinstance(agent_type, str)
            and agent_type.rsplit(":", 1)[-1] == EXECUTOR_AGENT_NAME)


def recorded_models(rows, task_id, started_at):
    """The model ids the usage ledger `rows` record as the executor of
    `task_id`'s start at `started_at`, each once, sorted; `[]` when none.

    A row counts when it is labelled with the task (`attr` `task`, read off the
    executor's own Agent description), its agent is the executor, its model is
    a model (`usage_ledger.is_model_id`), and its hour is the start's or later.
    The tier suffix the ledger adds for a long prompt is dropped: it says how
    the row was priced, not which model wrote.

    THE LEDGER KEEPS HOURS, NOT MOMENTS, so an earlier start of the same task
    within the start's own hour is read as this one. A start with no moment
    (`started_at` missing or unreadable) is nothing recorded rather than every
    row ever written."""
    start = _ul.hour_bucket(started_at) if started_at else None
    if start is None:
        return []
    found = set()
    for row in rows or []:
        if not isinstance(row, dict) or row.get("taskId") != task_id:
            continue
        hour = row.get("ts")
        model = row.get("model")
        if (row.get("attr") != "task" or not _is_executor(row.get("agentType"))
                or not isinstance(hour, str) or hour[:13] < start
                or not _ul.is_model_id(model)):
            continue
        if model.endswith(_ul.LONG_PROMPT_SUFFIX):
            model = model[:-len(_ul.LONG_PROMPT_SUFFIX)]
        found.add(model)
    return sorted(found)


def executor_models(project, config, task):
    """`(models, ledger)` - `recorded_models` over the usage ledger this
    project's metering writes (`hooks/_config.ledger_dir`, the writer's own
    reading of where it is), and that directory. A ledger that cannot be read
    is nothing recorded: the commit then writes no trailer, which claims
    nothing, and the caller says so."""
    started = task.get("startedAt")
    try:
        ledger = str(_hooks_config().ledger_dir(pathlib.Path(project),
                                                config or {}))
        rows = _ul.read_ledger(ledger, since=started[:10]
                               if isinstance(started, str) else None)
    except Exception:                                          # noqa: BLE001
        return [], None
    return recorded_models(rows, task.get("id"), started), ledger


def session_models(task):
    """The model ids the writer sessions of `task`'s CURRENT start ran on, each
    once, sorted: read off the task's own session record (`sessions`), where the
    drive wrote each session's resolved `model` as it read the outcome back.
    `[]` when the record holds none.

    Only a full id counts (`is_full_model_id`): an entry naming an alias - or
    carrying the alias as `modelAlias` with no `model`, because the session's
    result named no single model - contributes nothing, since a co-author
    trailer naming `opus` names no model.

    The start is matched by the key the drive writes into every entry
    (`_filed_returns.return_start_key` of `startedAt`), not by the task id
    alone, so an earlier start's writer is not read as this one's. A task with
    no start has no key and so no model. Only the writer's entries count: the
    reviewer read the work and did not write it."""
    held = task.get("sessions") if isinstance(task, dict) else None
    key = _filed_returns.return_start_key(task.get("startedAt"))
    if not key or not isinstance(held, list):
        return []
    return sorted(set(
        e["model"] for e in held
        if isinstance(e, dict) and e.get("start") == key
        and e.get("role") == "writer" and is_full_model_id(e.get("model"))))


def is_full_model_id(model):
    """Whether `model` is a model id a trailer may name: a model at all
    (`usage_ledger.is_model_id`) and not one of the aliases Claude Code
    resolves (`_config_rules.MODEL_ALIASES`), which name a family, not a
    model."""
    return _ul.is_model_id(model) and model not in _config_rules.MODEL_ALIASES


SESSION_BASIS = "session record"
LEDGER_BASIS = "usage ledger"


def writer_models(project, config, task):
    """`(models, basis, ledger)`: the models to name as the task's co-author
    and which reading named them. The writer sessions on the task's record
    first (`session_models`, basis `SESSION_BASIS`); only when none of them
    carries a model, the usage ledger (`executor_models`, basis `LEDGER_BASIS`,
    and the directory it read). A task no session record covers is the ledger's
    to read, as it was before the record existed."""
    held = session_models(task)
    if held:
        return held, SESSION_BASIS, None
    models, ledger = executor_models(project, config, task)
    return models, LEDGER_BASIS, ledger


def coauthor_note(manifest, task, models, ledger, basis=LEDGER_BASIS):
    """The `degraded:` line for a plan that asks for a co-author trailer
    (`meta.commit.coauthor` set) when the trailer is not read off the task's
    session record, else None: said when the usage ledger named the model, with
    why the record did not, and when neither names one, so a commit without the
    trailer says why rather than leaving the reader to wonder whether the line
    was dropped."""
    if basis == SESSION_BASIS or _scoped_commit.coauthor_of(manifest) is None:
        return None
    where = " at %s" % (ledger,) if ledger else " (unreadable)"
    since = task.get("startedAt") or "no start recorded"
    if models:
        return ("co-author trailer read from the usage ledger%s: %s's writer "
                "session record for its start (%s) names no model, and the "
                "ledger keeps hours, so an earlier start of the same hour can "
                "be read as this one" % (where, task.get("id"), since))
    return ("no co-author trailer: neither %s's writer session record for its "
            "start (%s) nor the usage ledger%s records a model for its "
            "executor, and the plan's `meta.commit.coauthor` line is never "
            "written in its place" % (task.get("id"), since, where))


# --- the commit ---------------------------------------------------------------
def message_parts(task_id, subject, manifest, models=()):
    """`(header, coauthor)` of a task commit: the conventional header as a
    `(lead, subject)` pair, which the commit builders fit, and the
    co-author paragraph naming `models` - the ids `writer_models` read for
    the task's current start - when the plan asks for one, else None
    (`_scoped_commit.task_coauthor`).

    The paragraphs are `_scoped_commit.commit_message`'s, with the executor's
    filed `claims` between them: a repository hook that asks a Bash command for a
    `claims:` block never sees a commit the plugin makes through its own `git
    commit` subprocess, so the block the executor filed is what reaches the
    message instead. A return without one gives the message it always did - the
    plugin has no ground to require a block a project may not ask for.

    THE TYPE IS THE MANIFEST'S AND THE SCOPE IS THE TASK ID, which is the shape
    `execute-task.md` step 4c already prescribes and the shape `/audit:doctor`
    and every reader of a log expects of implementation work. Its two siblings fix
    both halves to literals instead, because their whole point is to be tellable
    apart from a task commit at a glance; this is the class they are being told
    apart FROM.
    """
    block = ((manifest or {}).get("meta") or {}).get("commit")
    block = block if isinstance(block, dict) else {}
    ctype = block.get("type")
    ctype = ctype if isinstance(ctype, str) and ctype.strip() \
        else DEFAULT_COMMIT_TYPE
    header = ("%s(%s): %s - " % (ctype.strip(), task_id, SUBJECT_LEAD),
              subject or DEFAULT_SUBJECT)
    return header, _scoped_commit.task_coauthor(manifest, models)


def filing_rows(project, config=None):
    """The journal's full read, which the checked read compares a filed return
    against, or None when it cannot be read - the read then goes on unchecked
    and says so, rather than refusing every commit over a journal fault."""
    try:
        return _journal_io.read_all(project, config)
    except Exception:
        return None


def claims_from_return(manifest_path, project, task, rows):
    """`(claims, refusal)` - the `claims` text of the executor's return for
    `task`'s current start - the writer's record on the task, else a return
    file filed under THIS manifest's evidence directory before the record
    existed (`_filed_returns.executor_return`) - or None. A return that will
    not parse is a refusal, never an absence, and so is one edited after its
    row recorded it: `rows` is `filing_rows`' answer, and the read is the
    checked one."""
    proj, cfg = _evidence_io.project_config_for(manifest_path, project)
    claims, problem = _filed_returns.claims_from_return(
        _evidence_io.evidence_dir(proj, cfg), task, rows, project)
    if problem:
        return None, ("the executor's return %s - nothing was committed, "
                      "because a commit that dropped its claims would read as "
                      "one whose return carried none" % (problem,))
    return claims, None


# The claims line of a commit whose claims came from a return FILE filed under
# the start before the writer's claim became a record on the task: nothing
# bound such a file to a graded tree, and the line says that rather than "no
# record" over claims the commit carries.
LEGACY_CLAIMS_LINE = (
    "the claims carried are a return file's, filed under this start before "
    "the writer's claim record existed - not compared with a graded digest")


def review_binding(manifest_path, project, task, rows):
    """`(line, refusal)` - which writer's record the reviewer return for
    `task`'s current start reviewed (`_filed_returns.review_record_binding`):
    the reviewer's record on the task, else a return file an older plugin
    filed under THIS manifest's evidence directory
    (`_filed_returns.reviewer_return`, which sets a review of an older writer
    round aside, so the commit binds none - the line then says so). No
    reviewer return is `(None, None)`: nothing to compare. One that will not
    parse, or was edited after its row recorded it, is a refusal."""
    proj, cfg = _evidence_io.project_config_for(manifest_path, project)
    _where, body, problem, unchecked = _filed_returns.reviewer_return(
        _evidence_io.evidence_dir(proj, cfg), task, rows, project)
    if problem:
        return None, "the reviewer's return %s" % (problem,)
    if body is None:
        return unchecked, None
    return _filed_returns.review_record_binding(task, body)[1], None


def executor_return(manifest_path, project, task, rows):
    """`(body, refusal, unchecked)` - the executor's return for `task`'s current
    start (`_filed_returns.executor_return`: the writer's record, else a return
    file filed under THIS manifest's evidence directory before the record
    existed), or None when there is neither. A return that will not parse, or
    one edited after its row recorded it, is a refusal, never an absence;
    `unchecked` is the note a return read with no row to compare it against
    carries, else None."""
    proj, cfg = _evidence_io.project_config_for(manifest_path, project)
    _where, body, problem, unchecked = _filed_returns.executor_return(
        _evidence_io.evidence_dir(proj, cfg), task, rows, project)
    if problem:
        return None, ("the executor's return %s - nothing was committed"
                      % (problem,)), None
    return body, None, unchecked


def record_row(project, task_id, phase_id, nonce, config=None):
    """Anchor the commit in the trail. Returns the file the row landed in, or False.

    WRITTEN BEFORE THE COMMIT AND CARRIED BY IT, so it names the commit by
    `nonce`, the value of the commit's `Audit-Row` trailer: the SHA does not
    exist yet, and a row inside a commit cannot hold the hash of that commit.

    A ROW BEFORE `/audit:task done` RUNS, which is what it is for. The durable
    record of a task commit is `task.commit` in the plan, written by that verb
    afterwards - so between this commit and that write there is a commit nothing
    points at, and a run that dies in the gap leaves one for ever. This row closes
    the gap and is redundant the moment the verb runs, which is the right
    direction for a record to be redundant in.

    FAIL-SOFT, `_journal_io.append`'s own contract: a commit that HAPPENED must
    not be reported as not having happened because the trail could not be written.

    `append_from_cli`, NOT `append`: this command is run from Bash, and an append
    no writer claims is reported by `guard-bash-writes` as a shell write into the
    append-only trail on the next Bash command.
    """
    config = _journal_io.load_config(project) if config is None else config
    return _journal_io.append_from_cli(project, {
        "action": ACTION_TASK_COMMITTED,
        "actor": {"sessionId": _journal_io.env_session_id(),
                  "via": "commit-task-work"},
        "target": str(task_id),
        "summary": "%s's work was committed as the commit carrying `%s` - the "
                   "files the task declares, the phase's manifest file and the "
                   "records beside them"
                   % (task_id, _scoped_commit.row_trailer(nonce)),
        "details": {_invariants.NONCE_KEY: nonce, "taskId": str(task_id),
                    "phaseId": str(phase_id)},
    }, config=config)


# --- cli ----------------------------------------------------------------------
def build_parser():
    """The argument parser, separated so a case can read the option table."""
    parser = argparse.ArgumentParser(
        prog="commit-task-work.py", add_help=True, allow_abbrev=False,
        description="Commit one task's work, staging what that task declares "
                    "and refusing the rest - or, with --state, a phase's record "
                    "and none of its work.")
    parser.add_argument("manifest")
    parser.add_argument("task", metavar="id",
                        help="the task to commit, or with --state the phase")
    parser.add_argument("--state", action="store_true",
                        help="commit the phase's record - its manifest file, "
                             "the index, the journal and the filed returns - "
                             "and never a task's files")
    parser.add_argument("--takeover", action="store_true",
                        help="with --state: take the index lock from a holder "
                             "a human has confirmed is dead")
    parser.add_argument("--project", default=None,
                        help="the directory holding .claude/ and the records "
                             "(default: the project the manifest is in - "
                             "its git toplevel, or the nearest .claude/ "
                             "outside its docs/audit directory)")
    parser.add_argument("--subject", default=None,
                        help="the commit subject after the conventional prefix; "
                             "say what the task did")
    parser.add_argument("--override-verdict", default=None, dest="override",
                        metavar="REASON",
                        help="commit even though the task's newest gate verdict "
                             "does not bind this work; the reason is written to "
                             "the journal with the commit")
    parser.add_argument("--commit-timeout", type=float, default=None,
                        dest="commit_timeout", metavar="SECONDS",
                        help="how long `git commit` - and the pre-commit hook "
                             "it runs - may take before its whole process "
                             "group is killed (default: the config's "
                             "executor.commitSeconds, else the built-in limit)")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return _claude_home.attach_usage_hint(parser)


def commit_work(manifest, phase, task, manifest_path, project, git_root,
                subject=None, config=None, override=None, commit_timeout=None):
    """`(exitCode, answer)` - do the thing and say what happened. Prints nothing.

    A PAIR RATHER THAN AN EXIT CODE, for `run-test-gate.run_gate`'s reason: a
    function that returned only a verdict could not be exercised without a
    terminal around it, and every branch below is a branch a case has to reach.

    `answer` is `_scoped_commit.answer`'s shape plus `verdict`, the
    `verdict_binding` this commit was decided under (None when it never got that
    far) and `overridden`, whether it was committed over that verdict.

    `commit_timeout` is the seconds `git commit` may run, hooks included, before
    its process group is killed; None is `_scoped_commit.COMMIT_SECONDS`.
    """
    config = _journal_io.load_config(project) if config is None else config
    code, answer = _commit_work(manifest, phase, task, manifest_path, project,
                                git_root, subject, config, override,
                                commit_timeout)
    answer.setdefault("verdict", None)
    answer.setdefault("overridden", False)
    answer.setdefault("attempt", None)
    answer.setdefault("bugLinks", [])
    answer.setdefault("indexRows", [])
    return code, answer


def work_names(task, project, git_root, work):
    """The task's declared work in the plan's own spelling
    (`_scoped_commit.declared_work`), narrowed to the git-root paths in `work` -
    the allow-list's own reading of which declared entries are records."""
    return [name for name, rel in _scoped_commit.declared_work(task, project,
                                                               git_root)
            if rel in work]


def earlier_attempt(plan, task, project, git_root, journal_rows, work):
    """`(shas, why)` - the commits of the task's attempt that already changed
    its declared work (`work`, git-root paths), newest first, each once: the
    one span reader's answer (`_scoped_commit.attempt_span`) from the start head
    the journal recorded, with no softer bound. `shas` is None - cannot tell -
    when git would not answer or the start head is off HEAD's history, and
    `why` then says which. The commit asks it only when it is refusing already
    (no declared change pending), and the refusal carries `why`."""
    touched, why = _scoped_commit.attempt_span(
        git_root, project, plan, task, work_names(task, project, git_root, work),
        _scoped_commit.start_head_of(journal_rows, task))
    if touched is None:
        return None, why
    shas = []
    for _path, sha in touched:
        if sha not in shas:
            shas.append(sha)
    return shas, why


def _commit_work(manifest, phase, task, manifest_path, project, git_root,
                 subject, config, override, commit_timeout=None):
    targets = stage_targets(manifest, phase, task, manifest_path, project,
                            git_root, config=config)
    allowed, skipped = targets["paths"], targets["skipped"]
    task_id, phase_id = str(task.get("id")), str(phase.get("id"))

    # A TASK COMMIT CARRIES A RUNNING ATTEMPT'S WORK, so a task that is pending,
    # blocked or cancelled has none to carry: a never-started task has no start
    # record to tell its change from anyone's, and a restart `start` refused
    # leaves the task pending with the first attempt's record, under which a
    # change written since reads as this attempt's. Refused here, before
    # anything is read or staged; the plan's own record still commits through
    # `--state`, which this does not touch. `done` with NO commit recorded is
    # let through: the older close order wrote the status before the commit,
    # and that order's commit is the attempt's last act. `done` WITH a commit
    # is a task already closed against it - its start record went with the
    # close, so a change in its files now would be dated by mtime against a
    # start long past and swept in as its work.
    status = task.get("status")
    if status == "done" and task.get("commit"):
        return E_FAIL, _scoped_commit.answer(skipped, refused=(
            "%s is done, closed against commit %s - it has no attempt left to "
            "commit, and a change in its files now is not that attempt's. "
            "Work it still owes is a new task (/audit:task add), or the task "
            "reopened and started again (/audit:task reopen %s --reason "
            "'its work is not all committed', then /audit:task start %s); the "
            "plan's "
            "record alone commits with --state"
            % (task_id, str(task.get("commit"))[:12], task_id, task_id)),
            kind="done-closed")
    if status not in ("in_progress", "done"):
        return E_FAIL, _scoped_commit.answer(skipped, refused=(
            "%s is %s, not in_progress - a task commit carries a running "
            "attempt's work, and none is running. /audit:task start %s first "
            "(its refusal, if it gives one, names whose change is in the way), "
            "or commit the plan's record alone with --state"
            % (task_id, status, task_id)), kind="not-running")

    # BEFORE STAGING, so a refusal leaves the git index exactly as it was found.
    foreign, why = _scoped_commit.foreign_staged(git_root, allowed)
    if why:
        return E_FAIL, _scoped_commit.answer(skipped, refused=why,
                                             kind="unreadable-status")
    refusal = foreign_refusal(foreign, targets)
    if refusal:
        return E_FAIL, _scoped_commit.answer(skipped, foreign=foreign,
                                             refused=refusal,
                                             kind="foreign-staged")
    # AHEAD OF BOTH DO-NOTHING ANSWERS: `git status` does not list an ignored
    # file, so an ignored declared file alone would otherwise read as "nothing
    # uncommitted" over work that is sitting right there.
    refusal = ignored_refusal(targets["ignored"], targets["ignoredRecords"])
    if refusal:
        return E_FAIL, _scoped_commit.answer(skipped, refused=refusal,
                                             kind="ignored-declared")
    if not allowed:
        return E_OK, _scoped_commit.answer(skipped, quiet=NOTHING_TO_STAGE)

    # DECIDED BEFORE ANYTHING IS STAGED. The do-nothing answer is reached from
    # here with the git index untouched, so declining costs nothing and undoes
    # nothing.
    pending, why = _scoped_commit.uncommitted(git_root, allowed)
    if why:
        return E_FAIL, _scoped_commit.answer(skipped, refused=why,
                                             kind="unreadable-status")
    if not pending:
        return E_OK, _scoped_commit.answer(skipped, quiet=NOTHING_UNCOMMITTED)

    # THE COMMITTED PAIR, still before staging: what the shard needs of the
    # index rides with it, so the plan HEAD records validates. A row the working
    # index lacks as well is refused: the working plan is broken there and
    # `reindex` is its repair, not this commit.
    carry = decided_carry(phase, manifest_path, git_root)
    refusal = _scoped_commit.unheld_rows_refusal((carry or {}).get("unheld"))
    if refusal:
        answer = _scoped_commit.answer(skipped, refused=refusal,
                                       kind="unheld-index-rows")
        answer["indexRows"] = [list(row) for row in carry["unheld"]]
        return E_FAIL, answer

    # WHAT THE CLOSE STANDS ON, still before staging: the records alone are
    # pending often enough - the filed return itself is one - so a commit of
    # them with no declared file changed, or over a `tests.add` file never
    # written, would read as the task's finished work, whatever the return
    # calls its red-first. A task whose answer was that nothing needed to
    # change closes through `done --no-change`, which never comes here.
    journal_rows = filing_rows(project, config)
    executor, why, unchecked = executor_return(manifest_path, project, task,
                                               journal_rows)
    if why:
        return E_FAIL, _scoped_commit.answer(skipped, refused=why,
                                             kind="return-unread")
    if unchecked:
        skipped = skipped + ["the executor's return: %s" % (unchecked,)]
    # KEYED ON WHAT THE TASK DECLARES, not on what git could stage: a task
    # whose work is a NEW file declares a path that a tree which never ran it
    # does not hold, so `declared` is empty there and a refusal asked of it
    # would let records alone through. Only a task whose every declared entry
    # is a record has no work whose change could be asked for, so for it the
    # question stays the `not-attempted` one rather than refusing it always.
    changed = any(_scoped_commit.under_any(p, targets["declared"])
                  for p in pending)
    # ONLY WHEN THE REFUSAL IS COMING: the work may already sit in an earlier
    # commit since the start, and then the repair is `done --commit`, which the
    # refusal can name only if it was told.
    earlier, earlier_why = None, ""
    if not changed and targets["work"]:
        earlier, earlier_why = earlier_attempt(manifest, task, project, git_root,
                                               journal_rows, targets["work"])
    refusal = _scoped_commit.close_evidence_refusal(
        task, project, executor, changed,
        declared=work_names(task, project, git_root, targets["work"]),
        tree=project, any_red_first=bool(targets["work"]),
        earlier=earlier, earlier_why=earlier_why)
    if refusal:
        records_only, absent = _scoped_commit.close_evidence_causes(
            task, project, executor, changed, bool(targets["work"]))
        return E_FAIL, _scoped_commit.answer(
            skipped, refused="%s. Nothing was staged" % (refusal,),
            kind="close-evidence",
            close_evidence=([_scoped_commit.CLOSE_EVIDENCE_CAUSES[0]]
                            if records_only else [])
            + ([_scoped_commit.CLOSE_EVIDENCE_CAUSES[1]] if absent else []))

    # THE ATTEMPT, still before staging: older dirt in a declared file and a
    # change nobody declares are both refused with nothing to undo.
    refusal, notes, attribution = attempt_refusal(
        manifest, task, project, git_root, config, targets, pending,
        mpath=manifest_path)
    skipped = skipped + notes
    if refusal:
        answer = _scoped_commit.answer(skipped, refused=refusal, kind="attempt")
        answer["attempt"] = attribution
        return E_FAIL, answer

    # THE VERDICT, still before staging: a refusal here has nothing to undo.
    verdict = verdict_binding(manifest_path, phase, task, project, config=config,
                              manifest=manifest)
    skipped = skipped + list(verdict.get("notes") or [])
    overriding = verdict["state"] == "refused" and override is not None
    if verdict["state"] == "refused" and not overriding:
        answer = _scoped_commit.answer(skipped, refused=(
            "%s. `--override-verdict <reason>` commits anyway and records the "
            "reason in the journal" % (verdict["sentence"],)), kind="verdict")
        answer["verdict"] = verdict
        return E_FAIL, answer
    if overriding and not _journal_io.enabled(config):
        answer = _scoped_commit.answer(skipped, refused=(
            "`--override-verdict` was given and journal.enabled is false, so the "
            "override would be recorded nowhere - an override nobody can find "
            "afterwards is a gate quietly removed. The verdict: %s"
            % (verdict["sentence"],)), kind="verdict")
        answer["verdict"] = verdict
        return E_FAIL, answer
    if verdict["state"] == "no-gate":
        skipped = skipped + [verdict["sentence"]]
    # THE WRITER'S CLAIMS AGAINST THE VERDICT, still before staging: the claims
    # this commit carries are the record's, and the record must be about the
    # tree the gate graded - a record of an earlier round, stamped on bytes a
    # fix round has since replaced, is refused rather than committed as the
    # account of this work. Every other answer is said, never silent.
    refusal, claim_line, bound = _filed_returns.record_verdict_binding(
        task, verdict, _vb.declared_digest_of(project, manifest_path, config),
        _tree_stamp.declared_scope)
    if refusal:
        answer = _scoped_commit.answer(skipped, refused=(
            "%s. Nothing was staged" % (refusal,)), kind="verdict")
        answer["verdict"] = verdict
        return E_FAIL, answer
    # THE VERDICT'S TRAILERS, from that same answer and still before staging: the
    # run the binding bound, or the one an override goes over - never another.
    trailers, why = _commit_trail.verdict_trailers(
        task_id, verdict.get("row") if verdict["state"] == "bound" or overriding
        else None, override if overriding else None)
    trailers = list(trailers or []) + predecessor_trailer(attribution)
    if why:
        answer = _scoped_commit.answer(skipped, refused=(
            "%s. Nothing was staged" % (why,)), kind="trailer")
        answer["verdict"] = verdict
        return E_FAIL, answer
    # The executor's return for the task's current start - the writer's record,
    # else a return file filed before the record existed - for its `claims`.
    # Still before staging: a return that is there and will not parse refuses
    # with nothing to undo, rather than committing as if none was filed.
    claims, why = claims_from_return(manifest_path, project, task,
                                     journal_rows)
    if why:
        return E_FAIL, _scoped_commit.answer(skipped, refused=why,
                                             kind="return-unread")
    if claims is not None and _filed_returns.writer_record(task) is None:
        claim_line = LEGACY_CLAIMS_LINE
    # THE REVIEW IS OF THE RECORD IT NAMES, still before staging: a review of a
    # round the writer has since replaced is not a judgement of these claims,
    # so the reader sets it aside and the line says the commit binds none.
    review_line, why = review_binding(manifest_path, project, task, journal_rows)
    if why:
        answer = _scoped_commit.answer(skipped, refused=(
            "%s. Nothing was staged" % (why,)), kind="return-unread")
        answer["verdict"] = verdict
        return E_FAIL, answer
    # The model the writer's session record names for this start, else the
    # ledger's reading: the co-author trailer's only sources, the note says
    # which one named it.
    models, basis, ledger = writer_models(project, config, task)
    note = coauthor_note(manifest, task, models, ledger, basis)
    skipped = skipped + ([note] if note else [])
    # The part of the index the phase owns, when its shard moved it: built by
    # `stage_and_commit` from the parent it commits onto, not from this read;
    # and the shard at the bytes that part was derived from.
    kept_bugs = []
    carrying, blobs = with_index(git_root, targets, carry, kept_bugs)

    def rows(nonce):
        """The rows naming this commit, written before it: the anchor, and the
        override's when there is one - which the commit REQUIRES, so a failed
        one refuses before anything is staged."""
        anchor = record_row(project, task_id, phase_id, nonce, config=config)
        files = [anchor] if anchor else []
        if not overriding:
            return files, ""
        recorded = override_row(project, task_id, phase_id, nonce, verdict,
                                override, config=config)
        if not recorded:
            return files, (
                "the journal row recording the override could NOT be written, "
                "so this commit would go over its gate with nothing in the "
                "trail saying so - nothing was committed. The verdict: %s"
                % (verdict["sentence"],))
        return files + [recorded], ""

    done = _scoped_commit.commit_with_rows(
        git_root, carrying["paths"], carrying["kinds"],
        _scoped_commit.commit_message(
            *message_parts(task_id, subject, manifest, models), claims=claims,
            trailers=trailers),
        lambda paths: foreign_refusal(paths, targets), rows,
        lambda nonce, why: _scoped_commit.withdraw(
            project, config, nonce, "commit-task-work",
            {"taskId": task_id, "phaseId": phase_id}, why), blobs=blobs,
        commit_timeout=commit_timeout)
    needs = carry.get("needs") if carry and carry["rel"] in blobs else {}
    if not done["committed"]:
        answer = _scoped_commit.answer(skipped, staged=done["staged"],
                                       foreign=done["foreign"],
                                       refused=done["refused"], done=done)
        answer["verdict"] = verdict
        return E_FAIL, answer
    sha = done["sha"]
    if sha and done["refused"]:
        # Committed on a HEAD that moved underneath: the SHA is reported and
        # nothing is undone, with the exit code saying it needs a look.
        answer = _scoped_commit.answer(skipped, committed=True, commit=sha,
                                       staged=done["staged"],
                                       refused=done["refused"],
                                       journalled=done["journalled"], done=done)
        answer["verdict"] = verdict
        answer["overridden"] = overriding
        return E_FAIL, answer
    if not sha:
        # The commit exists and this process cannot name it. A failure rather than
        # a success with a blank field: `/audit:task done` needs the SHA, and a
        # caller told "committed" with nothing to pass it would close the task
        # against no commit at all.
        return E_FAIL, _scoped_commit.answer(
            skipped, committed=True, staged=done["staged"],
            journalled=done["journalled"], done=done,
            refused="%s, so nothing can name it to `/audit:task done`"
                    % (done["refused"],), kind="committed-refused")

    answer = _scoped_commit.answer(skipped, committed=True, commit=sha,
                                   staged=done["staged"],
                                   journalled=done["journalled"], done=done)
    answer["verdict"] = verdict
    answer["overridden"] = overriding
    # What the claims paragraph stands on, said for every commit: a record
    # bound, one not compared, or no record for the start at all.
    answer["claims"] = claim_line
    if review_line:
        answer["review"] = review_line
    answer.update(needs_fields(without_kept(needs, kept_bugs)))
    return E_OK, answer


def needs_fields(needs):
    """The answer's account of what the index carried, as read against HEAD
    when the commit was decided: `bugLinks`, `indexRows` (added) and
    `indexDropped` as lists, `indexStub` the stub keys mirrored - all empty
    when it rode for nothing."""
    needs = needs or {}
    return {"bugLinks": [list(link) for link in needs.get("bugLinks") or []],
            "indexRows": [list(row) for row in needs.get("rows") or []],
            "indexDropped": [list(row) for row in needs.get("dropped") or []],
            "indexStub": list(needs.get("stub") or [])}


# --- the state commit: the record of a run, never its work ----------------------
# A FIXED LITERAL SEPARATES THIS FROM A TASK COMMIT, and it is not decoration. A
# task commit's type comes from `meta.commit.type`, which a manifest may set to
# anything -- so the separator has to be something nothing in the manifest can
# reach, and `git log --grep audit-state` then tells the two apart for ever.
#
# THE LITERAL IS THE SCOPE, NOT THE TYPE: a literal in the TYPE position is an
# unknown conventional-commit type, and a repository with husky+commitlint
# rejects the commit AFTER the files are staged. `chore` is in commitlint's
# default type-enum, and the scope is where `meta.commit.type` cannot reach.
# `_invariants.STATE_HEADER` is the same spelling, which the readers check a
# carrier by; a case pins the two equal. The names are the ones
# `_deps.commit_spelling_drift` derives a governance writer by, so the guide's
# paragraph about this commit is checked against them.
COMMIT_TYPE = "chore"
COMMIT_SCOPE = "audit-state"
STATE_DEFAULT_SUBJECT = "the record of a run, without the work it ran on"
# THE SUBJECT OPENS WITH A FIXED LOWERCASE WORD, ahead of `--subject`, for
# `SUBJECT_LEAD`'s reason: commitlint's default `subject-case` refuses a subject
# that IS sentence-case, start-case, pascal-case or upper-case, and each is
# computed by a transform that capitalises the first character - so a subject
# whose first character is a lowercase letter cannot equal any of them. It is not
# read from `meta.commit`: that block records nothing about which commitlint
# rules a repository configures. The phase id stays uppercase, one word further
# in, where `git log` still finds it.
STATE_SUBJECT_LEAD = "phase"

# The do-nothing answer of a state commit.
STATE_NOTHING_UNCOMMITTED = ("nothing uncommitted: the phase's manifest file, "
                             "the index, the journal and the filed returns are "
                             "already in git. No commit was made, because an "
                             "empty one records nothing and buries the ones "
                             "that do.")


def state_header(phase_id, subject):
    """The `(lead, subject)` header of a state commit; the commit builders fit
    it to commitlint's default `header-max-length`
    (`_scoped_commit.header_line`)."""
    return ("%s(%s): %s %s - " % (COMMIT_TYPE, COMMIT_SCOPE, STATE_SUBJECT_LEAD,
                                  phase_id),
            subject or STATE_DEFAULT_SUBJECT)


def state_targets(phase, manifest_path, project, git_root, config=None):
    """`{"paths", "skipped", "kinds"}` - a state commit's allow-list for THIS
    phase, resolved, before the index: the phase's manifest file, the journal
    directory and the filed returns' folder, each existing and inside the git
    root.

    THE LIST IS THE SAFETY PROPERTY. Nothing downstream widens it but the index
    (`state_index`) and the row naming the commit - so a file a task owns has no
    route into the commit even while it sits modified in the working tree.
    A skip is REPORTED and never silent. A record directory whose absence is
    ordinary is not a skip (`absent_is_normal`): a journal that is on, which
    the row this commit writes creates, and a returns' folder, which only a
    filed return creates.
    """
    config = _journal_io.load_config(project) if config is None else config
    _index_abs, phase_file_abs = _invariants.manifest_files(manifest_path, phase)
    wanted = [(MANIFEST_LABEL, phase_file_abs)] + _record_places(project,
                                                                 config)
    paths, skipped = [], []
    for label, absolute in wanted:
        rel = _invariants._rel(absolute, git_root)
        if rel is None:
            skipped.append("%s lives outside the git root, so it cannot be "
                           "committed - proceeding without it" % (label,))
            continue
        if not os.path.exists(absolute):
            if not absent_is_normal(label, config):
                skipped.append("%s does not exist yet, so there is nothing of it "
                               "to stage" % (label,))
            continue
        if rel not in paths:
            paths.append(rel)
    kinds = _scoped_commit.classify(git_root, [(rel, True) for rel in paths])
    # A directory `classify` leaves unclassified holds no file git would
    # commit, and as a pathspec it would fail the whole commit.
    for rel in [p for p in paths if p not in kinds]:
        skipped.append("%s is a directory holding no file git would commit, so "
                       "there is nothing of it to stage" % (rel,))
    return {"paths": [p for p in paths if p in kinds], "skipped": skipped,
            "kinds": kinds}


# --- which index a state commit carries -----------------------------------------
# `/audit:task add` writes a task into its phase's shard and its files into the
# index; `/audit:phase add` writes a stub into the index and a new shard beside
# it. A state commit carries the WHOLE working index only when the plan it then
# records validates: no reference the index makes is held only by a shard this
# commit leaves uncommitted, and no row a committed shard still declares is
# dropped. This phase's own shard counts as committed - it is in this commit.
def _shard_at_head(git_root, rel):
    """The shard as HEAD holds it, parsed, or None when HEAD holds none."""
    code, out, _err = _scoped_commit.run_git(git_root, ["show", "HEAD:%s" % rel])
    if code != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def _changed_shards(git_root, rels):
    """The shard paths git reports as differing from HEAD (modified, added or
    untracked), or None when git would not say - then every shard is read."""
    if not rels:
        return set()
    code, out, _err = _scoped_commit.run_git(
        git_root, ["status", "--porcelain", "--untracked-files=all", "--"] + rels)
    if code != 0:
        return None
    return set(line[3:].strip().strip('"') for line in out.splitlines()
               if len(line) > 3)


def _task_ids(doc):
    return set(t.get("id") for t in ((doc or {}).get("tasks") or [])
               if isinstance(t, dict) and t.get("id"))


def committed_shards(git_root, manifest_path, index_doc, own_rel=None):
    """[(stub, shardRel, now, committed)] - each shard the index names that is
    on disk, as the working tree holds it and as git will hold it once this
    commit lands: HEAD's copy (None when HEAD holds none), or the working copy
    for `own_rel`, the shard this commit carries.

    ONE `git status` over every shard, and a `git show` only for the ones it
    names: an unchanged shard IS its committed copy, and this runs under the
    index lock, where a read per phase would make every state commit wait on the
    size of the whole plan rather than on the change.
    """
    if not isinstance(index_doc, dict):
        return []
    base = os.path.dirname(os.path.abspath(manifest_path))
    stubs = []
    for stub in index_doc.get("phases") or []:
        if not isinstance(stub, dict) or not stub.get("shard"):
            continue
        path = os.path.join(base, stub["shard"])
        rel = os.path.relpath(path, git_root).replace(os.sep, "/")
        try:
            with open(path, encoding="utf-8") as fh:
                now = json.load(fh)
        except (OSError, ValueError):
            continue               # a shard that is not there is the validator's
        stubs.append((stub, rel, now))
    changed = _changed_shards(git_root, [rel for _s, rel, _n in stubs])
    return [(stub, rel, now,
             now if rel == own_rel or (changed is not None and rel not in changed)
             else _shard_at_head(git_root, rel))
            for stub, rel, now in stubs]


def ahead_of_shards(index_doc, shards):
    """[(reference, shardRel)] - what the index would record that only an
    UNCOMMITTED shard supports, each with the shard to commit first."""
    if not isinstance(index_doc, dict):
        return []
    ahead, now_ids, held_ids = [], {}, {}
    for stub, rel, now, held in shards:
        for tid in _task_ids(now):
            now_ids[tid] = rel
        if held is None:
            ahead.append(("phase %s" % (stub.get("id"),), rel))
            continue
        held_ids.update((tid, rel) for tid in _task_ids(held))
    for path_key, ids in sorted((index_doc.get("fileIndex") or {}).items()):
        for tid in ids if isinstance(ids, list) else []:
            if tid in now_ids and tid not in held_ids:
                ahead.append(("task %s (fileIndex %r)" % (tid, path_key),
                              now_ids[tid]))
    for bug in index_doc.get("bugs") or []:
        tid = bug.get("taskId") if isinstance(bug, dict) else None
        if tid in now_ids and tid not in held_ids:
            ahead.append(("task %s (%s's fix)" % (tid, bug.get("id")),
                          now_ids[tid]))
    return ahead


def rows_dropped(head_index, index_doc, shards):
    """[(rows, shardRel)] - the fileIndex rows a committed shard still needs
    that `index_doc` would no longer carry, per shard. Only rows the index HEAD
    holds are counted, so a gap HEAD already had is not charged to this
    commit."""
    if not isinstance(index_doc, dict) or not isinstance(head_index, dict):
        return []
    found = []
    for _stub, rel, _now, held in shards:
        if not isinstance(held, dict):
            continue
        before = _scoped_commit.index_rows_owed(head_index, held)
        rows = [row for row in _scoped_commit.index_rows_owed(index_doc, held)
                if row not in before]
        if rows:
            found.append((rows, rel))
    return found


def state_index(phase, manifest_path, git_root, carry):
    """`(mode, build, notes)` - which index a state commit carries: `"whole"`
    (the working index), `"needs"` (the parent's) or None (nothing of it), and
    in both modes the part this phase owns derived from its shard
    (`_invariants.owned_index`) - so a stamp written into the shard always
    reaches the stub it mirrors. `build` is the builder `stage_and_commit`
    runs against the parent the commit is made on. `notes` name what was left
    in the working tree and why, so a reader is told rather than finding a
    dirty index afterwards.
    """
    if not carry or carry.get("now") is None:
        return None, None, []
    _changes, whole = _invariants.owned_index(
        carry["now"], carry["now"], carry["body"],
        _invariants.json_at(git_root, "HEAD", carry["shardRel"]),
        carry["phaseId"])
    if whole is None or whole == carry.get("head"):
        return None, None, []
    _index_abs, phase_file_abs = _invariants.manifest_files(manifest_path, phase)
    shards = committed_shards(git_root, manifest_path, whole,
                              own_rel=_invariants._rel(phase_file_abs, git_root))
    ahead = ahead_of_shards(whole, shards)
    dropped = rows_dropped(carry.get("head"), whole, shards)
    if not ahead and not dropped:
        return "whole", _scoped_commit.blob_builder(git_root, carry,
                                                    base=carry["now"]), []
    why = []
    if ahead:
        why.append("it names %s, which the shard committed at HEAD does not "
                   "hold yet - commit %s first"
                   % ("; ".join(what for what, _rel in ahead),
                      ", ".join(sorted(set(rel for _what, rel in ahead)))))
    if dropped:
        why.append("it no longer carries %s, which the shard committed at HEAD "
                   "still declares - commit the change to %s that stops "
                   "declaring it first, or restore the row (audit-task.py "
                   "reindex)"
                   % ("; ".join(_scoped_commit.rows_named(rows)
                                for rows, _r in dropped),
                      ", ".join(rel for _rows, rel in dropped)))
    left = ("the rest of the manifest index stays uncommitted in the working "
            "tree: %s" % ("; and ".join(why),))
    if carry.get("doc") is None:
        return None, None, [left]
    return "needs", newer_bugs_kept(git_root, carry), [left]


def record_state_row(project, phase_id, nonce, config=None):
    """Anchor a state commit in the trail. Returns the file the row landed in,
    or False.

    WRITTEN BEFORE THE COMMIT AND CARRIED BY IT, keyed by `nonce`, the commit's
    `Audit-Row` trailer - the SHA does not exist yet.

    THE TARGET IS THE FILED RETURNS' FOLDER, the record directory the commit
    stages beside the plan and the journal, AND DELIBERATELY NOT THE PHASE'S
    MANIFEST FILE: `_invariants._recorded_states` reads every row naming that
    file as a WRITE to it, and this row records a commit, not an edit. Redacted
    through `repo_relative_or_token`, so an evidence directory configured
    outside the repository writes no absolute path into a file that goes to a
    client. Fail-soft, and `append_from_cli` because this runs from Bash.
    """
    config = _journal_io.load_config(project) if config is None else config
    target = _journal_io.repo_relative_or_token(
        project, _evidence_io.returns_dir(project, config))
    return _journal_io.append_from_cli(project, {
        "action": _invariants.ACTION_STATE_COMMITTED,
        "actor": {"sessionId": _journal_io.env_session_id(),
                  "via": "commit-task-work"},
        "target": target,
        "summary": "audit state for %s committed as the commit carrying "
                   "`%s` - the record of a run with none of its work"
                   % (phase_id, _scoped_commit.row_trailer(nonce)),
        "details": {_invariants.NONCE_KEY: nonce, "phaseId": str(phase_id)},
    }, config=config)


def commit_state(manifest, phase, manifest_path, project, git_root, subject=None,
                 config=None, commit_timeout=None):
    """`(exitCode, answer)` - a state commit made, or why not. Prints nothing.

    `answer` is `_scoped_commit.answer`'s shape plus `needs_fields`,
    `indexCarried` - `"whole"`, `"needs"` or None - and `indexLeft`, the
    sentences naming what of the index stayed uncommitted and why, for a
    caller to print beside the commit it reports (they are among `skipped`
    too, but a caller printing a stamp as committed must not have to pick
    them out of every degraded line).

    `commit_timeout` is `commit_work`'s: the seconds `git commit` may run.
    """
    config = _journal_io.load_config(project) if config is None else config
    code, answer = _commit_state(manifest, phase, manifest_path, project,
                                 git_root, subject, config, commit_timeout)
    return code, state_answer(answer)


def state_answer(answer):
    """`answer` with every field `commit_state` documents, each one the
    answer does not set at its empty value - the one shape a state commit
    answers in, a refusal before the commit was decided included."""
    out = dict(answer)
    for key, value in needs_fields(None).items():
        out.setdefault(key, value)
    out.setdefault("indexCarried", None)
    out.setdefault("indexRows", [])
    out.setdefault("indexLeft", [])
    return out


def _commit_state(manifest, phase, manifest_path, project, git_root, subject,
                  config, commit_timeout=None):
    targets = state_targets(phase, manifest_path, project, git_root,
                            config=config)
    allowed, skipped = targets["paths"], targets["skipped"]
    phase_id = str((phase or {}).get("id"))
    carry = decided_carry(phase, manifest_path, git_root)

    # BEFORE STAGING, so a refusal leaves the git index exactly as it was found.
    # The index is not among `allowed` here: what somebody staged of it is not
    # what this commit decides to carry.
    foreign, why = _scoped_commit.foreign_staged(git_root, allowed)
    if why:
        return E_FAIL, _scoped_commit.answer(skipped, refused=why,
                                             kind="unreadable-status")
    if foreign:
        return E_FAIL, _scoped_commit.answer(
            skipped, foreign=foreign, kind="foreign-staged",
            refused="the git index already holds paths this commit may not "
                    "carry. A state commit stages the record and never the "
                    "work, so it refuses rather than sweeping them in - "
                    "unstage them and re-run")
    # AHEAD OF THE DO-NOTHING ANSWERS: `git status` does not list an ignored
    # file, so an ignored record would otherwise read as "nothing uncommitted".
    ignored = _scoped_commit.ignored_records(targets["kinds"])
    if ignored:
        return E_FAIL, _scoped_commit.answer(skipped, refused=ignored,
                                             kind="ignored-declared")
    refusal = _scoped_commit.unheld_rows_refusal((carry or {}).get("unheld"))
    if refusal:
        answer = _scoped_commit.answer(skipped, refused=refusal,
                                       kind="unheld-index-rows")
        answer["indexRows"] = [list(row) for row in carry["unheld"]]
        return E_FAIL, answer

    mode, build, notes = state_index(phase, manifest_path, git_root, carry)
    skipped = skipped + notes
    paths, kinds = list(allowed), dict(targets["kinds"])
    if mode is not None:
        rel = carry["rel"]
        paths.append(rel)
        kinds.update(_scoped_commit.classify(git_root, [(rel, True)]))
        ignored = _scoped_commit.ignored_records({rel: kinds.get(rel)})
        if ignored:
            return E_FAIL, _scoped_commit.answer(skipped, refused=ignored,
                                                 kind="ignored-declared")
    if not paths:
        return E_OK, _scoped_commit.answer(skipped,
                                           quiet=STATE_NOTHING_UNCOMMITTED)
    # The shard at the bytes the index part was derived from, and the index
    # when it rides: one read for both halves.
    blobs = _scoped_commit.paired_blobs(carry, kinds,
                                        build if mode is not None else None)

    # DECIDED BEFORE ANYTHING IS STAGED: the do-nothing answer is reached with
    # the git index untouched, so declining costs nothing and undoes nothing.
    # The index is decided by `state_index`, not by the working file's status.
    pending, why = _scoped_commit.uncommitted(
        git_root, [p for p in paths
                   if mode is None or p != carry["rel"]])
    if why:
        return E_FAIL, _scoped_commit.answer(skipped, refused=why,
                                             kind="unreadable-status")
    if not pending and mode is None:
        return E_OK, _scoped_commit.answer(skipped,
                                           quiet=STATE_NOTHING_UNCOMMITTED)

    # STAGED, READ BACK AND COMMITTED BY `_scoped_commit.commit_with_rows`: the
    # row naming the commit written first and carried, each path staged by what
    # git holds for it, the index read back against this same list, a commit
    # with the list as its pathspec, the index put back as it was found on any
    # refusal after staging, and the row withdrawn when no commit was made.
    # NO CO-AUTHOR TRAILER, whatever the plan's `meta.commit.coauthor` says: a
    # state commit carries the plan's record, which the plugin's own verbs
    # wrote, and none of a task's work, so no model is its author to name.
    done = _scoped_commit.commit_with_rows(
        git_root, paths, kinds,
        _scoped_commit.commit_message(state_header(phase_id, subject), None),
        lambda found: ("staging produced paths outside the allow-list (%s), so "
                       "nothing was committed" % (", ".join(found),)),
        lambda nonce: ([record_state_row(project, phase_id, nonce,
                                         config=config)], ""),
        lambda nonce, why: _scoped_commit.withdraw(
            project, config, nonce, "commit-task-work",
            {"phaseId": phase_id}, why), blobs=blobs,
        commit_timeout=commit_timeout)
    staged = done["staged"]
    if not done["committed"]:
        return E_FAIL, _scoped_commit.answer(skipped, staged=staged,
                                             foreign=done["foreign"],
                                             refused=done["refused"], done=done)
    sha = done["sha"]
    if sha and done["refused"]:
        # Committed on a HEAD that moved underneath: reported, never undone.
        return E_FAIL, _scoped_commit.answer(skipped, committed=True, commit=sha,
                                             staged=staged,
                                             refused=done["refused"],
                                             journalled=done["journalled"],
                                             done=done)
    if not sha:
        return E_FAIL, _scoped_commit.answer(
            skipped, committed=True, staged=staged,
            journalled=done["journalled"], done=done,
            refused="%s; the row inside it names it by `%s`"
                    % (done["refused"], _scoped_commit.row_trailer(
                        done["nonce"]) if done["nonce"] else "nothing"),
            kind="committed-refused")
    answer = _scoped_commit.answer(skipped, committed=True, commit=sha,
                                   staged=staged, journalled=done["journalled"],
                                   done=done)
    answer["indexCarried"] = mode
    answer["indexLeft"] = list(notes)
    if mode is not None:
        answer.update(needs_fields(carry["needs"]))
    return E_OK, answer


def success_line(lines):
    """A commit's one line: the SHA it wrote, how many paths it carries, that
    the index part rode along when it did, what its claims paragraph stands on
    (`claims_word`) and the verdict it rests on; or, for a state commit with
    nothing to carry, that nothing was uncommitted.

    THE WORDS AROUND THOSE ARE KEPT SHORT because a bound verdict names its run
    and that run's timestamp, which leaves little of the line's bound. The
    journal row is not mentioned: a row outside the commit or never written
    prints the long form.

    None - the long form - for a run that committed with anything beside those
    to say: a degraded step, a part of the index left in the working tree, a
    journal row outside the commit or never written.
    """
    head = lines[0].strip() if lines else ""
    if head == "%s %s" % (PREFIX, STATE_NOTHING_UNCOMMITTED) and len(lines) == 1:
        return "%s nothing uncommitted - no commit was made" % (PREFIX,)
    if not head.startswith("%s committed " % (PREFIX,)):
        return None
    carried = _scoped_commit.ROW_CARRIED.split("%")[0]
    paths = [ln for ln in lines[1:] if ln.startswith("    ") and ln.strip()]
    rest = [ln.strip() for ln in lines[1:] if ln.strip() and ln not in paths]
    verdict = [ln for ln in rest if ln.startswith("verdict: ")]
    index = [ln for ln in rest if ln.startswith("index: carried")]
    claims = [ln for ln in rest if ln.startswith("claims: ")]
    if any(not ln.startswith((carried, "verdict: ", "index: carried", "claims: ",
                              "review: "))
           for ln in rest):
        return None
    return "%s (%d path(s)%s%s)%s" % (
        head, len(paths), ", index part" if index else "",
        "; claims: %s" % (claims_word(claims[0]),)
        if claims else "",
        "; %s" % (verdict[0].split(" - ")[0],) if verdict else "")


def claims_word(line):
    """The success line's word for what a commit's claims paragraph stands on,
    read off its `claims:` line - placed before the verdict, so a line over the
    bound is cut in the verdict, after this word (a verdict sentence with no
    ` - ` to stop at can run that long): `no record` for a start the writer
    filed nothing on, a `none` word (`UNCLAIMED_WORDS`) for a record carrying no
    claims, whether or not it was compared, and for one carrying them `not
    compared` when no bound run was asked about it and `bound` when it was
    bound to the tree the run graded."""
    said = line[len("claims: "):]
    if said.startswith("no writer's claim record"):
        return "no record for this start"
    if said == LEGACY_CLAIMS_LINE:
        return "a return file's, not compared"
    # Asked of the whole line and before every word below: the reason is the
    # line's tail, past the cut `short` makes.
    for marker, word in UNCLAIMED_WORDS:
        if marker in said:
            return word
    short = said.split(" - ")[0]
    if "was not compared" in short:
        return "not compared"
    rebound = REBOUND_SAID.search(short)
    if rebound:
        return "re-bound by the drive (%s)" % (rebound.group(1),)
    return "bound"


# The success line's word for each reason `_filed_returns` gives for a record
# carrying no claims, keyed on its own marker: the session's message held none,
# could not be read, or holds claims the record left out; plain `none` for a
# record with no session message. The long `claims:` line gives the reason whole.
UNCLAIMED_WORDS = (
    (_filed_returns.UNCLAIMED_NONE_HELD, "none held"),
    (_filed_returns.UNCLAIMED_UNREAD, "none, unread"),
    (_filed_returns.UNCLAIMED_LEFT_OUT, "none, left out"),
    (_filed_returns.UNCLAIMED_NO_MESSAGE, "none"),
)


# `_filed_returns.rebound_said`'s words in a binding line's short form.
REBOUND_SAID = re.compile(r"re-bound by the drive \(([^)]*)\)")


def _usage(message):
    sys.stderr.write("ERROR: %s\n" % (message,))
    return E_USAGE


def _load(path):
    """`(manifest, None)` or `(None, exitCode)` with the reason on stderr."""
    try:
        manifest = _mio.load_manifest(path)
    except Exception as exc:
        return None, _usage("cannot read/parse %s: %s" % (path, exc))
    if not isinstance(manifest, dict):
        return None, _usage("manifest %s is not a JSON object" % (path,))
    return manifest, None


def index_is_sharded(manifest_path):
    """Is the plan at `manifest_path` in the sharded layout - asked of the index
    file as it sits on disk. The assembled plan `_manifest_io.load_manifest`
    returns has every stub replaced by its phase, so asking it answers no for
    every plan, and the lock below was never taken. A file that cannot be read
    here answers yes: a lock nobody needed costs a moment, a lock skipped
    lets a structural write land between this commit's read and its staging."""
    try:
        return _mio.is_sharded(_mio.read_json(manifest_path))
    except (OSError, ValueError):
        return True


def main_state(args, manifest, project, git_root, out):
    """The `--state` half of `main`: the phase looked up, the index lock taken
    in a sharded plan - the commit may carry the file every structural command
    writes, so a `/audit:task add` running beside it must not land half an edit
    in it - and the answer printed.

    UNDER `--json` STDOUT IS ONE OBJECT ON EVERY PATH. Its readers parse it
    whole, and a line ahead of the object reads as no answer at all - a commit
    that was made taken for one that was not. So the lock's own lines (a
    refusal, or a hold this run re-entered) go to stderr there, and a refusal
    is the answer object saying so, its `lockCode` the exit code."""
    phase = _invariants.phase_of(manifest, args.task)
    if phase is None:
        known = [str(p.get("id")) for p in (manifest.get("phases") or [])
                 if isinstance(p, dict)]
        return _usage("no phase %r in %s (have: %s)"
                      % (args.task, args.manifest, ", ".join(known)))
    if not shutil.which("git"):
        why = ("git is not on PATH, so nothing can be committed at all. "
               "Nothing was staged.")
        if args.as_json:
            return _print(state_answer(_scoped_commit.answer(
                [], refused=why, kind="git-missing")), E_FAIL, args, out)
        out("%s %s" % (PREFIX, why))
        return E_FAIL
    said = _panel_write.stderr_line if args.as_json else out
    lock = None
    if index_is_sharded(args.manifest):
        lines = []

        def tee(line):
            lines.append(line)
            said(line)
        lock = _panel_write.acquire_index_lock(
            project, _panel_write.read_config(project),
            os.path.abspath(args.manifest), args.takeover, tee, PREFIX,
            "commit the phase's record and the manifest index")
        if isinstance(lock, int):
            # `_locks`' own code, passed through: E_LIVE says wait, E_STALE
            # says a human has to look. The lock module printed its message.
            if not args.as_json:
                return lock
            answer = state_answer(_scoped_commit.answer([], refused=(
                "the index lock was not taken, so nothing was staged: %s"
                % (" ".join(line.strip() for line in lines),)),
                kind="lock"))
            answer["lockCode"] = lock
            return _print(answer, lock, args, out)
    try:
        code, answer = commit_state(manifest, phase, args.manifest, project,
                                    git_root, subject=args.subject,
                                    commit_timeout=args.commit_timeout)
    finally:
        if lock is not None:
            # A release the lock declines says another run took this over
            # while the commit was being made; under `--json` it goes to
            # stderr, where it cannot break the one object stdout carries.
            _panel_write.release_index_lock(lock, out=said)
    return _print(answer, code, args, out)


def _print(answer, code, args, out):
    """The answer as `--json` or as lines, and `code` back."""
    if args.as_json:
        out(json.dumps(answer, indent=2, sort_keys=True))
        return code
    _scoped_commit.render(answer, PREFIX, out=out)
    if answer.get("committed") and not answer.get("refused"):
        for line in index_lines({"rows": answer.get("indexRows"),
                                 "dropped": answer.get("indexDropped"),
                                 "bugLinks": answer.get("bugLinks"),
                                 "stub": answer.get("indexStub")}):
            out("  %s" % (line,))
    return code


def main(argv, out=print):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else E_OK
    if args.commit_timeout is not None and not args.commit_timeout > 0:
        return _usage("--commit-timeout is a number of seconds above zero - "
                      "a limit that is already spent kills every commit "
                      "before its hook has run")
    if args.state and args.override is not None:
        return _usage("--override-verdict binds a task commit to its gate; a "
                      "--state commit carries no work and has no verdict")

    manifest, code = _load(args.manifest)
    if manifest is None:
        return code

    # The manifest's own project, never the shell's cwd, unless a root was
    # named: the remedy this command prints names the gate without a project
    # flag, and that command resolves its project by the same walk.
    project = os.path.abspath(args.project) if args.project \
        else _output.project_of_manifest(args.manifest)
    git_root = _invariants.git_root_for(manifest, project)
    if args.commit_timeout is None:
        # The flag wins; without it the project's `executor.commitSeconds`
        # bounds the commit, and None leaves `_scoped_commit.COMMIT_SECONDS`.
        args.commit_timeout = _config_rules.commit_seconds_setting(
            _journal_io.load_config(project))
    if args.state:
        return main_state(args, manifest, project, git_root, out)

    phase, task = None, None
    for candidate_phase, candidate_task in _mio.iter_tasks(manifest):
        if str(candidate_task.get("id")) == str(args.task):
            phase, task = candidate_phase, candidate_task
            break
    if task is None:
        return _usage("no task %r in %s%s" % (
            args.task, args.manifest,
            " - a phase id commits its record with --state"
            if _invariants.phase_of(manifest, args.task) is not None else ""))
    if not shutil.which("git"):
        out("%s git is not on PATH, so nothing can be committed at all. Nothing "
            "was staged." % (PREFIX,))
        return E_FAIL

    override = args.override
    if override is not None and not override.strip():
        return _usage("--override-verdict needs a reason - it is the whole of "
                      "what the journal row records")
    code, answer = commit_work(manifest, phase, task, args.manifest, project,
                               git_root, subject=args.subject,
                               override=override.strip() if override else None,
                               commit_timeout=args.commit_timeout)
    if args.as_json:
        out(json.dumps(answer, indent=2, sort_keys=True))
        return code
    _print(answer, code, args, out)
    verdict = answer.get("verdict") or {}
    if answer.get("committed") and not answer.get("refused"):
        if answer.get("overridden"):
            out("  verdict: OVERRIDDEN, and the journal records it with the "
                "reason given - %s" % (verdict.get("sentence"),))
        elif verdict.get("state") == "bound":
            out("  verdict: %s" % (verdict.get("sentence"),))
            if override is not None:
                out("  --override-verdict was given and not needed: the verdict "
                    "binds this commit, so no override was recorded")
        if answer.get("claims"):
            out("  claims: %s" % (answer["claims"],))
        if answer.get("review"):
            out("  review: %s" % (answer["review"],))
    return code


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    sys.exit(_output.terse_cli(main, sys.argv[1:], success_line))
