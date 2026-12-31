#!/usr/bin/env python3
"""
The manifest's vocabulary, and the shape checks every level of it shares.

Split out of `_manifest_rules.py`, which was 1,406 lines, and cut here because
this is the one piece with no rule in it: an enumeration of the words the
orchestrator understands, plus the small checks that are asked of a phase, a
task and a bug alike. Several modules need them, and a vocabulary copied into
each is as many vocabularies as there are copies - all of which agree until the
first time one of them learns a word. Who imports it is derived, not listed here,
because the list was wrong in both halves when somebody finally ran the graph:

    python3 -c "import sys;sys.path.insert(0,'tools/lints');sys.path.insert(0,'plugins/audit/scripts');import _deps;\
    e,_=_deps.import_graph();print(sorted(a for a,b in e if b=='_manifest_vocab'))"

THE FLOOR, AND THAT IS WHY `TERMINAL` IS NOT HERE. This module reaches no sibling
but `_output`, and nothing else beyond the standard library, so it can sit at
the floor where every consumer can import it. `TERMINAL` is
`_manifest_io`'s (a layer-mate), so holding it here would push this module up a
layer and push `_manifest_rules` past the layer its own consumers leave free.
It stays re-exported from `_manifest_rules`, where the phase walk reads it.

Unknown keys are WARNINGS, never findings: `additionalProperties` stays
permissive for forward and backward compatibility, so the only honest thing to
do with a key nobody recognises is to name it and carry on.

THE `KNOWN_*` SETS ARE CHECKED AGAINST THE SCHEMA, NOT TRUSTED. Every one of
them restates vocabulary `schema/audit-plan.schema.json` already owns, so
`SCHEMA_ANCHORS` records where each set lives in that document and `OFF_SCHEMA`
records, with a reason each, every key that deliberately has no schema
counterpart. `_help.schema_vocab_drift()` compares the two and names what
disagrees. IF YOU ADD A KEY HERE, the schema is where it has to exist first; if
it must not, it belongs in `OFF_SCHEMA` with the reason written down. The
comparison lives in `_help` rather than here because the walk that can SEE these
keys does, a layer up. This is NOT the tree's only schema walk: the other one,
`gen-demo-manifest.schema_fields()`, keys a field by `$def` NAME, so an inline
object has no owner to attribute a sub-key to and every `meta.ado` sub-key is
outside its reach - see the SCHEMA_ANCHORS comment for that measurement, and for
why the layer settles where the comparison goes. Two other shapes a vocabulary
takes here cannot be held to that coverage, and the section headed "the shapes a
vocabulary takes that the coverage table does not hold" says why: a
RECOMMENDED subset, and a nested level whose vocabulary is a set literal at its
`_unknown_keys()` call rather than a set on this module at all.

This module carries no `--selftest` of its own; its cases live in
`tests/test__manifest_vocab.py` - see
`tests/_harness.py`.
"""
import datetime
import os
import re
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
import _task_outputs  # noqa: E402  (strip_line_suffix: the one `:<digit range>` rule)


# --- vocabulary ------------------------------------------------------------------
# Two of these are terminal: `done` (it landed) and `cancelled` (it will not be
# done, and that is an answer - see the schema's $defs/status for why the word is
# `cancelled` and not `deprecated`). The tuple naming that pair is `_manifest_io`'s
# `TERMINAL`, re-exported from `_manifest_rules`: a phase signs off when every task
# is finished, and a claim on a finished phase is stale whichever way it finished.
# `held` is the word a person sets on purpose: work parked with a
# recorded reason, neither waiting on something a gate can name (`blocked`) nor
# ready (`pending`). It is not terminal - a held task is unfinished - so
# readiness never reads it as a settled dependency, and it is not `pending`, so the
# ready set skips it; the gate's blocked-task count does not include it either.
# It is APPENDED, so every older word keeps its place.
STATUS = ("pending", "in_progress", "blocked", "done", "cancelled", "held")
TESTS_MODE = ("tdd", "regression", "gate-only")
RISK = ("low", "med", "high", None)
# Two of these close a bug and they are not the same answer. `wontfix` says the
# report is real and the fix will not be made; `not_a_bug` says somebody looked and
# the reported behaviour is correct. A verified negative had no word at all, so an
# investigation that found nothing left no row and the next reader ran it again.
# Both are HUMAN verdicts — `_manifest_io.HUMAN_BUG_VERDICT` is the tuple that says
# so, and it lives there because that is where the derivation they beat lives.
BUG_STATUS = ("open", "triaged", "in_progress", "fixed", "wontfix", "not_a_bug")
# An id minted off the development branch carries a three-character branch suffix
# (`_id_shape`), so two branches cannot both mint `BUG-12`. Its one spelling is
# here because the pattern below and every allocator must agree on it.
ID_SUFFIX = r"(?:-[0-9a-z]{3})?"
# Read with Python's defaults ON PURPOSE: this pattern backs a finding, and it
# admitted an id ending in a newline or spelled with a non-ASCII digit in 3.0.1,
# so tightening it here would refuse a plan that validated then. The published
# schema's reading of the same pattern (ASCII digits, `$` as end of string) is
# applied by `_manifest_crossrefs.ecma_pattern`, as a warning naming 4.0.0.
BUG_ID_RE = re.compile(r"^BUG-\d+%s$" % (ID_SUFFIX,))
# A decision is the FOURTH kind of thing the plan holds and it wears no status
# vocabulary of its own: `STATUS` above is what it carries, so `_manifest_io`'s one
# resolver answers a `blockedBy` naming a decision exactly as it answers one naming
# a phase or a task. A private enum here would have been a blocker nothing could
# settle — a row that says a task is waiting and can never stop saying it.
DEC_ID_RE = re.compile(r"^DEC-\d+$")
# v0.33 proposals lifecycle (/audit:init park + /audit:propose). The vocabulary
# is enforced only on payload-bearing proposals — legacy free-form entries
# (pre-0.33 wrote whatever it liked here) stay warnings-at-most.
PROPOSAL_STATUS = ("proposed", "materialized", "dropped")
PROP_ID_RE = re.compile(r"^PROP-\d+%s$" % (ID_SUFFIX,))
# v0.44 `ado.origin`: where a linked work item came from. TWO values, because only
# two code paths write one — a push CREATE and a pull import — and a value nothing
# writes is a value nothing tests. ABSENT is the third state and is deliberately
# not spelled here: it means unrecorded, every surface says so, and defaulting it
# to "created" would put this plugin's name on a card somebody else made. The
# vocabulary lives at this layer because `_ado_drift` and this validator both
# need it, and a second tuple over there would be a second answer.
ADO_ORIGIN_CREATED = "created"
ADO_ORIGIN_IMPORTED = "imported"
ADO_ORIGIN = (ADO_ORIGIN_CREATED, ADO_ORIGIN_IMPORTED)

# --- segments: the FOLD over STATUS that every surface renders by ----------------
# `STATUS` is what a phase may SAY; a segment is what a reader ASKS of it — is this
# in motion, still to come, or finished. Three surfaces need that fold: the report's
# phase table, the panel's Overview select, and `/audit:status --view`.
#
# IT LIVES HERE, BESIDE THE TUPLE IT FOLDS, and that is a layer fact rather than a
# taste one. It was `_report_html`'s — and `_status_facts` is that module's
# layer-mate, so a status renderer could not have imported it (same layer is not
# downward) and would have had to keep a second copy. A vocabulary copied is as many
# vocabularies as there are copies, all of which agree until one of them learns a
# word. `overview.js`'s `segOf` is the JavaScript twin and is pinned by name in
# `test__panel_page.py`: no function crosses the two languages, so a pin is the only
# thing that can hold those two to one answer.
#
# The order is the reading order: work in motion first, then the queue, then the
# archive.
SEGMENTS = ("active", "pending", "archived")
# The two views a reader picks between, plus the escape hatch. `active` is the
# default and means "everything still to come or in hand" — active AND pending,
# because both are work nobody has finished.
VIEW_SEGS = {"active": ("active", "pending"),
             "archived": ("archived",),
             "all": SEGMENTS}


def segment_of(status):
    """Which segment a phase files under, from its ROLLED-UP status.

    in_progress and blocked are both "someone is (or should be) on this now";
    the archive holds both TERMINAL states — `done` (it landed) and `cancelled`
    (it will not be done) — because the question a reader asks of the top of
    this table is "what is left", and finished-by-dropping is finished.
    Everything else — pending, held, an unknown vocabulary value, a phase with
    no status at all — is work still to come. Unknowns land in pending on purpose:
    a segment that silently swallowed a typo'd status would hide the phase the
    validator is about to flag."""
    if status in ("done", "cancelled"):
        return "archived"
    if status in ("in_progress", "blocked"):
        return "active"
    return "pending"


# --- which derivation produced a task's `tests.gate` -----------------------------
# `/audit:task add` picks a task's gate from one of a handful of arms, and until
# this vocabulary existed it kept the answer as an English sentence it printed once
# and threw away. The result is that a narrow gate and a wide one read the same way
# in the manifest, and the validator's line about a task carrying the phase's gate
# verbatim had to guess which arm it was looking at -- so it asked a human to write
# the reason into the task's `description`, which is prose no rule reads.
#
# THE WORDS ARE THE ARMS, and the two that matter are the last pair: one says this
# PROJECT records no path-scoped spelling to narrow with, and the other says it does
# and this task named no file to point a gate at. That distinction is the whole
# question, and the derivation is the only thing that ever knew the answer.
#
# OPEN, LIKE EVERY OTHER VOCABULARY HERE: a word a newer plugin writes is not
# folded into one of these, because publishing a provenance nobody recorded is
# worse than rendering a word this build does not know.
GATE_BASIS = ("declared", "cleared", "tests.add", "files",
              "phase-no-spelling", "phase-no-paths",
              # `gate-only-no-suite`: the phase's own gate runs no suite at all
              # (`meta.phaseGate.exclude` removes every `meta.buildCommands`
              # key), so there is no wide gate left to narrow away from.
              # `failing-from-run` is written `failing-from-run:<runId>` - a
              # reader compares the word before the colon and looks the runId
              # up in the evidence ledger, and never parses it further, because
              # the schema calls a runId opaque.
              "gate-only-no-suite", "failing-from-run",
              # `files-no-suite`: a task with no `tests.add` names files and
              # none is a path some command of its spelling takes
              # (`_manifest_phases.slot_takes` under that command's own mode:
              # a suite, or a source where the command relates sources to
              # their tests) - so the runner has
              # nothing of this task's to be pointed at and the phase's gate
              # is the answer. Not `phase-no-paths`, which says the task named
              # no file at all and is repaired by naming one.
              "files-no-suite")

# The arms under which the phase's gate verbatim is the ANSWER rather than an
# unnarrowed default. `declared` is a caller naming the commands outright, which is
# the deliberate wide gate the validator's line used to ask for in prose;
# `phase-no-spelling` is the derivation reporting that nothing in this project
# records how its runner takes paths, so narrowing would be a guess.
# `gate-only-no-suite` joins them for the same reason as `phase-no-spelling`:
# a phase gate that runs no suite has nothing path-scoped to narrow FROM, so
# carrying it verbatim is an answer and not an unnarrowed default.
# `files-no-suite` joins them: the files are named and none is a suite, so
# narrowing to them (what the warning advises) is the fault it was made to avoid.
GATE_BASIS_ANSWERED = ("declared", "phase-no-spelling", "gate-only-no-suite",
                       "files-no-suite")


# --- which derivation produced a PHASE's `testGateDerived` -----------------------
# `phase.testGateBasis`'s vocabulary — SEPARATE from `GATE_BASIS` above, and
# deliberately so: `GATE_BASIS` is a TASK's `tests.gateBasis` word, read by
# `audit-task.py`'s writer and by `_manifest_phases`'s wide-gate-verbatim warning
# (`GATE_BASIS_ANSWERED`), and both of those readers ask about ONE task's own
# gate. Folding a phase-only word into that tuple would let a task claim a
# derivation no task ever goes through — nothing stops a caller writing
# `tests.gateBasis: "derived"` on a task, and the wide-gate warning would then
# read it as an answer rather than as the nonsense it is. A phase reads this
# tuple; a task's vocabulary never sees it.
#
# 'derived' = `derive-phase-gate.py` narrowed the phase's wide gate to a real
# subset it computed. 'derived-empty' = the same run computed nothing to narrow
# to — no task named this phase in `tests.add`, no coupling entry matched, no
# importer resolved, nothing changed, nothing last failed — so the WIDE gate
# stayed the answer for lack of anything narrower, the same standing
# `gate-only-no-suite` has in `GATE_BASIS_ANSWERED` above.
# 'wide: importers resolved to the full suite' = the derivation ran and an
# importer listing matched every suite file this runner would collect, so the
# wide gate IS the narrow answer rather than an unnarrowed default.
PHASE_GATE_BASIS = ("derived", "derived-empty",
                    "wide: importers resolved to the full suite")


# --- the third place, and the word every surface renders for it -----------------
# `meta.fullGate` names a THIRD gate beyond a task's own and a phase's sign-off
# gate - the full suite, coverage, an e2e pass - and `phase.mergedHead` is what
# lets a MERGED phase be asked whether that third gate ran clean on exactly its
# own work: the commit the merge brought the phase in with, so a full run's own
# HEAD containing it is the one fact that makes "this phase's tests passed" a
# claim about THIS phase rather than about whatever else has landed since. It
# has two readings, told apart by `mergedHeadAt` - see the `KNOWN_PHASE` entries
# for `mergedHead` and `mergedHeadAt` below.
#
# `VERIFIED` IS THE WORD, NOT THE SENTENCE. Every surface (status, report,
# panel, doctor) needs one word for "tests passed" AT EACH PLACE a gate can
# mean that - a task's own gate, a phase's sign-off gate, and the full run
# above - and "all tests passed" answers none of those, because it does not say
# which place is meant. Each word below names one place, in the order a change
# passes through them.
VERIFIED = ("task", "sign-off", "whole")

# The answers a MERGED phase's full-gate status can be, read by the
# evidence reader and rendered identically on every surface:
#   WHOLE        a green, measured, clean, verbatim full run's HEAD contains
#                this phase's `mergedHead` - the strongest claim this
#                vocabulary can make.
#   PROVISIONAL  the plan declares a `meta.fullGate` (so a third place
#                exists), but no full run's HEAD is yet known to contain this
#                phase's merge.
#   UNKNOWN      `mergedHead` is absent, so ancestry cannot be asked at all,
#                or git could not establish whether the newest relevant full
#                run contains it (a shallow clone, most often) - never
#                PROVISIONAL, which would claim a specific gap this phase does
#                not carry enough to name.
#   NOT_DECLARED the plan names no `meta.fullGate` at all, so the question
#                does not apply - the ABSENT-means-inert reading
#                `meta.fullGate`'s own schema description promises.
FULL_STATUS_WHOLE = "whole"
FULL_STATUS_PROVISIONAL = "provisional"
FULL_STATUS_UNKNOWN = "unknown"
FULL_STATUS_NOT_DECLARED = "not_declared"
FULL_STATUS = (FULL_STATUS_WHOLE, FULL_STATUS_PROVISIONAL,
              FULL_STATUS_UNKNOWN, FULL_STATUS_NOT_DECLARED)

# The one sentence for an evidence-ledger read that failed, as a `%s` template
# the caller fills with the error. It sits beside UNKNOWN because that is the
# answer it most often explains: a merged phase whose full run nobody could look
# up. Held here, at the floor, so every surface that reports the failure - the
# report's badges, the panel's payload, both full-run blocks, the doctor's
# ledger checks - fills one template instead of wording it again. A failure to
# RESOLVE where the ledger lives is a different fact, so it has a template of
# its own just below.
LEDGER_READ_FAILED = "the evidence ledger could not be read: %s"
# ...and the one for failing to find WHERE that ledger lives - the project, its
# config or its git root - before any read was tried. A separate sentence,
# because the repair is a different one.
LEDGER_LOCATION_FAILED = "where the evidence ledger lives could not be resolved: %s"


# --- review-only: a gate entry that is a read, never a command --------------------
# Held at the floor because two layer-mates need it: `_manifest_phases` keeps such
# an entry out of a new phase's gate, and `_evidence_io` keeps it out of the full
# gate every reader counts a recorded run against. `_manifest_phases` re-exports
# these names, so there is one rule and not two that agree until one learns a key.
REVIEW_ONLY_PREFIX = "review-only:"
# The `buildCommands` keys `_gate_feed.OFFERED_GATES` marks `runs: False` - a read
# of the diff's prose with no command form. `_gate_feed` sits above this module
# and may not be imported from here, so the fact is written twice and
# `test__gate_feed` pins the two equal. NOT named `*_KEYS` here: on this module
# that suffix means a subset of the schema's own keys (as `CLAIM_KEYS` is),
# and these are `buildCommands` names a plan chooses, with no schema
# level to anchor to. `_manifest_phases` re-exports it as `REVIEW_ONLY_KEYS`.
REVIEW_ONLY_GATES = ("claimsMatchCode",)


def is_review_only(value):
    """Whether a `buildCommands` value declares itself a read, not a command:
    it BEGINS with `review-only:` (any case, leading blanks allowed). A command
    that merely mentions the word is a command."""
    return (isinstance(value, str)
            and value.strip().lower().startswith(REVIEW_ONLY_PREFIX))


def review_only_keys(build):
    """The `buildCommands` keys that are never gate commands: the catalog's
    read-only keys, and any key whose value declares itself `review-only:`,
    in `buildCommands` order."""
    if not isinstance(build, dict):
        return []
    return [k for k, v in build.items()
            if isinstance(k, str) and (k in REVIEW_ONLY_GATES or is_review_only(v))]


def review_only_entry(entry, build):
    """Whether gate `entry` is a read rather than a command, judged on the
    entry and its RAW `buildCommands` value - before any `nodePreamble` is
    put in front, which would hide the prefix from a reader of the resolved
    command. A catalog read-only key is one whatever its value says; an
    entry naming no key is judged as the literal it is."""
    if not (isinstance(entry, str) and entry.strip()):
        return False
    build = build if isinstance(build, dict) else {}
    return entry in REVIEW_ONLY_GATES or is_review_only(build.get(entry, entry))


# --- sign-off only: a gate key that is a step of the sign-off, never a gate step --
# The second category of `buildCommands` key that no gate defaults to, beside the
# review-only one and asked in the same places. A review-only key is a read with no
# command; this is a command that must not run as an ordinary gate step, because
# the sign-off runs it once, over the files the phase changed, and it may mutate
# the tree to prove a guard red - run on every task and phase gate it would do so
# under whoever is gating. The drive reads the key name from here, so the name the
# driver runs and the name the default gate skips cannot be renamed apart.
LINT_PROBE_KEY = "lintProbe"
# Not `*_KEYS` here, for the reason `REVIEW_ONLY_GATES` is not: these are names a
# plan chooses under `buildCommands`. `_manifest_phases` re-exports it as
# `SIGNOFF_ONLY_KEYS`. The lint probe is the first member.
SIGNOFF_ONLY_GATES = (LINT_PROBE_KEY,)


def signoff_only_entry(entry):
    """Whether gate `entry` names a sign-off-only key. By NAME and not by value:
    what makes the key a sign-off step is the role the plan gives it, not the
    command it points at, and an entry that is a literal command is a command."""
    return isinstance(entry, str) and entry.strip() in SIGNOFF_ONLY_GATES


def signoff_only_keys(build):
    """The `buildCommands` keys that run at sign-off and are never gate steps,
    in `buildCommands` order; none for a `buildCommands` that is not an object."""
    if not isinstance(build, dict):
        return []
    return [k for k in build if signoff_only_entry(k)]


# --- the pre-gate: the project's fast must-pass check -----------------------------
# One name a plan chooses under `buildCommands`, beside the two categories above:
# the command that tells a writer in seconds whether its change is broken at all.
# A `buildCommands` entry rather than a new `meta` key because that map is the
# one place a plan already spells commands - the schema holds its values to
# strings, `/audit:task build-command` already sets and drops a key in it, and
# `nodePreamble` already goes in front of it - so a second home would be a second
# spelling of the same command. One command, because the map's values are
# strings: a project with several joins them with `&&`, which is how its other
# entries already do it. Not `*_KEYS`, for the reason `REVIEW_ONLY_GATES` is not.
PRE_GATE_KEY = "preGate"
_PRE_GATE_UNUSABLE = ("meta.buildCommands.%s is %s - it must be one non-blank "
                      "command to run")


def pre_gate_command(build):
    """`(command, problem)` - the plan's declared pre-gate, read off its
    `buildCommands`, in exactly one of three shapes.

    `(None, None)`: none is declared. The key is matched by its exact name, so a
    near-miss spelling (`pregate`, `pre-gate`) is an ordinary entry and not a
    pre-gate under a typo, and a `buildCommands` that is not an object declares
    nothing. `(command, None)`: the raw value, which the caller puts through
    `nodePreamble` the way every gate entry is. `(None, problem)`: the key is
    there and its value cannot be run - blank, not a string, or a `review-only:`
    read, which is never a command - and the sentence names which, so a caller
    says the pre-gate is unusable instead of answering as if none were declared."""
    if not isinstance(build, dict) or PRE_GATE_KEY not in build:
        return None, None
    value = build[PRE_GATE_KEY]
    if not isinstance(value, str):
        return None, _PRE_GATE_UNUSABLE % (PRE_GATE_KEY,
                                           "not a string (%s)" % (type(value).__name__,))
    if not value.strip():
        return None, _PRE_GATE_UNUSABLE % (PRE_GATE_KEY, "blank")
    if is_review_only(value):
        return None, _PRE_GATE_UNUSABLE % (PRE_GATE_KEY,
                                           "a `review-only:` read, not a command")
    return value, None


# --- a mute's expiry: one reading of `meta.muted[].until` -------------------------
# The validator warns on an expired mute and the test-gate runner refuses to honour
# one; if the two parsed the date or read the clock differently, a mute could read
# expired to one and live to the other on the same morning. So both ask here. The
# date is a UTC calendar day in `YYYY-MM-DD` and is INCLUSIVE: a mute until a given
# day still holds on that day and is expired from the next one.
_MUTE_UNTIL_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def mute_until(value):
    """`meta.muted[].until` as a `datetime.date`, or None when it is not one.

    None is the answer for a missing value, a non-string, the wrong shape and an
    impossible day alike: the caller names the entry as unreadable, and never
    guesses a date for it.
    """
    if not isinstance(value, str) or not _MUTE_UNTIL_RE.match(value):
        return None
    try:
        return datetime.date(int(value[:4]), int(value[5:7]), int(value[8:10]))
    except ValueError:
        return None


def mute_today():
    """The calendar day an expiry is graded against: TODAY IN UTC.

    UTC because every timestamp the evidence ledger writes is UTC, so a run
    stamped just after midnight and the day its mute is graded on are the same
    day. A local-clock read would let the validator and the runner disagree
    about one mute for the hours between the two midnights. Callers that grade
    an expiry take the day from here and never choose a clock themselves.
    """
    return datetime.datetime.now(datetime.timezone.utc).date()


def mute_expired(until, today):
    """True when a mute whose `until` parsed to `until` no longer holds on `today`.

    Both arguments are `datetime.date`; an unparseable `until` is the caller's to
    report, because "expired" and "cannot tell" are different repairs.
    """
    return until < today


# Known keys per level. Unknown keys are WARNINGS (typo catcher), never findings
# — additionalProperties stays permissive for forward/backward compatibility.
# The "legacy" names below were removed from the schema in v0.3.0 but remain
# silently accepted in pre-0.3 manifests.
KNOWN_ROOT = {"$schema", "meta", "phases", "fileIndex", "bugs", "deferred",
              "proposals",
              # The record of what was DECIDED about this plan, so an approval is
              # held where the work is planned instead of in a conversation
              # nothing can read back:
              "decisions"}
KNOWN_META = {"version", "repo", "title", "createdISO", "node",
              "developmentBranch", "branchPrefix", "gitRoot", "reviewSkill",
              # v0.44: branch-naming convention. Supersedes branchPrefix, which
              # stays valid — an existing manifest must keep producing the same
              # names. _check_branch_naming reads meta.branch first.
              "branch",
              # v2.1: what sign-off does once the tasks are done — merge, remove the
              # worktree, delete the branch. Beside developmentBranch (the target)
              # and branch (the name) rather than in the config file, so branch
              # decisions have one home. _branch.merge_policy reads it.
              "merge",
              "runtimeBoot", "nodePreamble", "commit", "buildCommands", "ado",
              # report rendering (render-report.py): narrative summary box +
              # custom output-file basename. Neither affects orchestration.
              "reportSummary", "reportBasename", "reportGitAuthors",
              # v0.28: the registry a phase's `area` tag can name (_areas.py).
              # Registration is optional in both directions — see _check_areas.
              "areas",
              # The plan-wide default skill list `_areas.resolve_skills` reads
              # before area defaults (the phase's tagged areas, then every area
              # whose root holds a declared file) and a task's own, so a phase with no area
              # still resolves skills. `_areas.validate_default_skills` is the
              # shape check, called from `_manifest_phases._check_areas`.
              "defaultSkills",
              # When this plan could first have recorded a test run at all, so a
              # plan adopted mid-flight reads its pre-recorder work as impossible
              # to evidence rather than as unevidenced. Written ONCE by
              # `_evidence_io.write_evidence_since` on the first `--record` that
              # finds it missing; the evidence ledger is the second, independent
              # source, and the boundary is the EARLIER of the two.
              "evidenceSince",
              # From when the plan's trail is meant to be complete. Stamped by
              # `audit-task.py start` on a plan that records none, and moved
              # afterwards only by `audit-task.py trail-since`, which leaves its
              # own journal row.
              "trailSince",
              # The newest full run of any verdict, in a task record's shape, and
              # the newest MEASURED one in a held run's shape - written together
              # by `_evidence_io.write_full_record` in one save of the index.
              "lastFullRun",
              "lastMeasuredFullRun",
              # token metering, read by the COMMANDS (the hooks read their own
              # copy from .claude/audit.config.json — the plugin's standing split):
              # ledgerDir, showCost, pricingAsOf, pricing.
              "usage",
              # The one phase-gate default. `always` and `exclude` are the
              # only declared way to shape what a NEW phase's gate starts as -
              # absent means today's behaviour exactly, every buildCommands key in
              # buildCommands order. `_manifest_phases.phase_gate_default` is the
              # one reader.
              "phaseGate",
              # Advisory cost budget for a phase's gate, in milliseconds.
              # Absent = nothing is graded on cost, same shape as `budgetUSD` one
              # level down.
              "gateBudgetMs",
              # What a derived phase gate LEARNED beside its declared arms — a
              # test that has, in practice, gone red for a change none of them
              # would have named. Absent/empty = no coupling learned yet, which
              # is today's behaviour: the derivation still runs on
              # tests.add/importers/changed/lastFailed alone.
              # `_manifest_phases._check_coupling` is the shape check.
              "coupling",
              # The buildCommands keys naming the THIRD PLACE tests can pass at
              # (full suite, coverage, e2e), beyond a task's own gate and a
              # phase's sign-off gate. Absent = this plan names no third place,
              # so no phase is ever provisional for lack of one. See `VERIFIED`
              # and `FULL_STATUS` below.
              "fullGate",
              # Test suites QUARANTINED: each entry names a test path, why, who
              # owns it, the day it stops holding, and the bug tracking it. A
              # muted suite's failure is recorded but does not fail a run.
              # Absent = nothing is quarantined and every failure blocks.
              # `_manifest_rules._check_muted` is the shape check, and
              # `mute_until`/`mute_expired` above are the one reading of `until`.
              "muted",
              # The rest are NOT in the schema, and the reason for each is in
              # `OFF_SCHEMA` below rather than here - one copy, and a lint that
              # goes red when it stops being true. (The comment that stood here
              # said `audit.md` reads workspaceRoot as a fallback; the file has
              # been `reference/orchestrator.md` for some time, which is what an
              # unchecked reason costs.)
              "notes", "baseCommit", "workspaceRoot",
              "signOffChecklist", "autoMode", "modelPolicy", "testPolicy",
              "reviewPolicy", "skillsPolicy", "statusLegend"}
# WHO WRITES EACH meta.ado KEY -- a human, or a command. `KNOWN_ADO` says a
# key is legal and says nothing about how it gets there, and that silence is the
# gap: a precondition a gate refuses on, with no way to satisfy it but hand-editing
# the manifest, is a gate people switch off. Splitting the set is what makes
# "reachable" a question something can answer.
#
# CACHES are written by a command and only by a command: they carry a `fetchedAt`
# and a `basis`, and a human typing one would be forging evidence. An editor for
# them would be wrong, not missing.
ADO_CACHES = frozenset(["connection", "hierarchy", "parentCandidates"])

# The keys a PERSON sets, derived rather than typed a second time: a new key added
# to `KNOWN_ADO` lands here automatically and has to be classified, which is the
# whole point of a partition over a list.
def ado_settings():
    """The `meta.ado` keys a human is expected to set, as a sorted list."""
    return sorted(KNOWN_ADO - ADO_CACHES)


# Settings the panel's ADO card offers NO control for, each with the reason.
#
# IT IS EMPTY, AND THAT IS THE CLAIM. Measured against the card rather than
# guessed: `identityMap` has a pair editor, `comments` a checkbox each, `fields` a
# nested editor, `onComplete.remainingWork` a number box with a "never" twin. The
# first draft of this table exempted all four on reasoning, and every one of the
# four was wrong - which is why the browser check below walks the RENDERED card
# instead of trusting a list, and why this table ships with nothing in it.
#
# A row here is a claim that a key is better set some other way, not a backlog
# entry. Anything with neither a control nor a row fails the build.
ADO_NO_CONTROL = {}


# Keys inside meta.ado (the connector config). Enumerated since the v2 connector
# so a typo like `identitymap` or `statemap` draws a did-you-mean warning instead
# of silently disabling the feature it was meant to configure.
KNOWN_ADO = {"organization", "project", "areaPath", "iterationPath", "types",
             "identityMap",
             # connector v2:
             "enabled", "echo", "phaseWorkItems", "stateMap", "onComplete",
             "comments", "sprint", "pull",
             # ENH-1: personalizable provenance tag (default "audit-plugin";
             # null = no tag):
             "tag",
             # U4: what a work item must look like to BELONG on this board -
             # required fields, description skeleton, tag vocabulary, parent.
             # A property of the board, so absent means "no standard to meet".
             "conventions",
             # U4: the EXISTING work item audit phases hang under, so the work
             # lands inside a team's backlog rather than beside it. Still read,
             # still right for "all of this audit hangs under Feature X", and
             # the FALLBACK now that a phase may declare its own `adoParent`.
             "parentWorkItem",
             # U-FIELDS: the other half of `conventions`. That block can only
             # REFUSE, and the connector's create payload had no way to supply a
             # governed board's required fields - so the honest standard gated
             # out every CREATE. This one is what the manifest SUPPLIES, per
             # work item type. Absent = today's behaviour exactly.
             "fields",
             # U-PARENT: the two caches /audit:sync parents writes. Both are
             # EVIDENCE - a `fetchedAt` and a basis each - and neither is
             # authored: `hierarchy` is this project's own type ranks (asked,
             # never shipped: the same payload's bugsBehavior puts a Bug in a
             # different place on the next board), `parentCandidates` is a
             # picker's convenience and never an authority.
             "hierarchy", "parentCandidates",
             # U-CONNECT: the third cache, written by `/audit:sync connect` and
             # the same EVIDENCE shape as the two above - what a read-only probe
             # proved about this board, and when. It holds the auth PATH in
             # effect (never a credential, and never a name that could be one),
             # because that is the only thing that makes a later 401 readable:
             # a stored PAT that worked on a named day and stops is an expired
             # token rather than a broken configuration. No expiry DATE, since
             # neither transport can be asked for one.
             "connection"}
# Keys inside meta.branch (the naming convention). Enumerated for the same reason
# meta.ado is: a typo like `slugMaxLen` or `defaulttype` would otherwise be a
# convention that silently never applies.
KNOWN_BRANCH = {"template", "defaultType", "types", "initials", "slugMaxLength"}

# Keys inside meta.merge (what sign-off does after the tasks are done). Enumerated
# for the same reason, and the cost of a typo here is worse than a convention that
# never applies: `removeWorktrees` instead of `removeWorktree` reads as ABSENT, and
# absent reads as ON — so a switch somebody turned off would stay on, silently, and
# the thing they were protecting would be deleted.
KNOWN_MERGE = {"auto", "removeWorktree", "deleteBranch"}

KNOWN_PHASE = {"id", "title", "status", "model", "blockedBy", "docs",
               "description", "desiredOutcome", "testGate", "baseRef", "branch",
               "mergedAt", "review", "reviewFindings", "summary", "tasks",
               # v0.44: this phase's own fork/merge target and branch type.
               # parentBranch resolves phase -> meta.developmentBranch, the same
               # chain reviewSkill uses; branchType names the {type} segment.
               "parentBranch", "branchType",
               # When this phase entered in_progress. The task-level twin of the
               # same name, and it exists because only one writer used to promote
               # a phase at all: a plan driven from the command line left every
               # phase pending, so nothing recorded when the work began.
               "startedAt",
               # v0.16: per-phase review skill override + app/team area tag
               "reviewSkill", "area",
               # connector v2: phase-level work item link, written by /audit:sync
               # when meta.ado.phaseWorkItems is true:
               "ado",
               # U-PARENT: which EXISTING work item THIS phase hangs under,
               # overriding meta.ado.parentWorkItem for this phase alone. A
               # SIBLING of `ado` and never a field inside it, because `ado` is
               # an adoLink sync writes and this is authored:
               "adoParent",
               # U-BOARD: whether this phase belongs on the shared board at all.
               # Absent means yes. `false` is DELIBERATELY untracked, which is a
               # different thing from unlinked - and telling them apart is the
               # whole point: an internal phase reported as unlinked forever is a
               # permanent false positive in the drift lens. Authored, like
               # `adoParent` and unlike `ado`:
               "adoTracked",
               # v0.19: optional spend budget for this phase, in USD. Optional on
               # purpose — most phases will not carry one, and the surfaces render
               # an absent budget as "—" rather than as 0% or 100%.
               "budgetUSD",
               # The request a phase was planned from, verbatim, and the choices
               # it left open; written by `audit-task.py add --from-file`, read by
               # the sign-off reviewer's brief.
               "request", "openChoices",
               # `review.perTask` as it read when the phase's first task
               # started, written once so the live config stops being read for
               # this phase; each task copies it. Its words are the schema
               # enum's.
               "reviewPerTask",
               # `review.taskReviewRisk` recorded the same way, so a list
               # rewritten partway through skips no review the phase owes.
               "reviewTaskRisk",
               # The phase reviews recorded, one per head its brief was
               # computed at, which `audit-task.py finding --role reviewer`
               # writes; `_filed_returns` makes and reads them, and the schema
               # alone states their shape.
               "reviewerRecords",
               # v0.15 sharded layout: an index stub points at its shard file and
               # may carry an optimistic parallel-run claim (both surface on the
               # assembled phase via _manifest_io):
               "shard", "claim",
               # Which phase the orchestrator reaches for first among the work
               # that is ALREADY ready. INDEX-ONLY in the sharded layout, like
               # `claim` (_manifest_io.INDEX_ONLY_FIELDS), and never a permission:
               # a dependency always wins, so a pinned phase that is blocked is
               # skipped and the skip is reported.
               "priority",
               # A POINTER at the run that last exercised this phase's
               # `testGate`, plus the verdict it cached. Declared here so the
               # typo-catcher stops warning about a real key; the schema's
               # `$defs/testEvidence` owns the shape and the `status`
               # vocabulary, and NOTHING in this module restates either. There
               # is no `_unknown_keys()` call at that level to read a set from,
               # so a set of literals for it would be anchored, drift-checked
               # and green from the moment it appeared while an unknown key
               # inside a block stayed exactly as silent - which is this
               # module's own KNOWN_CLAIM argument, one nesting level over.
               "testEvidence",
               # The newest recorded run of this phase's gate, whole, written by
               # `run-test-gate.py --record` in the write that derives the
               # pointer above from it. `$defs/lastRun` owns the shape, for
               # `testEvidence`'s reason, and absent means what its absence does.
               "lastRun",
               # The timed stages the drive recorded for this phase, one entry
               # per stage; `$defs/phaseStageTiming` owns the shape and absent
               # means no stage was timed.
               "stageTiming",
               # Which derivation produced `testGateDerived` below — the phase
               # twin of a task's `tests.gateBasis`, and open the same way:
               # absent reads as an unnarrowed default rather than as
               # 'derived and empty on purpose'. See `PHASE_GATE_BASIS`.
               "testGateBasis",
               # What `derive-phase-gate.py` computed for this phase's sign-off
               # gate, beside the wide `testGate` array — never in place of it.
               # Absent means "meta.phaseGate.mode has never derived for this
               # phase", the same reading `testEvidence`'s absence gets.
               "testGateDerived",
               # The commit ancestry is asked about for THIS phase's merge,
               # written only by close-phase.py: the oldest commit on the
               # parent's first-parent chain that contains the tip (the commit on
               # that chain that brought the tip in - the tip itself for a
               # fast-forward, the merge commit for a direct merge, the parent's
               # merge of an intermediate branch for a nested one), or - when
               # `mergedHeadAt` is present
               # - the parent's head when it was recorded after the fact. Absent means ancestry cannot be asked
               # at all, so the phase reads `unknown` rather than `provisional` -
               # see `FULL_STATUS` below.
               "mergedHead",
               # The moment close-phase.py recorded `mergedHead` AFTER the fact,
               # with the branch gone: `mergedHead` is then the parent's head at
               # that moment. Absent means it is the recovered commit described
               # on `mergedHead` above.
               "mergedHeadAt",
               # The phase's newest CI run, written only by `full-gate.py
               # --ci-run` (or `--ci-unreported`); `$defs/ci` owns the shape.
               # Absent means no run was recorded, not that CI was green.
               "ci",
               # The drive's newest stop at a decision and newest answer, written
               # only by `drive-phase.py`; `$defs/drive` owns the shape. The
               # answer path reads a waiting decision from here.
               "drive",
               # The full runs the phase's full-gate status is read from,
               # written only by a recorded full run
               # (`_evidence_io.hold_full_run`); `$defs/fullGateRuns` owns the
               # shape. Absent means the plan holds no such run for the phase.
               "fullGateRuns",
               # not in the schema; reason in `OFF_SCHEMA` below:
               "signOff"}
# Recommended keys on a parallel-run claim — soft: a claim that omits one draws a
# warning from `_manifest_phases._check_claim`, never a finding. NARROWER than the
# schema's `claim` properties on purpose (`at` is written BY a claim, not asked OF
# one), so the only comparison with the schema that fits it is containment, not
# coverage — see the section on the shapes the coverage table does not hold, below.
# `host` is in the schema and deliberately NOT recommended: the claim lives in a
# committed shard, so a machine name there is published, and `audit-task start`
# writes none - recommending it would warn on every claim the plugin itself writes.
CLAIM_KEYS = ("sessionId", "branch")
KNOWN_TASK = {"id", "title", "status", "model", "skills", "blockedBy",
              "dependsOn", "files", "docs", "description", "tests", "outcome",
              "commit", "attempts", "maxAttempts", "startedAt", "completedAt",
              "risk", "verifiedBy", "bugId", "ado",
              # U-PARENT: this task's own parent, honoured when
              # meta.ado.phaseWorkItems is false and INERT (warned, never
              # silently dropped) when it is on:
              "adoParent",
              # workstream B: written by /audit:task move -- {id, phase, at},
              # the durable half of the mapping (the other half is the
              # journal's task.move row):
              "movedFrom",
              # Written by /audit:task amend: the cancelled task names the id
              # that replaced it (`supersededBy`), and the successor carries
              # `{id, reason, at}` of the task it replaces (`replaces`):
              "supersededBy", "replaces",
              # Why a task is `blocked`, beside the status `/audit:task block`
              # sets, and the append-only `{at, text}` log `/audit:task note`
              # writes - the one addition a started task still takes:
              "blockedReason", "notes",
              # The task-level twin of the phase key above: the same $def, the
              # same pointer-not-truth rule, and the same reason no vocabulary
              # for its contents lives here. See the comment on KNOWN_PHASE.
              "testEvidence",
              # The newest recorded run of this task, whole - the task twin of
              # the phase key, under `testEvidence`'s reason again.
              "lastRun",
              # What happened to the red-first proof, which `testEvidence` cannot
              # say: that block records whether the gate passed, this one whether
              # the assertion it ran was ever watched failing. Task-level only -
              # a proof is made for one assertion by one executor, and a phase has
              # no attempt of its own to record. Its three words live in the
              # schema's `redFirst` enum for the same reason `testEvidence.status`
              # does: a set here would be anchored, drift-checked and green while
              # a wrong word stayed exactly as accepted.
              "redFirst",
              # Whether the closed diff does what `description` asked, which
              # neither `testEvidence` nor `redFirst` beside it can say - a
              # gate proves the suite is green and says nothing about whether
              # the green change is the change somebody wanted. Declared here
              # for `testEvidence`'s reason exactly: the schema's
              # `$defs/intentCheck` owns the shape and the `answer`
              # vocabulary, and nothing here restates either.
              "intentCheck",
              # The files this task PRODUCES rather than edits, as anchored
              # patterns. Apart from `files` because the two answer different
              # questions: `files` is the review scope and every entry owes a
              # `fileIndex` row, and a document a run writes cannot be enumerated
              # before the run makes it. What such a pattern may be is
              # `_task_outputs.output_pattern_problem` and is deliberately NOT
              # here: the plan gate has to ask that rule on the per-tool-call
              # path, and the premise at `SCHEMA_ANCHORS` below is that nothing
              # on that path loads this module.
              "outputs",
              # The `review.perTask` value this task's work began under, kept
              # so a key switched mid-phase or a move to another phase does
              # not change how its answers are owed; and the review findings
              # it was added to fix, the one thing that lets a task under
              # `phase` close `not-asked`. The words of the first are the
              # schema enum's, for `redFirst`'s reason above.
              "reviewPerTask", "fixes",
              # `review.taskReviewRisk` as this task's work began under it,
              # kept for the same reason as `reviewPerTask`.
              "reviewTaskRisk",
              # Where the task's wall time went: the first start, which a
              # restart's `startedAt` cannot keep, and one entry per measured
              # stage. Its kinds and keys are `_task_timing`'s tables, not a
              # set here - one module builds, grades and sums the record, and
              # its suite holds those tables to the schema's `timing` and
              # `timingStage` definitions.
              "timing",
              # The sessions the task's current start ran, which the step
              # driver writes and reads back to resume one. Its shape is the
              # schema's alone: nothing here restates the entry's fields.
              "sessions",
              # The paths a writer's session widened the task by at its edits,
              # written by `audit-task.py scope --in-session` in the same
              # locked write that declares each: the count
              # `_autonomy.SESSION_WIDEN_BOUND` bounds.
              "sessionWidens",
              # The writer's claims, proof and changed paths for the current
              # start, one record each round replaces; `_filed_returns` makes
              # and reads it, and the schema alone states its shape.
              "writerClaim",
              # The reviewer's answer for the current start, recorded once by
              # `audit-task.py finding --role reviewer`; `_filed_returns` makes
              # and reads it, and the schema alone states its shape.
              "reviewerRecord",
              # The marker of the task's current start: its moment, a count
              # and the name of the record of the tree's dirty paths this
              # clone keeps - `_scoped_commit` writes and reads it, and the
              # schema alone states its shape.
              "startSnapshot",
              # not in the schema; reason in `OFF_SCHEMA` below:
              "details"}
KNOWN_BUG = {"id", "title", "status", "severity", "reportedAt", "reportedBy",
             "description", "repro", "expected", "actual", "files", "taskId",
             "fixedIn", "notes", "ado"}
KNOWN_DECISION = {"id", "title", "status", "question", "answer", "decidedBy",
                  "decidedAt", "notes", "files"}
KNOWN_PROPOSAL = {"id", "name", "status", "origin", "scope", "benefit",
                  "technicalNote", "openQuestions", "createdISO", "payload",
                  "materializedAs", "materializedAt",
                  # The branch a proposal was parked on: sign-off lists what a
                  # branch parked once that branch lands.
                  "branch",
                  # The drop pair, mirroring the materialize pair. `notes` was
                  # tolerated OFF-SCHEMA for as long as `/audit:propose drop` was
                  # its only writer; it is declared in the schema now that the
                  # panel can drop too, and the validator requires it once a
                  # proposal is dropped rather than trusting prose to ask.
                  "notes", "droppedAt"}


# --- the blocks a fix task owes --------------------------------------------------
# The key of a fix task's `tests` naming the staged blocks of its
# `failing-from-run` run it owes, `{suite: [label]}`: the red traced to one
# task, so two fix tasks opened from one run never each owe the other's red.
# Absent, the task owes every red block of the run.
FAILING_BLOCKS_KEY = "failingBlocks"


# --- the schema these sets answer to ---------------------------------------------
# Every `KNOWN_*` set above restates vocabulary that `schema/audit-plan.schema.json`
# already defines, and until this section existed NOTHING compared the two: the
# schema could gain a property and the set beside it stayed behind in silence, which
# is a warning-on-a-real-key for as long as nobody noticed.
#
# LINTED, NOT DERIVED. Three reasons, in order of weight:
#
# 1. THE SETS ARE DELIBERATELY WIDER THAN THE SCHEMA. Some keys above have no
#    schema counterpart at all — `OFF_SCHEMA` names each one and says why. They are
#    legacy or tolerated spellings the schema dropped in v0.3.0 and the orchestrator
#    still accepts in a pre-0.3 manifest. Derivation can express "equal to the
#    schema"; it cannot express "wider". A derived set would either start warning
#    about `signOffChecklist` on every 0.2.0 manifest that still validates, or need
#    this same hand-written table unioned back on — at which point the literal is
#    back and only harder to read.
# 2. THERE IS MORE THAN ONE SCHEMA WALK IN THIS TREE AND ONLY ONE OF THEM CAN SEE
#    THESE KEYS. `_help.fields()` chases `$ref`, `$defs`, `items` and
#    `additionalProperties` and keys what it finds by DOCUMENT PATH
#    (`meta.ado.conventions`), which is the shape a per-LEVEL known-key set needs.
#    `gen-demo-manifest.schema_fields()` is the other one, and it asks a different
#    question — does a FIXTURE exercise the schema — so it keys a field
#    `<owner>.<field>` with the owner a `$def` NAME, and its own docstring says why
#    it must: "owners are named things only". `meta.ado` is an INLINE object with no
#    `$def`, so that walk records `meta.ado` as one leaf of `meta` and stops; no
#    owner it knows is `ado` and no field it reports is owned by `ado`, which puts
#    every key `KNOWN_ADO` guards outside its reach. `KNOWN_ADO` is precisely the
#    level this check exists for, so "reuse the demo generator's walk" — the obvious
#    suggestion, and one that has been made here — would have dropped that level in
#    silence. Two walks, two questions; not one walk duplicated.
#
#    THAT IS ASSERTED, NOT STATED. This comment said the opposite — one walk, only
#    walk — in three places at once for as long as nothing counted, and a uniqueness
#    claim with nothing counting is how it got there. `mv34` and `mv35` in
#    `tests/test__manifest_vocab.py` print the owners and the counts
#    and go red the day the other walk COULD answer this question, and `mv36` fails
#    if a file arrives that this paragraph does not account for:
#
#      grep -rln '[$]defs' plugins/audit/scripts/    # both walks, and this comment
#
#    LAYER, WHICH SETTLES WHERE THE COMPARISON GOES. `_help` sits above this module and
#    `gen-demo-manifest` is an entry point above it. This module is at the floor
#    because its importers ALL sit above it - the graph command in the docstring
#    prints them, and `_deps._layer_of` their layers - so reaching either is an
#    upward edge
#    `_deps.layer_violations()` fails — and the alternative, another walk written
#    here, is the duplication being removed rather than deleted. So the COMPARISON
#    lives with the walk it uses, in `_help.schema_vocab_drift()`, and this module
#    states the two things it is the right place to state: WHERE in the schema each
#    set lives, and WHICH of its keys the schema does not have.
# 3. Deriving costs a fraction of a millisecond per process, against an import that
#    already costs milliseconds. The read, the `json.loads` and the `_help.fields()`
#    walk are one call; the import it would join is the other half of the pair:
#
#      S=plugins/audit/scripts
#      PYTHONPATH=$S/config python3 -m timeit -s 'import _help' '_help.manifest_fields()'
#      PYTHONPATH=$S/manifest python3 -X importtime -c 'import _manifest_vocab'
#
#    THE FIGURES ARE NOT WRITTEN DOWN, AND THAT IS THE REPAIR. They were, with
#    the schema's byte count beside them, and naming the tree is the only reason the
#    rot was catchable at all — but a timing here moves with the SCHEMA and with the
#    INTERPRETER independently, and re-running the first line above returned
#    essentially the figure recorded next to a byte count the file had long outgrown.
#    Repeats on one machine disagree, too. A number that can be stale and still look
#    right is not a basis; the command is, and it measures the checkout you are
#    standing in. Run both lines on the machine you care about — this is CPU,
#    interpreter version and page cache, so a millisecond taken from someone else's
#    laptop was never checkable here in the first place.
#
#    This is the WEAKEST of the three and is recorded so nobody re-argues it from the
#    usual premise: nothing on the per-tool-call hook path imports this module, so the
#    cost would land on `validate-manifest.py` and the panel, not on every edit.
#
#    THAT PREMISE IS ASSERTED, NOT STATED. `hooks/` may not import `scripts/` at all,
#    so the exposure is what they RUNTIME-load by basename through
#    `_config.find_script()` — `_manifest_io.py` among them — and what those in turn
#    import. All but one of those roots is a layer-mate of this module, where
#    `_deps.layer_violations()` refuses the edge as not strictly downward; the
#    exception is `usage_ledger.py`, higher up, which `meter-usage.py` loads on every
#    tool call, so an `import _manifest_vocab` there would be legal, downward and
#    silent. `mv37` in `tests/test__manifest_vocab.py` walks the real
#    import graph out of those roots and goes red the day one of them reaches here.
#
# `SCHEMA_ANCHORS` says where each set is defined, spelled as the dotted path
# `_help.fields()` produces and `_help.COMPOSITION_PATHS` already uses; `""` is the
# document root. A property the schema gains at one of these anchors, and this module
# does not have, is a NAMED failure out of `_help.schema_vocab_drift()`.
#
# `CLAIM_KEYS` IS NOT ANCHORED HERE, AND THAT IS NOT AN EXEMPTION. It is not a
# known-key set at all: it is the RECOMMENDED subset `_manifest_phases._check_claim`
# warns about when a claim omits one, so being NARROWER than the schema is the rule
# working rather than drift. Holding it to "covers the anchor" would fail a correct
# set, and a lint that fails its own remedy is a lint people route around. It answers
# to containment, which asks the other question - see the section on the shapes
# the coverage table does not hold, below.
SCHEMA_ANCHORS = (
    ("KNOWN_ROOT", ""),
    ("KNOWN_META", "meta"),
    ("KNOWN_ADO", "meta.ado"),
    ("KNOWN_BRANCH", "meta.branch"),
    ("KNOWN_MERGE", "meta.merge"),
    ("KNOWN_PHASE", "phases[]"),
    ("KNOWN_TASK", "phases[].tasks[]"),
    ("KNOWN_BUG", "bugs[]"),
    ("KNOWN_DECISION", "decisions[]"),
    ("KNOWN_PROPOSAL", "proposals[]"),
)

# The keys the schema does NOT define, one reason each — because an exemption list
# without reasons is where a lint goes to die, and because these were prose comments
# above until now, which is to say they were unchecked. `_help.schema_vocab_drift()`
# reports an entry whose key the schema has since grown, an entry naming a key the
# set no longer holds, and an empty reason: a stale exemption is a hole in the lint,
# not a tidy detail.
OFF_SCHEMA = {
    "KNOWN_META": {
        # CHANGELOG v0.3.0, "never-read meta fields removed ... legacy manifests
        # still validate". The orchestrator has never read any of these seven.
        "signOffChecklist": "legacy: removed from the schema in v0.3.0 (never read); "
                            "a pre-0.3 manifest still carries it and still validates",
        "autoMode": "legacy: removed from the schema in v0.3.0 with the undefined "
                    "'auto mode' gate; high-risk confirmation is unconditional now",
        "modelPolicy": "legacy: removed from the schema in v0.3.0 (never read); "
                       "model choice is per-task `model` and per-phase `review.model`",
        "testPolicy": "legacy: removed from the schema in v0.3.0 (never read); "
                      "the test contract is per-task `tests` and per-phase `testGate`",
        "reviewPolicy": "legacy: removed from the schema in v0.3.0 (never read); "
                        "review is `meta.reviewSkill` and the phase `review` object",
        "skillsPolicy": "legacy: removed from the schema in v0.3.0 (never read); "
                        "skills are per-task `skills` and per-area `areas[].skills`",
        "statusLegend": "legacy: removed from the schema in v0.3.0 (never read); "
                        "the statuses are this module's STATUS tuple",
        # docs/audit/phases/P5.json: a 0.2.0-generated manifest threw 21 warnings
        # under 0.6.0 on these three plus task.details, and they were tolerated
        # rather than schema'd because nothing reads them.
        "notes": "tolerated: pre-0.3 /audit:init wrote a free-form note here; "
                 "informational, never read, and not worth a schema field",
        "baseCommit": "tolerated: pre-0.3 /audit:init wrote the starting commit "
                      "here; the orchestrator reads meta.commit and phase.baseRef",
        "workspaceRoot": "supported fallback, not a defect: the 0.2.0 name for "
                         "gitRoot, and reference/orchestrator.md still says to fall "
                         "back to it when meta.gitRoot is absent — warning on it "
                         "would fire on a manifest the product deliberately supports",
    },
    "KNOWN_PHASE": {
        "signOff": "legacy: removed from the schema in v0.3.0 alongside the meta "
                   "policy fields; the phase `review` object replaced it",
    },
    "KNOWN_TASK": {
        "details": "tolerated: pre-0.3 /audit:init wrote a free-form note here "
                   "(docs/audit/phases/P5.json); informational, never read",
    },
}

# --- the shapes a vocabulary takes that the coverage table does not hold ----------
# `SCHEMA_ANCHORS` asks for COVERAGE: the set holds every property the schema
# declares at the anchor, and every key it holds beyond them is in `OFF_SCHEMA` with
# a reason. Two shapes cannot be held to that, and nothing compares either with the
# schema now; each is driven through its real consumer by a case in
# `tests/test__manifest_vocab.py` instead.
#
# A RECOMMENDED SUBSET (`CLAIM_KEYS`) is the first. A set whose whole job is to name
# some of a level's keys would fail a coverage check while behaving perfectly, so
# the only comparison its shape admits is containment, in one direction: every key
# in the set a property the schema declares at the anchor, the schema free to
# declare more. What it protects is at `_manifest_phases._check_claim`:
# `missing = [k for k in CLAIM_KEYS if not claim.get(k)]`. A key misspelled in this
# tuple is asked of no claim and reported by nothing — the warning does not become
# wrong, it stops existing for that key — which is exactly the failure a set of
# literals restating schema vocabulary invites; `mv28` asks each key of a real claim.
#
# THERE IS NO `KNOWN_CLAIM`, AND THE REASON IS NOT THAT `claim` IS SPECIAL — it is
# not. It is an object with four declared properties and `additionalProperties:
# true`, exactly like `meta.ado`, so an unrecognised key inside a claim really does
# go unwarned today while every anchored level catches its typos. That gap is real;
# it is stated here rather than left to be rediscovered.
#
# What differs is WHERE closing it lands. A `KNOWN_*` set here has exactly one kind
# of consumer — an `_unknown_keys()` call — and all seven have one
# (`_manifest_rules._check_meta` for the root and `meta`, `_manifest_ado.check_ado_meta`
# for `meta.ado`, `_manifest_phases` for the phase and the task, `_manifest_crossrefs`
# for the bug and the proposal). A claim's would sit in `_check_claim`, beside the
# loop above. Every other NESTED object in the tree keeps its vocabulary inline at
# that call rather than here; the `meta.ado` ones are described below. This module
# exists for the vocabularies MULTIPLE modules share, which is this file's own
# stated criterion, and a claim has one reader.
#
# So the missing warning is a missing CALL, not a missing set, and adding the set on
# its own would be worse than leaving it out: `_help.vocab_sets()` reads every
# `KNOWN_*` attribute off this module, so a `KNOWN_CLAIM` would be anchored,
# drift-checked and green from the moment it appeared while an unknown key in a claim
# stayed exactly as silent. Coverage in appearance only is the failure `OFF_SCHEMA`'s
# written reasons exist to prevent.
#
# NOTHING PINS ITS ABSENCE, deliberately. Adding `KNOWN_CLAIM`, anchoring it at
# `phases[].claim` in `SCHEMA_ANCHORS`, and giving `_check_claim` the
# `_unknown_keys()` call to read it is the remedy — and the machinery already forces
# it to be done whole, because `mv20` fails a `KNOWN_*` set `SCHEMA_ANCHORS` does not
# anchor. A case asserting `KNOWN_CLAIM` does not exist would forbid its own fix.
#
# THE NESTED `meta.ado` LEVELS are the second shape: `onComplete`, `comments`,
# `sprint`, `pull`, `hierarchy`, `parentCandidates` and `connection` each keep their
# vocabulary as a LITERAL AT THE CALL SITE, the `known` argument of an
# `_unknown_keys(obj, known, where, warnings)` call in `_manifest_ado.py`, not as a
# set on this module. `_help.vocab_sets()` reads attributes off this module by name,
# so a vocabulary that is not an attribute anywhere is invisible to it.
#
# COVERAGE, NOT CONTAINMENT, AND THE CONSUMER SETTLES IT PER LEVEL. `_unknown_keys()`
# warns about any key NOT in `known`, the same consumer the seven `KNOWN_*` sets
# have, and the reason they are coverage-shaped. A property the schema declares and
# the literal omits makes the validator warn about a real key; a key in the literal
# the schema does not declare is a typo that both widens the vocabulary and silently
# takes the warning for the key it was meant to be. `CLAIM_KEYS` is
# containment-shaped because its consumer asks a different question, and no literal
# here has any consumer other than the one call it is written into — an argument
# cannot acquire a second reader. Nothing compares these literals with
# `schema/audit-plan.schema.json`: `mv33` drives each level through
# `check_ado_meta` with an unknown key and asks that the warning name it, which
# proves the call is reached and not that the literal is complete.
#
# WHY THE LITERALS DID NOT SIMPLY MOVE UP HERE, which is the obvious alternative.
# `SCHEMA_ANCHORS` would not have needed a single change to take them:
# `_help._direct_children()` is path-agnostic, so `("KNOWN_ADO_SPRINT",
# "meta.ado.sprint")` resolves against the existing walk today. The cost is not
# machinery, it is what the vocabulary would then be:
#
#   * A named set here does not REPLACE a literal, it joins it. `_manifest_ado` would
#     have to be edited to read the name, and until that lands the tree carries two
#     spellings of each vocabulary with nothing reconciling them — while
#     `_help.vocab_sets()` anchors and green-lights the copy on this module and the
#     literal the validator actually passes drifts freely. Coverage in appearance
#     only is the failure `OFF_SCHEMA`'s written reasons exist to prevent.
#   * This module's criterion is the vocabularies MULTIPLE modules share; it is why
#     `TERMINAL` is not here. Each of these has one reader.
#   * A hand-written list of these levels is only as complete as somebody's memory:
#     the first one named `onComplete`, `sprint` and `pull` and was missing
#     `comments`.


# --- the shape checks every level shares -----------------------------------------
_LINE_SUFFIX = _task_outputs.LINE_SUFFIX


def _strip_line_suffix(entry):
    """`a/b.tsx:291-294,308` -> `a/b.tsx` (same rule as hooks/_config.py).

    ONLY A TRAILING `:<digit range>` IS A SUFFIX. Splitting on the first colon
    turned an absolute Windows entry (`C:\\repo\\a.py`) into `C`, and a colon
    inside a name into a cut; the digit range is the one shape the schema's
    `files` suffix takes. The rule is `_task_outputs.strip_line_suffix`; the
    hooks' copy is pinned equal by `mv6b`."""
    return _task_outputs.strip_line_suffix(entry)


def _safe_list(val):
    """A blockedBy/dependsOn/tasks value coerced to a list for safe iteration.
    A non-list (notably a bare string, which must NEVER be iterated
    per-character) becomes []. The wrong-type diagnostic is emitted by the
    caller — this only keeps `validate()` from raising on hostile shapes."""
    return val if isinstance(val, list) else []


def _require_fields(obj, where, findings):
    ok = True
    for key in ("id", "title", "status"):
        if not obj.get(key):
            findings.append(_output.finding("vocab.require_fields.missing-required", "%s: missing required '%s'" % (where, key)))
            ok = False
    # A LIST OR OBJECT ID IS A FINDING, and only those: an id is a dict key in
    # every index the validator builds, and one of these raised out of
    # `validate()` as an error naming no field, so no plan holding one ever
    # validated. A number or a boolean id did validate, so it stays the schema's
    # warning (COMPATIBILITY.md, "Validation stays additive").
    if isinstance(obj.get("id"), (list, dict)):
        findings.append(_output.finding(
            "vocab.require_fields.id-unhashable",
            "%s: 'id' must be a string, got %s - an id is what every reference "
            "and index names this record by"
            % (where, "an array" if isinstance(obj["id"], list) else "an object")))
        ok = False
    return ok


def _check_ado(obj, where, findings):
    """`ado` (written by /audit:sync) must be null or {id: int, url, lastSyncedAt}."""
    if "ado" not in obj:
        return
    ado = obj.get("ado")
    if ado is None:
        return
    if not isinstance(ado, dict):
        findings.append(_output.finding("vocab.ado.ado-object-null", "%s: ado must be an object or null, got %s"
                        % (where, type(ado).__name__)))
        return
    # `isinstance(x, bool)` first, because `bool` subclasses `int` and `true`
    # would otherwise be accepted as a work-item id. `meta.version` already
    # excluded it by name, so the tree disagreed with itself about one question.
    # An INTEGRAL FLOAT (`7.0`) IS REFUSED TOO, deliberately stricter than the
    # schema: draft 2020-12's `integer` admits it, but the readers that index a
    # link by its id (`_ado_drift._collect`, `read-ado-links.py`) keep only an
    # int, so a `7.0` link is one they skip. The finding says so, so the
    # disagreement with `ajv` reads as a decision rather than a bug.
    ado_id = ado.get("id")
    if "id" in ado and (isinstance(ado_id, bool) or not isinstance(ado_id, int)):
        integral = isinstance(ado_id, float) and ado_id.is_integer()
        findings.append(_output.finding("vocab.ado.ado-id-integer", "%s: ado.id must be an integer work-item id, got %r%s"
                        % (where, ado_id,
                           " - an integral number written with a fraction, "
                           "which the JSON Schema admits but the readers that "
                           "index a link by its id skip; write %d" % (ado_id,)
                           if integral else "")))
    # A FINDING rather than a warning, and not for symmetry: a misspelled origin
    # reads as "unrecorded" everywhere downstream, which is the same silence a
    # pre-0.44 link produces. So the one wrong value here is indistinguishable
    # from the honest absence unless the validator refuses it. `null` and absent
    # both mean unrecorded and are left alone.
    if ado.get("origin") is not None and ado.get("origin") not in ADO_ORIGIN:
        findings.append(_output.finding("vocab.ado.ado-origin-one", "%s: ado.origin must be one of %s (or absent/null for "
                        "unrecorded), got %r"
                        % (where, ", ".join(repr(v) for v in ADO_ORIGIN),
                           ado.get("origin"))))


def _unknown_keys(obj, known, where, warnings):
    """Warn on keys we do not recognize; case-insensitive 'did you mean'."""
    if not isinstance(obj, dict):
        return
    lower = {k.lower(): k for k in known}
    for k in obj:
        ks = str(k)
        # "_" = internal, "$" = JSON-Schema keywords, "//" = comment convention
        if ks in known or ks.startswith(("_", "$", "//")):
            continue
        hint = lower.get(ks.lower())
        if hint:
            warnings.append("%s: unknown key '%s' — did you mean '%s'?"
                            % (where, ks, hint))
        else:
            warnings.append("%s: unknown key '%s' (typo? unknown keys are "
                            "ignored by the orchestrator)" % (where, ks))

# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    print(__doc__.strip())
