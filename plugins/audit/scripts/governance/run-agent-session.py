#!/usr/bin/env python3
"""
Run one role - the writer or the reviewer - as a headless top-level Claude Code
session in a task's tree, and print what that session cost, read from the session's
own result.

WHY A TOP-LEVEL SESSION AND NOT A SUBAGENT. A task's writer had been a subagent the
main loop dispatched, so its spend arrived folded into the main loop's and its price
was an apportionment rather than a figure. A `claude -p` session is priced by its
own `result` event's `total_cost_usd`, and that is the number printed here - beside
nothing, averaged with nothing - so a caller that re-prices the transcript can put
the two side by side and see a difference rather than lose it.

WHAT THE ARGV CARRIES, AND WHY EACH ONE:

  * `--model` as a full id, which pins the model, or as an alias
    (`MODEL_ALIASES`), passed unchanged for Claude Code to resolve; the record and
    the journal row name the id the result event's `modelUsage` says ran, with the
    alias beside it (`resolved_model`), so two runs under one alias that ran two
    models read as two models;
  * `--effort`, `--permission-mode auto` and `--max-budget-usd` from the caller -
    the budget is the per-session ceiling, enforced by the CLI itself;
  * `--output-format stream-json` with `--verbose`: claude 2.1.305 refuses the
    pair in print mode without it (probed 2026-10-21: "When using --print,
    --output-format=stream-json requires --verbose");
  * `--plugin-dir` naming the plugin this file belongs to, so its hooks act on
    the session the same way they act on an interactive one;
  * the reviewer alone gets `--agents <file>` built from `agents/audit-reviewer.md`
    and `--agent audit-reviewer`; the writer is a plain session and gets no agent
    flag and no agent body. The definition goes in a FILE, which the CLI's help
    documents for print mode, rather than as an argv string: the body is several
    kilobytes of prose that a batch-file launcher would re-quote;
  * `--skill NAME`, repeatable, discloses the named skills in the session's system
    prompt from its first turn: each SKILL.md is found the way a session in that
    tree finds a skill (`_skill_places.resolve_skill`), and ONE file under the
    scratch, passed as `--append-system-prompt-file`, carries each skill's name,
    its frontmatter description and its `## Checklist` section when the file has
    one (`skill_disclosure`) - never the rest of the body - behind a preamble
    (`SKILLS_PREAMBLE`) saying the task prompt outranks a skill. Text in the system
    prompt is sent with every call the session makes, so a body appended whole
    is paid for on every turn whether the task needs it or not; the body reaches
    the session when the session calls the Skill tool for it. `claude --help`
    does not list that flag, though the CLI accepts it, and a probe (claude
    2.1.307, 2026-10-23: `--agents <file> --agent <name>
    --append-system-prompt-file <file>` on a print-mode session) had the reviewer
    quote a token only the appended skill held, so the reviewer path delivers it
    as the writer's does. A subagent definition's `skills` field was probed
    (claude 2.1.307, 2026-10-23) and the session did not see the skill, which is
    why this appends instead; the prompt on stdin is untouched by it. The order a
    name is searched in is the user's skills, the project's, then the plugin's
    own (see `_skill_places`). A name that resolves nowhere refuses to start,
    naming every place looked in, because a skill the plan declares and the
    session cannot find is a defect the cost of which nobody sees. `--record`
    carries each declared skill's name, path and sha256, and - once a session
    ran and its stream was read and held an event - `skillsInvoked`, the skills
    its own Skill tool calls named (`invoked_skills`), so a reader can tell a
    skill the session was shown from one it loaded. A resumed run's stream holds
    that round's events alone, so its `skillsInvoked` names that round's calls
    alone; the reader joins the rounds of one session;
  * `PURPOSE_FLAGS` hands each purpose its own flags, right after `--plugin-dir`
    (`session_purpose` reads the purpose off the role when `--purpose` is absent,
    by the rule the journal row files a session under); a purpose the table does
    not hold is refused by name:
      - `--strict-mcp-config`, for every purpose: the session starts without
        the operator's MCP servers (probed on claude 2.1.332, 2026-12-07, one-turn
        haiku sessions outside any repository: the init event listed no MCP server
        with it, and the Skill tool and every skill stayed). A reviewer's is in
        the table; the writer's is the argv's own (`mcp_flags`), because the
        writer is the one purpose whose servers a project may name: `--mcp none`
        (the default) is the flag alone, `--mcp-config PATH` (repeatable) adds
        one absolute path per file and starts exactly those servers, and `--mcp
        inherit` is neither flag - the operator's own servers, as before the
        setting existed. A named file that is not there refuses to start, naming
        it, as a skill that cannot be found does. The project's own `.mcp.json`
        is never passed on the writer's behalf: Claude Code asks the user before
        starting a project's servers, and handing the file over would start them
        without that. A reviewer asked for anything but none is refused by its
        purpose's name, so no setting reaches it;
      - `--disable-slash-commands`, for a task review alone: the skill and command
        listings and the Skill tool are gone (same probe: a project skill still
        loaded through the Skill tool under `--strict-mcp-config` alone and did not
        load once this was added), while the `--append-system-prompt-file`
        disclosure was still quoted and the plugin's SessionStart hooks still
        fired under both flags. A phase review and a validation are not handed it,
        because the phase review's skill reaches the session only through that
        tool;
      - rejected on the same probe: `--setting-sources project,local` (it drops
        the user's settings - env, permissions, provider switches - and removed
        nothing more once the two flags were set),
        `--exclude-dynamic-system-prompt-sections` (an `--agent` session's prefix
        is already shared across working directories, and with it a second tree
        wrote new tokens) and `--bare` (its help says OAuth and the keychain are never read, and it skips installed
        plugins' hooks);
  * `--resume <session id>` continues a recorded session and changes nothing else;
    an id that is not a UUID is refused (`SESSION_ID`), so no flag rides in as one.
  * the budget must be a finite positive number - `float()` also reads `inf` and
    `nan`, and an infinite ceiling is none.

THE PROMPT GOES ON STDIN, NEVER IN ARGV. A sibling session cleaning up with
`pkill -f` matches command lines, so a prompt in argv makes every session whose
prompt happens to contain the pattern a target. This file reads its own prompt off
stdin or `--prompt-file` for the same reason.

THE CHILD RUNS IN A PROCESS GROUP OF ITS OWN (`_proc_group.group_kwargs`) with a
TMPDIR of its own, so a stop reaches everything it started and nothing it wrote to
a temp directory lands in a sibling's. That directory is made under the PARENT's temp
directory (`tempfile.gettempdir()`, so a caller's TMPDIR is honoured) and not under
the task's scratch: the drive keeps the scratch inside the project, and a TMPDIR below
it put every fixture a session's suites built inside the real checkout. A parent temp
directory with a `.git` above it is refused, naming it, and nothing else is tried
(`_parent_tmp` says why): a caller whose temp directory lies inside a checkout
points TMPDIR somewhere with no `.git` above it, which the refusal itself says.
The scratch keeps a record of where the TMPDIR was (`<its name>.tmpdir`, holding the
path), since it never lies beneath it. Nothing in the drive reads that record back;
it is for a reader looking for a directory the removal below did not reach.
THE TMPDIR IS REMOVED WHEN THE RUN ENDS
(`_run`'s `finally`, through `_output.remove_tree`), on success, on a failing or
missing result, on a budget stop and on SIGINT or SIGTERM, which are armed from
before the directory is made until the outcome is printed - a TMPDIR per session that
nobody removes is one more directory per session in the machine's temp, forever.
Nothing a caller is told to read lives in it, so nothing is copied out first: the
stream, its stderr and the agents file are under the state dir, the skills file and
the record under the scratch. A removal that fails is named on stderr and leaves the
exit code as the session made it. What still leaves it: a SIGKILL, after which
nothing in this process runs.

THE CHILD STARTS WITHOUT THE PARENT'S CLAUDE SESSION VARIABLES (`PARENT_SESSION_VARS`),
as a top-level session does: copied through, `CLAUDECODE` and the session id would
make the writer start as a child of the orchestrator's session, and a measured
pipeline would not be the thing a plain session is compared against. A few names are
dropped (`PARENT_SESSION_VARS`) and so is every name under `CLAUDE_CODE_`
(`PARENT_SESSION_PREFIXES`), except the provider and credential switches a plain
session inherits (`KEEP_SESSION_VARS`, `KEEP_SESSION_PREFIXES` - a judgement,
unverified against a CLI release). Any other `CLAUDE_CODE_` name is dropped on
purpose, an exported configuration switch included; the comment above
`PARENT_SESSION_VARS` says why, and how an operator keeps one. Everything else in
the environment (PATH, HOME, credentials, provider switches) is passed on to the
writer; every other purpose is contained - PATH opening on refusing `claude`, `gh`
and `az`, git stopped at its TMPDIR - and a task review is handed a sandbox copy of
its tree to run in (the comment above `CONTAINED_PURPOSES` says what and why). Beside
the session's own TMPDIR, two marks are set: `WRITER_SESSION_ENV`, to the role,
which is how the session's hooks tell its calls from the orchestrator's
(`_config.writer_role` reads it), and `SESSION_SUBJECT_ENV`, to `--task` - the
task or phase the session is for (`_config.session_subject` reads it). With
`--traceparent`, `TRACEPARENT` is set to it over any value the parent had: the
drive names the task's W3C trace there, so the spans `claude -p` exports - when
the operator turned Claude Code's telemetry on, which this runner never does -
join one trace per task. Without it the parent's `TRACEPARENT`, if any, passes
through as every other variable does.

THE STREAM IS SAVED under `<state-dir>/sessions/`, one file per run (a resumed
session is a second stream, which is how a transcript re-price reads a session),
with the CLI's stderr beside it.

WHAT IT PRINTS: one line, `session=<id> subtype=<subtype> is_error=<is_error>
total_cost_usd=<cost> exit=<claude's exit> stream=<path>`, the path last because it
may hold spaces; a subtype or is_error the result does not carry prints `absent`.
The cost is the LAST result event's: a resumed session's results each carry the
whole session's figure so far. A stream that ends with no result event, or whose
result lacks a session id or a numeric cost, is `could-not-run` naming the stream -
never a zero cost. A directory or file the run needs that cannot be made or read
prints `io-error:` naming the path, before claude is started.

`--record <path>` ALSO APPENDS THAT OUTCOME TO A FILE, one JSON line `{"line",
"exit"}` per run: the line printed (a usage refusal's message prefixed `usage:`)
and this script's exit code, with `skills` and `skillsInvoked` beside them when
`write_record` has them. A run that started a session also records how long it
took, after those keys and never on the printed line, whose `stream=` runs to the
end (`session_timing`): `durationMs` and `numTurns`, the `duration_ms` and
`num_turns` of every stretch the session ran summed - a session woken by a
background task writes one init and one result per stretch, each carrying its own
stretch's figures - and `durationApiMs`, the last result's `duration_api_ms`, a
whole-session figure. `startedAt` is the stamp the stream's file name carries,
taken when the runner named the stream, before it prepared and launched the
session. A figure the results do not carry as a finite number of zero or more, an
integer too large for a float among them, a per-stretch figure whose init and
result events do not pair one to one, every figure when no result was read, and
every figure when reading them fails in a way no check foresaw, is left out and
named in `timingAbsent` with the reason, never written as zero - and none of them
stops the line being printed or the record written.
It is how the step driver learns which session ran and what it cost without
the main loop retyping the line: the driver names the path in the command it
prints and reads each line once at its next steps, taking a last line that
does not parse as not written yet. A record that cannot be written is reported on stderr and
changes no exit code.

EVERY RUN WHOSE ARGUMENTS PARSED ALSO APPENDS ONE `session.ran` ROW to the
plan's journal (`log_session`, through `_journal_io.append_event`), after the
record: who and what for (`subject`, `role`, `purpose`), on what (`model`,
`effort`), under which cap (`budgetUsd`), the cost, how it ended (`exitReason`: the
result's subtype, or `refused`, `io-error`, `could-not-run`, `interrupted`; and
`exit`, this script's code), the timing figures, the record's path, the resumed
session and an excerpt of the last message. A fact the run did not learn is left
out - an ending with no result of its own carries no cost. The row is written from a
`finally`, so an exception this file did not foresee still leaves one. No row is
left by a command line that does not parse, a SIGKILL, or a SIGTERM that arrives
outside the stretch `_run` arms against it. `--project` names
whose journal it is, else the checkout of the cwd. The row is advisory: one that
does not land is said on stderr and changes no exit code.

Exit codes (`exit_for`): 0 a result with `is_error: false` and claude exited 0 -
1 any other result - 2 usage error - 3 could-not-run - 4 a budget stop (result
subtype `error_max_budget_usd`, whatever claude exited with) - 5 io-error.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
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

import _claude_home  # noqa: E402  (attach_usage_hint: a usage error names the install; claude_home: the user's skills)
import _help         # noqa: E402  (front_matter: the one frontmatter parser)
import _journal_io   # noqa: E402  (append_event: the one builder of a session.ran row)
import _loader       # noqa: E402  (load_hooks_config: usage_cfg, the merged usage block)
import _manifest_io  # noqa: E402  (checkout_of: is a directory inside a git checkout)
import _proc_group   # noqa: E402  (group_kwargs, tear_down, the interrupt pair)
import _skill_places  # noqa: E402  (resolve_skill, plugin_name: where a named skill lives, shared with doctor)
import _task_timing  # noqa: E402  (traceparent_problem, TRACEPARENT_ENV: the task's W3C trace)
import usage_ledger  # noqa: E402  (resolve_author, _usage_counts: the ledger's own who and token fields)

E_OK, E_SESSION, E_USAGE, E_COULD_NOT_RUN, E_BUDGET, E_IO = 0, 1, 2, 3, 4, 5

# The result subtype a session stopped by `--max-budget-usd` ends with. The
# spelling was reported by a review of this file and has not been probed here: a
# probe means spending past a budget on purpose.
BUDGET_STOP = "error_max_budget_usd"

# A recorded session id: the CLI writes a UUID into every event's `session_id`.
# Anything else is refused, so a value beginning with `--` cannot reach the argv
# as a flag of its own.
SESSION_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                        r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# What a parent Claude session exports to the processes it starts. What is known of
# every name here is that a session started from a plain shell does not have it;
# that passing one on would change the child's behaviour has not been probed for
# each. They are dropped for three different reasons:
#   * the marker that a Claude process is the parent: CLAUDECODE outside the
#     namespace, and the child-session marker inside it;
#   * the parent session's own settings and location - its pid, its effort and its
#     project directory (CLAUDE_PID, CLAUDE_EFFORT, CLAUDE_PROJECT_DIR) - which
#     belong to the orchestrator's session and not to one started in a task's tree;
#   * this plugin's lock state (AUDIT_LOCK_TOKENS), which a child would otherwise
#     present as its own.
# The rest of the parent's session state lives under CLAUDE_CODE_ (session id,
# entrypoint, executable, messaging socket and token, SSE port). So the rule is:
# the names outside that namespace are dropped by name (`PARENT_SESSION_VARS`:
# CLAUDECODE, CLAUDE_PID, CLAUDE_EFFORT, AUDIT_LOCK_TOKENS, CLAUDE_PROJECT_DIR), and
# everything in it is dropped by prefix (`PARENT_SESSION_PREFIXES`), which also takes
# a session variable a later CLI release exports without this file being told its
# name. The prefix would take what a top-level session does start with - the
# provider and credential switches - so those are kept by name (`KEEP_SESSION_VARS`:
# CLAUDE_CODE_OAUTH_TOKEN, CLAUDE_CODE_API_KEY_HELPER_TTL_MS,
# CLAUDE_CODE_SKIP_BEDROCK_AUTH, CLAUDE_CODE_SKIP_VERTEX_AUTH,
# CLAUDE_CODE_SKIP_FOUNDRY_AUTH) or by prefix (`KEEP_SESSION_PREFIXES`:
# CLAUDE_CODE_USE_BEDROCK, CLAUDE_CODE_USE_VERTEX and the like). The keep names are a
# judgement, unverified against a CLI release: no list of the CLI's own variables
# was read to make them.
# ANY OTHER CLAUDE_CODE_ NAME IS DROPPED ON PURPOSE, a configuration switch the
# operator exported in the shell included (an output-token ceiling, a client
# certificate, a DISABLE_ switch, a subagent model). That is the side this errs on:
# a session variable passed on may start the writer as a child of the orchestrator's
# session, while a dropped switch only makes it start as a session with no such
# export would. An operator who needs one in the child sets it in the settings'
# `env` block, which Claude Code documents as applied to every session and which the
# child reads itself (documented, not probed here), or adds the name to
# `KEEP_SESSION_VARS`. This runner sets no CLAUDE_* variable of its own.
PARENT_SESSION_VARS = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "AUDIT_LOCK_TOKENS",
                       "CLAUDE_PROJECT_DIR")
PARENT_SESSION_PREFIXES = ("CLAUDE_CODE_",)
KEEP_SESSION_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_API_KEY_HELPER_TTL_MS",
                     "CLAUDE_CODE_SKIP_BEDROCK_AUTH", "CLAUDE_CODE_SKIP_VERTEX_AUTH",
                     "CLAUDE_CODE_SKIP_FOUNDRY_AUTH")
KEEP_SESSION_PREFIXES = ("CLAUDE_CODE_USE_",)

ROLES = ("writer", "reviewer")
# What `--mcp` takes: no operator server (the default), or every one of them.
MCP_MODES = ("none", "inherit")
PHASE_REVIEW = "phase-review"
# What each purpose adds to the argv, in the order it is added: ONE table, and the
# purposes the command line accepts are its keys. A review skill reaches a session
# only through its Skill tool (the appended disclosure carries a skill's name,
# description and checklist, never its body), so the phase-level purposes are not
# handed `--disable-slash-commands`, which removes that tool.
PURPOSE_FLAGS = {
    "writer": (),  # its MCP flags come from `mcp_flags`, by the setting
    "task-review": ("--strict-mcp-config", "--disable-slash-commands"),
    PHASE_REVIEW: ("--strict-mcp-config",),
    "validation": ("--strict-mcp-config",),
}
PURPOSES = tuple(PURPOSE_FLAGS)
# THE SESSION IS MARKED WITH ITS ROLE, because its hooks cannot otherwise tell it
# from the orchestrator: a top-level `claude -p` session's payloads carry no
# `agent_id`, so `_config.is_subagent` answers no for every call it makes. The hooks
# read this name through `_config.writer_role` - the probe that a hook inherits the
# variable is recorded there - and treat a marked session as a subagent. The name is
# written in both files because a hook may not import `scripts/`; the runner's suite
# holds the two spellings equal.
WRITER_SESSION_ENV = "AUDIT_WRITER_SESSION"
# A mirror of `_config.SESSION_SUBJECT_ENV`, pinned equal by a case.
SESSION_SUBJECT_ENV = "AUDIT_SESSION_SUBJECT"
REVIEWER = "audit-reviewer"
# What a reviewer session's agent definition is named, after its stream's stem;
# the project's sweep leaves a file of this shape out of its watch on the
# checkout's `.claude/` by this suffix.
AGENTS_SUFFIX = ".agents.json"
# The effort levels `claude --help` lists (2.1.305, read 2026-10-21).
EFFORTS = ("low", "medium", "high", "xhigh", "max")

# A full model id is `claude-<family...>` with a version digit in it, and pins
# the model. An alias in `MODEL_ALIASES` is passed to the CLI as written and
# resolved by it; any other name is refused. Both equal `_config_rules`' own.
FULL_MODEL_ID = re.compile(r"^claude-[a-z][a-z0-9-]*[0-9][a-z0-9-]*$")
MODEL_ALIASES = ("fable", "haiku", "opus", "sonnet")

# The fence `_help.front_matter` reads; the body is what follows it. Kept to the
# same pattern so the two cannot disagree on where the frontmatter ends.
_FENCE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n", re.S)


# --- the argv ------------------------------------------------------------------
def is_full_model_id(model):
    return bool(FULL_MODEL_ID.match(model or ""))


def is_model_alias(model):
    return model in MODEL_ALIASES


def resolved_model(model, result):
    """`{"model": id, "modelAlias": alias}` for the session `--model model` ran:
    a full id is the model as given, with no alias; an alias is the one
    `modelUsage` key of the result event whose family is that alias. When no
    single key names it, `{"modelAlias": alias, "modelAbsent": why}` - the alias
    is never written as though it were the id."""
    if not is_model_alias(model):
        return {"model": model}
    usage = (result or {}).get("modelUsage")
    keys = sorted(str(k) for k in usage) if isinstance(usage, dict) else []
    family = [k for k in keys if k.startswith("claude-%s-" % model)]
    if len(family) == 1:
        return {"model": family[0], "modelAlias": model}
    why = ("no result event carried modelUsage" if not keys else
           "modelUsage names %s, not exactly one %s model" % (
               ", ".join(keys), model))
    return {"modelAlias": model, "modelAbsent": why}


def phase_level(purpose, task):
    """Whether a session is for a phase and not a task. A stated `--purpose`
    decides: only `phase-review` is phase-level, so a writer, a task review or a
    validation of a task whose id has no dot is still task-level. With no purpose
    the dot decides, which is how the plan's allocator tells a phase id from a
    task id. The one reading, shared by the journal row and the argv."""
    if purpose is not None:
        return purpose == PHASE_REVIEW
    return "." not in task


def session_purpose(args):
    """What the session is for: `--purpose` when it was given, else read off the
    role - a writer is a writer, a reviewer is a phase review or a task review by
    `phase_level`, the reading the journal row files it under."""
    if args.purpose is not None:
        return args.purpose
    if args.role == "writer":
        return "writer"
    return PHASE_REVIEW if phase_level(None, args.task) else "task-review"


def mcp_flags(purpose, mcp, mcp_files):
    """The MCP flags a session starts with, as a list. Only the writer's purpose
    takes a setting: `none` is `--strict-mcp-config`, followed by one
    `--mcp-config <path>` per named file, and `inherit` is no flag at all. Any
    other purpose is narrowed by its `PURPOSE_FLAGS` row, and a setting handed to
    it - `inherit`, or a file - raises ValueError naming the purpose, since a
    reviewer that would start the operator's servers is the thing this keeps from
    happening. `inherit` beside a file is a contradiction and raises."""
    if mcp not in MCP_MODES:
        raise ValueError("unknown mcp mode %r - one of %s" % (mcp, ", ".join(MCP_MODES)))
    if purpose != "writer":
        if mcp != "none" or mcp_files:
            raise ValueError("a %s session starts with no MCP server whatever is "
                             "asked: only the writer takes --mcp inherit or "
                             "--mcp-config" % (purpose,))
        return []
    if mcp == "inherit":
        if mcp_files:
            raise ValueError("--mcp inherit starts every server the operator has, so "
                             "it cannot also name files: %s" % (", ".join(mcp_files),))
        return []
    return ["--strict-mcp-config"] + [
        flag for path in mcp_files for flag in ("--mcp-config", path)]


def session_argv(model, effort, budget, plugin_dir, purpose, agents_file=None,
                 resume=None, skills_file=None, mcp="none", mcp_files=()):
    """The arguments after the `claude` executable, for one role.

    `purpose` picks the flags `PURPOSE_FLAGS` holds for it, right after
    `--plugin-dir`; a purpose the table does not hold raises ValueError naming it,
    and is never defaulted. `mcp` and `mcp_files` are the writer's MCP setting
    (`mcp_flags`) and follow those flags. `agents_file` is the reviewer's: with it come `--agents <file>` and `--agent
    audit-reviewer`, and without it neither. `skills_file` adds
    `--append-system-prompt-file <file>` and nothing else; without it the flag is
    absent. `resume` appends the recorded id and touches nothing before it, so a
    resumed argv is the plain one plus one pair.
    """
    argv = ["-p", "--model", model, "--effort", effort,
            "--permission-mode", "auto",
            "--output-format", "stream-json", "--verbose",
            "--max-budget-usd", budget, "--plugin-dir", plugin_dir]
    if purpose not in PURPOSE_FLAGS:
        raise ValueError("unknown session purpose %r - one of %s"
                         % (purpose, ", ".join(PURPOSES)))
    argv += PURPOSE_FLAGS[purpose]
    argv += mcp_flags(purpose, mcp, list(mcp_files))
    if skills_file is not None:
        # `claude --help` does not list this flag; the CLI accepts it - probed on
        # claude 2.1.307, 2026-10-23, the probe written out in the module docstring.
        argv += ["--append-system-prompt-file", skills_file]
    if agents_file is not None:
        argv += ["--agents", agents_file, "--agent", REVIEWER]
    if resume is not None:
        argv += ["--resume", resume]
    return argv


def agent_definition(text):
    """`{"audit-reviewer": {...}}` from an agent file's text, or None when it has no
    frontmatter. The body below the fence is the prompt; description and tools are
    the frontmatter's."""
    match = _FENCE.match(text)
    front = _help.front_matter(text)
    if not match or not front:
        return None
    tools = [t.strip() for t in (front.get("tools") or "").split(",") if t.strip()]
    return {front.get("name") or REVIEWER: {
        "description": front.get("description") or "",
        "prompt": text[match.end():],
        "tools": tools,
    }}


# --- the skills ----------------------------------------------------------------
def find_skills(names, tree, user_home, plugin_root, running):
    """`{"found": [{"name", "path"}], "problem": str-or-None}`: the first existing
    place of each name, in the order the names came, a repeated name once. A name
    with none stops the search with a problem naming it and every place looked.
    Where a name lives is `_skill_places.resolve_skill`'s answer, the one doctor asks
    too - personal, then project, then the running plugin's own `skills/` (Claude
    Code's documented "personal over project", code.claude.com/docs/en/skills,
    "Resolve skills that share a name"). The resolver takes no inventory argument,
    so the launcher and doctor get one answer from one function."""
    found, seen = [], set()
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        hit = _skill_places.resolve_skill(name, tree, user_home, plugin_root, running)
        if hit["problem"]:
            return {"found": found, "problem": hit["problem"]}
        if not hit["found"]:
            places = hit["places"]
            where = ("looked in, in this order: %s (only these places are searched: "
                     "the user's skills, the tree's .claude/skills and the running "
                     "plugin's skills/)" % ", ".join(places)) if places else (
                "a plugin-qualified name is read only from that plugin's own skills/, "
                "and this is plugin %s" % (running or "(its name could not be read)"))
            return {"found": found,
                    "problem": "the skill %s is not found - %s" % (name, where)}
        found.append({"name": name, "path": hit["path"]})
    return {"found": found, "problem": None}


def load_skills(found):
    """Each found skill with its text and the sha256 of the file's bytes. Raises
    PreparationError, naming the path, for a file that cannot be read or is not
    UTF-8 - a skill that is there and unreadable is not a missing one."""
    loaded = []
    for skill in found:
        try:
            with open(skill["path"], "rb") as fh:
                raw = fh.read()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise PreparationError("could not read the skill %s from %s: %s"
                                   % (skill["name"], skill["path"], exc))
        loaded.append(dict(skill, text=text, sha256=hashlib.sha256(raw).hexdigest()))
    return loaded


def skill_checklist(text):
    """The `## Checklist` section of a SKILL.md's text - its heading line through
    the line before the next level-one or level-two heading, or the end - with its
    outer blank lines taken off; "" when the file has no such section. A line
    inside a ``` or ~~~ fence is never read as a heading, so a fenced example
    shaped like one does not cut the section short."""
    kept, inside, fence = [], False, None
    for line in text.splitlines():
        mark = line.lstrip()[:3]
        is_fence = mark in ("```", "~~~")
        if fence is None and not is_fence and re.match(r"#{1,2} ", line):
            if inside:
                break
            inside = line.rstrip() == "## Checklist"
        if inside:
            kept.append(line)
        if is_fence:
            # Opened by either marker, closed only by the one that opened it.
            fence = None if fence == mark else (fence or mark)
    return "\n".join(kept).strip("\n")


def skill_disclosure(skill):
    """What the system prompt carries of one skill: its frontmatter description -
    or a line saying the frontmatter has none - and its `## Checklist` section when
    it has one (`skill_checklist`). The rest of the body is left to the Skill tool."""
    description = _help.front_matter(skill["text"]).get("description") or ""
    parts = ["description: %s" % (description or "(no description: its SKILL.md "
                                  "frontmatter carries none)")]
    checklist = skill_checklist(skill["text"])
    if checklist:
        parts.append(checklist)
    return "\n\n".join(parts)


# What the appended file opens with, ahead of the first skill. Its last sentence
# is the precedence rule: the headless writer is handed no agent body and a prompt
# that is plain's own text with no rules (`compose_writer_prompt` in
# audit-lookup.py), so a skill's checklist that says otherwise than the prompt (to
# commit, to run the whole suite, to stop and ask) is settled here or by nothing
# the plugin hands it; the reviewer is handed this same text beside its agent
# body. It lives in this text alone because the file is written only when a skill
# is named - a session naming none keeps the prompt it was measured on.
SKILLS_PREAMBLE = ("The skills declared for this task, each disclosed by its name, its "
                   "description and its checklist when it has one. The Skill tool "
                   "loads a skill's full instructions. The skills are guidance for how "
                   "to do the task, and the task prompt outranks them: where a skill "
                   "conflicts with the prompt, follow the prompt and name the conflict "
                   "in your closing answer.\n\n")


def skills_prompt(loaded):
    """The text appended to the system prompt: `SKILLS_PREAMBLE`, then each skill's
    disclosure (`skill_disclosure`) wrapped in a `<skill name="...">` element so a
    reader of the prompt can tell where one ends."""
    return SKILLS_PREAMBLE + "\n".join('<skill name="%s">\n%s\n</skill>\n'
                                       % (s["name"], skill_disclosure(s))
                                       for s in loaded)


def skills_record(loaded):
    """What `--record` keeps of the skills: name, path and digest, never the text."""
    return [{"name": s["name"], "path": s["path"], "sha256": s["sha256"]} for s in loaded]


# --- reading the stream --------------------------------------------------------
def _is_init(event):
    return event.get("type") == "system" and event.get("subtype") == "init"


def _parse_line(line):
    """`(True, value)` for a stream line JSON reads, `(False, None)` for one it
    cannot - whatever stops it. A malformed line raises ValueError, but a line
    nested past the parser's limit raises RecursionError, and either one escaping
    a reader ends the runner after the session ran and was paid for, with no line
    printed and no record written. The caller counts or skips the line; it is
    never fatal."""
    try:
        return True, json.loads(line)
    except Exception:  # noqa: BLE001 - the caller counts the line, never swallowed
        return False, None


def read_stream(path):
    """`{"result": event-or-None, "last": event-or-None, "results": [event],
    "inits": n, "unparsed": n, "session": str-or-None, "problem": str-or-None}`
    for the saved stream. `session` is the `session_id` of the first event that
    carries one, so a stream with no result still names its session.
    `results` is every `result` event in stream order and `inits` the number of
    `init` events, which `session_timing` pairs into stretches; a line that is
    JSON but not an object is neither, and an event carrying a string `uuid`
    already read is the same event read twice and is not read again. `unparsed`
    counts the lines `_parse_line` could not read. `last` is the LAST `result`
    event, kept whatever it holds; `result` is that event only when it carries a
    session id and a numeric cost - one missing either is a problem, not a
    zero."""
    results, inits, unparsed, seen, session = [], 0, 0, set(), None

    def reading(result, problem):
        return {"result": result, "last": results[-1] if results else None,
                "results": results, "inits": inits, "unparsed": unparsed,
                "session": session, "problem": problem}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip():
                    continue
                parsed, event = _parse_line(line)
                if not parsed:
                    unparsed += 1
                    continue
                if not isinstance(event, dict):
                    continue
                named = event.get("session_id")
                if session is None and isinstance(named, str) and named:
                    session = named
                uid = event.get("uuid")
                if isinstance(uid, str):
                    if uid in seen:
                        continue
                    seen.add(uid)
                if event.get("type") == "result":
                    results.append(event)
                elif _is_init(event):
                    inits += 1
    except OSError as exc:
        # A stream read only in part is no reading of its stretches: the ones
        # read before the failure are dropped, as a stream that never opened has
        # none. The session id an event already named is kept.
        results, inits = [], 0
        return reading(None, "the stream could not be read: %s" % exc)
    if not results:
        return reading(None, "the stream ended with no result event")
    last = results[-1]
    cost = last.get("total_cost_usd")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return reading(None, "the last result event carries no numeric total_cost_usd")
    if not isinstance(last.get("session_id"), str) or not last["session_id"]:
        return reading(None, "the last result event carries no session_id")
    return reading(last, None)


# The result event's time figures, each with the record key it is kept under, in
# the order the record writes them.
TIMING_FIELDS = (("duration_ms", "durationMs"), ("duration_api_ms", "durationApiMs"),
                 ("num_turns", "numTurns"))
# A RE-INVOKED SESSION RUNS IN STRETCHES: when a background task's notification
# wakes a headless session, it runs again under the same id, each stretch opening
# with an `init` event of its own and closing with a result event of its own. These
# two figures are each stretch's own and are summed over the stretches; every other
# figure - `duration_api_ms` among them, which grew from result to result in every
# recorded re-invoked stream, as `total_cost_usd` does - is the whole session's so
# far and is read from the last result.
#
# THE RULE THIS RUNNER FOLLOWS: an event repeated under one `uuid` is read once
# (`read_stream`), a stretch is told by its `init`, and the per-stretch figures
# are summed only when the init events pair one to one with the result events;
# any other count leaves both absent and named. It is the stricter reading
# because a result with no init of its own cannot be placed in a stretch, so a
# sum taken over it is a figure nothing in the stream confirms, and the record
# is read as a measurement. How `tools/stream-cost.py` reads the same streams is
# not stated here: `STREAM_TABLE` in `tests/test_run_agent_session.py` (case
# `ras79`) holds each stream with both readings written as values, and runs both
# codes over every row.
STRETCH_FIELDS = ("duration_ms", "num_turns")
# The stamp `_stream_path` puts in a stream's file name: `<task>.<role>.<stamp>.<pid>`.
_STREAM_STAMP = re.compile(r"\.(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z\.\d+\.jsonl$")


def _value_problem(value, key, whose):
    """Why `value` is no usable `key` figure, or None when it is: a count of
    milliseconds or turns is a finite number of zero or more. JSON's `true` - a
    bool, which Python counts as an int - is not one, and neither is an integer
    no float can hold: Python reads any JSON integer exactly, and the finiteness
    test cannot take one past a float's range. `whose` opens the sentence."""
    if isinstance(value, str):
        return "%s %s is a string (%s), not a number" % (whose, key, json.dumps(value))
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "%s %s is %s, not a number" % (
            whose, key, "a boolean (%s)" % json.dumps(value) if isinstance(value, bool)
            else json.dumps(value)[:40])
    try:
        finite = math.isfinite(value)
    except OverflowError:
        return "%s %s is an integer too large for a float, not a usable number" % (
            whose, key)
    if not finite:
        return "%s %s is not finite (%r)" % (whose, key, value)
    if value < 0:
        return "%s %s is negative (%s)" % (whose, key, json.dumps(value))
    return None


def _figure_problem(event, key, whose="the result's"):
    """Why the result `event` holds no usable `key` figure, or None when it does
    (`_value_problem`)."""
    if key not in event:
        return "%s carries no %s" % (whose[:-len("'s")], key)
    return _value_problem(event[key], key, whose)


def started_at(stream):
    """When the runner named the session's stream, `YYYY-MM-DDTHH:MM:SSZ`, off the
    stamp the stream's file name carries, or None when the name holds no such
    stamp. `_stream_path` takes that stamp before the run prepares the session's
    directories and starts claude, so it is not the moment the session started:
    it comes before it, by the preparation and the launch."""
    hit = _STREAM_STAMP.search(os.path.basename(stream or ""))
    return "%s-%s-%sT%s:%s:%sZ" % hit.groups() if hit else None


def _stretch_figure(results, inits, key):
    """`(value, why)`: the sum of `key` over the stretches `results` close - one
    result per init - or None and why it cannot be had."""
    if inits != len(results):
        return None, ("the stream holds %d result event(s) and %d init event(s), so "
                      "its stretches cannot be paired and %s, a per-stretch figure, "
                      "cannot be summed" % (len(results), inits, key))
    count = len(results)
    for number, event in enumerate(results, 1):
        whose = ("the result's" if count == 1
                 else "stretch %d of %d's result's" % (number, count))
        why = _figure_problem(event, key, whose)
        if why:
            return None, why
    total = sum(event[key] for event in results)
    why = _value_problem(total, key, "the sum over the stretches of")
    return (None, why) if why else (total, None)


def _timing_figures(reading):
    """`(figures, absent)` for the three `TIMING_FIELDS`, off `read_stream`'s
    reading: each per-stretch figure summed over paired stretches
    (`_stretch_figure`), every other one from the last result."""
    event = reading.get("last")
    figures, absent = {}, {}
    for key, name in TIMING_FIELDS:
        if not isinstance(event, dict):
            value, why = None, "no result event was read: %s" % reading.get("problem")
        elif key in STRETCH_FIELDS:
            value, why = _stretch_figure(reading["results"], reading["inits"], key)
        else:
            why = _figure_problem(event, key)
            value = None if why else event[key]
        if why:
            absent[name] = why
        else:
            figures[name] = value
    return figures, absent


def session_timing(reading, stream):
    """`{"figures": {record key: number}, "absent": {record key: why}}` for a
    session that ran, read from every result event of its stream
    (`read_stream`): `duration_ms` and `num_turns` summed over the stretches
    their init and result events pair into, `duration_api_ms` from the last
    result, each under its record key, and `startedAt` - when the runner named
    the stream (`started_at`). A figure the results do not carry as a usable
    number, one whose stretches cannot be paired, or every figure when no result
    event was read, is in `absent` with the reason and not in `figures` - never a
    zero standing in for it.

    It does not raise. The session has run and been paid for by the time this is
    asked, and the printed line and the record come after it, so a reading that
    fails for any reason no branch above foresaw puts each of the three figures in
    `absent` naming the failure, and the start stamp is still read."""
    try:
        figures, absent = _timing_figures(reading)
    except Exception as exc:  # noqa: BLE001 - named in `absent`, never swallowed
        why = "the time figures could not be read: %s: %s" % (type(exc).__name__, exc)
        figures, absent = {}, dict((name, why) for _key, name in TIMING_FIELDS)
    start = started_at(stream)
    if start:
        figures["startedAt"] = start
    else:
        absent["startedAt"] = "the stream's name %s carries no start stamp" % (
            os.path.basename(stream or ""),)
    return {"figures": figures, "absent": absent}


def invoked_skills(path):
    """The skills the session's own Skill tool calls named, in the order first
    called, each once - or None when the stream cannot be read, or holds no
    event at all (empty, or only lines that do not parse): neither is a session
    that called none, so neither may read as the empty list one that did gives.
    A call is an assistant event's `tool_use` block named `Skill` with the skill
    in `input.skill`. An event carrying a `parent_tool_use_id` is a subagent's,
    whose skill loaded into that subagent's context and not the session's, so it
    is not counted."""
    named = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    events = 0
    for line in lines:
        parsed, event = _parse_line(line)
        if not parsed:
            continue
        events += 1 if isinstance(event, dict) else 0
        if not isinstance(event, dict) or event.get("type") != "assistant" \
                or event.get("parent_tool_use_id"):
            continue
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            name = _skill_call(block)
            if name and name not in named:
                named.append(name)
    return named if events else None


def _skill_call(block):
    """The skill one content block's Skill tool call names, its leading `/` taken
    off, or "" when the block is no such call."""
    if not isinstance(block, dict) or block.get("type") != "tool_use" \
            or block.get("name") != "Skill" or not isinstance(block.get("input"), dict):
        return ""
    skill = block["input"].get("skill")
    return skill.strip().lstrip("/") if isinstance(skill, str) else ""


def _word(result, key):
    """A result field as printed: JSON's spelling, or `absent` when the result
    does not carry it - never a default standing in for a value nobody sent."""
    if key not in result:
        return "absent"
    value = result[key]
    return value if isinstance(value, str) and value and " " not in value \
        else json.dumps(value)


def result_line(result, exit_code, stream):
    return "session=%s subtype=%s is_error=%s total_cost_usd=%s exit=%d stream=%s" % (
        result["session_id"], _word(result, "subtype"), _word(result, "is_error"),
        json.dumps(result["total_cost_usd"]), exit_code, stream)


def exit_for(result, exit_code):
    """E_BUDGET for a budget stop, whatever claude exited with; E_OK only for a
    result that says `is_error: false` from a claude that exited 0; else E_SESSION."""
    if result.get("subtype") == BUDGET_STOP:
        return E_BUDGET
    if exit_code == 0 and result.get("is_error") is False:
        return E_OK
    return E_SESSION


def could_not_run_line(problem, stream, stderr_path, exit_code, unparsed):
    tail = (" (%d line(s) of it could not be parsed as JSON)" % unparsed) if unparsed else ""
    return ("could-not-run: %s%s - stream %s, stderr %s, claude exit %s"
            % (problem, tail, stream, stderr_path, exit_code))


# --- running it ----------------------------------------------------------------
def _stream_path(state_dir, task, role):
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    base = "%s.%s.%s.%d" % (re.sub(r"[^A-Za-z0-9._-]", "_", task), role, stamp,
                            os.getpid())
    return os.path.join(os.path.abspath(state_dir), "sessions", base + ".jsonl")


def _is_parent_session_var(name):
    """True when `name` is session state a top-level session starts without: a
    listed name or anything under a dropped prefix, unless it is on the keep list."""
    if name in KEEP_SESSION_VARS or name.startswith(KEEP_SESSION_PREFIXES):
        return False
    return name in PARENT_SESSION_VARS or name.startswith(PARENT_SESSION_PREFIXES)


def _session_env(tmpdir, role, subject, traceparent=None, refusing=None):
    """The child's environment: the parent's, less its Claude session variables
    (`_is_parent_session_var`), with the session's own TMPDIR and the writer-session
    marker (`WRITER_SESSION_ENV`) set to `role`, `SESSION_SUBJECT_ENV` to
    `subject` and - when given - `TRACEPARENT` to `traceparent`, each over any
    value the parent had, so a session started from inside another is marked
    with its own. With `refusing`, a contained purpose's refusing directory, it
    is `contained_env` of that."""
    env = dict((k, v) for k, v in os.environ.items() if not _is_parent_session_var(k))
    for name in ("TMPDIR", "TEMP", "TMP"):
        env[name] = tmpdir
    env[WRITER_SESSION_ENV] = role
    env[SESSION_SUBJECT_ENV] = subject
    if traceparent is not None:
        env[_task_timing.TRACEPARENT_ENV] = traceparent
    return env if refusing is None else contained_env(env, tmpdir, refusing)


def run_session(claude, argv, prompt, tree, env, stream, stderr_path):
    """Run claude once with the prompt on stdin and its stdout saved to `stream`.
    Returns `(exit code, interrupted-by-or-None)`."""
    previous = _proc_group.arm_interrupt()
    proc = None
    try:
        with open(stream, "wb") as out, open(stderr_path, "wb") as err:
            proc = subprocess.Popen([claude] + argv, cwd=tree, env=env,
                                    stdin=subprocess.PIPE, stdout=out, stderr=err,
                                    **_proc_group.group_kwargs())
            proc.communicate(input=prompt.encode("utf-8"))
        return proc.returncode, None
    except KeyboardInterrupt as exc:
        if proc is not None:
            _proc_group.tear_down(proc)
        return (proc.returncode if proc is not None else None), str(exc) or "SIGINT"
    finally:
        _proc_group.disarm_interrupt(previous)


class PreparationError(Exception):
    """A file or directory the run needs could not be made or read; the message
    names the path. An exception of its own so `main` can tell it from a defect."""


def _io(what, path, fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except OSError as exc:
        raise PreparationError("could not %s %s: %s" % (what, path, exc))


def _read_text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _write_json(path, value):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=1)


def _parent_tmp():
    """The temp directory this runner was handed (`tempfile.gettempdir()`, so a
    caller's TMPDIR is honoured), when it has no `.git` above it.

    The session's TMPDIR is made here and not under the scratch, because the drive
    keeps the scratch inside the project: a TMPDIR below it put every
    `tempfile.mkdtemp()` fixture a session's suites build inside the real checkout,
    where `_manifest_io.checkout_of` found the project's own `.git`. A temp
    directory that is itself inside a checkout is refused, naming it - falling back
    to another place would be a TMPDIR the caller did not choose. The path is
    resolved first, so a symlinked temp root is judged by where it lies."""
    parent = _io("find the temp directory", "(tempfile.gettempdir)", tempfile.gettempdir)
    inside = _manifest_io.checkout_of(os.path.join(os.path.realpath(parent), "x"))
    if inside is not None:
        raise PreparationError(
            "the temp directory %s lies inside the git checkout %s, so a session's "
            "TMPDIR made there would put every fixture its suites build inside a "
            "checkout; point TMPDIR at a directory with no .git above it"
            % (parent, inside))
    return parent


# --- the reviewer's containment ------------------------------------------------
# A REVIEWER IS ASKED TO RUN WHAT IT REVIEWS, SO THE RUNNER DECIDES WHERE. The task
# reviewer's brief asks for each changed behaviour to be run through its real entry
# point, and the session runs under `--permission-mode auto` with Bash. A copy the
# reviewer made itself (`cp -R` of the tree) kept the tree's `.git` FILE, a
# `gitdir:` link into the real repository, so a commit in the copy moved the real
# task branch and index after the gate had graded them. So the runner makes the
# copy before the session starts (`build_sandbox`): the tree's working state - its
# tracked files as the working tree holds them and its untracked files git does not
# ignore, a `.git` entry never copied - in a repository `git init` makes there,
# with one commit. It lies in the session's TMPDIR and is removed with it, however
# the run ends; the prompt is told its path (`sandbox_section`).
#
# EVERY PURPOSE BUT THE WRITER IS CONTAINED (`contained_env`): PATH opens with a
# directory of refusing `claude`, `gh` and `az` scripts (`refusing_scripts`), so a
# verb under review that calls one reaches no real CLI - a nested session its own
# budget does not cap, a CI dispatch or a cloud write on the operator's
# credentials - and `GIT_CEILING_DIRECTORIES` is the session's TMPDIR, so git
# below it finds no repository above it. The variables that point git at another
# repository (`GIT_LOCATION_VARS`) are dropped, or a `GIT_DIR` the parent held
# would send the sandbox's git to the real one. The writer keeps its tools.
#
# WHAT THIS DOES NOT HOLD: a call by absolute path reaches the real CLI, the
# reviewer may delete the refusing directory (it is in its TMPDIR), HOME is the
# operator's (the CLI reads its login and settings under it, so a scratch HOME
# would start the session without them - not probed here), and a write outside
# the sandbox is refused by nothing: a Bash command's write target cannot be read
# from its text before it runs.
CONTAINED_PURPOSES = ("task-review", PHASE_REVIEW, "validation")
SANDBOXED_PURPOSES = ("task-review",)
# Mirror of `audit-lookup.SANDBOX_TITLE`, the heading the brief's entry-point
# section sends the reviewer to; pinned equal by a case.
SANDBOX_TITLE = "The sandbox"
SANDBOX_DIR = "sandbox"
REFUSING_DIR = "refused-cli"
REFUSED_CLIS = ("claude", "gh", "az")
REFUSED_EXIT = 97
GIT_LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
                     "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES",
                     "GIT_DISCOVERY_ACROSS_FILESYSTEM")
# What every git call that makes the sandbox runs under: an identity of its own
# for the one commit, so it needs none of the operator's and cannot be mistaken
# for the task's; no automatic housekeeping, whose detached run would outlive the
# call and work in a directory the runner removes; and the fastest compression,
# since the objects live for one session and hashing the whole tree is most of
# the sandbox's making.
_SANDBOX_GIT = ("-c", "maintenance.auto=false", "-c", "gc.auto=0",
                "-c", "user.name=audit-review-sandbox",
                "-c", "user.email=audit-review-sandbox@invalid",
                "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main",
                "-c", "core.compression=1")


def refusal_line(name):
    """What a refused CLI prints: who refused it and what to do instead. No quote,
    dollar or redirection character, so the sh and cmd forms print it as written."""
    return ("%s: refused by the audit plugin in a review session, which puts this "
            "first on PATH so a reviewer reaches no real %s - judge by reading, "
            "or run the verb in the sandbox with a stub of your own ahead of this"
            % (name, name))


def refusing_scripts(os_name=None):
    """`{file name: text}` of the refusing script for each name in `REFUSED_CLIS`:
    a POSIX sh script everywhere - Git Bash, the Bash tool's shell on windows,
    runs it too - and on windows a `.cmd` beside it, which a PATHEXT lookup finds."""
    nt = (os.name if os_name is None else os_name) == "nt"
    out = {}
    for name in REFUSED_CLIS:
        out[name] = ('#!/bin/sh\necho "%s" >&2\nexit %d\n'
                     % (refusal_line(name), REFUSED_EXIT))
        if nt:
            out[name + ".cmd"] = ("@echo off\r\necho %s 1>&2\r\nexit /b %d\r\n"
                                  % (refusal_line(name), REFUSED_EXIT))
    return out


def write_refusing_dir(path):
    """Make `path` holding every refusing script, each executable; returns it."""
    os.makedirs(path)
    for name, text in sorted(refusing_scripts().items()):
        target = os.path.join(path, name)
        _write_text(target, text)
        os.chmod(target, 0o755)
    return path


def contained_env(env, tmpdir, refusing):
    """`env` with a contained session's changes: PATH opening with `refusing`, the
    git location variables gone and `GIT_CEILING_DIRECTORIES` the session's TMPDIR,
    resolved, as git compares it."""
    out = dict((k, v) for k, v in env.items() if k not in GIT_LOCATION_VARS)
    rest = out.get("PATH")
    out["PATH"] = refusing + os.pathsep + rest if rest else refusing
    out["GIT_CEILING_DIRECTORIES"] = os.path.realpath(tmpdir)
    return out


def _git_env():
    """The runner's environment less the git location variables, so every git call
    below acts on the directory it is run in and nowhere else."""
    return dict((k, v) for k, v in os.environ.items() if k not in GIT_LOCATION_VARS)


def _git_run(args, cwd):
    """`git args` in `cwd` under `_git_env`; the CompletedProcess, or
    PreparationError when git cannot start."""
    try:
        return subprocess.run(["git"] + list(args), cwd=cwd, env=_git_env(),
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE)
    except OSError as exc:
        raise PreparationError("git %s in %s could not start: %s"
                               % (args[0], cwd, exc))


def _git(args, cwd, what):
    """`_git_run`'s stdout as bytes, or PreparationError naming `what` on a
    non-zero exit."""
    done = _git_run(args, cwd)
    if done.returncode != 0:
        raise PreparationError("%s in %s: git exited %d: %s" % (
            what, cwd, done.returncode,
            done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout


def work_listing(tree):
    """`(top, rels)`: the checkout holding `tree` and the paths of its working
    state - tracked and untracked-not-ignored, once each, in git's order - or
    `(tree, None)` for a directory no checkout holds, which is copied whole."""
    done = _git_run(["rev-parse", "--show-toplevel"], tree)
    if done.returncode != 0:
        return os.path.realpath(tree), None
    top = os.fsdecode(done.stdout.strip())
    listed = _git(["ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                  top, "list the working state")
    rels, seen = [], set()
    for raw in listed.split(b"\0"):
        rel = os.fsdecode(raw)
        if rel and rel not in seen:
            seen.add(rel)
            rels.append(rel)
    return top, rels


def _copy_entry(src, dst):
    """Copy one listed path: a link as a link, a directory (a submodule's checkout)
    without its `.git`, a file with its mode; a path the working tree deleted is
    left absent, as it is there."""
    if os.path.islink(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            os.symlink(os.readlink(src), dst)
        except OSError:
            if os.path.isfile(src):
                shutil.copy2(src, dst)
    elif os.path.isdir(src):
        shutil.copytree(src, dst, symlinks=True,
                        ignore=shutil.ignore_patterns(".git"))
    elif os.path.isfile(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def build_sandbox(tree, dest):
    """Copy `tree`'s working state to `dest` and make it a repository of its own
    with one commit. Returns `{"root", "here"}`: the sandbox's top, and the path
    in it that stands for `tree` (the top itself unless `tree` is a directory
    below its checkout's top). PreparationError names what failed."""
    top, rels = work_listing(tree)
    try:
        if rels is None:
            shutil.copytree(top, dest, symlinks=True,
                            ignore=shutil.ignore_patterns(".git"))
        else:
            os.makedirs(dest)
            for rel in rels:
                parts = rel.split("/")
                if ".git" not in parts:
                    _copy_entry(os.path.join(top, *parts), os.path.join(dest, *parts))
    except (OSError, shutil.Error) as exc:
        raise PreparationError("copy the working state of %s to %s: %s"
                               % (top, dest, exc))
    # `--template=` copies no hook into the new repository, and the commit names
    # a hooks directory that does not exist, so no hook of the operator's runs.
    _git(list(_SANDBOX_GIT) + ["init", "-q", "--template=", dest], dest,
         "make the sandbox's repository")
    _git(list(_SANDBOX_GIT) + ["add", "-A", "-f"], dest, "stage the sandbox's files")
    _git(list(_SANDBOX_GIT) + [
        "-c", "core.hooksPath=" + os.path.join(dest, ".git", "no-hooks"),
        "commit", "-q", "--no-verify", "--allow-empty",
        "-m", "the reviewed tree's working state"], dest, "commit the sandbox's files")
    rel = os.path.relpath(os.path.realpath(tree), os.path.realpath(top))
    return {"root": dest,
            "here": dest if rel == os.curdir else os.path.join(dest, rel)}


def sandbox_section(sandbox):
    """The prompt's closing section: where a contained reviewer runs what its
    brief asks it to run."""
    lines = ["", "", "## %s" % (SANDBOX_TITLE,), "",
             "run it here: %s" % (sandbox["here"],)]
    if sandbox["here"] != sandbox["root"]:
        lines.append("(the copy of the tree you review; its checkout's top is %s)"
                     % (sandbox["root"],))
    lines += ["", "A copy of the reviewed tree's working state - tracked files as "
              "the tree holds them, untracked files git does not ignore - in a git "
              "repository of its own with one commit, sharing nothing with the "
              "tree's. Give it as the project; nothing run there reaches the tree. "
              "The runner made it for this session and removes it when the session "
              "ends. claude, gh and az refuse on this session's PATH."]
    return "\n".join(lines) + "\n"


def _prepare(args, stream, loaded=()):
    """Make what the session needs before claude starts: the stream's directory,
    the scratch, the skills file when `loaded` holds skills, the reviewer's agents
    file and the session's TMPDIR - and in it, for a contained purpose, the
    refusing directory and, for a sandboxed one, the sandbox. Returns
    `{"agents_file", "skills_file", "tmpdir", "refusing", "sandbox", "problem"}`;
    raises PreparationError on I/O.

    The parent temp directory is judged first, so a refusal leaves nothing made."""
    parent_tmp = _parent_tmp()
    sessions = os.path.dirname(stream)
    _io("create the stream directory", sessions, os.makedirs, sessions, exist_ok=True)
    _io("create the scratch directory", args.scratch, os.makedirs, args.scratch,
        exist_ok=True)
    skills_file = None
    if loaded:
        skills_file = os.path.join(os.path.abspath(args.scratch),
                                   os.path.basename(stream)[:-len(".jsonl")]
                                   + ".skills.md")
        _io("write the skills file", skills_file, _write_text, skills_file,
            skills_prompt(loaded))
    agents_file = None
    if args.role == "reviewer":
        source = os.path.join(_output.PLUGIN_ROOT, "agents", REVIEWER + ".md")
        definition = agent_definition(_io("read the agent file", source, _read_text,
                                          source))
        if definition is None:
            return {"agents_file": None, "skills_file": None, "tmpdir": None,
                    "refusing": None, "sandbox": None,
                    "problem": "%s has no frontmatter to build --agents from" % source}
        agents_file = stream[:-len(".jsonl")] + AGENTS_SUFFIX
        _io("write the agents file", agents_file, _write_json, agents_file, definition)
    tmpdir = _io("create the session TMPDIR under", parent_tmp, tempfile.mkdtemp,
                 prefix="session-%s-" % args.role, dir=parent_tmp)
    # Until this returns the caller holds no path to remove, so a failure (or a stop
    # signal) between the directory's making and the return removes it here.
    handed = False
    try:
        record = os.path.join(args.scratch, os.path.basename(tmpdir) + ".tmpdir")
        _io("write the TMPDIR record", record, _write_text, record, tmpdir + "\n")
        purpose = session_purpose(args)
        refusing = sandbox = None
        if purpose in CONTAINED_PURPOSES:
            where = os.path.join(tmpdir, REFUSING_DIR)
            refusing = _io("write the refusing CLIs", where, write_refusing_dir, where)
        if purpose in SANDBOXED_PURPOSES:
            sandbox = build_sandbox(args.tree, os.path.join(tmpdir, SANDBOX_DIR))
        handed = True
        return {"agents_file": agents_file, "skills_file": skills_file, "tmpdir": tmpdir,
                "refusing": refusing, "sandbox": sandbox, "problem": None}
    finally:
        if not handed:
            _output.remove_tree(tmpdir)


def drop_session_tmp(tmpdir):
    """Remove the session's TMPDIR whole. None when it is gone or none was made;
    otherwise the sentence naming the directory that is still there."""
    if tmpdir is None or _output.remove_tree(tmpdir):
        return None
    return "the session TMPDIR %s could not be removed; it is left in place" % tmpdir


def build_parser():
    """The argument parser, separated so a case can read the option table."""
    parser = argparse.ArgumentParser(
        prog="run-agent-session.py", add_help=True, allow_abbrev=False,
        description="Run a writer or a reviewer as a headless Claude Code session "
                    "under a per-session budget, and print its cost from the "
                    "session's own result. The prompt is read from stdin or "
                    "--prompt-file, never from argv.")
    parser.add_argument("--role", choices=ROLES, required=True)
    parser.add_argument("--task", required=True,
                        help="the task id - the phase id for a reviewer at phase "
                             "level - naming the stream")
    parser.add_argument("--tree", required=True, help="the task's tree; the session's cwd")
    parser.add_argument("--scratch", required=True,
                        help="the task's scratch; it keeps the session's records, "
                             "including where its TMPDIR is (that lies under the "
                             "parent's temp directory, not under this)")
    parser.add_argument("--state-dir", dest="state_dir", required=True,
                        help="where the stream is saved, under sessions/")
    parser.add_argument("--model", required=True,
                        help="a full model id, which pins the model, or an alias "
                             "(%s) Claude Code resolves" % ", ".join(MODEL_ALIASES))
    parser.add_argument("--effort", choices=EFFORTS, required=True)
    parser.add_argument("--budget-usd", dest="budget", required=True,
                        help="the session's ceiling, passed as --max-budget-usd")
    parser.add_argument("--resume", default=None, help="a recorded session id to continue")
    parser.add_argument("--prompt-file", dest="prompt_file", default=None,
                        help="read the prompt from this file instead of stdin")
    parser.add_argument("--skill", dest="skills", action="append", default=None,
                        metavar="NAME",
                        help="a skill the session starts with, repeatable; found in the "
                             "tree's .claude/skills, the user's, then this plugin's "
                             "(plugin:skill only from that plugin), and a name found "
                             "nowhere refuses to start")
    parser.add_argument("--mcp", choices=MCP_MODES, default=None,
                        help="the writer's MCP servers: none (the default) starts "
                             "with no operator server, inherit with every one; a "
                             "reviewer is given none whatever is passed, and a "
                             "request for more is refused")
    parser.add_argument("--mcp-config", dest="mcp_config", action="append",
                        default=None, metavar="PATH",
                        help="an MCP config JSON file the writer starts with, "
                             "repeatable and passed in the order given; only "
                             "those servers start, and a file that is not there "
                             "refuses to start")
    parser.add_argument("--project", default=None,
                        help="the project whose journal gets the session's row; "
                             "default: the checkout of the cwd")
    parser.add_argument("--purpose", choices=PURPOSES, default=None,
                        help="what the session is for, as its journal row says it")
    parser.add_argument("--record", default=None,
                        help="also append the printed outcome and the exit code "
                             "to this file, one JSON line per run")
    parser.add_argument("--traceparent", default=None, metavar="W3C",
                        help="the W3C traceparent the session's TRACEPARENT is "
                             "set to, so its spans join the task's trace")
    return _claude_home.attach_usage_hint(parser)


def _usage(message):
    sys.stderr.write("ERROR: %s\n" % message)
    return E_USAGE


def mcp_files(args):
    """The files `--mcp-config` named, each absolute and a repeat once, in the
    order they were given."""
    seen = []
    for path in args.mcp_config or []:
        path = os.path.abspath(path)
        if path not in seen:
            seen.append(path)
    return seen


def mcp_problem(args):
    """Why `--mcp` and `--mcp-config` cannot be honoured, or None: a file that is
    not there, `inherit` beside a file, or either handed to a reviewer. Asked
    before anything starts, so the refusal is the whole outcome."""
    files = mcp_files(args)
    try:
        mcp_flags(session_purpose(args), args.mcp or "none", files)
    except ValueError as exc:
        return str(exc)
    for path in files:
        if not os.path.isfile(path):
            return ("--mcp-config %s is not a file: the session would start "
                    "without the servers it was meant to have" % (path,))
    return None


def _budget_ok(text):
    """A finite positive amount. `float()` reads `inf`, `Infinity` and `nan`, and
    an infinite ceiling is no ceiling."""
    try:
        value = float(text)
    except ValueError:
        return False
    return math.isfinite(value) and value > 0


def _read_prompt(args, stdin):
    if args.prompt_file:
        with open(args.prompt_file, encoding="utf-8") as fh:
            return fh.read()
    return stdin.buffer.read().decode("utf-8") if hasattr(stdin, "buffer") else stdin.read()


def write_record(path, line, code, skills=None, invoked=None, timing=None,
                 model=None):
    """Append `{"line", "exit"}` to `path` as one JSON line, making its
    directory, with a `"skills"` key beside them when the session was started with
    skills (`skills_record`) and no such key when it was not, and a
    `"skillsInvoked"` key (`invoked_skills`, an empty list included) when a session
    ran and its stream was read and held an event - and none when it was not, since
    no reading is not a reading of no calls. When a session ran, `timing`
    (`session_timing`) adds its figures after those keys - `durationMs`,
    `durationApiMs`, `numTurns`, `startedAt` - and `timingAbsent`, each figure it
    could not record with the reason, when there is one; a run that started no
    session carries none of them. `model` (`resolved_model`) adds the model the
    session ran on, once claude ran. None, or why it could not be written. Appended, so the
    same command run twice keeps both outcomes; the one reader takes a last line
    that does not parse as one not written yet."""
    body = {"line": line, "exit": code}
    if skills:
        body["skills"] = skills
    if invoked is not None:
        body["skillsInvoked"] = invoked
    if model:
        body.update(model)
    if timing:
        body.update(timing["figures"])
        if timing["absent"]:
            body["timingAbsent"] = timing["absent"]
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(body, ensure_ascii=False) + "\n")
    except OSError as exc:
        return "the record %s could not be written: %s" % (path, exc)
    return None


# --- the journal row -----------------------------------------------------------
def exit_reason(code, ran):
    """How the run ended, as its row says it: the result's own subtype when the run
    ended on a result, else why there is none. `code` is None when an exception
    left `_run`."""
    if ran.get("result") is not None:
        return _word(ran["result"], "subtype")
    if ran.get("interrupted"):
        return "interrupted"
    return {E_USAGE: "refused", E_IO: "io-error"}.get(code, "could-not-run")


# The counts one `modelUsage` block carries, against the transcript
# `usage` field the ledger's `_usage_counts` reads each from.
_MODEL_USAGE_FIELDS = (("inputTokens", "input_tokens"),
                       ("outputTokens", "output_tokens"),
                       ("cacheReadInputTokens", "cache_read_input_tokens"),
                       ("cacheCreationInputTokens", "cache_creation_input_tokens"))


def model_tokens(result):
    """`{model: {<_usage_core.TOKEN_KEYS>: int}}` read off the result event's
    `modelUsage`, or None when it carries none.

    Each block goes through the ledger's own `usage_ledger._usage_counts`, so
    the counts land in the ledger's own fields by the ledger's own rule:
    `modelUsage` gives cache creation as one total with no TTL breakdown, and
    that rule bills a missing breakdown as the 5-minute tier - so `cacheW1h`
    reads 0 here because nothing told it otherwise, not because a session
    wrote nothing for an hour. A block missing one of those counts, or
    holding a non-number there, is left out rather than read as zero.

    WHETHER `modelUsage` FOLDS IN SUBAGENT SPEND IS INFERRED, NOT MEASURED:
    `usage_ledger.read_cost_state` states the one observation behind the
    inference and the measurement that would settle it, which has not been
    made. So a figure read here is the session's as the CLI reports it, and
    no reader may take it as known to include, or to exclude, its subagents."""
    usage = (result or {}).get("modelUsage")
    if not isinstance(usage, dict):
        return None

    def readable(block):
        return isinstance(block, dict) and all(
            isinstance(block.get(name), (int, float))
            and not isinstance(block.get(name), bool)
            for name, _field in _MODEL_USAGE_FIELDS)
    tokens = dict((str(model), usage_ledger._usage_counts(dict(
        (field, block[name]) for name, field in _MODEL_USAGE_FIELDS)))
        for model, block in usage.items() if readable(block))
    return tokens or None


def shares_in_journal(config):
    """Whether the run's `session.ran` row may carry who ran it and what it
    spent: `usage.shareInJournal`, on unless it is exactly false (a malformed
    value is `validate-config.py`'s to refuse, and reads as the default here).
    Rows already committed are not touched by a later change of this key - the
    journal's hash chain covers them - so the key governs new rows only."""
    try:
        usage = _loader.load_hooks_config().usage_cfg(config) or {}
        return usage.get("shareInJournal") is not False
    except Exception:  # noqa: BLE001 - unreadable config keeps the default
        return True


def session_author(project, config):
    """`actor.author` for the run's row: `usage_ledger.resolve_author` under
    `usage.authorMode`, the call the ledger and the journal-writes hook make,
    so one person carries one name across the ledger and the trail. None
    under mode `none`, None when `usage.shareInJournal` is false, and None
    when it cannot be asked - never a stand-in name, since a wrong author
    would be counted as somebody's spend."""
    if not shares_in_journal(config):
        return None
    try:
        usage = _loader.load_hooks_config().usage_cfg(config) or {}
        return usage_ledger.resolve_author(str(project),
                                           usage.get("authorMode") or "email")
    except Exception:  # noqa: BLE001 - an advisory row, written without a name
        return None


def session_event(args, code, ran, share=True):
    """`(ids, details)` of the run's `session.ran` row, holding only what the run
    was told or learned. With `share` false (`usage.shareInJournal`) the spend
    is left out: no `costUsd` and no `modelTokens`.

    A phase id is told from a task id by `--purpose` when one was given, and only
    otherwise by the dot the plan's allocator puts in a task id and not in a phase
    id."""
    ids = {"phaseId" if phase_level(args.purpose, args.task) else "taskId": args.task}
    result = ran.get("result")
    heard = result or {}
    figures = (ran.get("timing") or {}).get("figures") or {}
    ran_model = resolved_model(args.model, result)
    facts = (
        ("subject", args.task), ("role", args.role), ("purpose", args.purpose),
        ("session", ran.get("session")),
        ("model", ran_model.get("model")),
        ("modelAlias", ran_model.get("modelAlias")),
        ("modelAbsent", ran_model.get("modelAbsent")),
        ("effort", args.effort),
        ("budgetUsd", float(args.budget) if _budget_ok(args.budget) else None),
        ("costUsd", heard.get("total_cost_usd")),
        ("exitReason", exit_reason(code, ran)), ("exit", code),
        ("durationMs", figures.get("durationMs")),
        ("numTurns", figures.get("numTurns")),
        ("record", os.path.abspath(args.record) if args.record else None),
        ("resumed", args.resume), ("lastMessage", heard.get("result")),
        ("modelTokens", model_tokens(result)))
    spend = ("costUsd", "modelTokens")
    return ids, dict((key, value) for key, value in facts
                     if value is not None and (share or key not in spend))


def log_session(args, code, ran):
    """Append the run's row to the project's journal. None, or why it did not land;
    never raises, since the row is advisory and the exit code is the session's."""
    try:
        project = args.project or _manifest_io.checkout_of(
            os.path.join(os.getcwd(), "x"))
        if project is None:
            return "no --project was given and the cwd is in no git checkout"
        if not os.path.isdir(project):
            return "--project %s is not a directory" % project
        project = os.path.abspath(project)
        config = _journal_io.load_config(project)
        ids, details = session_event(args, code, ran,
                                     share=shares_in_journal(config))
        path, why = _journal_io.append_event(
            project, _journal_io.SESSION_RAN_ACTION, ids, details, config=config,
            author=session_author(project, config))
        return None if path else why
    except Exception as exc:  # noqa: BLE001 - said by the caller, never swallowed
        return "%s: %s" % (type(exc).__name__, exc)


def main(argv, stdin=None, out=print):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return E_USAGE if exc.code else E_OK
    said = []

    def tell(line):
        said.append(line)
        out(line)

    def refuse(message):
        said.append("usage: %s" % message)
        return _usage(message)
    ran = {}
    code = None
    try:
        code = _run(args, stdin, tell, refuse, ran)
        if args.record:
            problem = write_record(args.record, said[-1] if said else "", code,
                                   ran.get("skills"), ran.get("invoked"),
                                   ran.get("timing"),
                                   resolved_model(args.model, ran.get("result"))
                                   if "timing" in ran else None)
            if problem:
                sys.stderr.write("ERROR: %s\n" % problem)
    finally:
        unlogged = log_session(args, code, ran)
        if unlogged:
            sys.stderr.write("ERROR: the session.ran row did not land: %s\n"
                             % unlogged)
    return code


def _run(args, stdin, out, refuse, ran):
    """The run itself, once the arguments parsed: every outcome is one `out`
    line, or one `refuse` - a usage refusal, which goes to stderr. `ran` is the
    caller's dict for what the run learned that its printed line does not carry:
    `ran["skills"]` is `skills_record` of the skills the session was started with,
    set as soon as they are read so every later outcome is recorded with them, and
    `ran["invoked"]` is `invoked_skills` of the saved stream and `ran["timing"]`
    `session_timing` of it, each set once claude ran. For the journal row,
    `ran["result"]` is the result event the run ended on, set only when it ended on
    one, `ran["session"]` the session id its stream named, however it ended, and
    `ran["interrupted"]` marks a run a signal stopped."""
    if not is_full_model_id(args.model) and not is_model_alias(args.model):
        return refuse("--model %r is neither a full model id "
                      "(claude-<family>-<version>) nor an alias (%s)"
                      % (args.model, ", ".join(MODEL_ALIASES)))
    if not _budget_ok(args.budget):
        return refuse("--budget-usd %r is not a finite positive amount" % args.budget)
    if not os.path.isdir(args.tree):
        return refuse("--tree %s is not a directory" % args.tree)
    if args.resume is not None and not SESSION_ID.match(args.resume):
        return refuse("--resume %r is not a recorded session id (a UUID, as the "
                      "stream's session_id is)" % args.resume)
    if args.traceparent is not None \
            and _task_timing.traceparent_problem(args.traceparent) is not None:
        return refuse("--traceparent %s" % (
            _task_timing.traceparent_problem(args.traceparent),))
    try:
        prompt = _read_prompt(args, stdin if stdin is not None else sys.stdin)
    except (OSError, UnicodeDecodeError) as exc:
        return refuse("the prompt could not be read: %s" % exc)
    if not prompt.strip():
        return refuse("the prompt is empty - it is read from stdin or --prompt-file")
    problem = mcp_problem(args)
    if problem:
        return refuse(problem)
    searched = find_skills(args.skills or [], args.tree,
                           _claude_home.claude_home(), _output.PLUGIN_ROOT,
                           _skill_places.plugin_name(_output.PLUGIN_ROOT))
    if searched["problem"]:
        return refuse(searched["problem"])
    try:
        loaded = load_skills(searched["found"])
    except PreparationError as exc:
        out("io-error: %s" % exc)
        return E_IO
    ran["skills"] = skills_record(loaded)

    claude = shutil.which("claude")
    stream = _stream_path(args.state_dir, args.task, args.role)
    stderr_path = stream[:-len(".jsonl")] + ".stderr"
    if claude is None:
        out(could_not_run_line("no `claude` on PATH", stream, stderr_path, None, 0))
        return E_COULD_NOT_RUN
    # Armed from before the TMPDIR is made until the outcome is printed, so a stop
    # outside the child's own run (which `run_session` answers itself) still
    # reaches the `finally` instead of ending the interpreter there. Disarmed
    # before the removal: a second stop during it acts as it would on a script
    # with no handler, rather than raising out of the `finally`.
    previous = _proc_group.arm_interrupt()
    prepared = {}
    try:
        prepared = _prepare(args, stream, loaded)
        return _in_session(args, prompt, claude, stream, stderr_path, prepared, out,
                           ran)
    except PreparationError as exc:
        out("io-error: %s" % exc)
        return E_IO
    except KeyboardInterrupt as exc:
        ran["interrupted"] = True
        out(could_not_run_line("interrupted by %s outside the session's own run"
                               % (str(exc) or "SIGINT"), stream, stderr_path, None, 0))
        return E_COULD_NOT_RUN
    finally:
        _proc_group.disarm_interrupt(previous)
        problem = drop_session_tmp(prepared.get("tmpdir"))
        if problem:
            sys.stderr.write("ERROR: %s\n" % problem)


def _in_session(args, prompt, claude, stream, stderr_path, prepared, out, ran):
    """The session itself, once `_prepare` made what it needs: start claude, read
    its stream - the skills it invoked into `ran["invoked"]` and how long it took
    into `ran["timing"]`, however it ended - and print the one line. The caller
    removes the TMPDIR."""
    if prepared.get("problem"):
        out(could_not_run_line(prepared["problem"], stream, stderr_path, None, 0))
        return E_COULD_NOT_RUN
    session = session_argv(args.model, args.effort, args.budget, _output.PLUGIN_ROOT,
                           session_purpose(args), agents_file=prepared["agents_file"],
                           resume=args.resume, skills_file=prepared["skills_file"],
                           mcp=args.mcp or "none", mcp_files=mcp_files(args))
    if prepared.get("sandbox"):
        prompt = prompt.rstrip("\n") + sandbox_section(prepared["sandbox"])
    try:
        code, interrupted = run_session(claude, session, prompt, args.tree,
                                        _session_env(prepared["tmpdir"], args.role,
                                                     args.task, args.traceparent,
                                                     prepared.get("refusing")),
                                        stream,
                                        stderr_path)
    except OSError as exc:
        out("io-error: could not start the session writing %s: %s" % (stream, exc))
        return E_IO
    ran["invoked"] = invoked_skills(stream)
    reading = read_stream(stream)
    ran["session"] = reading["session"]
    ran["timing"] = session_timing(reading, stream)
    if interrupted:
        ran["interrupted"] = True
        out(could_not_run_line("interrupted by %s; the session group was torn down"
                               % interrupted, stream, stderr_path, code, 0))
        return E_COULD_NOT_RUN
    if reading["problem"]:
        out(could_not_run_line(reading["problem"], stream, stderr_path, code,
                               reading["unparsed"]))
        return E_COULD_NOT_RUN
    ran["result"] = reading["result"]
    out(result_line(reading["result"], code, stream))
    return exit_for(reading["result"], code)


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    sys.exit(main(sys.argv[1:]))
