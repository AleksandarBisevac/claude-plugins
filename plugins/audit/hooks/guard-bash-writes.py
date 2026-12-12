#!/usr/bin/env python3
"""
PostToolUse watcher (matcher: Bash|Edit|Write|MultiEdit|NotebookEdit) — the
"complete control" for shell writes that PreToolUse text inspection cannot
decide (SECURITY.md bypass class #1; upstream anthropics/claude-code#29709:
heredocs piped into interpreters, obfuscated redirects, etc.).

Two branches by tool_name:
  Edit/Write/MultiEdit/NotebookEdit → RECORD the file as tool-edited (those
      files went through guard-edits + require-plan already) — unless it lands
      outside the watched tree, which is silent and records nothing.
  Bash → if the command is PROVABLY READ-ONLY, absorb whatever appeared and
      attribute nothing (with a second agent in the same checkout, "new
      to me" stopped meaning "written by this call", and a `git ls-files | grep`
      was blamed twice in one session for a file another session had just
      created). Otherwise diff `git status --porcelain` (run in the configured
      `gitRoot`, so it works when the git repo lives in a subdirectory) against
      the session's last-seen dirty set. Dirty paths are translated back to project-relative
      through `_config.git_to_plan`, from the checkout's top `_checkout_top` asks
      git for once per session, to match task files and exempt globs. NEW dirty files
      that are SOURCE files, not exempt, not the manifest/lock, not tool-edited,
      not claimed by another session, and not covered by an in_progress task →
      inject a NON-blocking additionalContext warning (once per file per
      session). PostToolUse cannot undo the write — but the model gets told,
      in-band, that it just sidestepped the plan gate. The one uncovered file
      the session's free-file slot holds (`_config.trivial_slot`) is free here
      as it is for an Edit, and is reported only when the change it shows
      exceeds `trivialLineThreshold` or cannot be measured
      (`slot_write_magnitude`): a shell write
      takes that slot before it runs, when its size cannot be seen.

AN MCP SERVER'S WRITE TOOL IS DELIBERATELY NOT ON THIS HOOK, and the reason is
this hook's own fault history rather than an oversight. The mechanism would fit —
`git status` sees a write whatever made it, which is exactly the tool-agnostic
observation the Bash branch exists for. What does not fit is everything that keeps
the observation from becoming a FALSE ACCUSATION. The Bash branch absorbs whatever
appeared when the command is PROVABLY READ-ONLY (a `git ls-files | grep`
blamed twice in one session for another session's file); an MCP call cannot be
proven read-only without a list of read verbs, which is the one thing this plugin
does not read. And `_config.command_tree` asks git from the directory the payload
names, while an MCP payload names no working directory and its server may not even
run on this machine. So the branch would report findings it could not attribute and
could not absorb — the same false-attribution bug, reinstated, with the repair unavailable.

WHAT THAT LEAVES UNCOVERED, said plainly: an MCP write with no write basis in its
payload (a rename, a delete, a one-line edit — `_config.mcp_payload`) reaches
require-plan's gate through nothing and reaches this hook through nothing either.
It still moves the working tree, so `git status`, a review and
`verify-invariants.py` all see it after the fact; no hook refuses it in advance.

Attribution is PER TREE, and the tree is git's own answer rather than an env var.
`_config.repo_root` (CLAUDE_PROJECT_DIR, else the payload cwd) says where the CONFIG
lives; it does not say which tree a command touched, and it stays pinned to the
primary checkout while an agent works inside a worktree. So `git status` used to run
in one tree while the command ran in another, and that tree's dirt was handed to this
command. `_config.command_tree` asks git from the working directory the
payload names; a command from a tree this guard does not watch gets a notice naming
both trees, once per tree, instead of an attribution. That directory is the
SESSION's and not the shell's, so a command that only WALKS into another tree -
`cd <worktree> && x`, which is how an agent reaches one, its shell starting back in
the session's directory on every call - compares equal to the watched tree and slips
past the notice. There the `cd` is the evidence: `directory_change_basis` withdraws
the authorship claim and keeps the finding.

Attribution is bound to the COMMAND'S OWN WINDOW. "New since my last snapshot"
spans the whole gap since the session's previous Bash call, so a peer's write made
minutes earlier was handed to whatever ran next. journal-writes' PreToolUse notes
when the call began (`_config.record_call_start`) and a dirty path that changed
before that moment is absorbed, never blamed; the manifest paths a live peer's
lock governs are reported as changed-during-this-command with both candidates
named and no stop ordered, unless the command's own text names the write. The
mtime is the evidence here - git offers no earlier digest of a dirty path - and a
call with no recorded start keeps the older snapshot rule.

Attribution reads the OTHER sessions in this checkout before it blames this one.
Parallel phases in one working tree are a feature of this product, so "new since
my last snapshot" was never the same claim as "written by this command". Every
session keeps its own `bash-writes-<sid>.json` naming what it edited through the
gated tools, and the mtime of that file says when it last acted: a path another
session claims, from a session that acted inside the window this pass covers, is
attributed there and said nothing about here. When somebody else was writing in
the window but nothing names an author, the finding is still reported and the
authorship claim is dropped — see UNPROVEN_TEMPLATE.

AND THE OTHER AGENTS OF THIS ONE, which that mechanism cannot see. A subagent's
payload carries the SAME `session_id` as the main agent — probed, not assumed —
so every agent of one session writes to ONE state file, `_other_sessions` skips
it as `mine`, and a peer agent is neither claimed nor counted active there. The
plain claim then went to whichever agent's command ran next. What the
payload DOES carry is `agent_id`, on a subagent's calls only, so the writers
inside a session are stamped in the file they share (`agents`) and a peer that
acted inside this writer's window withdraws the authorship claim the same way a
peer session does. `writer_id` and `peer_agent_basis` hold that.

State: <stateDir>/bash-writes-<session_id>.json
  {"toolEdited": [rel...], "seenDirty": [rel...], "warned": [rel...],
   "baselined": bool, "gitTimeout": bool, "otherTrees": [abs path...],
   "bgLaunches": [{"program", "at"}...], "agents": {writer: position},
   "agentsAt": {writer: epoch},
   "agentSeq": int}
  `otherTrees` is the ONLY key here that is not a repo-relative path, and the
  difference is load-bearing: every rel in this file is a path in the ONE tree
  this guard watches, which is what lets a sibling session's rels be read as
  claims about the same files. That is now ENFORCED at the edit branch rather
  than assumed of it (`_config.within_root`): an Edit outside the tree used to
  land in `toolEdited` wearing relpath's `../..` escape, where no `git status`
  line could ever equal it. `otherTrees` names trees that were declined, so
  it is a list of absolute directories and never a claim about a file.
  `baselined` marks that the session's FIRST Bash pass has seeded seenDirty
  with the tree's pre-existing dirt (silently) — only dirt appearing after
  that baseline is ever attributed to a shell command.
  `agents` maps each WRITER inside this session — every agent by its `agent_id`,
  the main agent under `MAIN_WRITER` — to WHERE its last pass through this hook
  sits in this session's pass order, and `agentSeq` is the highest position
  issued. A position and not a clock: the question is which pass came first, every
  pass being ordered writes this one file, and a wall clock answered it by the
  platform's timer granularity instead — consecutive passes tied on windows and
  the peer went unseen. It is the one thing the file's mtime cannot say once a
  session has more than one writer: the mtime then means "when anybody last
  looked", and the window a pass covers starts at THIS writer's last look.
  Written for THIS session and read for every other one in the same stateDir
  (`_other_sessions`), which is what makes a second writer visible at all. The
  file's mtime is its own timestamp: no field had to be added for the SESSION
  window.
Read-only sidecars: <stateDir>/bash-writes-plugin-<key>.json {"pluginWrote": [rel]}
  — journal files the plugin ITSELF appended to. Those rels are skipped before
  the journal check, so the plugin's own append is never blamed on the next
  shell command. One slot per writer, each with a SINGLE writer, because
  hooks on one event run in parallel: `<sid>` is this session's, written by
  journal-writes.py; `panel` is the panel server's, written by `_panel_write`
  (a detached process this plugin launched, whose appends the session's
  slot can never name because the session did not make them); and `cli` is the
  plugin's own scripts, written by `_journal_io.append_from_cli` (a script
  run from Bash is handed no session id, so the session's slot cannot name its
  appends either). A PEER SESSION'S slot is not read: see `_plugin_wrote`.

Config: `.claude/audit.config.json` → bashWriteCheck.enabled (default true).
Non-git repos, git errors/timeouts (5 s) → silent. ALWAYS exits 0.

This hook carries no `--selftest` of its own any more; its cases live in
`tests/test_guard_bash_writes.py` (hyphens become underscores - a
hyphenated name is not importable). A test of a hook may import from `scripts/`
even though the hook itself may not; see `tests/_harness.py`.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _config  # noqa: E402

# Mirrors journal-writes.py's `_SAFE_SID`: the sidecar read below is written by
# that hook, and the two must agree about how a session id becomes a file name.
# `test_guard_bash_writes.py`'s k1 drives the REAL writer, so a drift here goes red.
_SAFE_SID = re.compile(r"[^A-Za-z0-9._-]+")

# The sidecar's name and the two fixed writer keys, mirrored from `_journal_io`
# (`PLUGIN_WRITE_SIDECAR`, `CLI_JOURNAL_WRITER`, and
# `_panel_write.PANEL_JOURNAL_WRITER`) for the one reason a hook ever mirrors a
# constant: it may not import from `scripts/`. The (pw) and (cw) groups drive the
# REAL writers and read them back through the function below, so a drift in any
# spelling goes red rather than going quiet -- and quiet is the direction that
# matters, because an empty sidecar is indistinguishable from "the plugin
# appended nothing".
PLUGIN_SIDECAR = "bash-writes-plugin-%s.json"
PANEL_WRITER = "panel"
CLI_WRITER = "cli"

# --- the git call -------------------------------------------------------------
# `-uall` is load-bearing, and the measurement is the reason it survives a profile:
# on a fixture of 4000 untracked, unignored files it costs ~86 ms against ~19 ms for
# `-unormal` - but `-unormal` collapses a new source file in a new directory to
# `?? src/`, which `_is_source` does not recognise, so the warning this hook exists
# to emit would simply disappear. Speed bought with silence is the one trade this
# guard must not make. Re-derive both numbers before changing the flag.
#
# `--no-optional-locks` is NOT a speed change (measured: none). It stops git taking
# the index lock, which matters because this plugin's headline feature is phases
# running in parallel worktrees. It goes BEFORE the subcommand - after it, git exits
# with `unknown option`.
GIT_STATUS_ARGV = ["git", "--no-optional-locks", "status", "--porcelain", "-uall"]
_GIT_TIMEOUT_SECONDS = 5

# --- notice templates ---------------------------------------------------------
# A repo whose `git status` cannot finish inside the budget is a repo where this
# guard is OFF. That is a fact about the session, not about the command that
# happened to be running, so it is said once and never repeated - a notice on every
# shell call in a large monorepo is a notice people disable.
TIMEOUT_TEMPLATE = (
    "[bash-write-guard] `git status` did not finish within %s seconds in this "
    "repository, so unplanned shell writes are NOT being detected for the rest of "
    "this session. This is said once. Usually it means a large untracked, "
    "unignored tree - adding it to .gitignore restores the guard. To switch the "
    "check off deliberately, set bashWriteCheck.enabled to false."
)

WARN_TEMPLATE = (
    "[bash-write-guard] That shell command modified source file(s) with no "
    "plan coverage: %s. Plan-first applies to shell writes too — put the "
    "file(s) on an in_progress task (`/audit:task scope <taskId> --files "
    "...`), or stop and ask the operator. This is a non-blocking "
    "notice; the change itself was NOT reverted."
)

# The deny tier's sentence. While a phase runs, the plan gate refuses an Edit or
# Write outside every in_progress task's scope, and a shell command that CREATED
# a file there is the same act by another door - so it is refused too, whatever
# the file's extension (a `cp` of an image outside scope used to draw nothing,
# because only source extensions were looked at). PostToolUse cannot undo the
# write; the block tells the model the file must not stay as it is.
BLOCK_TEMPLATE = (
    "[bash-write-guard] BLOCKED - a phase is running, so the plan gate is in "
    "its deny tier, and that shell command wrote outside every in_progress "
    "task's scope: %s. Remove the file(s), or widen the task that owns them "
    "with `/audit:task scope <taskId> --files ...`; ask the operator if no task "
    "should own them. The change itself was NOT reverted."
)

# The session's free file, taken by a shell write BEFORE it ran and found too big
# once it had. PreToolUse sees a command and not the change it makes, so a write
# whose command does not state its content takes the slot unmeasured, exactly as
# an Edit within the threshold would; this pass is the first place the change is
# visible. Each item carries the measured magnitude, the threshold and what was
# measured, because "too big" without the numbers is a claim with no basis.
SLOT_SIZE_TEMPLATE = (
    "[bash-write-guard] That shell command wrote this session's free file - the "
    "one uncovered source file a session may change without a task, taken before "
    "the command ran because a command does not show the size of its change - "
    "and its change is over the limit a free file has, or could not be "
    "measured against it: %s. A change over that limit is graded against the "
    "plan, not taken as free. Put the file on an "
    "in_progress task (`/audit:task scope <taskId> --files ...`), or stop and "
    "ask the operator. This is a non-blocking notice; the change itself was "
    "NOT reverted."
)

# The same finding with the authorship claim KEPT, and the statement that carried
# it quoted back. It exists because the withdrawal above was being applied to
# commands that had already answered the question in their own text: a `sed -i`
# naming a file, beside some other explanation that happened to be available, was
# reported as a write this guard could not attribute. The clause is the evidence,
# so it is printed rather than summarised — a reader who is told which statement
# wrote can fix that statement, and one who is told a background job cannot be
# ruled out goes looking for a job.
NAMED_TEMPLATE = (
    "[bash-write-guard] That shell command modified source file(s) with no plan "
    "coverage, and its own text names the write: %s. So this is not a guess and "
    "nothing else needs ruling out. Plan-first applies to shell writes too — put "
    "the file(s) on an in_progress task (`/audit:task scope <taskId> --files "
    "...`), or stop and ask the operator. This is a non-blocking "
    "notice; the change itself was NOT reverted."
)

# The journal is append-only, and guard-edits refuses an EDIT to it. A shell write
# is the same act through the door that cannot be locked, so it is reported the
# moment it is seen — including the case where nothing was hidden and a script
# simply wrote there, because "the audit trail changed and the plugin did not do
# it" is worth one line either way. `verify` is named rather than described: it is
# the command that says whether the chain still holds.
#
# THE DISAMBIGUATION LIST NAMES THE CASE THAT ACTUALLY FIRED, which it did not
# before: a plugin script run from Bash. `append_from_cli` claims those
# writes now, so the ordinary run is silent -- but the claim is fail-soft and the
# state directory it lands in is resolved from the script's `--project` while this
# hook resolves its own from `CLAUDE_PROJECT_DIR`, so a reader can still meet this
# notice over a sanctioned CLI write and needs the option offered by name.
JOURNAL_TEMPLATE = (
    "[bash-write-guard] That shell command wrote into the append-only audit "
    "journal: %s. The journal records who changed the plan and the config; it is "
    "written by the plugin (panel saves, the journal-writes hook, "
    "`audit-journal.py append`) and never by hand, and an edit tool would have "
    "been REFUSED here. This is a non-blocking notice; the change was NOT "
    "reverted. Run `audit-journal.py verify` to see whether the chain still holds "
    "- if verify says the chain holds and the newest row is fresh, this was "
    "likely the plugin itself (a plugin script you ran via Bash, a panel save, "
    "or an edit and a shell command in one message). Otherwise, tell the human "
    "what wrote there."
)

# Same fact as require-plan's lock denial, delivered late because a shell write
# cannot be intercepted before it lands. Worded as what already happened, not as
# what to avoid — there is no avoiding it by the time this runs.
LOCKED_TEMPLATE = (
    "[bash-write-guard] That shell command wrote to manifest file(s) held by "
    "ANOTHER LIVE SESSION: %s. Through the Edit or Write tools the plan gate "
    "would have refused this; a shell write cannot be caught before it lands, "
    "so it has already happened and was NOT reverted. The other session is "
    "still running and holds no knowledge of this change — it will write its "
    "own version over yours, or yours over its, with no conflict, because one "
    "working tree means git never sees two versions. Stop, tell the human, "
    "and reconcile by hand: `audit-lock.py status` shows who holds what."
)

# The same finding when this command's window is KNOWN and its own text does not
# name the write: the file moved while the command ran and a live peer holds the
# lock, so either of the two could have written it and nothing on disk says which.
# LOCKED_TEMPLATE claims the command did it and orders a stop; this one states what
# is established, names both candidates and orders nothing.
WINDOW_LOCK_TEMPLATE = (
    "[bash-write-guard] Manifest file(s) governed by a lock another live session "
    "holds: %s. The lock names its holder and the file moved inside that shell "
    "command's window, but nothing on disk says which of the two wrote it. This is "
    "a non-blocking notice; nothing was reverted and nothing needs to stop. "
    "`audit-lock.py status` shows who holds what."
)

# The same finding as WARN_TEMPLATE with the authorship claim removed, because the
# evidence for that claim is missing and something else in the window could account
# for the paths. Still said rather than swallowed — an unplanned source write is
# worth a line whoever made it — but what it reports is what IS established, which
# is the only version of the line a reader can act on. Telling somebody they wrote a
# file they did not is how a guard teaches people to route around it.
#
# THE SECOND SLOT IS A CLAUSE, NOT A SESSION LIST, and it became one when a second
# kind of other-author turned up. It used to read "session(s) %s were writing",
# which is the right sentence for a peer session and the wrong one for this
# session's OWN background job — a job that belongs to nobody else and so has no
# sibling state file to name. Two evidence kinds, one message shape: whoever built
# the clause says what it found, and this template stops needing to know.
UNPROVEN_TEMPLATE = (
    "[bash-write-guard] Source file(s) with no plan coverage became dirty while "
    "that shell command ran: %s. This guard CANNOT say the command wrote them: %s. "
    "What is established: the "
    "file(s) were clean at this session's previous look and are dirty now, and "
    "no in_progress task covers them. If the change is yours, put the file(s) "
    "on an in_progress task (`/audit:task scope <taskId> --files ...`), or "
    "stop and ask the operator; if it is not, it belongs to whatever the "
    "clause above names. This is a non-blocking notice; nothing was reverted."
)

# A command that ran in a WORKING TREE this guard is not watching, said once per
# tree. The guard watches ONE tree - `git status` runs in the configured
# gitRoot, and every path in the session's state file is a path in that tree - but
# it was choosing that tree with `CLAUDE_PROJECT_DIR`, which answers where the
# CONFIG lives and stays pinned to the primary checkout while an agent works inside
# a worktree. So dirt a parallel session was making in the primary tree was handed
# to a read-only sweep running in the worktree. Both trees are named because a
# guard that quietly stopped covering one would be indistinguishable from a guard
# that found nothing there, and the way back is a fact about the setup rather than
# about the command, so it is said once.
OTHER_TREE_TEMPLATE = (
    "[bash-write-guard] That shell command ran in %s (%s), and this guard watches "
    "%s. It cannot say what the command wrote: it has looked only at the watched "
    "tree, and what is dirty there belongs to whoever is working there. So shell "
    "writes made from that tree are NOT being checked against the plan, and "
    "nothing is being attributed to this command. This is said once per tree. To "
    "guard a worktree, open its own session in it - `/audit:worktree` prints the "
    "command - and the hooks resolve their project directory to the worktree "
    "instead."
)

_EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")

# Commands that cannot change a file, whatever their arguments. An ALLOWLIST, not a
# list of writers: a writer this file has never heard of must keep being watched, so
# anything unrecognised stays attributable. `sed` and `find` are here because they
# are overwhelmingly used to read, and the flag check below removes the spellings
# that write.
#
# `cd`/`pushd`/`popd` MOVE THE SHELL, NOT A FILE, and their absence was the single
# most productive false positive this guard has had. Every segment is judged on its
# own, so a `cd` in front of a read left the WHOLE command unproven: `cd <dir> &&
# grep -n foo FILE` - the most ordinary shape in a session that works across two
# repositories - came back watched, and then inherited the blame for a write it had
# nothing to do with. Adding them removes an attribution and never a refusal:
# `cd x && rm -rf f` is still watched, because `rm` is still not on this list.
_READ_ONLY_CMDS = frozenset((
    "git", "grep", "rg", "ag", "cat", "head", "tail", "sed", "awk", "cut", "sort",
    "uniq", "wc", "tr", "jq", "find", "ls", "stat", "file", "basename", "dirname",
    "echo", "printf", "pwd", "true", "false", "test", "which", "type", "env",
    "date", "du", "df", "nl", "column", "comm", "diff", "cmp", "shasum", "md5sum",
    "xxd", "od", "realpath", "readlink", "seq", "yes", "tee", "xargs",
    "cd", "pushd", "popd",
))
# `xargs` runs another command, and the segment split already puts that command
# in a segment of its own — `find … | xargs wc -l` is `find …` and `xargs wc -l`,
# both judged. What made it a writer was simply not being on this list, and
# `find | xargs wc -l` is the measuring idiom this project's own documents reach
# for.
# Sub-commands of `git` that write. `git` itself is on the list above because
# `git status`/`log`/`diff` are the most common reads in any session.
_GIT_WRITES = frozenset((
    "add", "am", "apply", "branch", "checkout", "cherry-pick", "clean", "clone",
    "commit", "fetch", "gc", "init", "merge", "mv", "pull", "push", "rebase",
    "remote", "reset", "restore", "rm", "stash", "submodule", "switch", "tag",
    "worktree", "config", "update-index", "update-ref", "notes", "replace",
))
# Flags that turn a reader into a writer, matched as WHOLE tokens. `sed` also
# takes its backup suffix attached — `-i.bak`, `--in-place=.bak` — and an exact
# membership test called those an ordinary argument, so a real in-place write
# came back provably-read-only and the guard said nothing. BSD `sed`
# refuses a bare `-i`, so the attached form is the only one that works on a Mac:
# the spelling that went unseen is the spelling anyone here would type.
# `_write_flag()` below is the membership test; this set is what it reads.
_WRITE_FLAGS = frozenset(("-i", "--in-place", "-delete"))
# Operators that end one command and begin another. Compared as TOKENS, so a
# `;` or a `&&` inside a quoted search pattern is text rather than syntax.
_OP_TOKENS = frozenset((";", "|", "||", "&&", "&"))
# Redirections. `>` and friends name a destination, so any surviving one puts the
# command on the watched side — but only the ones the SHELL would treat as a
# redirect. `grep -n "cost > 5"` names nothing.
_REDIRECT_TOKENS = frozenset((">", ">>", "<", "<<", "<<<", ">&", "<&", ">|"))
# Substitution and expansion, again as tokens: grepping FOR `$(`, `${` or a
# backtick is not running a subshell.
_SUBST_TOKENS = frozenset(("`", "$", "(", ")"))
# `xargs` runs another command, exactly as `-exec` does, and the honest question
# is what THAT command is. Putting `xargs` on the allowlist without this made
# `find … | xargs rm` provably-read-only — the false-negative twin of the
# false positive it was added to fix. These flags take a value, so the value is
# not the command.
_XARGS_VALUE_FLAGS = frozenset((
    "-n", "-P", "-I", "-i", "-L", "-s", "-d", "-E", "-a",
    "--max-args", "--max-procs", "--replace", "--max-lines", "--max-chars",
    "--delimiter", "--eof", "--arg-file",
))
# `-exec` and its relatives are NOT among them, though they were. They run
# another command, and the only honest question is what THAT command is:
# `find . -name '*.py' -exec cat {} +` is a read, and calling it a write is how
# the most ordinary sweep in this repo got blamed for another session's file.
_EXEC_FLAGS = frozenset(("-exec", "-execdir", "-ok", "-okdir"))
# find ends an -exec clause with `;` or `+`. The `;` is written `\;` in a shell,
# and `_tokenize` resolves that escape — so what arrives here is a bare `;`,
# which is ALSO an operator token. The two are told apart by position and
# nothing else, which is why `_split_exec_clauses` runs before the operator
# split: a `;` that closes an open `-exec` is not a command separator.
#
# The old spellings are gone with the mechanism that needed them. The regex
# splitter used to eat the `;` before this set was consulted, so a lone trailing
# backslash had to count as an ending; there is no longer a stage that can eat it.
_EXEC_END = frozenset((";", "+"))
# The `cd` family again, asked a DIFFERENT question. They are on the allowlist
# above because they cannot touch a file; here they matter because they move the
# shell, and where the shell was is what decides which tree a write landed in.
# One name, two questions, and the answers point opposite ways: `cd` makes
# a command safer to ignore and its LOCATION harder to establish.
_DIR_CHANGE_CMDS = frozenset(("cd", "pushd", "popd"))
# Marks that stop a `cd` argument being read as a literal directory, BORROWED
# rather than spelled: `_config` owns the set because the secrets guard asks the
# same question of a write target, and a guard that resolved `${WT}` here while
# the other resolved it there would be two answers to one question. `-` (the
# previous directory) needs no entry - it is filtered out with the other
# option-looking words, which leaves no target at all, which is the same answer.
_UNRESOLVED_MARKS = _config.UNRESOLVED_MARKS


def _tokenize(text):
    """Shell words and operators, or None when the text cannot be parsed.

    THIS FUNCTION IS THE FIX: every decision below used to be
    taken on the raw string: the hostile scan ran `">" in text`, and the segment
    split was `re.split(r"&&|\\|\\||[|;]|\\n", text)`. Neither knows what a quote
    is, so `grep -n "cost > 5"` was a redirect, `grep -n "a && b"` was two
    commands, and `grep -n "READ_ONLY\\|read_only" f.py | head` was cut inside its
    own pattern into a fragment whose first word is not a command name. Grepping
    for shell punctuation is the most ordinary thing done in this repo.

    `punctuation_chars=True` is what makes an operator its own token instead of
    gluing it to the word beside it — without it `echo "x"; ls` yields `x;` and
    the split misses the `;` entirely.

    None means "the shell would read this differently than any split here can":
    unbalanced quotes, and anything else `shlex` refuses. Returning it keeps the
    command on the WATCHED side, which is the standing choice of this file —
    an unrecognised command is attributable, because the cost of a stray notice
    is a line of text and the cost of a miss is a write nobody was told about.
    Before this, an unbalanced quote reached the allowlist and passed.

    `shlex` IS IMPORTED HERE, NOT AT MODULE SCOPE, and `tools/bench-hooks.py`
    named this hook when it refused the eager version. Every hook pays its
    module-level imports on every matching tool call, and this one is on both a
    Bash and an Edit matcher — the Edit lane returns without ever asking about a
    command. Same reason `subprocess` is imported inside `_git_dirty` below.
    """
    import shlex
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        return list(lex)
    except ValueError:
        return None


def _drop_harmless_redirects(toks):
    """Remove redirect groups that name no file: `[fd]> /dev/null` and `[fd]>& fd`.

    The token-level twin of a regex that read `[0-9]*>>?\\s*/dev/null(?=\\s|$)`.
    That regex could not see `2>&1` at all, so its `&` reached the hostile scan
    and every stderr-merging read — `grep x f.py 2>&1`, and `ls >/dev/null 2>&1`
    where BOTH redirects are harmless — was watched. Descriptor duplication
    writes to a descriptor, never to a path.

    The `/dev/null.bak` distinction the old lookahead protected still holds, and
    for a better reason: the target is now a whole token, so it either equals
    `/dev/null` or it does not.
    """
    out, i = [], 0
    while i < len(toks):
        tok = toks[i]
        if tok in _REDIRECT_TOKENS and i + 1 < len(toks):
            target = toks[i + 1]
            harmless = (target == "/dev/null"
                        or (tok in (">&", "<&") and target.isdigit()))
            if harmless:
                if out and out[-1].isdigit():
                    out.pop()               # the leading descriptor, e.g. the 2 of 2>&1
                i += 2
                continue
        out.append(tok)
        i += 1
    return out


def _write_flag(tok):
    """Does this token turn a reader into a writer?

    Whole-token membership plus the attached-value spellings of the in-place
    family: `-i.bak` and `--in-place=.bak` are the same capability
    as `-i` wearing a suffix, and only the bare form was ever matched before this.
    """
    if tok in _WRITE_FLAGS:
        return True
    if tok.startswith("--in-place="):
        return True
    if tok.startswith("--output"):
        return True
    return (tok.startswith("-i") and not tok.startswith("--") and len(tok) > 2)


def _xargs_command(rest):
    """The argv `xargs` will run, or [] when there is none to judge.

    Same contract as `_exec_clauses`: the flags are skipped, the first remaining
    word is the command, and an empty result proves nothing — which keeps a bare
    or malformed `xargs` on the watched side rather than inheriting `echo`'s
    harmlessness by default.
    """
    i = 0
    while i < len(rest):
        tok = rest[i]
        if not tok.startswith("-"):
            return rest[i:]
        if tok in _XARGS_VALUE_FLAGS:
            i += 2                          # the value is not the command
        else:
            i += 1
    return []


def _split_exec_clauses(toks):
    """Every `-exec`/`-ok` clause's argv, and the tokens left over.

    Each clause is judged in turn, so `-exec` costs a proof of the inner command
    rather than acting as a blanket write flag. A clause with no command comes
    back empty, and an empty command proves nothing — which is the answer that
    keeps a malformed find on the watched side.

    IT RETURNS THE REMAINDER because the clause has to leave the token stream
    before the operator split sees it. `find … -exec grep -l foo {} \\;` reaches
    here as a trailing `;`, and a `;` is how one command ends and another begins:
    left in place it cut the find in half and the empty second half proved
    nothing, so a case that had passed for as long as `-exec` has been judged
    went red. Consuming the terminator with its clause is what tells the two
    meanings of `;` apart.
    """
    clauses, rest, i = [], [], 0
    while i < len(toks):
        if toks[i] not in _EXEC_FLAGS:
            rest.append(toks[i])
            i += 1
            continue
        i += 1
        argv = []
        while i < len(toks) and toks[i] not in _EXEC_END:
            argv.append(toks[i])
            i += 1
        if i < len(toks):
            i += 1                    # the terminator belongs to the clause
        clauses.append(argv)
    return clauses, rest


def _segments(toks):
    """The token stream cut into COMMANDS at the shell's operators, each stripped
    of the prefixes that are not the command name.

    ONE CUT, TWO QUESTIONS. The read-only proof asks what each command IS; the
    directory question below asks whether it MOVES THE SHELL. Both need the same
    notion of where a command begins, and the second was written after the first,
    so a second copy of the split would have been a second opinion about `FOO=1 cd
    /x` waiting to disagree.

    `(` goes with the assignments: a subshell's first word is the command, and a
    `cd` inside one still moves the shell the rest of that subshell runs in. It
    changes nothing for the read-only proof, which refuses a `(` outright before
    this is ever reached.
    """
    segments, current = [], []
    for tok in toks:
        if tok in _OP_TOKENS:
            segments.append(current)
            current = []
        else:
            current.append(tok)
    segments.append(current)
    out = []
    for words in segments:
        # Leading VAR=value assignments are not the command.
        while words and (words[0] == "("
                         or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0])):
            words = words[1:]
        out.append(words)
    return out


def directory_change_basis(command, cwd, watching):
    """Why the payload's working directory is no longer evidence for where this
    command ran - or None when it still is.

    -> a clause for UNPROVEN_TEMPLATE's second slot, or None

    `_config.command_tree` asks git which tree the command ran in, FROM THE
    PAYLOAD'S cwd - and that field is the SESSION's directory, not the shell's. The
    two agree for a session that sits in a worktree the whole time.
    They come apart for a session that only VISITS one:
    `cd <worktree> && <writer>` leaves the payload naming the tree the session
    started in, `command_tree` matches it against the watched tree, and the
    equal-path short circuit answers "watched" without asking git anything. The
    watched tree's dirt is then handed to a command that never touched it.

    That shape is not exotic here. An agent's Bash calls each start in the
    session's directory - the harness resets the shell between them - so every
    command an agent runs in a phase worktree carries a `cd` in front of it, and
    the payload never learns.

    WHAT THIS RETURNS IS A WITHDRAWAL, NOT A NEW CLAIM, and the asymmetry is the
    design. It never says the command wrote somewhere; it says this guard cannot
    place the command, so the authorship half of the notice comes off while the
    finding stays. Reading a destination out of the command text to ACCUSE
    somebody would be the same raw-string guessing `_tokenize` exists to replace;
    reading it to stop accusing costs nothing if it is wrong.

    So the claim survives only on positive evidence that the shell stayed put:
    every directory change in the command names a literal path that lands inside
    the watched tree. A change whose target the payload cannot resolve - an
    expansion, a substitution, a bare `cd`, a `popd` - is not guessed at.
    """
    toks = _tokenize((command or "").strip())
    if not toks:
        return None
    for words in _segments(toks):
        if not words or words[0] not in _DIR_CHANGE_CMDS:
            continue
        args = [w for w in words[1:] if not w.startswith("-")]
        if len(args) != 1 or not _config.resolvable_destination(args[0]):
            return ("the command moved the shell with `%s` and this guard cannot "
                    "tell where to, so it cannot place the command in a working "
                    "tree at all; what is dirty in the tree it watches belongs to "
                    "whoever is working there" % words[0])
        dest = os.path.realpath(os.path.join(str(cwd or "."), args[0]))
        if not _config.within_root(watching, dest):
            return ("the command moved the shell to %s, which is not the tree "
                    "this guard watches, so what is dirty here belongs to "
                    "whoever is working in this tree" % dest)
    return None


# The redirections that name a file to WRITE. `<`, `<<`, `<&` read; `>&` duplicates
# a descriptor; `_drop_harmless_redirects` has already removed the ones aimed at
# /dev/null and at a descriptor, so what survives here names a path.
_WRITE_REDIRECTS = frozenset((">", ">>", ">|"))


def _statement_targets(toks):
    """(how it was spelled, the path it names) for every WRITE this argv performs.

    Three grammars, and they are `guard-secrets-read`'s three: a redirect, `tee`,
    and `sed -i`. Read off TOKENS, which is what makes this a different act from
    the raw-string inference that once called `grep -n "cost > 5"` a redirect - a
    `>` inside a quoted pattern is one token with the pattern, never an operator.
    """
    out = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        if tok in _WRITE_REDIRECTS and i + 1 < len(toks):
            target = toks[i + 1]
            if target and not target.isdigit():
                out.append((tok, target, None, None))
            i += 2
            continue
        i += 1
    for words in _segments(toks):
        if not words:
            continue
        if words[0] != "tee":
            # `cp`, `mv`, `ln` and `install` put their bytes where `_config`'s one
            # reader says, past wrappers and value-taking options; a tee keeps
            # its own spelling below.
            rest, _candidates = _config.program_candidates(words)
            how = _config.program_name(rest[0]) if rest else "copy"
            # AFTER THE COPY, THE DISK NO LONGER SAYS WHAT IT SAID BEFORE IT.
            # The plan gate read this command against the disk as it stood; a
            # whole copy onto `lib/` that CREATED `lib` landed as `lib`, while
            # the disk now holds `lib` and the slash alone reads as inside it.
            # Each landing the words give is paired with the one where no
            # operand pre-existed; `writing_statement` takes the second only
            # when the first is not on the disk, so a copy into a directory
            # that was already there never claims a peer's file beside it.
            primary = _config.copy_destinations(words) or []
            created = _config.copy_destinations(
                words, is_dir=lambda _word: False) or []
            paired = len(primary) == len(created)
            for at, dest in enumerate(primary):
                alt = created[at] if paired and created[at] != dest else None
                out.append((how, dest, alt, rest))
        if words[0] == "tee":
            out.extend(("tee", w, None, None) for w in words[1:]
                       if not w.startswith("-"))
        elif words[0] == "sed" and any(_write_flag(w) for w in words[1:]):
            # The script is an argument too, so the LAST non-option word is the
            # file: `sed -i 's/a/b/' src/x.ts`. Taking every one of them would
            # report the expression as a path.
            files = [w for w in words[1:] if not w.startswith("-")]
            if len(files) > 1:
                out.append(("sed -i", files[-1], None, None))
    return out


def _copy_source_holds(words, cwd, sub):
    """Could the copy spelled by `words` have written `sub` under its
    destination directory? A source directory still on the disk holds the same
    relative path, or a source file has that name; a command with no copy words
    (a redirect, a tee) or whose sources are gone (`mv`) is not second-guessed.
    A file a peer wrote beside the copy's own in a directory that already
    existed is therefore never named as this copy's."""
    if not words:
        return True
    operands = [w for w in words[1:] if not w.startswith("-")][:-1]
    seen = False
    for source in operands:
        try:
            placed = os.path.join(str(cwd or "."), source.rstrip("/\\") or source)
            if os.path.isdir(placed):
                seen = True
                if os.path.exists(os.path.join(placed, sub)):
                    return True
            elif os.path.isfile(placed):
                seen = True
                if os.path.basename(placed) == sub:
                    return True
        except Exception:
            return True
    return not seen


def _landing(target, alt, cwd):
    """The word a copy's file really landed under: `target` as the words read
    it, or - when that path is not on the disk and the landing where no operand
    pre-existed is - that one, which is the copy having created its own
    destination. Any other statement has no `alt` and keeps its word."""
    if not alt:
        return target
    try:
        here = os.path.join(str(cwd or "."), target)
        there = os.path.join(str(cwd or "."), alt)
        if not os.path.exists(here) and os.path.exists(there):
            return alt
    except Exception:
        pass
    return target


def writing_statement(command, cwd, watching, rel):
    """How this command's own text says it wrote `rel` - or None when it does not.

    -> a phrase for `NAMED_TEMPLATE`, naming the write form and the path as typed

    THE SUSPECT IN HAND. Everything else in this file answers "could somebody else
    have written this", and when one of those answers is yes the authorship claim
    comes off - correctly, because "new since my last look" was never the same
    claim as "written by this command". But a command that spells its own
    destination has already answered the question, and the withdrawal was being
    applied to it anyway: a `sed -i` naming a file, beside a background job this
    session happened to launch, produced a notice saying this guard cannot say the
    command wrote it. Naming an innocent explanation while the guilty statement is
    quoted in the payload is how a guard earns a reputation for guessing.

    READING A DESTINATION TO ACCUSE IS NOT WHAT THIS DOES, which is the line
    `directory_change_basis` draws and this one stays on the right side of. The
    finding is already being reported - the file is dirty, uncovered, and nobody
    else has claimed it. What is read here is which STATEMENT to name, and it is
    read from tokens, and the caller asks it only when the shell's location is
    established. A wrong answer therefore costs a phrase, never a finding that
    would not otherwise have been made.

    `cwd` IS THE SESSION'S DIRECTORY, which is the same limit every other reader
    of it has: a command that walks somewhere else first is refused this claim by
    the caller, because `directory_change_basis` has already withdrawn it.
    """
    toks = _tokenize((command or "").strip())
    if not toks:
        return None
    # BOTH SIDES RESOLVED BEFORE THEY ARE COMPARED, and the relpath is taken
    # against the resolved root. `within_root` resolves for its own answer, but
    # `rel_path` does not, so a tree reached through a symlink (/tmp on macOS,
    # a checkout symlinked into place) produced a rel full of `..` that equals no
    # `git status` line - the claim would then simply never be made, which is the
    # failure that looks like the feature never landed.
    try:
        base = os.path.realpath(str(watching))
    except Exception:
        return None
    for how, target, alt, words in _statement_targets(
            _drop_harmless_redirects(toks)):
        target = _landing(target, alt, cwd)
        if not _config.resolvable_destination(target):
            continue
        try:
            dest = os.path.realpath(os.path.join(str(cwd or "."), target))
        except Exception:
            continue
        if not _config.within_root(base, dest):
            continue
        dest_rel = _config.rel_path(base, dest)
        # A copy INTO a directory lands at `<dir>/<name>`, so a destination
        # that is a directory names every path under it.
        if dest_rel != rel and not (os.path.isdir(dest)
                                    and rel.startswith(dest_rel + "/")
                                    and _copy_source_holds(
                                        words, cwd, rel[len(dest_rel) + 1:])):
            continue
        return "the command's own `%s %s`" % (how, target)
    return None


def _command_is_read_only(command):
    """Can this shell command be proven unable to write? Default: NO.

    The guard used to decide from the TREE alone - it diffed
    `git status --porcelain` against its own last snapshot and attributed anything
    new to whatever Bash command ran next. With a second session working in the
    same checkout, "new" routinely means "somebody else wrote it", and the blame
    landed on a command that only read. Reported twice in one session, both times
    for a pure `git ls-files` + `grep`, and both times about a file another session
    had just created.
    
    The evidence has to be bound to the OPERATION, and this hook already had the
    operation in hand: `tool_input.command` was being read for the Edit branch and
    ignored for the Bash one. So this only ever REMOVES an attribution, and only
    when the command provably cannot write - an unrecognised command is still
    watched exactly as before.

    TOKENIZING FIRST IS WHAT MAKES THIS RELIABLE. Every check used to read the raw
    string, so a shell metacharacter inside a quoted SEARCH PATTERN was taken for
    shell syntax and the most ordinary command in this repo - grepping its own
    source for punctuation - was called a writer. `_tokenize` is the fix, and
    everything after it asks its questions of tokens.
    """
    toks = _tokenize((command or "").strip())
    if not toks:
        return False              # empty, or unparseable: both stay watched
    return _tokens_are_read_only(toks)


def _tokens_are_read_only(toks):
    """The proof itself, over shell TOKENS.

    Separate from `_command_is_read_only` so `-exec` and `xargs` can recurse on
    the argv they already hold instead of joining it back into a string and
    re-splitting it — a round trip that loses exactly the quoting `_tokenize`
    exists to preserve.
    """
    toks = _drop_harmless_redirects(toks)
    for tok in toks:
        if tok in _REDIRECT_TOKENS or tok in _SUBST_TOKENS:
            return False
    # BEFORE the operator split, because a clause's `\;` terminator arrives as a
    # bare `;` and would otherwise be read as the end of the command.
    clauses, toks = _split_exec_clauses(toks)
    for argv in clauses:
        if not argv or not _tokens_are_read_only(argv):
            return False
    segments = _segments(toks)
    if not any(segments):
        return False
    for words in segments:
        if not words:
            return False
        name = os.path.basename(words[0])
        if name not in _READ_ONLY_CMDS:
            return False
        rest = words[1:]
        if name == "git":
            subs = [w for w in rest if not w.startswith("-")]
            if not subs or subs[0] in _GIT_WRITES:
                return False
        if name == "tee":
            return False          # tee's whole purpose is a destination
        if name == "xargs":
            argv = _xargs_command(rest)
            if not argv or not _tokens_are_read_only(argv):
                return False
        for flag in rest:
            if _write_flag(flag):
                return False
    return True


# --- state --------------------------------------------------------------------
# PUBLIC because they are READ FROM OUTSIDE this file. `/audit:doctor` dates the
# copy that wrote a state file here by which of `default_state()`'s keys the file
# carries - the same evidence that identified a stale cached copy by hand,
# mechanised - and it tells a session slot from a plugin sidecar by these two
# name templates. A hand-written list over there would be a second statement of
# this file's shape, drifting the first time a key is added here.
STATE_FILE = _config.BASH_WRITES_STATE_FILE


def default_state():
    """The state a session slot holds before anything has happened - and
    therefore the exact key set `_save_state` writes, every time."""
    return {"toolEdited": [], "seenDirty": [], "warned": [], "baselined": False,
            "gitTimeout": False, "otherTrees": [], "bgLaunches": [],
            "agents": {}, "agentSeq": 0, "agentsAt": {}, "outOfScope": [],
            "checkoutTop": {}}


def _state_file(state_dir, session_id):
    return state_dir / (STATE_FILE % session_id)


def _load_state(state_dir, session_id):
    try:
        with open(_state_file(state_dir, session_id), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return {"toolEdited": list(data.get("toolEdited") or []),
                    "seenDirty": list(data.get("seenDirty") or []),
                    "warned": list(data.get("warned") or []),
                    "baselined": bool(data.get("baselined")),
                    "gitTimeout": bool(data.get("gitTimeout")),
                    "otherTrees": list(data.get("otherTrees") or []),
                    "bgLaunches": list(data.get("bgLaunches") or []),
                    "agents": dict(data.get("agents") or {}),
                    # Absent in a slot an older copy wrote, and 0 is the reading
                    # that says so: no position has been issued in this file yet,
                    # which is what `_sequenced` migrates on.
                    "agentSeq": int(data.get("agentSeq") or 0),
                    # Absent in a slot an older copy wrote, and an empty map is
                    # the reading that says so: no writer has a look of its own
                    # yet, so each falls back to the session's mtime on its first
                    # pass exactly as it always did.
                    "agentsAt": dict(data.get("agentsAt") or {}),
                    # Absent in a slot an older copy wrote: nothing was refused
                    # out of scope yet. `_config.out_of_scope_record` reads this
                    # key for the task commit's attempt check.
                    "outOfScope": list(data.get("outOfScope") or []),
                    # Absent in a slot an older copy wrote: the checkout's top
                    # has not been asked yet, and `_checkout_top` asks it once.
                    "checkoutTop": dict(data.get("checkoutTop") or {})}
    except Exception:
        pass
    return default_state()


def _save_state(state_dir, session_id, state):
    try:
        _config.ensure_local_dir(state_dir)
        with open(_state_file(state_dir, session_id), "w", encoding="utf-8",
                  newline="\n") as fh:
            json.dump(state, fh)
    except Exception:
        pass


def _sidecar_rels(state_dir, key):
    """The rels ONE plugin sidecar names, or an empty set on any miss.

    Empty is the honest answer to every failure here: a missing slot means that
    writer appended nothing, which is the ordinary state."""
    try:
        with open(state_dir / (PLUGIN_SIDECAR % key), "r", encoding="utf-8") as fh:
            obj = json.load(fh)
        wrote = obj.get("pluginWrote") if isinstance(obj, dict) else None
        return {str(x) for x in wrote} if isinstance(wrote, list) else set()
    except Exception:
        return set()


def _plugin_wrote(state_dir, session_id):
    """Journal files the PLUGIN ITSELF appended to, from every writer that can
    leave a claim here.

    Written by journal-writes.py after each successful append, as
    `<stateDir>/bash-writes-plugin-<sid>.json` `{"pluginWrote": [rel, ...]}`.
    Read-only here, and that is load-bearing: hooks registered on the same
    event run in PARALLEL, so each sidecar has exactly one writer (the hook
    that made the journal write) and this one only ever looks.

    MORE THAN ONE SLOT, AND NOT EVERY SLOT IN THE DIRECTORY. The tuple below is
    the list, and it is deliberately not counted in prose: it grew once already,
    and a sentence counting it would have been wrong from that day.

    The panel server is a detached process this plugin launched, and it writes
    the journal too -- so its appends were reported as this session's shell
    writes, with a clean chain behind them and nothing but a manual check to say
    so. It cannot use the session's slot: the session did not write those
    rows. It gets a fixed key of its own, because a panel is one per project
    (`panel-server` refuses a second) and a per-process key would fragment the
    claim exactly as it fragmented the journal.

    THE PLUGIN'S CLI SCRIPTS ARE A WRITER OF THEIR OWN, and they were the one this
    guard went on flagging: `commit-task-work.py --state` appends a row, the
    journal file goes dirty, and the next Bash command drew the notice about a
    write the plugin had just made -- with `audit-journal.py verify` reporting
    the chain clean behind it. A script run from Bash is handed no session id, so
    it cannot use the session's slot either; it files under `CLI_WRITER` and
    `_journal_io.append_from_cli` is the one place that does it.

    A PEER SESSION'S SLOT IS DELIBERATELY NOT READ. `test_guard_bash_writes`'s k2
    is the reason: a journal write nothing claims is the `sed`-shaped write this
    guard exists for, and honouring another session's claim would let a real
    tampering pass whenever that session had ever appended to the same file."""
    sid = _SAFE_SID.sub("-", str(session_id or "")).strip("-.")
    sid = (sid or "no-session")[:40]
    out = set()
    for key in (sid, PANEL_WRITER, CLI_WRITER):
        out |= _sidecar_rels(state_dir, key)
    return out


_BG_LAUNCH_CAP = 20


def _now():
    """Wall clock, as its own function so a case can hand in a fixed one.

    `time` is a builtin C module, so this costs the hook import budget nothing
    measurable — re-derive with `tools/bench-hooks.py` rather than trusting that.
    """
    import time
    return time.time()


def record_background_launch(state, tool_input, now):
    """Note a detached Bash launch this session made, if it could write.

    -> the row it appended, or None

    THE ROW IS RETURNED RATHER THAN A FLAG because the caller has to be able to
    leave it out of its own verdict: a launch made by THIS call is not somebody
    else's explanation for what this call did (see `background_basis`).

    THE BLIND SPOT THIS CLOSES is the mirror of the one `_other_sessions` names, and
    it is invisible to that function by construction: a background job belongs to
    THIS session, so there is no sibling state file to claim its writes and
    `_other_sessions` skips `mine` on purpose. PostToolUse fires when the job is
    LAUNCHED, minutes before it writes, so the dirt lands inside a later pass's
    window and the blame goes to whatever foreground command ran next. Observed
    twice in one session, both times on a read in a different repository, while
    `tools/prove-gates.py` mutated this one in the background.

    ONLY A PROGRAM NAME IS KEPT, never the command text. `_journal_io` settled this
    for the same channel one file over (CWE-532): a command line carries
    paths, hostnames and occasionally a token, and this state file is not a place a
    redactor reaches. The first token answers the only question the verdict asks.

    WHERE `run_in_background` COMES FROM, AND WHAT IS STILL UNPROVEN ABOUT IT. It
    rides in `tool_input` beside `command` and `timeout` - read off a real session
    transcript on 2026-08-26 rather than assumed, since this whole branch is dead if
    the key arrives somewhere else. What that does NOT establish is delivery: the
    hooks that fire in a session come from the INSTALLED plugin, and this repo's
    marketplace entry is a `github` source, so a working-tree edit is not live and
    the end-to-end path could not be exercised here. The cases below drive `decide`
    with the transcript's shape, which is the strongest proof available without
    publishing. To close it after a release: reinstall, `/reload-plugins`, launch one
    backgrounded writer, and read `bgLaunches` out of this session's state file. If
    it is empty, the key does not survive the hook boundary and this branch is inert
    - which would be a finding, not a mystery.

    NOT BOUNDED BY `timeout`, WHICH WAS MEASURED RATHER THAN ASSUMED. The obvious
    window is the `timeout` the launch carries, and it does not hold: on 2026-08-26
    a background `prove-gates.py` launched with `timeout: 600000` ran 627 seconds and
    completed normally. A background job outlives its timeout, so a window closed on
    it would go quiet exactly while the job was still writing. There is no hook when
    a background job ends, so no honest end exists - which is why the launches are
    reported with their age and never silently expired.
    """
    if not isinstance(tool_input, dict) or not tool_input.get("run_in_background"):
        return None
    command = tool_input.get("command") or ""
    if _command_is_read_only(command):
        return None               # it cannot write later either
    toks = _tokenize(command.strip()) or []
    program = toks[0] if toks else "?"
    row = {"program": program, "at": now}
    state["bgLaunches"] = (list(state.get("bgLaunches") or [])
                           + [row])[-_BG_LAUNCH_CAP:]
    return row


def background_basis(state, now, own=None):
    """The clause naming this session's unaccounted background jobs, or None.

    AGE IS IN IT BECAUSE NOTHING CAN REPORT COMPLETION. A bare count reads as "a job
    is running"; a count with an age lets the reader answer that themselves, which is
    the only version of the claim that is true. Ages are rendered whole-minute and
    the oldest is named, so a launch from an hour ago is visibly not an explanation.

    `own` IS THIS CALL'S OWN LAUNCH, AND IT IS NOT AN ALIBI FOR THIS CALL. The
    launch is recorded before the tree is diffed - it must be, because what it
    explains is a LATER pass's dirt - and the same record was then read back into
    this pass's verdict. A command that backgrounds a writer was therefore told
    that a background job "cannot be ruled out", naming the job it had itself just
    started, freshly launched, as the reason its own writes could not be attributed
    to it. That is naming a suspect while holding the one in hand, and a guard that
    does it teaches the reader it guesses. Excluded by identity rather than by age:
    a clock comparison would answer by timer granularity, which this file has
    already been bitten by once.
    """
    launches = [row for row in (state.get("bgLaunches") or [])
                if own is None or row is not own]
    if not launches:
        return None
    ages = sorted(max(0, int(now - float(row.get("at") or now))) for row in launches)
    programs = sorted(set(str(row.get("program") or "?") for row in launches))
    return ("%d background job(s) this session launched (%s) are unaccounted for - "
            "no hook fires when one ends, so they cannot be ruled out; newest "
            "launched %dm ago, oldest %dm"
            % (len(launches), ", ".join(programs[:4]),
               ages[0] // 60, ages[-1] // 60))


# --- the writers inside one session ------------------------------------------
# The name the main agent is recorded under. `_config` owns the word, the probe
# behind it and the sanitiser, because the journal row and this state map have to
# spell one writer one way or a reader joining them sees two. The local name stays
# because this file's map and its messages are about WRITERS, and the main agent
# is one of them.
MAIN_WRITER = _config.MAIN_AGENT
_AGENT_CAP = 20
# How many peer names one clause spells out before it says how many it left. The
# clause is injected into a model's context beside two other clauses, so the whole
# map is not what a reader needs - but a count with no remainder beside it is the
# defect `_output.truncated_evidence_violations` exists for.
_PEERS_SHOWN = 4


def writer_id(data):
    """Which WRITER inside this session made this tool call.

    -> `_config.agent_of`: the payload's `agent_id`, sanitised, or `MAIN_WRITER`
       when there is none - or the session word of a runner-started writer or
       reviewer session, whose payload has no `agent_id` either

    THE SESSION IS NOT THE WRITER. The state file is
    named `bash-writes-<session_id>.json` and every agent of one session shares
    that id, so `_other_sessions` - which separates SESSIONS by their separate
    files - is blind to two agents of one by construction: a peer agent has no
    sibling file to be claimed or counted active in, and the plain authorship
    claim goes to whichever agent's command ran next.

    Sanitised because the value is quoted back into a message this hook injects
    into the model's context, and a payload field is not a place to trust.
    """
    return _config.agent_of(data)


def _sequenced(state):
    """`agents` as pass POSITIONS, renumbering a map a clock-stamping build left.

    A slot written before positions existed maps each writer to an epoch, which is
    a vastly larger number than any position this file will ever issue - so a
    session LIVE ACROSS AN UPGRADE would compare a fresh position against one, and
    the comparison would answer by which build wrote the value rather than by who
    acted first. One direction of that loses a withdrawal, which this file can
    live with; the other NAMES A PEER THAT DID NOTHING, which is the over-fire
    the whole withdrawal is guarded against. So the old values are not compared
    with new ones at all: they are renumbered by their own order, which is the
    one thing they were reliably good for.

    "No position has ever been issued here" is what `agentSeq` of 0 says, and a
    fresh session reaches this with an empty map, where renumbering is a no-op.
    """
    agents = dict(state.get("agents") or {})
    if int(state.get("agentSeq") or 0) or not agents:
        return agents
    ordered = sorted(agents.items(), key=_position_of)
    return dict((ident, pos) for pos, (ident, _was) in enumerate(ordered, 1))


def record_agent_pass(state, writer):
    """Stamp this writer's pass with its POSITION in this session's pass order.

    -> its PREVIOUS position, or None if it has none

    A SEQUENCE, NOT A CLOCK, AND THAT IS THE WHOLE OF THE REPAIR. The question
    every reader of this map asks - "did that writer act between my previous look
    and this one" - is an ORDERING question, and the passes being ordered all go
    through this one file, so the file can answer it exactly. It used to be
    answered with `time.time()`, and the answer was then a property of the
    platform's timer: on windows that clock is `GetSystemTimeAsFileTime`, which
    advances on the system tick rather than continuously, so consecutive passes
    of one session landed on the SAME value and `peer > since` was false for a
    peer that had plainly acted. That made the withdrawal fire or not fire by
    scheduling - it held on a slow machine and dropped on a fast one - which is
    worse than a rule that is simply wrong, because it cannot be reproduced.

    THE CLOCK IS NOT REPLACED EVERYWHERE, ONLY WHERE ORDER IS THE QUESTION.
    `background_basis` renders an AGE in whole minutes, which is a duration and
    wants a clock; `_other_sessions` orders events across SEPARATE files written
    by separate processes, where no counter can reach and the filesystem's mtime
    is the only shared answer - and it already treats a tie as outside the window
    for exactly the reason above. This map is the one place where every writer
    being ordered shares a single file, so it is the one place that can be exact.

    The previous position is returned rather than left in the map because the map
    is where it is about to be overwritten: "when did I last look at this tree" is
    the far end of the window everything below became dirty in, and this pass is
    the near end. `_state_mtime` cannot answer it once a session has more than one
    writer - every agent's pass rewrites the one file, so the mtime says when
    ANYBODY last looked.

    The next position is taken from the map as well as from `agentSeq` so the two
    cannot drift into disagreeing: whatever a renumbering or a hand-edited file
    left behind, the position issued here is above all of it.

    Capped like `bgLaunches`, keeping the highest positions, which is exactly the
    writers that passed most recently: a long session spawns agents without limit,
    and an agent that finished long ago is the one whose position is worth least.
    Dropping one can only take evidence away, never manufacture it - the direction
    that leaves the guard its voice.
    """
    agents = _sequenced(state)
    prev = agents.get(writer)
    seq = max([int(state.get("agentSeq") or 0)]
              + [_position_of(item) for item in agents.items()]) + 1
    agents[writer] = seq
    if len(agents) > _AGENT_CAP:
        newest = sorted(agents.items(), key=_position_of)[-_AGENT_CAP:]
        agents = dict(newest)
    state["agents"] = agents
    state["agentSeq"] = seq
    return prev if isinstance(prev, (int, float)) else None


def session_look_floor(state):
    """The EARLIEST look any writer of this session recorded, or None.

    The middle rung of the fallback below `record_agent_look`. A writer with no
    look of its own has been in this checkout at most as long as its session has,
    so the session's earliest recorded look is an honest bound on it - wider than a
    look of its own, which errs toward honouring a sibling's claim, and still
    BOUNDED, so a genuinely stale claim stays outside it.

    The rung it replaces is the shared file's mtime, and that is the whole point:
    the mtime is moved by every agent's pass.
    """
    stamps = [v for v in (state.get("agentsAt") or {}).values()
              if isinstance(v, (int, float)) and v > 0]
    return min(stamps) if stamps else None


def record_agent_look(state, writer, stamp):
    """Stamp when THIS writer last looked at the tree. Returns the previous stamp.

    THIS IS THE RESIDUE THAT GIVING EVERY WRITER A POSITION COULD NOT REACH.
    `record_agent_pass` above gave every writer a POSITION of its own, which is what `peer_agent_basis`
    needs — an ordering question, answered exactly by one shared file. But
    `_other_sessions` asks a different question of a different population: did a
    SIBLING SESSION act inside my window, decided by comparing that session's file
    mtime against `since`. A position cannot be compared with an mtime, so `since`
    was still the SHARED state file's mtime — and every agent of this session
    rewrites that file, so one agent's pass moved the boundary for all of them.

    Measured both ways: with no peer-agent pass in between, a
    peer session's claim is honoured and the path stays silent; with one agent pass
    in between, the same claim falls outside the window and the path is reported.
    The cost is noise rather than a false accusation — the per-writer authorship
    withdrawal above still comes off — but it is noise that arrives by scheduling,
    which is the kind nobody can reproduce.

    A SEPARATE MAP, NOT A SECOND FIELD IN `agents`. That map holds positions and, on
    a file an older build wrote, epochs — `_sequenced` exists entirely to renumber
    those. Putting a clock back into it would resurrect exactly the ambiguity that
    function was written to end. `agentsAt` is absent in every older file, and
    absent means "this writer has no look of its own yet", which the caller answers
    with the session's mtime — the previous behaviour, kept for the one case where
    it was never wrong.

    Capped like `agents`, keeping the most RECENT stamps: the writers whose windows
    are still being asked about. Dropping one costs a per-writer bound and falls
    back to the shared one, which is the direction that was already being lived
    with rather than a new failure.
    """
    looks = dict(state.get("agentsAt") or {})
    prev = looks.get(writer)
    # A NON-POSITIVE STAMP IS NOT A LOOK AND IS NOT STORED. `_state_mtime` answers
    # 0.0 before the file exists, which is the very first pass of a session - and
    # storing that would hand the next pass a window starting at the epoch.
    # Unbounded means every sibling claim is honoured and the guard goes silent for
    # the rest of the session; measured exactly that way while this was written,
    # with `ex2`, `cd2` and `bg10` all turning from warn to silent on one line.
    if isinstance(stamp, (int, float)) and stamp > 0:
        looks[writer] = stamp
    if len(looks) > _AGENT_CAP:
        newest = sorted(looks.items(),
                        key=lambda kv: kv[1] if isinstance(kv[1], (int, float))
                        else 0.0)[-_AGENT_CAP:]
        looks = dict(newest)
    state["agentsAt"] = looks
    if isinstance(prev, (int, float)) and prev > 0:
        return prev
    return None


def _position_of(item):
    """The position half of an `agents` item, for sorting. Never raises.

    Tolerates a float because a slot an older copy wrote holds epochs until
    `_sequenced` has renumbered it, and sorting is what that renumbering is by.
    """
    return item[1] if isinstance(item[1], (int, float)) else 0.0


def peer_agent_basis(state, writer, since):
    """The clause naming OTHER agents of this session that acted in the window,
    or None when this writer was alone in it.

    A WITHDRAWAL, NOT A NEW CLAIM - the shape `directory_change_basis` and
    `background_basis` already set. It never says a peer agent wrote anything: it
    says another writer was acting in this checkout inside the window these paths
    became dirty in, and that this guard cannot tell which of them wrote them,
    because every agent of one session writes to one state file. The finding is
    still reported; only the authorship half comes off.

    `since` is this writer's OWN previous POSITION, so the question asked of a peer
    is the one `_other_sessions` asks of a sibling session: did it act between my
    previous look at the tree and this one. A peer whose last pass predates that is
    outside the window and is not named - the direction that leaves the guard its
    voice.

    STRICTLY GREATER, AND THE BOUNDARY IS THE POINT. A peer sitting exactly ON my
    previous position did not act after it, so counting it would withdraw the claim
    on the strength of a pass that had already happened when I last looked. Under
    positions that boundary is reachable only through the residual below, and it is
    the same tie `_other_sessions` resolves the same way and for the same reason.

    `since` of None is a writer that has never looked at this tree before, and the
    window it cannot bound is unbounded: every agent recorded here acted since a
    look that never happened. That reads as over-withdrawal and is the honest
    answer - an agent's first watched command has no previous snapshot of its own
    to have seen the tree clean in.

    KNOWN RESIDUAL, UNCHANGED BY THE MOVE TO POSITIONS AND NOT CLAIMED TO BE: the
    one file has concurrent writers, so two passes that overlap can both read the
    same highest position and both issue the one after it. The writer whose write
    lost then holds a position its peer also holds, and neither is inside the
    other's window until its next pass. That loses a withdrawal, never invents one -
    the same direction, and the same size, as the last-write-wins residual the
    clock had. What the positions remove is the case where NOTHING overlapped and
    the answer still came out wrong.
    """
    peers = []
    for ident, stamp in (state.get("agents") or {}).items():
        if str(ident) == str(writer) or not isinstance(stamp, (int, float)):
            continue
        if since is None or stamp > since:
            peers.append(str(ident))
    if not peers:
        return None
    # The count and the names it is a count OF, with the remainder stated when the
    # list is cut - `_output.truncated_evidence_violations` reads exactly that
    # shape, and a hook may not import `some_of()` to get it for free.
    peers = sorted(peers)
    return ("%d other agent(s) of this session (%s) ran tool calls in this "
            "checkout inside the same window, and every agent of one session "
            "writes to the SAME state file - so nothing on disk can name which "
            "of them wrote these paths"
            % (len(peers),
               ", ".join(peers[:_PEERS_SHOWN])
               + ("" if len(peers) <= _PEERS_SHOWN
                  else " and %d more" % (len(peers) - _PEERS_SHOWN))))


def _state_mtime(state_dir, session_id):
    """When this session last wrote its state — one end of the window a pass
    covers. 0.0 when there is no file yet, which only happens before the
    baseline pass has run."""
    try:
        return os.path.getmtime(str(_state_file(state_dir, session_id)))
    except OSError:
        return 0.0


def _other_sessions(state_dir, session_id, since):
    """What the OTHER sessions in this checkout did inside this pass's window.

    -> {"claimed": {rel: sid}, "active": [sid...]}

    Parallel phases through worktrees are an advertised feature, so more than one
    writer in a tree is the normal case, not the edge one. This hook was deciding
    authorship from the TREE alone — anything new since its own snapshot belonged
    to whatever Bash command ran next — and the evidence that says otherwise was
    already on disk, unread: each session keeps its own `bash-writes-<sid>.json`,
    and `toolEdited` in it names the files that session put through the gated
    edit tools.

    `active` is bound to the WINDOW, not to a timeout: a sibling state file is
    rewritten on every tool call of its session, so a file touched after `since`
    means that session acted between this session's previous look at the tree and
    this one — exactly the interval the new dirt appeared in. An equal timestamp
    counts as OUTSIDE the window: on a filesystem with coarse mtimes the tie
    should leave the guard its voice rather than silence it.

    `seenDirty` is deliberately not a claim. Every session records every dirty
    path it SEES, so reading that as authorship would let two sessions exonerate
    each other for a file neither of them wrote. `warned` is a claim in the weaker
    sense that matters here: that session has already been told about the path, so
    repeating it is noise at best and a second wrong accusation at worst.

    KNOWN RESIDUAL, because a guard that hides its blind spot is worse than one
    that names it: a sibling state file is only rewritten when a hook fires for
    that session, so a session that spends the whole window inside ONE long tool
    call is invisible here, and its writes still reach the plain claim. The lock
    would close that case — a phase running in parallel holds one, and it carries
    a sessionId and a liveness verdict — but it names the holder of a MANIFEST
    path rather than the author of a source file, `manifest_lock_conflict()`
    already reads it for the paths it does govern, and reading it here would cost
    every warning a lock-directory scan. Consult it if the residual is ever
    observed rather than reasoned about.
    """
    claimed, active = {}, []
    try:
        names = sorted(os.listdir(str(state_dir)))
    except OSError:
        return {"claimed": claimed, "active": active}
    mine = _state_file(state_dir, session_id).name
    for name in names:
        if name == mine or name.startswith("bash-writes-plugin-"):
            continue
        if not name.startswith("bash-writes-") or not name.endswith(".json"):
            continue
        try:
            if os.path.getmtime(str(state_dir / name)) <= since:
                continue
            with open(str(state_dir / name), "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        sid = name[len("bash-writes-"):-len(".json")]
        active.append(sid)
        for rel in list(data.get("toolEdited") or []) + list(data.get("warned")
                                                             or []):
            claimed.setdefault(str(rel), sid)
    return {"claimed": claimed, "active": sorted(active)}


def _git_dirty(root):
    """(repo-relative dirty/untracked paths, None), or (None, reason) on failure.

    A TUPLE because the two failure modes are not the same event and used to be
    reported as one. Everything funnelled into `return None`, which `decide` read
    as "not a git repo" and answered with silence - so a repository big enough to
    blow the timeout ran with this guard permanently off and was never told. The
    reasons are `"timeout"` (say so, once), `"git-error"` and `"no-repo"`.

    `subprocess` is imported here rather than at module scope: this hook runs on
    the Edit matcher too, and that lane returns at "record" without ever reaching
    git, so the ~6.6 ms was bought for nothing on the more frequent of its two
    lanes.
    """
    import subprocess
    try:
        out = subprocess.run(
            GIT_STATUS_ARGV, cwd=str(root),
            capture_output=True, timeout=5, text=True, encoding="utf-8",
            errors="surrogateescape")
        if out.returncode != 0:
            return (None, "no-repo")
        files = []
        for line in out.stdout.splitlines():
            if len(line) < 4:
                continue
            path = line[3:].strip()
            if " -> " in path:  # rename: "R  old -> new"
                path = path.split(" -> ", 1)[1]
            files.append(path.strip('"').replace("\\", "/"))
        return (files, None)
    except subprocess.TimeoutExpired:
        return (None, "timeout")
    except Exception:
        return (None, "git-error")


def _checkout_top(state, git_root):
    """The checkout's top for `git_root`, asked of git once per session and kept
    in the session's state, so a pass pays a process only the first time. The
    layout of a checkout does not change under a running session.

    When git names no top - a fixture handing `decide` its dirt with no
    repository behind it - the configured root stands in for the top, which is
    the reading the configured root always carried before the pair existed."""
    key = str(git_root)
    cached = state.get("checkoutTop") or {}
    if cached.get("for") == key and cached.get("top"):
        return cached["top"]
    top = _config.checkout_top(git_root)
    if top is None:
        return key
    state["checkoutTop"] = {"for": key, "top": top}
    return top


# --- the free file, measured once it has landed ---------------------------------
def _git_out(git_root, argv):
    """git's stdout as text, or None when it did not answer. Bytes decoded as
    UTF-8 with replacement: the file's content is not this hook's to trust,
    and a legacy console code page must not turn a diff into an exception."""
    import subprocess
    try:
        out = subprocess.run(["git", "--no-optional-locks"] + list(argv),
                             cwd=str(git_root), capture_output=True,
                             timeout=_GIT_TIMEOUT_SECONDS)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", "replace")


def diff_sides(diff):
    """(added text, removed text) out of a `git diff -U0` body. The file
    header's `+++`/`---` lines come before the first hunk and are not content,
    so nothing is read until a hunk opens; `\\ No newline` markers are git's
    and not the file's. Each line keeps its newline so a blank line counts."""
    added, removed, in_hunk = [], [], False
    for line in diff.splitlines():
        if line.startswith("@@"):
            in_hunk = True
        elif not in_hunk:
            continue
        elif line.startswith("+"):
            added.append(line[1:] + "\n")
        elif line.startswith("-"):
            removed.append(line[1:] + "\n")
    return ("".join(added), "".join(removed))


def slot_write_magnitude(git_root, git_rel, path, judge=None):
    """-> (magnitude, what was measured), or (None, why it could not be).

    The change a shell write made to the session's free file, sized by
    `_config.change_magnitude` - the formula require-plan sizes an Edit with -
    so one limit means one thing whichever tool spent the slot. A file git does
    not track is a new file and is measured whole, as a Write's content is; a
    tracked one by what its diff against HEAD adds and removes. HEAD is the
    right base because the file reaches this question only when it was clean at
    the session's previous look, so its diff is the change made since.

    `judge(added, removed)` replaces the sizing formula when a caller wants
    another reading of the same two sides, and what it returns stands where the
    magnitude did: `installer_block_only` passes the installer's own recogniser,
    so the read of a change against HEAD exists once."""
    judge = judge or _config.change_magnitude
    tracked = _git_out(git_root, ["ls-files", "-z", "--", git_rel])
    if tracked is None:
        return (None, "git could not say whether the file is tracked")
    if not tracked:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                body = fh.read()
        except Exception as exc:
            return (None, "the new file could not be read (%s)"
                    % type(exc).__name__)
        return (judge(body, ""), "the new file's whole text")
    diff = _git_out(git_root, ["diff", "--no-color", "--no-ext-diff", "-U0",
                               "HEAD", "--", git_rel])
    if diff is None:
        return (None, "git could not diff the file against HEAD")
    added, removed = diff_sides(diff)
    return (judge(added, removed), "lines added and removed against HEAD")


def installer_block_only(git_root, git_rel, path, manifest_git_rel):
    """True when `.gitattributes`' whole change is the merge-driver installer's
    block being added or removed, and nothing else.

    The block's text is owned by `_merge_install`, which `merge-manifest.py
    install` writes it with; a hook may not import `scripts/`, so it is loaded by
    basename and the comparison is that module's own, never a second copy of the
    lines. Anything this cannot establish - the module missing, git silent, a
    manifest outside the checkout - answers False, so the change is reported."""
    if git_rel != ".gitattributes" or manifest_git_rel is None:
        return False
    mi = _config._load_scripts_module("_merge_install", "_merge_install.py")
    if mi is None:
        return False
    verdict, _what = slot_write_magnitude(
        git_root, git_rel, path,
        judge=lambda added, removed: mi.is_install_block_change(
            added, removed, manifest_git_rel))
    return verdict is True


def _slot_size_item(rel, size, limit):
    """One file of SLOT_SIZE_TEMPLATE: the measured magnitude beside the
    threshold and what was measured - or, when nothing could be measured,
    that, with the reason, rather than a number standing in for one."""
    magnitude, basis = size
    if magnitude is None:
        return ("%s (change magnitude unmeasured: %s; trivialLineThreshold %d)"
                % (rel, basis, limit))
    return ("%s (change magnitude %d > trivialLineThreshold %d, measured as %s)"
            % (rel, magnitude, limit, basis))


# --- who moved the journal: read from the rows -----------------------------------
# A journal file that went dirty with no claim in THIS session's sidecar was
# blamed on the shell command in hand - and the plugin's own writers put files
# there that no sidecar here can name: a peer session's hook (whose sidecar is
# deliberately unread, see `_plugin_wrote`), a plugin script whose `--project`
# resolved another state directory, a merge. The claim is bound to CONTENT
# instead, and each verdict names the evidence it read.
#
# `via` values the plugin's own writers stamp: the journal-writes hook, the
# plugin's CLI scripts, the panel. A row carrying any other label - including
# the free-text one `audit-journal.py append --via` accepts - is not taken for
# the plugin's, and keeps the tamper notice.
PLUGIN_VIAS = ("hook", "cli", "panel")
# How far a row's second-resolution `ts` may sit before this session's previous
# look and still be an append made inside the window, and after now (clocks).
_FRESH_SLACK_SECONDS = 2
_FUTURE_SLACK_SECONDS = 300
_ORIGIN_REFS = ("MERGE_HEAD", "ORIG_HEAD")

PLUGIN_JOURNAL_TEMPLATE = (
    "[bash-write-guard] The audit journal moved while that shell command ran, and "
    "the new rows are the plugin's own: %s. Each one chains onto the file's "
    "committed tail with a hash that verifies, says the plugin wrote it, and is "
    "stamped inside this window - so this is not a shell write into the trail. "
    "`audit-journal.py verify` checks the whole chain."
)
MERGED_JOURNAL_TEMPLATE = (
    "[bash-write-guard] Audit journal file(s) changed, byte-identical to a version "
    "git holds: %s - brought in by the merge (or the reset or rebase that moved "
    "HEAD), not written by this command. `audit-journal.py verify` checks the "
    "chain."
)


def _git_blobs(git_root, specs):
    """{spec: bytes, or None when git says it is missing} for `<rev>:<path>`
    specs, from ONE `git cat-file --batch` - or None when git cannot answer at
    all (no repository, no git, a timeout), which is no evidence either way.

    `subprocess` is imported here for the reason `_git_dirty` gives: this path
    runs only for a journal file that moved, never on the ordinary pass."""
    import subprocess
    try:
        out = subprocess.run(
            ["git", "cat-file", "--batch"], cwd=str(git_root),
            input="".join(sp + "\n" for sp in specs).encode("utf-8"),
            capture_output=True, timeout=_GIT_TIMEOUT_SECONDS)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    data, pos, found = out.stdout, 0, {}
    for spec in specs:
        end = data.find(b"\n", pos)
        if end < 0:
            return None
        header = data[pos:end].decode("utf-8", "replace").split()
        pos = end + 1
        if len(header) == 3 and header[1] == "blob" and header[2].isdigit():
            size = int(header[2])
            found[spec] = data[pos:pos + size]
            pos += size + 1
        else:
            found[spec] = None
    return found


def _ts_epoch(ts):
    """A journal row's stamp as epoch seconds, or None - `_config.ts_epoch`, the
    one reading of that format (the window helper there reads the same rows)."""
    return _config.ts_epoch(ts)


def _plugin_rows_writers(mod, committed, current, basename, since, now):
    """The writers of the rows `current` appends to `committed`, when every one
    of them is the plugin's own - or None.

    The committed bytes must be an untouched PREFIX (an append, not a rewrite);
    each new row must chain onto the one before it - the committed tail's last
    hash, or the file's genesis anchor - with a hash that verifies; its `via`
    must be one of `PLUGIN_VIAS`; and its `ts` must fall inside this pass's
    window. The chain algorithm is `_journal_io`'s own, loaded through
    `_config`, so this cannot come to disagree with `verify` about a row."""
    if mod is None or since is None or not current.startswith(committed):
        return None
    try:
        added, torn = mod.rows_from_text(current[len(committed):].decode("utf-8"))
        old, _torn = mod.rows_from_text(committed.decode("utf-8"))
    except Exception:
        return None
    if torn or not added:
        return None
    prev = old[-1].get("hash") if old else mod.genesis_prev(basename)
    writers = []
    for row in added:
        actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
        stamp = _ts_epoch(row.get("ts"))
        if (row.get("_unparseable") or row.get("prev") != prev
                or mod.row_hash(row) != row.get("hash")
                or actor.get("via") not in PLUGIN_VIAS or stamp is None
                or stamp < since - _FRESH_SLACK_SECONDS
                or stamp > now + _FUTURE_SLACK_SECONDS):
            return None
        prev = row.get("hash")
        who = ("session %s" % actor["sessionId"] if actor.get("sessionId")
               else "writer %s" % (mod.writer_of(basename) or "?"))
        name = "%s via %s" % (who, actor.get("via"))
        if name not in writers:
            writers.append(name)
    return writers


def _fresh_refs(git_root, since):
    """Which of `_ORIGIN_REFS` git moved inside this pass's window - the refs
    whose file in the git dir was written at or after `since`.

    A ref is evidence only for the operation that just wrote it. ORIG_HEAD
    outlives the reset, rebase or merge that set it, so a shell command that
    later restores a journal file to that version - `git show ORIG_HEAD:<f> >
    <f>` - would otherwise be acquitted as git's write. One `rev-parse
    --git-path` names both files in whatever git dir this tree uses (a linked
    worktree has its own); a ref this cannot stat is not fresh."""
    import subprocess
    if since is None:
        return ()
    argv = ["git", "rev-parse"]
    for ref in _ORIGIN_REFS:
        argv += ["--git-path", ref]
    try:
        out = subprocess.run(argv, cwd=str(git_root), capture_output=True,
                             text=True, encoding="utf-8",
                             errors="surrogateescape",
                             timeout=_GIT_TIMEOUT_SECONDS)
    except Exception:
        return ()
    paths = out.stdout.splitlines() if out.returncode == 0 else []
    if len(paths) != len(_ORIGIN_REFS):
        return ()
    fresh = []
    for ref, rel in zip(_ORIGIN_REFS, paths):
        try:
            if os.path.getmtime(os.path.join(str(git_root), rel)) >= \
                    since - _FRESH_SLACK_SECONDS:
                fresh.append(ref)
        except OSError:
            continue
    return tuple(fresh)


def journal_origin(git_root, git_rel, path, since, now):
    """Where a dirty journal file's bytes came from, as far as git and the rows
    can show - ("merge", ref), ("plugin", [writer, ...]) or None.

    None is "nothing shows it", and the caller keeps the tamper notice for it:
    a file git cannot be asked about, bytes matching no version git holds,
    rows that do not all verify. The merge question is asked first because it
    needs no reading of rows at all: bytes equal to the file at MERGE_HEAD or
    ORIG_HEAD are git's write - but only a ref git moved inside this window
    (`_fresh_refs`), and never bytes that are a strict prefix of HEAD's own
    version, which is a trail with committed rows cut off whatever put it
    there."""
    try:
        with open(str(path), "rb") as fh:
            current = fh.read()
    except OSError:
        return None
    specs = ["HEAD:" + git_rel] + ["%s:%s" % (r, git_rel) for r in _ORIGIN_REFS]
    blobs = _git_blobs(git_root, specs)
    if blobs is None:
        return None
    committed = blobs.get(specs[0]) or b""
    truncated = len(current) < len(committed) and committed.startswith(current)
    matching = [ref for ref in _ORIGIN_REFS
                if blobs.get("%s:%s" % (ref, git_rel)) == current]
    if matching and not truncated:
        fresh = _fresh_refs(git_root, since)
        for ref in matching:
            if ref in fresh:
                return ("merge", ref)
    writers = _plugin_rows_writers(
        _config._load_journal_lib(), blobs.get(specs[0]) or b"", current,
        os.path.basename(str(path)), since, now)
    return ("plugin", writers) if writers else None


# --- decision -----------------------------------------------------------------
def decide(data, *, cfg=None, state_dir=None, dirty=None):
    """Returns ("record"|"warn"|"silent", detail). `dirty` is injectable for
    --selftest; real runs read `git status --porcelain`."""
    tool = data.get("tool_name", "")
    if tool not in _EDIT_TOOLS + ("Bash",):
        return ("silent", "unknown tool")

    # One tree is watched, and it is the project's: every rel in this state
    # file is a path in it, and a command from another tree is declined below.
    home = _config.tree_for(data, _config.PROJECT_ONLY, cfg)
    root, cfg = home["project"], home["cfg"]
    if not _config.bash_write_check_enabled(cfg):
        return ("silent", "disabled")

    sd = state_dir if state_dir is not None else _config.state_dir(root, cfg)
    session_id = str(data.get("session_id", "") or "no-session")
    state = _load_state(sd, session_id)

    # WHICH WRITER INSIDE THE SESSION, given its POSITION in this session's pass
    # order before either branch runs and read back as `since_writer` - this
    # writer's PREVIOUS look at the tree. `now` is not passed: a position is not a
    # time, and the clock below serves `bgLaunches`, whose question is an age. Both
    # branches stamp because both prove the same thing: an agent that spent the
    # window in the edit tools is as live as one that spent it in the shell, and
    # the shell write nobody can account for is the one its `toolEdited` rows do
    # not name. The map is written but never SAVED here; every path below that
    # persists anything saves it with the rest of the state.
    now = _now()
    writer = writer_id(data)
    since_writer = record_agent_pass(state, writer)
    # ...and the same pass stamped for the one question a position cannot answer:
    # `_other_sessions` compares against sibling state files' MTIMES, so the stamp
    # has to be comparable with those.
    #
    # THE STAMP IS THE FILE'S MTIME, NOT `_now()`, and the reason is measured
    # rather than aesthetic. The far end this is compared against is a SIBLING
    # STATE FILE'S MTIME, so reading the same clock removes a cross-clock
    # comparison entirely. `_now()` was tried and is worse for a second reason: the
    # agent fixtures freeze it deliberately (positions must not depend on a
    # platform timer), and a window built on a frozen clock is a window of width
    # zero that silences the guard - `ag11` and `ag14` said so immediately.
    since_look = record_agent_look(state, writer, _state_mtime(sd, session_id))

    # branch 1: remember files edited through the gated tools
    if tool in _EDIT_TOOLS:
        ti = data.get("tool_input", {}) or {}
        fp = ti.get("file_path", "") or ti.get("notebook_path", "")
        if not fp:
            return ("silent", "no file_path")
        # OUT OF THE WATCHED TREE IS NOT A FILE THIS GUARD HAS AN OPINION ABOUT.
        # `rel_path` is os.path.relpath, so a target outside the project comes
        # back as `../../../private/tmp/probe.py`, and appending THAT to
        # `toolEdited` recorded a path no verdict below can ever read: every rel
        # in this state file is matched against a `git status` line from the
        # watched tree, and an escaped rel matches none of them (4e81429 named
        # it and left it, as dead state with no output behind it).
        #
        # It goes anyway, because dead is not the standard: this plugin manages
        # and references only the consuming repository, so a path outside it is
        # not kept in memory, not written to disk, and not quoted back in the
        # verdict's reason. The test before `rel_path` rather than after is the
        # same rule one step earlier - the escaped spelling is never built.
        #
        # `within_root` is _config's, shared with require-plan / remind-tdd /
        # guard-secrets-read, so "inside this repository" has one answer across
        # the hooks SECURITY.md promises will agree.
        if not _config.within_root(root, fp):
            return ("silent", "outside the watched tree")
        rel = _config.rel_path(root, fp)
        if rel not in state["toolEdited"]:
            state["toolEdited"].append(rel)
        # SAVED WHETHER OR NOT THE REL WAS NEW, which it did not used to be: the
        # writer stamp above is what says this agent was alive in this window, and
        # a second Edit of a file already recorded is exactly as good a proof of
        # that as the first.
        _save_state(sd, session_id, state)
        return ("record", "tool-edited: %s" % rel)

    # branch 2: Bash — diff the working tree against what we last saw.
    # Run git in the configured gitRoot (subdir-aware) and translate the
    # gitRoot-relative paths back to project-relative to match everything else.
    #
    # THE LAUNCH IS NOTED BEFORE ANYTHING ELSE IN THIS BRANCH, and before any early
    # return. A detached job that could write must be on the record even when this
    # pass goes on to say nothing — git unusable, a baseline seed, a read-only
    # command — because what it explains is a LATER pass's dirt, not this one's.
    own_launch = record_background_launch(state, data.get("tool_input") or {}, now)
    if own_launch is not None:
        _save_state(sd, session_id, state)

    reason = None
    if dirty is None:
        dirty, reason = _git_dirty(_config.git_root_dir(root, cfg))
    if dirty is None:
        if reason == "timeout" and not state["gitTimeout"]:
            state["gitTimeout"] = True
            _save_state(sd, session_id, state)
            return ("warn", TIMEOUT_TEMPLATE % _GIT_TIMEOUT_SECONDS)
        return ("silent", "git unusable (%s)" % (reason or "no-repo"))
    # git prints status from the checkout's top; every rel this state keeps is
    # the project's. One rebase, through the pair, for both topologies.
    top = _checkout_top(state, _config.git_root_dir(root, cfg))
    dirty = [_config.git_to_plan(p, top, root) for p in dirty]

    # A2 (v0.36): the FIRST Bash pass of a session cannot know which dirty paths
    # existed before its command ran — PostToolUse only ever sees the after-state.
    # It used to attribute the WHOLE pre-existing dirty set to that command (live
    # find: a real repo's standing dirt, blamed on the session's first shell
    # call). So the first pass seeds the baseline: everything already dirty is
    # recorded as seen, silently, and only dirt appearing AFTER the baseline is
    # attributed. Accepted blind spot: a source write made by the very first Bash
    # command of a session lands inside the baseline unwarned — the alternative
    # blames every session for its predecessors' leftovers, which teaches people
    # to ignore the guard. A flag rather than "state file exists": the edit
    # branch above creates the file too, and an Edit-first session must not lose
    # its baseline pass.
    if not state.get("baselined"):
        state["baselined"] = True
        state["seenDirty"] = sorted(set(state["seenDirty"]) | set(dirty))
        _save_state(sd, session_id, state)
        return ("silent", "baseline seeded: %d pre-existing dirty path(s)"
                % len(dirty))

    # A command that cannot write is not the author of anything new.
    #
    # The new dirt is still ABSORBED into seenDirty rather than left pending: it
    # came from outside this session (another agent in the same checkout, an editor,
    # a build), and holding it back would only move the false accusation onto the
    # next command that happens to be a writer. Blaming nobody is the correct
    # answer, and it is the same reasoning the plugin already applies to its own
    # journal appends through the `pluginWrote` sidecar.
    #
    # This only ever REMOVES an attribution, and only where the command READS AS
    # read-only - not where it is provably read-only; a write spelled through a
    # listed program's own arguments or script is absorbed too. Anything
    # unrecognised is watched exactly as before, so the guard cannot be talked out
    # of a real write by a spelling it has not seen.
    if _command_is_read_only((data.get("tool_input", {}) or {}).get("command")):
        absorbed = [f for f in dirty if f not in state["seenDirty"]]
        state["seenDirty"] = sorted(set(state["seenDirty"]) | set(dirty))
        _save_state(sd, session_id, state)
        return ("silent", "read-only command: %d path(s) appeared but not from "
                          "this call" % (len(absorbed),))

    # THE TREE THE COMMAND RAN IN IS NOT THE TREE THIS GUARD WATCHES, so
    # nothing seen here belongs to it. `_config.repo_root` answers where the config
    # lives and CLAUDE_PROJECT_DIR wins there on purpose - a worktree should not
    # need its own copy of the project's config - but it is the wrong answer to
    # "which tree did this command touch", and an agent working inside a worktree is
    # where the two came apart. Reported rather than swallowed: a guard that goes
    # quiet in a tree looks exactly like a guard that found nothing in it.
    #
    # The dirt is ABSORBED, for the reason the read-only branch above absorbs it: it
    # came from outside this session, and holding it back would only move the false
    # accusation onto the next command that happens to be a writer.
    #
    # NO RECORD HERE LEARNS A TREE, and that is a decision rather than an omission.
    # Every rel in this state file - seenDirty, toolEdited, warned - and every rel in
    # a sibling session's file is a path in the watched tree, because every session
    # sharing this stateDir resolves the same project directory. One path space
    # describing one tree is what lets `_other_sessions` subtract a peer's claim from
    # this tree's dirt at all (9b45c54), and it is why the sidecar `journal-writes`
    # writes is found where this hook looks for it. Measuring a second tree
    # here would put two path spaces in one file and make a tree field mandatory on
    # records that have none - after which an old record is AMBIGUOUS rather than
    # wrong, which is worse. So the second tree is declined, not half-measured.
    tree = _config.command_tree(data, root, cfg)
    if not tree["watched"]:
        state["seenDirty"] = sorted(set(state["seenDirty"]) | set(dirty))
        said = list(state.get("otherTrees") or [])
        if tree["tree"] in said:
            _save_state(sd, session_id, state)
            return ("silent", "command ran in another working tree (%s), already "
                              "said this session" % tree["tree"])
        said.append(tree["tree"])
        state["otherTrees"] = said
        _save_state(sd, session_id, state)
        return ("warn", OTHER_TREE_TEMPLATE % (tree["tree"], tree["basis"],
                                               tree["watching"]))

    # The far end of the window everything below became dirty in, in THREE rungs,
    # narrowest first and each one wider than the last:
    #
    #   1. this writer's OWN previous look - exact, and the answer in the case that
    #      matters, an agent that has been here before;
    #   2. the session's EARLIEST recorded look - honest for a writer's first pass,
    #      which has been in this checkout at most as long as its session has;
    #   3. the shared file's mtime - only when this session has recorded no look at
    #      all, which is its very first pass, where nothing else exists to ask.
    #
    # Rung 3 ALONE was the bug. Every agent of one session rewrites that file, so a
    # peer AGENT's pass moved the boundary and a peer SESSION's claim fell outside a
    # window it was plainly inside - the path was then reported rather than
    # attributed, by scheduling. Each rung widens, and widening errs toward
    # honouring somebody else's claim, which is the direction that costs the guard
    # a finding rather than costing somebody a false accusation.
    since = since_look
    if since is None:
        since = session_look_floor(state)
    if since is None:
        since = _state_mtime(sd, session_id)

    new = [f for f in dirty if f not in state["seenDirty"]]
    state["seenDirty"] = sorted(set(state["seenDirty"]) | set(dirty))

    manifest_rel = cfg.get("manifestPath") or _config.DEFAULTS["manifestPath"]
    exempt = cfg.get("exemptGlobs") or _config.DEFAULTS["exemptGlobs"]
    exts = _config.source_exts(cfg)
    plugin_wrote = _plugin_wrote(sd, session_id)
    in_prog = None
    plan_mode = None
    others = None
    slot = None
    oversized = []
    suspicious = []
    attributed = []
    locked = []
    journalled = []
    # THIS COMMAND'S OWN WINDOW. `new` is "not in my last snapshot", and that is
    # the span since the session's PREVIOUS Bash call - however long ago it was,
    # and whoever wrote in it. PreToolUse noted when THIS call began, and a path
    # is the call's only if it changed at or after that moment; one dirty since
    # before it is absorbed (it is already in seenDirty) and never blamed here.
    # No start recorded means no window, and the loop below behaves as it
    # always did - `_config` states why that is not "now".
    start = _config.call_start(root, cfg, data) if new else None
    for rel in new:
        if rel in state["toolEdited"] or rel in state["warned"]:
            continue
        if _config.changed_in_window(os.path.join(str(root), rel), start) is False:
            continue
        # THE PLUGIN'S OWN JOURNAL APPENDS (the journal-writes hook) put
        # the journal file into git status too. Skip exactly the files the
        # sidecar names, BEFORE the in_journal check -- or the plugin's own row
        # would be reported as a shell write into the audit trail on the next
        # Bash command. The file still entered seenDirty above, so it is not
        # rediscovered as new on the pass after this one.
        if rel in plugin_wrote:
            continue
        # Checked before the exempt globs: the journal lives beside the manifest,
        # so `docs/audit/**` — which is exempt from the plan gate on purpose —
        # would otherwise swallow a write into the audit trail without a word.
        if _config.in_journal(root, cfg, rel):
            journalled.append(rel)
            continue
        # A shell write to a manifest path is out of the PLAN gate's scope (.json
        # is not a source extension) but squarely inside the LOCK's. require-plan
        # denies that write when it arrives through Edit; through `sed -i` it
        # arrives here, after the fact, where the only honest thing left is to say
        # so. This hook exists precisely to cover the residual of bypass class 1.
        if rel == manifest_rel or _config.governing_lock(manifest_rel, rel):
            conflict = _config.manifest_lock_conflict(
                root, cfg, manifest_rel, rel, session_id)
            if conflict and conflict["live"]:
                locked.append((rel, conflict))
            continue
        if rel == manifest_rel + ".lock":
            continue
        # THE MERGE-DRIVER INSTALLER'S BLOCK IS PLUGIN-OWNED OUTPUT, like the
        # journal row and the manifest above: `merge-manifest.py install` writes
        # it into `.gitattributes` and no plan could cover that. Only a change
        # that is exactly the block (or its removal) is let through; any other
        # edit of the file is still graded below.
        if installer_block_only(
                top, _config.plan_to_git(rel, top, root),
                os.path.join(str(root), rel),
                _config.plan_to_git(manifest_rel, top, root)):
            continue
        if _config.matches_exempt(rel, exempt):
            continue
        is_source = any(rel.lower().endswith(x) for x in exts)
        if not is_source:
            # A file of any other kind is graded only in the deny tier: there the
            # plan gate refuses the same file through Edit or Write, and in the
            # lower tiers a notice about a non-code file would be noise.
            if plan_mode is None:
                plan_mode = _config.plan_gate_mode(
                    cfg, _config.manifest_state(root, manifest_rel))
            if plan_mode != "deny":
                continue
        # THE PLAN-COVERAGE CLASS IS GRADED, and only this class: the journal
        # and lock classes above bind their claim to evidence of their own and mean
        # the same thing in a repo with no plan. This one does not. `in_progress_
        # files` returns an empty set both for "no manifest" and for "a manifest
        # with nothing running" — its own docstring in `_config` says so — so
        # without asking `manifest_state` the guard reads a repo that never opted
        # in as a repo where nothing is covered, and reports every shell write in
        # it. `plan_gate_mode` is the resolver `require-plan.py` was graded with
        # and this hook never called; its docstring is the argument: "in a repo
        # with no manifest there is no plan, so there is nothing to enforce."
        #
        # Resolved lazily and once, like `in_prog` beside it — the answer cannot
        # change inside one pass, and a session in a plan-less repo should not pay
        # to be told nothing.
        if plan_mode is None:
            plan_mode = _config.plan_gate_mode(
                cfg, _config.manifest_state(root, manifest_rel))
        if plan_mode == "observe":
            continue
        if in_prog is None:
            in_prog = _config.in_progress_files(root, manifest_rel)
        if _config.covering_key(dict.fromkeys(in_prog), rel) is not None:
            continue
        # THE SESSION'S FREE FILE, which the PreToolUse arm let a shell write
        # take unmeasured. Within `trivialLineThreshold` it is free here as it
        # is for an Edit, so it is not reported as uncovered; over it, it is
        # reported with its magnitude. Asked before the other-session question
        # because the slot is this session's own record that it took the file.
        # Measured on the pass where the file first turns dirty and not again:
        # a later pass sees only paths that are new to `seenDirty`.
        if slot is None:
            slot = _config.trivial_slot(sd, _config.slot_key(data))
        if is_source and rel in slot:
            git_rel = _config.plan_to_git(rel, top, root)
            size = (slot_write_magnitude(top, git_rel, os.path.join(str(root), rel))
                    if git_rel is not None else
                    (None, "the file lies outside the checkout, so git cannot "
                           "measure it"))
            threshold = int(cfg.get("trivialLineThreshold")
                            or _config.DEFAULTS["trivialLineThreshold"])
            if size[0] is None or size[0] > threshold:
                oversized.append((rel, size, threshold))
            continue
        # The last question before an accusation, and the one this hook never
        # asked: did somebody ELSE write this? Read lazily, so a session alone in
        # a tree never pays for the answer. Only the plan-coverage class is
        # routed through it — the journal and lock classes report a FILE whose
        # state changed rather than an author, and each already binds its claim
        # to evidence of its own (the plugin's sidecar; the lock's sessionId).
        if others is None:
            others = _other_sessions(sd, session_id, since)
        owner = others["claimed"].get(rel)
        if owner:
            attributed.append((rel, owner))
            continue
        suspicious.append(rel)

    # Every class that fired gets said, rather than the first one winning: a
    # command that wrote into a locked shard AND into the journal did two separate
    # things, and reporting one of them would leave the other to be found later by
    # someone with no idea what caused it.
    parts = []
    if locked:
        state["warned"].extend(r for r, _ in locked)
        # With the window known, a path the command's own text does not name is
        # not claimed for it: the live holder is the other candidate.
        command = (data.get("tool_input") or {}).get("command")
        moved = (directory_change_basis(command, data.get("cwd"), tree["watching"])
                 if start is not None else None)
        claimed, shared = [], []
        for r, c in locked:
            if (start is None or (not moved and writing_statement(
                    command, data.get("cwd"), tree["watching"], r))):
                claimed.append((r, c))
            else:
                shared.append((r, c))
        if claimed:
            parts.append(LOCKED_TEMPLATE % "; ".join(
                "%s (%s lock, held by %s — %s)"
                % (r, c["lock"], c["holder"], c["basis"]) for r, c in claimed))
        if shared:
            parts.append(WINDOW_LOCK_TEMPLATE % "; ".join(
                "%s %s" % (r, _config.window_note([c["holder"]]))
                for r, c in shared))
    if journalled:
        state["warned"].extend(journalled)
        merged, own, tampered = [], [], []
        for rel in journalled:
            git_rel = _config.plan_to_git(rel, top, root)
            origin = (journal_origin(top, git_rel, os.path.join(str(root), rel),
                                     since, now)
                      if git_rel is not None else None)
            if origin and origin[0] == "merge":
                merged.append("%s (the version at %s)" % (rel, origin[1]))
            elif origin and origin[0] == "plugin":
                own.append("%s (%s)" % (rel, ", ".join(origin[1])))
            else:
                tampered.append(rel)
        if tampered:
            parts.append(JOURNAL_TEMPLATE % ", ".join(tampered))
        if own:
            parts.append(PLUGIN_JOURNAL_TEMPLATE % "; ".join(own))
        if merged:
            parts.append(MERGED_JOURNAL_TEMPLATE % "; ".join(merged))
    if oversized:
        state["warned"].extend(r for r, _, _ in oversized)
        parts.append(SLOT_SIZE_TEMPLATE % "; ".join(
            _slot_size_item(r, size, limit) for r, size, limit in oversized))
    if suspicious:
        state["warned"].extend(suspicious)
        # BOTH KINDS OF OTHER-AUTHOR, joined rather than ranked. A peer session and
        # this session's own background job are independent explanations and can be
        # true at once; picking one would drop evidence the reader needs to tell
        # which it was.
        active = (others or {}).get("active") or []
        clauses = []
        command = (data.get("tool_input") or {}).get("command")
        # THE THIRD KIND OF OTHER-AUTHOR, and the one the payload hides. The two
        # below name somebody who could have written these paths; this one says
        # the command cannot be placed in this tree at all, so nobody has been
        # named yet. It goes first because it is about the command in hand.
        moved = directory_change_basis(command, data.get("cwd"), tree["watching"])
        # ...and BEFORE any of them, the path whose author is not in question at
        # all: one the command's own text names as a destination. Asked only when
        # the shell's location IS established, because a resolved destination
        # means nothing once `moved` says the tree is unknown - and asked per
        # path, so a command that wrote one file it names and coincided with
        # another it does not gets the right sentence about each.
        named = {}
        if not moved:
            for rel in suspicious:
                phrase = writing_statement(command, data.get("cwd"),
                                           tree["watching"], rel)
                if phrase:
                    named[rel] = phrase
        unproven = [rel for rel in suspicious if rel not in named]
        if named:
            parts.append(NAMED_TEMPLATE % "; ".join(
                "%s (%s)" % (rel, named[rel]) for rel in suspicious
                if rel in named))
        if moved:
            clauses.append(moved)
        if active:
            clauses.append("session(s) %s were writing in this checkout during the "
                           "same window, and nothing on disk names an author for "
                           "these paths" % (", ".join(active),))
        # THE PEER THE LINE ABOVE CANNOT SEE. `_other_sessions` separates sessions
        # by their separate files, and every agent of one session writes to this
        # one - so a peer AGENT is neither claimed nor counted active there, and
        # the plain claim used to go to whichever agent's command ran next.
        peer = peer_agent_basis(state, writer, since_writer)
        if peer:
            clauses.append(peer)
        bg = background_basis(state, now, own_launch)
        if bg:
            clauses.append(bg)
        if unproven and clauses:
            parts.append(UNPROVEN_TEMPLATE % (", ".join(unproven),
                                              "; and ".join(clauses)))
        elif unproven:
            parts.append(WARN_TEMPLATE % ", ".join(unproven))
        # THE DENY TIER REFUSES what this command is the author of: a path its own
        # text names, or one nobody else could have written. A path whose author
        # is in question (`clauses`) keeps the notice - a block is an accusation.
        #
        # ONLY A FILE THE SOURCE-FILE NOTICE NEVER COVERED is refused here. A code
        # file outside scope keeps the notice it has always had (and the plan
        # gate's own PreToolUse arm); the class that drew NOTHING - an image, a
        # config, a lockfile copied into the tree - is the one that now draws the
        # deny tier's answer. Every uncovered path is recorded for the commit
        # check either way.
        if plan_mode == "deny":
            authored = [rel for rel in suspicious
                        if rel in named or (rel in unproven and not clauses)]
            state["outOfScope"] = sorted(
                set(state.get("outOfScope") or []) | set(authored))
            blocked = [rel for rel in authored
                       if not any(rel.lower().endswith(x) for x in exts)]
            if blocked:
                parts.insert(0, BLOCK_TEMPLATE % ", ".join(blocked))

    _save_state(sd, session_id, state)
    if parts and parts[0].startswith("[bash-write-guard] BLOCKED"):
        return ("block", "\n".join(parts))
    if parts:
        return ("warn", "\n".join(parts))
    if attributed:
        return ("silent", "attributed to another session: %s" % "; ".join(
            "%s (%s)" % (rel, who) for rel, who in attributed))
    return ("silent", "no unplanned source writes")


# --- cli ----------------------------------------------------------------------
def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    try:
        verdict, detail = decide(data)
        if verdict == "block":
            print(json.dumps({
                "decision": "block",
                "reason": detail,
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": detail,
                },
            }))
        elif verdict == "warn":
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": detail,
                }
            }))
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
