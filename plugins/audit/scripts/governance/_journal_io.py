#!/usr/bin/env python3
"""
The audit trail itself: reading, appending to and verifying the hash-chained record.

An append-only record of the changes made to the plan and the config -- by the
plugin's own verbs always, and by every Edit and Bash call only when
`journal.enabled` is true (see `enabled`). Dependency-free (stdlib).
`audit-journal.py` is the command around this; every subcommand it has is an
adapter onto a function here.

WHY THIS IS NOT `audit-journal.py` ANY MORE. Two modules that are not commands
needed the trail: `_help` normalises one row to show the reader what a
journal row looks like, and `audit-doctor` reads, verifies and lists the files.
Both reached it through `_loader`, which `_deps.layer_violations()` counts as a
real edge, so two of the seventeen entries in `KNOWN_LAYER_DEBT` were this file
being loaded as a library -- one of them by a helper reaching up several
layers. `hooks/_config.py` loaded it too, on every tool call, to ask one question:
where does the journal live. The layer just above the anchor is where all three
can have it, and it is low
enough because nothing here reaches past `_output`.

`journal_dir` is the reason the hook cares, and the reason the module is worth
being small: a guard that runs on every Edit should not execute an argument parser
and four subcommand bodies to resolve a path.

Exit codes belong to the command, not here: `verify()` returns a dict with `ok`
and `findings`, and `audit-journal.py` turns that into 0 or 1.

This module carries no `--selftest` of its own; its cases live in
`tests/test__journal_io.py` -- see `tests/_harness.py`.
Four of them (k5-k8) SWAP `_git_anchor_finding` for a counting stub to prove the
batched git-anchor pass is O(1 + dirty); they set it on the module object, so
renaming that function breaks them loudly rather than leaving them measuring a
call that never happened.

WHAT IT IS FOR
Until now nothing recorded WHO changed the plan, WHEN, or to WHAT. The panel wrote
the manifest, `/audit` wrote it, a hand edit wrote it, and afterwards the only
evidence was `git log` -- which says nothing at all when the manifest is not
committed, and nothing about the config, which most repos gitignore. Two questions
had no answer: "who moved this task to done?" and "has anything been changed behind
the pipeline's back?"

TAMPER-EVIDENT, NOT TAMPER-PROOF. This is the honest claim and it is worth stating
in the module that makes it. Every row carries the hash of the row before it, so
editing, deleting or reordering a row breaks the chain at that point and `verify`
names it. What it CANNOT do is stop someone rewriting the whole file: with no
secret key -- and there is nowhere on a user's machine to keep one that the same
user cannot read -- a forger who recomputes every hash forward produces a chain
that verifies. Deleting the file is the same class of act, and the sentence here
used to say it was "deliberately loud rather than silent: `verify` sees the rows
it names go missing". That was wrong, and wrong about the easiest attack of the
three: every pass walked the files that were ON DISK, so a deleted file was not a
file with missing rows, it was a file in nobody's list, and the chain over what
remained verified clean. `gone_findings` asks the question the walks could not:
what does git TRACK here that the working tree does not have. A committed file
that is gone is now a finding naming it. A file that was never committed and is
deleted leaves nothing behind for anything to compare against -- that gap is
absence, not evidence, and what covers it is the doctor's warning about journal
files that have never been committed.

So the threat it addresses is the realistic one: a quiet edit, an accidental
truncation, an out-of-band write nobody meant to hide. It is a smoke detector,
not a vault. SECURITY.md says the same thing in the same words.

WHAT A ROW MAY NOT CARRY. Because the trail is COMMITTED on purpose -- the doctor
warns when it is not -- every row is a file that ships, and a row carrying a
user's home directory put machine identity into a repository that goes to clients
(CWE-532). So a command is stored as a digest, a byte length and a program name;
a cwd is stored relative to the repo or not at all; and `actor.host` is not
stored, because nothing ever read it: `verify()` does not, no surface renders it,
and `actor.sessionId` already carries the per-session identity it was decorating.
A field with a reader has a redaction question; a field with none has a deletion
answer. See the `redaction` section below for why substituting known strings was
measured and rejected.

HOW MUCH A ROW MAY CARRY is a different question from what it may SAY, and it had
been answered on only one side. `details` is bounded three ways -- an allow-list,
a clip per value, a cap on the canonical block -- and a block that hits the cap
writes `truncated`, which sends the reader to `summary`. `summary` itself had no
bound at all, so the row pointed at a field nothing had checked. It goes through
`_clip_summary` now, and a summary that was cut SAYS it was cut: a reader cannot
otherwise tell a short sentence from a shortened one.

THE SAME SILENCE SAT ONE LEVEL DOWN. The clip per value had the bound and not the
marker, so a `details` value that was short and one that was cut read identically
-- in the one block that also sets `truncated` when it drops change entries, which
is what had taught a reader that these rows announce a cut. Both cuts go through
`_clip_marked` now and both say so in the same words; the per-value marker is
in-band and the block-level flag stays a claim about the change list, so the two
are never the same statement and cannot disagree.

THE CEILING ON `commandSha256`, which is the one digest here that is not a chain
link. It is UNSALTED, deliberately and unavoidably: unsalted is what makes it
useful -- "was it this command?" is answered by hashing your candidate -- and a
salt this repository could ship would be published with it, while a salt kept per
machine would be readable by the same user it hid things from. So a SHORT command
drawn from the obvious vocabulary is recoverable by anyone willing to enumerate
that vocabulary. What this does buy is that the `command` KEY carries only its digest, its
byte count and its program name: a command's ARGUMENTS -- paths, host names,
tokens, the parts that identify a person -- are never written down through it.
The exception is the two keys that quote output verbatim, `lastMessage` and
`failTail`: they are redacted for machine paths and bounded, and that redaction
does not look for secrets, so a command's arguments can reappear there if the
output repeated them (SECURITY.md says the same).
That is friction and data minimisation, not anonymisation, and it must not be
sold as the second.

FILE LAYOUT
    <journal dir>/<YYYY-MM>.<writerId>.jsonl        (default <manifest dir>/journal)

One file per writer per month, and the per-writer split is not cosmetic: two
sessions in two git worktrees append at the same time, and a single shared file
would conflict on every merge -- the one thing the sharded manifest layout exists
to avoid. Sitting next to the manifest, the journal is committable by the same
commit that carries the change it records.

THAT SPLIT ANSWERS "TWO WRITERS" AND NOT "TWO BRANCHES". The claim it was
sold on -- parallel work never conflicts on the journal -- holds for two writers
because they are two file names. It does not hold for ONE writer on two branches,
which is the ordinary state of a paused phase: the same name, the same month, a
shared prefix and a different tail on each side. That conflict cannot be resolved
by editing, because the divergent rows carry hashes computed over a `prev` that
only one side has, so `merge_rows` RE-CHAINS the union instead -- see the
`merging` section for why recomputing a link is not the forgery the chain exists
to catch, and for the three inputs it refuses rather than guesses at.

AND A WRITER ID IS NOT THE ID ITS SESSION KNOWS. `writer_id` names the
file after the session id the WRITER supplied, and the hook that writes most rows
is handed a different id in its payload from the `$CLAUDE_CODE_SESSION_ID` the
same session reads from Bash (`hooks/_config._own_identities` measured the pair).
It is also truncated to fit a file name. So the name is opaque to the one reader
a per-session file exists for. Renaming is not the repair -- the name is the
chain's genesis seed and this trail is append-only -- so the row carries
`actor.envSessionId` when the environment names a different session, and
`session_index` reports the mapping. An opaque name stays opaque and becomes
resolvable.

Past months can be moved whole into `<journal dir>/archive/` by the `archive`
subcommand -- `git mv`, never a rewrite, because the chain seed is the file's
BASENAME and the hash chain survives only untouched bytes. Every reader
(verify, show, the doctor) sees archived files exactly as it sees live ones;
exactly one level deep, never a recursive walk.

A SESSION IS NOT A WRITER EITHER, and that is the other half of the same gap.
One session runs an orchestrator and its subagents; they share `session_id`, so
`actor.sessionId` answers "which session" and could never answer "which agent" --
while a subagent writing the manifest is precisely what `require-plan` and
`guard-secrets-read` refuse, and a refusal with no record of who tripped it is
half an answer. `actor.agent` carries the writer: a subagent's own id, or the
word `hooks/_config.MAIN_AGENT` spells for the orchestrator. The word matters
more than the id -- an EMPTY field would mean "the orchestrator did it" and
"nobody recorded it" at the same time, and a reader could not tell which, so the
only writer that knows says so explicitly and this module never guesses. A row
from a writer that was no agent (the panel, the CLI) carries no `agent` at all,
which is also what every row written before the field means; `actor.via` is what
separates those two readings. A runner-started session's payload has no agent id
either, so there the hook itself writes the session's role word (or none, when the
marker names none) and this module keeps what it is handed: a runner-started
session's row carries its role-session word from the hook.

AND WHICH KIND OF WRITER, on every row. `actor.kind` is one word of
`ACTOR_KINDS`, derived from the writing process's environment by
`actor_kind()` and never from the payload; `actor.role` rides beside it only
when the process proves one (a runner-started writer or reviewer session, or
`main` for the orchestrating session's own Bash). The panel and the owner's
prompt hook name their word because their environment cannot; any word off the
list is replaced by the derived one. A row written before the field has no
`kind`, and nothing here supplies one for it afterwards: the hash covers it.

ROW
    {"v", "ts", "actor": {"author", "sessionId", "via", "kind" [, "role"]
                          [, "envSessionId"] [, "agent"]},
     "action", "target", "summary", "stateHash", "prev", "hash"}

`hash` is sha256 over the canonical JSON of the row WITHOUT `hash`. `prev` is the
previous row's `hash`; the first row's `prev` is derived from the file's own base
name, so a file cannot be renamed into another writer's slot and still verify.
`stateHash` is the sha256 of `target` as it stood immediately after the write --
which is what lets `verify` notice a document that changed with no row to explain
it (out-of-band drift).

FAIL-SOFT BY CONTRACT. `append()` returns the path of the file the row landed in
(truthy) on success, False on failure, and never raises: a save that SUCCEEDED
must never be reported as failed because the journal was unwritable. The callers
(panel PUTs, the journal-writes hook) treat False as "not logged", never as "the
write failed" -- and each records the returned path in a sidecar of its own
(`record_plugin_write`), so guard-bash-writes can tell the plugin's own append
from a shell write into the journal.
"""
import errno
import hashlib
import json
import os
import re
import stat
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

# The detector and the redaction live one layer down, where `_manifest_io` can
# reach them too; these names stay readable here because the rest of this file,
# `_evidence_io` and `tools/check-committed-pii.py` have always asked this module.
from _machine_paths import (MACHINE_PATH_SHAPES, MACHINE_PATH_TOKEN_START,  # noqa: E402,F401
                            OUTSIDE_TOKEN, canonical, machine_path_shape,
                            may_hold_path, redacted_free_text, redacted_paths,
                            repo_relative_or_token, scrubbed_values,
                            _checkout_roots, _judged_text)
import _excerpt  # noqa: E402  (MAX_CHARS: how much one quoted tool output may come to)
import _usage_core  # noqa: E402  (parse_ts: the one stamp parser, read as a moment)

ROW_VERSION = 1
# A row carrying a `details` block is v2. The version names the SHAPE of one row,
# not of the file: the hash covers whatever fields are present, so v1 and v2 rows
# interleave in one file with no migration and no flag day.
DETAILS_VERSION = 2
# The command keys (P0-S) are the ones here that describe something the plugin did
# NOT do. Every other key names a field of the plan that moved; these name a Bash run
# that went around the harness sandbox, which no guard can prevent and which was
# previously invisible to every surface. They are clipped by the same
# MAX_VALUE_CHARS as any other value -- a value is evidence, not a payload, and a row
# that carried a whole script would be a log.
#
# `command` IS NOT ON THIS LIST, and its absence IS the fix rather than an omission.
# A committed row carried a shell assignment whose value was the user's home spelled
# as a directory name, which is CWE-532 in a file that is committed on purpose. An
# allow-list is the only place that closes such a channel BY CONSTRUCTION: with
# `command` off it, no writer -- this hook, the panel, `audit-task.py`, or
# `audit-journal.py --details` -- can put command text in a row, and no writer has to
# remember to filter. `command_facts()` supplies what replaces it.
#
# `reason` IS on this list, and it was added on purpose rather than by reflex.
# `/audit:task cancel` and `/audit:phase cancel` both pass one, `commands/task.md`
# says the row carries it, and the allow-list dropped it in silence -- so the field
# was written, discarded, and believed by everything that read the document instead
# of the row. The three tests an addition has to pass are met here: it is a FIELD OF
# THE PLAN that moved (the sentence a cancel is justified by), not something the
# plugin observed about the machine; it is bounded like any other value by
# `MAX_VALUE_CHARS`; and it exposes nothing new, because `summary` already carries
# the same words verbatim into the same committed file. A key that fails any of
# those three does not belong here -- `command` is the standing example.
#
# `runId` IS on this list, and it passes the same three tests `reason` did. It is
# a FIELD OF THE PLAN that moved -- `task.testEvidence.runId` is a manifest key,
# not something the plugin observed about the machine; it is bounded like any
# other value by `MAX_VALUE_CHARS`; and it exposes nothing new, because the same
# id is written into the manifest this row is about. It is what lets a row in the
# committed evidence file be tied to a row in the chain without building a second
# chain to do it.
#
# `attempt` IS on this list, and it passes the same three tests. It is a FIELD OF
# THE PLAN -- `task.attempts` is a manifest key, not something the plugin observed
# about the machine; it is bounded like any other value; and it exposes nothing
# new, because the number is already in the manifest the row is about. What it is
# FOR is `/audit:task scope`, which accepts a WIDENING of `files` on a
# task that is already running: without the attempt on the row, a trail cannot
# tell a scope written before the work from one that grew during it, and every
# reader would take the second for the first. It dates a mid-run `tests.gate`
# change on its own row too, and for the sharper version of that question: the
# gate is what the NEXT run measures, so a reader of an attempt's evidence needs
# the row to say whether the gate moved before that attempt or during it.
# The spelling is `_evidence_io`'s
# singular `attempt` rather than the manifest's plural `attempts`, so the two
# records join on one field name instead of on two that differ by a letter.
# `branch` is the branch a phase was minted on (`phase.add`) or a proposal parked
# on (`proposal.add`). A phase belongs on the development branch, and the one-time
# warning a side branch gets is read back from these rows - so the fact the
# warning is about is the record itself, not a second flag beside it.
# `parent` is the branch a merged phase reached (`phase.merged`), beside the
# `branch` that reached it. A branch name, like `branch`: it names no machine and no
# person, and it is bounded like any value. It was handed over from the first
# merge row and dropped here in silence, so the trail said which branch merged and
# never into what - `test__journal_io.py`'s handover lint is what fails the next
# writer that hands over a key this list does not hold.
# `adoId` is the tracker work-item id an `ado.link` row records (journal-writes).
# `mode` is the gate mode a `phase.gateDerived` row records (derive-phase-gate).
# `basis` is `phase.testGateBasis`'s word on that same row (derive-phase-gate).
# Each was handed over and dropped here until the handover lint read them, and
# each passes the three tests: a plan fact or a fixed vocabulary word, bounded like
# any value, naming no machine and no person.
# `commitNonce` joins a row to the commit that CARRIES it. A row inside a commit
# cannot name that commit's SHA - the SHA is a hash over the row - so a scoped
# commit writes its row first, keyed by a random nonce, and its message carries
# the same nonce as a trailer (`_invariants.ROW_TRAILER`). It passes the three
# tests the way `runId` does: a join key between two records rather than a fact
# about the machine, bounded like any value, and random, so it exposes nothing.
# `hookRun` is the same kind of key, one level down: the journal-writes hook draws
# one at random per diff and writes it on the edit row and on every row that diff
# derives, so a reader binds a derived row to its edit row by the key rather than
# by which rows happen to sit between them. It passes the three tests as
# `commitNonce` does: a join key, bounded like any value, random.
# `callBegan` FAILS THE FIRST TEST AS `reason` PASSED IT, and is here anyway, on a
# narrower argument. It is a time this machine's clock observed - when the hook's
# tool call began - not a field of the plan. What the first test keeps out is a
# fact that DESCRIBES the machine: a path, a host, a command's text. A moment
# describes nothing about it, and the row already carries one from the same
# clock in the same spelling and resolution (`ts`). It does add a fact no row
# carried before: with the row's `ts` beside it, how long the hook's tool call
# ran - a call's duration, which says something about the work and nothing
# about where it ran. `normalise_details` does not check its type: the hook
# writes a stamp, or None when it could not tie a start to its own call, but
# any value a writer hands over is kept, redacted and clipped as every other
# value is, and it is `audit-task.py`'s reader that reads anything but a
# stamp as no start. It is the evidence `audit-task.py` folds a hook row on:
# without it a reader can only infer, from what two rows share, that the hook's
# row is the record of the verb's change rather than of a later restart.
# THE EVENT KEYS are what `append_event`'s rows carry: a session that ran
# (`session`, `role`, `purpose`, `model` - the id that ran - with `modelAlias`
# and `modelAbsent` beside it for an alias, `effort`, `budgetUsd`, `costUsd`,
# `exitReason`, `exit`, `durationMs`, `numTurns`, `record`, `resumed`,
# `lastMessage`), a full-gate or CI run (`status`, `failed`, `failTail`,
# `gateDigest`, `scope`, `head`, `conclusion`) and a drive's stop or the answer
# to it (`decision`, `word`, `subject`, `options`), and a move of the trail's
# boundary (`from`, `to`, `reason`, `toBefore`, `toGraded` - the last two are
# counts of plan events, which name nothing). They meet the three tests
# unevenly, so each is named. First test: what was asked for and what was
# decided (`purpose`, `role`, `model`, `effort`, `budgetUsd`, `scope`,
# `gateDigest`, `head`, `decision`, `word`, `subject`, `options`) is the plan's
# or the run's own; `costUsd` and `durationMs`, like the rest of the outcomes,
# are observations about the WORK, as `callBegan` is, and not about the machine
# it ran on. Second: every one is bounded - a value's clip, `failed` joined
# first, and `lastMessage`/`failTail` by `_excerpt`. Third: `lastMessage` and
# `failTail` are quoted output and can repeat whatever it said. They are here
# because a verdict nobody can read is lost; they are redacted for machine paths
# like any value, and that redaction does not look for secrets.
# `modelTokens` is the one NESTED value a session row carries: the session's
# tokens per model, `{model: {<_usage_core.TOKEN_KEYS>: int}}`. It passes the
# first test as `costUsd` does - what the work consumed - and the second by
# its own bound (`_model_tokens`): at most `_MAX_TOKEN_MODELS` models, each name
# clipped like a value, each count a non-negative int under the ledger's own
# token field names, and any other nested key dropped as an unknown top-level
# key is. It quotes nothing, so the third test does not arise.
DETAILS_KEYS = ("changes", "taskId", "phaseId", "field", "from", "to", "commit",
                "completedAt", "mergedAt", "fromId", "toId", "fromPhase",
                "toPhase", "reason", "truncated", "commandSha256", "commandBytes",
                "program", "cwd", "runId", "attempt", "branch", "commitNonce",
                "relinkedAfter", "relinkedThrough", "parent", "adoId", "mode",
                "basis", "callBegan", "hookRun", "session", "role", "purpose",
                "model", "modelAlias", "modelAbsent", "effort", "budgetUsd",
                "costUsd", "exitReason", "exit",
                "durationMs", "numTurns", "record", "resumed", "lastMessage",
                "status", "failed", "failTail", "gateDigest", "scope", "head",
                "conclusion", "decision", "word", "subject", "options",
                "toBefore", "toGraded", "modelTokens")
# The actions of the rows `append_event` writes, and the whole list it accepts.
SESSION_RAN_ACTION = "session.ran"
FULL_RUN_ACTION = "full.run"
PHASE_CI_ACTION = "phase.ci"
DRIVE_STOP_ACTION = "drive.stop"
DRIVE_ANSWER_ACTION = "drive.answer"
# A run of a task run's red steps at that run's base commit: no subject's
# evidence and no pointer move, so none of the gate actions above says it.
BASE_RUN_ACTION = "base.run"
# The move of `meta.trailSince`, written by `audit-task.py trail-since`.
TRAIL_SINCE_ACTION = "plan.trailSince"
EVENT_ACTIONS = (SESSION_RAN_ACTION, FULL_RUN_ACTION, PHASE_CI_ACTION,
                 DRIVE_STOP_ACTION, DRIVE_ANSWER_ACTION, BASE_RUN_ACTION,
                 TRAIL_SINCE_ACTION)
EVENT_VIA = "event"
# The ids an event row's summary may be built from: the three `append_event`
# documents, in the order the summary reads. Any other key a caller puts in `ids`
# is not named in the sentence, so it cannot reach the row by that road.
EVENT_ID_KEYS = ("phaseId", "taskId", "runId")
CHANGE_KEYS = ("id", "field", "from", "to")
# The one key a writer may hand over that is NOT kept: `normalise_details` turns
# it into `command_facts()` and drops the text. Named so the handover lint in
# `test__journal_io.py` accepts exactly this key and no spelling of it.
_COMMAND_DETAILS_KEY = "command"
MAX_CHANGES = 12            # a diff bigger than this is a rewrite, not an edit
_MAX_TOKEN_MODELS = 12      # models one session's `modelTokens` may name
MAX_VALUE_CHARS = 120       # a value is evidence, not a payload
# ...EXCEPT A QUOTED TOOL OUTPUT. A value carrying `_excerpt`'s elision marker is
# already bounded by `_excerpt.MAX_CHARS` and is the evidence -- its two ends and
# its failure lines -- so cutting it again at a value's length would put the
# head-only cut back one level down. It is kept whole, with room for the sentence
# around it; any other value is clipped as before, and the SUMMARY is where a long
# reason is shortened. Private on purpose: a bound for one shape of value, not a
# constant a row reader is promised.
_EXCERPT_VALUE_CHARS = _excerpt.MAX_CHARS + 300
MAX_DETAILS_BYTES = 4096    # the whole block, canonically spelled
# `summary` was the one field of a row with no bound at all, while the `details`
# block beside it has three of them: an allow-list, a clip per value, and a cap on
# the whole block. The asymmetry was not merely untidy -- a `details` that hits its
# cap writes `truncated` and sends the reader to the summary, so a row was
# promising a fallback nothing had ever checked. A phase cancel is the case that
# made it concrete: its summary names every task the cancel cascaded to, and a wide
# phase writes every one of them into a file that is committed on purpose.
#
# NOT A LEAK, which is why this is a BOUND and not a redaction: a task id names
# neither a machine nor a person, and `_normalised_target`/`repo_relative_or_token`
# already own the questions that are about privacy. `MAX_VALUE_CHARS` is
# deliberately not reused for it -- a details value is one piece of evidence, while
# the summary is the whole sentence `audit-journal list` prints, and clipping it to
# a value's length would cut ordinary summaries that were never the problem.
MAX_SUMMARY_CHARS = 400
# ...AND A CUT SUMMARY SAYS SO. Every other bound in a row leaves something beside
# it that names the cut (`truncated` next to a shortened `changes` list); a summary
# is one string with nothing beside it, so a short one and a cut one would read
# identically -- a claim whose basis is missing, which is the failure this repo
# repeats most. The marker is spent OUT OF the bound rather than added on top of
# it, so `MAX_SUMMARY_CHARS` stays a fact about the field that a reader can measure
# instead of an approximation the marker pushes past.
SUMMARY_TRUNCATED = " [truncated]"
# ...AND SO DOES A CUT VALUE, in the same words and out of the same literal. `_clip`
# had been shortening a `details` value in silence, which inside THIS block is worse
# than it would be anywhere else: a change LIST that gets cut writes `truncated`
# beside itself, so a reader of these rows has already been taught that this row
# type announces a cut -- and then a value the clip shortened said nothing at all,
# leaving a short value and a shortened one identical in a file that is committed
# on purpose.
#
# IN-BAND, AND DELIBERATELY NOT A SECOND `truncated`. The block-level flag is a
# claim about the change LIST (or about the whole block hitting its cap); a marker
# inside one value is a claim about THAT VALUE. Spelling the second one as a key
# would make one word answer two questions, and a reader could no longer tell
# "entries were dropped" from "one string was shortened". The two cannot
# contradict each other because they are never the same statement.
#
# ONE LITERAL, TWO NAMES. The words are one fact -- how a cut in a committed row
# announces itself -- and each bound keeps a name that says which field it guards.
# The alias is what stops the two spellings drifting the way two copies of a string
# do; giving a value a different marker later means breaking this line on purpose,
# which is exactly the review that change deserves.
VALUE_TRUNCATED = SUMMARY_TRUNCATED
DEFAULT_DIRNAME = "journal"
ARCHIVE_DIRNAME = "archive"
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
DEFAULT_MANIFEST = "docs/audit/audit-plan.json"
GENESIS = "genesis:"
LOCK_STALE_SECONDS = 30     # after this a lock is assumed to belong to a dead writer
LOCK_WAIT_SECONDS = 2.0
_HOOKS = _output.HOOKS_DIR

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


# --- config -------------------------------------------------------------------
def _config_mod():
    """hooks/_config.py, or None. It owns the defaults; this module must not grow
    a second opinion about what `journal.enabled` means."""
    try:
        if _HOOKS not in sys.path:
            sys.path.insert(0, _HOOKS)
        import _config                                   # noqa: E402
        return _config
    except Exception:
        return None


def load_config(project):
    """The merged config for `project`. Never raises; {} if nothing is readable."""
    mod = _config_mod()
    if mod is not None:
        try:
            return mod.load(project)
        except Exception:
            pass
    try:
        with open(os.path.join(project, ".claude", "audit.config.json"),
                  "r", encoding="utf-8") as fh:
            obj = json.load(fh)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def enabled(config):
    """Whether the trail is kept: on unless `journal.enabled` is false. A non-bool
    is ignored rather than trusted -- the same rule the plan gate applies to
    `enforce`.

    THIS IS THE VERBS' ROWS, and they are written when the key is unset. The
    per-call rows journal-writes.py makes are the other reading of the same key,
    off unless it is true (`_config.journal_records_calls`): unset is the
    default, and the drive finds a task's commit through the rows written here."""
    try:
        block = (config or {}).get("journal")
        if isinstance(block, dict) and isinstance(block.get("enabled"), bool):
            return block["enabled"]
    except Exception:
        pass
    return True


def journal_dir(project, config=None):
    """Absolute path of the journal directory.

    `journal.dir` when set, else `<manifest dir>/journal` -- derived from
    `manifestPath` rather than hardcoded, so a repo that moved its plan does not
    end up with the record of it somewhere else entirely.
    """
    config = load_config(project) if config is None else config
    block = (config or {}).get("journal")
    rel = block.get("dir") if isinstance(block, dict) else None
    if isinstance(rel, str) and rel.strip():
        return os.path.normpath(os.path.join(project, rel.strip()))
    manifest = (config or {}).get("manifestPath") or DEFAULT_MANIFEST
    return os.path.normpath(os.path.join(project, os.path.dirname(str(manifest)) or ".",
                        DEFAULT_DIRNAME))


def in_journal(project, path, config=None):
    """True when `path` (absolute or project-relative) is inside the journal dir."""
    try:
        d = os.path.realpath(journal_dir(project, config))
        p = path if os.path.isabs(path) else os.path.join(project, path)
        p = os.path.realpath(p)
        return p == d or p.startswith(d + os.sep)
    except Exception:
        return False


# --- hashing ------------------------------------------------------------------
def row_hash(row):
    body = {k: v for k, v in row.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def genesis_prev(basename):
    """The chain's anchor, derived from the file's own name.

    Without this a whole file could be copied over another writer's file and still
    verify perfectly -- every row's `prev` would still match its predecessor, and
    the substitution would be invisible."""
    return GENESIS + hashlib.sha256(str(basename).encode("utf-8")).hexdigest()


def file_hash(path):
    """sha256:<hex> of a file's bytes, or None when there is nothing to hash."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return "sha256:" + h.hexdigest()
    except Exception:
        return None


# --- writer identity ----------------------------------------------------------
def has_session(actor):
    """Whether `writer_id` will take the session path.

    ONE PREDICATE, ONE HOME. `_append` needs the answer before `writer_id` does,
    to avoid minting and PERSISTING a token for a writer that will never use one
    -- and asking it twice, in two spellings, is how the two come to disagree
    about which writer is which and a month's rows land in two files."""
    actor = actor if isinstance(actor, dict) else {}
    return bool(str(actor.get("sessionId") or "").strip())


WRITER_TOKEN_FILE = "writer-token.json"
_TOKEN_RE = re.compile(r"^[0-9a-f]{16}$")


def writer_token(project, config=None):
    """This checkout's stable, unguessable id for a writer with no session, or
    None when nothing could be stored.

    WHAT IT REPLACES AND WHY THAT MATTERED MOST. The fallback below used to be
    `platform.node()`, which put a laptop's name in the committed FILE NAME --
    and `genesis_prev()` seeds the chain from exactly those bytes, so unlike
    every other field a name committed there can never be corrected afterwards
    without breaking `verify()` on every clone that already holds the file. It
    is the one leak in this module with no repair path, which is why it gets
    persistent state rather than the cheapest possible constant.

    RANDOM, NOT DERIVED. Anything derived from the machine -- a hash of the host
    name, of the MAC, of the home directory -- is only as private as the input's
    search space, and those spaces are small enough to enumerate. Random bytes
    have no input to guess, and the id is not required to MEAN anything: its
    whole job is to be different from another checkout's.

    Persisted under `stateDir`, which `ensure_local_dir` makes self-ignoring on
    creation, so the token is gitignored without a consumer having to know it
    exists. Not named for a session, so the state GC (which matches session
    prefixes) leaves it alone -- a token that expired would fragment one month's
    trail into a new file each time.

    Returns None rather than a substitute when the token cannot be read OR
    written: the caller falls back to the pid, and a journal that cannot name
    its writer must still be written."""
    mod = _config_mod()
    if mod is None:
        return None
    try:
        state = mod.state_dir(mod.Path(project), config or {})
        path = os.path.join(str(state), WRITER_TOKEN_FILE)
    except Exception:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            held = json.load(fh)
        if isinstance(held, dict) and _TOKEN_RE.match(str(held.get("token") or "")):
            return str(held["token"])
    except Exception:
        pass
    minted = os.urandom(8).hex()
    try:
        mod.ensure_local_dir(state)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"token": minted}, fh)
    except Exception:
        # NOT `return minted`. An unpersisted token is a NEW writer id on the
        # next process, so a month's rows would scatter across files that each
        # look like a different machine -- which is worse than the pid form the
        # caller falls back to, and looks identical to it until somebody counts
        # the files.
        return None
    return minted


def writer_id(actor, fallback=None):
    """A file-name-safe id for the writer -- its session, else `fallback`, else
    this process's pid.

    Sanitised and truncated because it goes into a PATH: a session id is supplied
    by the caller, and a caller that can write `../../etc/passwd` into a file name
    can write outside the journal directory.

    NO I/O HERE, which is why the token arrives as an argument: this is called to
    NAME a file and it is called from a test with a literal, so reaching for
    persistent state inside it would make every case that names a writer depend
    on a directory being writable. `_append` resolves the token; `writer_token`
    explains what it is. The sessionId path is untouched -- a session id is
    already opaque, and the byte-for-byte identity of that path has a case."""
    actor = actor if isinstance(actor, dict) else {}
    if has_session(actor):
        raw = str(actor.get("sessionId")).strip()
    else:
        raw = str(fallback or "").strip() or ("writer-%d" % os.getpid())
    # Strip once BEFORE the slice (so leading rubbish does not spend the 24-char
    # budget) and once AFTER it (a real UUID is 8-4-4-4-12, so the slice
    # ends exactly on its fourth dash, and a writer id with a trailing `-` or `.`
    # is one character away from reading as another writer's slot). The `or`
    # sits on the FINAL expression, for ids that are nothing but separators.
    safe = _SAFE.sub("-", raw).strip("-.")
    return safe[:24].strip("-.") or "writer"


ENV_SESSION_VAR = "CLAUDE_CODE_SESSION_ID"
MAX_SESSION_ID_CHARS = 64       # a uuid is 36; longer than this is not an id
# THE ROW OWNS ITS OWN BOUND, and that is not a copy of the hook's. `_config`
# bounds what a HOOK reports about its payload; this bounds what a COMMITTED ROW
# may carry, and the panel, `audit-task.py` and the CLI reach this function
# having gone past no hook at all. Deriving it from `hooks/_config` would also
# make the row's shape depend on a fail-soft import that returns None whenever
# the hooks are not reachable, which is a shape that changes by accident.
MAX_AGENT_CHARS = 40


def agent_token(value):
    """A supplied agent name, safe and bounded for a committed row, else None.

    None rather than a substitute, in both directions: a writer that names no
    agent (the panel, the CLI) gets no field, and one whose name sanitises to
    nothing gets no field either. Inventing one here would put this module in the
    business of guessing which agent acted, and the only writer that can know is
    the one holding the payload -- `hooks/_config.agent_of` names all three of
    its answers so that nothing downstream has to.

    It exposes nothing a row does not already expose: an agent id is an opaque
    per-session id like `actor.sessionId` beside it, and it names neither a
    machine nor a person."""
    safe = _SAFE.sub("-", str(value or "").strip()).strip("-.")
    return safe[:MAX_AGENT_CHARS].strip("-.") or None


def env_session_id():
    """The session id in THIS PROCESS'S ENVIRONMENT, or None.

    A SESSION HAS MORE THAN ONE NAME, and that is the whole reason this exists.
    Bash reads `$CLAUDE_CODE_SESSION_ID`; a hook is handed a DIFFERENT
    `session_id` in its payload, and `hooks/_config._own_identities` measured the
    pair in a live session rather than assuming they agree. The journal names its
    file after the id the writer supplied, so the hook that writes most rows
    names files after the payload id -- and a reader looking for the id their
    session knows finds no file by that name.

    WHY THIS IS A ROW AND NOT A RENAME. The file name is the chain's genesis seed
    (`genesis_prev`) and the trail is append-only, so a name cannot be corrected
    afterwards without breaking `verify` on every clone that already holds the
    file. Recording the other id is the repair that adds rather than rewrites,
    and a writing process is the only place both ids are visible at once: a hook
    subprocess inherits the environment its parent read.

    Sanitised and bounded because it lands in a committed row. It exposes nothing
    `actor.sessionId` does not already expose -- both are opaque per-session ids,
    neither names a machine -- and anything that is not that shape is dropped
    rather than substituted for."""
    raw = os.environ.get(ENV_SESSION_VAR) or ""
    safe = _SAFE.sub("-", str(raw).strip()).strip("-.")
    return safe[:MAX_SESSION_ID_CHARS].strip("-.") or None


# --- actor kind ---------------------------------------------------------------
# WHO WROTE A ROW, as one word of a closed list, each word saying only what the
# plugin can prove about the writing process:
#   owner    a UserPromptSubmit hook read the words from the typed prompt
#   panel    a save by the panel server
#   drive    an `auto` drive-without-model started on the owner's prompt
#   session  a Claude Code session ran it; `role` says which kind of session
#   ci       a CI runner
#   shell    none of the above - a person at a terminal, or a script
# The kind is DERIVED FROM THE PROCESS, never from the payload: the payload is
# what the model's side produced. `owner` and `panel` cannot be derived - the
# environment of a panel save or a prompt hook says only "a session" - so those
# two callers name the word themselves; any word off the list is replaced by
# the derived one.
ACTOR_KINDS = ("owner", "panel", "drive", "session", "ci", "shell")
# A MIRROR of `hooks/_config.WRITER_SESSION_ENV` and `WRITER_ROLES`, pinned
# equal by the suite: a committed row's shape may not hang on a fail-soft
# import of hooks/ that returns None whenever they are unreachable.
WRITER_SESSION_ENV = "AUDIT_WRITER_SESSION"
WRITER_ROLES = ("writer", "reviewer")
# The orchestrating session's own Bash. It does NOT say a person typed the
# command: the owner's `!cmd` and the model's tool call carry the same
# environment, so the row says what is known and no more.
MAIN_ROLE = "main"
DRIVE_ORIGIN_ENV = "AUDIT_DRIVE_ORIGIN"
DRIVE_ORIGIN_OWNER = "owner-prompt"
# GitHub Actions and most hosted runners export `CI`; Azure Pipelines exports
# `TF_BUILD` instead.
CI_ENV_VARS = ("CI", "GITHUB_ACTIONS", "TF_BUILD")
ACTOR_ENV_VARS = ((ENV_SESSION_VAR, WRITER_SESSION_ENV, DRIVE_ORIGIN_ENV)
                  + CI_ENV_VARS)


def _env_on(value):
    return str(value or "").strip().lower() not in ("", "0", "false", "no")


def process_actor(env=None):
    """(kind, role) of the process writing, read off `env` (else os.environ).

    The ORDER is the precedence, most specific first. The writer marker wins
    over everything: the runner sets it on the session it starts, and that
    session inherits the drive marker and a session id from whatever started
    the runner. The drive marker wins over the session id, because the hook
    that starts a drive runs inside the owner's session. A marker value the
    runner never writes is still a runner session, but names no role - `main`
    would hand it the orchestrator's identity."""
    source = os.environ if env is None else env
    marker = str(source.get(WRITER_SESSION_ENV) or "").strip()
    if marker:
        return "session", (marker if marker in WRITER_ROLES else None)
    if str(source.get(DRIVE_ORIGIN_ENV) or "").strip() == DRIVE_ORIGIN_OWNER:
        return "drive", None
    if str(source.get(ENV_SESSION_VAR) or "").strip():
        return "session", MAIN_ROLE
    if any(_env_on(source.get(name)) for name in CI_ENV_VARS):
        return "ci", None
    return "shell", None


# A MIRROR of `hooks/_config.SESSION_SUBJECT_ENV`, pinned equal by the suite as
# the marker is: the runner sets it beside the marker, to the task or phase the
# session was started for.
SESSION_SUBJECT_ENV = "AUDIT_SESSION_SUBJECT"


def owner_only_refusal(what, env=None):
    """The refusal of `what` - an answer only the owner gives - when this
    process runs inside a runner-started writer or reviewer session, or None
    outside one. A session is told by the marker (`WRITER_SESSION_ENV`) or
    the subject (`SESSION_SUBJECT_ENV`) the runner sets, either non-blank, in
    `env` (else os.environ) - the environment a session's commands inherit,
    never a payload. Both are read, so dropping the one does not make a
    session the owner."""
    source = os.environ if env is None else env
    held = [(name, str(source.get(name) or "").strip())
            for name in (WRITER_SESSION_ENV, SESSION_SUBJECT_ENV)]
    held = [(name, value) for name, value in held if value]
    if not held:
        return None
    return ("refused: %s is the owner's answer, and this call runs inside a "
            "runner-started session (%s) - a writer or reviewer session never "
            "gives it; the owner gives it from the main session" % (
                what, ", ".join("%s=%s" % pair for pair in held)))


# --- owner evidence -------------------------------------------------------------
# THE ROWS A READER TRUSTS AS THE OWNER'S OWN DECISION, and the one place that
# names them. Each action maps to `(via, readers)`: the `actor.via` of the one
# writer that appends it, and the functions that honour it as the owner's
# answer, as `<module basename>.<function>`. The readers are read by
# `_deps.owner_evidence_drift`, which holds every function that asks `owner_row`
# to a row here and every row to a reader that asks it; nothing reads them at
# run time.
#
# Every such row is written with actor kind OWNER_ACTOR_KIND and by its writer alone.
# `_append` refuses the action under any other via or kind, and from inside a
# runner-started session (`owner_only_refusal`); it refuses the owner kind on an
# action this table does not hold, and a table writer's via on an action that
# is not in the table. A writer that composes a row from a caller's words
# (`audit-journal.py append`, a merge side) is refused every row here
# (`generic_writer_refusal`), and a reader asks `owner_row`, which holds the
# row to the same writer - so a row another plugin writer appended is not read
# as the owner's. `hooks/_config` spells the prompt hook's actions and via;
# the suite pins them to this table.
OWNER_ACTOR_KIND = "owner"
OWNER_EVIDENCE = {
    "risk.confirmed": ("record-risk-confirmation",
                       ("drive-phase._confirmed_ids",
                        "record-risk-confirmation._owner_ids")),
    "risk.standing.armed": ("owner-prompt", ("_config.standing_approval",
                                             "_config.standing_sightings")),
    "risk.standing.revoked": ("owner-prompt", ("_config.standing_approval",)),
    "review.diverges.armed": ("owner-prompt", ("_config.standing_approval",
                                               "_config.standing_sightings")),
    "review.diverges.revoked": ("owner-prompt", ("_config.standing_approval",)),
    "owner.prompt": ("owner-prompt", ("_config.owner_prompt_row",)),
}


def _spelled(value):
    """`value` as an owner-evidence check compares it: every space removed and
    the case folded, so a padded or recased spelling is the name."""
    return re.sub(r"\s+", "", value if isinstance(value, str) else "").lower()


def _owner_writer(action):
    """The via of the one writer of owner-evidence `action`, or None when the
    table holds no such action (compared through `_spelled`)."""
    wanted = _spelled(action)
    for name, (via, _readers) in OWNER_EVIDENCE.items():
        if _spelled(name) == wanted:
            return via
    return None


def _owner_vias():
    return set(_spelled(via) for via, _readers in OWNER_EVIDENCE.values())


def owner_evidence_refusal(action, via, kind, env=None):
    """None when a row of `action`, `via` and actor `kind` may be appended,
    else why not. `env` (else os.environ) is asked whether this process runs
    inside a runner-started session."""
    writer = _owner_writer(action)
    if writer is None:
        if kind == OWNER_ACTOR_KIND:
            return ("refused: actor kind %r is carried only by an owner-evidence "
                    "row (`_journal_io.OWNER_EVIDENCE`), and %r is none"
                    % (OWNER_ACTOR_KIND, action))
        if _spelled(via) in _owner_vias():
            return ("refused: via %r writes owner-evidence rows only, and %r is "
                    "none" % (via, action))
        return None
    if _spelled(via) != _spelled(writer) or kind != OWNER_ACTOR_KIND:
        return ("refused: %r is the owner's decision, and only %s writes it, "
                "as actor kind %r; this row names via %r and kind %r"
                % (action, writer, OWNER_ACTOR_KIND, via, kind))
    return owner_only_refusal("a %r row" % (action,), env)


def generic_writer_refusal(action, via, kind=None):
    """None when a writer that composes a row from a caller's words may write
    one of `action`, `via` and `kind`, else why not. Such a writer is never
    the writer of an owner-evidence row, so every table action, every table
    via and the owner kind are refused outright."""
    writer = _owner_writer(action)
    if writer is not None:
        return ("%r is the owner's decision, which only %s writes" % (
            action, writer))
    if _spelled(via) in _owner_vias():
        return ("via %r is written only by an owner-evidence writer" % (via,))
    if kind == OWNER_ACTOR_KIND:
        return ("actor kind %r is carried only by an owner-evidence row"
                % (OWNER_ACTOR_KIND,))
    return None


def _table_writer_actor(row, actions):
    """The actor of `row` when it is a row of one of `actions` (a name or
    several) that OWNER_EVIDENCE holds, appended under that action's writer's
    via; else None. The kind is not read here."""
    if not isinstance(row, dict):
        return None
    wanted = (actions,) if isinstance(actions, str) else tuple(actions or ())
    action = row.get("action")
    if action not in wanted:
        return None
    writer = OWNER_EVIDENCE.get(action, (None,))[0]
    actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
    return actor if writer is not None and actor.get("via") == writer else None


def owner_row(row, actions):
    """True when `row` is an owner-evidence row of one of `actions` (a name or
    several) written by that action's writer: its action is in
    OWNER_EVIDENCE and among `actions`, its `actor.via` the table's writer and
    its `actor.kind` OWNER_ACTOR_KIND. A row any other writer appended - or one
    naming an action the table does not hold - is not the owner's."""
    actor = _table_writer_actor(row, actions)
    return actor is not None and actor.get("kind") == OWNER_ACTOR_KIND


def kindless_owner_row(row, actions):
    """True when `row` is what `owner_row` accepts for `actions` in every field
    but its actor kind: the table's writer's via under another kind. Such a row
    was written before owner evidence carried its kind - the owner's command
    then took the kind the process derived - and nothing can tell it from one
    another writer planted under that via, so it is never honoured as the
    owner's answer. A reader uses it only to say that one exists and which
    owner command re-affirms it."""
    actor = _table_writer_actor(row, actions)
    return actor is not None and actor.get("kind") != OWNER_ACTOR_KIND


def summary_items(text):
    """The comma-separated items of `text`, the tail of a row's summary, with
    blanks dropped. A summary clipped by the bound ends with
    SUMMARY_TRUNCATED, and its last item may be cut, so that one is left out
    rather than read as a whole item."""
    text = text if isinstance(text, str) else ""
    clipped = text.endswith(SUMMARY_TRUNCATED)
    items = [i.strip() for i in (text[:-len(SUMMARY_TRUNCATED)] if clipped
                                 else text).split(",")]
    return [i for i in (items[:-1] if clipped else items) if i]


def actor_kind(claimed, env=None):
    """(kind, role) for a row whose writer named `claimed` as its kind.

    A word of ACTOR_KINDS is kept; anything else is replaced by the derived
    kind. The role is the process's, and only when the kept kind IS the
    derived one: a caller can name its kind but never its role, so a payload
    calling itself a writer gets no role it cannot prove."""
    kind, role = process_actor(env)
    if claimed in ACTOR_KINDS and claimed != kind:
        return claimed, None
    return kind, role


def month_of(ts):
    return str(ts)[:7] if len(str(ts)) >= 7 else time.strftime("%Y-%m", time.gmtime())


# The part of a writer id that names a LINKED WORKTREE, after the session's.
WORKTREE_MARK = "wt-"


# The per-worktree key's file, kept in the worktree's OWN git dir: git gives
# every linked worktree a private one (`.git/worktrees/<name>`), so the key is
# the worktree's whatever `stateDir` says - a shared absolute stateDir would
# otherwise hand every worktree one token.
WORKTREE_TOKEN_FILE = "audit-journal-writer"

# `worktree_key`'s POSITIVE answers per resolved git root, each with the stat
# of the worktree's `.git` file it was read under. Every append asks, and a
# manifest edit appends several rows in one hook process, so a key is kept -
# but only while that `.git` file is the same file: a worktree removed and
# added back at the same path gets a new `.git` file and a fresh git dir with
# no token, and a long-lived process (the panel server) must see that. A None
# is never kept, so a transient failure is asked again. Measured 2026-09-26, 40
# appends in a linked worktree per run, four runs each at two different times
# of a loaded machine: before, medians of 11.0, 12.0, 17.2 and 16.8 ms per row
# (range 10.0-32.9); after, 0.18-0.20 ms (range 0.15-18.9 - the maximum is the
# first append of a run, which still asks git).
_WORKTREE_KEYS = {}


def worktree_key(project, config=None):
    """`wt-<8 hex>` when the project's repository checkout is a LINKED git
    worktree, else None.

    ONE WRITER PER FILE is what keeps a journal merge free of conflicts, and the
    writer id used to be the session alone - so every worktree a session drove
    appended the same basename, and merging two of those branches met one file
    whose same-second rows said different things.

    GIT ANSWERS WHICH CHECKOUT THIS IS, asked where the config's `gitRoot` says
    the repository is: a linked worktree's `--git-dir` differs from its
    `--git-common-dir`, and a main checkout's - and a submodule's - do not.
    Reading `<project>/.git` instead missed every project whose gitRoot is a
    subdirectory and took a submodule for a worktree. The key is a random token
    in that worktree's own git dir, so it names no path or machine and no two
    worktrees can share it.

    None - the session-keyed name every earlier release wrote - for a main
    checkout, so an existing file goes on growing; and, as the stated limit,
    when git cannot be asked or the token cannot be stored, where two
    worktrees of one session do share that name again."""
    mod = _config_mod()
    config = load_config(project) if config is None else config
    try:
        where = (str(mod.git_root_dir(mod.Path(project), config or {}))
                 if mod is not None else str(project))
        memo = os.path.realpath(where)
    except Exception:
        return None
    dotgit = os.path.join(where, ".git")
    if os.path.isdir(dotgit):
        return None                # a main checkout: git's own directory
    try:
        st = os.stat(dotgit)
        stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None               # no `.git` here: ask git, keep nothing
    held = _WORKTREE_KEYS.get(memo)
    if stamp is not None and held is not None and held[0] == stamp:
        return held[1]
    key = _worktree_key_uncached(where)
    if key and stamp is not None:
        _WORKTREE_KEYS[memo] = (stamp, key)
    else:
        _WORKTREE_KEYS.pop(memo, None)
    return key


def _worktree_key_uncached(where):
    """`worktree_key`'s answer for the git root `where`: the two git dirs asked
    through `_config.git_place`, whose process memo keeps them while the
    `.git` entry of the top git named is the same entry - so a project below
    that top, which `worktree_key`'s own memo cannot key, asks git once per
    process rather than once per append. Only the place is kept: the token
    file is read again on every call that reaches here. None when `_config` will not load, beside every
    other way git cannot be asked."""
    mod = _config_mod()
    if mod is None:
        return None
    try:
        lines = mod.git_place(where, ["--git-dir", "--git-common-dir"])[0]
    except Exception:
        return None
    if not lines or len(lines) != 2:
        return None
    git_dir = os.path.realpath(os.path.join(where, lines[0]))
    common = os.path.realpath(os.path.join(where, lines[1]))
    if git_dir == common:
        return None
    path = os.path.join(git_dir, WORKTREE_TOKEN_FILE)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            held = fh.read().strip()
        if _TOKEN_RE.match(held):
            return WORKTREE_MARK + held[:8]
    except Exception:
        pass
    minted = os.urandom(8).hex()
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(minted + "\n")
    except Exception:
        return None
    return WORKTREE_MARK + minted[:8]


def file_for(directory, ts, actor, fallback=None, worktree=None):
    """`<YYYY-MM>.<writer>.jsonl`, the writer being the session (or the
    fallback) and, in a linked worktree, `worktree_key`'s answer after it:
    `<YYYY-MM>.<writer>.wt-<8 hex>.jsonl`."""
    writer = writer_id(actor, fallback=fallback)
    if worktree:
        writer = "%s.%s" % (writer, worktree)
    return os.path.join(directory, "%s.%s.jsonl" % (month_of(ts), writer))


# --- the plugin's own appends, declared to the guard -------------------
# An append puts a journal file into `git status`, and `guard-bash-writes` used to
# blame whatever shell command ran next. The fix is a sidecar naming the files the
# plugin itself wrote, which that guard subtracts before it reads the journal
# class. `journal-writes.py` writes one per SESSION; the panel
# server is the plugin's other journal writer and is not a session at all, so it
# needs the same claim under a key of its own.
#
# THIS IS THE SHARED HOME FOR THAT WRITE, and `journal-writes.py` still carries its
# own copy of it -- a hook may not import from `scripts/`, but it already loads
# THIS module (`_config._load_journal_lib`) to append at all, so it can be
# collapsed onto these two functions without gaining an edge. Until it is, the
# agreement between the two spellings is pinned by a case rather than asserted by
# a comment: a copy with a comment saying it is a copy is still a copy.
#
# `guard-bash-writes` reads these files and CANNOT share the derivation, because a
# hook importing `scripts/` is the one edge the layer rule forbids outright. Its
# reader is driven against this writer by a case for the same reason.
PLUGIN_WRITE_SIDECAR = "bash-writes-plugin-%s.json"
PLUGIN_WRITE_KEY = "pluginWrote"
MAX_WRITER_KEY_CHARS = 40

# The fixed key every CLI writer files under, mirrored in `guard-bash-writes` as
# `CLI_WRITER`. A script run from Bash is handed no session id -- the id
# reaches a hook on its stdin payload and reaches argv nowhere -- so it cannot use
# the per-session slot `journal-writes.py` writes, and a key per process would
# fragment the claim exactly as it would have fragmented the panel's. One key for
# all of them is the shape the panel's own key already established.
CLI_JOURNAL_WRITER = "cli"


def plugin_write_sidecar(project, config, writer):
    """`<stateDir>/bash-writes-plugin-<writer>.json`, or None when there is no
    state directory to resolve it against.

    `stateDir` and not the journal directory: the claim is local, per-checkout
    scratch that ages out with the rest of the session state (the `bash-writes-`
    prefix is in `detect-plan-skip`'s GC tuple), while the journal is the
    opposite kind of artifact and stays tracked.

    Sanitised and clipped the way a session id is, because `writer` names a FILE
    and a caller that can write a separator into it can write outside the state
    directory."""
    mod = _config_mod()
    if mod is None:
        return None
    key = _SAFE.sub("-", str(writer or "")).strip("-.")[:MAX_WRITER_KEY_CHARS]
    key = key.strip("-.")
    if not key:
        return None
    try:
        state = mod.state_dir(mod.Path(project), config or {})
    except Exception:
        return None
    return os.path.join(str(state), PLUGIN_WRITE_SIDECAR % key)


def record_plugin_write(project, config, writer, path):
    """Note that `writer` -- a part of this plugin -- appended to journal file
    `path`. Returns the slot it wrote, or None. Never raises.

    ONE WRITER PER SLOT is the whole safety argument, and it is why `writer` is a
    parameter rather than a constant: hooks registered on one event run in
    parallel, so the session's slot and the panel's slot must be different files.
    Two writers on one slot would lose an entry, and a lost entry is a shell
    command blamed for the plugin's own append -- the fault this exists to close.

    The path is stored repo-relative, because that is the only spelling the guard
    can compare against a `git status` line."""
    mod = _config_mod()
    slot = plugin_write_sidecar(project, config, writer)
    if mod is None or slot is None or not path:
        return None
    try:
        rel = mod.rel_path(project, str(path))
    except Exception:
        return None
    wrote = []
    try:
        with open(slot, "r", encoding="utf-8") as fh:
            held = json.load(fh)
        if isinstance(held, dict) and isinstance(held.get(PLUGIN_WRITE_KEY), list):
            wrote = [str(x) for x in held[PLUGIN_WRITE_KEY]]
    except Exception:
        pass                     # no slot yet is the normal first-append state
    if rel in wrote:
        return slot
    wrote.append(rel)
    try:
        mod.ensure_local_dir(os.path.dirname(slot))
        with open(slot, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({PLUGIN_WRITE_KEY: wrote}, fh)
    except Exception:
        return None
    return slot


# --- reading ------------------------------------------------------------------
def rows_from_text(text):
    """(rows, torn) for the CONTENTS of a journal file -- `read_file` over a path.

    SPLIT OUT BECAUSE TWO CALLERS DO NOT HAVE A PATH. The git anchor compares the
    working copy against `git show HEAD:<file>`, which arrives as bytes and never
    as a file, and `merge_rows` is handed rows a caller already read. Both need
    the SAME torn-tail rule and the same unparseable-row marker as a live read,
    and a second parser is how the anchor would come to disagree with `verify`
    about what a row even is."""
    rows, torn = [], False
    lines = str(text).splitlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except Exception:
            if i == len(lines) - 1:
                torn = True
                continue
            rows.append({"_unparseable": True, "_line": i + 1})
            continue
        rows.append(obj if isinstance(obj, dict) else
                    {"_unparseable": True, "_line": i + 1})
    return rows, torn


def read_file(path):
    """(rows, torn). `torn` is True when the LAST line is not parseable JSON.

    A torn tail is what a crash mid-append leaves behind, and it is a different
    thing from a corrupted row: the chain up to it is intact and nothing has been
    hidden. Reported as a warning, and the rows before it still verify.

    An unreadable file is `([], False)` and not an exception: this is the read
    every consumer makes of every file it finds, and a directory listing that
    raced a `git mv` must not take `verify` down."""
    text, _problem = _read_text(path)
    if text is None:
        return [], False
    return rows_from_text(text)


def _read_text(path):
    """`(text, None)`, or `(None, sentence)` naming the file and why it was not
    read - the one open both `read_file` and `read_all_reporting` make."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read(), None
    except Exception as exc:
        return None, "%s could not be read: %s" % (os.path.basename(path),
                                                   _why_of(exc))


def journal_files(directory):
    """Every journal file in `directory`, plus `directory/archive/` -- exactly
    ONE level, deliberately not a walk: `archive/` is the single subdirectory
    this module itself creates (the `archive` subcommand git-mv's whole
    month-files into it), so it is the only place a journal file can
    legitimately be, and a general recursion would sweep in anything a user
    nested under the journal and make every consumer pay O(tree) for it.

    Sorted as full paths, so live files come first (a month name starts with a
    digit, `archive/` with a letter). The chain seed stays the BASENAME either
    way (see genesis_prev), which is why a `git mv` into archive/ leaves every
    chain verifying unchanged: untouched bytes under the same name."""
    return _journal_listing(directory)[0]


def _why_of(exc):
    """The OS's own words for a refusal, without the path `str(exc)` carries -
    the sentence names the file by its basename and a gate line is printed."""
    return getattr(exc, "strerror", None) or exc.__class__.__name__


def _journal_listing(directory):
    """`(paths, problems)`: `journal_files`' answer, and one sentence for each
    directory that exists and could not be listed.

    A directory that is simply not there - no journal yet, no `archive/` yet - is
    the normal state and no problem; any other refusal is one, because a listing
    that failed reads as a journal with fewer files."""
    problems = []

    def names(where):
        try:
            return [os.path.join(where, n) for n in os.listdir(where)
                    if n.endswith(".jsonl")]
        except (FileNotFoundError, NotADirectoryError):
            return []
        except Exception as exc:
            problems.append("%s could not be listed: %s"
                            % (os.path.basename(where) or where, _why_of(exc)))
            return []
    out = names(directory) + names(os.path.join(directory, ARCHIVE_DIRNAME))
    return sorted(out), problems


def row_moment(row):
    """`row`'s `ts` as epoch seconds (`_usage_core.parse_ts`), or None when it
    names no moment.

    THE TRAIL'S MOMENT READ, so every order taken over journal rows is an
    order of instants: compared as TEXT, a stamp carrying an offset or a
    fractional second sorts by its spelling - `10:30+02:00` after `09:30Z`,
    though it is an hour earlier. The evidence ledger's `stamp_moment` reads
    through the same parser."""
    return _usage_core.parse_ts(row.get("ts")) if isinstance(row, dict) else None


def _moment_key(row):
    """A sort key placing rows whose `ts` names no moment FIRST, then the rest
    by that moment - an unreadable stamp never sorts after a readable one."""
    moment = row_moment(row)
    return (moment is not None, moment if moment is not None else 0.0)


def read_all(project, config=None):
    """Every row in the journal, oldest first BY MOMENT (`row_moment`), each
    tagged with its file; rows naming no moment first, and a tie by file name
    and then read order. The tie order across files is a fixed order to print
    in, not which row came first: a reader that asks what was said LAST reads
    through `last_words`."""
    return read_all_reporting(project, config)[0]


def read_all_reporting(project, config=None, wants=None):
    """`(rows, problems)`: `read_all`'s rows, and one sentence for each journal
    file that could not be read and each directory that could not be listed.

    FOR A READER WHOSE VERDICT DEPENDS ON THE ROWS BEING ALL OF THEM. `read_file`
    answers an unreadable file with no rows, by design, so a gate over `read_all`
    graded a journal missing a file as a journal that said nothing.

    `wants(name, text)`, when given, is asked of every file that was read and
    a file it answers False for is left unparsed: a reader that can say from a
    file's text that no row it needs is there pays no parse for it."""
    directory = journal_dir(project, config)
    paths, problems = _journal_listing(directory)
    out = []
    for path in paths:
        text, problem = _read_text(path)
        if problem:
            problems.append(problem)
            continue
        if wants is not None and not wants(os.path.basename(path), text):
            continue
        rows, _torn = rows_from_text(text)
        for r in rows:
            if r.get("_unparseable"):
                continue
            r = dict(r)
            r["_file"] = os.path.basename(path)
            out.append(r)
    out.sort(key=lambda r: _moment_key(r) + (r.get("_file") or "",))
    return out, problems


def last_words(rows, words_of):
    """`{key: set(word, ...)}` - every word that could be the LAST one the
    trail said about each key. `rows` come in `read_all`'s order, `_file`
    included; `words_of(row)` names the `(key, word)` pairs one row says, an
    empty list for a row that says nothing.

    WHY A SET. A `ts` is one second, and two writers' rows stamped with the
    same second carry no order between them: neither file records the other,
    and `read_all`'s tie by file name is a fixed order to print in, not a fact
    about which row came first. So in the newest second that speaks of a key,
    each writer's own last word on it is a possible last word - a writer's
    rows are in the order it appended them - and the set holds every one. A
    single word means the order was recorded; several mean it was not, and the
    caller settles them in the direction its own question makes safe. A row
    with no `_file` counts as one writer with every other such row.

    A row older than the newest second already held for its key is passed
    over, so an input out of moment order cannot wind a key back."""
    newest = {}
    for row in rows:
        moment = _moment_key(row)
        writer = row.get("_file") or ""
        for key, word in words_of(row):
            held = newest.get(key)
            if held is not None and moment < held[0]:
                continue
            if held is None or moment > held[0]:
                held = (moment, {})
                newest[key] = held
            held[1][writer] = word
    return dict((key, set(by_writer.values()))
                for key, (_moment, by_writer) in newest.items())


def writer_of(basename):
    """The writer id a journal file's NAME carries, or "" when it carries none.

    `<YYYY-MM>.<writerId>.jsonl`, so the writer is everything between the first
    dot and the extension -- a session id may itself contain dots, which is why
    this partitions from the LEFT once and strips the suffix, rather than
    splitting on every dot and taking a field by number."""
    stem = basename[:-len(".jsonl")] if basename.endswith(".jsonl") else basename
    _month, _dot, wid = stem.partition(".")
    return wid


def _counted(values):
    """[(value, times)] for a list, most-seen first then alphabetically.

    A TOTAL ORDER BEFORE ANYTHING SERIALISES IT: a dict's key order varies per
    process, and this list is printed and JSON-dumped, so two runs over one
    journal would otherwise differ in the noise instead of in the news."""
    seen = {}
    for value in values:
        seen[value] = seen.get(value, 0) + 1
    return sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))


def session_index(project, config=None):
    """Which session wrote which journal file -- the mapping a file NAME cannot
    carry.

    Returns {"dir", "exists", "env", "files": [...], "mine": [names],
    "unmapped": [names]}, each file entry {"file", "writer", "rows", "first",
    "last", "sessionIds", "envSessionIds", "mine"}.

    WHAT MAKES A FILE "MINE" is asked through `writer_id`, the same function that
    NAMED the file, rather than by comparing prefixes here: the name is a
    sanitised 24-character slice of a session id, and a second opinion about how
    that slice is taken is how a report comes to disagree with the writer about
    which file is whose.

    `unmapped` is the honest gap and is reported rather than left as silence. A
    file whose rows carry no `envSessionId` is EITHER a file whose writer read
    the same id from its environment OR a file written before the field existed,
    and nothing here can tell those apart -- so it says both instead of implying
    the first."""
    config = load_config(project) if config is None else config
    directory = journal_dir(project, config)
    env = env_session_id()
    env_writer = writer_id({"sessionId": env}) if env else None
    out = {"dir": directory, "exists": os.path.isdir(directory), "env": env,
           "files": [], "mine": [], "unmapped": []}
    for path in journal_files(directory):
        where = _output.posix_rel(path, directory)
        rows, _torn = read_file(path)
        rows = [r for r in rows if not r.get("_unparseable")]
        sids, esids, stamps = [], [], []
        for row in rows:
            actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
            if actor.get("sessionId"):
                sids.append(str(actor["sessionId"]))
            if actor.get("envSessionId"):
                esids.append(str(actor["envSessionId"]))
            if row_moment(row) is not None:
                stamps.append((row_moment(row), str(row["ts"])))
        writer = writer_of(os.path.basename(path))
        known = set(sids) | set(esids)
        # A worktree-keyed file is `<session writer>.wt-<key>`: still the
        # session's, named one worktree further.
        mine = bool(env) and (env in known or writer == env_writer
                              or writer.startswith("%s.%s" % (env_writer,
                                                             WORKTREE_MARK)))
        entry = {"file": where, "writer": writer, "rows": len(rows),
                 # By moment; the stamp as written is what is shown.
                 "first": min(stamps)[1] if stamps else None,
                 "last": max(stamps)[1] if stamps else None,
                 "sessionIds": _counted(sids), "envSessionIds": _counted(esids),
                 "mine": mine}
        out["files"].append(entry)
        if mine:
            out["mine"].append(where)
        if not esids:
            out["unmapped"].append(where)
    return out


# --- the lock around one file's tail -----------------------------------------
# Two appends by the SAME writer (a panel save while a hook fires, say) both read
# the last row for `prev`, and without this both would write the same `prev` --
# producing a break that reads exactly like a deleted row. A false tamper verdict
# is worse than a missing row, so when the lock cannot be taken the append is
# declined rather than risked.
#
# TWO CHAINED RECORDS TAKE THIS LOCK, which is why the refusal names the one it
# is about rather than saying "journal" for both. `_evidence_io.append_row` reads
# a tail for `prev` exactly as `_append` does, and a lock of its own in that file
# would be a second implementation of one rule -- the shape this module already
# declines for the chain itself.
def _acquire(path, record="journal"):
    lock = path + ".lock"
    deadline = time.time() + LOCK_WAIT_SECONDS
    while True:
        try:
            # A name another process still holds open is refused with a
            # permission error on Windows; that is contention, waited out inside
            # this append's deadline, and raised only once the deadline passes.
            fd = _output.while_shared(
                lambda: os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644),
                deadline, clock=time.time)
            os.close(fd)
            return lock
        except OSError as exc:
            if exc.errno not in (errno.EEXIST,):
                raise
        if _is_stale(lock) and _break_stale(lock):
            continue                    # its writer is gone; do not wait forever
        if time.time() >= deadline:
            raise IOError("%s is locked by another writer: %s" % (record, lock))
        time.sleep(0.02)


def _is_stale(path):
    """True when `path` exists and is older than LOCK_STALE_SECONDS. A path that
    vanished is not stale: whoever removed it is the one acting on it."""
    try:
        return time.time() - os.stat(path).st_mtime > LOCK_STALE_SECONDS
    except OSError:
        return False


# BREAKING A STALE LOCK IS ITSELF A CRITICAL SECTION. The judgement that a lock is
# stale is a stat taken before the removal, and a waiter preempted between the two
# can wake to a lock another waiter has already broken and replaced with its own:
# removing the name then removes a LIVE lock, two writers append with one `prev`,
# and `verify` reports a tamper nobody committed. So a waiter breaks only while
# holding `<lock>.break`, taken with the same O_EXCL as the lock, and it judges the
# lock AGAIN under it: a lock replaced in between reads as fresh and is left alone.
# Under the breaker only a lock's own writer can still remove the name.
#
# A STALE BREAKER IS CLEARED THE SAME CAREFUL WAY. A breaker is held for one stat
# and one unlink, so one older than LOCK_STALE_SECONDS belongs to a process that
# died or was stopped inside those calls. Waiters clearing it can be overtaken
# exactly as waiters breaking a lock can, so `_clear_stale_breaker` renames it to a
# name only this waiter uses (one rename wins per file), judges the renamed file
# again, and unlinks it only if it is still stale. If the re-judgement shows a
# fresh breaker, the rename took a live one another waiter had just created; this
# waiter puts a breaker back under the name and backs off. It is put back with the
# same O_EXCL create the lock uses, not a hard link: a breaker has no content and
# its owner releases it by NAME, so a new file under that name excludes exactly as
# well, and it needs nothing from the filesystem that the lock itself does not.
# A put-back the filesystem refuses for any reason other than "the name is taken"
# raises, so the append declines rather than proceeding with exclusion it knows is
# lost; the claim is released on every path, an exception included.
#
# WHAT REMAINS, stated here rather than implied away. Every case below starts from a
# breaker that was ALREADY STALE - a waiter that died or was stopped inside its own
# stat and unlink - and a waiter that judged it stale just before another cleared it
# and took a fresh one. Between this waiter's rename and its put-back the name is
# empty, and two things can follow:
# - a third waiter takes the empty name. The put-back is refused, and the fresh
#   breaker's owner, which still believes it holds the name, later releases it by
#   name - removing the third waiter's breaker while that waiter is still breaking,
#   and letting a fourth in. Two waiters then hold a breaker for one stale lock at
#   once, and the double break this protocol exists to prevent is possible again.
# - the owner finishes inside that window (its release finds no file) and the
#   put-back lands after it: a breaker comes back that nobody holds. No stale lock
#   beside it can be broken until it ages past LOCK_STALE_SECONDS, and writers that
#   find the lock stale meanwhile give up after LOCK_WAIT_SECONDS. This needs one
#   other waiter, not two; its cost is appends declined, never a forked chain.
# And one window no breaker can close: a process STOPPED (a debugger, a suspended
# laptop, SIGSTOP) for longer than LOCK_STALE_SECONDS while holding the lock or the
# breaker is indistinguishable from a dead one; when it resumes it acts on the
# judgement it made before it stopped - appends with its old `prev`, or unlinks the
# lock it judged stale. A time bound cannot tell stopped from dead; only a kernel
# lock released when its process exits can, and this module takes none.
def _break_stale(lock):
    """Remove `lock` if it is still stale once this waiter holds the breaker.
    True when this waiter removed it; False when another waiter is breaking it or
    the lock it now sees is not the stale one it judged."""
    breaker = lock + ".break"
    try:
        fd = os.open(breaker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        os.close(fd)
    except OSError as exc:
        # Windows answers a create racing the unlink of the previous breaker
        # with a permission error instead of "exists": the name is being
        # released by another waiter, which is the same refusal, and the caller
        # retries within its deadline rather than failing the append.
        if exc.errno != errno.EEXIST and not _output.sharing_denied(exc):
            raise
        if exc.errno == errno.EEXIST and _is_stale(breaker):
            _clear_stale_breaker(breaker)
        return False
    try:
        if not _is_stale(lock):
            return False
        os.unlink(lock)
        return True
    except OSError:
        return False
    finally:
        _release(breaker)


def _clear_stale_breaker(breaker):
    """Remove `breaker` only if the file this waiter's rename took is stale; for a
    fresh one, a breaker is put back under its name. Raises only when that
    put-back is refused for a reason other than the name being taken."""
    claim = "%s.%d.%s" % (breaker, os.getpid(), os.urandom(4).hex())
    try:
        os.rename(breaker, claim)
    except OSError:
        return                          # gone already: another waiter cleared it
    try:
        if not _is_stale(claim):
            _restore(breaker)
    finally:
        _release(claim)


def _restore(name):
    """Create `name` again with O_EXCL. A name already taken means another waiter
    holds the breaker now, which is the expected refusal; any other refusal means
    exclusion this waiter took from its owner cannot be given back, and is raised."""
    try:
        fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        os.close(fd)
    except OSError as exc:
        if exc.errno != errno.EEXIST:
            raise IOError("a live breaker could not be put back: %s (%s)"
                          % (name, exc))


def _release(lock):
    """Remove `lock`, waiting out a reader that holds it open: a lock left behind
    is one every later writer waits out until it reads as stale."""
    try:
        _output.while_shared(lambda: os.unlink(lock),
                             time.time() + LOCK_WAIT_SECONDS, clock=time.time)
    except OSError:
        pass


# --- redaction: what a committed row is allowed to say -------------------------
# EVERYTHING IN THIS SECTION RUNS BEFORE `row_hash()`, and that is not a detail of
# the ordering -- it is the only window there is. A row cannot be corrected after it
# is written without breaking the chain for every clone that already holds the file,
# so a field that leaks is a field that leaks permanently.
#
# THE OBVIOUS DESIGN IS OUT, and it was measured rather than waved away. Substituting
# known strings -- the user name, $HOME, $TMPDIR -- into placeholders is the shape
# build tooling uses for reproducible paths, and every input domain reachable here
# breaks it: a path belonging to ANOTHER project keeps its whole layout, because the
# repo prefix never fires; a user named `tmp` turns `/tmp/build` into nonsense,
# because a sequential rewriter rescans its own output; a user named `al` turns
# `npm install` into `npm inst<user>l`, because substring matching has no token
# boundary; a container with `HOME=/` rewrites every separator in the string.
#
# So the rule is: answer a STRUCTURAL question structurally -- a path either is
# inside this repo or is not, and both ends of that map are known -- refuse to store
# what has no structural answer, and leave transform knowledge (dash-joined, `%2F`,
# backslash) to the DETECTOR in `tools/check-committed-pii.py`. A detector may
# over-flag, because a human reads it; a rewriter that under-redacts says nothing at
# all, and the thing it missed is already committed.

UNNAMED_PROGRAM = "(unnamed)"
# A program name and nothing that could be a path or an assignment. The row that
# started this begins with a shell assignment whose value is an absolute path, so a
# naive "first token" summary would have put the entire leaking path into the one
# field meant to be safe. `=` and `/` are excluded for that reason, not for tidiness.
_PROGRAM_RE = re.compile(r"^[A-Za-z0-9._+-]{1,32}$")


def program_token(command):
    """The first token of `command` when it is plainly a program name, else
    `UNNAMED_PROGRAM`.

    Fails toward the safe constant, the same direction `panel-server._redact_token`
    fails in: anything the shape does not recognise is replaced rather than passed
    through, because the inputs that do not look like a program name are exactly the
    ones carrying something else."""
    text = command if isinstance(command, str) else str(command or "")
    head = text.strip().split(None, 1)[:1]
    if head and _PROGRAM_RE.match(head[0]):
        return head[0]
    return UNNAMED_PROGRAM


def command_facts(command):
    """What a row may say about a command it is no longer allowed to store.

    The digest is over the command AS RECEIVED and never over the clipped form: a
    digest of a truncated command answers a different question from the one a reader
    believes they are asking, and afterwards the two are indistinguishable. The byte
    length is the UTF-8 length for the same reason -- it is what was hashed."""
    text = command if isinstance(command, str) else str(command or "")
    raw = text.encode("utf-8")
    return {"commandSha256": hashlib.sha256(raw).hexdigest(),
            "commandBytes": len(raw),
            "program": program_token(text)}


def redacted_text(project, text):
    """One line of program output, every path token in it redacted, then bounded.

    THE FREE-TEXT COUNTERPART TO `repo_relative_or_token`, and it is that function
    under every token rather than a second rule: a path either is inside this repo
    or it is not, and the answer for a token sitting in a sentence cannot differ
    from the answer for the same token standing alone.

    REDACT, THEN BOUND - AND NOT FOR `normalise_details`' REASON, which was tried
    here first and does not hold. That field's argument is that a clip landing
    mid-path leaves a prefix of a home directory; `_clip_marked` cuts the TAIL, so
    the head that makes a token recognisable - the leading `/`, `~` or drive
    letter - always survives the cut and the redactor still fires on what is left.
    The mutation battery is what said so: swapping the two lines changed no
    leakage assertion at all.

    WHAT THE ORDERING REALLY BUYS IS THE BUDGET. A long outside path collapses to
    a short token, so redacting first spends `MAX_VALUE_CHARS` on what the line
    MEANS; bounding first spends it on bytes that are about to become a token and
    throws away the sentence after the path - which, on a stack frame, is the part
    naming what actually went wrong. `rt3` is that difference, and it is the case
    that goes red when the two lines are swapped.

    A URL PAYS FOR THAT DIRECTION. A `scheme://host/x` is path-shaped to the
    grammar above and comes back spelled as a repo-relative path, and that is the
    trade taken deliberately: the alternative is a grammar that must recognise
    every non-path a runner can print, and the cost of getting THAT wrong is a
    permanent leak in a committed file rather than a mangled link.

    IT REWRITES ONLY TOKENS CARRYING A SEPARATOR, which is said here because the
    gap is real: a bare directory NAME that happens to be a session slug is not
    path-shaped to the grammar above and survives. `tools/check-committed-pii.py`
    is the backstop that reads the committed bytes for exactly that vocabulary,
    and a limit nothing names is indistinguishable from coverage.

    A TOKEN WHOSE LEADING SEPARATOR IS ALREADY GONE IS ANOTHER SUCH LIMIT, and
    it is one this function cannot close: `Users/someone/x` is a path a caller
    mangled and it resolves as repo-relative, which is the right answer for the
    string it was handed. The place to keep the separator is the producer, and
    `run-test-gate.files_named` is the one that was removing it.
    """
    return _clip_marked(redacted_paths(project, text),
                        MAX_VALUE_CHARS, VALUE_TRUNCATED)


def check_free_text(project, field, value, roots=None):
    """None when `value` may be stored as a caller typed it, else the refusal.

    FOR TEXT A CALLER HANDS A VERB - a note, an outcome, a reason, a finding,
    a panel field - and asked BEFORE the verb writes anything. The manifest
    stores that text verbatim and the journal row repeats it, so the value is
    judged AS TYPED: an in-repo absolute path is refused here too, because the
    manifest would keep it spelled from the root even where a row would not.
    The plugin's OWN text never comes through here; `redacted_free_text` is its
    rule, because a hook or a verb must not lose its own row over a value.

    The refusal names `field`, the shape and the remedy and NEVER the value -
    a message that echoed the path would publish it in whatever log caught it.
    Nothing calls this on a verb's behalf: a verb that writes caller text
    without asking it is a hole the journal's redaction narrows only for the
    row, never for the manifest."""
    text = _judged_text(value)
    if text is None:
        return None
    if roots is None:
        roots = _checkout_roots(project)
    shape = machine_path_shape(text, roots)
    if shape is None:
        return None
    return ("%s carries a machine path (%s), and the plan and its hash-chained "
            "journal are committed and can never be corrected afterwards - "
            "refused, nothing written. Say it as a repo-relative path, or write "
            "<home>/... or <scratchpad>/... in its place." % (field, shape))


# --- details (row v2) ---------------------------------------------------------
def _clip_marked(text, limit, marker):
    """`text` bounded to `limit`, SAYING SO when it had to be cut.

    ONE RULE, BOTH BOUNDS. A `summary` and a `details` value are held to different
    budgets -- a value is one piece of evidence, a summary is the whole sentence
    `audit-journal list` prints -- but a cut announces itself identically in both,
    and the caller passes the pair so each call site still names the constant a
    reader can go and measure.

    The marker is spent OUT OF `limit` rather than added on top of it, so the bound
    stays a fact about the field instead of an approximation the marker pushes
    past.

    Returns the text unchanged when it fits, so the overwhelming majority of rows
    hash exactly as they did before either bound existed; only text that was
    already past its bound changes at all.
    """
    if len(text) <= limit:
        return text
    return text[:limit - len(marker)] + marker


def _clip(value, limit=MAX_VALUE_CHARS):
    """One details value, bounded -- and saying so when it had to be cut.

    Strings are held to MAX_VALUE_CHARS; scalars pass; anything structured is
    spelled canonically first, so the bound applies to what would actually be
    written -- and so does the marker, which is the half that used to be missing:
    a canonical spelling cut mid-brace is not JSON any more and had nothing on it
    to say why."""
    if isinstance(value, str):
        return _clip_marked(value, limit, VALUE_TRUNCATED)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    try:
        return _clip_marked(canonical(value), limit, VALUE_TRUNCATED)
    except Exception:
        return None


def _clip_quoted(text):
    """A quoted output bounded by `_excerpt.MAX_CHARS`: its two ends and its
    failure lines. One that already is such an excerpt, inside the bound, is not
    cut again - a second cut would drop the lines the first one rescued."""
    if not (_excerpt.is_excerpt(text) and len(text) <= _excerpt.MAX_CHARS):
        text = _excerpt.excerpt(text)
    return _clip(text, _excerpt.MAX_CHARS)


def _token_count(value):
    """A token count as a row keeps it: a non-negative int, else None. A bool
    is not a count, though Python calls it an int."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _model_tokens(value):
    """`modelTokens` as a row keeps it, or None when nothing in it is a count.

    A model whose block is not a dict, or holds no count under one of
    `_usage_core.TOKEN_KEYS`, is dropped; so is every other key inside a block.
    Models are taken in name order, so which ones a cut at `_MAX_TOKEN_MODELS`
    keeps does not depend on the order the writer's dict happened to hold."""
    if not isinstance(value, dict):
        return None
    kept = {}
    for model in sorted(value, key=str):
        block = value[model]
        if not isinstance(block, dict):
            continue
        counts = dict((key, _token_count(block.get(key)))
                      for key in _usage_core.TOKEN_KEYS)
        counts = dict((key, n) for key, n in counts.items() if n is not None)
        if counts and len(kept) < _MAX_TOKEN_MODELS:
            kept[_clip(str(model))] = counts
    return kept or None


def normalise_details(details, project=None):
    """The v2 `details` block: allow-listed keys only, every value bounded, the
    whole block capped. Returns None when there is nothing worth keeping -- the
    row then stays v1, which is what lets old and new rows share a file.

    An unknown key is DROPPED rather than chained in: the hash covers whatever is
    in the row, so an inventive writer would otherwise decide the format for
    every reader that comes after it -- the same rule _normalise applies to the
    row itself.

    `project` is what turns `cwd` from a machine path into a repo-relative one.
    Without it there is no map, and no map means the token: a caller that cannot
    say where the repo is does not thereby earn the right to have the raw path
    written down.

    Every other value is `redacted_free_text` first, so an in-repo absolute path
    is spelled repo-relative and a machine path is redacted here, before anything
    is hashed - never refused, because the row is the writer's own record."""
    if not isinstance(details, dict):
        return None
    roots = _checkout_roots(project)
    out = {}
    for key in DETAILS_KEYS:
        if key not in details:
            continue
        val = details[key]
        if key == "changes":
            if not isinstance(val, list):
                continue
            kept = []
            for change in val[:MAX_CHANGES]:
                if not isinstance(change, dict):
                    continue
                kept.append({k: _clip(redacted_free_text(
                    project, change.get(k), roots))
                    for k in CHANGE_KEYS if k in change})
            out["changes"] = kept
            if len(val) > MAX_CHANGES:
                out["truncated"] = True
        elif key == "truncated":
            if val is True:
                out["truncated"] = True
        elif key == "modelTokens":
            tokens = _model_tokens(val)
            if tokens is not None:
                out[key] = tokens
        elif key == "cwd":
            # REDACT, THEN BOUND, and never the other way round. A clip at
            # MAX_VALUE_CHARS landing mid-path leaves a prefix of somebody's home
            # directory: still enough to identify them, no longer enough to match
            # any rule that would have caught it. Both orderings look correct in
            # review, which is why the ordering has a case of its own.
            out["cwd"] = _clip(repo_relative_or_token(project, val))
        elif key == "failed" and isinstance(val, (list, tuple)):
            joined = ", ".join(str(name) for name in val)
            out[key] = _clip(redacted_free_text(project, joined, roots))
        elif key in ("lastMessage", "failTail") and isinstance(val, str):
            # Redacted before it is cut, for `cwd`'s reason.
            out[key] = _clip_quoted(redacted_free_text(project, val, roots))
        elif key == "basis":
            # A phase.ci basis is a sentence quoting gh and the sign-off it was
            # read at: the drive's unreported bases run past a value's bound, and
            # a head-only cut at that bound drops the part naming why the run
            # list was not read. It gets the bound a quoted output gets, after
            # redaction like the rest.
            out[key] = _clip(redacted_free_text(project, val, roots),
                             _excerpt.MAX_CHARS)
        else:
            text = redacted_free_text(project, val, roots)
            out[key] = _clip(text, _EXCERPT_VALUE_CHARS
                             if isinstance(text, str) and _excerpt.is_excerpt(text)
                             else MAX_VALUE_CHARS)
    if _COMMAND_DETAILS_KEY in details:
        # `command` is no longer in DETAILS_KEYS, so the loop above dropped it;
        # these are what a row carries in its place. Derived from the value AS
        # GIVEN -- the loop never saw it, so the digest is of the whole command
        # rather than of what a clip would have left.
        out.update(command_facts(details[_COMMAND_DETAILS_KEY]))
    if not out:
        return None
    try:
        quoted = [k for k in ("lastMessage", "failTail") if k in out]
        if quoted and len(canonical(out).encode("utf-8")) > MAX_DETAILS_BYTES:
            # The quoted outputs go first: `canonical` escapes every non-ASCII
            # character, so they can pass the cap alone, and the collapse below
            # would take the cost and the verdict with them.
            for key in quoted:
                del out[key]
            out["truncated"] = True
        if len(canonical(out).encode("utf-8")) > MAX_DETAILS_BYTES:
            n_changes = (len(details.get("changes"))
                         if isinstance(details.get("changes"), list) else 0)
            return {"truncated": True, "changes": n_changes}
    except Exception:
        return None
    return out


# --- appending ----------------------------------------------------------------
def _clip_summary(text):
    """The row's `summary`, bounded -- and saying so when it had to be cut.

    A one-line adapter onto `_clip_marked` so the field keeps a named home the
    row builder and its cases can point at; the rule it applies is shared with
    every `details` value one level down."""
    return _clip_marked(text, MAX_SUMMARY_CHARS, SUMMARY_TRUNCATED)


def _normalised_target(target, project):
    """`target`, with an absolute INSIDE-repo spelling collapsed to repo-relative.

    Safe here because `_append` hashes the target's bytes afterwards and both
    spellings resolve to one file, so `stateHash` is unchanged by the rewrite.

    AN ABSOLUTE OUTSIDE-REPO TARGET IS LEFT ALONE, deliberately and against the
    instinct: it is `verify()`'s drift-map KEY and `file_hash()`'s argument, so
    collapsing it to a constant would make two different files share one key and
    invent drift between them. A leak this reader can see beats a wrong answer it
    cannot, and `tools/check-committed-pii.py` reports the case instead.
    """
    text = str(target or "").strip()
    if not (project and os.path.isabs(text)):
        return text
    rel = repo_relative_or_token(project, text)
    return text if rel == OUTSIDE_TOKEN else rel


def _normalise(entry, project=None):
    """The caller supplies the news; this file owns the shape.

    A writer passing an inventive key would otherwise decide the format, and the
    hash covers whatever is in the row -- so an unknown key would be chained in and
    every reader would have to cope with it.

    It also owns what the row is allowed to SAY, which is the same argument one
    level down: a writer that could put a machine path in a committed row would be
    deciding the privacy of every repository this plugin ships into. `project` is
    what makes the path questions answerable; without it the redaction still
    happens, it just cannot resolve anything and says so.

    AND HOW MUCH IT MAY SAY: `summary` goes through `_clip_summary` here, the same
    way every `details` value goes through `_clip` one level down. It is the last
    field of the row that a caller could have used to write a payload into a
    committed file, and it was the field a truncated `details` block points at."""
    entry = entry if isinstance(entry, dict) else {}
    actor = entry.get("actor")
    actor = dict(actor) if isinstance(actor, dict) else {}
    row = {
        "v": ROW_VERSION,
        "ts": str(entry.get("ts") or time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                   time.gmtime())),
        "actor": {
            "author": actor.get("author") if isinstance(actor.get("author"), str)
            else None,
            "sessionId": str(actor.get("sessionId")) if actor.get("sessionId")
            else None,
            # NO `host`. It was written on every row and read by nothing -- not
            # by `verify()`, not by the report, not by the panel, not by the
            # doctor -- while naming the machine of whoever ran the plugin, in a
            # file that is committed on purpose. A digest was the reflex and it
            # was the wrong answer twice over: it keeps a field nobody wants, and
            # an unsalted hash of a name from a vendor's default scheme is
            # enumerable in seconds, so it would have read as protection while
            # providing nearly none. A supplied `host` is dropped like any other
            # key this shape does not know.
            "via": str(actor.get("via") or "unknown"),
        },
        "action": str(entry.get("action") or "").strip(),
        "target": _normalised_target(entry.get("target"), project),
        "summary": _clip_summary(redacted_free_text(
            project, str(entry.get("summary") or ""))),
    }
    # WHICH KIND OF WRITER, read off the process (`actor_kind`): every row
    # carries one, and `role` only when the process proves it.
    kind, role = actor_kind(actor.get("kind"))
    row["actor"]["kind"] = kind
    if role:
        row["actor"]["role"] = role
    # THE OTHER NAME this session answers to, recorded ONLY when it is not
    # the one already above. A hook's payload `session_id` is what names the
    # file; `$CLAUDE_CODE_SESSION_ID` is what the session calls itself, and
    # without one row tying the two together no reader can group a session's
    # rows by the id they have. Absent means "the environment named no other
    # session" -- which is also what every row written before this field means,
    # and `session_index` says so rather than letting silence read as agreement.
    env_sid = env_session_id()
    if env_sid and env_sid != row["actor"]["sessionId"]:
        row["actor"]["envSessionId"] = env_sid
    # WHICH AGENT OF THAT SESSION, when the writer was an agent at all. One
    # session runs an orchestrator and its subagents and they all share
    # `sessionId`, so until this field the trail could say which SESSION changed
    # the plan and never which WRITER inside it -- and a subagent editing the
    # manifest is the exact act two guards refuse. The hook supplies a word for
    # every case it can be in, including the orchestrator's; a writer that was no
    # agent (the panel, the CLI) supplies none and gets no field, which is also
    # what every row written before this release means. `via` is what keeps those
    # two readings apart.
    agent = agent_token(actor.get("agent"))
    if agent:
        row["actor"]["agent"] = agent
    details = normalise_details(entry.get("details"), project=project)
    if details is not None:
        row["v"] = DETAILS_VERSION
        row["details"] = details
    if not row["action"]:
        raise ValueError("a journal row must name an action")
    return row


def _append(project, entry, config=None):
    """The real append. Returns (row, path). Raises on anything that stopped
    it -- `append` is the fail-soft wrapper the writers call."""
    config = load_config(project) if config is None else config
    if not enabled(config):
        raise IOError("journal disabled (journal.enabled false)")
    row = _normalise(entry, project=project)
    # Every plugin writer appends through here, so an owner-evidence row is
    # held to its one writer here (`owner_evidence_refusal`).
    refused = owner_evidence_refusal(row["action"], row["actor"]["via"],
                                     row["actor"].get("kind"))
    if refused:
        raise ValueError(refused)
    # Every string, but not `target`: an outside-repo one is `verify()`'s
    # drift-map key and `file_hash()`'s argument, and `_normalised_target`
    # says why it stays.
    target = row["target"]
    row = scrubbed_values(project, row)
    row["target"] = target
    directory = journal_dir(project, config)
    os.makedirs(directory, exist_ok=True)
    # The token is resolved ONLY when there is no session id, so an ordinary
    # append neither reads nor creates state it will not use.
    path = file_for(directory, row["ts"], row["actor"],
                    fallback=None if has_session(row["actor"])
                    else writer_token(project, config),
                    worktree=worktree_key(project, config))

    # The state the write produced, so a later change with no row to explain it is
    # visible. Resolved against the project, since `target` is repo-relative.
    if row["target"]:
        tgt = row["target"]
        row["stateHash"] = file_hash(tgt if os.path.isabs(tgt)
                                     else os.path.join(project, tgt))
    else:
        row["stateHash"] = None

    lock = _acquire(path)
    try:
        rows, _torn = read_file(path)
        tail = [r for r in rows if not r.get("_unparseable")]
        row["prev"] = (tail[-1].get("hash") if tail
                       else genesis_prev(os.path.basename(path)))
        row["hash"] = row_hash(row)
        # LF on every platform: the trail is committed, so its bytes are the
        # same on every machine that writes it.
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(canonical(row) + "\n")
    finally:
        _release(lock)
    return row, path


def append(project, entry, config=None):
    """Append one row. Returns the absolute path of the file the row landed in
    (truthy) on success, False on failure, and NEVER raises -- see the module
    note: a write that succeeded must not be reported as failed because the
    record of it could not be written.

    The path, not True: the journal-writes hook records it in a
    per-session sidecar so guard-bash-writes can tell the plugin's own append
    from a shell write into the journal. Every caller that boolean-tests the
    result is unchanged -- a non-empty path is truthy."""
    return append_why(project, entry, config=config)[0]


def append_why(project, entry, config=None):
    """`append`, with the reason when it failed: `(path, None)` or
    `(False, reason)`. Never raises.

    A writer reports `journaled: false` either way; the reason is what lets it
    say WHICH failure - a disabled journal, a lock it could not take, a row
    refused - rather than one word for all of them. Redacted and bounded by
    `redacted_text`, because an exception from the filesystem quotes its path."""
    try:
        _row, path = _append(project, entry, config=config)
        return path, None
    except Exception as exc:
        return False, redacted_text(project, "%s: %s"
                                    % (type(exc).__name__, exc))


def append_from_cli(project, entry, config=None):
    """`append`, plus the claim a plugin script run from Bash owes
    `guard-bash-writes`. Same return contract as `append`: the path, or False.

    WHAT NOT CLAIMING COSTS is a notice about the plugin's own write. An append
    puts a journal file into `git status`, and `guard-bash-writes` reports an
    unclaimed journal file as a shell write into the append-only trail -- so
    running a state commit made the NEXT Bash command draw "that shell
    command wrote into the append-only audit journal", with `audit-journal.py
    verify` reporting the chain clean behind it. Nothing was broken and only a
    manual check could say so, which is the worst shape a warning takes.

    NOT A PATH EXEMPTION, and that is the design rather than an implementation
    detail: the guard subtracts the files a writer CLAIMED and never the journal
    directory, because a journal write nothing claims is the `sed`-shaped write
    the guard exists for. Exempting the path would delete the guard.

    THE CONFIG IS RESOLVED ONCE and handed to both halves. The claim's slot is
    `stateDir`-relative, so letting `append` load one config while the claim
    loaded another would file the claim where the guard is not looking -- silence
    dressed as evidence, and invisible from either side.

    Fail-soft on the claim by `append`'s own contract: a row that WAS written must
    not be reported as unwritten because the claim could not be left."""
    return append_from_cli_why(project, entry, config=config)[0]


def cli_journal_cfg(config, mpath, project):
    """The journal config a CLI row is written AND read with, `config` the
    project's own config as read (falsy when it has none) - one answer, so a
    reader looking for the rows a CLI wrote looks where they were written. A
    project with a config keeps its own; one without gets `manifestPath` pinned
    to where the named manifest `mpath` is, so the journal lands beside it."""
    return None if config else {"manifestPath": _output.posix_rel(mpath, project)}


def append_from_cli_why(project, entry, config=None):
    """`append_from_cli`, with `append_why`'s reason: `(path, None)` or
    `(False, reason)`. Never raises."""
    config = load_config(project) if config is None else config
    path, why = append_why(project, entry, config=config)
    if path:
        record_plugin_write(project, config, CLI_JOURNAL_WRITER, path)
    return path, why


def append_event(project, action, ids, details, config=None, author=None):
    """The one builder of a session, gate, CI, drive or trail-boundary event row: `(path, None)`
    or `(False, reason)`, and it never raises.

    `action` is one of EVENT_ACTIONS. `ids` names what the event is about
    (`phaseId`, `taskId`, `runId`) and wins over the same key in `details`;
    both pass `normalise_details`, so an unlisted key is dropped. The target is
    the task, else the phase.

    `author` is the row's `actor.author`, RESOLVED BY THE CALLER: the identity
    is `usage_ledger.resolve_author`'s under `usage.authorMode`, and that
    module sits layers above this one, so a caller that has it passes the
    answer down rather than this file learning a second way to ask git. None
    - every caller that passes nothing, and mode `none` - leaves it null, and
    `_normalise` keeps nothing but a string there."""
    if action not in EVENT_ACTIONS:
        return False, redacted_text(project, "not an event action: %r" % (action,))
    ids = {} if ids is None else ids
    details = {} if details is None else details
    if not (isinstance(ids, dict) and isinstance(details, dict)):
        return False, "an event's ids and details are each a dict"
    merged = dict(details)
    merged.update(ids)
    words = [action] + [str(ids[key]) for key in EVENT_ID_KEYS if ids.get(key)]
    return append_from_cli_why(project, {
        "action": action,
        "actor": {"author": author, "sessionId": env_session_id(),
                  "via": EVENT_VIA},
        "target": str(ids.get("taskId") or ids.get("phaseId") or ""),
        "summary": " ".join(words),
        "details": merged}, config=config)


# --- merging ------------------------------------------------------------------
# WHY RE-CHAINING IS NOT THE FORGERY THE CHAIN EXISTS TO CATCH, said here because
# it is the one question this section has to answer before any of it is allowed to
# run. Three things are true of it and none is true of a forgery:
#
#   1. NO ROW'S CONTENT CHANGES. `_rechain` carries every field of every row
#      through byte for byte and recomputes exactly two: `prev` and `hash`. Those
#      are LINKS -- they say where a row sits in a chain, not what happened -- and
#      `row_content()` is the unit that must survive, which is also the unit
#      `anchor_verdict()` checks across a commit. A forgery changes what a row
#      SAYS and recomputes the links to cover it; this changes only the links, and
#      the committed content of every row is still checkable afterwards.
#   2. NOTHING IS DROPPED AND NOTHING IS REORDERED. The output is the UNION of the
#      two inputs, each side's own recorded order preserved (`_merge_tails` is a
#      merge, never a sort), and where timestamp order cannot decide between two
#      rows the operation REFUSES instead of picking one.
#   3. BOTH INPUTS ARE IN GIT. A journal divergence is a merge conflict, so the
#      two sides are two commits that a reviewer can read, and the merge commit
#      holds both parents. The operation is auditable in the one place a rewrite
#      of history would have to be audited anyway.
#
# WHAT MADE IT NECESSARY. One writer on two branches is ordinary while a
# phase is paused, and the per-writer file split does not separate them: same
# name, same month, a shared prefix and a different tail on each side. Nothing can
# resolve that by editing, because each divergent row's hash covers a `prev` only
# its own side has -- so the alternative to a merge verb is what actually happened,
# which is a resolution that keeps one tail and loses the other in a second parent
# nobody reads again.
MERGE_ACTION = "journal.merge"
MERGE_VIA = "merge"
# The row recording a merge of an EVIDENCE ledger file, which lives in the
# journal because the ledger takes no row that is not a run. Spelled here rather
# than in `_evidence_io`, which re-exports it, because `verify` below reads it:
# at one second, this row's `stateHash` covers bytes that already include every
# run recorded against the file, so it is the anchor that supersedes theirs.
EVIDENCE_MERGE_ACTION = "evidence.merge"
# What git writes into a working copy it could not merge, in every conflict style
# it offers: the opening run, the base run the diff3 styles add, the separator and
# the closing run. `conflicted_text` reads them, and reads them as PREFIXES because
# git puts the branch name after the opening and closing ones.
CONFLICT_MARKS = ("<<<<<<<", "|||||||", "=======", ">>>>>>>")


def row_content(row):
    """The row's CONTENT: every field except the two link fields.

    THE UNIT NOTHING MAY CHANGE. `prev` and `hash` place a row in a chain;
    everything else is what the row says happened. A merge recomputes the first
    two and never the rest, and `anchor_verdict()` asks its question in exactly
    this unit -- one definition, so the writer and the verifier cannot disagree
    about what "the same row" means."""
    return canonical({k: v for k, v in row.items()
                      if k not in ("prev", "hash")})


def _merge_input_faults(rows, torn, side, name):
    """Every reason `side` cannot be an input to a merge, as refusal text.

    REFUSING AN ALREADY-BROKEN INPUT IS THE POINT, not defensiveness. Re-chaining
    recomputes `hash` over whatever content it is handed, so a row that does not
    hash to its own contents on the way IN comes out hashing perfectly -- the
    merge would have laundered an edited row into a chain that verifies, which is
    the one thing this trail must never do on purpose. Say the input was already
    broken and stop.

    A TORN TAIL IS REFUSED HERE AND ONLY WARNED ABOUT BY `verify`, and the two are
    not in conflict: a partial line is not a row, so `verify` can honestly say the
    rows before it are intact, while a merge that read past it would drop those
    bytes with nothing in the output to say they were ever there."""
    out = []
    if torn:
        out.append("%s ends with a partial line -- a writer was interrupted "
                   "there. Those bytes are not a row, so a merge would drop "
                   "them and say nothing; truncate the partial line on purpose "
                   "first if that is what you mean." % (side,))
    if not rows:
        out.append("%s holds no rows at all, so there is nothing to merge with "
                   "-- a side with no rows is not a divergence" % (side,))
        return out
    for i, row in enumerate(rows):
        if row.get("_unparseable"):
            out.append("%s line %d is not valid JSON -- the input was already "
                       "broken and a merge will not launder it"
                       % (side, row.get("_line") or (i + 1)))
            continue
        stored = row.get("hash")
        if not isinstance(stored, str) or stored != row_hash(row):
            out.append("%s row %d (%s) does not hash to its own contents -- it "
                       "was edited after it was written, so the input was "
                       "already broken. Re-chaining would recompute that hash "
                       "and hide it; nothing here will do that."
                       % (side, i + 1, row.get("action") or "?"))
    if out:
        return out
    first = str(rows[0].get("prev") or "")
    if first != genesis_prev(name):
        out.append("%s does not begin at the genesis of %r -- its first row's "
                   "`prev` is %r, and a chain seeded from that name would start "
                   "%r. Either this is a fragment rather than a whole file, or "
                   "it belongs under another name."
                   % (side, name, first, genesis_prev(name)))
    return out


def _common_prefix(ours, theirs):
    """How many leading rows the two sides SHARE, compared by hash.

    The hash is the right identity for this: it covers the row's content AND its
    `prev`, so two rows with equal hashes have equal content and equal history
    behind them. Comparing content alone would call two rows shared that sit on
    different pasts."""
    shared = 0
    for mine, yours in zip(ours, theirs):
        if mine.get("hash") != yours.get("hash"):
            break
        shared += 1
    return shared


def row_target(row):
    """What a journal row touched: its `target`, or "" when it names none.

    The question a same-second tie is ordered by. "" is NOT a target, so a row
    that names none can never be proven disjoint from another and its tie is
    refused as before.
    """
    return str(row.get("target") or "") if isinstance(row, dict) else ""


def _targets(target_of, row):
    """`target_of(row)` as a set: one target (a string) or several (a tuple, a
    row a reader could file under more than one subject), empties dropped."""
    got = target_of(row)
    got = [got] if isinstance(got, str) else list(got or ())
    return set(str(t) for t in got if t)


def _disjoint(mine, yours, target_of):
    """True when every row of both groups names a target and no target is in both.

    A row with no target is unknown, and unknown is never disjoint: the order
    this licenses is only safe for rows that provably touch different things.
    """
    left = [_targets(target_of, r) for r in mine]
    right = [_targets(target_of, r) for r in yours]
    if not all(left) or not all(right):
        return False
    return not (set().union(*left) & set().union(*right))


def _tie_faults(ours_tail, theirs_tail, target_of=None):
    """(refusals, identical, ordered) for rows the two tails place at the SAME
    timestamp.

    WHY A TIE IS A REFUSAL AND NOT A COIN TOSS. Timestamp order is the only order
    a merge has -- the chain order of each tail is real but the two tails have no
    order BETWEEN them -- so two rows the timestamps cannot separate have no
    recorded order at all, anywhere. Picking one is inventing a history, and the
    invention is invisible afterwards because the output verifies either way.

    A TIE WITH IDENTICAL CONTENT IS NOT REFUSED and is not deduplicated either.
    Both copies are kept, because dropping one is a guess that two rows saying the
    same thing at the same second were one event, and the union of two files is
    the one answer that guesses nothing. The count is returned so the caller can
    say it out loud rather than leave it to be discovered.

    A TIE WHOSE ROWS TOUCH DISJOINT TARGETS IS ORDERED, NOT REFUSED. Two rows
    about different things written in the same second by two writers have no
    recorded order, and none is needed: neither can change what the other
    records, so either order is a true reading and the only harm is choosing
    one invisibly. The order is therefore DETERMINISTIC - the side whose rows'
    sorted contents compare lower goes first, a rule that does not depend on
    which side is called ours - and it is RETURNED in `ordered`, each entry
    `{"ts", "first", "firstRows", "thenRows", "identical"}`, for the marker to
    say. So both branches resolving the conflict get the same ORDER OF ROWS; a
    ledger file, which takes no marker row, comes out byte for byte the same,
    while a journal file's marker differs between the two resolutions in its
    time, its actor and which input it calls which. `target_of` names what a
    row touched - a string, or several (`row_target` for the journal); a row it
    answers nothing for is never disjoint from anything.

    AN IDENTICAL TIE IS ORDERED THE SAME WAY, for the same property: its rows
    say the same things but each side may hold them in a different chain order,
    so the side whose sequence compares lower goes first. It is an `ordered`
    entry with `identical` set, and the marker's sentence leaves it out, since
    either order reads the same.

    CROSS-SIDE ONLY. Two rows within one tail sharing a timestamp are already in a
    recorded order that the chain fixes, and this must not disturb it.

    A TIE IS ONE MOMENT (`row_moment`), not one spelling: `12:00+02:00` and
    `10:00Z` are the same instant, so they tie. Each entry's `ts` is the stamp
    as the first of `ours`' rows at that moment spells it. The caller has
    already refused a row naming no moment."""
    target_of = target_of or row_target
    ours_at, theirs_at, spelled = {}, {}, {}
    for row in ours_tail:
        ours_at.setdefault(row_moment(row), []).append(row)
        spelled.setdefault(row_moment(row), str(row.get("ts") or ""))
    for row in theirs_tail:
        theirs_at.setdefault(row_moment(row), []).append(row)
    refusals, identical, ordered = [], 0, []
    for moment in sorted(m for m in set(ours_at) & set(theirs_at)
                         if m is not None):
        stamp = spelled[moment]
        mine = sorted(row_content(r) for r in ours_at[moment])
        yours = sorted(row_content(r) for r in theirs_at[moment])
        if mine == yours:
            # Both sides' rows, because both are KEPT: a count of one side would
            # under-report what the note is about by half.
            identical += len(mine) + len(yours)
            seq_mine = [row_content(r) for r in ours_at[moment]]
            seq_yours = [row_content(r) for r in theirs_at[moment]]
            ordered.append({"ts": stamp, "identical": True,
                            "first": ("ours" if seq_mine <= seq_yours
                                      else "theirs"),
                            "firstRows": [], "thenRows": []})
            continue
        if _disjoint(ours_at[moment], theirs_at[moment], target_of):
            first = "ours" if mine < yours else "theirs"
            lead, follow = (mine, yours) if first == "ours" else (yours, mine)
            ordered.append({"ts": stamp, "first": first, "identical": False,
                            "firstRows": [_summarise_row(c, target_of)
                                          for c in lead],
                            "thenRows": [_summarise_row(c, target_of)
                                         for c in follow]})
            continue
        refusals.append(
            "both copies carry a row at %s and they do not say the same thing, "
            "so nothing records which came first: one side has %s, the other "
            "has %s. Timestamp order is the only order a merge has, and it "
            "cannot separate these -- resolve it by hand rather than letting "
            "this pick one."
            % (stamp or "(no timestamp)",
               _output.some_of([_summarise_row(c, target_of) for c in mine]),
               _output.some_of([_summarise_row(c, target_of) for c in yours])))
    return refusals, identical, ordered


def _summarise_row(content, target_of=None):
    """`action(target)` for one canonical row content -- what a refusal names it by.

    Deliberately NOT the whole row: a refusal is read in a terminal, and the two
    fields that tell a reader which write they are looking at are the action and
    what it touched. A row with no `action` - an evidence row - is named by its
    `runId`, and what it touched is `target_of`'s answer."""
    try:
        obj = json.loads(content)
    except Exception:
        return "(unreadable row)"
    what = obj.get("action") or obj.get("runId") or "?"
    return "%s(%s)" % (what, ", ".join(sorted(_targets(target_of or row_target,
                                                      obj))))


def _merge_tails(ours, theirs, theirs_first=()):
    """The two tails interleaved by timestamp, each side's OWN order preserved.

    A MERGE AND NEVER A SORT, and the difference is the whole guarantee. A sort
    keyed on `ts` would reorder a side against itself the moment its own rows are
    not in timestamp order -- which a caller-supplied `ts` allows and the archive
    cases in this suite's neighbour actually do -- and reordering a recorded chain
    is the failure this verb exists to avoid. Two pointers can only ever advance,
    so each side comes out in exactly the order it went in.

    A tie takes from `ours` first unless its MOMENT is in `theirs_first`.
    That is safe rather than arbitrary: a tie whose contents differ on a shared
    target was already refused by `_tie_faults`, a tie that says the same thing
    reads the same in either order, and a tie over disjoint targets was given
    its order there, by a rule that does not depend on which side is which.

    Timestamps are compared as the MOMENTS they name (`_moment_key`), never as
    text; the caller has already refused a row naming none."""
    out, i, j = [], 0, 0
    while i < len(ours) and j < len(theirs):
        mine, yours = _moment_key(ours[i]), _moment_key(theirs[j])
        if yours < mine or (yours == mine and yours[1] in theirs_first):
            out.append(theirs[j])
            j += 1
        else:
            out.append(ours[i])
            i += 1
    out.extend(ours[i:])
    out.extend(theirs[j:])
    return out


def _rechain(rows, name):
    """(rows, relinked): `rows` with `prev` and `hash` recomputed from `name`'s
    genesis forward, and how many rows that actually moved.

    `relinked` is MEASURED rather than assumed to be "everything after the
    divergence": the first row of a tail sits on the same `prev` it always had, so
    its hash is unchanged, and a caller that reported the whole tail as re-linked
    would be overstating what it did."""
    out, prev, relinked = [], genesis_prev(name), 0
    for row in rows:
        fresh = {k: v for k, v in row.items() if k not in ("prev", "hash")}
        fresh["prev"] = prev
        fresh["hash"] = row_hash(fresh)
        if fresh["hash"] != row.get("hash"):
            relinked += 1
        prev = fresh["hash"]
        out.append(fresh)
    return out, relinked


def order_sentence(ordered):
    """What a merge says about the same-second ties it ORDERED, or "".

    The count first and then, per timestamp, which rows it put first, so the
    order a merge chose is written down rather than left for a reader to
    re-derive - and a summary cut to its bound still says how many it chose."""
    chosen = [o for o in ordered or () if not o.get("identical")]
    if not chosen:
        return ""
    return (" %d same-second tie(s) over disjoint targets ordered by content, "
            "not refused: %s." % (len(chosen), "; ".join(
                "at %s, %s before %s" % (o["ts"], ", ".join(o["firstRows"]),
                                         ", ".join(o["thenRows"]))
                for o in chosen)))


def merge_summary(rows, name, counts, ordered=()):
    """The sentence a merge is recorded under - in its marker row for the
    journal, and in the journal row naming an evidence file it merged."""
    return ("re-chained %d row(s) of %s after a divergence: %d shared, %d from "
            "one copy, %d from the other. Row contents unchanged; only "
            "`prev`/`hash` recomputed. Inputs %s / %s.%s"
            % (len(rows), name, counts["shared"], counts["oursOnly"],
               counts["theirsOnly"], counts["oursDigest"],
               counts["theirsDigest"], order_sentence(ordered)))


def _merge_marker(rows, name, actor, counts, ordered=()):
    """The row a merge leaves IN the file it merged, or None when there is nothing
    to record.

    THE FILE SAYS WHAT WAS DONE TO IT. Re-chaining is defensible only because it
    is auditable, and "read the merge commit" is a weaker answer than a row in the
    trail itself. Built through `_normalise` rather than by hand so the row shape
    has one home -- this is a journal row like any other, and a merge writing its
    own private shape would be the second opinion this module is arranged against.

    Its timestamp is the LATEST of now and the newest row's, BY MOMENT
    (`row_moment`), so the marker can never land before the rows it describes on
    a machine whose clock disagrees with the one that wrote them. A row's stamp
    is kept as it is spelled when it wins."""
    if not rows:
        return None
    now = time.time()
    dated = [r for r in rows if row_moment(r) is not None]
    newest = max(dated, key=row_moment) if dated else None
    stamp = (str(newest.get("ts")) if newest is not None
             and row_moment(newest) > now
             else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)))
    marker = _normalise({
        "action": MERGE_ACTION, "target": "",
        "ts": stamp,
        "summary": merge_summary(rows, name, counts, ordered),
        "actor": actor if isinstance(actor, dict) else {"via": MERGE_VIA}})
    marker["stateHash"] = None
    return marker


def merge_rows(ours, theirs, name, actor=None, torn=(), target_of=None,
               marker=True):
    """The UNION of two divergent copies of ONE hash-chained file, re-chained.

    ONE IMPLEMENTATION FOR BOTH CHAINED RECORDS. The evidence ledger is chained
    with this module's `row_hash` and `genesis_prev`, so a ledger file that
    diverged is merged here too: `_evidence_io.merge_rows` passes its own
    `target_of` (what a recorded run measured) and `marker=False`, because no
    row may be added to the ledger that is not a recorded run - the reason is
    written beside that function.

    `ours` and `theirs` are row lists as `read_file`/`rows_from_text` return them;
    `name` is the basename the chain is seeded from (`genesis_prev`), which is why
    the output has to be written back under that name and nowhere else. `torn`
    names the sides whose last line was partial. Returns

        {"ok", "refusals", "notes", "rows", "shared", "oursOnly", "theirsOnly",
         "relinked", "divergent", "identical", "ordered", "summary", "name",
         "relinkedAfter", "relinkedThrough"}

    `ordered` lists the same-second ties that were given an order - over
    disjoint targets, or identical (`identical` set) - and which side went
    first at each (`_tie_faults`); `summary` is the sentence the merge is
    recorded under, "" when nothing was re-chained.

    `relinkedAfter`/`relinkedThrough` bound the RE-CHAINED STRETCH: the hash of
    the last row both copies held, and the hash of the last row this merge
    re-chained (a marker row chained on after it is not part of it). Both are
    None when nothing was re-chained. Inside that stretch `prev` records the
    timestamp order the merge chose between two branches, not the order one
    writer appended in, and a reader that takes a chain for a writer's order
    (`_evidence_io.chain_ordered`) needs to know where it is.

    and `rows` is EMPTY whenever `ok` is false -- a refusal never also hands back
    a half-built answer for a caller to use by accident.

    EVERY PRECONDITION IS CHECKED BEFORE THE FIRST ROW IS RE-CHAINED, which is not
    a style choice here: the refusals are the whole value of the verb, and a
    validation interleaved with the work is a validation that can be reached with
    half the output already built.

    THE THREE REFUSALS IT EXISTS FOR, each with its own case next door:
      * a row that does not hash to its own contents (`_merge_input_faults`) --
        the input was already broken and re-chaining would hide it;
      * two rows at one timestamp saying different things about one target, or
        about a target either does not name (`_tie_faults`) -- nothing records
        which came first, and here the order would matter;
      * no shared prefix at all -- two files that never had a common past are not
        a divergence, and unioning them would invent a history for both.

    NO DIVERGENCE IS A LEGITIMATE ANSWER, not an error: when one side's rows are a
    prefix of the other's, the longer side already contains every row of the
    shorter one, `relinked` is 0 and no marker row is added. There is nothing to
    re-chain and nothing to record about having done so."""
    refusals = list(_merge_input_faults(ours, "ours" in torn, "ours", name))
    refusals.extend(_merge_input_faults(theirs, "theirs" in torn, "theirs", name))
    out = {"ok": False, "refusals": refusals, "notes": [], "rows": [],
           "shared": 0, "oursOnly": 0, "theirsOnly": 0, "relinked": 0,
           "divergent": False, "identical": 0, "ordered": [], "summary": "",
           "name": name, "relinkedAfter": None, "relinkedThrough": None}
    if refusals:
        return out
    shared = _common_prefix(ours, theirs)
    out["shared"] = shared
    if not shared:
        out["refusals"].append(
            "the two copies share no leading row at all, so this is not one "
            "file that diverged -- it is two unrelated chains. Their first rows "
            "are %s and %s. A union of those would invent a common past for "
            "both." % (_summarise_row(row_content(ours[0]), target_of),
                       _summarise_row(row_content(theirs[0]), target_of)))
        return out
    ours_tail, theirs_tail = ours[shared:], theirs[shared:]
    out["oursOnly"], out["theirsOnly"] = len(ours_tail), len(theirs_tail)
    undated = [r for r in ours_tail + theirs_tail if row_moment(r) is None]
    if undated:
        out["refusals"].append(
            "%d divergent row(s) carry no timestamp naming a moment, and "
            "timestamp order is the "
            "only order a merge has between the two copies -- there is nowhere "
            "to put them: %s"
            % (len(undated),
               _output.some_of([_summarise_row(row_content(r), target_of)
                                for r in undated])))
        return out
    ties, identical, ordered = _tie_faults(ours_tail, theirs_tail, target_of)
    out["identical"] = identical
    out["ordered"] = ordered
    if ties:
        out["refusals"].extend(ties)
        return out
    if not ours_tail or not theirs_tail:
        # One side is a prefix of the other: the longer copy already holds every
        # row of the shorter one, so the union IS that copy and no link moves.
        out["ok"] = True
        out["rows"] = list(ours if len(ours) >= len(theirs) else theirs)
        out["notes"].append(
            "no divergence: the %s copy already contains every row of the "
            "other, so nothing was re-chained and no `%s` row was added"
            % ("ours" if not theirs_tail else "theirs", MERGE_ACTION))
        return out
    out["divergent"] = True
    first = set(row_moment(o) for o in ordered if o["first"] == "theirs")
    union = list(ours[:shared]) + _merge_tails(ours_tail, theirs_tail, first)
    chained, relinked = _rechain(union, name)
    out["relinkedAfter"] = chained[shared - 1]["hash"]
    out["relinkedThrough"] = chained[-1]["hash"]
    counts = {"shared": shared, "oursOnly": out["oursOnly"],
              "theirsOnly": out["theirsOnly"],
              "oursDigest": rows_digest(ours), "theirsDigest": rows_digest(theirs)}
    out["summary"] = merge_summary(chained, name, counts, ordered)
    # The marker is chained ON rather than re-chained WITH, so `relinked` stays a
    # count of rows whose link actually moved. A new row has no old hash to
    # differ from, and including it would have reported one more re-linked row
    # than the merge touched.
    marker = (_merge_marker(chained, name, actor, counts, ordered) if marker
              else None)
    if marker is not None:
        marker["prev"] = chained[-1]["hash"]
        marker["hash"] = row_hash(marker)
        chained = chained + [marker]
    out["ok"] = True
    out["rows"] = chained
    out["relinked"] = relinked
    if identical:
        out["notes"].append(
            "%d row(s) sit at a timestamp both copies used and say the same "
            "thing; BOTH copies are kept, because dropping one is a guess that "
            "two identical rows were one event" % (identical,))
    sentence = order_sentence(ordered).strip()
    if sentence:
        out["notes"].append(sentence)
    return out


def rows_digest(rows):
    """A short digest over the CONTENT of a row list -- what a merge names its
    inputs by.

    Over content and not over the file's bytes: the two inputs of a merge differ
    in their links by definition, so a byte digest would only ever say they are
    different, while this says which rows each side held."""
    body = hashlib.sha256()
    for row in rows:
        body.update(row_content(row).encode("utf-8"))
    return body.hexdigest()[:12]


def merge_text(rows):
    """The bytes a merged journal file is written from -- one canonical row per
    line, exactly as `_append` writes one."""
    return "".join(canonical(row) + "\n" for row in rows)


def _read_target(path):
    """(text, unreadable): what `path` holds RIGHT NOW, before it is replaced.

    THE MISSING FILE AND THE UNREADABLE ONE ARE NOT THE SAME ANSWER, and
    collapsing them is how a guard goes quiet. A target that is not there yet
    holds no row, so there is nothing a merge could take from it and `""` is the
    truth rather than a fallback. A target that IS there and cannot be read is a
    question that could not be asked -- and the caller is about to overwrite
    that file, so `unreadable` carries the reason and the grader can refuse
    instead of being handed the reassuring empty answer.

    Deliberately not `read_file()`: that returns rows and swallows both cases
    into `([], False)`, which is right for a reader sweeping a directory and
    wrong for the one place that is about to replace the file.

    IT LIVES HERE RATHER THAN IN THE COMMAND BECAUSE OF WHERE IT IS CALLED FROM.
    This read is the one `write_merged` makes with the lock already
    held; a copy of it in the command would be a read taken before the lock
    exists, which is the whole defect."""
    if not os.path.exists(path):
        return "", None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read(), None
    except Exception as exc:
        return "", str(exc)


def write_merged(path, text, grade=None, dry_run=False):
    """Write a merged journal file, under the SAME lock an append takes -- and
    GRADE it, against the bytes read inside that same hold.

    THE LOCK IS NOT OPTIONAL HERE, and it is the reason this write lives beside
    `_append` rather than in the command. An append reads the file's tail to
    learn its `prev`; a merge REPLACES that tail. Without the lock an append
    that had already read the old tail would land a row chained to a row this
    write just replaced -- a break that reads exactly like a deleted row, which
    is the false tamper verdict the lock exists to prevent.

    THAT ARGUMENT ONLY EVER COVERED HALF OF WHAT THE LOCK IS FOR. The
    other half is the row itself. The command used to read the target, grade the
    result against it and only then call this -- so the read happened before any
    lock existed, and a row appended between the grading and `os.replace` was
    graded by nobody and deleted, at exit 0, with `verify` reporting the
    survivors chain cleanly. That is the same signature as an earlier defect
    here, moved from "the target was never read" to "the target was read too
    early", and the repair is that the
    read, the grading and the replace are ONE hold: `grade(text, unreadable)`
    is called with what this function read under the lock and returns the
    reasons the write must not happen. WHAT those reasons are belongs to the
    caller (`audit-journal.py` asks whether a row would be lost, whether the
    target is torn and whether it already holds a resolution); WHEN they are
    asked belongs here, because only here is the answer still true when the
    replace runs.

    `grade=None` writes UNGRADED, and the only caller that may pass None is one
    that is not replacing a live trail: `cmd_merge` always passes a grader.
    `dry_run` takes the lock and grades and does not write, so a preview is
    graded against a file nothing was appending to either.

    Returns {"written", "refusals", "path"} -- `written` is the fact, and
    `refusals` is why it may be false with no exception raised. It still RAISES
    on anything that stopped an attempted write: unlike `append`, this is not a
    record of a write that already succeeded -- it IS the write, and a caller
    told it was fine would go on to commit a conflicted file. A refusal is not
    that: nothing was attempted, and the reason is text a person has to read.

    IT REPLACES THE FILE AN APPEND WRITES THROUGH, NOT THE NAME IT WAS HANDED.
    `open(name, "a")` follows a symbolic link, so where a journal file is reached
    through one the trail grows in the file at the far end of it -- and a rename
    onto the link does not follow it. Replacing the link therefore left the file
    every row had been appended to sitting where no reader of the trail resolves
    to any more, with the merge's own result under a new name beside it: the
    chain split in two, nothing said so, and `verify` read only the half it could
    still reach. The resolved path is also the one the caller was cleared to
    write -- `in_journal` asks its question of `os.path.realpath` -- so following
    the link here widens nothing. The LOCK stays on the name, because the name is
    what an append locks, and a hold on a different path would serialise the two
    writers against nothing.

    Through a temporary file in the same directory, so an interrupted merge
    leaves either the old file or the new one and never half of each.

    THE TEMPORARY'S NAME IS THIS CALL'S OWN, from `mkstemp` in the resolved
    destination's directory. The lock is on the name handed in, so a write
    through a link and one through its target hold two different locks and can
    run at once; a temporary named after the destination alone was the one file
    both opened, and the second truncated the first's bytes and moved them away
    under it. Its suffix is not `.jsonl`, so `journal_files` never reads one.
    `_manifest_io.atomic_write_text` is the same pattern, but it is a layer-mate
    of this module and cannot be imported from here. The destination's mode is
    carried over, because `mkstemp` creates owner-only and the replace would
    otherwise narrow a trail file every append had left readable."""
    lock = _acquire(path)
    dest = os.path.realpath(path)
    try:
        refusals = []
        if grade is not None:
            current, unreadable = _read_target(path)
            refusals = list(grade(current, unreadable))
        if refusals or dry_run:
            return {"written": False, "refusals": refusals, "path": path}
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest),
                                   prefix=os.path.basename(dest) + ".",
                                   suffix=".merged")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            if os.path.isfile(dest):
                os.chmod(tmp, stat.S_IMODE(os.stat(dest).st_mode))
            _output.while_shared(lambda: os.replace(tmp, dest))
        except Exception:
            # The half-written temporary goes, and the exception does not:
            # `journal_files` matches `.jsonl` so it would never be READ, but it
            # would sit in `git status` as an untracked file in the trail's own
            # directory, which is exactly the shape `guard-bash-writes` reports.
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    finally:
        _release(lock)
    return {"written": True, "refusals": [], "path": path}


# --- verifying ----------------------------------------------------------------
def _git_status_sets(directory):
    """One `git status --porcelain -z -uall` for a whole journal directory:
    (dirty, untracked) sets of JOURNAL-RELATIVE PATHS ("/" separators:
    "<name>" for a live file, "archive/<name>" for an archived one), or None
    when the question cannot be asked at all (no git binary, not a
    repository, git errored).

    This is the batching seam shared with the doctor's journal-hygiene
    check: verify() used to pay `git ls-files` + `git show` per journal file,
    every file, every call -- O(files) subprocesses over a directory that is
    almost entirely tracked-and-clean. A file porcelain does not mention is
    byte-identical to HEAD, so the committed copy is a prefix of the working
    copy TRIVIALLY and the single-file primitive has nothing left to prove.
    `git show` is then paid only for tracked-but-dirty files -- the 0-2 active
    writers of the moment -- O(1 + dirty).

    Paths, not basenames: with archive/ the same basename can sit
    live AND archived, and under basename keys the tracked archive twin
    answered for the untracked live file -- the doctor's never-committed
    check counted both and could name the wrong one as oldest. Porcelain
    prints repo-root-relative paths, so one extra `rev-parse --show-prefix`
    (still O(1) per call) maps them onto the directory; an entry outside the
    directory is dropped -- it can never name a journal file. Rename/copy
    entries contribute both sides: a stale side costs one redundant
    single-file check and can never hide one. `-uall` so an untracked
    directory is expanded into its files rather than collapsed to one `dir/`
    line (the doctor's check needs the files). Fail-open: None means "ask
    per file", exactly the pre-batch behaviour."""
    try:
        import shutil
        import subprocess
        if not shutil.which("git"):
            return None
        pfx = subprocess.run(
            ["git", "-C", directory, "rev-parse", "--show-prefix"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
        if pfx.returncode != 0:
            return None
        prefix = (pfx.stdout or b"").decode("utf-8", "replace").strip()
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        out = subprocess.run(
            ["git", "-C", directory, "status", "--porcelain", "-z", "-uall",
             "--", "."],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
        if out.returncode != 0:
            return None

        def rel(p):
            p = p.rstrip("/")
            if not prefix:
                return p
            return p[len(prefix):] if p.startswith(prefix) else None

        dirty, untracked = set(), set()
        tokens = (out.stdout or b"").decode("utf-8", "replace").split("\0")
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            i += 1
            if len(tok) < 4 or tok[2] != " ":
                continue
            xy, p = tok[:2], rel(tok[3:])
            if xy == "??":
                if p is not None:
                    untracked.add(p)
            else:
                if p is not None:
                    dirty.add(p)
                if xy[0] in ("R", "C") and i < len(tokens):
                    q = rel(tokens[i])
                    if q is not None:
                        dirty.add(q)
                    i += 1
        return dirty, untracked
    except Exception:
        return None


def deleted_from_worktree(tokens, exists):
    """Which repo-relative paths a `git status --porcelain -z` listing says git
    TRACKS and the working tree no longer holds. The pure half of
    `tracked_but_gone`, split out so the classification is testable with no
    repository -- `tokens` is the NUL-split listing, `exists(path)` answers
    whether that repo-relative path is on disk.

    WHY THE DISK CHECK IS NOT REDUNDANT WITH THE `D`. `git rm --cached` stages a
    deletion of a file that is still sitting there, and porcelain prints BOTH
    `D  <path>` and `?? <path>` for it -- measured, not assumed. Reading the `D`
    alone would report a file the reader can see as gone, which is the accusation
    that gets a check switched off. The pair is the question: git tracks it AND
    the working tree does not have it.

    A RENAME'S ORIGIN IS NOT A DELETION, and it is the case this had to get right
    before it could ship here at all: `archive` git-mv's a whole month file into
    `archive/`, and between the mv and its commit porcelain prints
    `R  archive/<name>` with `<name>` as the following token. That origin path is
    absent from disk and is absent for a reason git itself supplies, so the token
    is consumed and never graded. The destination is graded like any other entry,
    which is what still catches `git mv a b` followed by `rm b` (`RD`).

    THE TWO TESTS ARE INDEPENDENT, and each keeps out something the other lets
    through. The status test reads a two-letter verdict git computed: an entry
    whose X or Y is `D` is a path git says the worktree has lost, while `??`,
    ` M` and `UU` carry no `D` and are not that claim however absent the path has
    since become -- git scanned the directory, this stats it a moment later, and a
    file that vanished in between is not a file git reported as deleted. The disk
    test is the other half, for a `D` on a path that is right there. Only the pair
    is the question, and a path's spelling is no part of either."""
    gone, i = [], 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if len(tok) < 4 or tok[2] != " ":
            continue
        xy, path = tok[:2], tok[3:]
        if xy[0] in ("R", "C") and i < len(tokens):
            i += 1                  # the origin side: it MOVED, not vanished
        if "D" not in xy:
            continue                # `??` and every present-file status land here
        if not exists(path):
            gone.append(path)
    return sorted(set(gone))


def tracked_but_gone(project, directory):
    """Every file git tracks under `directory` that is not in the working tree --
    sorted repo-relative paths, `[]` when there are none, and `None` when the
    question COULD NOT BE ASKED.

    `None` is this module's existing word for that (`_git_status_sets` answers the
    same way) and it is kept rather than folded into `[]`, because a machine with
    no git and a directory with nothing missing are two different states and only
    one of them is reassuring. Every caller here fails open on it: no git binary,
    no repository, a journal configured outside the repository, git erroring --
    none of those is evidence of a deletion, and a project that has never been a
    git repository must stay silent.

    WHAT THIS CLOSES. The chain is a rule about rows WITHIN a file and the git
    anchor is a rule about one file's committed past; both walk the files that are
    on disk, so a whole file that is gone was in neither question -- it was simply
    not in the list, and the chain over what remained verified clean. Comparing
    the tracked set against the working tree is the only place that absence can be
    seen from.

    GIT'S STATUS, NOT GIT'S INDEX, and the difference is a false accusation. A
    sparse checkout tracks paths it deliberately does not materialise: `git
    ls-files` lists them and the worktree does not have them, so an index listing
    reports a correctly-configured checkout as a deleted trail -- measured on a
    cone-mode checkout, where `status` printed nothing and `ls-files` printed
    every path. `status` already knows about skip-worktree and answers the
    question that was actually asked.

    A SHALLOW CLONE ANSWERS THIS EXACTLY AS A FULL ONE DOES, which is why nothing
    here degrades the way `_commit_trail.dangling` has to. That check asks whether
    an OBJECT named by an old SHA is still in the store, and `--depth` cuts the
    store, so a negative answer stops being an answer. This one asks what the
    INDEX holds, and the index is the checked-out tree whatever the history behind
    it was truncated to -- driven on a `--depth 1` clone whose journal was
    committed past the cut, where deleting the file produced the same ` D` line
    and the same finding as in the full repository. A file tracked only in a
    commit the clone does not have is not in
    the index either, so it is never named: this check accuses nothing it cannot
    see in the working copy's own index.
    """
    try:
        import shutil
        import subprocess
        if not shutil.which("git"):
            return None
        top = subprocess.run(
            ["git", "-C", project, "rev-parse", "--show-toplevel"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
        if top.returncode != 0:
            return None
        root = (top.stdout or b"").decode("utf-8", "replace").strip()
        if not root:
            return None
        # Asked from the repository ROOT with the directory as a pathspec, not
        # from the directory itself: the directory is exactly the thing that may
        # be gone, and `git -C <a path that is not there>` cannot be asked at all.
        # Porcelain prints repo-relative paths, so `root` is what turns one back
        # into a path to look for.
        out = subprocess.run(
            ["git", "-C", root, "status", "--porcelain", "-z", "-uall",
             "--", os.path.abspath(directory)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
        if out.returncode != 0:
            return None
        tokens = (out.stdout or b"").decode("utf-8", "replace").split("\0")
        return deleted_from_worktree(
            tokens, lambda p: os.path.exists(os.path.join(root, p)))
    except Exception:
        return None


def gone_finding(where):
    """The FINDING sentence for one tracked file the working tree no longer has.

    A FUNCTION RATHER THAN A FORMAT STRING AT THE RETURN, for the reason
    `_anchor_warning` is one: the text is only ever produced with a real
    repository behind it, so a case that wanted to read the sentence would have
    to build one, and the highest-stakes prose in the module would be the prose
    nothing could reach.

    ONE SENTENCE FOR BOTH RECORDS. The trail and the evidence ledger are both
    committed beside the manifest, both append-only, and a file removed from
    either is the same removal; a second wording would be a second account of
    what happened, free to drift the first time either was edited. Which record
    it was is already on the line the caller prints around it.

    IT NAMES THE FILE AND WHAT WOULD ANSWER FOR IT, because the deletion itself
    says nothing about intent: git holds the file's content and the commit that
    removed it, and both are one command away."""
    return ("%s is tracked by git and is NOT in the working tree -- the whole "
            "file is gone, and a chain over the files that are still here "
            "cannot see past its own absence. Restore it (git checkout -- %s) "
            "or find what removed it (git log --diff-filter=D -- %s)"
            % (where, where, where))


def gone_findings(project, directory):
    """The findings for every file git tracks under `directory` that the working
    tree no longer holds. `[]` when there are none AND when git could not be
    asked -- `tracked_but_gone` keeps those two apart, and this is the caller
    that deliberately does not: a finding is what a reader acts on, and there is
    nothing to act on either way."""
    return [gone_finding(where)
            for where in (tracked_but_gone(project, directory) or [])]


def conflicted_text(text):
    """True when `text` is what git leaves in a working copy mid-conflict.

    THE EVIDENCE IS THE FILE'S OWN BYTES, AND THAT IS THE POINT OF ASKING IT
    HERE. A merge grades the file it is about to replace, and which question it
    may ask of that file depends on what the file IS: a conflicted working copy
    is the sides concatenated with markers between them, an order no chain ever
    had, so an order-aware grade refuses every genuine resolution of one. Where
    the SIDES came from is a different fact entirely -- a caller may hand over
    extracts while the conflict is still open, which is the way out this command
    prescribes once the index stages are gone -- so grading by the flag instead
    of by the file is what made that route dead-end in a refusal naming a cause
    nobody had hit.

    A MARKER LINE IS NOT A ROW AND CANNOT BE MISTAKEN FOR ONE. Every line the
    trail holds is a JSON object, so none of them opens with one of these runs
    of punctuation; a line that does was written by git or by hand, and either
    way the file is not a chain.
    """
    for line in text.splitlines():
        if line.startswith(CONFLICT_MARKS):
            return True
    return False


def rows_unaccounted(have_text, result_text):
    """Which parseable rows of `have_text` appear NOWHERE in `result_text`.

    -> {"missing", "row", "action", "unaccounted", "haveRows", "resultRows"}.
    `row`/`action` name the first one; `missing` is the count, so a caller can
    say "and N others" without a second pass.

    `unaccounted` IS ALL OF THEM, `(position, action)` in file order, because
    the count and the first one cannot be partitioned and the caller has to
    partition them. A row somebody typed into a conflicted file while
    resolving it and a `journal.merge` row a previous run of the merge verb left
    behind are both "in neither stage", and they are two different findings with
    two different repairs -- and which of them `row` happens to name depended on
    the wall-clock second the two runs landed in, because the marker row's
    timestamp moves. Handing back the whole list is what lets the caller sort
    them by what they are rather than by which came first.

    PRESENCE ONLY, AND ORDER IS DELIBERATELY LEFT OUT OF THE QUESTION, which is
    what makes this a different function rather than a flag on
    `anchor_verdict`. Order is what lets that one catch a forgery, so it must
    not learn to ignore it. The caller here is the `from_index` merge, whose
    `have_text` is the CONFLICTED working copy -- two stages concatenated with
    markers between them, an order no chain ever had. Asking about order there
    refuses every genuine resolution; asking about presence catches the one
    thing that path can still lose, which is a row somebody typed into the
    conflicted file and that is therefore in neither stage.

    AND IT IS A SET QUESTION, NOT A COUNT, which is the opposite of the rule
    that applies one function up -- so the reason is here rather than left to
    look like the mistake `mu3` was about. A conflicted file legitimately
    carries the same row TWICE when both sides added identical content to their
    own tails, while the union that resolves it holds that row once. Counting
    would call that a loss and refuse a correct resolution. What is being
    guarded against is a row present in the file and absent from the result
    altogether, and set containment is exactly that question.
    """
    have_rows, _ht = rows_from_text(have_text)
    result_rows, _rt = rows_from_text(result_text)
    # An unparseable row cannot be compared with anything, and on this path the
    # conflict MARKERS are unparseable lines - so dropping them is not leniency,
    # it is the only reading available. `verify` reports an unparseable row in a
    # file it is asked about; this is not that question.
    wanted = [(row_content(r), r.get("action") or "?") for r in have_rows
              if not r.get("_unparseable")]
    held = set(row_content(r) for r in result_rows
               if not r.get("_unparseable"))
    # `row` is a POSITION and not the content, so a caller's sentence reads the
    # same way `anchor_verdict`'s does - one vocabulary for "which row", or the
    # two refusals this command can print would number things differently.
    gone = [(i, pair[1]) for i, pair in enumerate(wanted, 1)
            if pair[0] not in held]
    return {"missing": len(gone),
            "row": gone[0][0] if gone else None,
            "action": gone[0][1] if gone else None,
            "unaccounted": gone,
            "haveRows": len(wanted), "resultRows": len(held)}


def anchor_verdict(committed_text, working_text):
    """Does the working copy still hold every row the committed copy held?

    THE PROPERTY, and it is not the one this check used to assert:

        every row the committed copy holds is still in the working copy, with
        its CONTENT unchanged, in the same relative order.

    Returns {"held", "row", "action", "committedRows", "workingRows",
    "divergesAt", "extra"}. `row`/`action` name the first committed row that is
    gone or altered when `held` is false.

    WHY THE OLD PROXY HAD TO GO. "`git show HEAD:<file>` is a byte-prefix
    of the working copy" stood in for append-only across commits, and it is a
    good proxy for as long as appending is the only thing that ever happens to
    the file. A merge is the other thing: resolving a divergence re-links every
    row after the divergence point, so the BYTES after that point are new while
    no row's content moved at all. The prefix relation cannot survive that -- and
    neither side of a divergence satisfies it either, which is why `verify`
    reported every sound resolution as broken and could tell nobody whether
    their resolution was sound.

    Content, order and presence are what the proxy was reaching for, and they are
    checkable directly. The BYTE prefix is still the fast path in
    `_git_anchor_finding` (it implies all three, and costs one comparison), so
    this runs only once the cheap answer has already failed.

    WHAT IT NO LONGER CATCHES, said plainly because a widening nobody states is
    a widening nobody checks: under the prefix rule a row could only be added at
    the END of the committed bytes, and under this one a row may be inserted
    BETWEEN committed rows -- which is exactly what a merge does with the other
    side's tail, and is therefore what could not be forbidden. A forger gains
    the ability to slip a fabricated row into the middle of a committed file.
    They already had the ability to append one, the whole file must still chain
    (`verify`'s per-row pass), and the merge that legitimately inserts rows
    leaves both parents in git plus a `journal.merge` row saying so. Insertion
    is reported as a WARNING rather than passing in silence, for that reason.

    Two ways this can be reached without a merge, both harmless and both
    covered: a file re-spelled by something that does not write canonical JSON,
    and a file whose committed copy is the pre-archive path. Neither changes a
    row's content, so both come back `held`.
    """
    committed_rows, _ct = rows_from_text(committed_text)
    working_rows, _wt = rows_from_text(working_text)
    # An unparseable committed row cannot be compared with anything, so it is
    # dropped from the question rather than counted as missing. `verify`'s own
    # per-row pass is what reports one in the WORKING copy.
    wanted = [(row_content(r), r.get("action") or "?") for r in committed_rows
              if not r.get("_unparseable")]
    have = [row_content(r) for r in working_rows if not r.get("_unparseable")]
    out = {"held": True, "row": None, "action": None,
           "committedRows": len(wanted), "workingRows": len(have),
           "divergesAt": None, "extra": len(have) - len(wanted)}
    at = 0
    for i, pair in enumerate(wanted):
        content, action = pair
        while at < len(have) and have[at] != content:
            at += 1
        if at >= len(have):
            out["held"] = False
            out["row"] = i + 1
            out["action"] = action
            return out
        at += 1
    same = 0
    for pair, mine in zip(wanted, have):
        if pair[0] != mine:
            break
        same += 1
    out["divergesAt"] = same + 1 if same < len(have) else None
    return out


def _anchor_warning(name, verdict, pointer):
    """The warning text for a file whose committed rows all survived but whose
    BYTES moved. `verdict` is `anchor_verdict`'s answer, with `held` true, and
    `pointer` is `_anchor_pointer()`'s command - the invocation that produces
    the copy this verdict was taken against, not a name the reader has to guess
    a directory for.

    A FUNCTION RATHER THAN A FORMAT STRING AT THE RETURN, because this is the
    highest-stakes prose the module emits and nothing could reach it: it is
    built inside `_git_anchor_finding`, which needs a real repository, and the
    one gate that has one asserts the FINDING's text and not this. Both defects
    below were therefore invisible to every check in the tree.

    IT SENT THE READER TO A PLACE THAT MAY NOT EXIST. Re-linking a chain is what
    a merge resolution does, and a fabricated row spliced BETWEEN committed rows
    and re-chained produces exactly this shape -- every committed row still
    present, in order, with its content intact. `anchor_verdict`'s own docstring
    says so, in the passage about what the rule no longer catches. The text
    nonetheless read "the merge commit is where you check which side the extra
    rows came from", and under the second reading there is no merge commit at
    all. Nothing here can tell the two readings apart, so the warning says that
    and names the evidence that would -- two parents and a `journal.merge` row
    -- rather than assuming one of them.

    AND `divergesAt` CAN BE ABSENT, which is the other reading again: a file
    re-spelled by something that does not write canonical JSON diverges at no
    row at all, and the bytes differ while every row is the same row in the same
    order. The old text substituted the first row for the missing number and
    told the reader the copies part at the beginning -- a row number no reader
    could act on, about a divergence that did not happen. That case gets its own
    sentence, because "extra rows" is advice about rows that are not there."""
    if verdict["divergesAt"] is None:
        return (
            "%s is no longer byte-identical to its committed copy, and no row "
            "diverged: every committed row is still here, in order, with its "
            "content intact, and nothing arrived alongside them. Something "
            "rewrote the bytes without changing a single row -- a writer that "
            "does not spell canonical JSON is the ordinary cause (%s)"
            % (name, pointer))
    return (
        "%s is no longer byte-identical to its committed copy from row %d on, "
        "and no row's content changed: all %d committed row(s) are still here, "
        "in order, alongside %d more. Re-linking a chain is what "
        "`audit-journal.py merge` does to resolve a divergence -- and a row "
        "spliced between committed rows and re-chained looks exactly like this "
        "from here, so NOTHING IN THIS CHECK CAN TELL THOSE APART. Read the "
        "rows that arrived and find what put them there: a resolution leaves "
        "both sides in git as the parents of a merge commit and a `%s` row "
        "saying what it did, and rows that arrived with neither are rows "
        "nothing has accounted for (%s)"
        % (name, verdict["divergesAt"], verdict["committedRows"],
           max(verdict["extra"], 0), MERGE_ACTION, pointer))


# The word for a question that was never put, beside the answers to one that was.
# `run-test-gate.py` spells this class `could-not-run` and `_refs.py` spells it
# `could-not-prove`; this is the same sentence about the git anchor rather than a
# second convention, and it is never rendered as a finding - a check that could
# not look has found nothing.
#
# WHAT IT REPLACED IS SILENCE, and silence is why it is here. This anchor used to
# answer `None` for a clean file and `None` for a bug inside itself, so the one
# state it exists for - somebody has been at the committed past - was
# indistinguishable from the state where it could not look at all. A guard that
# cannot say "I did not get to ask" is a guard that is useless exactly when it
# matters.
ANCHOR_ASKED = "asked"
ANCHOR_CANNOT = "could-not-ask"


def _anchor_pointer(directory, name, up=False):
    """The command that produces the committed copy the anchor compared against.

    THE POINTER MUST NAME WHAT THE ANCHOR LANDED ON. `git show HEAD:<name>`
    resolves from the REPOSITORY ROOT, and this anchor reads `HEAD:./<name>`
    with git running inside the journal directory - two different objects
    whenever the journal is not at the root, which it never is. Under the
    archive seam it is worse: there the committed copy sits one level UP, and a
    reader handed the bare name went looking for a path git holds nothing at.
    So the message carries the invocation, directory and all, rather than a
    fragment a reader has to reassemble.
    """
    return "git -C %s show HEAD:%s/%s" % (directory, ".." if up else ".", name)


def _anchor_unasked(why):
    """The anchor's THIRD answer: the question was not put, and this is why."""
    return {"finding": None, "warning": None, "status": ANCHOR_CANNOT,
            "why": why}


def _anchor_asked(finding=None, warning=None):
    """The anchor's answer when it really compared a committed copy."""
    return {"finding": finding, "warning": warning, "status": ANCHOR_ASKED,
            "why": None}


def _git_anchor_finding(path):
    """The git anchor's VERDICT on one file: {"finding", "warning", "status", "why"}.

    Once a journal file is committed, every row its committed copy holds must
    still be in the working copy, unchanged and in order -- append-only ACROSS
    commits, which is what makes "rewrite the whole file and recompute every
    hash" detectable (the forger must now rewrite git history too, on every
    clone that has it). `anchor_verdict` holds that rule and says why it is no
    longer the byte-prefix this function used to assert.

    THE NAME SAYS `finding` AND THE RETURN CARRIES A WARNING TOO, deliberately:
    two files this module may not edit name it in their own prose
    (`tools/check-git-pipeline.py`, `run-test-gate.py`), and a rename that left
    that prose pointing at nothing would cost more than the imprecision.

    ALWAYS A DICT, AND `status` IS THE HALF A CALLER MUST READ. `asked` means a
    committed copy was fetched and compared, whatever the comparison then said;
    `could-not-ask` means it was not, with `why` naming which inability - no git
    binary, a file git does not track, a tracked file HEAD holds nothing at, or
    the anchor itself raising. Those used to be the same `None` the clean path
    returned, so a bug in here and a spotless tree read identically.

    Still fail-open in the sense that matters: `could-not-ask` is never a
    finding and never an accusation. One deliberate retry survives - a file in
    archive/ whose committed copy is not at its new path yet is anchored against
    the PRE-archive path one level up (see the comment at the seam). Line
    endings are normalised before the compare -- on Windows the working file is
    CRLF while an autocrlf checkout commits LF, and a false accusation is the
    one failure mode this check must never have."""
    try:
        import shutil
        import subprocess
        if not shutil.which("git"):
            return _anchor_unasked("there is no git on PATH, so no committed "
                                   "copy of this file could be read")
        d = os.path.dirname(os.path.abspath(path))
        name = os.path.basename(path)
        probe = subprocess.run(
            ["git", "-C", d, "ls-files", "--error-unmatch", name],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        if probe.returncode != 0:
            return _anchor_unasked(
                "git does not track %s here, or this directory is not in a "
                "repository -- either way there is no committed past to anchor "
                "to" % (name,))
        shown = subprocess.run(["git", "-C", d, "show", "HEAD:./%s" % name],
                               stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=10)
        pointer = _anchor_pointer(d, name)
        if shown.returncode != 0 or not shown.stdout:
            # The archive seam (v0.37 D): a file `git mv`ed into archive/
            # whose move is staged but NOT yet committed has no committed copy
            # at its new path -- but its committed past sits one level up, at
            # the pre-archive path, and git ls-files (the index) already
            # vouched the file is tracked. Anchoring against the parent copy
            # closes the window in which a whole-file rewrite would otherwise
            # slip between the mv and its commit. Only for a directory
            # literally named archive/ -- the one subdirectory this module
            # itself creates; everything else says it could not ask.
            if os.path.basename(d) != ARCHIVE_DIRNAME:
                return _anchor_unasked(
                    "git tracks %s and HEAD holds nothing at that path -- "
                    "staged and never committed, so nothing pins its past yet"
                    % (name,))
            shown = subprocess.run(["git", "-C", d, "show", "HEAD:../%s" % name],
                                   stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, timeout=10)
            if shown.returncode != 0 or not shown.stdout:
                return _anchor_unasked(
                    "git tracks %s and HEAD holds nothing at that path nor at "
                    "the pre-archive path above it" % (name,))
            pointer = _anchor_pointer(d, name, up=True)
        committed = shown.stdout.replace(b"\r\n", b"\n")
        with open(path, "rb") as fh:
            working = fh.read().replace(b"\r\n", b"\n")
        if working.startswith(committed):
            # The fast path, and still the one almost every file takes: a byte
            # prefix implies presence, content and order all three, in one
            # comparison and with nothing parsed.
            return _anchor_asked()
        verdict = anchor_verdict(committed.decode("utf-8", "replace"),
                                 working.decode("utf-8", "replace"))
        if not verdict["held"]:
            return _anchor_asked(finding=(
                "%s: the journal's committed past changed -- committed row %d "
                "(%s) is no longer in the working copy with its content "
                "intact. A row's CONTENT is what nothing may change; resolving "
                "a divergence recomputes only `prev` and `hash` (%s)"
                % (name, verdict["row"], verdict["action"], pointer)))
        return _anchor_asked(warning=_anchor_warning(name, verdict, pointer))
    except Exception as exc:
        return _anchor_unasked("the anchor failed while asking: %s" % (exc,))


def newest_anchor(candidates):
    """`(ts, stateHash, file)` of the row that anchors one target, out of every
    `(file, index, row)` naming it - chosen the same way in any read order.

    THE NEWEST `ts` WINS, and a tie at that second is settled by what the rows
    SAY, never by which journal file happened to be read last:
      * within one file, the later row wins - chain order is a recorded order;
      * across files, an `EVIDENCE_MERGE_ACTION` row wins over the others,
        because its `stateHash` covers the merged bytes, which include every
        run recorded against the file BEFORE it. A run recorded after the merge
        in the same second, into another journal file, loses to it, and verify
        then reports drift - the loud direction, never a hidden edit;
      * any other tie goes to the greatest row content, then the greatest file
        name - a total order derived from the rows, so two readers listing the
        directory differently reach one verdict.
    The winner's `stateHash` is then compared with the file like any other; a
    merge row whose hash does not match is drift, as any row's is.

    NEWEST IS A MOMENT (`_moment_key`), never a spelling: an offset or a
    fractional second orders apart from its text, and a row naming no moment
    is newest only when no row names one. The `ts` returned is the winner's,
    as written.
    """
    top = max(_moment_key(row) for _where, _i, row in candidates)
    last = {}
    for where, i, row in candidates:
        if _moment_key(row) != top:
            continue
        if where not in last or i > last[where][0]:
            last[where] = (i, row)
    where, (_i, row) = max(
        last.items(),
        key=lambda item: (item[1][1].get("action") == EVIDENCE_MERGE_ACTION,
                          row_content(item[1][1]), item[0]))
    return (str(row.get("ts") or ""), row.get("stateHash"), where)


def verify(project, config=None):
    """Does the chain hold, and does the world still match its last row?

    Returns {"ok", "dir", "exists", "rows", "files": [...], "findings",
    "warnings", "unanchored"}.
    FINDINGS are breaks -- an edited row, a deleted or reordered one, a file that
    is not the file its genesis names, a committed row that is no longer in the
    working copy with its content intact, and a file git tracks that is not in the
    working tree at all. WARNINGS are the honest maybes: a
    torn tail (a crash, not a cover-up), out-of-band drift (the document moved
    with no row to say why -- which is normal for anything the plugin did not
    write), and a file whose LINKS were recomputed while every committed row's
    content survived, which is what resolving a divergence does.

    THE GIT ANCHOR ASKS ABOUT ROWS AND NOT ABOUT BYTES, and the two
    differ for exactly one operation: a merge re-links every row after the
    divergence point, so the bytes change where nothing a row says changes.
    `anchor_verdict` carries the property that replaced the byte prefix, what it
    stopped being able to forbid, and why. The byte prefix is still tried first
    and still settles almost every file.

    AND IT SAYS WHEN IT COULD NOT ASK. `unanchored` names every file no
    committed copy was read for, with the reason: no git, a file git does not
    track, a tracked file HEAD holds nothing at, or the anchor raising. It is
    NOT a finding and never makes `ok` false - a check that could not look has
    found nothing - but it is the difference between a chain that verified over
    anchored files and one that verified over files nothing pins, and a reader
    who cannot tell those apart is reading a weaker sentence than they think.
    Each file's own answer is on its entry, as `anchor` and `anchorWhy`.

    AND THE FILES THAT ARE NOT HERE ARE ASKED ABOUT FIRST. Every pass below walks
    what is on disk, so a tracked file that was deleted is in none of them; the
    chain over the files that remain then verifies clean and this said `ok`.
    `gone_findings` is that question, and it runs BEFORE the `exists` gate,
    because a journal directory removed whole is the same deletion with more
    files in it -- and it is fail-open, so a project git cannot be asked about
    is silent rather than accused.
    """
    config = load_config(project) if config is None else config
    directory = journal_dir(project, config)
    out = {"ok": True, "dir": directory, "exists": os.path.isdir(directory),
           "rows": 0, "files": [], "findings": [], "warnings": [],
           "unanchored": [], "enabled": enabled(config)}
    out["findings"].extend(gone_findings(project, directory))
    if not out["exists"]:
        out["ok"] = not out["findings"]
        return out
    # One porcelain for the whole directory decides which files pay the
    # single-file anchor check. None = git unavailable, ask per file (the
    # primitive fails open on its own); a path in neither set is tracked and
    # clean, so the committed copy equals the working copy and the prefix
    # holds trivially; untracked files are skipped for the same reason the
    # primitive skips them (no committed past = nothing to anchor to).
    # Keyed by journal-relative path -- `where` below, never the
    # basename, so a live and an archived twin never answer for one another.
    status_sets = _git_status_sets(directory)
    anchors = {}                   # target -> [(file, index, row)]
    seen_names = {}                # basename -> [journal-relative paths]
    for path in journal_files(directory):
        name = os.path.basename(path)
        # Display identity vs chain identity (v0.37 archive): `where` is the
        # journal-relative path ("archive/<name>" for an archived file), so a
        # live and an archived month can never read as one another in a report
        # -- while the GENESIS SEED below stays the basename, which is exactly
        # what lets a git-mv'd file keep verifying: untouched bytes, same name.
        where = _output.posix_rel(path, directory)
        seen_names.setdefault(name, []).append(where)
        rows, torn = read_file(path)
        entry = {"file": where, "rows": 0, "findings": [], "warnings": []}
        prev = genesis_prev(name)
        for i, row in enumerate(rows):
            if row.get("_unparseable"):
                entry["findings"].append(
                    "%s line %d is not valid JSON, and it is not the last line -- "
                    "a row was corrupted" % (where, row.get("_line") or (i + 1)))
                prev = None
                continue
            entry["rows"] += 1
            stored = row.get("hash")
            if not isinstance(stored, str) or stored != row_hash(row):
                entry["findings"].append(
                    "%s row %d (%s) does not hash to its own contents -- it was "
                    "edited after it was written"
                    % (where, i + 1, row.get("action") or "?"))
            elif prev is not None and row.get("prev") != prev:
                entry["findings"].append(
                    "%s row %d (%s) does not follow the row before it -- a row was "
                    "deleted, reordered, or this file was renamed"
                    % (where, i + 1, row.get("action") or "?"))
            prev = stored if isinstance(stored, str) else None
            tgt = row.get("target")
            if tgt:
                anchors.setdefault(tgt, []).append((where, i, row))
        if torn:
            entry["warnings"].append(
                "%s ends with a partial line -- a writer was interrupted. The rows "
                "before it are intact; nothing was hidden by it." % where)
        # EVERY FILE GETS AN ANSWER, including the ones the batch settled. The
        # three branches below are three different states and used to be one
        # `None`: the primitive looked, the batch already proved byte-identity,
        # or nothing could be asked at all. `entry["anchor"]` is what tells a
        # reader which, and `out["unanchored"]` is the list of files no anchor
        # is holding - a clean chain over unanchored files is a weaker statement
        # than a clean chain over anchored ones, and only this says which it is.
        if status_sets is None or where in status_sets[0]:
            anchor = _git_anchor_finding(path)
        elif where in status_sets[1]:
            anchor = _anchor_unasked(
                "git does not track %s, so there is no committed past to "
                "anchor to" % (where,))
        else:
            anchor = _anchor_asked()
        entry["anchor"] = anchor["status"]
        entry["anchorWhy"] = anchor["why"]
        if anchor["status"] == ANCHOR_CANNOT:
            out["unanchored"].append([where, anchor["why"]])
        if anchor["finding"]:
            entry["findings"].append(anchor["finding"])
        if anchor["warning"]:
            entry["warnings"].append(anchor["warning"])
        out["rows"] += entry["rows"]
        out["findings"].extend(entry["findings"])
        out["warnings"].extend(entry["warnings"])
        out["files"].append(entry)

    # The same basename live AND archived: both chains verify (same genesis
    # seed), but every consumer that sums rows now counts the month twice.
    # A WARNING, not a finding -- an interrupted or hand-made copy is not
    # tampering, and the `archive` subcommand itself refuses to create this.
    for name, places in sorted(seen_names.items()):
        if len(places) > 1:
            out["warnings"].append(
                "%s exists more than once (%s) -- the same basename seeds the "
                "same chain, so its rows double-count; keep exactly one "
                "(a hand copy or an interrupted archive, never something "
                "`archive` produces)" % (name, ", ".join(places)))

    latest = dict((tgt, newest_anchor(found)) for tgt, found in anchors.items())
    for tgt, (_ts, state, name) in sorted(latest.items()):
        if not state:
            continue
        path = tgt if os.path.isabs(tgt) else os.path.join(project, tgt)
        now = file_hash(path)
        if now is None:
            out["warnings"].append(
                "%s no longer exists, and %s records it as it was" % (tgt, name))
        elif now != state:
            out["warnings"].append(
                "%s has changed since the last row that recorded it (%s) -- an "
                "edit the journal never saw" % (tgt, name))
    out["ok"] = not out["findings"]
    return out


# --- cli ------------------------------------------------------------------------
if __name__ == "__main__":
    from _output import safe_stdio       # same dir; sys.path[0] when run directly
    safe_stdio()
    print(__doc__.strip())


