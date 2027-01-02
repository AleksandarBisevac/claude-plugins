# Contributing

## Your first change

One page, so a first PR does not start by reading four documents cover to cover.

**Clone it, then try your working copy in a throwaway repo** (a Claude Code
session):

```bash
git clone https://github.com/AleksandarBisevac/claude-plugins
cd claude-plugins
npm ci                               # vitest, playwright and the other JS gate tools
npx playwright install chromium      # the browser the report and panel gates drive
```

**Then, once per clone, install the manifest's merge driver** — `.gitattributes`
routes `docs/audit/audit-plan.json` and its shards to a driver that merges them by
record, but the driver itself (a shim under `.git/` and one `merge.audit-manifest.driver`
config value) is per clone and is not in the repository, so a clone that skips this
still hits a textual conflict where two branches each touched a different task:

```bash
python3 plugins/audit/scripts/manifest/merge-manifest.py install docs/audit/audit-plan.json
python3 plugins/audit/scripts/manifest/merge-manifest.py status docs/audit/audit-plan.json   # read it back
```

Run it from the checkout you develop in; it commits nothing, because the
`.gitattributes` lines it would write are already committed. `/audit:doctor` reports a
clone that has the attributes but no driver.

```
/plugin marketplace add /abs/path/to/claude-plugins
/plugin install audit@quality-gates
/reload-plugins        # after edits to the plugin
```

`guard-edits` has a dev-mode exception — self-edit protection is off when the
plugin checkout IS the working repo, so you can develop the plugin under its
own hooks.

**What to read depends on what you're touching:**

- **A doc fix** (this file, `README.md`, `QUICKSTART.md`, a comment, a
  docstring) — just the document itself and `CLAUDE.md`'s hard rules on
  claims and numbers in prose.
- **A Python fix** under `plugins/audit/{hooks,scripts}` — the `writing-python`
  skill, and whichever other row of `CLAUDE.md`'s skill table matches the job
  (`no-silent-pass` for a guard or lint, `before-you-claim` for anything
  touching a recorded fault).
- **A UI fix** under `plugins/audit/scripts/ui/` or `_ui_theme.py` — the
  `refactoring-the-assembled-ui` skill first, then `writing-css` or
  `writing-javascript` for the surface you're editing.
- **`PLUGIN-BUILD-GUIDE.md`** is the architecture reference, file by file —
  open it only when you're adding a new `.py` file and need to know where it
  belongs and what its checklist owes; it is not an onboarding read.

**One command while you iterate:**

```bash
tools/verify.sh --fast
```

**One command before a PR:**

```bash
tools/verify.sh
```

This is what CI checks — CI runs slices of this one runner and nothing else, plus
the sweep slices again on Windows to prove the interpreter fallback;
`sh tools/verify.sh --list` prints every slice and its steps, and *Tests* below says
why each holds what it holds. `tools/verify.sh` itself, run plain, needs more than the stdlib the
plugin ships with: Node (`npx vitest`, `npx ajv-cli`, the browser gates), `ruff`
and `vermin` (pip-installed; CI's lint job pins their versions), and the Claude
Code CLI (`claude plugin validate`; CI installs it with `npm install -g`). None
of these ship with the plugin's own stdlib-only hooks and scripts — they're
tooling the gate set reaches for, not a product dependency.

**Re-recording the demo GIF** is the one step here that needs more than that, and
neither `tools/verify.sh` nor CI ever takes it. `docs/screenshots/demo-gate.gif` is a
recording of a real Claude Code session, so making a new one needs
[VHS](https://github.com/charmbracelet/vhs) (with the `ttyd` and `ffmpeg` it drives) and
a `claude` CLI you are logged in to:

```bash
python3 tools/capture-demo-gif.py --record --dry-run   # builds and validates everything, starts no session
python3 tools/capture-demo-gif.py --record             # records tools/demo-gate.tape
```

It builds the demo project at `/tmp/acme-store-demo` and a copy of this checkout's
plugin with an isolated settings file at `/tmp/acme-store-demo-kit`, runs the tape, and
writes the GIF and its record in `docs/screenshots/captured-at.json` only when the
refused edit replays to the refusal on screen and no frame of VHS's text output
carries your user name, any home directory path, your machine name, git identity, an
email address, or the account email and organisation name `claude auth status
--json` reports. **The scan reads text, not pixels:** it reads the text output VHS
writes beside the GIF, frame by frame, and never the GIF itself; a take whose Wait
timed out is refused before the scan, on VHS's exit and the screens its log keeps. A
take for which `claude auth status --json` names no account is refused before it
starts, because without the account's own values the scan could look only for the
email pattern. The session runs with Claude Code's documented recording mode (`IS_DEMO`),
which hides that email and organisation and keeps the model and plan line, so the
header is shown as a user sees it and the scan checks that the mode did its job.

**Which Claude Code config the take writes into.** A session writes into its config:
the answer to the folder-trust question, its transcript, and any plugin a dialog
installs. Nothing the demo loads sets a permission mode, so the footer shows Claude
Code's own starting mode - auto mode from v2.1.283, per the
[permission-modes page](https://code.claude.com/docs/en/permission-modes). Hooks - the
plan gate among them - load only in a folder Claude Code trusts, and the recording
mode skips that question without granting it, so the tape first launches once
without it and answers "Yes, I trust this folder".

- **With `CLAUDE_CODE_OAUTH_TOKEN` set** (the token `claude setup-token` prints, per
  Claude Code's [authentication page](https://code.claude.com/docs/en/authentication)),
  the take gets a config of its own, `CLAUDE_CONFIG_DIR` pointed under
  `/tmp/acme-store-demo-kit`, removed with the kit. Trust, transcripts and plugin
  installs stay in it; that page documents that each config directory has its own
  settings, session history and login, with its own macOS Keychain entry. Whether a
  session authenticated by the token alone writes a Keychain entry is not documented,
  and neither is that entry's name, so after the take the tool does not say nothing
  was left: it names the Keychain entry that may remain for the removed config
  directory and says to look for it in Keychain Access. **No isolated take has been
  observed yet.** It also depends on `claude auth status --json`, asked under the
  token alone, naming the account; that is unverified, and when it names nobody the
  take is refused before it starts.
- **Without it**, the take runs against your own config, because that is where it can
  log in. The tool then prints what the take left there - the trust entry for
  `/tmp/acme-store-demo` (a whole project key) and the file it sits in, the transcript
  directory, the count of `history.jsonl` lines whose project is the demo folder, the
  per-session directories under `file-history/` and `session-env/` that the take's
  sessions wrote to, and any file that appeared in `shell-snapshots/` during the take -
  each with the step that removes it. That list is what the tool knows to look for,
  not everything a session writes, and the report says so.

Either way it reads your installed plugins before and after the take - `claude plugin
list --json`, and the install records in the config's `plugins/installed_plugins.json`,
which also hold a local-scope install into the demo folder that a list run from
another folder does not show - and refuses a take that changed them, naming each
change and the command that undoes it. Under the isolated config it also refuses a
take that left a trust entry, a transcript directory or a history line for the demo
folder in your own config, since that means the isolation leaked. A plugin list or
install record it cannot read, before or after, refuses the take as well.

**The LSP-recommendation dialog.** When a session reads a file in a language with a
language-server plugin in a known marketplace (the demo's `.ts` files do), Claude Code
may open an *LSP plugin recommendation* at the end of a turn: "Would you like to
install this LSP plugin?" with numbered options, the first of them *Yes, install*. It
has the keys while it is open, so a stray Enter, or that option's digit, from the tape
installs that plugin into the **user** scope of whatever config the take runs in -
yours, unless the token above isolated it. The tape presses Escape before every prompt and types no digit
into one for that reason, and the plugin comparison refuses a take where it got
through anyway. The undo is the one the refusal names, for example
`claude plugin uninstall typescript-lsp@claude-plugins-official --scope user`.

A refused recording is kept in a temp directory it names. **What a re-record costs:**
one short Sonnet session - the
prompts `tools/demo-gate.tape` types - billed to whatever account the `claude` CLI is
logged in to, and the model can answer differently each time, so a take may need
repeating. Re-record when `--check` says the gate's refusal moved.

Writing a change a *user* will see? [COMPATIBILITY.md](COMPATIBILITY.md) is the
contract over the manifest and the config file they own, and
[QUICKSTART.md](QUICKSTART.md) is the one page a new user reads — a change that
adds a step to first-run belongs there and nowhere else.

## Reading order beyond this page

1. **This file** — the rulebook. The gates you must run before a PR, the hard rules
   that are enforced by lints rather than by review, and the Decision record at the
   end: settled questions, each with the trigger that would reopen it.
2. **`CLAUDE.md`** — the short version of what you must know *before* an edit. It
   restates no procedure from here on purpose.
3. **`PLUGIN-BUILD-GUIDE.md`** — the architecture, file by file. Reach for it when you
   need to know what a specific module does, not to get oriented.
4. **The skill for the language you are about to write** — the table is in
   `CLAUDE.md`. Each states the house dialect and the anti-patterns that have actually
   bitten here.

## Tests (run before every PR)

**One command runs all of it, and it is the only place the gate set is written down:**

```bash
sh tools/verify.sh                  # every per-run slice: what CI runs on every run
sh tools/verify.sh --list           # every slice, its tier, and the steps it runs
sh tools/verify.sh --only lint,js   # only the named slices
sh tools/verify.sh --fast           # iteration mode: narrower browser sweeps, no stress legs, NOT a gate
sh tools/verify.sh --release        # the per-run slices, plus what a version bump owes
sh tools/verify.sh --per-run-here   # every per-run slice THIS OS can run, none of them skipped
sh tools/verify.sh --ci-only        # the slices only CI runs, per OS class, each with its reason
```

`tools/verify.sh` groups every gate into named **slices**, and `--list` prints them -
read off the same `run` calls a run makes, so the list cannot describe a run that does
not happen. CI runs slices of this file and no other gate: every job in
`.github/workflows/ci.yml` that runs a gate is setup plus one `tools/verify.sh --only
<slices>` call, so the workflow says where a slice runs (which runner, which shard,
which tier) and the runner says what it runs. The one job that runs no slice,
`verified`, asks whether the commit already passed (below). The commands are therefore
not listed again here; this
section says why each slice holds what it holds, and `--list` says what that is today.

It exists because typing the gates by hand cost two red CI runs in one day: once by
skipping the `ajv` step, and once by bumping the version AFTER the sweep was green - a
bump stales the README's runnable `curl` pins and the rendered artifacts, both of which
are checked by name. `--release` is the guard for exactly that, and every step runs even
after an earlier one fails, so the summary is the whole truth rather than the first thing
that broke.

**`--per-run-here` is what a gate run on this machine owes before a close.** It selects every
per-run slice except the ones `tools/verify.sh`'s `CI_ONLY` table declares for the OS it runs
on - one table, `slice|os|reason`, which `--ci-only` prints - so the selection is derived from the
slice list and that table and is never written out beside them. It differs from a plain run in two
ways: a slice it owes and the machine cannot run is a red step rather than a skipped one (the floor
interpreter's absence fails naming `FLOOR_PYTHON` and the interpreter to install, where a plain
run skips it), and it names at the top of the run each slice it left to CI with the row's reason, so
a green result is never read as the whole of CI's set. It does not combine with `--only`, `--fast`,
`--release`, `--affected` or `--shard`: a selector that narrowed again would report as covered what it
dropped. `VERIFY_OS=posix|windows` names the OS class `--per-run-here` selects for, alone or with
`--list`; `--list` and `--ci-only` print the same under either, and a plain run, `--list`
and `--per-run-here` refuse a value naming neither with exit 2 (`--ci-only` exits before the
value is read). `tools/gate-parity.py` (`selector_drift()`) asks the runner for both
and fails the build when a per-run slice is on one OS class neither reached nor declared CI-only,
when a row carries no reason, and when a row names a slice the selector also reaches. The
wall time on a given machine is `time sh tools/verify.sh --per-run-here`; it is not written here,
because it moves with the machine and the tree.

`--fast` narrows the width ladder, skips the two systematic accessibility sweeps and
skips the legacy-code-page and spaced sweeps. It prints what it skipped and refuses to say
the preconditions hold, and it is never what CI runs.

**The tiers.** The per-run slices are what every CI run and every plain `verify.sh` run.
The release tier adds the slices `sh tools/verify.sh --list` marks `(release)`:
`release`, the preflight a version bump owes (`--release` here); `selftests-cp1252-whole`,
the whole code-page sweep where a per-run run sweeps only its selection; and `resample`,
which CI runs on a Windows runner when it is dispatched with
`-f tier=release` (`tools/release.py` does that) and which draws the suites with a Windows
intermittent record again and again, at the counts verify.sh's `RESAMPLE` table gives
them. A red draw on a green SHA is a finding to file with `/audit:bug`; nothing files it
for you yet. A dispatch with no input - the drive's CI cadence, `tools/release.py ci
<ref>` - runs the per-run tier, which is the workflow's default.

**A verified SHA is not run again.** A push to `main` asks `tools/ci-verified.py` first
whether a run of `ci.yml` already passed that exact commit - every job `success`, a
skipped one counting as not passed - and when one did, every other job's gate is
skipped and the `verified` job names that run. Another commit's run, another workflow's
run, the asking run itself, a job list it could not read and a question it could not
ask each refuse, and a refusal runs everything.

**The browser jobs still run on that push, without their slice.** They restore Chromium
and its system packages from GitHub's cache, and a run can read only what its own branch
or the default branch saved. So on a verified push to `main` they skip the slice step
and seed: their install (`.github/actions/browser-install`, the one copy both call)
installs nothing when an entry exists for both keys, and otherwise installs and saves
what a `ci/` branch's first run is meant to restore. Without that, `main` would save no
entry and every `ci/` branch's first run would miss. Both branches of a seed have run on a
runner, on a branch with `seed` forced on by a probe (runs 44426388905, a miss that saved,
and 44428930205, a hit that installed and saved nothing); a seed on `main` from a real
verified push, and a `ci/` branch restoring what one saved, have not yet been seen in a
run. A failed seed is meant to leave the verified push green: on that path the install step
carries `continue-on-error` and the step after it writes a warning when it failed, while on
every other run a failed install is red as before. That has been seen once, on a probe
branch whose `verified` job answered with a made-up run and whose install was made to exit 1
after both lookups missed (run 44550679481, `gh run view 44550679481 --json jobs`): the
warning was written, the slice step was skipped and the job concluded success - with a
`failure` annotation beside the warning, and the failed install step reported by the jobs
API as `success`, so the failure is in that step's log alone. A failure on a real push to
`main`, or in one particular install command, has not been seen (the comment above
`browser-panel` in `ci.yml`).

**The install's shell is run here, not only on a runner.** `tools/check-browser-install.py`,
in the `lint` slice, executes the action's own `run:` blocks against stubs of sudo, apt and
the set's ownership - a hit that falls back to the archive is red there, where a runner
shows it green with one warning - and its docstring says what runner behaviour the stubs
cannot see. It runs on a developer's machine, so it reads each script before starting it
and refuses one whose command words are not all bare names of a stub, an allowed tool, a
function the script defines or a builtin it lists - each word judged by the value bash
hands on after quote removal, not by how it is written - and it narrows the shell itself
before the script's first line; its docstring says what each half holds, which escapes
reading alone holds, and what stays outside.

**`tools/gate-parity.py` holds the workflow to the list** - in the `lint` slice, with its
own cases in the sweep: every slice a job names is one `--list` prints, every per-run
slice is run by some job outside the release tier, a step or job running a slice never
carries a `continue-on-error` that is not `false` (`_may_fail()`), and a sharded slice's
matrix runs every part 1..N on every runner (`shard_matrix_drift()`). It compares no description of the gate
set against the runner: the documents point at `verify.sh --list` rather than listing
commands, so there is no such description left to read. It also holds the rules that read a runner or a file for a living: every check the
`--affected` selector names is one the runner can dispatch (`affected_dispatch()`),
`SECURITY.md`'s fail-mode table against the hooks `hooks.json` registers
(`failmode_table_drift()`), that every CI job carries a time bound backed by a measured
`longest` line, and that every reason-carrying exemption table names who audits it
(`exemption_audit_drift()`). Its docstring is the list of what it holds.

To run one suite, or a few, without a whole slice:

```bash
python3 tools/sweep-selftests.py tests/test__refs.py tools/where.py
python3 tools/sweep-selftests.py --jobs 1      # the old serial shape, for a bisect
```

A sweep that picks its own width shares it with every other sweep on the machine: off CI,
each block or file it runs holds one of a machine-wide pool of slot files, locked with
`flock` and released by the kernel when the holder dies, so two drives' gates started
together split the cores instead of each taking all of them. The line above its budget line
says which directory it shares through - or why it could not share, which is the case on Windows - and
a sweep left waiting says once how many slots it holds and how many the others hold. `--jobs
N` and `CI=true` opt out and keep their meaning. The `one budget for the machine` comment
above `slots_dir()` in `tools/sweep-selftests.py` is the statement of it.

### The sweep slices

Every selftest suite - stdlib only, no deps. Swept, never enumerated: a list drifted three
ways once and CI silently stopped running one suite entirely.

ONE RUNNER, and CI runs the same one. This was a `find` loop written out here, a second
copy of it in ci.yml that checked MORE (the `N/M cases passed` contract) and a third in
verify.sh that checked LESS (the exit code alone) — so a file that exited 0 having asserted
nothing was green locally and red in CI. The runner holds the union of all three rules and
walks tests/, tools/ AND .claude/hooks/ recursively through `_output.py_files`, so a file
added one directory down is swept without anyone editing a glob.

IT DOES NOT RUN THE SHIPPED PLUGIN, and says what it asks of it instead. A shipped module
answers no `--selftest`, so there is nothing to run under `hooks/` or `scripts/`; the
runner's coverage verdict asks `_output_lints.selftest_coverage()` whether every one of them
has a `tests/test_<name>.py` or a named exemption, and the same goes for the development
modules whose cases live in `tests/` (`tools/lints/`, `tools/demo/` and the top-level tools
`_output_lints.DEV_FILES` names), which it leaves out of the walk.

AND EVERY CHILD RUNS IN EMPTY DIRECTORIES IT IS EXPECTED TO LEAVE EMPTY. A suite runs with
its cwd AND `TMPDIR` pointed at one scratch directory, its HOME at a second,
`PYTHONPYCACHEPREFIX` at a third, and `GIT_CONFIG_GLOBAL` at a git config file in a fourth
(below). The first two of those are the WATCHED pair and each holds one file the suite did
not put there; the cache prefix is redirected rather than watched, because an interpreter
that writes its shadow cache under the HOME it was handed would otherwise convict a child
for starting a grandchild.

THE CHECKOUT'S OWN `.claude/` IS A THIRD WATCHED DIRECTORY, watched by looking rather than
by handing the child anything: neither of the pair is one that a suite finding its project
by its own location ever touches, and one such suite wrote a restore point and an ignore
line into the real checkout with both of them spotless. The runner reads that directory
before the pool starts and after it drains. A write is pinned on a suite only when exactly
one suite's run holds the moment its file was stamped; otherwise it is reported against a
row of its own, naming every candidate, and `--jobs 1` (which leaves a gap between suites
longer than the stamp's allowed lag) is the re-run that names the writer. A REMOVAL has no
time of its own to read, so it is reported on that row with no suite named, and a directory
made with something in it is reported through what is in it. `state/` is watched too: only
the names the live session's hooks and the drive give a slot there are left out, each row
of `CLAUDE_LIVE_WRITES` carrying its writer and the observation behind it, so a name a
session starts to write that no row knows reddens the sweep until a row is added. What the
drive writes beside a gate it launched is not left out: a row of `CLAUDE_DRIVE_WRITES`
excuses an added or rewritten file only when its name carries a subject that drive named
for the run (`AUDIT_GATE_DRIVE_WRITES`), and a removal never. Its
other runtime directories are still not watched, and each row of `CLAUDE_UNWATCHED` says
why. A suite that exited non-zero AND wrote there is told for both in one line. The
prevention half: the runner refuses to start when its temp directory has a `.git` above
it, because every scratch directory a child is handed is made there.

THE FILE IS RED IF ANYTHING WAS ADDED TO EITHER WATCHED DIRECTORY - or, the destructive
half a strays-only check would call spotless, if the planted file was DELETED or REWRITTEN.
Those are three different bugs with three different repairs, so they are worded apart
rather than collapsed into "dirty", and every finding names which of the two channels it
came from. Suites here leaked git fixtures into whatever directory `TMPDIR` named for a
long time and no gate could see it, because `TMPDIR` is normally the system temp and a
stray fixture there is somebody else's problem; the home channel is what caught a suite
shelling out to the real `az`, which writes into the operator's home directory on any
machine that has it - CI's ubuntu runner among them. HOME is pinned under every name a
home lookup reads, not just `HOME`: the `XDG_*` roots are set independently on linux,
`USERPROFILE` answers on windows, and git for windows joins `HOMEDRIVE` with `HOMEPATH` by
hand.

WHAT IS NOT A DIRECTORY IS FILTERED, NOT PASSED THROUGH. The Claude session's variables -
every `CLAUDE_` name, plus `CLAUDECODE`, `AUDIT_LOCK_TOKENS`, the writer-session marker
the runner sets for a session it starts (`_config.WRITER_SESSION_ENV`, which the sweep
reads rather than spelling it again), the session subject set beside it,
`AUDIT_SESSION_SUBJECT` (`_config.SESSION_SUBJECT_ENV`), and the drive's origin mark,
`AUDIT_DRIVE_ORIGIN` (`_journal_io.DRIVE_ORIGIN_ENV`) - are dropped, and so is
any identity the caller exports (`GIT_AUTHOR_*`, `GIT_COMMITTER_*`, `EMAIL`); git runs with
`GIT_CONFIG_NOSYSTEM` set and `user.useConfigOnly` refusing a guessed identity. No branch
and no identity are supplied in their place: a suite leaning on the host's git must fail
here the way it fails on a bare runner, which is what a local sweep that stayed green over
CI's ubuntu reds was not doing. The same `GIT_CONFIG_COUNT` set turns `maintenance.auto`
and `gc.auto` off for every git a suite starts, through a fixture prefix or bare, but one:
git's local transport drops that protocol (and any `-c`) before it starts receive-pack, so
a push to a local path ends in a detached housekeeping run on the receiving side. So each
child's `GIT_CONFIG_GLOBAL` names a runner-owned file, in a directory of its own outside
both watched ones, carrying `receive.autogc` off - that key alone, so a suite that takes
the pairs out to measure its own fixture prefix still sees a spawn - which does reach
receive-pack - and no git a suite starts leaves a detached housekeeping run working in a
fixture it is about to read or delete, unless the suite points `GIT_CONFIG_GLOBAL`
elsewhere for its own git. The file is checked back afterwards like a planted one, because
a suite's `git config --global` now writes there. The caller's own pairs in that protocol
are dropped first, so the runner's set is the whole of it.

AND NO CHILD REACHES THE OPERATOR'S CLI THROUGH PATH. A redirected HOME does not stop a
suite starting the real `claude`: PATH still names it, and a test helper that ran a printed
session command with no stub installed started a real, billed session. So every child's
PATH opens with a directory of the runner's own, one per child, holding a refusing script
under `claude`, `gh` and `az` - a POSIX sh script, or a `.cmd` on windows, where
`shutil.which` finds it through PATHEXT. The script records the call beside itself, says on
stderr that the sweep refused it, and exits non-zero; the RECORD is what reddens the suite,
by name and in words of its own ("ran a CLI the sweep shadows"), so a suite that swallowed
the refusal and printed its contract is still caught. A suite that needs one of these puts
a stub of its own ahead of the shadow on PATH, and that stub wins the lookup; the shadow
records a call, never a lookup. `shadow_env()` in the runner carries the reasoning for the
`gh` and `az` rows and the windows lookup the `.cmd` form does not cover.

AND THIS PASSAGE IS NOT CHECKED AGAINST THE RUNNER. A lint once read the runner's own
constants and failed when a family it pins was named by none of the documents that describe
the isolation (this passage, CLAUDE.md's Tests section, and the docstring beside
`_harness.fixture_root()`); it was retired with the other lints whose measured catch was
nothing. So a family added to the runner owes its mention in each of those places to
whoever adds it, and the surface has grown more than once and left each document behind by
a different amount - print the runner's constants rather than trusting this passage.

CI RUNS EACH SWEEP SLICE AS SHARDS, not as one job: every slice is a matrix cell per part,
`--shard I/N`, on every core of the runner (the sweep reads `CI=true`). What the parts
deal is units, not files: an ordinary file whole, and a staged suite block by block, each
part replaying the suite over the blocks it was dealt and naming the rest as run
elsewhere. The parts are balanced by the per-file and per-block costs in
`.github/sweep-costs.json`, which `--record-costs .github/sweep-costs.json` rewrites from a
real run. THE TABLE DECIDES TWO THINGS: the split, and each unit's timeout (below). A
stale table can therefore cost balance, and it can cost a timeout too tight for a file or
a block that has grown past several times its entry. It cannot cost coverage, because the
union of the parts is the whole tree, block by block (the runner's own sh0 and sd2 cases),
and `gate-parity.py`'s `shard_matrix_drift()` fails a matrix that skips a part. And
staleness by OMISSION tightens nothing: an entry naming a file no longer swept is printed
as a `note:` and ignored by the split; a swept file with no entry is estimated at the live
files' median for the split, and a block with no entry of its own at its suite's figure
over its blocks; and for the timeout an untimed staged suite - each of its blocks, or the
whole suite where it runs whole - gets the largest any entry - that ghost included - would
get, an untimed ordinary file the floor (cases tt0, tt1, bt2). The `shards` comment above
`parse_shard()` in `tools/sweep-selftests.py` is the statement of the split. Here a slice
runs whole, which is the same leg.

THE WORKERS ARE ONE BUDGET OF SLOTS, here and in CI, and what it schedules is a block,
not a suite. A staged suite (its `__main__` is `_harness.staged_main`) has each block of
its `STAGES` table run by the sweep as a job of its own on one slot, then one replay that
prints the suite's whole run, so the sweep's workers and the suite's blocks never add up
past the machine. Every case of a staged suite sits in a block: a full run fails, naming
the function, a `check(...)` that no `STAGES` row reaches through the functions a block
calls (`_harness.unplaced_cases`, over `_staged_cases.stage_reach`), because a red-first
proof runs only the blocks holding the cases it proves and cannot place that one. The model - the order jobs are submitted in, the timeout a block is
given, and what happens to a suite whose table the sweep cannot read - is stated once, in
the `blocks, not suites` comment above `work_items()` in `tools/sweep-selftests.py`. Each
job's timeout is the floor (`--timeout`) or a multiple of its recorded slot-seconds,
whichever is longer - a hang detector handed down as `SWEEP_FILE_TIMEOUT`: a file's from
its own figure, a block's from its own figure at the one slot it holds, or from its
suite's figure over its blocks where the table has none for that block (cases bt1-bt3);
only a suite run whole, the fallback for a table the sweep cannot read, is calibrated at
the slots it was admitted with. On a
CI runner every timeout is also cut to what is left of the
sweep's deadline (`SWEEP_DEADLINE`), so a hung file is named before the job's own
`timeout-minutes` cancels the job with no file named; case tt5 reads that bound out of
`ci.yml` and fails when the deadline and the setup allowance stop fitting under it. The run
prints a `budget:` line, written before the first job starts, saying which staged suites
will run whole and the most slots each may hold (`stage_grant(jobs)`; each takes what is
free when its turn comes, at least one, is told the number in `SWEEP_STAGE_GRANT`, and has
its timeout calibrated to it), which run block by block, and the longest timeout the table
gives, and every per-file line carries its seconds: a saved CI log re-records the table
with `--costs-from-log LOG --platform NAME --record-costs PATH`. Record from WINDOWS logs,
the platform that binds; a log carrying a file twice (two legs, two runs) keeps its longer
timing.

**`runner`** is the runner's OWN cases, read directly rather than through itself: a
`grade()` that always answered "ok" would report its own suite as passing while hiding it.

**`selftests-stress`** is the sweep AGAIN, on a stream that cannot spell every character
and with TMPDIR under a spaced, linked path, in one execution and graded by the plain
rules. A pipe on Windows is the machine's legacy code page, and a suite printing a
character that page lacks dies there while every other OS stays green; the forced codec
reproduces that anywhere. The codec half has two halves of its own: the child's stdio
codec (PYTHONIOENCODING), and, on POSIX, a locale whose preferred encoding is not UTF-8
(LC_ALL=C, LANG=C, PYTHONUTF8=0), which is what `open()` and text-mode `subprocess` use
when no encoding is named - a read or capture that omits one fails here as it does on a
Windows runner. The runner asks a child under the pins for its
`locale.getpreferredencoding(False)` and `sys.getfilesystemencoding()` once: a preferred
encoding still UTF-8 refuses the pass as could-not-run (exit 2); a filesystem encoding that
is not UTF-8 too - linux's C locale - would make file NAMES ASCII, which no runner has, so
there the locale is not pinned and the stdio half runs alone. The pass prints which half
ran and why. The spaced half exists because every suite had run only under a space-free
temp root, so a fixture that builds a shell command from an unquoted path was a different
command on a machine whose temp directory or virtualenv sits under one. It is posix-only
(the runner refuses where symlinks are not granted); a suite it cannot run is listed in
`SPACED_EXEMPT` with the reason, and the run prints each one. **`selftests-cp1252`** is the
codec leg alone, for the Windows cells, where `--spaced` is refused and the pipe is already
a legacy code page. Per run it sweeps only the suites the pass is about
(`--encoding-subjects`): a suite whose own text, or its subject module's, names a variable
the pass sets or the code page itself. The words are read off `locale_pins`, not listed,
so a new suite is classified by the same reading, and the run prints how many it kept and
the words that decided it. The release tier's **`selftests-cp1252-whole`** sweeps the whole
tree in the same cells, and `gate-parity.py`'s `encoding_leg_drift()` fails the build when
a per-run cell sweeps the whole tree or no release-tier cell does.

**`selftests-floor`** is the sweep on the OLDEST interpreter the plugin publishes support for:
`FLOOR_PYTHON`, `python3.8` unless the environment names another (`FLOOR_PYTHON=/usr/bin/python3
sh tools/verify.sh --only selftests-floor` on a machine whose oldest interpreter is newer).
Every other slice runs whatever `python3` is, which CI sets to 3.12, and `vermin -t=3.8-`
reads syntax and the stdlib surface, not behaviour: argparse before 3.12 refused an optional
positional after an option, which parsed everywhere vermin looked and broke every `submit`
on 3.8 through 3.11. The slice's first step prints the interpreter it ran, so a log says
what was exercised. Where `CI=true` a machine without the interpreter gets a red step saying
so, never a skipped one. Anywhere else the slice is skipped when the interpreter does not run,
on a row that names `FLOOR_PYTHON` and says why, repeated in the summary, and the closing line
says the run was not every gate CI runs - a plain local `verify.sh` can be green on a machine
whose oldest interpreter is newer than the floor, and never reads as having run the floor.
`--per-run-here` does not skip it: there the absence is the red step CI gives.
`--fast` leaves it out too. CI runs it on Linux only, in
the `selftests` matrix's `floor` leg, on the 3.8 that `actions/python-versions` offers for
`ubuntu-24.04` (its `versions-manifest.json` was read for that on 2026-11-30, so 3.8 is
the floor CI exercises, not 3.9), with the linux part count of the plain leg. The README's
requirement sentence says exactly that - 3.12 everywhere, 3.8 on Linux - and
`gate-parity.py`'s `floor_leg_drift()` fails the build when the cell's version is not the
one `vermin -t=` pins, when the job's setup does not read it, or when no per-run cell runs
the slice. The leg has no exclusion list: a suite that cannot run on the floor is red there, by name,
and keeping it out of the leg would be an entry made here with its reason, not a skip.

The mutation probe (`tools/prove-gates.py`) never writes the checkout: every row mutates
and restores a worker tree of its own — a detached `git worktree` at HEAD carrying the
checkout's uncommitted edits and the untracked files git does not ignore (an untracked nested
repository is named on stderr and left out), under a scratch directory outside every
checkout — so a sweep running beside it reads no half-mutated file, and it holds no marker.
It removes only its own pool's worktree registrations, never with a global prune, and reaps a
killed run's pool only when that run's pid is known to be gone.
The sweep still refuses to start while a marker under the git dir names a live pid, and
`python3 tools/orchestrator-state.py` still reports one, but no tool writes it any more —
`git grep -n '_suite.hold(' -- '*.py'` finds only the fixtures of the suites that test those readers —
so a live one now means an older copy of the probe is running.

### The other per-run slices

**`e2e`** drives the hooks through `py-launch.sh`, because the selftests call `decide()`
directly and cannot prove the wiring: the launcher's interpreter fallback and its loud
failure with no interpreter, the plan gate's tiers (`tools/check-plan-gate-e2e.py`, whose
scenarios also run in the sweep), the capability policy, the TDD nudge on its
non-blocking channel, and the half of the pipeline that WRITES to a repository, driven
against a real one (`tools/check-git-pipeline.py`). Nothing else creates a git repository:
the commit trail, the branch resolution, `guard-history-rewrite`'s ancestry question, the
journal's git anchor and the ledger's author each read git and each FAIL OPEN when git
cannot be asked, so on a fixture with no `.git` a check that could not run printed what a
check that found nothing prints. That script also drives the hooks the launcher steps leave
out - journal-writes, meter-usage, guard-history-rewrite, guard-bash-writes and
detect-plan-skip - and every hook `hooks.json` registers is driven through the launcher by
one step or another. What it does NOT cover is stated in its own output: the Claude-driven
half - explorer, executor, reviewer - is not gateable. CI runs this slice on both runners.

**`lint`** is the repository-wide checks. Gate parity (above). The hook import budget: a
hook runs on every matching tool call, so its module-level imports are paid over and over;
`tools/bench-hooks.py --gate` diffs `sys.modules` after loading each hook against a
measured floor and fails by name on a newcomer, measuring every interpreter it can find and
naming the supported versions it could not - the wall clock is NOT gated, because it swings
between repeats by more than a deferred import is worth, and the tool with no flag prints
that measurement. The pipeline context ceilings: what each pipeline entry makes the main
loop read before any work, against the pipeline-cost design's ceilings. `ruff` selects the
rules in pyproject.toml (syntax errors, pyflakes, invalid escapes, and E225 — whitespace
around an operator, the one preview rule, enabled by name so no other preview rule turns
on); the AST lint in `_output.house_style_violations()` is what enforces the bans vermin
cannot see — annotations, walrus, `typing`, `dataclasses`, `from __future__`. `vermin
-t=3.8-` holds the 3.8 floor over scripts, hooks and tests. Then the committed files, asked
two questions: does any of them carry the identity of the machine that made it
(`tools/check-committed-pii.py`, which never prints what it matched - a CI log on a public
repo is public - and whose `BASELINE` holds what is already committed, with a reason that is
itself checked), and does every committed evidence row record a verdict the runner can
produce, and does every commit a committed manifest names resolve
(`tools/check-example-ledgers.py`, which REFUSES rather than passing when it compared
nothing, and refuses on a clone too truncated to answer - the step that called the shipped
example healthy was once green BECAUSE the clone was shallow, so CI's checkout for this
slice takes the whole history).

**`js`** is the JavaScript as behaviour: vitest, cross-checked against `_fmt.py` in the same
run, and `node --check` on every ui part, because a syntax error kills the whole inline
script while every substring pin stays green. They ran only in CI for a long time, so a
change under scripts/ui/ could reach a push with none of the suites covering it having run.

**`manifests`** is the plans and the committed artifacts: the structural validator and the
JSON Schema over the starter, this repo's own plan and the example; the sharded layout; the
doctor over this repo and the example (and its `--json` form); the CI status gate and a
report render; and the committed artifacts.

THE STATUS GATE IS SCOPED ON A PHASE'S OWN `ci/` BRANCH. In a CI job (`CI=true`) whose branch
is `ci/<phase>` - the prefix and the phase id are read case-insensitively, since branches are
lowercase and phase ids are not - a blocked task of THAT phase is the drive's business while it
decides the task, and CI going red on it failed runs on plan state alone. There the step asks
`audit-status.py` for the default gate without `blocked-tasks`, and `blocked_outside_phase` in
`tools/verify.sh` fails on a blocked task of every other phase, naming it, because no
`audit-status.py` flag scopes that condition to one phase. `main`, a pull request from any other
branch, a release-tier run (the `lint` job hands `verify.sh` the dispatch tier as `AUDIT_CI_TIER`)
and a run outside CI keep the whole default gate. The condition list the
step names is held to `_status_facts.DEFAULT_GATE` by a case in `tools/gate-parity.py`'s own
suite, which also runs the shipped functions against both branches and against a copy with the
condition dropped everywhere.

A hand close - a task closed outside the drive, in a commit the plan then names - runs
`python3 tools/check-example-ledgers.py` before that commit: a manifest naming a commit that does
not resolve turns CI red on bookkeeping alone. The `lint` slice already runs it, `--fast`
included, but a hand close runs no slice, and nothing makes it run this one - the person
closing is the only thing that does.

THE RENDERED ARTIFACTS HAVE TWO ARMS, AND THEY ANSWER DIFFERENT QUESTIONS. The fresh render
is compared with the file ON DISK, which is right for the iteration loop; the second arm
compares the disk with what HEAD tracks, because nothing asked that and it is where this
repository has actually been bitten. Re-render, forget to stage, and the first arm is
satisfied while a `git archive` of the commit still carries the old bytes — four published
documents at once, and the live demo went a month stale by the same route. AND THEY RUN AT
DIFFERENT MOMENTS. Before a commit, the second arm is red for as long as a re-rendered page
is uncommitted, so the correct change is red until it lands. The pre-commit set therefore
asks the fresh render alone: the selftest sweep (`--selftest` asks no other arm) and this
slice (`--before-commit`), which is also what CI runs - there the checkout IS the commit,
so the second arm could not fire anyway. After a commit, the second arm is what finds a
page committed without its re-render: the `release` slice runs `--against-commit`, and the
tool run by hand with no flag asks both. Before a PR your work is committed, so run it so:

```bash
python3 tools/check-rendered-artifacts.py
```

The tool's selftest pins its calls in verify.sh by exact line - the plain run's
`--before-commit`, the release slice's `--against-commit` - and pins that ci.yml carries
none, so a flag moved, dropped, or put on a continuation line fails a case.

...and the half that tool deliberately does NOT make. docs/index.html is a byte copy of the
committed example report, so covering it with a row in that tool's table would render one
published page from two inputs; it is covered by a COMPOSITION instead — fresh source (that
tool) plus proven copy (a `cmp` in this slice). Neither half can go quiet on its own:
`copy_check_missing()` in that same tool reads the runner carrying that `cmp` and goes red
when it stops carrying it.

The example's usage ledger is DERIVED from its manifest, so a phase added to the example
desynchronises the two silently; this slice regenerates it and diffs. It ran only in CI at
first, and it cost a red run on a release candidate that had already been built, tagged and
pushed. The scale demo's fixture is rebuilt and validated, and the page is judged over its
markup with every `<script>` block stripped. The demo GIF is a recorded session, so this
starts none: it replays the edit the recording refused against require-plan and fails
naming the GIF when the refusal moved from the recorded text, or the committed bytes from
the recorded sha256.

**`plugin`** is the plugin and marketplace structure (`claude plugin validate`).

**`report`** and **`panel`** are the browser gates. NOTHING ELSE can prove the report paints
and stays interactive, or that the panel's controls do what their labels say: a selftest
asserts what the CSS SAYS. The panel slice is the long one, and serial on purpose. The
report slice drives the committed reports - docs/index.html is not among them, since the
manifests slice proves it a byte copy of one - and the rendered-plan legs no commit holds:
a window of this repo's own live plan, a plan whose phases all share one status, an
all-parked plan with and without `--no-proposals`, and a report older than the checks. The
window keeps every key path its phases and tasks use - a key nested inside another one
included - every phase and task status, and every evidence status and flag, and drops the
finished phases that add none of them and that no kept phase points into, so the leg stops
costing more with each phase merged.
`tools/plan-window.py` writes it and says which phases it keeps,
`tests/test_plan_window.py` holds that selection to a fixture plan, and the leg prints how
many it kept of how many.

The report gate carries TWO arms over the phone layout and they fail apart. The absolute
one bounds what pins over the table once a reader scrolls into it, with More filters shut
and open — to the layers that state allows, and to a ceiling share of the screen; the
relative one compares this document's filter chrome against the figure recorded for it in
`tools/ui-checks/report-layout-baseline.json`, so a fixture that moves a long way is
reported even where the absolute bar is not crossed — one shipped example once grew to
nearly four times its height under a bar it never reached, and only its neighbour failing
gave it away. A move you meant is blessed by re-running that gate on the one document with
`--record` and committing the line that changed; the failure prints the command. Recording
refuses on a report with any other failure, and `ui-checks/layout-baseline.mjs` is where
the tolerance and its defence live.

### A task gate that runs what the change can break

A task's measured run adds the suites its change can break (`_affected_tests`), and it can name
them only through what the plan records in `meta.phaseGate.derived`: a listing of the suites
related to a set of paths, a listing of every suite, and the spelling that runs a named list.
Without them every task gate here widened to the whole phase gate.
`audit-task.py record-listing` is the field's one writer — a hand edit of the plan is refused —
and it runs the version command and stores its answer, so a machine that answers differently
widens to the phase gate rather than trusting a listing verified somewhere else. This repository records exactly
these, and `tests/test_derive_phase_gate.py` reads them off this list:

- `--listing-all 'python3 tools/affected.py --list-all'`
- `--listing-related 'python3 tools/affected.py --list-related {paths}'`
- `--spelling 'python3 tools/sweep-selftests.py {paths}'`
- `--verified-on 'python3 --version'`

`tools/sweep-selftests.py` takes the named list as repo-relative paths after its flags, grades
each file by the rules a whole sweep applies, and refuses a path it does not sweep, naming it — so
a listing that drifts from the sweep fails by name instead of quietly running something else.

**The suites and tools that walk the whole tree run once per phase and in CI, never in a task's
gate.** A change to any `.py` can turn them red, so `tools/affected.py`'s narrowed run
(what `verify.sh --affected` and the miss measurement below read) selects every one of them for
any `.py` change. Its `--list-related` - the listing a task's gate reads - does not: there a
scanner joins only when it imports or runs a changed file, like any other suite. The rest run in
the unscoped sweep, `python3 tools/sweep-selftests.py`: this plan's `selftests` key, in the gate
of every phase still to sign off, and the `selftests` slice of `verify.sh`'s per-run tier, which
CI runs on a push to `main`, on a pull request and on a dispatched run. So a scanner a task turns
red surfaces at sign-off, not in the task. Print the set with
`python3 tools/affected.py --list-scanners`, and why the listing names each file it names with
`python3 tools/affected.py --why-related <path>...`: one line per listed file, then the chain of
imports and runs, or the one rule, that reaches it from a changed path. A listed file no chain
reaches exits 1 with a `NO CHAIN` line rather than a line short. The split is held by cases rather than by this
paragraph: `tools/affected.py --selftest` checks the listing leaves them out while the narrowed
run, the full listing and the per-run tier keep them, and `tests/test__affected_tests.py` checks
the same listing read through the task gate's selection and that every phase still to sign off
runs the unscoped sweep.

**How often that selection leaves out a suite that goes red is a measurement, and it has a
tool.** `python3 tools/measure-affected-miss.py` takes the recent task commits, plants an
import-time `raise` and then a house-style violation in the Python each one changed, in a
scratch worktree of that commit, runs the sweep, and counts the red suites `tools/affected.py`
did not select - each named, each checked a second time and against the unmutated commit before
it counts. Its CI half does the same for the suites a failed run's log names, and prints
`could-not-ask` when `gh` cannot be asked, which is not a zero. A mutation that changes no
suite's verdict is printed as `inert` - nothing went red, or every suite that did was red on the
commit unmutated too, or green when swept again - so a clean line is never zero evidence read as
safety. When `gh` lists as many failed runs as `--ci-limit` allows and the oldest is still inside
the window, the CI tail prints `WINDOW TRUNCATED`, because the older runs were never read. It
never touches the checkout, and it changes no gate: trusting the selection is a separate decision that this
number informs. `--budget-minutes` stops starting commits past a time limit and says so, because
a mutation sweep per commit is minutes each. A change to the selection is asked the same question
before it lands: `--selector <file> --compare-selector <file>` replays one window of commits once,
judges both selector files against the same faults and the same sweeps, and prints the
comparison's misses on their own `MISS (compare)` lines and in its own headline. That headline is
the evidence a narrowed rule owes before it becomes the default; nothing checks that it was
taken, so the comment above `TEXT_RESOLVERS` in `tools/affected.py` carries the command and the
date of the one that was - the docstring only points there.

CI (`.github/workflows/ci.yml`) runs the sweep slices on ubuntu + windows, and the
`runner` and `e2e` slices on both - the windows cells prove the `python3` → `python`
→ `py` interpreter fallback; every other slice runs on ubuntu. Which job runs which
slice is `python3 tools/gate-parity.py --list`.

## Hard rules

- **Stdlib only** in hooks/scripts — a guard that needs `pip install` is a guard
  that is off on most machines. `py-launch.sh` stays POSIX-sh builtins-only.
- **Schema changes are additive** (or remove never-read optional fields). An
  existing manifest must keep validating across versions; prove it with a
  legacy-fields fixture when in doubt. This rule predates
  [COMPATIBILITY.md](COMPATIBILITY.md) and is now half of what that document
  promises — so a change that would break it is not a judgement call any more, it is
  a major release.
- **New behavior ⇒ new selftest cases.** Selftests are the plugin's test suite;
  every decision-core change lands with cases that pin it. **Every `.py` under
  `hooks/` and `scripts/` must have a `tests/test_<name>.py`** (or a row in
  `_output_lints.COVERAGE_EXEMPT` saying why not) — the sweep's coverage verdict
  walks the directories rather than listing them, and fails a module that has
  neither. Adding a file and remembering to register it were once two separate
  acts, and one suite went unrun for two releases as a result.
- **A test conversion keeps the reach it had, and `tools/reach-diff.py` is the
  check it owes.** When end-to-end drives are replaced by unit cases over a decision
  function, the decisions stay tested while the code that ACTS on a decision — the
  branch that routes on the answer, the line that prints it — can stop being run by
  anything, with every case green. Reading for that finds the instances a reviewer
  thinks to look for, so a change that converts a suite runs
  `python3 tools/reach-diff.py <module> <suite> --base <the commit before it> --head WORKTREE`
  and answers its output: each line it reports lost is reached again by a case, or
  named in the change as deliberately left. What it measures, when it exits 1 and
  every reason it refuses with 2 are stated once, by
  `python3 tools/reach-diff.py --help`, and this entry repeats none of it: an
  earlier copy here described refusals the code did not make - and what holds
  the code to that text is stated there too, not here. Nothing runs it for
  you: it is no slice of `verify.sh` and no hook asks for it, so it runs where a
  task names it in its gate, and otherwise a review is where a missing run is
  found.
- **Every `.py` under `hooks/` and `scripts/` is scanned wherever it sits.** The
  selftest sweep — one runner, run by verify.sh's sweep slices here and in CI —
  walks the tree through `_output.py_files()`, the single recursive walk behind
  both of `_output.py`'s AST lints and every scanner in `_deps.py`. A rule stood here requiring `.py` to
  stay flat, one directory deep, and its only reason was that all three of those
  scanners were non-recursive: a file dropped into a subdirectory silently
  stopped being tested. The hazard was the **silence**, not the subdirectory, and
  it is gone — so the constraint is gone with it, and a `.py` one level down is
  linted, layer-checked and selftested exactly like any other. What the recursion
  costs is one rule, enforced rather than requested: a `.py` **basename must be
  unique across the whole of `scripts/`**, because `import` and `_loader` both
  resolve by basename, so two files sharing one would be a single node in the
  layer graph wearing both files' edges — `_deps.layer_violations()` fails the
  build by name on it. Removing the constraint is not the same as wanting
  folders; whether `scripts/` should grow any is still the open question the
  Decision record below records. `scripts/ui/` remains non-Python regardless: it
  holds ordered parts of one assembled artifact rather than standalone files, and
  `_panel_ui.py` and `_report_ui.py` each carry a selftest pinning it as
  containing no `.py`.
- **The bootstrap that makes a subdirectory actually runnable.** `sys.path[0]` is
  the running script's own directory, so a file at `scripts/<area>/<name>.py`
  executed directly — which is exactly what CI does — used to die on
  `from _output import safe_stdio` before anything ran. Every `.py` under
  `scripts/` except `_output.py` now carries `_output.PATH_PREAMBLE` byte for
  byte: it walks UP to the directory holding `_output.py` (no `dirname(dirname(`,
  no magic constant, a named `ImportError` at the filesystem root), then calls
  `_output.install_path()`, which puts `scripts/` **and every subdirectory of it
  holding a `.py`** on the path — the root alone is not enough, because ~81
  module-level sibling imports need the directory the IMPORTED file sits in.
  `path_preamble_violations()` counts rather than testing membership (a doubled
  preamble is as wrong as a missing one), and it counts the block's **lines** as
  well as the block — each line of it must occur once. Lines rather than the block
  alone matters because a file that pastes the preamble once and then repeats only its
  `import _output` / `install_path()` tail carries the text once and bootstraps
  twice, so a count of the whole block read it as compliant. It also AST-checks
  that `install_path()` runs above the first sibling import.
  `depth_sensitive_paths()` then forbids any other read of
  `__file__` under `scripts/`, so the seventeen sites that used to derive a parent
  directory from their own location cannot come back. The directories to reach for
  instead are `_output.SCRIPTS_DIR` / `PLUGIN_ROOT` / `HOOKS_DIR` / `TESTS_DIR` /
  `REPO_ROOT`. `hooks/` is outside all of it — hooks may import nothing from
  `scripts/`, so they resolve a scripts file by basename through
  `hooks/_config.find_script()`, and `tests/test__config.py` pins that third copy
  against `_output.script_files()` by reading both rather than merging them.
- **One concern, one home, and nothing enforces it.** A concern shared by both
  surfaces has a single home under `ui/shared/` (or `panel/core.js` when only one
  surface reads it), and a second implementation of it is a defect. The registry
  that counted copies outside a home and failed the build on growth was retired, so
  this is author-enforced and a review is where a second copy is found. What the
  registry taught stands: a count that bounds duplication must be a **cap, never an
  equality** — the three save/discard counts retired in `9f73b22` required the
  duplication to stay and so forbade the helper that would have removed it.
  A **scout rather than a similarity gate, measured rather than preferred**: a
  normalising token scanner over the same files reported 3,732 cross-file repeat
  groups, and 725 after preserving the shared vocabulary, topped by this
  codebase's own `el()` idiom. A gate at that noise level is one people learn to
  ignore, so `tools/find-shared-candidates.mjs` is a scout and never a gate.
- **Never reach a file by absolute path.** A module specifier, or the first
  argument of a read/write call, must be relative — an absolute one encodes one
  machine's layout into a repository other people check out.
  Nothing fails the build on it any more - the check was retired - so it is
  author-enforced, and the rule is about SYNTACTIC POSITION rather than about the
  literal: an absolute path is legitimate as *data* (`validate_registry` is handed
  `{"root": "/Users/me/proj"}` precisely to check that it warns) and as a *system*
  location (the demo tool's `/usr/share/fonts` fallbacks), and neither is a reach.
  Python still has the stronger half of this: `depth_sensitive_paths()` lets no
  `.py` under `scripts/` read `__file__` outside the pinned preamble, so no module
  may derive its own location at all.
  Throwaway probes are where this rule actually gets broken, because a script in a
  scratch directory cannot reach the repo relatively — run those as
  `node --input-type=module -e '…'` from the repo root, where a relative specifier
  resolves against the working directory.
- **Fail-open for advisory paths, fail-loud for guards** — see `SECURITY.md`
  for the table; keep it true.
- **A guard reads a Bash command after one transform, and only that one.** The
  guards that grade a heredoc body (`guard-history-rewrite`,
  `guard-secrets-read`, and this repo's `guard-uncommitted` and `guard-release`)
  first hand the command to `_config.lift_house_bodies`, which removes a
  heredoc body only from the house template's argument of a text sink in its
  `_HOUSE_SINKS` table, and returns every other command byte for byte; what
  follows is the guard's own reading, unchanged. Widening a reading
  so that more bodies count as data was tried, and each widening opened a route
  the shell runs, so a body that is not the exact template stays shell and a
  doubt means no lift. A guard added later calls the lift where it takes the
  command from the payload; nothing enforces that, so its author is the check.
  `tests/test__config.py`'s `hl` group pins both directions at each guard that
  calls it today.
- Every command that mutates the manifest must revalidate
  (`scripts/manifest/validate-manifest.py`, exit codes 0/1/2).
- **Every claim in output carries the basis that makes it true — and when the
  basis is missing, that is the thing to say.** The routing advisory stays
  silent without enough in-repo evidence; the projection is a range, suppressed
  below a sample gate; the ready list states the count it folded. The worked
  example is cost: a dollar figure is a claim, and its basis is the rate table
  it was priced from, so all five surfaces that render one — HTML report,
  Markdown twin, `/audit:usage`, `/audit:status`, the panel's Usage tab —
  print one phrase, `rate_basis_phrase()` in `scripts/usage/_usage_economics.py`,
  built from what `resolve_pricing()` answers: the shipped table's date and
  source page when no project declares a table, or the project's own table
  (laid over the shipped one model by model) and its date, with `rates
  undated` and the key that dates it only when a project's own table carries
  none. The panel shows the phrase from its payload rather than retyping it.
  - **The figure is priced by the table the phrase names, at read time.** A
    ledger row's stored `costUSD` was priced when the row was written, at a
    rate the ledger does not record, so a sum of stored figures beside a phrase
    naming today's table claims a basis it does not have. Each surface sums
    `priced_at_read()`'s copies (`scripts/usage/_usage_core.py`), which price
    every row's token counts with the resolved table; the ledger itself is
    never rewritten. A row whose token fields are not all present cannot be
    priced again, keeps its stored figure, and the phrase says how many such
    rows the sum holds (its `pricedWhenWritten`) rather than mixing two tables
    silently.
  - **Never fall back to a default to fill the gap.** The basis is the
    resolver's answer about the table that actually priced the rows — never a
    merged default's `pricingAsOf`, which would render a plausible date the
    project never chose for a table it may not use. A payload that carries no
    resolver answer says the basis is not recorded rather than guessing one.
  - **A basis with no claim is noise** — the same rule backwards. All five stay
    silent under `showCost: false` and when there is no spend to price. The
    first version of this shipped a bug of exactly that kind, caught by an
    existing case: an empty usage block announced undated rates for costs that
    were never on screen.
  - **Consulted surfaces carry the basis; pushed ones carry the minimum.**
    `meter-usage.py`'s session-end line is deliberately exempt. You open a
    report and run a command; a hook line arrives uninvited and already hedged,
    and growing it is how it becomes the message people learn to skip.
  - A new surface that renders a number someone acts on inherits all of this,
    and the pattern to copy is `_usage_overview._usage_context`.

### Adding a new script

Checklist for a new `.py` under `hooks/` or `scripts/`:

- **Name it by role.** An importable helper other files import from takes an
  underscore prefix (`_deps.py`, `_output.py`); an entry point invoked
  directly (by a hook, a command, or CI) takes a hyphenated name
  (`validate-manifest.py`).
- **Module docstring** stating why the file exists, not just what it does.
- **A `tests/test_<name>.py`** — the sweep's coverage verdict walks every `.py` under
  `hooks/` and `scripts/`, at any depth, and fails one with neither a suite nor a named
  exemption. The module itself carries no `--selftest`.
- **`safe_stdio()` first in `__main__`**, before any other statement — this
  is AST-enforced by `_output.py`, not a convention.
- **A layer assignment in `_deps.LAYERS`** — the import-graph lint fails an
  unplaced file by name.
- **A tree line and a section in `PLUGIN-BUILD-GUIDE.md`** — the enumeration
  lint fails a missing one.
- **A row for every function that decides a path it writes** —
  `_deps.plan_writer_violations()` fails an unplaced one by name. A plan file goes
  in `PLAN_WRITERS` with the case showing the function reads the plan behind the
  index lock (read inside the locked section, never before it - a case that
  lands another writer's change as the function asks for the lock, and whose
  label names the function - or, for a verb's door, `pa0b`); anything else
  goes in `OTHER_WRITERS` saying what the file is. Both name the callees the
  function writes through, and a write through any other callee is red, so a
  backup copy beside a plan save is a helper with a row of its own. An
  `OTHER_WRITERS` row is also a count - one entry per write, so a second write
  through a callee it already names costs one more entry - and it may not
  cover a write whose path is tied to the plan (named `manifest`, `mpath` or
  `spath`, or a literal `audit-plan`): that is a `PLAN_WRITERS` row. A helper
  that only writes the paths its caller hands in - as given, or through
  `str`, `os.fspath`, `abspath`, a `pathlib` path or a join of them alone -
  needs no row: its caller is the one placed, judged on every parameter it
  hands over. A path the lint
  cannot locate (passed starred, inside `**`) is a site of the caller with the
  reason in its callee, and the row names it so.

Most of this list is enforced by lints, not by review: the checklist is the
map, the lints are the territory.

## Spelling a multi-line commit or tag message

**For `git commit --amend` or any release command (`git tag`, a tag push,
`gh release create`), write the message to a file and pass `-F <path>` —
never `-m "$(cat <<'EOF' … EOF)"`.** Both guards share one reader
(`_config.effective_cwd`) for "where does this command's shell actually
stand," and that reader cannot tell a heredoc whose output only becomes a
string argument apart from one that is later executed (`eval "$(…)"`) — both
heads carry the same `$(…)`. It answers UNKNOWN for either shape rather than
guessing, so an amend or a release spelled with the heredoc form is refused
even though the message itself was never going to run as a command — the
release guard refuses this unconditionally, manifest or not; the history
guard's refusal is the one that depends on a plan being present. See
SECURITY.md's heredoc-grading section for the full reasoning.

A plain `git commit -m "one line"` is never asked this question — only a
history rewrite or a publish is. Use `-F <path>` for those regardless, so a
message that later grows past one line does not quietly start tripping this.

## Release rule

**`tools/release.py run --version <version> [--push]` drives this whole
procedure end to end**, stopping at the first red step and resuming from it
on a later run (its own state file names which steps already finished).
Nothing is pushed, tagged remotely, or published without an explicit
`--push`. `tools/release.py ci <ref>` runs the dispatch-and-wait half alone,
for a landed phase that wants CI run the same way without a release in
flight. Each of `release.py`'s own steps calls the exact command named below
or in `tools/verify.sh --release`'s `#R` block; the module's own docstring
is the step list.

One release = **one commit** that:
1. bumps `plugins/audit/.claude-plugin/plugin.json` `version`,
2. finalizes the `CHANGELOG.md` section for that version (the fragments below),
3. carries the annotated tag `v<version>` on that same commit.

Spell the tag's own message with `-F <path>` — see *Spelling a multi-line
commit or tag message* above before reaching for a heredoc here.

**A change's changelog entry is a fragment, not an edit to `CHANGELOG.md`.**
Every task used to append to `CHANGELOG.md`'s `## [Unreleased]`, so any two tasks
of a phase shared that file and the drive's wave builder ran them one at a time.
A task now writes one file per kind of entry:

- **Where:** `changelog.d/<task-id>.<kind>.md`, at the repository root
  (`changelog.d/P170.1.changed.md`). The file holds the entry's bullets and nothing
  else - no heading, because the release writes the kind's heading itself. A task
  that has a `Fixed` entry and an `Added` one writes two files.
- **Kind:** the last dotted word before `.md`, one of `breaking`, `added`,
  `changed`, `deprecated`, `removed`, `fixed`, `security`, `documentation`,
  `compatibility` - each a word this changelog already opens sections with
  (`tools/release.py`'s `KINDS`, which a case checks against `CHANGELOG.md`).
- **A name that is not a fragment's** (`P170.1.md`, `README.md`), **an unknown
  kind**, an empty file, a file that cannot be read as UTF-8, a directory, and a
  body that writes a `##` or `###` heading of its own are all **refused**, never
  skipped: a fragment dropped quietly is an entry that vanishes. Dotfiles in the
  folder are not fragments.
- **What the release does with them:** `release.py run`'s `finalize-changelog`
  step renames `## [Unreleased]` to the version as before and appends the
  fragments to that section **after the text that stood there, which stays exactly
  as written** - nothing is moved into a fragment, reflowed or lost. The
  appended part is a `### <Kind>` heading per kind that has a fragment, kinds in
  the order listed above, and inside a kind the fragments in task-id order with
  the digits read as numbers (`P170.2` before `P170.10`), their bullets one
  after the other. The `commit` step deletes the fragments it assembled and
  stages the deletions, in the one release commit, after checking once more that
  the section still ends with what they assemble to.
- **The headings of one section:** the text written by hand under
  `## [Unreleased]` may title a single entry (`### Breaking — <title>`) or open a
  plain `### <Kind>` group. The assembled part is only ever plain `### <Kind>`
  groups, untitled, because a fragment writes no heading. It is not merged into a
  hand-written group of the same word, so one word can open two groups in a
  released section.
- **A fragment withdrawn after finalize is refused.** `finalize-changelog` keeps
  the names and entries it assembled in the run's state file, and `commit` refuses
  when one of those files is gone while its entry still stands in the section: put
  the file back, or take the entry out too. `changelog-check` reads no state file,
  so it does not ask this.
- **What is checked, and where:** `python3 tools/release.py changelog-check` -
  refuses any fragment the release would refuse - is a row of `tools/verify.sh`'s
  `lint` slice, so a malformed fragment fails on the commit that adds it. With
  `--version X.Y.Z` it also refuses a `## [X.Y.Z]` section that does not end with
  the text the fragments assemble to (edited by hand after finalize), and
  fragments left beside the section once it exists - when `v<X.Y.Z>` is already
  tagged it says the section is released, which is what a run before the version
  bump meets; that form is a row of
  `verify.sh --release`, and `finalize-changelog` and `commit` ask the same
  question themselves, so a hand edit between the two is refused before anything
  is staged. The text above the assembled part is the owner's and is not compared.

A task's `files` therefore lists its own fragment, never `CHANGELOG.md`; two
tasks that touch different code and each declare their own fragment are
disjoint to the wave builder. **Nothing in the plugin's product tells a task
this yet**: the executor brief and `/audit:task add` still read as if the task
edits `CHANGELOG.md`, and what the follow-up takes is those two texts naming the
fragment and its path. Until then this paragraph and `CLAUDE.md` are where a
contributor to this repository learns it.

**The bump has followers, and they have an order.** The version is not only a
number in one file. The README's `curl` pins name the tag a reader fetches from;
every rendered report stamps the version that produced it; `docs/index.html` is a
byte copy of one of those reports; every committed screenshot records the version
it was shot at. Each of those is caught by a gate — which is precisely the problem,
because for a long time the gates were the *only* place the list existed, and a
releaser learned it by going red once per follower, after the fact. It is now
printed, in the order the work must be done, with the command that refreshes each:

```bash
tools/verify.sh --release       # prints the followers in order, then checks each
```

Read that list before you start rather than after. Two orderings inside it are
load-bearing and both have been got wrong: **capture follows the bump** — capturing
first and bumping afterwards invalidates every picture and the shutter runs twice —
and **`docs/index.html` follows the artifact it copies**. For that second one,
re-render the example with **`examples/report.sh`** rather than calling
`render-report.py` directly: CI requires `docs/index.html` to be a byte copy of the
committed example report, and the script makes that copy for you. The live demo went
a month stale exactly once, by re-rendering and forgetting it.

Push with `git push origin main --follow-tags` **only after CI is green** on the
commit. Verify that commit specifically — `gh workflow run ci.yml --ref main`
addresses a run by ref, so a commit whose push never produced one can still be
checked without an empty commit (which changes the sha you would tag).

**The push is not the last step: create the GitHub Release for the tag.** A
Release is created *for* a tag, so this is the one part of the procedure that
comes after `git push --follow-tags` rather than before it — which is exactly
why it sat outside the follower list above and why nothing noticed it going
undone. A tag is a git object a reader has to know to look for; a Release is the
page GitHub shows them, and the README's `curl` pins make the tag a published
claim. Nothing here created one for a long time, and the Releases page drifted
until it presented a long-superseded version as Latest while the README told
readers to fetch from a far newer tag. The notes come from that version's
`CHANGELOG.md` section, which is what every backfilled entry carries — but
`tools/release.py`'s `gh-release` step is what creates the Release, and it sends
the section whole only when it fits GitHub's body limit (`RELEASE_BODY_LIMIT`).
A section over it is **cut at an entry boundary**: the most whole entries from the
top that leave room for one closing line, which says how many entries were left
out and links `CHANGELOG.md` at the tag. A cut needs a GitHub `origin` to link to,
and preflight and the step name it, quoting the start of the last entry kept,
before the tag is pushed. Reading the notes back from the Release page therefore
shows the cut text, not the section; the section stays in `CHANGELOG.md`:

```bash
python3 tools/release.py run --version <version> --push   # the gh-release step creates it
python3 tools/check-release-published.py
```

**An example that clones the plugin is a bump follower too.** The pinned tag in
`docs/examples/azure-pipelines.yml` must hold every plugin script the example
calls, and must be the newest tag that exists. `tools/verify.sh --release` runs
the check before the tag exists and passes `--pending v<version>`, so the release
commit itself repins the example to the version it is cutting; run it by hand with:

```bash
python3 tools/check-example-pins.py [--pending v<version>]
```

Like the Release check it belongs to the release set alone, and it refuses
rather than passing when a pinned tag is not available locally. Its selftest
carries one live case over this repository's own tags, which asks only whether
the pinned tags hold the scripts the example calls; whether the pin trails the
newest tag is a question about the moment of a release, so the per-commit sweep
does not ask it.

**That check belongs to the release set and to nothing else.** It asks a remote,
which no other gate here does, so a plain `tools/verify.sh` never needs the
network for it and `ci.yml` never runs it — what it reads changes once per
release, and a repository's CI has no business calling GitHub's API on every push
to learn it. `tools/verify.sh --release` runs it at *preflight*, where the newest
published tag is still the **previous** release: that makes it the drift detector
rather than a check of the release being cut, which is the only thing it can
honestly be before the tag exists. And **it refuses rather than passing when it
cannot ask** — no `gh`, no authentication, no network, a rate limit, an origin
that is not a GitHub remote, and any failure shape it does not recognise are each
a named refusal with a non-zero exit and a closing line saying nothing was
checked. That is `check-committed-pii.py`'s `domain-unavailable` rule, applied to
a question that has to leave the machine.

**A tag that has been pushed is never moved or deleted** — the `v0.2.0` tag/main
mismatch is documented in the changelog and fixed forward, not rewritten. The
rule is about what other people may already have fetched, so it starts at the
push, not at `git tag`. A local tag on a commit CI then failed is not a release
that went wrong; it is a release that never happened, and deleting it is the
honest record. That is what became of `v0.20.0`: tagged locally, red on CI,
deleted unpushed, and the work re-cut as v0.21.0 once it also carried two
features the patch number would have concealed. There is no v0.20.0 tag and
never was one.

For a multi-plugin future, `claude plugin tag` (official `{name}--v{version}`
convention, cross-checks plugin.json ↔ marketplace entry) is the migration path.

## Quality benchmark

`BENCHMARK.md` is the contract for what "better driven work" means, and
`tools/quality/README.md` is how to run it. What a contributor owes it:

- **A change to how the plugin drives work carries scores, not impressions.** Score the
  affected cases with `python3 tools/quality/quality.py score <case> <candidate>` for both
  arms, pair them with `quality.py compare`, and put the per-criterion differences and
  their intervals in the change's notes. "No difference" is reported with the minimum
  difference the run could have detected, never as "equal".
- **A new criterion arrives with a case that fails it.** The scorer's suites build small
  synthetic repositories where each criterion has a passing and a failing candidate,
  proven red first; a criterion no candidate fails has not been shown to measure
  anything, and the suite is where that is shown.
- **A case is admitted only when it can tell arms apart**: hidden tests red at the base
  and green on the reference, every seeded wrong variant killed by them, and the
  reference scoring full marks on every C, S, D and R criterion that applies (not T:
  the reference's tests are historical). A case both
  arms always pass is retired from comparison after a pilot round.
- **Pair runs and judges cost money and are operator-run.** The mechanical scorer never
  calls a model, so it can run in the sweep; nothing that bills runs there.

## Decision record

### commands/ vs skills/ (evaluated 2026-07, v0.4.0): stay on `commands/`

Claude Code merged custom commands into skills and recommends `skills/<name>/SKILL.md`
for new plugins. We evaluated migrating and decided **NO-GO for now**:

- The invocation surface (`/audit`, `/audit:init`, `/audit:task`, `/audit:bug`)
  is the product's muscle memory; `commands/` remains fully supported.
- The skill-only frontmatter powers (`context`, `agent`, `once`,
  `disallowed-tools`) buy these four commands nothing today.
- Dual-shipping both layouts risks double registration and split docs.

**Revisit trigger:** when the plugin ships `agents/` (planned v0.5+/v0.6 —
skills can pin an `agent`), or if Claude Code deprecates `commands/`.

**Re-evaluated at v0.6.0 (agents/ shipped): still NO-GO.** The agents are
spawned by the commands via `subagent_type` — nothing about the invocation
surface changed, so the original rationale holds unchanged. Next trigger:
`commands/` deprecation only.

**Amended at v0.22.0: the trigger was watching the wrong thing, and both
layouts now ship.** Every revisit above asked "is `commands/` going away yet" —
a risk that may never arrive. The actual cost was already being paid: skills
**auto-trigger on what someone types**, and commands do not. Someone who says
"audit this codebase" gets nothing unless they already know to type
`/audit:init`. That is not a deprecation risk, it is a discoverability loss,
present in every version since v0.4.0, and a trigger set to "deprecation only"
cannot fire on it. Watching for the wrong signal is not the same as concluding
there is no signal — the NO-GO was defensible each time and still missed this,
because it only ever answered the question it was asked.

So the answer is neither NO-GO nor migrate: **keep every command and add thin
skills beside them.** `skills/audit-codebase` and `skills/audit-spend` carry a
triggering description and a routing table, and nothing else. They restate no
procedure — they name the command file to read — because two copies of a
procedure is one copy and one lie. The muscle memory keeps working, the natural
phrasing now lands somewhere, and the migration this ADR twice declined is still
declined.

The risk this introduces is over-triggering: a skill that fires on "review this
code" would make the plugin worse than silence, which is why `audit-codebase`
carries an explicit **do not use this for** section pointing one-shot diff review
back at `/review`. That is the same rule the routing advisory and the cost
projection already follow — say nothing rather than something unfounded.

**Next trigger:** evidence about the descriptions themselves — a skill firing on
work it should not touch, or the natural phrasing still not reaching it. Both are
observable in a transcript, which is what makes this trigger able to fire at all.

### Plugin name (evaluated 2026-08-07, before directory submission): keep `audit`

Asked deliberately at the last cheap moment — the community catalog pins an approved
plugin to a commit SHA, so after listing the name is a public install id and renaming
costs every user a reinstall. Right now it costs nothing but the edit.

Measured rather than assumed: the catalog holds **2287 plugins**, `audit` is **not
taken**, and 19 names contain "audit" (`audit-project` and `audit-suite` are the
alphabetical neighbours). `displayName` exists in the entry schema but **2 of 2287**
use it and neither differs from `name` — so the listing name IS the install name, and
there is no separate display lever. `category` is used by 152 entries and `tags` by
**one**, which means discovery there is name plus description, not taxonomy.

Kept anyway, in order of weight:

1. **The prefix is typed daily; the name is read once.** `/audit:run P2.1` against
   `/audit-gates:run P2.1` — every candidate that is more distinctive is also longer,
   and it charges that length on every invocation forever.
2. **The two-level naming is already right.** The marketplace is `quality-gates` — the
   thesis. The plugin is `audit` — the job. A gate-flavoured prefix would be wrong for
   half the surface: `/gate:usage`, `/gate:report` and `/gate:init` are not gates.
3. **`audit` is accurate**, and the names that would cut through 2287 entries buy
   memorability with precision. This repo derives names from what a thing does.

The discoverability problem is real and the answer to it is the **description**, which
is where a reader actually decides. Not the name.

**Revisit trigger:** someone reports they could not find the plugin while searching for
what it does, or a name collision appears in the catalog. Both are observable; "the name
feels generic" is not, and is not a reason to spend a rename.

### In-product help (decided 2026-08-10, v0.31.0): a static endpoint and an agent you invoke, never an auto-triggering skill

Help ships in two halves, and the split is the decision. `GET /api/help?path=` extracts a field's
description from the two schemas at request time, and the bare `GET /api/help` carries four
concept pages derived from the code that executes each rule and no field table, because the drawer
asks per path — it costs nothing to ask and nothing to answer. `agents/guide.md`
answers the rest conversationally, from the plugin's own documents, with a citation per claim.

A third option was available and rejected: a skill, which would auto-trigger on "how does the
audit plugin…" and quietly bill a model for questions the endpoint answers for free. This plugin
already ships two thin skills, and both exist because a command cannot be reached by describing
what you want; help has no such problem, because the panel is already open in front of you. **You
choose when a question is worth a model.**

The guide is an agent rather than a command for the same reason `audit-explorer` is: its tool
list (`Read`/`Grep`/`Glob`) makes read-only a mechanical fact rather than an instruction. It is
also, by being in `agents/`, automatically part of the capability policy's REQUIRED set — a
deny-all policy cannot switch off the thing that explains the policy.

**Revisit trigger:** the drawer ships (panel c8) and people still ask the model things the drawer
shows — that would mean the static half is not being found, which is a UI problem, not an
argument for a skill.

### Plugin evals (evaluated 2026-07, v0.6.0): deferred — feature is early access

`claude plugin eval` (evals/**/case.yaml + graders) is the right tool for
testing the COMMAND PROSE (the orchestrator behavior CI cannot reach), but as
of v0.6.0 it prints "currently in early access" and `eval init` does not
scaffold — the case schema is not public. Adopt as soon as it opens up:
priority cases are `/audit:status` on a missing manifest, `run` guards on a
done task, and the `#no-plan` bypass round-trip.

**Re-checked 2026-08-19: still early access, still deferred.** `--help` is now
complete — it documents `case.yaml`, `prompt.md + graders/*.md`, `--ablation`,
`--threshold`, an HTML report — which reads exactly like a shipped feature.
Running it does not: both `claude plugin eval .` and `claude plugin eval init
--bare <name>` answer `` `plugin eval` is currently in early access `` and write
nothing. There is no flag, env var or setting that opens it.

Recorded because the help output nearly closed this entry on its own: **a
complete `--help` is not evidence that a command runs**, and that is the same
mistake as a green check that asserted nothing. Verify by invoking, not by
reading.

**What the gap cost in the meantime, and what was done instead.** The untested
half is real and it produced a defect: `/audit:sync` wrote work items that were
mechanically correct and did not conform to a client board's standard (**U4** in
the plan). The answer was not to wait for evals but to **move the rule out of the
prose**: `scripts/manifest/_ado_conventions.py` grades an item against the board's
conventions in Python, with cases, and the prose's only job is to call it. That
narrows the untestable surface to one question — *did the prose call it* — which
`/audit:doctor` can answer after the fact. Prefer that shape wherever it fits: a
rule a selftest can reach beats a rule an eval would have to observe.

### ~~Folders under scripts/ declined (2026-08-10): stay flat~~ — REVERSED (2026-08-18, v0.40.0)

`scripts/` is now eight domain directories — `config/`, `demo/`, `governance/`,
`manifest/`, `panel/`, `report/`, `status/`, `usage/` — plus `ui/` and seven
cross-cutting modules at the root. The original text is kept below, struck where
it stopped being true, because a decision record that quietly rewrites itself
teaches nothing.

**The trigger never fired, and it still has not.** It said "`scripts/` exceeds 40
`.py` files". There were 30 the day this was written, 32 at `v0.39.0`, and **38
today** — the reversal happened at no point on that curve. So this is not a
trigger firing; it is the second ADR in this file to discover that **its trigger
was watching a proxy rather than the cost.**

That makes it the same failure as the `commands/` vs `skills/` entry above, which
spent three revisits asking "is `commands/` deprecated yet" while the real cost —
discoverability — was being paid the whole time. Here the proxy was a **count**.
A count cannot express the thing that actually hurt: from a flat listing you
cannot tell which subsystem a file serves, and the layer lint that was offered as
the substitute answers a *different question*. A layer says when a file may be
imported. It says nothing about what the file is about. Thirty-eight files sorted
by an accident of naming is not navigable at ten, let alone forty.

The lesson is not "pick a better number". It is that a trigger phrased as a
threshold on something incidental will sit green while the cost accrues — and
both times, the NO-GO was defensible on the day and still wrong in aggregate.

Of the three original reasons, one was already dead when this was written, one
was false in a way nobody had checked, and one survived and was preserved:

- ~~The CI selftest glob (`hooks/*.py scripts/*.py`) and `_output.py`'s own
  guard are both non-recursive by design — a file in a subdirectory silently
  stops being tested.~~ **Dead before the reversal.** Every scanner is recursive
  and the last three flat sweeps were converted in `cf50f9f`. Worth stating
  plainly: a flat glob does not *report* a nested file as untested, it **exits 0
  over a partial tree** — a green build over work it never ran.
- **Every file stays directly runnable** — this one held, and was the constraint
  the migration was built around rather than a cost it paid. A `.py` at any depth
  still runs: `python3 plugins/audit/scripts/status/audit-status.py --help`
  exits 0. What makes that true is `_output.py` as a fixed anchor plus a pinned
  path preamble that walks up to find it, so no file computes a path from its own
  depth (`depth_sensitive_paths()` fails one that tries).
- ~~Hooks reach scripts by flat basename paths, and a folder would mean updating
  every one of those paths for no behavior change.~~ **False, and by a wide
  margin.** "Every one of those paths" is **two invocations** —
  `_config.py:274` inside the wrapper every hook goes through, and
  `meter-usage.py:86` — and both pass a **basename**, which is
  depth-independent. Not one needed updating; the same holds for
  `_loader.script_path()` and `tools/`'s two resolvers. The reason described a
  cost that did not exist, in the plural, and nobody counted it because the
  conclusion was already agreed. Counting it takes one `grep`.

**Directories are labels, not namespaces.** A `.py` basename must stay unique
across the whole of `scripts/` — `import`, `_loader` and `_deps.LAYERS` all
resolve by basename, so two files sharing one would be a single node in the layer
graph wearing both files' edges. `layer_violations()` fails a collision by name.
Nothing outside a domain has to know which domain a file sits in.

The layer lint did not go away; it now answers its own question instead of two.
It still fails an unplaced or wrongly-layered file by name, and
`KNOWN_LAYER_DEBT` still records the runtime edges that are not strictly
downward.

**What stays at the root**, decided by rule rather than by habit: modules with
**no domain**, never modules with a low layer. Measured by importer domain,
`_output`, `_loader`, `_ui_theme`, `_fmt` and `_cli_fmt` are each reached from
two or more domains; `_deps` and `_refs` have zero importers because they are
build-time lints whose subject *is* every domain. `_output.py` is additionally
pinned there by construction — the preamble walks up until it finds it.

**Revisit trigger:** a domain directory whose files no importer outside it
reaches — that domain has become a private implementation of one entry point and
should be collapsed into it. Observable by running `_deps.py --render` and
reading the cross-domain edges, which is a property of the graph rather than a
count of anything.

### ~~usage_ledger.py split deferred (2026-08-10)~~ — DONE (`91af1ae`)

This trigger **did** fire, was acted on, and the record was left stale for eight
days — which is its own small lesson about who updates an ADR after the work.

The file was ~1,939 lines and the largest in the plugin. It is now **681**, split
into three that mean what they are named: `usage/usage_ledger.py`,
`usage/_usage_core.py` and `usage/_usage_analytics.py`. The extraction the
trigger named — the analytics section — is exactly what came out.

"Read by hooks by path" was the deferral's stated cost, and it turned out not to
be one: hooks resolve by **basename** through `find_script()`, so neither the
split nor the later move into `usage/` touched a hook.

The largest file is `_deps.py`, and the count of files over 500 lines under
`scripts/` + `hooks/` is deliberately **not written here** — print it with
`python3 tools/count-ui-pins.py`, which reports it split by directory. The
figure lived in this sentence twice and was wrong both times: it read **26** for
eight days after the split that changed it, and its replacement read **21**
against a real 22 while naming the very command that would have said so. That is
the whole argument for deleting a number rather than annotating it — a basis
makes a claim checkable, and nothing runs a command on a reader's behalf. The
scope was the other half of the failure: neither spelling said which directories
it counted, and adding `tests/` gives a different answer again, so the numbers
were not merely stale, they were unscoped. What remains is the standing split
list, tracked as work rather than as a decision — there is nothing left to
decide here.

### Writing a count that is allowed

The rule above is stated as a prohibition, and that is half of it. Every repair in this class
deletes a number, and authors keep writing them because nothing says what the permitted form
looks like — so here it is, three shapes, and a lint reads all three.

**Delete it and keep the pointer.** The default, and the only one that cannot rot. Name the thing
that holds the answer and the command that prints it, and say nothing about how many:

> The largest file is `_deps.py`; `python3 tools/count-ui-pins.py` reports the split by directory.

**Carry the basis on the same claim.** Legal when the figure is genuinely informative — a ratio a
reader needs, a threshold an argument turns on. The command may sit on the following line, because
prose wraps, and the scanner joins one line each way to find it:

> Roughly a third of the suites reach the browser gates:
> `grep -rln capture-screenshots tests | wc -l`

A basis makes a claim checkable. It does not make it true, and nothing runs a command on a
reader's behalf — which is why this is the second choice and not the first.

**Put it in the past.** A measurement is a fact about a moment, and a moment does not rot. Say
when, and the tense carries it:

> Two consecutive captures agreed on every image the day this shipped.

The scanner reads the SENTENCE the number sits in, not the line, so a past marker earlier in the
same sentence covers a number further along it — and a marker in the previous sentence does not.
That sentence-scoped reading cuts both ways on purpose.

**What none of these buys you.** A unit is not a count and is not read at all: a duration, a byte
size or a line count passes the lint whatever tense it is in, because the family was surveyed over
this tree and refused — honest prose outnumbered real claims in every cut of it, and `pn27` holds
the measurement that decided so. A stale measurement is therefore YOUR job, not the build's. The
same is true of `the N <noun>` with an ordinary noun — a shape a real stale count has worn before,
slipping past every scan.

### typing/dataclasses/annotations stay banned (standing since the AST enforcement landed)

The 3.8 floor and hooks that must start fast on every tool call rule out the
import and parse cost of `typing`/`dataclasses`/annotations; enforcement is
`_output.house_style_violations`, not a style guide someone can forget to read.

### The report's script is a module (decided 2026-08-20)

`<script type="module">`, and no IIFE. The wrapper existed to keep about a hundred and thirty
top-level bindings out of a page that already carries `window.AUDIT_USAGE`; a module scope does
that natively, so the wrapper was doing a job the platform does better.

**Measured before deciding, because this is a scheme restriction and not a preference.** An inline
module script DOES run from a page opened over `file://`. A cross-file `import` from the same page
does NOT — it fails with `net::ERR_FAILED`, because module scripts are fetched with CORS semantics
and a page opened from disk has an opaque origin. So the parts are still joined by Python, and no
part contains `import` or `export`.

**What it costs, stated rather than discovered later.** A module is strict, and it is deferred.
Both are verified rather than assumed: 154/154 interactive checks against the rendered artifact,
and the assembled body is parsed a second time under `'use strict'` in the Node suite, where a
sloppy parse would accept octal literals, duplicate parameter names and assignments to undeclared
names. The remaining exposure is an embedder that permits `<script>` and not
`<script type="module">` — the same class as the IDE preview pane that strips inline scripts
entirely, and the `audit-nojs` banner is what tells a reader either has happened.

**Revisit if** an embedder is found that runs classic inline scripts and refuses module ones, or if
the report ever needs to be readable with scripting disabled beyond what the banner covers.

### Browser JavaScript dialect (decided 2026-08-19): modern ES, and still no build step

The two surfaces speak different languages. `report.js` is strictly ES5 — 293 `var`,
118 `function ()`, and **zero** `const`, `let` or arrow functions in code (the 35
backticks and the `class`/spread hits in it are all comment prose; measured, not
assumed). `panel.js` is modern — 968 `const`, 594 arrows, an `el()` builder used at
hundreds of sites. The consequence is that the same feature exists twice and cannot
be shared: two `isDark()`, two tooltip placers, two CSV quoters, two blob
downloaders — and the two token formatters **already disagree** while both claiming
in comments to mirror the same Python function.

**One dialect: modern ES.** In order of weight:

1. **The `file://` gate constrains APIs, not syntax.** ES modules are impossible here
   because of the opaque origin — a *module-loading* restriction. `const`, `let`,
   arrows, template literals, destructuring and spread are syntax the engine parses;
   the origin cannot reach them. The one row that made that gate exist (`js-modules`,
   widely available since 2020-11-09 and still unusable here) does not generalise
   from loading to syntax, and reading it as if it did is what kept ES5 in place.
2. **Baseline, from the 2026-07-08 snapshot rather than memory.** `let-const` widely
   since 2019-03-20; `destructuring`, `spread` and `template-literals` since
   2022-07-15; `async-await` since 2019-10-05; `nullish-coalescing` since
   2023-03-16. The newest is three years settled.
3. **The direction of the rewrite is the argument, not the line count.** Choosing ES5
   would mean rewriting 4,895 modern lines *backwards* to match 1,768 — and going
   backwards forfeits block scoping, which is a **correctness** property in a script
   that is concatenated into one scope where every identifier is global. This file
   already records the near-miss: a second `findingsBox` would have hoisted over the
   first and broken every config save. `var` is how that happens; `const` is how the
   engine catches it.
4. **ES5 was never chosen.** Nothing was ever recorded about why, so there is no
   constraint being preserved here — only an accident that had been propagating.

**Excluded regardless, because the `file://` gate still applies to a shared part:**
ES modules and dynamic `import()`, `localStorage`/`sessionStorage`/cookies (the
report treats storage as best-effort inside `try`/`catch` — keep that), `fetch` of a
sibling file, `XMLHttpRequest`, service workers, `crypto.subtle`. And `report.js`
still may contain no wall-clock call at all.

**THIS DOES NOT INTRODUCE A BUILD STEP, AND THAT IS LOAD-BEARING.** Modern ES runs
natively; Python still concatenates the assets and still ships what is in the tree.
"What you read is what ships" survives this decision intact. A plugin install fetches
the repository at a commit SHA and runs nothing — no `npm install`, no compile — so
anything that needed building would have to be **committed as generated output**,
and the tree would stop being the thing it appears to be. That is the cost **step D
(TypeScript) would actually charge**, and it is a consequence to publish rather than
a detail: it converts `plugins/audit/scripts/ui/` from source into build product, and
it reverses this repo's *"there is no build step and there will not be one"* — which
must be done by argument if it is done at all, never as a side effect of adopting a
compiler.

**That cost was put to the owner and ACCEPTED (2026-08-19): shipping a build to the
marketplace is fine.** So step D is no longer gated on this objection, and what
remains is only *where the built output lives*, which is a real choice with two
shapes and they are not equivalent:

- **Build committed to `main`.** Simplest to publish — the marketplace already
  installs by fetching the repo at a commit SHA, so nothing about install changes.
  The cost is that `scripts/ui/` in the branch people read and review is generated,
  every UI diff shows compiler output, and the byte pins begin asserting the
  compiler's formatting rather than anything a person wrote.
- **Build published to a separate target** (a `dist` branch, or its own repository)
  with the marketplace entry pointing there. `main` stays source-only and "what you
  read is what ships" survives *for the repository people work in*. The cost is a
  release step that can go stale, which this project has already had happen once —
  `docs/index.html` drifted from the committed example report and went a month
  unnoticed — so it needs the same byte-equality check that fixed that.

- **`// @ts-check` + JSDoc types over plain `.js`.** No `.ts`, no compiler output,
  no dist target, nothing generated — `tsc --noEmit` reads the `.js` that already
  ships and fails CI on a type error. **Measured, not assumed (2026-08-19):**
  `npx -p typescript@5 tsc --noEmit --allowJs --checkJs --target es2022 --lib
  es2022,dom plugins/audit/scripts/ui/report/*.js` runs against the tree as it is
  today and immediately reports real things (the path was `ui/report.js` when this was
  measured, one file before the cut) — one comparison of a `number`
  with a `string | number` using `>=`, `window.AUDIT_USAGE` undeclared, the
  expando pattern this codebase relies on (`__tip`, `__detail`) is unmodelled, and
  several `HTMLElement` reads want a cast. A run needs `skipLibCheck` and
  node_modules excluded, or it picks up `@types/chai` from the dev tree and reports
  its resolution failures as ours. `panel.js` additionally needs the Python-
  substituted placeholders (`__AUDIT_TOKEN__`, `__SETTINGS__`,
  `__COST_BAND_PARAMS__`) declared, since to a checker they are undefined names.
  The cost is JSDoc annotations, one tsconfig and one CI step; the ceiling is lower
  than real TypeScript (no generics worth the name, weaker inference across the
  concatenation boundary).

**This third option is the one to try first, and it was missing from this entry
until the ecosystem was actually looked at.** Five installed marketplaces —
Anthropic's official one included — ship **zero** `node_modules` between them, and
their content is overwhelmingly markdown (61–226 files each) with code in the
minority; the only file that looked like a bundle was hand-written source with one
very long object literal. Shipping a build artifact would make this repo the first
of those five to do it, which is not an argument against it but does mean the dist
branch sets a convention here rather than following one. `--checkJs` buys most of
the type safety while keeping the property every neighbouring plugin has: what is
installed is what was written.

**Between the two BUILD shapes the second is the structurally correct one**: it
keeps source and artifact distinct, which is the property being traded away, and the staleness it introduces
is mechanically checkable where "is this diff mine or the compiler's" is not. Decide
it when step D is actually scheduled, not before — and note it must be decided
BEFORE any `.ts` lands, because the answer determines what CI builds and what the
pins point at.

**Sequencing, because this cannot be executed first.** The 100 `_SCRIPT` pins assert
**text**, so rewriting 293 `var` and 118 `function ()` turns a large fraction of them
red mechanically — and they would then be updated to match a rewrite instead of
reviewed. **The order is: migrate the substring pins from asserting text to asserting
behaviour first, then unify the two surfaces' dialect, then decide on the typed front
end.** The decision is still worth making now: it takes effect immediately for **new**
code, so nothing further is written in the dialect being retired.

**Revisit trigger:** a helper is written twice because the two surfaces could not
agree on syntax. That is the cost itself rather than a proxy for it — the previous
two reversals in this record both happened because the trigger was a threshold on
something incidental while the real cost was discoverability or navigability, and a
green trigger is not evidence a decision is still right.

### Real ES modules in the panel (measured 2026-08-20): possible, and not adopted yet

The panel is served over `http://127.0.0.1` by `panel-server.py`, so the reason the report
cannot have cross-file `import` — an opaque `file://` origin refusing a CORS-mode module fetch —
does not apply to it. That was the standing assumption in both directions, and it has now been
put to a browser instead of argued.

**What was measured**, four probes, each declaring the outcome it expected and several expecting
failure, with a `file://` control in the same run reproducing the report's `net::ERR_FAILED` so
that a probe which could only pass was not mistaken for evidence:

- A cross-file `import` **works** over this origin, against the panel server's exact response
  profile (`Content-Type` + charset, `Content-Length`, `Cache-Control: no-store`, no CORS header,
  Host check), both from an external module script and from an inline one.
- The browser is not what blocks it. The **real** server has no static route at all: a module
  fetch of `/ui/panel.js` answers 403 without the session token and 404 with it, and `/api/state`
  cannot double as a module because module scripts are strictly MIME-checked.
- A **relative specifier inherits the path but never the `?t=` query**, so a token-guarded module
  graph must either be open (host-check only — now the only route that would leave unguarded,
  since `/` is token-guarded the same way `/api/*` is) or chain the credential through
  `import.meta.url`. Both were confirmed working at the time of this measurement, when `/` was
  still host-check only.
- The panel's script is still a **classic** `<script>`, not `type="module"` like the report's. It
  boots unchanged as a module — measured by rewriting only the response body through route
  interception, so no tracked file was touched and every `/api` call still went to the real
  server — and the change removes every top-level `function` declaration from `window`.

**Not adopted, and the reason is not the effort.** Adopting it is behaviour change: a static
route, and a new home for the `__*__` placeholders substituted into the script text. Neither can
ride in a commit whose whole safety argument is that the assembled page is byte-identical, which
is what made the cut into `ui/panel/` provably behaviour-free. So the order is: cut first (done),
then decide the route.

**What the decision will actually cost, stated now rather than discovered during it.** Most of
`test__panel_page.py`'s literal `UI_HTML` pins have their literal in the panel's script, so they
stop seeing the code the moment it leaves the page — count them with
`python3 tools/count-ui-pins.py` and the JS-bearing share with a one-off scan of the suite against
the parts. That is not an edit budget; it changes what those pins ASSERT, from "the page contains"
to "a file contains", and the browser gate becomes the only thing left proving the page loads what
it claims. Worse, the negative (`not in`) pins mostly name text that is absent from the script
today, so they stay green whether or not the script is in the page at all — they cannot detect it
leaving. Any adoption has to convert those deliberately, not discover them going quietly green.

**Revisit trigger:** the placeholder question gets an answer that does not need a route — for
instance the panel already serving its per-request values from an endpoint the page reads — or the
one-scope collision hazard actually bites again (the `findingsBox` near-miss is the recorded one).
The `type="module"` half needs no trigger at all: it is available now, costs a route nothing, and
is held back only by wanting the cut reviewed on its own.

### Documentation split by audience (decided 2026-08-23): a landing page that hands off, one page per audience, and a lint that holds the hand-off

The reference documents in this repository had become a wall for two different readers
at once — a new user and a second contributor — and the symptom was not their length.
It was that **the first-run path existed twice**: once in the root `README.md` as a
command list, and once in `plugins/audit/README.md` under its own `## Quick start`,
which a reader reaches only after the TL;DR, the enforcement tables, the command
reference, the requirements and the install notes. Two copies of a first-run path is
one copy and one lie, and the second copy was behind the wall it was supposed to spare
you.

**The cut is by audience, and each document now has one job:**

- `README.md` — the pitch. What is enforced versus what is merely followed, the demo,
  install, and one link per audience. No procedure.
- `QUICKSTART.md` — a new user's first session: install, the read-only `/audit:doctor`
  check, a first look at past spend, one audited task, one report. Nothing else, ever.
- `COMPATIBILITY.md` — what a version number promises about the manifest and the
  config file the user owns, and where the promise stops.
- `plugins/audit/README.md` — the deep product reference, for a reader who is already
  running it. It now says so in its first screen.
- This file — the contributor's first stop, opening on *Your first change*, which
  carries the reading order.
- `PLUGIN-BUILD-GUIDE.md` — the architecture, reached from that reading order.

**A lead section inside `README.md` was rejected, and not on effort.** A landing page's
job is to make someone want the thing; a first-run path's job is to get them working.
Kept in one page those two compete, and the path is what loses — every new command
appends a line and nothing says it should not, which is exactly how the list there grew
past first success into a tour. A separate page can be held to *install, one task, one
report* because that is its entire scope, and the failure mode is legible on the page
itself rather than buried in a section of a longer one.

**The first look at past spend was added to `QUICKSTART.md` later, and it amends the
page's scope rather than breaking it.** `/audit:usage --backfill` runs no agent and no
analysis, costs one ordinary turn, and leaves only a self-ignoring ledger in the working
tree, and it answers the question a first-time user asks before they will spend anything
on a plan: what has this repository already cost me? That answer needs no manifest, so
it belongs before `/audit:init` rather than behind it, and it sits after `/audit:doctor`
so the read-only check still runs before anything is written. The root `README.md`
points at that step instead of carrying its own copy, because a first-run step in two
places is the duplication this entry exists to remove.

**A reading order alone was rejected for the user and adopted for the contributor**,
because the two readers want different things from the wall. A reading order tells you
which wall to climb; it does not shorten the climb. A new user does not want to climb
any of it — they want their first success — so they get a page instead. A contributor
*is* going to read the reference documents; the walls are the product for them, and
what they were missing was the order.

**`PLUGIN-BUILD-GUIDE.md` was not cut, and the reason is mechanical.** Its own lints
locate sections with a bare text search on literal headings, with no line anchor, and
the guide's path is hardcoded. A reading-order pointer at the top that quoted one of
those headings verbatim would silently retarget the extractor and make every module
under `hooks/` and `scripts/` a finding — the pointer would look like documentation and
behave like a rename. So the guide is reached by name from the reading order above and
is otherwise untouched.

**The split owed a check, and here is the argument.** Nothing in this tree enumerated
the root-level documents, nothing counted them, and nothing asserted that one is linked
from anywhere; there was no Markdown link checker at all. So a split that adds pages
adds pages whose discoverability is held by a human habit — and the whole point of the
split is that a reader's path to first success is short, which is a property of the
link graph. A link check was therefore written *with* the split rather than after it,
while the graph was still clean, reporting both directions: a root document nothing
links to, and a link that points at a path which is not there. It was retired with the
other lints whose measured catch was nothing, so the link graph is held by authors
again.

**Revisit trigger, on the user side:** when `QUICKSTART.md` stops being a path and
starts being a reference — when it explains a config key, offers a second way to do a
step, or when a step a first run actually needs is missing from it. Both are read off
the page. Deliberately **not** a length: a document can double in lines and still be
one path, or stay short and carry two, and a line budget is exactly the kind of proxy
the reversals above are about.

**Revisit trigger, on the contributor side:** when a question a contributor hits in
their first hour is answered in none of the reading order's stops, or is answered in
two of them differently. Both are observable the next time someone new lands here,
which is what makes this able to fire at all.

### Claude Code's own cost instead of the price table (evaluated 2026-10-06, CLI 2.1.291): keep the table

The question was whether the cost Claude Code reports itself could replace the price
table in `hooks/_config.py`, so the plugin would stop carrying rates that go stale.
The answer is no, for one reason that is about grain rather than accuracy: **every
native source found is per session and per model, and per-task attribution needs cost
per subagent.** A session total cannot be split across the tasks its subagents ran.

What each source turned out to be, on the CLI version above:

- **`claude -p --output-format json`** prints `total_cost_usd` and a `modelUsage` map
  whose entries carry `costUSD` and a `costBasis`. Both are keyed by model, never by
  agent: the run below spawned one subagent on the same model as the main agent, and
  `modelUsage` held a single entry covering both. The same object carries
  `subagent_stats`, which counts subagents by type and carries no cost.
- **The transcript** gains one `cost-state` row at session end, with `totalCostUSD`
  and the same per-model `modelUsage`. No `assistant` entry carries a cost field, in
  the main transcript or in a subagent's, so the file `meter-usage.py` tails has no
  per-message cost to read.
- **OpenTelemetry.** Neither `claude --help` nor `claude -p --help` names
  `CLAUDE_CODE_ENABLE_TELEMETRY`, `OTEL_METRICS_EXPORTER` or the
  `claude_code.cost.usage` metric; the strings occur only inside the binary. With the
  console exporter enabled, the run below printed nothing on stderr and nothing on
  stdout beyond the result JSON, so **the metric and its `agent.name` attribute were
  not observed** on this run. That is a gap in the measurement, not evidence that the
  attribute is absent.

**The measurement**, taken once on 2026-10-06 against a scratch repository holding one
text file, with a `summarizer` subagent (tools: `Read`, model: haiku) defined through
`--agents`, a settings file allowing only `Read`, `Task` and `Agent` and setting the
three telemetry variables above, and no permission bypass. The session was
`claude -p "<ask the summarizer to summarise notes.txt>" --model haiku
--max-budget-usd 0.50 --max-turns 8 --output-format json --settings <file> --agents
'<the summarizer>'`; the ledger side was this tree's `meter-usage.py` fed a hook
payload naming that session's `transcript_path`, `session_id` and `cwd` on stdin, with
`CLAUDE_PROJECT_DIR` set to the scratch repository and `usage.ledgerDir` pointed at an
empty directory. This is a measurement to repeat by hand, not a gate, which is why it
is written as prose rather than as a block to run.

That day the native `total_cost_usd` read 0.042306 USD and the ledger rows summed to
0.040881 USD, with the subagent on a row of its own (`agentType: summarizer`) that
no native source could have produced. **The prices agreed:** input, cache-read and
one-hour cache-write tokens matched exactly between `modelUsage` and the ledger, and
the table's haiku rates applied to `modelUsage`'s token counts reproduce the native
figure to the microdollar. **The whole difference was output tokens the ledger did
not count.** A subagent transcript writes each message twice under one message id —
first a streaming partial with a near-zero `output_tokens` and no `stop_reason`, then
the final entry — and the ledger of that day kept the first entry it saw per id.
The main transcript's duplicate entries carried equal counts, so only the subagent
row lost tokens. That miscount was a ledger defect and is history now: a streaming
partial's counts are held as provisional per message id, and the final entry adds
whatever it carries beyond them (`_scan_file` in `scripts/usage/usage_ledger.py`,
where `pending` holds the provisional count).
It was never a reason to adopt native cost: it was found *by* comparing against the
native total.

**Decided:** keep the price table and the ledger's own arithmetic as the source of
per-task cost. The native session total is a reconciliation check — the ledger's sum
for a session should match it, and a mismatch is either a stale rate or a counting
defect, as above.

**Revisit trigger:** a native source that reports cost per subagent — an agent-keyed
cost in the `-p` result JSON or the transcript's `cost-state` row, or
`claude_code.cost.usage` observed carrying `agent.name` in a run you can read back.
Any of those would let per-task attribution ride on Claude Code's own figure, and
the table could shrink to a fallback. Re-check on the next CLI version that changes
the shape of `modelUsage` or `cost-state`.

### Optional modules take fixes only (decided 2026-10-06): no new UI shape pins, no new prose lints

The surface that must be maintained grows through discretionary work — a feature nobody
asked for still has to keep passing every gate forever. The decision is (a), (b) and (c) below.

**(a) Fixes only, until a user asks.** The panel, the usage views, the ADO connector, the
demo and the theme editor take bug fixes but no new features by default. Exceptions named
up front rather than discovered later: the cost-truth work in the usage views, the
panel's state-truth fixes, and an ADO feature a real user requests. "A real user
requests it" is the bar for every other optional module too — the cost-truth work, the
state-truth fixes and the requested ADO feature are already past that bar, not a license
to add more without it.

**(b) No new UI shape pins.** `tests/` already carries byte-level substring
pins against the assembled report and panel (counted by `tools/count-ui-pins.py`); that
count is the budget and it does not grow. When a UI part changes, the pin that used to
guard it moves to a `vitest` unit test or a browser behaviour check instead of being
joined by a new one — the shape-pin style stays frozen at today's inventory rather than
being the default for new coverage.

**(c) No new lints over prose or repository numbers.** `_output.prose_number_claims()` and
`_deps.doc_prose_numbers()` stay as they are; a false claim in a README, a comment or a
doc gets no new mechanical guard. The consequence, stated rather than hidden: such a claim
is caught by review at release time, not by CI on every commit — the same tier the
Decision record above already applies to `COMPATIBILITY.md`'s unlisted promises.

**Revisit trigger for (a):** a user report that an optional module is blocking their work
on it, observed in an issue or a support thread — never a count of how long a module has
sat unchanged.

**Revisit trigger for (b):** a UI defect that a behaviour check could not have caught but
a new shape pin would have, found after the fact — not the pin count drifting from
whatever it is today.

**Revisit trigger for (c):** a false documentation claim that review missed and a user
acted on, found after release — not the number of prose claims in the tree.
