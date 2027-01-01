#!/usr/bin/env python3
"""
Every referential rule the audit manifest is held to, and nothing that prints.

Complements the JSON Schema (schema/audit-plan.schema.json) with the referential
checks a schema cannot express: unique ids, resolvable blockedBy/dependsOn,
dependency CYCLES, fileIndex integrity in BOTH directions, and reciprocal
bugs[] <-> task.bugId cross-links. Commands run it after EVERY manifest
mutation (the Edit-and-revalidate rule in reference/manifest-conventions.md).

WHY THIS IS NOT `validate-manifest.py` ANY MORE. It was, and the split is the
whole point: FOUR modules needed these rules and only one of them is a command.
`_panel_state`, `audit-doctor`, `audit-status` and `migrate-manifest` each
reached the validator the only way a hyphenated entry point can be reached —
`_loader.load_script("validate-manifest.py")` — and `_deps.layer_violations()`
reads those calls as real edges, so four of them stood in `KNOWN_LAYER_DEBT`: a
helper and three commands all pointing at an entry-point peer. Extracting the CALL
would have laundered them behind a new module that shells out; extracting the
RULES retires them, because each of those four now spells a plain
`import _manifest_rules` and there is no upward edge left to record.

WHAT THIS FILE IS NOW: THE ORDER, AND THE PUBLIC SURFACE. It was 1,406 lines,
and the size was the symptom rather than the fault — five unrelated subjects
shared one file because `validate()` calls all five. They are five modules now,
cut where the file's own section markers already cut it:

  `_manifest_vocab`      the words, and the shape checks every level shares
  `_manifest_phases`     the one walk over phases and tasks, and what a
                         phase carries (claim, area tag, budget, sign-off)
  `_manifest_ado`        `meta.ado`, the connector config — ONE front door,
                         shared with the panel's PUT /api/ado
  `_manifest_typos`      the did-you-mean detectors (model ids, skill names)
  `_manifest_crossrefs`  every question about how one part REFERS to another

What is left here is the one thing that could not go into a piece: `validate()`
decides the ORDER, and the order is not arbitrary — `_walk_phases` builds the
index the five checks after it read, so it runs once and first. `_check_meta`
stayed with it because the root object's key vocabulary and `meta` are the
document's HEADER: they need nothing the walk builds, and they are what decides
whether the rest is worth walking.

AND THE NAMES. Every name those five modules hold is re-exported here, as a thin
module-level alias rather than a copy, because this module is what four
consumers and two suites import. `render-report.py` keeps a dozen aliases for
the same reason; the alternative was making every caller learn which of five
files a rule now sits in, for a rule that has not changed.

This module moved up one layer, and that is the whole structural cost of the
split: the four pieces sit one layer above `_manifest_vocab`, so their only
consumer has to sit above them. Nothing in its new layer imports this and this
imports nothing there, so the move is free.

Pure by construction, with two inputs beyond the manifest: `validate()` takes
parsed JSON and returns `(findings, warnings)`, never raises on arbitrary input,
holds no module state, and reads no file when it is handed both. That is what
lets every consumer share it without sharing a process, and it is why the cases
below need no fixture directory. The first other input is the calendar day an
expired mute is graded against: a caller pins it with `today=`, and otherwise it
comes from `_manifest_vocab.mute_today()`. The second is the parsed manifest
schema the WHOLE plan is checked against (`_check_schema`, and the bug values
in `_check_bugs`): an entry point binds it once with `bound_validator()` - or
loads it with `load_validation_schema()` and passes `schema=` - and an
unreadable one is that entry point's finding. Only a consumer that hands none -
`schema=None` - makes `validate()` read the plugin's schema file, once per call;
that read failing is a warning, not a finding, which is why a caller that
WRITES binds the schema instead. Who the consumers are is derived, not listed:

    python3 -c "import sys;sys.path.insert(0,'tools/lints');sys.path.insert(0,'plugins/audit/scripts');import _deps;\
    e,_=_deps.import_graph();print(sorted(a for a,b in e if b=='_manifest_rules'))"

This module carries no `--selftest` of its own; its cases live in
`tests/test__manifest_rules.py` — see `tests/_harness.py`.
"""
import hashlib
import json
import os
import re
import sys
import types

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

import _manifest_io as _mio  # noqa: E402  (dual-format loader; single-file OR index+shards)
import _manifest_vocab as _vocab  # noqa: E402  (the words, and the shared shape checks)
import _manifest_phases as _phases  # noqa: E402  (the one walk, and what a phase carries)
import _manifest_ado as _ado  # noqa: E402  (meta.ado: the connector config, one front door)
import _manifest_typos as _typos  # noqa: E402  (the did-you-mean detectors)
import _manifest_crossrefs as _crossrefs  # noqa: E402  (ids, refs, cycles, fileIndex, bugs)
import _json_schema as _js  # noqa: E402  (the published schema, read as ajv reads it)
import _branch as _branch  # noqa: E402  (where a phase branches from, and its name)
import _evidence_io  # noqa: E402  (DERIVED_STEP_PREFIX: the name a gate entry may not take)
import _status_facts  # noqa: E402  (CLOSED_BUG: the one reading of "not open", for a
#                                    mute whose bug is closed)

# --- the re-exported surface ------------------------------------------------------
# ALIASES, NOT COPIES. Each name below is the SAME object the module beside it
# defines, so there is one definition of every rule and one table of every word.
# They exist because this module is the import four consumers and two suites
# already spell, and a split that made each of them learn which of five files a
# rule moved to would be charging the callers for a change they did not ask for.
# `tests/test__manifest_rules.py` pins the identity of the whole set with `is`,
# so a re-export that forks into a second definition fails by name.
STATUS = _vocab.STATUS
TESTS_MODE = _vocab.TESTS_MODE
RISK = _vocab.RISK
BUG_STATUS = _vocab.BUG_STATUS
BUG_ID_RE = _vocab.BUG_ID_RE
PROPOSAL_STATUS = _vocab.PROPOSAL_STATUS
PROP_ID_RE = _vocab.PROP_ID_RE
KNOWN_ROOT = _vocab.KNOWN_ROOT
KNOWN_META = _vocab.KNOWN_META
KNOWN_BRANCH = _vocab.KNOWN_BRANCH
KNOWN_MERGE = _vocab.KNOWN_MERGE
KNOWN_ADO = _vocab.KNOWN_ADO
KNOWN_PHASE = _vocab.KNOWN_PHASE
CLAIM_KEYS = _vocab.CLAIM_KEYS
KNOWN_TASK = _vocab.KNOWN_TASK
KNOWN_BUG = _vocab.KNOWN_BUG
KNOWN_PROPOSAL = _vocab.KNOWN_PROPOSAL
_strip_line_suffix = _vocab._strip_line_suffix
_safe_list = _vocab._safe_list
_require_fields = _vocab._require_fields
_check_ado = _vocab._check_ado
_unknown_keys = _vocab._unknown_keys

# `TERMINAL` is `_manifest_io`'s and is re-exported from here rather than from
# `_manifest_vocab`: holding it there would give that module an import and push it
# up into the one layer its four consumers need to occupy.
TERMINAL = _mio.TERMINAL

_check_claim = _phases._check_claim
# The one phase-gate default, and the two rules that read it: what a NEW
# phase's gate starts as (`phase_gate_default`), whether that default runs no
# suite at all (`phase_gate_suite_gap`), and the shape warnings for
# `meta.phaseGate` — `always`/`exclude` plus `mode`/`derived`/`smoke` now —
# and for `meta.coupling` beside it (`_check_phase_gate`, called from
# `_check_meta` below).
phase_gate_default = _phases.phase_gate_default
phase_gate_suite_gap = _phases.phase_gate_suite_gap
_check_phase_gate = _phases._check_phase_gate
# `meta.fullGate` - the third place a change can pass at, beyond a task's own
# gate and a phase's sign-off gate. Sits beside `_check_phase_gate` for the
# same reason: neither needs the phase walk, so both run from `_check_meta`.
_check_full_gate = _phases._check_full_gate
# The review record's shape and its severity words, re-exported for the reason
# every alias here is: this module is the import a consumer already spells, and a
# reader that wanted to render or grade a finding would otherwise have to learn
# which of five files the rule moved to.
FINDING_FIELDS = _phases.FINDING_FIELDS
FINDING_SEVERITY = _phases.FINDING_SEVERITY
REVIEW_FINDING_LISTS = _phases.REVIEW_FINDING_LISTS
_check_review = _phases._check_review
_check_area_tag = _phases._check_area_tag
_check_areas = _phases._check_areas
_walk_phases = _phases._walk_phases
# `audit-task.py` reads this through `_rules` to decide which path a
# `tests.add` entry puts into a task's `files`, and `_walk_phases` reads it to
# require one of a `tdd` task that can still be committed against. It sits beside
# that walk rather than here because those two are what a reader has to compare:
# the first draft gave this file a rule and a THIRD pass over the tasks of its own,
# re-expressing `mode == "tdd" and status not in TERMINAL` next to
# `tests_add_graded`'s copy of the same filter -- and the two had already drifted
# on `expectRedFirst`.
tests_add_path = _phases.tests_add_path
# The other half of the same rule: `tests_add_graded` is the filter the walk and
# the one-shot migration must share, and `tests_add_repair` is what that migration
# may do to an entry written before the shape was required. Re-exported for the
# reason the line above is - a caller reaches the rules through this module, and
# `repair-tests-add.py` needs `validate` from here in the same breath.
tests_add_graded = _phases.tests_add_graded
tests_add_mentions = _phases.tests_add_mentions
tests_add_repair = _phases.tests_add_repair
# The finding text itself, named so a caller that has to tell this finding
# apart from any other (`repair-tests-add.py`'s pre-write guard, below) reads
# the same constant the walk writes into `f` rather than a second copy of the
# sentence.
TESTS_ADD_UNNAMED_FINDING = _phases.TESTS_ADD_UNNAMED_FINDING
REPAIR_NAMED = _phases.REPAIR_NAMED
REPAIR_REWRITE = _phases.REPAIR_REWRITE
REPAIR_UNNAMED = _phases.REPAIR_UNNAMED
REPAIR_AMBIGUOUS = _phases.REPAIR_AMBIGUOUS

_check_identity_map = _ado._check_identity_map
check_ado_meta = _ado.check_ado_meta

_model_near_miss = _typos._model_near_miss
_check_model_typos = _typos._check_model_typos
_skills_in_use = _typos._skills_in_use
_check_skills = _typos._check_skills
_skill_near_miss = _typos._skill_near_miss
_check_skill_typos = _typos._check_skill_typos

_cycle_findings = _crossrefs._cycle_findings
_index_bugs = _crossrefs._index_bugs
_index_decisions = _crossrefs._index_decisions
_live_ids = _crossrefs._live_ids
_check_unique_ids = _crossrefs._check_unique_ids
_ref_findings = _crossrefs._ref_findings
_check_refs_and_cycles = _crossrefs._check_refs_and_cycles
_check_file_index = _crossrefs._check_file_index
_check_bugs = _crossrefs._check_bugs
load_validation_schema = _crossrefs.load_validation_schema
BUG_VALUE_REFUSAL_RELEASE = _crossrefs.BUG_VALUE_REFUSAL_RELEASE
_check_decisions = _crossrefs._check_decisions
_check_proposals = _crossrefs._check_proposals
_check_priority = _crossrefs._check_priority
_check_ado_parents = _crossrefs._check_ado_parents
_check_derived = _crossrefs._check_derived
SETTLE_COMMAND = _crossrefs.SETTLE_COMMAND


# --- the document's header --------------------------------------------------------
def _check_meta(manifest):
    """The document's header: the ROOT object's key vocabulary, and `meta`.

    Both live here because they answer one question — is this file's outermost
    layer the shape the orchestrator reads — and neither needs anything the
    phase walk builds, so this piece runs before it and depends on nothing.
    """
    f, w = [], []
    _unknown_keys(manifest, KNOWN_ROOT, "manifest root", w)

    meta = manifest.get("meta")
    if not isinstance(meta, dict):
        f.append(_output.finding("rules.meta.missing-object", "meta: missing or not an object"))
        return (f, w)

    _unknown_keys(meta, KNOWN_META, "meta", w)
    version = meta.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        # bool is an int subclass in Python — `true` must NOT pass as a version.
        f.append(_output.finding("rules.meta.missing-integer", "meta.version: missing or not an integer"))
    # meta.ado: the whole connector config goes through check_ado_meta --
    # the ONE front door shared with the panel's write_ado, so the CLI
    # and the panel cannot disagree. (It keeps the object-or-null rule
    # and folds in _check_identity_map.)
    if "ado" in meta:
        af, aw = check_ado_meta(meta.get("ado"))
        f.extend(af)
        w.extend(aw)
    w.extend(_check_phase_gate(manifest))
    _check_full_gate(manifest, w)
    # `phase_gate_suite_gap` is asked directly here, with NO evidence
    # (`suite_keys=None`): `_check_meta` is the pure validator, and only the
    # certain arm - a default left empty after `meta.phaseGate.exclude` - can
    # be answered from the plan alone.
    gap = phase_gate_suite_gap(manifest)
    if gap is not None:
        w.append(gap)
    return (f, w)


# --- the branch convention ---------------------------------------------------------
def _check_branch(manifest):
    """Would this manifest's own convention produce branches git accepts?

    The interesting failure is not a malformed config — it is a WELL-FORMED one
    that yields an illegal ref for a particular phase title, which surfaces at
    `git switch -c` in the middle of a run rather than here. So the check does not
    inspect the template in the abstract: it composes the name for EVERY phase and
    asks `_branch.ref_violations` about the result.

    A `branchType` outside `meta.branch.types` is a WARNING, not a finding: the
    branch is still legal and the run still works. What it costs is the
    pre-approval glob (`reference/orchestrator.md` -> Branch operations), so the
    consequence is a permission prompt on every branch operation — worth saying,
    not worth refusing a manifest over.
    """
    f, w = [], []
    meta = manifest.get("meta")
    if not isinstance(meta, dict):
        return (f, w)                      # _check_meta already said so

    blk = meta.get("branch")
    if blk is not None and not isinstance(blk, dict):
        f.append(_output.finding("rules.branch.object", "meta.branch: not an object"))
        return (f, w)
    if isinstance(blk, dict):
        _vocab._unknown_keys(blk, KNOWN_BRANCH, "meta.branch", w)
        tmpl = blk.get("template")
        if tmpl is not None and not isinstance(tmpl, str):
            f.append(_output.finding("rules.branch.string", "meta.branch.template: not a string"))
            return (f, w)
        # A placeholder nobody substitutes expands to nothing and takes a
        # separator with it — a shorter name than the author meant, and silent.
        for ph in re.findall(r"\{([a-zA-Z]+)\}", str(tmpl or "")):
            if ph not in _branch.PLACEHOLDERS:
                w.append("meta.branch.template: unknown placeholder '{%s}' - it "
                         "expands to nothing and collapses the separator with it; "
                         "known: %s"
                         % (ph, ", ".join("{%s}" % k for k in _branch.PLACEHOLDERS)))

    mblk = meta.get("merge")
    if mblk is not None and not isinstance(mblk, dict):
        f.append(_output.finding("rules.branch.object-2", "meta.merge: not an object"))
        return (f, w)
    if isinstance(mblk, dict):
        _vocab._unknown_keys(mblk, KNOWN_MERGE, "meta.merge", w)
        for key in _branch.MERGE_KEYS:
            if key in mblk and not isinstance(mblk[key], bool):
                # A FINDING and not a warning, because the coercion is silent and
                # asymmetric: `"false"` is a non-empty string, so a switch written
                # as text reads as TRUE and the branch somebody meant to keep is
                # deleted. There is no reading of a non-boolean here that is safe
                # to guess at.
                f.append(_output.finding("rules.branch.boolean-non-boolean", "meta.merge.%s: not a boolean (%r) - a non-boolean would "
                         "be coerced, and the string 'false' coerces to TRUE"
                         % (key, mblk[key])))

    cfg = _branch.config(meta)
    for phase in (manifest.get("phases") or []):
        if not isinstance(phase, dict):
            continue
        pid = phase.get("id")
        kind = phase.get("branchType")
        if kind and str(kind) not in cfg["types"]:
            w.append("phases[%s].branchType %r is not in meta.branch.types - the "
                     "branch still works, but it is outside the pre-approved "
                     "globs, so every branch operation on it asks for "
                     "confirmation" % (pid, str(kind)))
        # The composed name, which is the thing git will actually be handed.
        name = _branch.compose(meta, phase, initials="x y")["name"]
        bad = _branch.ref_violations(name)
        if bad:
            f.append(_output.finding("rules.branch.branch-name-manifest", "phases[%s]: the branch name this manifest would produce "
                     "(%r) is not a legal git ref: %s"
                     % (pid, name, "; ".join(bad))))
    return (f, w)


# --- the quarantine ----------------------------------------------------------------
# `meta.muted` sits with the header's checks in spirit, but it cannot run from
# `_check_meta`: whether a `bugId` names a real bug is a question about bugs[],
# so it needs the index `_index_bugs` builds. It is its own piece instead.
MUTE_FIELDS = ("test", "reason", "owner", "until")


def _named(value):
    """True for a non-empty string - the only `test` a command can be spelled with."""
    return isinstance(value, str) and bool(value.strip())


def _mute_commands(test):
    """The two verbs that settle an expired mute, spelled for this `test`."""
    return ("`audit-task.py unmute --test %s` to lift it, or `audit-task.py mute "
            "--test %s --reason ... --owner ... --until <YYYY-MM-DD> --bug <id>` "
            "to extend it" % (test, test))


def _unmute_command(test):
    """The verb that lifts a mute whose bug is closed, spelled for `test` -
    or, with no test to spell it with, the sentence saying to remove the
    entry, since `--test None` would lift nothing."""
    if _named(test):
        return "run `audit-task.py unmute --test %s` to lift it" % (test,)
    return "remove the entry; it names no test, so no unmute can reach it"


def _closed_bugs(manifest):
    """`{bug id: effective status}` for each bug whose EFFECTIVE status
    (`_manifest_io.effective_bug_status`) is in `_status_facts.CLOSED_BUG` -
    the reading the runner withholds a mute by, so the warning and the
    refusal cannot disagree about which bug is closed."""
    by_id = _mio.tasks_by_id(manifest)
    closed = {}
    for bug in manifest.get("bugs") or []:
        if not isinstance(bug, dict) or not bug.get("id"):
            continue
        status = _mio.effective_bug_status(bug, by_id)
        if status in _status_facts.CLOSED_BUG:
            closed[bug["id"]] = status
    return closed


def _check_muted(manifest, index, today=None):
    """FINDINGS for a mute no bug tracks, WARNINGS for everything else about one.

    A missing `bugId`, or one bugs[] does not hold, is a FINDING: a mute with
    nothing tracking it is the retry-until-green shape the quarantine exists to
    refuse, and it is wrong from the moment it is written.

    An EXPIRED `until` is only a WARNING, on purpose. Every mutating verb refuses
    a manifest that already carries a finding, and the default status gate fails
    on one, so a finding that a DATE triggers would freeze every verb and fail
    every default CI gate on the expiry morning - including the verb that lifts
    the mute. The enforcement is the runner, which stops honouring an expired
    mute, so the failure blocks again on its own. Turning this into a finding
    means changing `warnings` to `findings` below AND exempting the mute verbs
    from their own pre-check.

    A mute naming a bug that is CLOSED by its effective status is a WARNING
    carrying the unmute command, for the expiry's reason: the runner stops
    honouring it (`run-test-gate.withheld_mutes`), so the failure already
    blocks, and a finding would freeze the verb that lifts it.

    A duplicate `test`, a missing `test`/`reason`/`owner`, an unreadable `until`
    and a malformed container are warnings: the additive lane every other
    `meta` shape check runs in.

    `today` is a `datetime.date`; None asks `_vocab.mute_today()`, so the
    validator and the runner read one clock. That makes this the one piece of
    `validate()` whose answer depends on the day it runs.
    """
    f, w = [], []
    meta = manifest.get("meta")
    if not isinstance(meta, dict) or "muted" not in meta:
        return (f, w)
    muted = meta.get("muted")
    if not isinstance(muted, list):
        w.append(_output.finding(
            "rules.muted.array",
            "meta.muted: must be an array, got %s" % (type(muted).__name__,)))
        return (f, w)
    today = _vocab.mute_today() if today is None else today
    bug_ids = set(index.get("bug_ids") or ())
    closed = _closed_bugs(manifest)
    seen, dup = set(), []
    for i, entry in enumerate(muted):
        where = "meta.muted[%d]" % (i,)
        if not isinstance(entry, dict):
            w.append(_output.finding(
                "rules.muted.entry-object",
                "%s: must be an object, got %s" % (where, type(entry).__name__)))
            continue
        bug = entry.get("bugId")
        if not (isinstance(bug, str) and bug.strip()):
            f.append(_output.finding(
                "rules.muted.bug-missing",
                "%s: no `bugId` - a mute must name the bug tracking the failure "
                "it hides, or it hides that failure with nothing to show for it"
                % (where,)))
        elif bug not in bug_ids:
            f.append(_output.finding(
                "rules.muted.bug-unknown",
                "%s: `bugId` %r names no bug in bugs[] - a mute must name the "
                "bug tracking the failure it hides" % (where, bug)))
        elif bug in closed:
            w.append(_output.finding(
                "rules.muted.bug-closed",
                "%s: `bugId` %s is closed (%s), so the runner no longer "
                "honours this mute and that suite's failure blocks again - %s"
                % (where, bug, closed[bug], _unmute_command(entry.get("test")))))
        missing = [k for k in MUTE_FIELDS
                   if not (isinstance(entry.get(k), str) and entry[k].strip())]
        if missing:
            w.append(_output.finding(
                "rules.muted.missing",
                "%s: missing %s" % (where, _output.some_of(missing))))
        test = entry.get("test")
        if _named(test):
            if test in seen and test not in dup:
                dup.append(test)
            seen.add(test)
        until_raw = entry.get("until")
        if "until" in missing:
            continue
        until = _vocab.mute_until(until_raw)
        if until is None:
            w.append(_output.finding(
                "rules.muted.until-unreadable",
                "%s: `until` %r is not a calendar day (YYYY-MM-DD), so when "
                "the mute stops holding cannot be told" % (where, until_raw)))
        elif _vocab.mute_expired(until, today) and _named(test):
            w.append(_output.finding(
                "rules.muted.expired",
                "%s: the mute on %r expired after %s, so the runner no longer "
                "honours it and that suite's failure blocks again - run %s"
                % (where, test, until_raw, _mute_commands(test))))
        elif _vocab.mute_expired(until, today):
            # No test to spell a command with: `--test None` would be a
            # command that mutes or lifts nothing.
            w.append(_output.finding(
                "rules.muted.expired",
                "%s: this mute expired after %s and names no test, so it "
                "mutes nothing - remove the entry, or give it the `test` it "
                "was meant to quarantine" % (where, until_raw)))
    for test in dup:
        w.append(_output.finding(
            "rules.muted.duplicate",
            "meta.muted: %r is muted by more than one entry - nothing says "
            "which entry's `until` and `bugId` apply" % (test,)))
    return (f, w)


# --- the published schema, over the whole plan -------------------------------------
# The schema was applied by CI's `ajv` step over three committed plans and by
# nothing a verb runs, so a verb could write a plan the published schema refuses.
# This is that check, made by the one reader `_check_bugs` also asks.
#
# A WARNING IN 3.x, NAMING THE RELEASE THAT REFUSES IT, and that is the
# compatibility contract rather than a soft start: `COMPATIBILITY.md` promises
# that a plan which validates keeps validating inside the major line, and a value
# only the schema refuses validated before this check existed. A value a
# hand-written rule already refuses stays that rule's finding. `validate-manifest
# --strict` reads these lines as findings, which is the 4.0.0 reading on demand.
SCHEMA_CODE_PREFIX = "rules.schema."
# `bugs` is typed by `_check_bugs`, which knows which of a bug's paths a
# hand-written check already refused and says each fault once.
_SCHEMA_SKIP = ("bugs",)


def _schema_path(reason):
    """The plan path a schema reason opens with (`phases[0].title`)."""
    return re.split(r"[ :]", str(reason), 1)[0]


def _finding_loci(findings):
    """The paths the findings already raised open with, where a finding opens
    with one: `meta.version: missing ...` -> `meta.version`."""
    return set(_schema_path(x) for x in findings if _schema_path(x))


def _already_said(path, loci):
    """True when a finding already raised is about `path` or a path above it -
    the same fault, which the schema's line would say a second time."""
    return any(path == lo or path.startswith(lo + ".") or path.startswith(lo + "[")
               for lo in loci)


# --- the schema's answer for a phase, kept by its bytes ------------------------------
# The schema check of the whole plan is most of a validation's time, and a plan
# is written one phase at a time: every other phase is checked again over the
# same value. `known` lets a caller keep each phase's answer between
# validations: `{"salt": a digest of the code the check runs, "answers": {key:
# [[code, text], ...], [unread keyword, ...]]}}`, where a key is the digest of
# the salt, the schema, the phase's path in the plan and the phase's own JSON,
# in its key order. A phase whose key is held takes its answer; any other phase
# is checked and its answer put into `answers`, and `known["live"]` is set to
# the keys this plan's phases have, for the caller that keeps them. Only the
# schema check is answered this way: every hand-written rule above reads the
# whole plan on every call.
def _answer_of(kept):
    """A kept answer as `check_findings` gives it, `[[finding], {unread}]`, or
    None for one that is not shaped as one. Every reason the schema reader
    gives carries its code, so a pair without one is no kept answer."""
    if not (isinstance(kept, list) and len(kept) == 2
            and isinstance(kept[0], list) and isinstance(kept[1], list)):
        return None
    pairs, unread = kept
    if not all(isinstance(p, list) and len(p) == 2 and isinstance(p[0], str)
               and isinstance(p[1], str) for p in pairs) \
            or not all(isinstance(k, str) for k in unread):
        return None
    return [[_output.finding(p[0], p[1]) for p in pairs], set(unread)]


def _kept_answer(answer):
    """`check_findings`' answer in the shape `_answer_of` reads back, or None
    for one holding a reason with no code."""
    found, unread = answer
    pairs = [[_output.finding_code(x), str(x)] for x in found]
    if not all(isinstance(code, str) for code, _text in pairs):
        return None
    return [pairs, sorted(unread)]


def _phase_answers(plan, schema, known):
    """`(answers, keys)`: the `answers` `_js.check_findings` takes for each
    phase of `plan`, from `known`, and each phase path's key; `(None, {})` when
    there is nothing to answer from - no `known`, or a schema that does not
    check `phases` as an array of items."""
    phases = plan.get("phases")
    node = ((schema.get("properties") or {}).get("phases") or {})
    node = node.get("items") if isinstance(node, dict) else None
    if not isinstance(known, dict) or not isinstance(phases, list) or node is None:
        return None, {}
    held = known.get("answers")
    held = held if isinstance(held, dict) else {}
    salt = "%s\0%s" % (known.get("salt") or "", hashlib.sha256(json.dumps(
        schema, sort_keys=True).encode("utf-8")).hexdigest())
    answers, keys = {}, {}
    for i, phase in enumerate(phases):
        where = "phases[%d]" % (i,)
        try:
            body = json.dumps(phase)
        except (TypeError, ValueError):
            continue
        keys[where] = hashlib.sha256(("%s\0%s\0%s" % (salt, where, body))
                                     .encode("utf-8")).hexdigest()
        answers[where] = {"node": node, "answer": _answer_of(held.get(keys[where]))}
    return answers, keys


def _keep_answers(known, answers, keys):
    """Put each phase's answer into `known`, and its live keys."""
    if not isinstance(known, dict) or answers is None:
        return
    if not isinstance(known.get("answers"), dict):
        known["answers"] = {}
    live = []
    for where, key in keys.items():
        kept = (_kept_answer(answers[where]["answer"])
                if answers[where]["answer"] is not None else None)
        if kept is not None:
            known["answers"][key] = kept
            live.append(key)
    known["live"] = live


def _check_schema(manifest, schema, findings=(), known=None):
    """([], warnings): every place the plan breaks the published schema, by
    path, and every constraint the reader could not check, by keyword.

    ONE FAULT, ONE LINE: a reason at or under a path one of `findings` (the
    hand-written rules' verdict, raised first) opens with is that finding's
    fault and is not said again. A hand-written finding that names its subject
    some other way (`task P0.1: ...`) is not matched, and the schema's warning
    stands beside it.

    `known` answers a phase checked before over the same bytes (the comment
    above `_answer_of`).

    `schema` False means the caller could not load one and has said so; there is
    nothing to check against and nothing more to say."""
    if not isinstance(schema, dict):
        return ([], [])
    plan = dict((k, v) for k, v in manifest.items() if k not in _SCHEMA_SKIP)
    answers, keys = _phase_answers(plan, schema, known)
    reasons, unread = _js.check_findings(schema, plan, schema, "", answers=answers)
    _keep_answers(known, answers, keys)
    loci = _finding_loci(findings)
    w = [_output.finding(
        SCHEMA_CODE_PREFIX + _js.kind_of(reason),
        "%s - the published schema refuses this value; validate-manifest will "
        "refuse it from %s (a warning in 3.x)" % (reason, BUG_VALUE_REFUSAL_RELEASE))
        for reason in reasons if not _already_said(_schema_path(reason), loci)]
    # The reader's own gap is never the plan's fault, so at most a warning,
    # once per keyword; the build keeps the shipped schema inside the reader's
    # set (`test__json_schema`'s keyword walk).
    w.extend(_output.finding(
        SCHEMA_CODE_PREFIX + "unchecked",
        "the published schema constrains this plan with `%s`, which "
        "validate-manifest cannot check - those values were NOT verified "
        "against it" % (kw,)) for kw in sorted(unread))
    return ([], w)


def bound_validator(root=None, known=None):
    """The rules with the plan schema LOADED ONCE and bound in, for a caller
    that writes.

    `validate(manifest, today=None)` answers as `validate()` does, with the
    broken-install finding prepended when the schema could not be read - so a
    verb that refuses on findings refuses a write it cannot check, where the
    `schema=None` fallback would only have warned and let it through.
    `unreadable` is that finding alone, for a verb that validates only after
    writing and must refuse before it. `known` is `validate()`'s, shared by
    every call of the bound rules."""
    schema, unreadable = load_validation_schema(root)

    def bound(manifest, today=None):
        findings, warnings = validate(manifest, today=today, schema=schema,
                                      known=known)
        return list(unreadable) + findings, warnings
    return types.SimpleNamespace(validate=bound, unreadable=list(unreadable),
                                 schema=schema)


# --- a gate entry the recorder cannot bind -----------------------------------------
def _check_reserved_gate_entries(manifest):
    """Warnings for a gate entry spelled with the derived-step prefix.
    Returns (findings, warnings), findings always empty.

    A WARNING, NOT A FINDING: nothing fails to run - the entry executes and is
    recorded - but its row is read back with the entry cut off as a derived step,
    so no verdict ever binds that gate. `gate_mismatch` says the same thing at the
    moment a commit or sign-off is refused; this says it when the plan is written.
    Covers a phase's `testGate` and a task's `tests.gate`, the two declarations
    `declared_gate_entries` reads.
    """
    w = []
    phases = manifest.get("phases")
    for phase in phases if isinstance(phases, list) else []:
        if not isinstance(phase, dict):
            continue
        w.extend(_reserved_entry_warnings(
            "phase %s" % (phase.get("id") or "?"), "testGate",
            phase.get("testGate")))
        tasks = phase.get("tasks")
        for task in tasks if isinstance(tasks, list) else []:
            tests = task.get("tests") if isinstance(task, dict) else None
            if isinstance(tests, dict):
                w.extend(_reserved_entry_warnings(
                    "task %s" % (task.get("id") or "?"), "tests.gate",
                    tests.get("gate")))
    return ([], w)


def _reserved_entry_warnings(subject, field, declaration):
    entries = _mio.declared_gate_entries(declaration)
    return [_output.finding(
        "rules.gate.reserved-entry",
        "%s: %s entry %r starts with %r, which is reserved for the steps a run "
        "adds beside the gate - the entry is read back as one of those, so its "
        "gate never binds a verdict; rename it"
        % (subject, field, entry, _evidence_io.DERIVED_STEP_PREFIX))
        for entry in entries if _evidence_io.is_derived_step(entry)
    ] + [_output.finding(
        "rules.gate.reserved-entry",
        "%s: %s entry %r is spelled like a joined step - %r then %r, a spelling "
        "reserved for what a run records when it ran a gate entry and affected "
        "steps as one call - "
        "so it is read back as that entry plus those steps and no verdict binds "
        "the gate; rename it"
        % (subject, field, entry, _evidence_io.JOINED_STEP_SEPARATOR,
           _evidence_io.DERIVED_STEP_PREFIX))
        for entry in entries if _is_joined_spelling(entry)]


def _is_joined_spelling(entry):
    """The one reading of "joined" is `step_parts`: an entry whose parts are
    not just itself. A derived-prefix entry reads as derived and is the other
    comprehension's, so it is left out here."""
    return (not _evidence_io.is_derived_step(entry)
            and _evidence_io.step_parts(entry) != (str(entry), []))


# --- validate: one walk, then one question per piece ------------------------------
# `validate()` was 354 lines, and its size was never the reason it was hard to
# cut. The reason was the INDEX: seven accumulating locals built by one pass over
# the phases and read afterwards by four checks that have nothing else in common.
# Naming that index is the whole trick — each piece below takes it, answers one
# question, and returns its OWN (findings, warnings) instead of writing into the
# caller's lists. One contract for every direct child of `validate()`, so a piece
# can be called from a case with a hand-built index and no accumulators to
# inspect afterwards, and so no two of them can quietly depend on running order.
# That contract is also what let the pieces move into five files without any of
# them growing an argument or losing one.
# A finding's quoted identifiers: `'...'` (the `%r` of a string, and every id or
# path the messages quote) and `` `...` `` (field names).
_QUOTED = re.compile(r"'([^']*)'|`([^`]*)`")
# A quoted enumeration - the allowed values a message lists, `['a', 'b']`. It is
# the validator's vocabulary, not the finding's subject: one value added to it is
# a change to the rule's wording, and it must not re-key every finding that
# quotes it.
_ENUMERATION = re.compile(r"\[[^\[\]]*\]")
# ...and the same vocabulary spelled without brackets: `one of 'a', 'b'`.
_ONE_OF = re.compile(r"\bone of '[^']*'(?:, '[^']*')*")
# A finding with no `: ` opens with the path it is about (`meta.ado.fields.x must
# be ...`); that dotted path is its locus.
_DOTTED_LOCUS = re.compile(r"^([A-Za-z_][\w-]*(?:\.[\w-]+|\[[^\]]*\])+)\s")
# An id-shaped bare token - a letter run then a digit (`P1.2`, `BUG-3-k7m`) - for
# the findings that name their subject unquoted after the locus.
_BARE_ID = re.compile(r"\b[A-Za-z][A-Za-z_-]*[0-9][A-Za-z0-9._-]*\b")


def finding_subject(line):
    """A finding's identity with its prose taken out: rule, locus, then ids.

    The RULE is the code `_output.finding` attached where the finding was raised
    - without it two rules on one locus with the same ids would be one finding,
    and a new rule's finding would pass as an old one's. A plain string carries
    none and is keyed `uncoded`, which the lint over the finding sites keeps
    from happening.

    Every finding here opens with the place it is about (`fileIndex['x']`,
    `task P1.1`, `meta.ado.tag`) before `: `, and names what it is about in
    quotes. Those two are what a finding IS; the sentence around them is how it
    is worded today, and a reader matching findings across runs - the invariant
    baseline - must not treat a reworded message as a different finding. An
    allowed-values list is left out, bracketed or spelled `one of 'a', 'b'`: it
    is the vocabulary, not the subject. With no `: `, a leading dotted path is
    the locus. With nothing quoted, the id-shaped tokens after the locus stand
    in.
    """
    locus, sep, rest = str(line).partition(": ")
    if not sep:
        dotted = _DOTTED_LOCUS.match(str(line))
        locus = dotted.group(1) if dotted else ""
        rest = str(line)[dotted.end():] if dotted else str(line)
    rest = _ONE_OF.sub(" ", _ENUMERATION.sub(" ", rest))
    ids = [a or b for a, b in _QUOTED.findall(rest)]
    if not ids:
        ids = _BARE_ID.findall(rest)
    return "|".join([str(_output.finding_code(line) or "uncoded"),
                     locus.strip()] + ids)


def directory_entry_warnings(manifest, is_dir=None):
    """Warnings for each task `files` entry that names a directory.

    An entry covers itself and everything under `entry/`, so a directory in
    `files` hands the task every file beneath it - including the ones another
    task lists. WHICH entries are directories is a question for the file
    system, and `validate()` reads none: the caller that holds a project
    directory passes `is_dir(entry) -> bool`, and with none given only an
    entry ending in `/` is reported, because that spelling says it on its own.

    Never raises: a `manifest` or a task shape it cannot read yields what it
    could read, and a test that raises counts as "not a directory".
    """
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    out = []
    for phase in phases if isinstance(phases, list) else []:
        tasks = phase.get("tasks") if isinstance(phase, dict) else None
        for task in tasks if isinstance(tasks, list) else []:
            files = task.get("files") if isinstance(task, dict) else None
            for entry in files if isinstance(files, list) else []:
                if not isinstance(entry, str) or not entry:
                    continue
                if entry.endswith("/") or _asks_dir(is_dir, entry):
                    out.append(_output.finding(
                        "rules.files.directory-entry",
                        "task %s: `files` entry %r is a directory - it covers "
                        "every file under it, so scope should list paths, "
                        "not directories" % (task.get("id") or "?", entry)))
    return out


def _asks_dir(is_dir, entry):
    """`is_dir(entry)` as a bool; no test, or one that raises, is False."""
    if is_dir is None:
        return False
    try:
        return bool(is_dir(entry))
    except Exception:
        return False


def validate(manifest, today=None, schema=None, known=None):
    """Return (findings, warnings) — two lists of strings; empty findings = valid.

    `today` pins the calendar day `_check_muted` grades an expiry against; None
    reads the clock. `schema` is the parsed manifest schema the plan is checked
    against, loaded by the entry point with `load_validation_schema()` (or
    bound by `bound_validator()`); False means that load failed and the entry
    point reported it; None falls back to reading the plugin's own copy, once,
    and a failed read is a warning. Those two are the only inputs here that are
    not the manifest. `known` is a memo of the schema's answer for each phase,
    which the call reads and fills (the comment above `_answer_of`); it
    changes no answer, only which phases the schema check walks again.

    ORCHESTRATION ONLY. Every question lives in a piece above that answers it
    and returns its own pair; this decides the ORDER, which is the one thing
    that cannot live in a piece. The order is not arbitrary: `_walk_phases`
    builds the index the five checks after it read, so it runs once and first.

    Findings and warnings each keep the order they were produced in — the CLI
    prints them in that order and a reader walks the file top-down against it.
    """
    f, w = [], []
    if not isinstance(manifest, dict):
        return ([_output.finding("rules.validate.root-not-object",
                                 "manifest root must be a JSON object")], w)

    def add(pair):
        """Fold one piece's (findings, warnings) into the two answers."""
        f.extend(pair[0])
        w.extend(pair[1])

    if schema is None:
        # Read once here and handed to both schema checks below, so a failed
        # read is one warning rather than one per check.
        schema, unavailable = _crossrefs._fallback_schema(None)
        w.extend(unavailable)
    add(_check_meta(manifest))
    add(_check_branch(manifest))
    add(_check_areas(manifest))
    # `tests_add_path`'s rule about `tests.add` is NOT registered here, and its
    # absence is the fact rather than an omission: it rides `_walk_phases` below,
    # beside `tests_add_graded`'s rule about the same field. A line here would be
    # a third pass over the tasks.

    phases = manifest.get("phases")
    if not isinstance(phases, list):
        f.append(_output.finding("rules.validate.missing-array", "phases: missing or not an array"))
        phases = []

    build = (manifest.get("meta") or {}).get("buildCommands")
    index, walk_f, walk_w = _walk_phases(
        phases, frozenset(build) if isinstance(build, dict) else frozenset())
    f.extend(walk_f)
    w.extend(walk_w)
    index.update(_index_bugs(manifest))
    # BEFORE the uniqueness sweep, because a decision spends an id out of the
    # same namespace: added afterwards, a decision colliding with a task would be
    # reported by nothing and every reference to it would be ambiguous.
    index.update(_index_decisions(manifest))

    add(_check_unique_ids(index))
    add(_check_refs_and_cycles(phases, index))
    add(_check_model_typos(manifest))
    add(_check_skills(manifest))
    add(_check_skill_typos(manifest))
    add(_check_file_index(manifest, index))
    add(_check_bugs(manifest, index, schema))
    add(_check_decisions(manifest, index))
    add(_check_proposals(manifest, index))
    add(_check_priority(manifest, phases))
    add(_check_ado_parents(manifest, phases))
    add(_check_derived(manifest))
    add(_check_reserved_gate_entries(manifest))
    add(_check_muted(manifest, index, today))
    # LAST, and handed every finding raised above, so a fault a hand-written
    # rule already refused is said once.
    add(_check_schema(manifest, schema, list(f), known))
    return (f, w)


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
