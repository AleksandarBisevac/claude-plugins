# Security policy

The `audit` plugin ships enforcement hooks (secret-read blocking, plan-first
gating, token-logging bans). This document states exactly what those guards do
and do **not** guarantee, so you can decide what to rely on.

## Threat model: guardrails, not jails

The hooks are **deterministic guardrails against accidental agent misbehavior**
— an agent absent-mindedly `cat`-ing a `.env`, logging a token, or editing half
the repo without a plan. They are **not** a sandbox against a determined
adversary (model or human): every guard inspects tool-call *text*, and text
inspection is bypassable in principle. For hard guarantees use OS-level
sandboxing and Claude Code permission modes; use these hooks as the cheap,
always-on first line.

## Secrets: friction and evidence, not containment

The sentence above — *every guard inspects tool-call text* — has a consequence
for secrets specifically that this document used to leave for you to work out.
Stating it plainly:

**These hooks see intent, not I/O.** `guard-secrets-read` matches the text of a
tool call. It never observes a file being opened, a byte being read, or a value
reaching the transcript. So a secret that arrives **indirectly** is invisible to
it by construction, not by oversight:

```
$ direnv exec . printenv VERCEL_SCOPE     # .envrc holds `export VERCEL_SCOPE=…`
```

The command names no `.env` file — `direnv` reads it. The same holds for a test
runner that loads `dotenv`, a script that opens the file itself, and any process
that already has the value in its environment. Wrappers around `printenv`,
`.envrc` by name, `direnv dump`/`export`, `process.env` dumps and the
`dangerouslyDisableSandbox` combination below are all matched now; **the class is
not closed and cannot be**, because closing it would mean watching I/O, which a
`PreToolUse` hook does not do.

**Containment is the harness sandbox's job, and always was.** That is not a
regression and not a gap in this plugin — it is the boundary between what a hook
can do and what an OS-level sandbox can do. Claude Code's `sandbox` settings and
`permissions.deny` rules are the layer that actually stops a read. This plugin
leans on that layer; it does not replace it, and for a long time it never checked
whether the layer was there at all. `/audit:doctor` now attests it, and says so
when it cannot:

```bash
python3 plugins/audit/scripts/status/audit-doctor.py     # `sandbox` + `secret rules` rows
```

Because no environment variable carries sandbox state and the doctor is read-only,
its basis is the settings files alone. **"Not declared" is reported as *not
established*, never as *off*** — managed policy and a `--settings` flag outrank
every file it can read.

**And it is named in `QUICKSTART.md` now, which is where a first-time user meets
this product.** A control nobody is told about is a control that exists for readers
of this document, and the people who most need it are the ones who have not read it.

**Which layer holds which guarantee.** This plugin's command-reading guards keep the
verdicts only the plugin can give: whether a write is covered by the running plan,
whether a write targets the manifest, its lock or a phase shard, whether a history
rewrite runs in a repository whose manifest records a commit (`task.commit`) and, for
`reset --hard`, whether a recorded commit would be orphaned, and whether a stash would
take uncommitted work out of a tree that holds an audit plan. Claude Code's own layers
cannot hold these, because each depends on the plan's state. The secret-read rules are
different: they read no plan state, and they stay because no host layer covers them by
default. Auto mode allows dotenv reads, a `permissions.deny` rule matches spelling and not
operation, `Read(...)` deny rules plus the sandbox are the layer that actually *contains*
a read, and no permission rule can name a path inside an MCP payload. Every statement
in this paragraph about what Claude Code does — these, and the classifier's role below —
rests on one reading: its
permissions, sandboxing and permission-modes documentation and the output of
`claude auto-mode defaults` on Claude Code 2.1.291, both read on 2026-10-06 and quoted in
[`docs/research/guard-ownership-design.md`](docs/research/guard-ownership-design.md).
Neither source is a contract, so re-read both before a release relies on them.
`plugins/audit/templates/permissions-deny.example.json` is the recommended fragment —
merge it into your own `.claude/settings.json`; it replaces no guard rule above, it only
adds a layer beside them, and `QUICKSTART.md` names what it costs. `/audit:doctor`'s
`sandbox` row reports whether the sandbox is declared in the settings files it reads. Its
`secret rules` row reports only whether some `Read` or `Grep` deny rule naming `.env` is
declared there — a `!` carve-out does not count, since it refuses nothing — and does not
check the rest of the fragment; when no such rule is declared, its fix names the
fragment's file. This plugin does not refuse generic destructive git or shell commands in
a repository with no plan, and it does not try to: that is the classifier's job in auto
mode, and a `permissions.ask` or `permissions.deny` rule's job outside it.

## The plugin's own files

This plugin installs hooks that run on **every tool call**, so whether those files
are the ones that were published is the first question a careful operator asks. It
had no answer until `/audit:doctor`'s `plugin files` row.

What it can ask is what exists. A copy that sits in a git checkout is asked whether
its tracked files still match the commit it is on. A copy Claude Code installed into
its plugin cache is not a checkout, but Claude Code records the commit it was made
from (`installed_plugins.json`) and keeps the marketplace clone that holds it
(`known_marketplaces.json`), so the cache copy is compared, file by file, with
`git archive` of that commit. Both records are files Claude Code writes and does not
document; they are read fail-open, and the row says that is its basis. The verdicts are kept apart on purpose — **modified**, **clean**, the
development case where the installed copy IS the repository being worked in, and
**unverifiable**. An installation this cannot verify is reported as unverifiable and
never as clean, which is the same rule every other basis here follows.

None of them is a finding, and that is the same trade the sandbox rows make: the
doctor exits non-zero on a finding, a deliberately patched copy and a tampered one
look identical from git, and failing a user's CI for the first is how a check gets
switched off. The *modified* row names the files and says they run on every tool
call; deciding what that means is the reader's, and this document's answer is that
a copy you did not patch yourself is one to re-install before trusting.

What it is not: a signature. There is no shipped digest, and one this plugin wrote
about itself would answer nothing an attacker able to edit the files could not also
rewrite. Untracked files inside the plugin directory are outside the comparison —
they are not a modification of anything published.

**So the ceiling here is friction plus evidence.** Friction: the obvious spellings
cost an extra step and a refusal the human sees. Evidence: a Bash
call carrying `dangerouslyDisableSandbox` — the documented per-call escape hatch,
which switches off the only layer that *can* contain a read — appends a
`bash.unsandboxed` row to the journal unless `journal.enabled` is false (unset,
the default, records it too): a **digest** of the command, its byte
length, its program name, and the cwd relative to the repo. That stops
nothing; `PostToolUse` is after the fact. It makes the bypass **countable**, which
is the same bargain the audit trail strikes below: a smoke detector, not a vault.

Two ways this plugin refuses rather than records, for the narrow cases where
refusing is not merely theatre: the escape hatch combined with a command that
reaches the environment layer is denied outright, and the ordinary spellings
(`cat .env`, `printenv`, `source .envrc`, a `process.env` dump) are denied whether
or not a plan is running. **If your threat model includes a determined adversary
and real secrets, the load-bearing control is the sandbox and the deny rules — not
this plugin.**

## Fail modes (by design)

Every hook script launches through `hooks/py-launch.sh`, which resolves
`python3` → `python` → `py`. The fail mode when **no interpreter exists** is
hardcoded per hook in `hooks/hooks.json` — it cannot live in
`.claude/audit.config.json` because reading that config requires Python
(chicken-and-egg).

**The column below says "No interpreter" and the fail mode it names is wider than
that.** A found-but-broken interpreter — a `python3` that resolves and then exits
nonzero without reading stdin — and a hook script that is not beside the launcher
reach the same cell by the same route, each with its own sentence saying which it
is. Both used to end in an unhandled hook error, which for a hook with no
`onFailure` key means **allow**: a blocking guard disarmed with nothing said,
which is worse than one that is missing. `tests/test_py_launch.py` drives
every shape against real shims on `PATH`, including the allow direction — a
working interpreter must reach the hook with the launcher adding nothing, or this
runs ahead of every tool call and prompts on all of them. What the launcher cannot
turn into a prompt is an empty `${CLAUDE_PLUGIN_ROOT}`: `sh` then exits 127 with
the launcher never running, and `/audit:doctor` is the reader for that one.

The table below is **per hook and event**, not per script and not per
registration: a script registered on several matchers of one event fails the same
way on each, while `require-plan` on `PreToolUse` (decide) and on `PostToolUse`
(commit that decision) fail differently, which is what the split is for. The
authority is `hooks/hooks.json`, and it prints the full wiring:

```bash
python3 -c "import json;d=json.load(open('plugins/audit/hooks/hooks.json'));[print(e,b.get('matcher','-'),[t for t in h['command'].split() if t.endswith('.py')][-1].split('/')[-1],h['command'].split()[-1] if h['command'].split()[-1] in ('ask','open') else 'open',h.get('timeout'),h.get('onFailure','-')) for e,bs in d['hooks'].items() for b in bs for h in b['hooks']]"
```

It prints the fail mode as a fourth column, then the registration's `timeout` and its
`onFailure` (`-` for none) - the two the *On timeout* column is read from - and it reads the hook name off the
`.py` argument rather than by counting back from the end. That is not tidying:
this section's whole subject is a token that is **optional** — `py-launch.sh`
defaults it — so a registration written without one is legal, and the version of
this command that counted back two positions printed `py-launch.sh` as the hook
name for exactly the case the reader came here to look up.

This paragraph used to carry three counts — of scripts, of rows, and of "guard
hooks" — and two of them were wrong by the time anyone read this sentence. They
are gone rather than corrected, because a corrected number rots on the next
commit and the command above does not.

| Hook | Event | No interpreter | On internal error | On timeout |
|---|---|---|---|---|
| `guard-secrets-read` | PreToolUse Read/Grep/Bash/MCP | **ask** (manual approval prompt, loud) | allow if caught, **blocks** if not | 10 s, **blocks** |
| `guard-edits` | PreToolUse edits | **ask** | allow if caught, **blocks** if not | 10 s, **blocks** |
| `guard-history-rewrite` | PreToolUse Bash | **ask** | allow if caught, **blocks** if not | 10 s, **blocks** |
| `require-plan` | PreToolUse edits | **ask** | allow if caught, **blocks** if not; a writer session's in-session widen is allowed only when the plan declares the path afterwards, so an error is a refusal unless the locked verb wrote it | 30 s, **blocks** |
| `guard-capabilities` | PreToolUse Skill/Task/Agent/MCP | **ask** | allow if caught, **blocks** if not | 10 s, **blocks** |
| `require-plan` (state commit) | PostToolUse edits | silent | no-op | 10 s, lets the call through |
| `guard-bash-writes` | PostToolUse Bash + edits | silent | no-op | 10 s, lets the call through |
| `remind-tdd` | PostToolUse edits | silent | no-op | 10 s, lets the call through |
| `journal-writes` | PreToolUse edits **+ Bash**, PostToolUse edits + Bash — with `journal.enabled` true, the full row with its field diff and a pre-image per writer and target; unset (the default), a light `manifest.edit` / `config.edit` row for an edit tool's write — actor and `stateHash`, no field diff, no pre-image of the plan — plus `bash.unsandboxed`; false, nothing | silent | no-op | 10 s, lets the call through |
| `detect-plan-skip` | UserPromptSubmit — journals the standing high-risk approval (`#approve-high-risk` / `#revoke-high-risk`) and the standing review-diverges grant (`#approve-diverges` / `#revoke-diverges`) off the owner's typed prompt only; a row that is not written arms nothing, and a journal the drive cannot read reads as not armed, so the stop asks | silent | no-op | 10 s, lets the call through |
| `drive-without-model` | UserPromptSubmit | silent | no-op | 86400 s, lets the call through |
| `meter-usage` | Stop / SubagentStop / SessionEnd / SessionStart — SessionEnd records the session's end; SessionStart removes ended sessions' state and, while calls are not recorded, every pre-image but the live session's and a running session's config slot | silent | no-op | 10 s, lets the call through |

**A guard that runs past its `timeout` refuses the call.** Claude Code's hooks documentation
(<https://code.claude.com/docs/en/hooks>, section *Timeouts*, read 2026-11-20) says a PreToolUse
command hook that times out does not block the call unless the registration sets
`"onFailure": "block"`; the call then goes on through the ordinary permission flow. So every
registration that exists to refuse carries that key, and every other one carries none: a hook
that only records or reminds must not stop the call it watches because it was slow. Which
registration refuses is not a list - it is the one registered `ask` on PreToolUse, the pairing
that already makes its no-interpreter path a prompt - and `drive-without-model` keeps no key for
the reason given below. The *On timeout* column states each registration's `timeout` and which
of the two a timeout does; on an event that is not a tool call, "the call" is whatever the event
is about - the prompt, the stop - and nothing there waits on the hook. `tools/gate-parity.py`
holds the column, and the key per registration in both directions, to `hooks.json`, and names a
refusing handler added without the key; it holds this repository's own PreToolUse guards in
`.claude/settings.json` to the same key.

What the key does was observed, not read: on Claude Code `2.1.332` (`claude --version`,
2026-12-11), headless, in a scratch project whose only hook was a PreToolUse `Bash` command
running `sleep 4` under a `timeout` of 1 second, a `touch` the model was asked to run created its
file without the key and was refused with it, the host saying `timed out; blocking because
onFailure is "block"`; the hook was ended in both runs, since the line it would have written
after its sleep never appeared. Repeated 2026-12-13 on the same version with the same two
outcomes and the same host message. The same version also blocks under the key when the hook **exits
nonzero** rather than timing out (`echo boom >&2; exit 1`: `failed; blocking because onFailure is
"block"`). That is why the *On internal error* column reads as it does for the guards: an error
the hook catches still exits 0 and allows, as before, while one it does not catch - an import
that fails, an interpreter that dies under it - now refuses instead of letting the call through.
The same holds for a guard whose command cannot start at all, such as `sh` exiting 127 on an
empty `${CLAUDE_PLUGIN_ROOT}`, or a launcher path an update took away under an open session: that
was probed on a prompt hook (below) and not on a guard, and it is the fail-loud direction the
guards are meant to fail in, so every call the guard matches is refused for as long as its
command cannot start.

**The trail rows are advisory: fail-open, every one.** The table above grades hooks; this one
grades the rows the trail takes about sessions, gate runs and drive decisions, which the
scripts mostly write themselves. A row that cannot be appended blocks nothing and changes no
verdict. Not every writer says so, so the last column is what is left to find it.

| Trail row | Writer | A failed append is said by the writer | `/audit:doctor` finds the event with no row |
|---|---|---|---|
| `session.ran` | `run-agent-session.py` | yes, on stderr | yes |
| `task.testEvidence`, `phase.testEvidence` | the gate recorder (`_evidence_io.py`) | **no** | yes, by run id |
| `full.run` | the gate recorder (`_evidence_io.py`) | **no** | yes, when no gate-run row names its run id |
| `base.run` | the gate recorder (`_evidence_io.py`) | **no** | yes, when a task's timing stage names its run id and no gate-run row does |
| `phase.ci` | `full-gate.py` | **no** | yes, when the plan's record holds a run id |
| `drive.stop`, `drive.answer` | `drive-phase.py` | yes, as a warning; silent when the journal is off | yes |
| `task.writerClaim` | `audit-task.py file-return` | yes, in the verb's output | yes |
| `plan.trailSince` | `audit-task.py trail-since` | yes, and the move is refused or rolled back | **no** |
| `owner.prompt` | `detect-plan-skip` | yes, in the hook's message | **no**; the `drive.answer` row then says no owner prompt named the word |

The doctor reads the plan against the journal (`_trail_audit.trail_gaps`), so it finds only an
event the plan still holds: where a newer one has replaced it in the plan, nothing here finds
the missing row. A gap older than `meta.trailSince`, or in a plan that records none, is a
warning rather than a finding, and with `journal.enabled` false it warns that the trail is off
and checks nothing. Failing a build on a gap is opt-in: `/audit:status --gate --fail-on
trail-gap`.

**`drive-without-model` is a no-op in the direction that sends the prompt on.** Every failure
on its internal path (`hooks/drive-without-model.py`'s `main()` catches them, and a case in
`tests/test_drive_without_model.py` exercises each) lets the prompt reach the model, where the
command runs as it does with no hook; the drive's own lock and state decide what that does.
`hooks.json` gives this hook no `onFailure` key: under `"block"`, probed on claude 2.1.319, a hook
command that could not start blocked every prompt of the session at cost 0, ahead of the
prefilter, so a plugin update under an open session would have stopped all work. Its `timeout` is
long enough that expiry is not a normal path. A hook the harness ends for it is a failed hook, and
the prompt goes on (expiry itself is not probed), while the hook's watch stops `auto` first, by
the signal it is sent or by seeing its launcher go, on POSIX.

**On Windows this hook does not act, and the limit is deliberate.** No process there can send
another a signal it can catch, so an Esc during a drive would end only the launcher, while `auto`
and its writers went on spending with nothing to stop them, and the parent watch cannot see that
either. `hooks/drive-without-model.py` reads the platform's mechanism (`signals_reach_children`)
past the string check and passes every verb through, so the command runs as it does with no hook;
the case in `tests/test_drive_without_model.py` that removes the mechanism starts no drive. This
holds until a real Windows run proves a stop.

**It does not read the permission rules.** `permission_mode: plan` passes the prompt on, because
plan mode is read-only intent and the drive starts paid writers and commits. A `Bash` deny rule,
or any other rule in settings, is not parsed: the writer sessions the drive starts apply their own
permissions when they run. Set `executor.driveWithoutModel: false` to keep the hook out of a
project whose rules should stop it.

**One row on that table has two arms with different activation, and the column
above cannot show it.** `guard-history-rewrite` refuses history rewrites only
while the manifest RECORDS a commit SHA — nothing recorded is nothing to orphan,
so it is inert on a fresh plan. Its `git stash` arm cannot use that signal,
because a stash removes work that was never committed: it turns on as soon as an
audit plan exists on disk, and stays off entirely where none does. Both arms fail
the same way, which is why the row is still one row — an unreadable plan path, an
unreadable manifest and a git that will not answer all resolve to *allow*. The two
READ spellings, `git stash list` and `git stash show`, are never refused; a guard
that fires on a read is one people route around, and the plain `git push` this
plugin's own reference document forbids is deliberately not refused for the same
reason. `tools/check-prohibitions.py` drives **both** halves of that pair on an
ordinary run — the refusal and the reads-stay-allowed — so neither claim can
quietly stop being true. (Before this was tightened, only the refusal half was a gate
and the reads half was a selftest case, which means a hook that started refusing
`git stash list` would have shipped green.)

**And both of its arms bind to the operation rather than to the command text.**
The command is tokenized and the verb read from an adjacent word, so a forbidden
command spelled inside a **quoted argument** — a commit message, an `echo` into a
notes file — is not an operation and is allowed. That reverses an earlier accepted
cost: these prohibitions are documented in three files here, so writing about them
is a daily operation, and a guard that fires on writing about the rule is the same
defect as one that fires on a read. `--help` and `-h` are reads for the same
reason. A shell's `-c` argument and `eval`'s argument *are* commands and are
parsed as such, so an interpreter is not a way around it.

**A quoted or backslash-escaped directory change is followed as one destination.**
The history guard places a later Git operation in the directory a preceding `cd` or
`pushd` names, including a literal path whose whitespace is quoted or escaped with a
backslash. The reading is shared (`_config.effective_cwd`): the release guard places
a release command, `guard-secrets-read` places a relative write target and the
journal recorder places its rows in that same directory. An expansion or
substitution, a `*`, `?` or brace glob, a home shorthand or an unbalanced quote
leaves the directory unresolvable, so no reader invents a location the shell may not
use. A bracket class is not one of those marks, and is read as a literal directory
name.

**When that reading cannot place a directory change at all, every guard answers
unplaceable rather than inventing a location the shell may not stand in.** A
target held in a variable, a home shorthand, `cd -`, a bare `cd`, `popd`, an
unbalanced quote, or a `-C` value this cannot read all leave the shell's own
directory unknown. The history guard refuses a rewrite it cannot place instead
of judging it in the session or the project, and the same is true of a `-C`
operand the release guard cannot resolve, including a later one in a chain that
joins onto an earlier, resolvable `-C` the way git itself resolves it;
`guard-secrets-read` already reported a relative write target after such a `cd`
as unestablished rather than placing it. **A payload naming no working
directory at all is judged by whether the command itself moves the shell** —
`cd`, `pushd` or `popd` — never answered as if a silent payload were evidence
the shell stood still; a command that does not move the shell still answers to
the project as it always did. The journal recorder is the one exception, kept
on purpose: it is advisory, not a guard, so it keeps placing its rows in the
session's own directory when a `cd` cannot be placed, the same fail-open this
file's own table asks of advisory paths.

**A heredoc body graded `shell` makes the whole command's directory
unplaceable, never a destination of its own — `effective_cwd` asks
`_config.split_heredocs` for the same three buckets it already grades a body's
content by.** A body destined for a file, or run by a named interpreter as its
own program (`python3`, `node`, …), is removed before the walk and contributes
nothing either way — the shell never ran it, and an interpreter's own body
cannot move the CURRENT shell even when it moves a CHILD process. A body
graded `shell` — fed to a named shell binary (`bash <<EOF`) or reached through
`eval` or a `$(…)`/backquote the heredoc's own head carries — answers UNKNOWN
for the whole command rather than asking which of those it was. The two are
not the same risk: a body fed to a literal `bash` only ever moves a CHILD
process, never the parent a later write runs in, while one `eval`'d from a
captured substitution can move the parent itself — and a reading that told
the two apart by the program name alone, rather than answering UNKNOWN for
both, once let a `bash <<EOF`'s own decoy `cd` outrank a real, earlier `cd` to
the directory a later write actually ran in, wherever in the command text the
heredoc sat, and separately once let an `eval`'d `cd` through unseen because
nothing asked whether its destination could move the parent at all. Grading
both the same removes both gaps rather than closing only whichever shape was
found, which is the trade this file asks for everywhere else a directory
cannot be read with confidence.

**`source` and `.` are graded exactly like `bash` — both really do run a
heredoc in the CURRENT shell, the same capability `eval` has, with no `$(…)`
anywhere in the command for `_HEAD_INDIRECTION` to catch on its own.**
`source /dev/stdin <<'EOF'` and `. /dev/stdin <<'EOF'` both answer UNKNOWN now,
the same as `bash <<EOF` and an `eval`'d substitution; before `_SHELL_PROGRAMS`
and `_STDIN_SHELL` named them, this reading answered confidently with the
shell's STARTING directory instead, a gap found and closed the same session
the collapse above was.

**What stays open, by the nature of the reading rather than by an omission in
it: a bare variable reference in command position, built from a substitution
captured earlier in the same command** (`x=$(cat <<'EOF'…); $x`). Nothing
above helps here, and nothing bounded would: telling this shape apart from an
inert string assignment means tracking which variable gets referenced bare,
later, in command position — a data-flow question a lexical reader does not
ask of anything else in this file either. This is the general residual this
document's opening paragraph already names — text inspection is bypassable in
principle — holding in the one concrete shape found for directory placement
specifically, named here rather than chased by hand one more spelling at a
time.

**A separate, accepted cost of the same collapse: a heredoc carrying no
executable content at all can still make a command's directory UNKNOWN.**
`-m "$(cat <<'EOF'\n…\nEOF\n)"` — a value built by capturing a heredoc's own
output through `cat`, which never interprets what it is handed — is graded
`shell` the same way `eval "$(cat <<'EOF'…)"` is, because both heads carry the
same `$(…)` the reading cannot look past. **The release guard answers UNKNOWN
for a command spelled this way unconditionally — with no manifest at all, the
same as with one and an open bug** (it refuses before it has asked either
question); the history guard's own UNKNOWN answer is the one that is gated on
a plan being present. Either way an ordinary commit — not an amend, not a
publish — is never asked this question at all. **Write the message to a file
and pass `-F <path>` instead** — nothing for this reading to grade, and the
same message either way.

**A `git` counts where the shell runs it: in command position.** That is the program
word of a command — after an operator outside quotes, past assignments, reserved words
(`if`, `then`, `!`, `{`) and wrappers that run their argument (`sudo`, `xargs`, `env`,
`timeout`), read by `_config.program_candidates` — so `echo attempt used git stash`
names the operation and runs none of it, and an operator inside quotes separates
nothing. An earlier exemption for text emitters' arguments was removed because each
fix of it opened another way through (a later pipe, a comment ending in a backslash, a
file run by name or by git itself); each of those is read now as the run it is, in the
list below, rather than by counting every word. A shell's `-c` argument, `eval`'s argument, a
here-string fed to a shell or an interpreter, found past a wrapper that runs its
argument (`sh <<<'…'`, `env sh <<<'…'`), and a `$(…)` or backquote — including one inside double quotes, which
the lexer returns as a single word, with quotes tracked inside it — are read as
commands of their own; a substitution this cannot read makes the whole command
unreadable, which sends it to the raw-text patterns rather than to a reading that
contributes nothing. A backslash-newline is joined before the command is read, except
inside a comment: an unquoted `#` starting a word runs to the end of its line, and the
next line is a command of its own. Each of these readings has limits, and the list
of open residuals below says where. `xargs git` with no verb
on its own command line takes the verb from stdin, which this guard cannot read, and
is refused while a plan exists. Every `git reset --hard` in a command is graded, not
the first.

**A heredoc body is graded by what consumes it** (`_config.split_heredocs`, which
`guard-secrets-read` shares). A body on its way into a file, or into a program that
is not an interpreter or a shell (`git commit -F -`), is data — and so is a body fed
straight to a script FILE run by python or node with no interpreter option before it,
`python3 x.py --technical - <<'EOF'`, which is how an outcome is handed to a plugin
script. A body fed to a shell or any other interpreter invocation is graded — read by
the program in command position of the heredoc's head, past a wrapper that runs its
argument (`env`, `sudo`, `xargs`, `timeout`, `nice`, …), so an option in front of `-`
does not turn a program into data; process or command substitution anywhere in the
head grades it as shell. **A body PIPED onward is graded as shell** — an allow-list
reading of the far side was tried and removed, because each one missed a spelling
that runs the body. The history guard takes one exception that is no list: a
quoted-delimiter body that `cat` pipes to a plain script run (`cat <<'EOF' | python3
x.py -`), with nothing piped on after it and no interpreter option (`NODE_OPTIONS`,
`PYTHONINSPECT`, …) assigned in the command, is read by the same rule that makes the
heredoc-head form data. `guard-secrets-read` does not take it. A heredoc marker counts
only where the shell reads one — outside quotes, or inside a `$(…)` — so a quoted
`<<` hides no line after it. A heredoc line that continues with a backslash is graded as shell.
The rest of the heredoc's own line after the marker is command text and is graded,
and a here-string (`<<<`) is not read as a heredoc - in `guard-secrets-read` a
here-string handed to an interpreter that runs no program of its own is graded as
inline evaluation, the same capability as `-c`, while one fed to a script run is that
script's input. **An unquoted delimiter keeps the
shell in the body**: with `<<EOF` the shell performs `$(…)` and backquote
substitution inside the body before any consumer reads it, so such a body is graded
whatever its destination. And a command that cannot be tokenized at all (an
unbalanced quote) falls back to the older raw-text patterns, which over-refuse quoted
text — the conservative direction, which is the only direction a guard may fail in
when it cannot read its input. The general residual is the one this document opens
with: text inspection is bypassable in principle.

**Open residuals of the history guard and `guard-secrets-read`, stated rather than
left to be found.** Each is open; none of them lets through a command the 036e98e
base refused:

- an interpreter program that starts git from inside its own code (a Python or
  Node body that runs a subprocess) is read as code, not searched for git — the
  guard reads shell text, and a program's own calls are the general residual above;
- a git command quoted as one phrase is read as a command only where a text
  emitter (`echo`, `printf`, or `cat` fed a here-string) prints it and that output
  is run: piped into a program that runs its stdin (a shell, `eval`, `source` of
  stdin, a program named by a variable, behind a wrapper's valued option too) or
  into a receiving group or loop that `eval`s a line it `read`; written by a
  redirect, through `tee`, or by a pass-through filter's own redirect after the
  pipe, into anything under `.git/hooks/` or `.husky/`, into a file named as a git
  hook in a directory whose name says it holds hooks or, after a `cd` into such a
  directory, a bare hook name, into a file a shell or an environment loader runs at
  start-up (`~/.bashrc`, `.zshenv`, `.profile`, a direnv `.envrc`, a `profile.d`
  drop-in, fish's config directory), into a target the reading cannot resolve (an
  expansion, a glob, a process substitution that runs its input or whose own
  command writes it into one of these), or into a file a later stage of the same
  command runs; and a substitution in command position runs what its body prints.
  What an emitter prints is its words as one line (for `printf`, its arguments and
  its format, each read), a substitution
  inside them contributing what an emitter within it prints, and a compound
  command (a group, a loop, `if`, `case`) carries its pipe or redirect to every
  stage inside it. Not followed: a file run by a LATER command; a process
  substitution whose own command writes into a file a later stage runs; a
  `core.hooksPath` directory whose name does not say it holds hooks; a file
  written by another program (`dd`, `cp`, an editor); a phrase assembled at run
  time (a variable's value, a `printf` format's directives filled in); and output that reaches a shell
  through a descriptor or a named pipe;
- inside a double-quoted `$(…)`, a `)` in a comment is read as the substitution's
  close, and so is one in a heredoc body the heredoc reading leaves in place (a
  backslash-quoted delimiter, the second of two heredocs on one line); the rest of
  the body is not read as commands;
- in `guard-secrets-read`, Perl's `open` is read as a read only in its
  parenthesised forms: two-argument, the path string carrying an optional `<`, and
  three-argument with a mode of exactly `'<'`; the idiomatic call without
  parentheses, and a three-argument mode carrying a layer (`'<:raw'`, an
  encoding), name no read target in that reading, although `.env` opened either way
  is still refused by another of the guard's readings;
- in `guard-secrets-read`, a read is refused only where one call names a secret
  path, in a form this reading parses, beside a verb it lists (`_READ_VERB`, a
  dot-source, a redirect into stdin). What passes is either **a read that reaches the
  file without the call naming it**: a recursive `grep -r` over a directory, the
  Grep tool over a directory with no `glob` naming a secret, a `for` loop over
  `.env.*` whose body reads the loop variable, and `xargs cat` handed the names on
  stdin — or **a read verb the list lacks**, with the secret named in plain sight:
  `diff` of two env files, `comm`, `cut`, `sort`, `jq`. The *Secret-read guard is
  name-based* entry of *Known bypass classes* below is the same boundary seen from the
  name side.

**The plan a git command answers to is the one of the tree it runs in.** `git -C
<dir>`, a `cd` before it, or the payload's own directory names each invocation's
tree, and the recorded SHAs and the plan-present test are read from those trees'
manifests as well as the project's — the union, because a commit recorded in either
is one the command may not orphan. A linked worktree's plan records the commits its
tasks made before any merge brings them to the main checkout, so reading only the
project's let a rebase of the worktree branch orphan them unrefused. Refs resolve per
working tree, so the ancestry of a reset and the HEAD of an amend are asked in the
tree that invocation runs in.

### When the plan gate actually blocks (0.20.0)

The plan gate is **conditional**, and anyone reasoning about this plugin's guarantees needs
the condition. It denies only when there is a plan to enforce against: with no manifest it
records and reports without blocking, with a manifest holding no phase it warns, with
phases and none running it denies past the session's free file, and it denies once a phase
is running. `enforce: true` in `.claude/audit.config.json` denies
at every tier, and `planGate` (0.34.0) pins any single tier by hand — `"observe"`, `"warn"`,
`"ask"` (each out-of-plan edit waits for the human's approval) or `"deny"` — winning over
`enforce` when both are set; a `planGate` typo fails open to the graded ladder, never to
deny. Both plan gates are graded this way — `require-plan`, and **both** Bash-write branches of
`guard-secrets-read`: the shell forms (`sed -i`, `tee`, `>`/`>>`) and the interpreter ones
(`python -c`, `node -e`, and the heredoc spelling of either), which resolve their tier through
the single function in that hook that is allowed to read one, after the session's one
free-file slot (`trivialLineThreshold`), which both hooks read and take through one reader and
one writer in `_config.py`. So the same file gets the same verdict whether it is edited through
a tool, through `sed -i` or through `python3 -c` - except a shell write whose command does not
state its content (it computes or fetches it), which cannot be measured before it runs and
takes the slot unmeasured. Once it has landed, `guard-bash-writes` measures the change with the
same formula an Edit is sized by and reports one over `trivialLineThreshold` - with the file,
the magnitude and the threshold - as a non-blocking notice; it cannot be refused, because by
then it has happened. And when the slot cannot be written at all (an unwritable state directory),
every uncovered file of the session is taken as its first free file and allowed - at the deny
tier too, through either tool: a hook will not stop all work for want of its own scratch space,
so that door is named rather than closed. A volume that only refuses hard links (FAT/exFAT,
some SMB, FUSE or container mounts) is not that case: the slot is published by `os.link` for
atomicity, and when that link is refused in a writable directory the slot is taken by an
exclusive create instead, whose half-written file would read as spent. Both hooks take the slot
before the write runs, which costs the stricter direction: an Edit the operator rejects at the
permission prompt, or that a sibling hook denies, has still spent the free file, so the session
can meet "this session's one free file was already spent on X" for an X that was never
written. The
interpreter branch was the exception for a long time — it refused a file an `in_progress` task
declared, at every tier, while printing the plan gate's name — and the secret rules beside it
are still graded by nothing at all, which is the distinction that branch had erased.

**A plan that exists and will not read is not "no plan": the plan gate denies past the free file
on it, naming the file and why.** A plan file holding a conflict, a shard the index names that is
missing, or a key written twice - which `_manifest_io`'s door refuses rather than answering from
the copy JSON's own reader keeps - gives `_config.manifest_state` a state carrying `unreadable`
(`_config._read_manifest_assembled`), and the step is the one that denies past the session's free
file: which phases the plan holds, and whether one runs, is not established, and a guard that
cannot establish fails loud. The refusal names the file, each key's JSON pointer and the hand step;
an edit to the plan's own files stays allowed, since it is how the repair lands. When
`_manifest_io` cannot be loaded, the hook's own fallback reads the index file alone: a key written
twice IN THAT FILE, or a conflict left in it, is refused the same way, but the fallback does not
read shards - so in the sharded layout a key written twice in a shard, or a missing shard, is not
seen there, and the state stops at "a manifest exists", which is the warn step. Before this
change a conflict marker OPENED the gate, watched rather than inferred: a scratch project with a
phase `in_progress` denied a second uncovered file, and the same project with one conflict marker
line allowed it. A key written twice did not open it then - the hook read the last copy and kept
denying, with that copy's phases - and the door, by refusing such a plan, would have made it read
as `{}` and opened the gate, which this change closes in the same step.
`tests/test_require_plan.py` (`ur1`-`ur7`) and `tests/test__config.py` (`gu1`-`gu4`) hold it. A
crash in the reading code (an exception that is not a parse or file error) still relaxes the gate,
as the fail-mode table's `require-plan` row says; only the plan's own data is read as a refusal.
Pinned tiers (`planGate`, `enforce`) outrank this as they outrank every step, but their refusal
still names the plan that will not read, its key and the hand step. The refusal's remedy is the
hand repair - a subagent is told to stop and report - never "start a phase" or "no task
declares", which a plan that will not read makes untrue; and a task worktree whose phase tree's
plan will not read is refused naming that problem (`_config.task_binding`). The doctor's and the
panel's account of the tier say the same (`plan_gate_cause`, `state["unreadable"]`).

These readers of plan data in the hooks still answer from nothing - `{}`, or the copy JSON's own
reader keeps - for such a plan WITHOUT SAYING SO. Every one of them is advisory or fails open, and
none is yet closed:

- **the capability policy's area rules** (`_config.active_area_tags`, read by
  `guard-capabilities.py`) - the policy runs without its area rules while the plan is
  unreadable;
- **the history-rewrite guard's recorded commits** (`guard-history-rewrite.recorded_shas`) - with
  no recorded SHAs the guard has nothing to orphan, so it refuses nothing while the plan is
  unreadable;
- **the usage meter** (`meter-usage.py`'s `session_start_check` and `meter`, through
  `_config._load_manifest_assembled`) - pricing and attribution read no plan, so spend is
  recorded `unattributed`;
- **require-plan's owner note** (`require-plan.py`'s `_owner_note`, the same read) - the
  advisory that a covered edit's area is owned by someone else is not given;
- **the journal's diff of a plan write** (`journal-writes._read_json`, a plain `json.load`) - a
  plan file written with a key twice is diffed as its last copy;
- **guard-edits' state-flip check** (`guard-edits._touches_state`, a plain `json.load` /
  `json.loads` of the file before and after a Write) - it decides whether a Write changes a
  task's or phase's state from the last copies.

The in-progress coverage map reads `{}` the same way, which is moot: the gate already denies on
such a plan.

**The plan gate speaks to two audiences, and since 2.1.1 it says different things to them.** A
subagent's payload carries `agent_id` and the main agent's does not. A subagent is told to stop and
report the path to the orchestrator; it is not told to add a task, because it may not edit the
manifest and has no channel to ask a human. **And the manifest exemption no longer extends to it**:
a subagent editing the plan or a phase shard is refused. That is a narrowing of what the gate
allows, and it is deliberate — the exemption is there so the ORCHESTRATOR can do its bookkeeping,
and a task that edits the plan it is judged by is a task nobody can review. Measured on a live run:
four of five tasks meeting a refusal took that door because it was the only one open.

**And the shell is not a second door to it.** `Edit` refusing an executor its shard closed nothing
while the executor still held `Bash`: `.json` is no source extension and `docs/audit/**` is an
exempt glob, so both tests the shell-write branch ran answered "nothing here" for the one file
this section protects hardest, and `sed -i` on a shard produced no verdict at all. The manifest is
now part of that branch's target set explicitly — the configured `manifestPath`, its lockfile, and
the phase shards `_config.governing_lock` resolves beside it — so `sed -i`, `tee` and a redirect
into any of them get the verdict `Edit` gives: refused to a subagent, refused to a session that is
not the live lock holder, and allowed to the orchestrator doing its own bookkeeping. Explicitly,
and not by calling `.json` a source extension: that spelling would also refuse every
`package.json`, `tsconfig.json` and test fixture in a consuming repository, which is how a guard
earns being switched off.

**No secret guard is graded.** Secret reads, the token-logging ban and the shell secret
checks deny by default at every tier, with or without a manifest: reading `.env` is wrong
regardless of whether a plan exists, so those guards need no evidence to be correct. If you
are relying on this plugin for secret containment, that behaviour is unchanged.

**Rule #1 grades on what a body READS, not on what it spells (2.1.1).** An interpreter body is
refused when a read call names a secret path — resolved through one hop of binding, so
`p = '.env'` then `open(p)` is the one read it plainly is — or when it carries a shell read of one,
which is how `subprocess.run(["cat", ".env"])` stays caught. **Naming a secret filename in a
comment, a docstring or a printed sentence is no longer a read.** That is a narrowing, and the
direction of its risk is stated rather than hidden: a read spelled in a way none of those three
sees would pass. It was made because the previous rule refused prose — writing a summary that
mentioned `.env` was reported as *"Reading a secret file"* — and a guard that fires on prose is one
people route around, which costs more than it protects.

**A read call whose target cannot be established is refused, and the write arm allows the same
thing — opposite answers to the same word, from the table above.** `open(base + '/.env')` and
`open(f'{d}/.env')` both name a secret inside a read call's own argument and neither resolves to a
path, and both used to pass. A read is a *guard*, and the table says a guard fails loud: what it
cannot classify it refuses, and the refusal quotes the argument so the operator can see what was
unreadable. A shell write is the *plan gate*, which is graded and fails open: an unestablished
destination is allowed **with the reason said out loud**, because plan coverage is a question about
a file the plan could name and `$HOME/notes.py` is not one. The two rules ask about different
things — this file's contents, versus whether some file is in the plan — and a wrong answer costs
a leak on one side and an unactionable refusal on the other.

**Both interpreter spellings of one read now meet the same rule, which they did not.**
`subprocess.run(argv)` after `argv = ["cat", ".env"]` was refused as `python3 -c` and allowed as
`python3 - <<PY`: the inline form was being caught by the *outer* shell lane, which reads command
text a heredoc body has already left, so the verdict came from which of two identical capabilities
carried it. The shell-out argument is resolved through one hop of a sequence binding now, so the
refusal comes from the rule rather than from the lane. `python3 /dev/stdin <<PY` is the same
repair one spelling further out — it is `python3 - <<PY` written differently, and it was being
classified as data.

**The project's own `secretPatterns.extra` reaches the shell, which it never did.** Every other
matcher asked those patterns about the path it carried; the Bash lane asked them *and* required
the built-in pattern to match as well, which no project pattern can influence — so `cat`ing a file
a repository had itself declared secret was allowed while `Read` of it was refused. A read verb, a
dot-source or an input redirect whose clause names a matching word is now refused on the project's
pattern alone. **An input redirection is a read** for the same reason: `envsubst < .env` names no
read verb and hands over every byte.

**An MCP file tool is judged on the paths its payload names, and refused whatever it
meant to do with one.** The guard walks every path-shaped value in the call, at any
depth — one file under `path`, a batch under `paths`, a `file_path`, a `file:` URI —
and asks it the question the `Read` tool's `file_path` is asked. It never reads the
server segment of `mcp__<server>__<operation>`: that is a name the operator chose, and
the same server is `mcp__filesystem__` on one machine and `mcp__fs__` on the next. It
does not read the operation's verb either, and that is the trade stated plainly:
**creating a `.env` through an MCP server is refused**, where the `Write` tool does not
refuse it. Telling a read from a write inside a `PreToolUse` payload can only be done by
guessing at a server author's spelling — of the verb, of the argument key, or of whether
a body is attached — and every one of those guesses fails in the direction that loses the
file. This one fails in the direction that costs a retry. Calls naming no secret path,
directory listings included, are untouched.

**Neither plan gate governs a path OUTSIDE the consuming repository, and it says which
rather than falling silent.** `_config.rel_path` is `os.path.relpath`, which answers a path
in another tree with a run of `..` segments — an ordinary-looking string that read as repo
source, so a helper script written to the system temp directory during a read-only command
was refused for plan coverage no manifest could ever have given it: a manifest names paths
in its own tree and nowhere else. `_config.within_root` is the containment test both gates
now ask first, and the verdict is an **allow that names the scope**. Out of scope is not
"unknown" — that is what the fail-open paths above are for — and a silent pass would be the
same verdict with the reason thrown away. Symlinks are resolved on both sides, because a
repo reached through one is the same repo; an unresolvable path answers *inside*, so an
error in the test can only leave a gate where it already was, never switch one off.
**And a destination that cannot be established at all is a third answer, not a quiet version
of either.** A shell write whose target carries an expansion, a substitution, a glob (`*`, `?`,
a brace) or a home reference names a place only the shell knows. A bracket is NOT one of those
marks: `app/[locale]/page.tsx` is how a route directory is spelled, a bracket matching no file
is the literal name, and treating it as unresolvable would stop grading those writes at all, so
it is read literally. A target is the whole shell word the redirect is handed, quotes and
escapes removed, so `> 'src/a b.py'` is graded as `src/a b.py`. A copy is read by the `cp` the
host runs: BSD `cp` (macOS) copies a trailing-slash source's contents into an existing
directory, GNU `cp` copies the source under it, and the one copy reader in `hooks/_config`
follows the host. After the command, the bash-write guard names a copy as the writer of a file
under its destination only when the copy's own source holds that file, so a peer's file beside
it is not blamed on the copy. A `cd` whose word the shell
would split differently from this reading - a doubled backslash before a blank, an escaped
leading dash - has no target and ends the walk. Resolving a marked spelling against the repository
root put `$HOME/notes.py` inside the tree and refused it for plan coverage under a name no
`task.files` entry can ever hold — a refusal whose whole content came from the resolution that
produced it, and one nobody can act on. `_config.resolvable_destination` is the question both
guards now ask first — `guard-secrets-read` of a write target, `guard-bash-writes` of a `cd`
target — and an unestablished destination is **allowed with the reason said**, because plan
coverage is a question about a file the plan could name and this is not one. The write is not
thereby invisible: it is the residual `guard-bash-writes` reports afterwards from `git status`,
by the path git prints. The manifest rule asks the same question for the same reason, since
`rel_path` normalises and enough `..` walks an unresolvable word onto the literal it compares
against.

**A linked worktree of the project is not outside it, and every hook that reads the plan says
so.** `_config.tree_for` is the one question they ask before a manifest, a shard, the lock or
the journal is read: a path inside the project is the project, answered with no process; a path
outside it that git places in a linked worktree of this same repository is judged against **that
worktree's** plan, spelled from its own root; anything else is out of scope as above. The
config and the session's own state — bypass flags, baselines, throttles, the usage ledger —
stay with the project directory, because they belong to the session rather than to a tree. So
`sed -i` into a worktree file is refused naming the worktree's running phase (it used to be
skipped, or refused naming the main checkout's), the capability policy's live areas, the TDD
reminder, the append-only journal protection and the journal recorder all follow the same file
to the same tree, and a task finished in a worktree leaves its `task.complete` / `task.commit`
rows in that worktree's journal. A Bash command is placed where its shell stood — the payload's
directory, moved by a `cd` the command makes first. `_deps.hook_tree_violations()` fails the
build on a hook scope that resolves `_config.repo_root` (or a name bound to it) and reads the
plan's tree, directly or through a helper of its own file — and on one that asks `tree_for`
only for `PROJECT_ONLY`, places no target anywhere it reaches, and reads the plan, which is the
same defect spelled differently. The one scope that does that on purpose,
`guard-bash-writes`' `decide`, is declared in `_deps.HOOK_TREE_EXEMPT` with its reason, and a
row there that stops matching is itself a finding. **The residual**, which the containment shortcut makes: a
linked worktree placed *under* the project directory is judged as part of the project. The
default exempt globs cover `.claude/**`, where the harness puts its own agent worktrees; one
elsewhere under the project is judged against the project's plan. `guard-bash-writes` still
watches the project's tree alone and declines a command from another tree with a notice (see
bypass class 1 below).

**A task worktree is bound to its task, and that binding fails loud.** `manage-worktrees.py
task-add` leaves a marker (task, phase tree) in the worktree's admin directory; `require-plan`
reads it before it grades an edit. In a marked tree only the marked task's files and outputs are
open, judged by the status the **phase tree's** plan holds (the worktree's own shard still shows
the task pending). In a phase tree, a file an `in_progress` task covers is refused when that task
is bound to a worktree, naming it. A marker that cannot be proved — unreadable, no phase tree on
disk, task absent from that plan or not `in_progress` there — refuses every edit in the tree
rather than falling back to the worktree's own plan: this is a guard, not an advisory path. The
one place it skips instead is the phase-tree scan, which passes over a sibling marker it cannot
read; that tree fails loud on its own first edit.

**The plan gate can widen a task, inside a bound the drive's policy sets, as one atomic, locked
decision over the real path.** A runner-started writer session (`AUDIT_WRITER_SESSION` is
`writer`, `AUDIT_SESSION_SUBJECT` names its task) whose edit its task does not cover makes
`require-plan` run `audit-task.py scope <task> --files +<path> --in-session --json` before it
refuses, in a task worktree and in a phase tree alike. Inside that one process and under the
manifest's index lock, the verb re-reads the plan and decides with `_session_widen.decide` and
`_autonomy.session_widen`, then writes: the task must be `in_progress` and the process its
writer session; the path is judged in the tree the task edits in (its marked worktree, else the
project) as the **real path** - relative, no `..`, no component a symbolic link, resolving to
itself - so anything involving a link is refused whatever it points at; it must be a **source
file in the directory of a source file the task already declares**, held by no other live task
(running, in the wave in flight, or holding a task tree), off the drive's never list
(`.claude/`, `.github/`, `hooks/`, `commands/`, `agents/`, `skills/`, `reference/`,
`CLAUDE.md`, `AGENTS.md`, `SECURITY.md`), and no module a hook runs or imports - the set
`_session_widen.guard_paths` derives from the plugin's own source (every file under `hooks/`,
each script a hook names, and closed over what those import or load by name), which is what
takes the policy itself and the verb out of reach; with `executor.autonomy` on; and at most
`_autonomy.SESSION_WIDEN_BOUND` times per task, **counted on the task in the plan**
(`sessionWidens`), which the same locked write that declares the path extends. A parallel call
waits for the lock and reads the plan the first one left, so neither the bound nor the
ownership can be raced; the journal's `drive.stop` / `drive.answer` rows (`mode: in-session`)
are the trail and not the count, so deleting the journal does not reset it.

**The hook's answer is the plan's state afterwards.** After the verb returns, crashes or is
killed at `WIDEN_TIMEOUT_SECONDS` (one process, so the kill stops the whole widen), the hook
asks the plan whether the task now declares the path, and allows the edit exactly then; the
verb's output only supplies the reason. A verb that says widened and wrote nothing is refused,
and one that wrote and then failed is allowed. Not widened, the edit meets the refusal it met
before, worded for the writer: ask for the file in the closing JSON object and finish the rest
of the task. Never asked: a reviewer session, the orchestrator, a dispatched subagent
(`_config.is_subagent` - one inside a writer session inherits the session's marks), and a
writer whose task is bound to a task worktree other than the tree the edit lands in (it meets
the bound task's refusal, as before).

What this does not close, stated as it stands:
- **The marks are environment.** A same-user process can set them, and the writer can run the
  verb itself from Bash; what it can obtain that way is the widen the locked policy would grant
  the writer anyway, because every check above lives in the verb and not in the hook - except
  the two the verb cannot see: a subagent (the verb has no payload to read `agent_id` from) and
  where the edit lands. A widen obtained by hand for a bound task still leaves an edit of that
  path outside the bound worktree refused (`_BOUND_ELSEWHERE`).
- **The count is as strong as the plan file.** It sits in the manifest, which the plan gate
  refuses a writer session on the edit route; a shell write into the manifest is refused by
  `guard-secrets-read` only for the command forms it can read, and otherwise only reported.
- **A kill mid-write.** The verb's write of the index and a phase shard is not one atomic
  rename; a kill between them (the hook's timeout) can leave the two disagreeing until
  `audit-task.py reindex`. The hook still answers off the shard, which is what the plan gate
  reads.
- **Declared files are not judged as real paths in general.** The real-path rule holds the
  in-session widen only; an edit of a path a task already declares is matched on its spelling,
  so a symbolic link placed inside a declared directory still opens an edit through it. Closing
  that is a change to the plan gate's matching for every edit, not to this widen.

`remind-tdd` asks the same question for a reason worth stating separately: its nudge is a
CLAIM about a file rather than a decision about one, and it was also spending the session's
throttle on a tree it does not govern, which silenced the next reminder that was deserved.
A linked worktree of the project is not such a tree (the paragraph above): its edits get the
reminder, worded by the worktree's own plan. A *different repository* is, and there opening
the session in the tree being edited is what restores coverage. `guard-bash-writes`'s *edit* branch asks the same
question now, and it is a retention rule rather than a gate: an out-of-tree Edit used to be
appended to its per-session `toolEdited` list under relpath's `../..` spelling, where no
`git status` line from the watched tree could ever equal it. Nothing read it and nothing
printed it, so there was no verdict to fix — the record went because a path outside the
consuming repository is not this plugin's to keep, on disk or in memory.

### The one denial that is not about the plan (0.27.0)

`require-plan` also refuses a write to the **manifest or a phase shard** when the
concurrency lock for that path is held by a **different, live session**. It is the plugin's
only decision keyed on session identity, so it is worth being exact about when it fires:

| Situation | Verdict |
|---|---|
| No lock file for that path | **allow** — taking a lock is honoured, not required |
| Lock has no `sessionId` (hand-written, or an older orchestrator) | **allow** — an unattributable lock must never be able to deny |
| The lock is this session's | **allow** — matched on the payload `session_id`, `$CLAUDE_CODE_SESSION_ID` **or** `$CLAUDE_PID`, because those are not all the same value (see below) |
| Another session, and its pid is **alive on this host** | **deny** |
| Another session, but its pid is **gone** | **allow**, with a PostToolUse notice that the lock is still there |
| No git repo, unreadable lock, `audit-lock.py` missing | **allow** |

**"This session" has more than one name, and that nearly broke it.** The lock is taken from
**Bash**, which reads `$CLAUDE_CODE_SESSION_ID`; the decision is made in a **hook**, which is
handed `session_id` in its payload. Measured in a live session those are different values, so a
run would have locked as one identity and then been refused as another — the gate denying the
orchestrator its own bookkeeping. A hook subprocess inherits the parent environment, so it
compares against all three ids and treats any match as its own lock. The tie goes to "ours":
matching too eagerly costs a missed denial, failing to match breaks the run.

**A lock name is a coordination convention, not an access boundary.** Any process that can run
`audit-lock.py` can take `index`, a `phase-<id>` or a `base-<id>`, or remove any claim with `release --force`, and
the `user-<name>` namespace for worktree tooling changes neither: its prefix keeps a user lock from
being read as the plugin's, and nothing more.

**The claim mutex is only as strong as the filesystem's kernel lock.** Every change to a claim
file is serialised on one kernel lock per lock directory (`_locks._dir_mutex`). A filesystem that
refuses the lock call itself offers that lock to no taker, so there the change is made without
it, as every claim was before the mutex existed, and `acquire` and `release` say so in their
answer with a `mutex:` line: two takers racing on such a mount are not serialised. That degraded
mode is entered for an explicit set of errnos only — ENOLCK (NFS with no lock daemon),
EOPNOTSUPP or ENOTSUP (a FUSE or SMB mount), ENOSYS, and EINVAL from `msvcrt.locking` alone,
which is how the Windows runtime reports an unsupported lock. Every other errno — EIO, or EBADF
where an NFS mount emulating `flock` refuses a read-only descriptor — is the error answer naming
the descriptor's mode, and so is a refusal arriving after the same wait saw the mutex held. A
lock another holder has is still waited out to `MUTEX_SECONDS` and refused, never entered. Which
errno is contention, which is a refusal and which is a failure is one reading,
`_output.kernel_lock_refusal`, which the usage ledger's month lock asks as well — for contention
alone, since the ledger goes on lock-free on every other answer.

It is scoped to `manifestPath` and `<manifest dir>/phases/*.json` and touches nothing else —
ordinary source files remain entirely the plan gate's business. The point is narrow: two live
sessions writing one shard in one working tree produce **no git conflict**, because git never
sees two versions, so the loser's bookkeeping silently overwrites the winner's. Everything
uncertain resolves to *allow*, in keeping with the fail-open posture above.

`require-plan` names the tool half of it. The same denial is asked of the shell write forms
`guard-secrets-read` can see — `sed -i`, `tee`, `>`/`>>` redirects, `git`'s `--output`
(`git diff --output=f` writes the patch to `f`, placed under any global `-C`), the destination of
`cp`/`mv`/`install` (a slashless last operand is read as a directory, the same as one spelled
with a trailing slash, when it resolves at the command's own directory to one that already
exists on disk, or when an earlier clause of the same command creates it with `mkdir` or makes
it a link with `ln -s` — a copy onto such a link is read as landing where the link points; and
a directory copied whole, by `mv` or by `cp -r`/`-R`/`-a`, is read as every file inside it, the
walk bounded by `_COPY_WALK_LIMIT` and the rest said as a destination not established — unless
its destination root lies outside the project and every linked worktree of it, where it is one
destination and nothing inside it is listed, because no plan could cover any of it; a whole copy
of one source onto a name that does not exist and that no earlier clause makes lands as that
name, so a trailing slash on it changes nothing; and the files of a whole copy are placed once
per git toplevel rather than once per directory, every directory under a toplevel git has
already named being answered by containment of its resolved path, so a symlinked subdirectory
pointing out of the tree, or a directory holding a repository of its own, is asked about where
it really is), and any
of those handed to a shell's `-c` or to `eval` as a quoted argument — against the same resolved
paths, on the same fail-open table, so a live holder's shard is refused before the write lands
rather than reported after it. A command handed past the walk's own nesting bound is not walked
further, but its own words are read flat: its write targets meet this arm and the journal arm
as any other target does, and any write shape in it, or a command it hands on in turn, makes
the plan gate grade it as a write it cannot place — refused where the gate denies, held for approval
where it asks — while one that only reads is allowed. **A further shape stays open, named
rather than left to be found: a write call inside an interpreter** (`python -c`, `node -e`, or
either's heredoc spelling) **that names the manifest, its lock or a phase shard is not read by
this arm**, unlike the same call aimed at the journal, which this arm does read — a subagent
reaching its own shard through `python3 -c "open('docs/audit/phases/P1.json','w')"` meets
neither this arm nor the source-file arm above it. The reading itself leaves these shapes
open, and it names them so a reader need not find them:

- the in-place `sed -i` reading skips every quoted match regardless of the program holding it,
  so a `sed -i` reached through `find -exec sh -c '...'` is not read;
- an interpreter's `os.system(...)` redirect whose target string touches the call's own closing
  quote is read as naming that quote and parenthesis, so it names no source file;
- a recursive `cp` of a slash-ended source onto a directory that already exists is read the GNU
  way, as landing in a subdirectory named after the source, while the BSD `cp` macOS ships copies
  the source's contents straight into the destination — so on macOS the file named in a refusal
  is not the one the copy writes, and a copy the plan covers there can be refused.

Every row `test_hooks.py` marks a known divergence rather than fixing is listed by id in its
`KNOWN_DIVERGENCE`. What stays uncatchable beyond all of that is the residual of bypass class 1
below, the writes no static reading of a command can find at all; `guard-bash-writes` reports
both residuals afterwards, from `git status`, once the write has already landed. While a phase
runs (the plan gate's deny tier), a file of any other kind than source that a shell command
wrote outside every in_progress task's scope - an image or a config copied in with `cp` - is
answered with a blocking PostToolUse decision naming it, and every such uncovered path is kept
in the session's state; a source file keeps its notice. The write is never reverted.

Both `_config.manifest_state` and `_config.plan_gate_mode` degrade to the **least** aggressive
verdict on any internal error, in keeping with the fail-open posture above: a crash in the
evidence check can only relax the gate, never manufacture a denial. A plan that exists and will
not read is not an internal error: it is the plan's own data, and the gate denies past the free
file on it (see *A plan that exists and will not read*, above).

### The one guard that fails loud (`.claude/hooks/guard-release.py`)

Everything above is **this plugin's product**, registered through `plugins/audit/hooks/hooks.json`
and read fail-open by design: a hook that cannot decide must not stop legitimate work.
`.claude/hooks/guard-release.py` and `.claude/hooks/arm-release-bypass.py` are **not the product** —
they are this repository's own release discipline, wired outside that table, and they invert the
posture on purpose. What they protect is irreversible: a pushed tag or a published GitHub Release
cannot be taken back, so a guard that cannot read the plan must **refuse** the publishing commands
(`git tag`, a tag push, `gh release create`) rather than wave one through on its own malfunction.
An ordinary `git push origin main` is never touched by either state below — pushing code is not
releasing it.

The guard refuses over **a list of open bugs and a list of held phases**, each read from the plan's
own evidence rather than restated: every bug the plugin's `effective_bug_status` still calls open,
and every phase the plugin's `merged_phase` selects whose `full_status` answer holds it. A
phase is held by PROVISIONAL — no full run yet recorded settles what it merged into, by its head
containing that commit or by its recorded content identity holding at it — and by UNKNOWN — a phase whose ancestry the evidence cannot ask at all, such as one with no
`mergedHead`. A guard that cannot answer refuses, so an unknown phase holds the release exactly as a
provisional one does, named with the basis `full_status` gave. A plan naming no third place
(`meta.fullGate` absent) has no phase to hold, and the guard judges the bugs alone; so does one
whose every entry is review-only, since it declares nothing runnable. A `meta.fullGate` the
plugin's own reader would not take whole — present but not a list, or holding an entry that is not
a non-blank string (`_evidence_io.full_gate_problem`) — is not "absent": the phase list is UNKNOWN.
An entry naming no `meta.buildCommands` key is not such an entry: it is run as the literal command
it spells. Once a runnable full gate is declared, the phase list is UNKNOWN as well for a phase that
records a `mergedHead` and no `mergedAt` a reader can place — absent, or a stamp naming no moment —
which says it merged without saying when, and is never read as unmerged; and for a phase carrying a
`mergedAt` with an id that is null, blank or not a string (`_evidence_io.unnamed_merged_phases`), named by its
place, since no verdict could be named for it and passing over it would drop a merge the plan
records. A phase whose `mergedAt` names no moment and which records no `mergedHead` is not this
case: `merged_phase` selects it, and it holds the release as unanswerable.

The CI-red reader (`full-gate.py`'s `open_red`, loaded by `_ci_red_reader`) is asked for only when
some phase holds a `ci` record. A plan whose phases hold none is judged on its bugs and full runs
alone, so a reader that cannot load refuses nothing for it; a plan holding a `ci` record and no
loadable reader still refuses, because an unreadable record is never read as "no CI red".

Each list is read and reported on its own. A list the guard could not read is named UNKNOWN with the
reason; the list it did read is still named by what it holds, so an unreadable bug list never hides
a phase that holds the release, nor the reverse. Reading the plan includes its STRUCTURE: a key
written twice in one object of the index or a shard - a run record's own objects included, as the
plan's other readers now refuse it too, through `_manifest_io`'s door - a shard that will not parse
as JSON, a `meta` that is
not an object, `phases` that is not a list, a phase, task or bug entry that is not an object, or a
phase's `tasks` that is not a list is UNKNOWN, named by file and place (a shard by its own path,
never the index's), rather than read as a plan holding less. A `bugs` that is not a list - `null`
included - or a bug entry that is not an object, makes the bug list UNKNOWN; every other shape
makes both lists UNKNOWN. A plan with **no `bugs` key** carries no open bug: the schema requires only
`meta` and `phases`, the verb that files the first bug is what creates the list, and every reader in
the plugin reads an absent list as empty — so refusing it would refuse every plan nobody has filed a
bug in. A key deleted by hand is no different from its entries deleted by hand; the guard reads what
the plan holds, and the plan's history is git's and the journal's to tell. Both lists are answered
from **one reading of the plan** per decision (`read_plan`), so a plan rewritten between two reads
cannot answer one list from each version. The evidence reader the phase list asks still reads the
plan's files for the runs they hold.

A deny the guard cannot write on stdout — stdout closed when the hook starts included — is written
on stderr when stderr takes it, and the hook exits 2, the code that blocks a PreToolUse call, either
way. The arming message reads both lists through the guard's own reading and catches every kind of
error that reading can end in, as the guard's entry point does, naming such a list UNKNOWN.

**Fail-loud covers what the guard prints and, since it carries `"onFailure": "block"`, a run it
never finishes.** A refusal the guard prints is a refusal. A guard still running when its
`timeout` runs out is decided by Claude Code rather than by this file: without the key a command
hook past its timeout is cancelled and the tool call goes on, and with it the call is refused -
the *Fail modes* section above records what this was observed doing and on which version.
`.claude/settings.json` registers this guard with a `timeout` of 10 seconds and the key, so a
guard too slow for its plan refuses the tag rather than letting it through; the measurement below
is what tells a slow guard from a refusing one. How long the guard
takes is not written here, because it moves with the plan and the machine; measure it on a tag
command from the repository root, against today's plan, and compare it with that `timeout`:

```sh
time (printf '{"hook_event_name":"PreToolUse","tool_name":"Bash","session_id":"t","cwd":"%s","tool_input":{"command":"git tag v0"}}' "$PWD" \
  | CLAUDE_PROJECT_DIR="$PWD" python3 .claude/hooks/guard-release.py > /dev/null)
```

The hook only decides; it runs nothing, so the tag is never created.

The refusal names an UNKNOWN phase as **unanswerable**, beside the bugs and the provisional phases,
with the remedy for its cause, told apart by whether the phase records a `mergedHead`. A phase with
none is repaired by the command that records it (a `close-phase.py` re-run); a phase that re-run
refuses to backfill stays unanswerable, and only the bypass releases over it. A phase that records a
`mergedHead` git could not answer about — an unreachable commit, a shallow clone, git missing or
timing out; the basis names which — is repaired by making both commits present. A re-run cannot
help it, since a head is already recorded, and until git can answer, only the bypass releases over
it. A full run whose row names no tested head never reaches git at all: the evidence rule skips
it. An older full run that contains the merge still makes the phase whole, and so does a run whose
recorded identity holds at the merged commit - its basis then names the reuse limit, which is that
the environment, the clock, the network and flaky checks were not measured again; otherwise the
phase is refused as provisional, and the remedy is to record the full run that settles it
(`/audit:review <phase> --full`, or the pre-push/CI step). The
refusal lists the first few phases of each kind and points at `/audit:status` for the rest; the
arming message names every one.

| What the guard is asked | Manifest and ledger read clean | Manifest cannot be read, or is not the structure the guard reads | Ledger cannot be read/verified |
|---|---|---|---|
| An open bug, or a provisional phase | **deny** | **deny — UNKNOWN, not "nothing to refuse"** | **deny — UNKNOWN, not "nothing to refuse"** |
| A merged phase whose full-run answer is unknown | **deny — named unanswerable, with its basis** | **deny — UNKNOWN, not "nothing to refuse"** | **deny — UNKNOWN, not "nothing to refuse"** |
| None of these | **allow** | **deny — UNKNOWN, not "nothing to refuse"** | **deny — UNKNOWN** when `meta.fullGate` is declared; with none the ledger is never read, so **allow** |

The way past it is `arm-release-bypass.py`: typing `#release-with-bugs` in the maintainer's own
prompt arms a single-use, time-limited slot that the guard alone can read — nothing the model
writes can arm it, because a guard the caller can satisfy by writing the right words is not a
guard. The arming message names every open bug, provisional phase and unanswerable phase it is
authorising a release over, each apart, and names a list the guard could not read as UNKNOWN, through the same reading the guard itself refuses on, so a
blanket phrase never understates what is being shipped. When the guard itself cannot be loaded, the
message says that instead: a guard that cannot load as a hook refuses nothing, bypass or not, so
the guard file needs fixing before any release.

The tree the guard judges is resolved through `plugins/audit/hooks/_config.tree_for`, asked about
the release command's own effective working directory — never `CLAUDE_PROJECT_DIR` read a second
time. A release typed from a linked worktree is judged against that worktree's own plan, which may
carry a bug or a held phase the project's copy does not.

## What a review session can reach

A reviewer session runs under `--permission-mode auto` with Bash, and the task reviewer's brief
asks it to run each changed behaviour through its real entry point. **Where those runs happen is
decided by `run-agent-session.py`, not by the reviewer.** A copy the reviewer made itself
(`cp -R` of the task's tree) carried the worktree's `.git` file, a `gitdir:` link into the real
repository, so a commit inside the copy - the reviewer's own, or one the verb under review makes -
moved the real task branch and index after the gate had graded them.

- **The sandbox.** Before a task-review session starts, the runner copies the tree's working
  state - its tracked files as the working tree holds them and its untracked files git does not
  ignore; never a `.git` entry, never an ignored file - into `sandbox/` in the session's own
  TMPDIR, runs `git init` there and commits the copy, so git inside it works on a repository of
  its own. The prompt ends on a `## The sandbox` section naming the path, and the brief's
  entry-point section sends the reviewer there; a brief read by path has no sandbox behind it and
  asks for no run. The copy is removed with the TMPDIR, however the run ends (the same `finally`
  that removes the TMPDIR). **It fails loud:** a working state that cannot be copied or committed
  is `io-error`, and no session starts without its sandbox. `tests/test_run_agent_session.py`
  shows a commit in the sandbox leaving the real branch and index unchanged, beside a plain copy
  of the same worktree moving both.
- **The PATH.** Every purpose but the writer - a task review, a phase review, a validation -
  starts with PATH opening on a directory of refusing `claude`, `gh` and `az` scripts in its
  TMPDIR, so a verb under review that starts one reaches no nested session its budget does not
  cap, no CI dispatch and no cloud write on the operator's credentials. The variables that point
  git at another repository (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE` and the rest of
  `GIT_LOCATION_VARS`) are dropped, and `GIT_CEILING_DIRECTORIES` is the session's TMPDIR, so git
  below it finds no repository above it. The writer's environment is untouched: it keeps its
  tools.

**What this does not hold, stated rather than hidden.** It is containment against a reviewer
following its brief, not against one working around it:

- A write outside the sandbox is refused by nothing. The reviewer's cwd is still the real tree
  (it reads the task's files there, and the plugin's hooks resolve the project from it), and no
  PreToolUse hook can read a Bash command's write targets - an interpreter, or the verb under
  review, writes wherever it opens - so a guard over the command's text would be the spelling
  guard this document refuses elsewhere. `agents/audit-reviewer.md` forbids the write, and that
  rule is prose.
- A CLI called by its absolute path is the real one, and the refusing directory lies in a TMPDIR
  the reviewer can write.
- HOME is the operator's. The CLI reads its login and settings under HOME, so a scratch HOME
  would start the session without them (not probed here); a tool run inside the session can read
  and write the operator's home directory.
- No network tool is refused, and the reviewer file's rule against one is prose.

## What the usage ledger records

`meter-usage` reads the session transcript to recover token counts, which Claude
Code does not pass to hooks directly. It is worth being precise about what that
does and does not capture, because "the plugin reads your transcript" deserves a
straight answer:

- **Recorded**, to `.claude/usage/<YYYY-MM>.jsonl`: token counts per tier, the
  model id, an hour-resolution timestamp, the git branch, the repo directory name,
  the session/subagent ids, the resolved phase/task, and the author.
- **Never recorded**: prompt text, response text, thinking, tool inputs, tool
  results, file contents, or file paths. The ledger is counts and dimensions only.
- Transcripts are opened **read-only**; nothing is ever written back to them.
- The author defaults to `git config user.email`. Set `usage.authorMode` to
  `"hash"` for a pseudonymous but still groupable id, or `"none"` to drop author
  attribution entirely.
- The ledger is **gitignored by default** — it is local telemetry until a project
  decides otherwise.
- Set `usage.enabled: false` in `.claude/audit.config.json` to turn the whole thing
  off; the hooks then return immediately.
- The meter's **only** outputs are two `systemMessage`s, never a decision: one when
  the task in flight passes the project's outlier cost band (at most once per task
  per session), and one on `SessionEnd` summarising what the session cost. Both
  carry counts, task ids and a dollar figure — never anything read out of the
  transcript — and block nothing. Under `usage.showCost: false` the first states a
  multiple and the second omits the figure, so the setting is not defeated by
  either message.
- **The panel's trust boundary is the token, and the token is as private as the
  pidfile that carries it.** `/audit:panel` trusts every local process that can
  read that token, not merely one that already runs inside this session: holding
  it grants every write the panel's API exposes, including the composition levers
  (`meta.reviewSkill` / `meta.buildCommands`, `phase.review.model`, `task.model` /
  `task.skills`) and the Sweep route above — the gate command the token-holder
  sets is the one the next `/audit:phase`/`/audit:review` run actually executes,
  and that write is journalled like any other. `panel-server.py`'s `do_GET` serves
  `GET /` with no token check and embeds the token in the page it returns, so
  reaching the port at all is reaching the token; `_write_pidfile` writes the
  pidfile carrying that same token through a plain `open(path, "w")`, with no
  `os.chmod` narrowing its mode, so today any local account that can read the
  pidfile — not only the one that launched the panel — can read the token too.
  That is wider than `commands/panel.md`'s "requires a per-launch token on every
  API call" reads on its own: a token on every call is not the same claim as who
  can obtain the token in the first place.
- `/audit:panel`'s **Export report** button writes only to the report location
  derived from the project's own `manifestPath`, re-checked against the project
  root; there is no path parameter on the route to traverse with. The rendered
  file is served back through the panel's token-guarded origin.
- `/audit:panel`'s **Sweep** button is the panel's **only route that mutates git**,
  and it is deliberately the narrowest one in the surface. `POST /api/worktrees/sweep`
  takes **no path, no branch and no force parameter** — nothing a caller sends names
  what gets removed. The route resolves the plan, hands it to the same
  `_worktrees.sweep_plan()` the CLI calls, and executes only what that planner
  returned, in the planner's order (worktree first, branch second, because git
  refuses the reverse). It runs behind the loopback and token guards, takes the
  manifest write lock, and appends a journal row.
  **The dry run the operator confirms is a property of the page, not of the
  server**, and that distinction is stated rather than blurred: the server keeps no
  record of a prior dry run, so a caller that already holds the token can `POST`
  `{"apply": true, …}` first. What that buys an attacker is nothing — holding the
  token is holding the panel — and what it buys the operator is real: the button
  cannot delete anything they have not been shown. `apply` is opt-in per verb on
  both sides, so naming none is refused rather than read as "all of them".
  **Four conditions, all failing closed, and the first two are about permission
  rather than safety:** the worktree must carry the plugin's own provenance marker
  (written by `add` into the worktree's admin directory, which git deletes with it —
  so it cannot be forged by moving a directory), the phase must be settled (signed
  off, no task open, `mergedAt` recorded), the branch must be contained in its
  parent, and the tree must be clean. A worktree somebody else opened is reported
  and never touched, from either side. Removing one of those is a **major**: it
  widens what a confirmed click can delete.

## The audit trail: tamper-evident, not tamper-proof

**What is recorded depends on `journal.enabled`, and the default records the least.**
Unset - the default from 4.0.0 - the trail holds the rows the plugin's own verbs and
the panel's saves write: a task started or closed, a bug filed, the row a task commit's
`Audit-Row` trailer names, and the rows about sessions, gate runs and drive decisions
(README, *Audit trail*, lists them with their `details` keys). The `journal-writes` hook adds a light row for each
edit-tool write of the plan or the config - who (`kind`, `role`, session) and the
state it left (`stateHash`), no field diff - and the `bash.unsandboxed` row, and keeps
no pre-image of the plan (`_config.journal_call_mode`). A shell or MCP write of the
plan is not recorded under the default: noticing one needs the per-file baseline the
default does not keep. Set `true`, the hook records as it did before 4.0.0, and what
follows describes that. Set `false`, nothing is written at
all, the verbs' rows included.

With `journal.enabled` true, every write to the manifest or to
`.claude/audit.config.json` — whichever tool made it, a shell command inside a
`Bash` call included — appends a row to an append-only, hash-chained journal
(`scripts/governance/audit-journal.py`, written by the `journal-writes` hook and by the
panel's own saves). Each row carries who, when, what changed, a hash of the
document the write left behind, and the hash of the row before it.

One row is not about the plan at all: a Bash call carrying
`dangerouslyDisableSandbox` appends `bash.unsandboxed` with a **digest** of the
command, its byte length, its program name, and the cwd relative to the repo.
It is here because the same property is what makes it worth having — an
event nobody can prevent is at least one nobody can quietly deny, and this is
the file that makes denial expensive. Ordinary sandboxed Bash calls are not
recorded; the flag is what is read, so the journal cannot decay into a shell log.

The claim it makes is narrower than "an audit log", and the difference is the
point:

- **What `audit-journal.py verify` detects.** A row **edited** after it was
  written (it no longer hashes to its own contents), a row **deleted** or
  **reordered** (the chain breaks at that point), a file **renamed** into another
  writer's slot (the first row's anchor is derived from the file's own name), a
  **torn tail** from an interrupted write, and **out-of-band drift** — a manifest
  or config that changed with no row to explain it. Against git it holds one rule:
  every row the **committed** copy carries must still be in the working copy, with
  its content unchanged and in the same order. A **committed row that is gone, or
  whose content moved**, is a finding. A file whose *links* were recomputed while
  every committed row's content survived is a **warning**, not a finding — that is
  what resolving a divergence does, and `audit-journal.py merge` is the only thing
  that legitimately does it. (A byte-for-byte prefix is still the fast path, since
  it implies presence, content and order in one comparison.)
- **What it cannot detect.** A forger who rewrites the *whole* file, recomputing
  every hash forward, produces a chain that verifies. There is no way around this:
  a tamper-**proof** log needs a secret the tamperer cannot read, and there is
  nowhere on a user's own machine to keep one from that same user. Deleting the
  journal, or a file of it, is the same class of act — and this bullet used to
  call it *"deliberately loud rather than silent: `verify` sees the rows go
  missing"*, which was **wrong**, and wrong about the cheapest of the three
  attacks. Every pass walked the files that were **on disk**, so a deleted file
  held no missing rows — it was in no list at all, and the chain over what
  remained verified clean with `rows: 0` and nothing to say. `verify` now asks git
  what it **tracks** under the journal and the evidence directory and compares
  that against the working tree, so a **committed file that is gone is a FINDING
  naming it**, whether one file went or the directory went whole. A file that was
  never committed and is then deleted still leaves nothing behind — that is
  absence rather than evidence, and the doctor's *never committed* warning is
  what covers it. A row **inserted between** committed rows is no longer forbidden
  outright either, which is the price of the merge above — and this bullet used to
  present the mitigation as *"the chain itself plus the merge commit's two
  parents"*, which reads like a check and is not one. **Nothing requires a merge
  commit, or a `journal.merge` row, for that warning to be the harmless
  reading.** So an insertion and a legitimate re-link produce the identical
  warning, and the code cannot tell them apart: `verify` says the committed rows
  are all still present and in order alongside extra ones, `/audit:doctor` names
  the class and prints where to look, and the judgement is the reader's. That is
  what "tamper-evident, not tamper-proof" costs here, stated where it is paid
  rather than left to be inferred from a warning's wording.
- **What it never sees.** The CONTENT of a shell write. `sed -i` and `>` do not
  reach an edit-tool matcher, so no row says what they changed — they surface
  instead as out-of-band drift, and `guard-bash-writes` reports a shell write
  *into the journal directory* after the fact. (A `bash.unsandboxed` row records
  that an unsandboxed command RAN — and not even the command itself, only a
  digest of it; never what it wrote.) Anything written while
  the plugin is disabled is invisible for the same reason every other guard is:
  the user's own switch outranks it.
- **What it records.** The same shape as the ledger's dimensions — the change
  itself (`P1.2 · model · sonnet -> opus`), the resolved author under
  `usage.authorMode`, the session id, and hashes. One exception to what follows:
  a `session.ran` row may carry `lastMessage`, and a gate run's
  `task.testEvidence` / `phase.testEvidence` row `failTail` — excerpts of an
  agent's last message and of a failing run's output —
  and those can repeat file contents, prompt text, a command or a secret —
  machine paths are redacted in them, and nothing looks for secrets. Otherwise
  never file contents, never
  prompt text, and — since the row below — never a command, a machine path or a
  host name.
- **What `actor.kind` proves.** Each row names one kind of writer, `owner`,
  `panel`, `drive`, `session`, `ci` or `shell`, with `actor.role` (`writer`,
  `reviewer`, `main`) where the process shows one. The kind is read off the
  writing process's environment, except where a writer names a word of that list
  to the journal library (the panel and the prompt hook do), which is kept. So
  it says what the writer was started as or called itself, not who a person
  was: a same-user process can set the variables or call the library with the
  word. Role `main` cannot tell the owner's `!cmd` from the model's
  tool call.
- **Whose answer a drive stop got.** `drive-phase.py answer <word>` can be run
  by any session, so a `drive.answer` row alone cannot say whether the owner
  chose the word. The prompt hook (`detect-plan-skip`) writes an `owner.prompt`
  row — actor kind `owner`, via `owner-prompt` — when the owner's typed prompt
  (`_config.owner_prompt`, which answers nothing for a subagent or a
  runner-started session) carries one of an open stop's option words. The row
  holds the word, the phase, the stop's decision and subject, and in `parent`
  the hash prefix of the `drive.stop` row that opened the stop — never the
  prompt. The `drive.answer` row cites the owner row in its own `parent`, or
  carries `parent: null` and a `basis` saying no owner prompt named the word, so
  the answer came from the session. What this does not hold: the row is
  forgeable the way the standing-approval rows are — the journal refuses it to
  every writer but the prompt hook (*Owner evidence has one writer*, below),
  but a same-user process can still write its bytes into a journal file
  directly — a word typed for another
  reason (`carry` in a sentence) is recorded as named, and a stop whose
  `drive.stop` row was never appended cannot be cited at all.
- **An answer the drive took itself says so.** Under `executor.autonomy` (on unless set
  false) the drive answers the decisions `_autonomy.DRIVE_ANSWERS` names with their default;
  each such `drive.answer` row's reason opens with `the drive's own answer
  (executor.autonomy):` and the phase counts them under `drive.autoAnswered`, so the trail
  tells them from an owner's or a session's. None of them is a guard's answer: a review
  whose intent diverges, a gate red at the task's base, a red-first proof that did not hold
  with no round left, a high risk and a landing are printed for a human whatever the key
  says, and a widen never declares a path under `.claude/`, `.github/`, `hooks/`,
  `commands/`, `agents/` or `skills/`, or `CLAUDE.md`, `AGENTS.md` or `SECURITY.md`. What
  this does not hold: the key is the project's config, which a same-user process can edit.
- **A standing grant is the owner's typed prompt, journaled.** `#approve-high-risk` lets a
  high-risk commit through unasked and `#approve-diverges` answers a task review whose only
  open item is the intent answer `diverges` with `continue`, the grant's words as the reason;
  `#revoke-high-risk` / `#revoke-diverges` disarm each. Both are read by
  `_config.standing_approval_across`, and the reading has a boundary:
  - **Which journals.** Exactly two: the reading process's own tree's, and the main
    worktree's, whose path is the parent of the common directory
    `git rev-parse --git-common-dir` answers in the reader's own project. No other worktree is
    listed, read or judged, because every way of telling a writer-free linked tree from a
    writer's — a marker, its `.git` file, git asked inside it — is state that tree's writer can
    forge. Both are read under the reading tree's config, never the config a tree holds. A
    task tree's admin directory is likewise the `worktrees/<name>` entry under the common
    directory git names, never the one the tree's `.git` file points at, and a common directory
    found inside the tree itself names none, so `task_binding` refuses rather than reading the
    tree unbound. **Where the prompt hook writes.** Every arming and every revocation, of
    both grants, goes into the main worktree's journal, whichever checkout the owner's session
    is in: the main worktree is named the same way (`_config.standing_home`), and the journal
    is placed by the main worktree's own config. Since every reading reads that journal, a
    revocation typed in one phase checkout stops a drive in another and the main checkout's
    reading alike. When the main worktree cannot be named — a repository whose common
    directory is not `.git` — or its journal cannot be written, the hook writes nothing and
    says the grant was NOT armed or NOT revoked, and why. The residual: a same-user process
    writing raw bytes into the main worktree's or the drive's own tree's journal is not
    stopped here; the writer-session sandbox is what closes that.
  - **Which rows.** Only rows whose actor is kind `owner` and via `owner-prompt`
    (`_journal_io.owner_row`). They are owner evidence, and *Owner evidence has one writer*,
    below, says who may write one: every `audit-journal.py` verb that writes a row it did not
    compose refuses that via, an arm/revoke action and the owner kind, through one predicate
    that compares the spelling with spaces and case folded: `append` of its arguments, and
    `merge` of any row a side carries that the target does not already hold — a row both sides
    carry included, since both are the caller's. The prompt hook writes them through the
    journal library directly.
  - **Which order.** An arming is not read when its `ts` names no moment, when it is stamped
    past the reading clock, or when it is stamped more than `_config.STANDING_SKEW_SECONDS`
    past a row chained after it in its own file — it was ahead of the clock when first seen,
    so it stays refused once its stamp has passed. An arming's moment is never later than the
    first time the reading tree saw it: that tree's untracked `.claude/state` keeps each arming
    row's first sighting (`_config.STANDING_SIGHTINGS_FILE`), a row first seen while stamped
    ahead stays refused for good, and a record that cannot be read or written reads as not
    armed, with the reason. A revocation stamped more than that past
    the clock is not read either; the reading names every refused row under `future`. A
    revocation beats every arming whose moment is not later than its own, in whichever tree
    either sits, except an arming chained after it in its own file.

  A diverges answered this way writes a `review.diverges.used` row naming the task and the
  arming row, and closes none of the review's findings: they stay open for sign-off triage,
  where a med or high one gets a fix task. What this does not hold: the grants hold against
  the `audit-journal.py` verbs and every other plugin writer, which the journal refuses an
  owner-prompt row, and against a writer session
  that carries the runner's writer-session marker, for which the prompt hook answers nothing.
  They do not hold against the same user. Any same-user process — today including an
  unsandboxed writer session — can run the shipped prompt hook itself with the writer-session
  marker removed from its environment and a payload carrying `#approve-high-risk`, or call the
  journal library the hook calls, and arm a grant stamped at the current time with one
  command; every check under *Which order* passes, because the row is the hook's own. Such a
  process can equally write the bytes of an arming row into a tree's journal file directly,
  stamp included. This is the same residual as the raw write, and the same thing closes it:
  the writer session's write boundary, which is tracked as its own work. The same process can edit or delete the first-seen record in a
  tree's `.claude/state`: a deleted record reads as empty, so a row first seen after that gets
  a later first sighting, and one stamped ahead can then read as seen after its stamp.
  The hash chain proves a row was not edited after the next row was chained to it, and that the
  committed file is the one verified; it does not prove which process wrote a row, so it cannot
  tell such a row from the hook's own. `guard-edits.py` refuses an Edit-tool write into the
  journal, and a committed row stays attributed in git.
- **A row's free text is redacted; a caller's is refused before it is ever
  written.** Every writer that appends a row — the hooks, the panel, and the
  argument-taking scripts behind `commit-task-work` (both its commits),
  `audit-journal`'s own append,
  `record-risk-confirmation` and `close-phase` — passes a row's free text
  through the same redaction before it is hashed: a machine path inside it is
  replaced, the row still lands, and the append is never lost over wording. None
  of those scripts asks whether a caller's own free text carries a machine
  path before writing it anywhere. The two places a human's prose becomes a
  committed document do ask, and ask first: `audit-task`'s description, outcome
  and note flags, a `--gate`, `--gate-set` or `--verified-by` value on any verb
  that takes one, and a panel save, each refuse a value carrying a machine path
  at the verb, before the manifest write or the row for it exists — because a
  redacted row would still leave the raw path sitting in the manifest itself,
  which nothing afterwards un-writes. The fail-mode table above still holds for
  both: the journal hook's own failure stays silent and no-op either way, since
  the refusal a caller meets is the verb's door, never the recorder's.
- **The plan's own save scrubs every string, except a value the plan
  executes.** Every write of the plan — an index, a shard or a single file —
  passes each string through the same redaction a row gets, because a red
  helper's sandbox description or a runner's stderr reaches the plan through
  callers that composed the text themselves. A value the plan executes or
  configures is written as given instead: a build command, the node preamble,
  the full and phase gates, the runtime boot, `gitRoot`, a phase's `testGate`
  and its derived runner, always-run and smoke entries, and a task's
  `tests.gate`, in a live phase or a parked proposal alike. Rewriting one would
  leave a gate that no longer runs, changed with nothing saying so. Those
  values are named by their position in the plan
  (`_manifest_io.PLAN_EXECUTED_POSITIONS`), never by a key name, so a field of
  the same name anywhere else is still scrubbed. What keeps a machine path out
  of them is the door that writes each one, which refuses it naming the field
  and a spelling that runs on any machine — repo-relative, or a name `PATH`
  resolves: `audit-task`'s `--gate` and `--gate-set` on every verb that takes
  them, a batch file's gates, the panel's save of `meta.buildCommands` and of
  `executor.worktreeSetup`, and `derive-phase-gate`'s derived entries.
  `tools/check-committed-pii.py` remains the backstop for a hand edit no door
  saw. A save that rewrote anything writes one `plan.redact` journal row naming
  the JSON pointers it rewrote and never their values; `test__manifest_io.py`
  fails any plan write under `scripts/` whose function does not report its
  redactions, and holds the rewrites the scrub makes to the committed plans on
  record, so rewriting historic prose is a decision rather than a side effect.
- **The writer's own check and the commit-time detector read one shared table
  of regex shapes**, rather than two separately spelled lists that could
  drift apart: a POSIX home directory, a Windows user path, a home directory
  flattened into one directory-name slug the way a harness names its scratch
  and session directories (anchored at the slug's own start, so a kebab-case
  word holding the home word in its middle is left alone; a slug followed by
  a further segment, or closed by a path separator, is always taken; and a
  lone dash-led user segment is taken where a value stands — after a drive
  letter's own dash, before a path separator, or after the start of a line, a
  path separator, a quote, `=`, `:` or `(` — and left alone where a sentence
  or a code span holds it, led by whitespace or a backtick, so an option whose
  name begins with a dash and the home word is not read as one; that line is
  drawn by the character before the segment, so it misses both ways, and
  both are open: option or value text that merely begins with the dash and
  the home word, standing after `=`, a quote or `:`, is read as a slug, and a
  real slug standing in a value position behind whitespace alone, as after a
  key's colon and a space, is not), a
  URL-escaped path, a tokenized
  temp-directory session, and an unexpanded tilde path — the last refused at
  the writer's door even in prose, by choice, because the commit-time
  detector reads the same pattern and fails the build on it, and a row the
  writer let through would be one the build rejects after its hash chain made
  it permanent. A token in any of these may also start right after a URL
  scheme's `://`, and, for the file scheme only, right after a file URL's
  host as well: a file URL's host names the machine whose disk the path is
  on, so a file URL into a home directory is refused, redacted and flagged
  exactly as a bare path is whether or not it names a host, while an
  `https://` URL with the same host and the same path is left alone, because
  its host names a web server and its path is a page.
  `tools/check-committed-pii.py` takes these same pattern objects for its own
  rows rather than keeping a copy of its own, so a shape added to one side is
  read by the other without being told twice. The one deliberate difference:
  the writer additionally requires a separator before `Users`/`home` —
  leading the match, or following a file URL's host — because a repository
  may hold a `home/` directory of its own with nobody left to overrule a
  refusal of it; the detector, reading committed bytes a human reviews, does
  not. **That difference is an open class, not a settled one.** A home word
  with no separator before it passes the writer and is flagged by the
  detector, so a row carrying one is written, hash-chained, and then fails the
  build, with nothing left able to change it but a declared `BASELINE` row in
  `tools/check-committed-pii.py`. It is the failure the unexpanded tilde path
  was moved to the writer's door to prevent; this pair has not been moved,
  because closing it means either refusing a repository's own home-named
  directory at the writer or excusing the same bytes at the detector, and
  neither side is chosen yet. The
  writer's own check asks one more shape the regex table does not carry — the
  checkout's own root, resolved per project rather than pattern-matched, so it
  is not a shape the detector (which has no one project to ask about) reads at
  all. A path through a symlinked directory is redacted and recorded in the
  spelling the writer used, not the link's resolved target — whether it falls
  inside or outside the project is still decided on the resolved path.
- **What it deliberately does NOT record, because the journal is committed.**
  A user found their own user name and their whole directory layout inside a
  committed row ([CWE-532](https://cwe.mitre.org/data/definitions/532.html)),
  which named a person's computer in a repository that goes to clients. Three
  changes, all at the one boundary every writer passes through: a command is
  stored as an unsalted SHA-256 digest, its UTF-8 byte length and its program
  name — never its text; a `cwd` is stored relative to the repository, or as
  `<outside-repo>` when it is not inside one; and `actor.host` is not stored at
  all, because nothing ever read it. The digest exists so a claimed command can
  be *checked* — hash your candidate and compare — which is exactly why it is
  unsalted, and a salt this project could ship would be published with it. So a
  short command drawn from the obvious vocabulary is recoverable by someone
  willing to enumerate that vocabulary; what is never written down is the part
  that identifies a person: the paths, the host names, the arguments. That is
  data minimisation and friction, not anonymisation.

- **The evidence record is chained too, and the trail's section above is its
  section.** Until it was, the record of the *measurement* — the file a green gate
  points at — was the one committed file here with no chain at all: a string
  replace turning a recorded `failed` into `passed` left `verify` reporting no
  findings. Every row now carries `prev` and `hash`, computed by the journal's own
  functions and seeded from the file's own basename, and `audit-journal.py verify`
  reads **both** records and exits non-zero when either has findings. What it
  detects and what it cannot are word for word the trail's, including the forger
  who rewrites the whole file. Two things are this record's own. A row written by a
  release **before** the chain existed carries neither key and is reported as a
  counted warning naming what is unprotected, never as tampering — grading an
  upgrade as forgery is how a check teaches its reader to skip it — and the gap
  closes itself, since the next recorded run links onto those rows. And an
  unchained row appearing **after** a chained one *is* a finding, because without
  that the chain is opt-out: deleting two keys would put a row back outside it.
  The finding names the innocent reading (an older copy of the plugin appended it)
  rather than asserting forgery; nothing there can tell the two apart.
  The journal anchor that predates this is the **weaker** layer and not a fallback:
  it records the whole file's digest as a *warning*, compares it only against the
  newest trail row naming the file — so a later recorded run re-anchors rewritten
  bytes and the warning goes — and a row written without going through the
  recorder is anchored by nothing.

- **A run's record is committed too, in the plan, and carries no program output at all.**
  A test gate's stdout is the highest-risk text this plugin could ever store — stack
  traces, absolute paths, environment values, occasionally a token — so it is not
  stored. Not truncated, not redacted: **not stored.** `run-test-gate.py` holds the
  merged output in memory only long enough to count checks and scrape file paths,
  and nothing carries it further. A record is assembled from named fields rather than
  copied, which makes that a property of the writer instead of a habit each caller
  has to remember.
  What a record *does* carry is bounded the same way a journal row is. A **command** is
  stored verbatim only where the manifest already publishes it — a gate entry is
  already committed in the plan, in plain text, so storing it exposes nothing new —
  and anything else falls back to the same digest, byte length and program name the
  journal uses. **Paths go through the same `<outside-repo>` rule.** Lists are capped
  and the cut is *counted beside them*, because a truncation nobody announced reads
  as "that is all there was".
  The consequence to be aware of: a run's record names the gate commands your
  manifest declares. If a gate entry itself contains something you would not commit,
  that was already true of the manifest before any run recorded it.

  Existing history is left alone — rewriting a committed row would break
  `verify` on every clone, since the hash covers those exact bytes.
  `tools/check-committed-pii.py` reads what git tracks and fails the build on a
  committed artifact that carries machine identity, with the rows that predate
  the change declared in its `BASELINE` with a reason.
- Hand edits to the journal are refused by `guard-edits.py`, and a shell meets
  the same refusal: `guard-secrets-read`'s PreToolUse Bash arm reads the
  journal as a write target too, and refuses a redirect, `tee`, `sed -i`,
  `git`'s `--output`, the destination of `cp`/`mv`/`install` (a slashless last
  operand that already exists as a directory on disk, or that an earlier
  clause creates with `mkdir` or links with `ln -s`, is read as one, the same
  as a trailing-slash spelling; a directory copied whole is read as every file
  in it, unless its destination root lies outside the project and every
  linked worktree of it, where it is one destination), any of those handed to a shell's `-c` or to `eval` as a quoted
  argument, and a write call inside an interpreter typed as the command itself
  (`python -c`, `node -e`, or either's heredoc spelling, reading a keyword
  `mode=` — `open(p, mode='a')`, with other keyword arguments ahead of it too —
  the same as the positional mode) that names the journal — at every tier, to
  every session, exactly as `guard-edits` refuses the edit tools. **A command
  nested one level past the walk's own bound is read for the journal too, at
  every tier**: it is not walked further, but its own write targets are read
  flat, so an append nested one level too deep is refused at observe and warn
  as well as where the gate denies. A nested read is allowed at every tier.
  **This closes what used to be open**: a `sed -i` reached through
  `bash -c "..."` used to be read only in its bare spelling, and an
  interpreter write naming the journal was not read by this arm at all.

  **These residuals are named rather than assumed**, and none is chased with
  more grammar, because every spelling a reader closes leaves the next one:
  - an interpreter's journal append **handed to a shell or to `eval`** is not
    read as a journal write. The interpreter reader reads a program typed at
    the top of the command, and the handed-command walk grades a handed
    command's shell write shapes — a redirect, `tee`, `sed -i`, a copy — not
    the code of a program inside it;
  - a journal redirect handed **two or more levels past the bound** is not
    read flat. It is a command handed on past what the guard reads, which the
    plan gate refuses at its deny tier only, as a write nobody can place;
    observe and warn allow it and say that the destination was not
    established.

  The verdict of each at every tier is not left to this paragraph: each is a
  known-divergence row in `tests/test_hooks.py` (`r01` and
  `r02`), asserted as observed, which goes red the day either verdict moves. The hash-chained
  journal is what catches either write, after the fact: `audit-journal.py
  verify` reports a row that does not chain onto the one before it, and
  `guard-bash-writes` reports a shell write into the journal directory once it
  has landed.

  The quoted-argument reading here is this hook's own, built for this write
  arm — a redirect or `tee` inside a quoted word is skipped only where the
  word is provably text (an argument of `echo`, `printf` or a `grep`-family
  program, or of `git` for a subcommand whose quoted words are a message, a
  pattern or a path with no global `-c`/`--config-env` in play and, for
  `git grep`, no pager option in any spelling git accepts — `-O`, stuck or in
  a short-option cluster read up to its first option that takes a value, so a
  pattern stuck to `-e` is a pattern, and `--open-files-in-pager` or any
  prefix of it git resolves) or is already graded in its own view (the handed
  command of `eval` or of a shell's `-c`). **An environment assignment ahead
  of the program is never text**, bare or through `env`: the program reads
  its environment, and git runs what `GIT_EDITOR`, `GIT_EXTERNAL_DIFF` or a
  `core.editor` inside `GIT_CONFIG_PARAMETERS` names, so a redirect inside
  the assignment word is read as live. Only the assignment words are: the
  program's own arguments keep the reading above, so an env-prefixed commit
  message or grep pattern that mentions a redirect is the text it is without
  the prefix. The cost of that line is a residual of its own, in a class this
  write arm does not read at all — text a shell runs as a script it was handed
  as data, the way a sentence echoed into a shell's standard input is: an
  editor or pager variable naming a bare shell runs the commit message or the
  log output as a script, and that message is read as text. Its verdict at
  every tier is written down the same way, as the known-divergence row `r03`
  in `tests/test_hooks.py`. Every other
  program's quoted redirect or `tee` still reads as a write — and that reading is not
  shared with `guard-history-rewrite`'s older reader for a shell's `-c` and
  for `eval` elsewhere in this document — that reader still takes `eval`'s
  argument as only the next word, so a fix to one reading does not reach the
  other. `journal.enabled: false` turns the whole thing off.
- **A shell command is blamed for a journal file only when the bytes do not show
  another writer.** `guard-bash-writes` reports every journal file that goes dirty
  after a Bash call, and it used to call each one a shell write into the trail unless
  THIS session's sidecar claimed it — so a peer session's hook rows, a plugin script
  whose state landed in another directory, and a merge were all reported as tampering.
  The verdict is read from the content now, once per file, and each names its
  evidence: bytes identical to the file at `MERGE_HEAD` or `ORIG_HEAD` are the merge's
  (or the reset's or rebase's) — but only when git wrote that ref inside this pass's
  window, since `ORIG_HEAD` outlives the operation that set it, and never when the
  bytes are HEAD's own version with rows cut off the end; new rows that leave the committed bytes untouched,
  chain onto the committed tail with hashes that verify (`_journal_io`'s own algorithm),
  carry `via` hook, cli or panel and are stamped inside the window are **the plugin's
  own**, named by session or writer. Anything else — a rewritten row, a broken chain,
  another `via`, a stale stamp, no git to ask what is committed — keeps the tamper
  notice. **What this does not claim:** a row forged with the public algorithm, a
  plugin `via` and a fresh stamp is taken for the plugin's; the notice is a PostToolUse
  report and was never a lock, and `verify` plus the review of the commit remain what
  closes that door. A peer session's sidecar is still not read, for the reason it
  never was: honouring its claim would pass a real `sed` into a file that session had
  once appended to.
- **A write is attributed to a shell command only if it happened inside that
  command's own window.** `journal-writes` and `guard-bash-writes` used to judge a
  change against the last thing they remembered (a slot, the previous Bash call's
  dirty set), so a peer's write — a verb run while this call was open, or a file
  dirtied minutes before it — was read as this call's. PreToolUse now notes when the
  call began (`_config.record_call_start`, a small file under `stateDir`, written and
  never read on that path). The recorder withholds a row for a state a journal row
  already holds (any session's), and journals one nothing accounts for **without a
  session id** and with `changed during this command; this session or <other>
  wrote it` when a peer is evidenced in the window (a journal row of its own stamped
  inside it, or a live lock it holds); the guard absorbs a path that changed before the
  start and, for a manifest path a live peer's lock governs, names both candidates and
  orders no stop unless the command's own text names the write. **What this does not
  claim:** the evidence for a path with no earlier digest is its mtime, which can be
  touched; a peer that has written nothing the trail records and holds no lock is not
  evidenced, so its write inside the window is still read as the call's; and a call
  with no recorded start keeps the older rule.

So it is a smoke detector, not a vault: it makes a quiet change loud, and an
accident visible. If your threat model includes an adversary with write access to
the repository and a motive to cover their tracks, the honest answer is that this
raises the cost and does not close the door — commit the journal, and let the
review of the commit be what closes it.

## The capability policy: what it can and cannot hold

Since 0.30.0 a project can say which skills, subagents and MCP tools may be used
in it (`policy` in `.claude/audit.config.json`, enforced by
`hooks/guard-capabilities.py`). It ships **inert** — every kind defaults to
`allow` with no deny rules — so it changes nothing until someone writes a rule.

It is worth being exact about the reach, because a guard whose limits are
unstated gets relied on for things it cannot do. **Four flags, all of them
consequences of running as a plugin hook rather than as the platform:**

1. **Subagent hooks are not inherited on every version**
   (anthropics/claude-code#43772). Inside a subagent the policy may simply not be
   consulted, which makes it advisory there rather than enforced. There is no way
   for the plugin to detect this per call, so it reports the only local evidence
   it has: `guard-capabilities` leaves a marker when it runs with a live policy,
   and `/audit:doctor` **warns** when an active policy has no marker.
2. **It denies the tool, not the knowledge.** Denying a skill stops the Skill
   tool call. It does not unread a document the model has already been given, and
   it does not stop the same work being done by hand. This is a control over
   *invocation*, which is the only thing a tool hook can see.
3. **The user's own switch outranks it.** Claude Code lets anyone disable a
   plugin — by design — and a disabled plugin's hooks do not run. So the plugin's
   own components (its commands, skills and agents) are **not** deniable through
   its own policy: a rule aimed at them does not take effect, and is reported as
   a validation finding rather than silently ignored. The honest claim is not
   "unremovable" — it is "not removable *quietly*", since removing them means
   disabling the plugin, which is visible in `/plugin` and to `/audit:doctor`.
4. **Hooks cannot gate hooks.** Another plugin's hooks run in the same session
   and nothing here can refuse them. The panel inventories what is installed;
   it never claims to enforce against it.

The file the policy lives in is held too: a subagent's or a writer/reviewer
session's edit-tool write to the audit config is refused and the main
session's is asked (`guard-edits` rule 7,
under *Known bypass classes*, item 3). A shell-form write of it is not refused —
the residual stated there — so against a governed agent with a shell the policy
is enforced on the edit tools and recorded, not refused, on the shell.

Everything uncertain resolves to *allow*, in keeping with the fail-open posture
above: no policy engine, a malformed block, an unreadable manifest and an
internal error all permit the call. `onViolation` chooses what a real violation
does — `deny` (refuse), `ask` (manual approval per call) or `warn` (allow it and
say so). `warn` is deliberately **not** a `permissionDecision: "allow"`, which
would bypass the permission system entirely: an advisory must not grant anything.

Blocking uses the canonical PreToolUse JSON protocol
(`permissionDecision: "deny"` + reason, exit 0). Internal errors fail **open**
deliberately: a buggy guard must never brick legitimate work — but that means a
crafted input that *crashes* a guard bypasses it. Every hook carries an explicit
`timeout`, and the figure is not the same for all of them: `plugins/audit/hooks/hooks.json`
holds each hook's own.

A **malformed** `.claude/audit.config.json` falls back to defaults — meaning
your custom secret patterns and rules are NOT applied — and is surfaced once
per session (`detect-plan-skip`) and blocks `/audit` at preflight.

## Known bypass classes (accepted, documented)

1. **Arbitrary Bash writes.** `sed -i`, `tee`, `>`/`>>` redirects (incl. heredoc
   redirects) into source files are blocked since 0.3.0, and inline-eval writes
   (`python -c "open(...,'w')"`) are heuristically blocked — full Bash-write
   coverage is statically undecidable (obfuscated redirects; upstream:
   anthropics/claude-code#29709).

   **Blocked means "at the tier that file would get from `Edit`",** for both forms
   alike — see *When the plan gate actually blocks* above. A file an `in_progress`
   task declares is not blocked by either; a file outside the repository is
   neither form's business; and which extensions count comes from
   `tddReminder.sourceGlobs`, which deliberately excludes `.json` so that no
   consumer's package manifest is gated by a redirect. The interpreter form
   answered none of those questions for a long time — it refused whatever its own
   extension list matched, at every tier, and said the plan-first gate had done
   it.

   **What that heuristic reads, stated because the residual is the point of this
   list.** A heredoc fed to an interpreter is graded exactly like `-c`/`-e`
   (`python3 - <<PY` is the same capability, spelled differently), and the path a
   write call names is RESOLVED rather than required to be a quoted literal beside
   the call: a literal, a concatenation of literals, or one hop of binding
   (`p = 'src/app.ts'` … `open(p, 'w')`). That last shape is what every two-line
   bulk edit uses, and it walked through until somebody measured it — the pattern
   knew the adjacency rather than the capability, which is the same root as the
   heredoc gap one fix earlier. **Still out of reach, by design rather than by
   oversight**: a path produced by a CALL (`open(find_it(), 'w')`,
   `os.path.join(a, b)`), an f-string, or a chain through a second name. Those need
   dataflow this hook does not do, so it reports no target rather than inventing
   one — and the PostToolUse check below is what covers them. **Since 0.6.0**
   the residual is watched by `guard-bash-writes`, a PostToolUse check that
   diffs `git status` against its own baseline and tells the model in-band. It
   is advisory by nature (PostToolUse cannot undo the write) and needs a git
   repo — no git, a git error or a timeout leaves it silent, and it always exits
   0. **Since 0.27.0** it also reports a shell write into a manifest or phase
   shard held by another live session — previously invisible twice over, since
   `manifestPath` was skipped outright and `.json` is not a source extension.
   `guard-secrets-read` now refuses that write at PreToolUse for the forms it can
   read, so what this report is left holding is the same residual as the rest of
   the class: a manifest write no static reading of the command could find.

   **This paragraph used to say it detects ANY shell write into an unplanned
   source file. It does not, and has not since the predicate was narrowed.** The real predicate is
   narrower than that, and every exemption below is there because the broad
   version was reporting something that was not true. The count that used to
   stand here rotted the first time an exemption was added; the list is the
   thing to read:

   - **ONE working tree — the configured `gitRoot` — and it says so when a
     command ran in another.** `git status` runs there, and every path in the
     session's state file is a path in that tree. It used to pick that tree with
     `CLAUDE_PROJECT_DIR`, which is the right answer to "where does the config
     live" and the wrong one to "which tree did this command touch": the variable
     stays pinned to the primary checkout while an agent works inside a git
     worktree, so a read-only sweep in the worktree was told it had modified
     source files a parallel session was editing in the primary tree — clean
     where the command ran, dirty where the guard looked. The tree is now git's
     own answer for the command's working directory (`rev-parse
     --show-toplevel`), and `--git-common-dir` separates a linked worktree of
     this repository from a stranger's checkout. A command from a tree this
     guard does not watch gets a notice naming both trees, once per tree,
     instead of an attribution — so shell writes made from there are not checked
     against the plan at all. Opening a session **in** the worktree (what
     `/audit:worktree` prints) restores full coverage, because the hooks then
     resolve their project directory to it.
     **The working directory the payload carries is the SESSION's, not the
     shell's**, and that is the limit of the sentence above. A command that walks
     into another tree inside one call — `cd <worktree> && …` — leaves the
     payload naming the tree the session started in, so it matches the watched
     tree and the notice never fires. That shape is the ordinary one for an agent
     reaching a phase worktree, whose shell starts in the session's directory on
     every call. There the `cd` itself is the evidence: the finding is
     still reported, and the authorship claim is withdrawn instead of guessed at.
     The claim survives only where every directory change in the command names a
     literal path landing inside the watched tree; a destination the payload
     cannot resolve withdraws it too. Reading a destination out of the command
     text to *stop* accusing is free if it is wrong — reading one to accuse would
     not be, and this never does that.
   - **A NEW dirty path**, relative to a baseline the session's first Bash pass
     seeds silently — not every unplanned write, only one that appears between
     two of this hook's own looks at the tree.
   - **It absorbs a command it reads as unable to write; it never proves one
     guilty.** The evidence is bound to the operation instead of to the tree: a
     command whose every program is on a read-only list (`_READ_ONLY_CMDS` in
     `hooks/guard-bash-writes.py`), carrying no surviving redirect, no
     substitution and no write flag (`_write_flag`: `-i` and its attached forms,
     `--in-place`, `--output`, `-delete`), is absorbed and no path is
     attributed to it. That only ever *removes* an attribution — an unrecognised
     command is still watched exactly as before. **"Reads as unable to write" is
     not "provably unable to write"**: the reading looks at a program's name and
     its flags, never at what the program does with its other arguments, so it
     mistakes a write made THROUGH a listed program's arguments for a read. Each
     of these is absorbed: `git -C <dir> checkout -- <file>` (the value of a
     global option is taken for the subcommand, so `reset --hard` and `commit`
     behind `-C` pass too), `env rm -rf <dir>` (a listed program that runs its
     argument as a command is not asked what that command is), `awk`'s
     `print > file` and `sed`'s `w` command (a write spelled inside the
     program's own script), and `sort -o <file>`. A write that lands in a
     watched file this way is not reported, then or later: an absorbed command's
     new dirt joins the baseline the next look compares against. **The proof is taken over shell TOKENS, not over
     the command text** — before this was fixed it read the raw string, so a metacharacter
     inside a quoted search pattern was taken for shell syntax and `grep -n
     "cost > 5"` was a redirect. Redirects that name no file are dropped
     (`2>/dev/null`, `2>&1`); any other `>` in the same command survives. A
     command the shell would parse differently than any splitter here can —
     unbalanced quotes, a heredoc — is watched, because a stray notice costs a
     line of text and a miss costs a write nobody was told about. A `find …
     -exec` clause and an `xargs` command are each graded on what they run:
     `-exec cat {} +` and `xargs wc -l` are absorbed, `-exec sed -i …` and
     `xargs rm` are not, and a clause naming no command proves nothing.
   - **With another session writing in the same window it drops the authorship
     claim, not the finding.** A path another session claims is attributed there
     and never mentioned here; for the rest, the report states what is actually
     established — the file was clean at this session's previous look, is dirty
     now, and no `in_progress` task covers it — rather than naming an author.
     The signal is the mtime of sibling session state files; a session merely
     *seeing* a path dirty is deliberately not a claim on it, or two sessions
     could exonerate each other for a file neither wrote.
     **And with another AGENT of the same session writing in it, likewise** —
     which the sentence above could not see, because a subagent's payload carries
     the same `session_id` as the main agent, so every agent of one session
     writes to ONE state file and a peer agent has no sibling file to be found
     in. What the payload does carry is an `agent_id`, on a subagent's
     calls only, so the writers inside a session are stamped in the file they
     share and a peer that acted between this writer's previous look and this one
     withdraws the claim exactly as a peer session does. The window is per
     WRITER: a peer whose last pass predates that look is outside it and takes
     nothing away, and a writer on its first pass has no look to bound the window
     with, so it cannot rule a peer out at all.
   - **The path must be a source file** — not exempt, not the manifest or its
     lock, not written by an edit tool, and not covered by an `in_progress` task.
   - **The plan-coverage class is graded on the same evidence as the plan gate**,
     through `_config.plan_gate_mode`: in a repo with no manifest there is no
     plan, so "no task covers this" is vacuously true of every file and the class
     says nothing. `enforce: true` (or `planGate`) restores it as a decision
     someone made. The journal and lock classes are NOT graded — each binds its
     claim to evidence of its own and means the same thing in a repo with no
     plan. Before this, installing the plugin armed the class in every repo on
     the machine, including ones that never opted in.

   So the honest ceiling here is not coverage but **attribution**, and attribution
   is **per tree**. It sees one tree's diff plus the text of one command, and where
   those two cannot name an author — or cannot even name the tree the command ran
   in — it now says so out loud instead of guessing.
2. **Subagents do not inherit parent hooks** in all versions
   (anthropics/claude-code#43772). Mitigations: the `/audit` orchestrator —
   not its subagents — performs all manifest writes and commits; since 0.6.0
   the plugin ships its own agents with PINNED tool lists (`audit-explorer`
   has no Edit/Write/Bash at all, `audit-reviewer` no edit tools, and since
   0.31.0 `guide` only Read/Grep/Glob) — a hard boundary that does not depend on
   hook inheritance; those agents' prompts still restate the hard rules. A
   task's writer is not one of them: it is a top-level session with no agent
   definition.
3. **Self-modification.** `guard-edits` denies edits to the installed plugin's
   own directory, to `plan-bypass-*` state files (bypass forgery) and to the
   drive's kept answer (answer forgery), with a
   dev-mode exception when the plugin checkout IS the working repo. Claude Code
   settings/hook wiring files outside the plugin remain editable by design
   (upstream: anthropics/claude-code#32376).

   **The audit config is held the same way, by the edit tools' route only.**
   `.claude/**` is in the plan gate's default `exemptGlobs`, so before this rule
   an agent could write `policy.enabled: false`, `planGate: "observe"` or
   `journal.enabled: false` with one Edit and the only trace was a journal row.
   `guard-edits` (rule 7) now takes an edit-tool write (Edit, Write, MultiEdit,
   NotebookEdit, and an MCP call whose payload carries a write basis) whose
   resolved target is the file `_config.load` reads — `<project>/.claude/audit.config.json`,
   or the same file of a linked worktree of the project — and **denies** it to a
   subagent and to a writer or reviewer session the runner started (its
   environment mark, `_config.writer_role`; an unrecognised mark counts as a
   session, since the mark only adds restriction), with a reason naming the owner's routes (`/audit:panel`, whose server
   writes the file from its own process, or a hand edit), and **asks** the human
   about it from the main session, because the owner legitimately has the main
   session change config. It applies in the plugin's own checkout as well: the
   dev-mode exception above is for plugin source, and this file is not source.
   A Read of the config, another file under `.claude/`, and a file merely named
   `audit.config.json` elsewhere are untouched.

   **Residual, stated rather than hidden:** a shell-form write of the config —
   `sed -i`, a redirect, an interpreter — never reaches `guard-edits`, and no
   other hook refuses it; it is recorded by the journal (`journal-writes` reads
   Bash too) and nothing more. The shell reader that could hold it lives in
   `guard-secrets-read`, and extending it is not done. `tests/test_hooks.py`
   carries that row as a known divergence, so the day it closes the row goes red.

   **One route is named rather than left to the shell:** `validate-config.py <config>
   --set KEY=VALUE` writes a single key of an allow-list (`executor.writerBudgetUsd`
   and `executor.writerEffort`; `SETTABLE_KEYS` in that script is the list), VALUE
   parsed as JSON, through `_panel_write.write_config` - the panel's own writer, so
   the whole-config validation, the atomic write and a `config.write` journal row
   (its actor's `via` is `validate-config`, not the panel) are the ones a panel Save
   produces. It refuses a key off the list, a value the validator rejects (a budget
   of 0 or -1, an effort outside the vocabulary), a path that is not
   `<project>/.claude/audit.config.json`, and any call made inside a writer or
   reviewer session - the same environment mark `guard-edits` reads, any non-blank
   value, judged before the key. That refusal is a decision of the script itself:
   a session with a shell can still edit the file by hand, which is the residual
   above, so the route narrows what an honest caller does and does not bound a
   governed agent. The two keys are the ones a cost-conscious owner changes between
   runs, which is why they, and nothing else the policy rests on, are settable.

   **The owner's answers refuse a session the same way.** `drive-phase.py`'s `--answer`
   to a decision its record marks for a human - and any answer other than the one the
   drive would take itself - and `commit-task-work.py --override-verdict` are refused
   when the call carries the writer-session marker or the session subject the runner
   sets, either non-blank (`_journal_io.owner_only_refusal`). The drive reads an
   override of a red gate only from its own recorded answer on the task's start, never
   from a journal row: `audit-journal.py append` writes a row under any action its
   caller names outside the owner-evidence table, so such a row shows that something
   wrote it, not that the owner did. The residual is the one above: a session that
   strips both marks from its environment is refused by nothing here.

   **A kept answer is never owner evidence.** An `--answer` outlives its `next` as a
   file under the drive's state directory (`drive-phase.py`'s `keep_answer`), so a
   `next` that waited on the plan's index lock or on CI does not lose it. Anything that
   can write the state directory can write that file, so nothing stored in it is read as
   who gave the answer: where it meets its decision, a later `next` applies it only when
   it is the answer any session may give - the one the drive would take itself - or when
   an `owner.prompt` row (*Owner evidence has one writer*, below) names that word for
   the stop it answers; any other word is refused by name, and the owner gives it again
   with `next --answer` (`kept_answer_refusal`). A `next` that runs inside a
   runner-started session neither keeps an answer nor carries a kept one. `guard-edits`
   also refuses an edit-tool or MCP write of the file (`_config.is_kept_answer`), as it
   refuses a forged bypass. **Residual:** a shell-form write of the file reaches no
   hook; what it can carry is bounded by the rule above - a session's own answer, or a
   word the owner already typed at that stop. The drive's hand-outs and launch marks
   beside it keep the standing the kept answer had before: a file written there directly
   is read as the drive's own, and none of them carries an owner's answer.

   **Owner evidence has one writer.** A journal row some reader honours as the owner's
   own decision is owner evidence, and `_journal_io.OWNER_EVIDENCE` is the whole list:
   the high-risk confirmation (`risk.confirmed`, written by `record-risk-confirmation.py`,
   read by the drive's `confirmed_in_advance` and by that command's own `--reaffirm`), the
   standing grants' arm and revoke rows
   and the typed stop word (`owner.prompt`), all written by the prompt hook and read by
   `hooks/_config`'s standing and stop readers. Each row maps its action to its one
   writer's `actor.via`. The journal's append, which every plugin writer goes through,
   refuses such an action under any other via or without actor kind `owner`, and from
   inside a runner-started session (the marker or the subject, as above); it refuses
   kind `owner` on an action the table does not hold, and a table writer's via on any
   other action. `audit-journal.py append` and `merge` refuse every table action, every
   table via and the owner kind outright, since neither is the writer of any of them, and
   `record-risk-confirmation.py` itself refuses to run inside a runner-started session. A
   reader honours a row only through `_journal_io.owner_row`, which holds it to the
   table's writer and the owner kind, so a row another plugin writer appended - or one
   written into the file with another via - is not the owner's. `_deps.owner_evidence_drift`
   holds the readers to the table from the code: a function asking `owner_row` is a reader
   a row names, a function comparing a row's action against a table action asks it, no
   other function compares an actor's kind with the owner word, and every row has a reader.
   The ask has to be what decides: `owner_row` sits in a test - an `if` or `while`, a
   comprehension's condition, a filter's lambda, an operand of `and`/`or`/`not` around
   one, a returned value, or a name assigned and then tested - so a call whose answer is
   discarded, or one asked of a literal row, is a finding; and a row's action compared by
   hand with a name bound from owner-evidence actions - a table's key, or the position of
   a table row unpacked at run time that holds one - is a finding anywhere but `owner_row`.

   **Confirmations recorded before owner evidence carried its kind cover nothing.** Those
   rows carry the writer's via with the kind the process derived (`session` in the owner's
   main session), and nothing in them tells them from a row another writer planted under
   that via, so no reader honours them. The drive's high-risk stop says when one exists
   for the task it stops on (`_journal_io.kindless_owner_row`) and names the owner's
   command: `record-risk-confirmation.py <manifest> --reaffirm` lists every such row and,
   run by the owner outside a runner-started session, writes one owner row per task a row
   still covers - open, high-risk, not re-opened or confirmed since - carrying the row's
   words and naming it. A merge refusing an owner-evidence row only the other side holds
   says the same: the owner records the answer again on this branch, through its writer.

   What this does not hold. **The via and the kind are words the writer supplies**, so the
   refusal stops a plugin path other than the writer's, not a process that names the
   writer's via itself: a same-user process outside a runner-started session - the owner's,
   or a session that stripped both marks from its environment - can call the journal
   library, or run `record-risk-confirmation.py` or the prompt hook, and write a row every
   reader honours. **A row written into a journal file by hand** is refused by nothing at
   write time; `guard-edits.py` refuses an Edit-tool write there, and `guard-bash-writes`
   reports a shell write it cannot attribute to a plugin script. **The hash chain proves
   order and integrity, not authorship**: it shows a row was not edited after the next one
   chained to it and, once committed, that the file is the one verified; a row forged with
   the right via, kind and links verifies like the writer's own. **Which rows are owner
   evidence is a judgement**: a future reader that trusts an action off the table by its
   name alone is not something the lint can tell from the trail's bookkeeping readers -
   the append's refusal of kind `owner` off the table means such a row can never claim the
   owner wrote it, and the writer session's write boundary, tracked as its own work, is
   what closes the same-user residual. Two instances of that residual are named here
   because they need no forging at all, and neither is closed:

   - **A `claude -p` child a model starts itself**, rather than through the runner, from a
     session that carries no mark - the main session's own model included - carries neither
     the writer-session marker nor the session subject. Its `UserPromptSubmit` hook reads
     the prompt that model wrote as the owner's typed prompt, so a keyword in it arms a
     standing grant, or records a stop word, as the owner's.
   - **A writer that clears both marker variables** (`_journal_io.WRITER_SESSION_ENV` and
     `_journal_io.SESSION_SUBJECT_ENV`) before running a command is, to every check here,
     outside a runner-started session: the owner-only refusals and the append's read those
     two variables and nothing else, and the prompt hook reads the marker alone
     (`_config.writer_role`) beside a payload's agent id, so clearing the marker is enough
     for a prompt hook it starts.
4. **Test-file exemption.** Test files are exempt from plan-first so red-first
   TDD stays frictionless — the first act of a red-first fix is writing a test
   that fails, and a gate that blocks that blocks the discipline. Logic can
   therefore be smuggled into a test file. Compensations: `remind-tdd`
   visibility and the phase review gate, which reads the whole diff.
   **Widened in 0.26.0** from `**/*.spec.*` / `**/*.test.*` — the JavaScript
   spelling only — to also cover `**/*_test.*`, `**/*_spec.*` and
   `**/test_*.*`. `test_cart.py` (what unittest and pytest discover by default)
   and `cart_test.go` (required by the Go toolchain) were being denied, so on
   those stacks the exemption did the opposite of its purpose. The same
   `_config.py` already listed those patterns under `tddReminder.testGlobs`:
   two lists in one file disagreeing about what a test file is. Note this is a
   **wider** bypass than before by design; a project that wants the narrow set
   can pin `exemptGlobs` in `.claude/audit.config.json`.
5. **Bypass residuals.** The single-use `#no-plan` bypass is consumed on
   PostToolUse; several edits batched in ONE assistant message can ride one
   bypass ("single-use per tool batch"). Arming is substring-based: a prompt
   *discussing* the keyword arms it (you are told when that happens). A
   forgotten armed bypass expires after `_config.BYPASS_TTL_SECONDS`
   (`plugins/audit/hooks/_config.py`); the state GC applies only to legacy slots,
   those written without `armedAtEpoch`, which are honoured with no TTL until it
   sweeps them.
6. **Secret-read guard is name-based.** It blocks by path/token patterns
   (`.env`, `credentials*`, key/cert extensions + your `secretPatterns.extra`).
   A secret in an unconventionally-named file is invisible to it. It
   deliberately over-blocks on the read side (e.g. any `.pem`, including public
   certs; `cp .env.example .env`) — a harmless retry beats an irreversible leak.

   **The name set is one set now, and it was two.** The paths a tool call carries
   and the tokens a shell command carries were matched against separately spelled
   lists, so `credentials.yaml`, `.yml`, `.conf`, `.cfg`, `.cer` and `.der` were
   refused through `Read` and allowed through `cat`. That is a documented door,
   not a residual: the guard looked effective against `xxd`, `od`, `dd` and
   `git cat-file` — spellings nobody types — while the everyday one walked past
   it. The extension vocabulary has one home, and the cases assert the pair
   rather than either door alone.

   **What is still name-based and still missed**, said so it is a decision. Every
   shape found so far falls into one of these classes:

   - **a read that reaches the file without the call naming it in a form the guard
     reads** — a recursive `grep -r` over a directory, the Grep tool over a
     directory with no `glob` that names a secret, a `for` loop over `.env.*` whose
     body reads the loop variable, `xargs cat` handed the names on stdin, an argv
     assembled element by element, a path built by a call (`os.path.join(a, b)`),
     and `find … -exec cat`, where the path is spelled before the verb;
   - **a read verb this list has never heard of**, with the secret path named in
     plain sight after it — `diff` of two env files, `comm`, `cut`, `sort`, `jq`,
     an editor.

   Neither is closed by adding the next spelling; the class behind both is the one
   this document opens with: text inspection is bypassable in principle.
7. **State files are plaintext.** `.claude/state/` and `.claude/logs/` in the
   consuming repo hold session state and the bypass log (no secrets). Add them
   to your `.gitignore`. Files older than 7 days are garbage-collected
   opportunistically on prompt submission (since 0.6.0).

## Outbound network

The plugin reaches the network from one command only, and only when you ask for it: `/audit:version`
(`scripts/status/audit-version.py`) makes two unauthenticated `GET` requests, each with a fixed user
agent, a five-second timeout, and nothing about your project, plan, code or identity in it:

- the GitHub releases API, for the newest release of the repository its own `plugin.json` names -
  `https://api.github.com/repos/<owner>/<repo>/releases/latest`;
- the same repository's published price table on its default branch -
  `https://raw.githubusercontent.com/<owner>/<repo>/HEAD/pricing.json`. A response that reads as a
  price table is written to `audit/published-pricing.json` in your Claude home; anything else leaves
  that file as it was. The cost surfaces read the cached file only when it is dated later than the
  shipped table, and each names the table that priced it, so a tampered or stale file is visible in
  every cost basis. A project's own `usage.pricing` still wins over it.

No hook, gate or background path reaches the network; they read the cached file at most.
`--offline` skips both requests and leaves the cache unchanged, and an unreachable or refused one
is reported as "could not be asked" (or "could not be fetched") rather than retried or guessed
around.

## Reporting a vulnerability

Email **alek.bisevac@gmail.com** (subject: `[quality-gates security]`). Please
do not open public issues for exploitable weaknesses in the guards. You can
expect an acknowledgment within a week. Hardening ideas that are already listed
above as accepted trade-offs are welcome as regular issues/PRs.
