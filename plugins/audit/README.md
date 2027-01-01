# audit — a Claude Code plugin

[![ci](https://github.com/AleksandarBisevac/claude-plugins/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/AleksandarBisevac/claude-plugins/actions/workflows/ci.yml)
[![license MIT](https://img.shields.io/badge/license-MIT-blue)](../../LICENSE)
[![zero dependencies](https://img.shields.io/badge/dependencies-0-blue)](../../CONTRIBUTING.md#hard-rules)

A **manifest-driven, model-aware, test-driven** audit/fix pipeline for any repo — with
task + bug tracking, multi-agent manifest generation, and guard hooks (plan-first,
secret-safety, token-logging, capability policy, TDD nudge). The pipeline logic is generic; everything
project-specific is supplied by a small per-repo config file.

> **This is the reference, not the introduction.** If you have not run it yet, read
> [QUICKSTART.md](../../QUICKSTART.md) instead — install to a rendered report, one
> page. Come back here for a specific command, a config key or a guarantee;
> [COMPATIBILITY.md](../../COMPATIBILITY.md) is what an upgrade promises about the
> files you own.

What a coding agent cannot already do, in one sentence each: hold a plan open that
a tool refuses to let you step outside of; keep an evidence record that survives
the chat that made it; and fire a guard on what a tool call *does* rather than on
how the command was spelled. Every one of those needs the manifest below, which is
why the parts that need one are exactly what a guards-only package would have
shipped without.

It governs **one repository per manifest, deliberately** —
[COMPATIBILITY.md](../../COMPATIBILITY.md) names what that leaves out.

## See it

The **[live demo](https://aleksandarbisevac.github.io/claude-plugins/)** is a real report you can
click through — search, phase/task filters, expand a phase, **Save as PDF**, and a **light/dark
toggle** (it follows your OS by default). It's **responsive**, too: on phones and tablets the wide
tables scroll inside their own frame ([mobile](../../docs/screenshots/mobile.png)). The
[`examples/`](../../examples/) folder holds the manifest behind it.

| Overview | Expand a phase | Filter by status | More filters (area + model + dates) | Dark mode |
|---|---|---|---|---|
| [![overview](../../docs/screenshots/overview.png)](../../docs/screenshots/overview.png) | [![expanded](../../docs/screenshots/expanded.png)](../../docs/screenshots/expanded.png) | [![filtered](../../docs/screenshots/filtered.png)](../../docs/screenshots/filtered.png) | [![more filters](../../docs/screenshots/filters.png)](../../docs/screenshots/filters.png) | [![dark mode](../../docs/screenshots/dark.png)](../../docs/screenshots/dark.png) |

Filters are the report's, not a viewer's: text, phase status, **area** tags, per-task **model**
and a **worked-between** date range whose 7/30-day presets count back from the last day the plan
recorded work — not from today, so a finished plan does not present three empty windows. A
filtered view is a link (the state rides in the `#!` fragment), a collapsed phase says how many
of its tasks matched, and nothing auto-expands. **Save as PDF** prints A4 in either orientation.

## Control panel

`/audit:panel` opens a local, **on-demand** browser UI (an ephemeral Python-stdlib server) to
manage the plugin without hand-editing JSON. It's an **open / stop / status** trio backed by a
per-project pidfile, so a running panel is always discoverable and stoppable — never a stray
background process. Beside your config it leaves `.claude/audit-panel.json`, the pidfile, which
also records the plugin build that assembled the page, and `.claude/audit-panel.log`, the
detached launch's stderr, emptied by the server once it is actually listening — so a launch that
never got up leaves a reason `status` can print instead of looking exactly like one that was
started and stopped — the panel gitignores both with a targeted rule. It also leaves
`.claude/state/panel-openstate.json`, a count of how many times this project's panel has ever
been opened and read back by `/audit:doctor`, inside a directory that ignores itself rather than
needing a rule of its own:

- **`/audit:panel`** — open it (prints the `http://127.0.0.1:<port>/…` URL and opens your browser)
- **`/audit:panel stop`** — stop it · **`/audit:panel status`** — check if it's running
- In a terminal you can also run it in the foreground (`Ctrl-C` to stop); in a Node repo
  `npm run panel` / `npm run panel:stop` is the shortcut.

Its **Settings** tab is a form over the whole of `.claude/audit.config.json` — paths & gate,
write guards, TDD reminder, usage & pricing, audit trail — schema-validated, every field named by what it
does with its JSON key and an ⓘ hint beside it, and every field left empty simply absent from
the file. It also **wires composition** — `meta.reviewSkill`, per-task `skills`/`model`, per-phase review
model, `meta.buildCommands` — from **an autocomplete populated by the skills & agents actually
available** in this repo + `~/.claude/` + installed plugins. The model fields get the same
treatment with their **sources named**: models the manifest already uses, models the rate
table prices, and models **the token ledger has actually seen** — that last one is what a
typo'd manifest model looks like from the other side. Every autocomplete searches
descriptions as well as names, and a long result list says `…N more — keep typing` instead
of cutting off silently. Same Slate & Teal look, light/dark,
responsive. It writes only config + composition fields (never structural manifest CRUD, and never
while a `/audit` run holds the lock), validating before each atomic save. Plan & models is a
**compact, collapsible, filterable table** (search · phase-status · "needs skills" · expand-all)
that scales to hundreds of tasks — phases are collapsed by default; expand only what you touch.

Neither tab writes anything without showing you what: **Save opens a dialog listing every
change** (`P1.2 · model · sonnet → opus`) plus any phase running elsewhere right now, **Discard**
says how much work it would throw away, closing the tab with unsaved edits asks first, and the
server recomputes that list against the file it is about to write and sends it back — so a
manifest a second tab or an `/audit` run moved under you is reported rather than papered over.
The topbar names the identity a write is recorded under (`viewing as …`, resolved exactly as the
token ledger resolves a spender — see `usage.authorMode`), and Usage's **my spend** chip filters
on that same name. A save's outcome has a lifecycle to match its weight: a landed save says
**✓ saved** and dissolves five seconds later, while a refused save stays up — bold title, the
findings that refused it, its own dismiss × — until you close it or fix it; a refusal must
outlive a glance away.

The panel is also **live without being a distraction**: a fingerprint of the manifest, its
shards, the config and the ledger rides on the poll the panel already runs, so when the files
move on disk — an `/audit` run, a second tab, your editor — clean views re-render themselves
within a few seconds. A form holding **unsaved edits is left exactly as it is** and gets a
persistent notice instead: Save is still checked against the file as it is on disk (the confirm
dialog's echo), and Discard reloads what is really there. Refreshes hold while any dialog is
open.

| Settings | Plan & models (compact/collapsible) | Plan & models expanded | Save shows every change | Dark |
|---|---|---|---|---|
| [![panel guards](../../docs/screenshots/panel-guards.png)](../../docs/screenshots/panel-guards.png) | [![panel composition](../../docs/screenshots/panel-composition.png)](../../docs/screenshots/panel-composition.png) | [![panel composition expanded](../../docs/screenshots/panel-composition-expanded.png)](../../docs/screenshots/panel-composition-expanded.png) | [![the confirm dialog listing three changes](../../docs/screenshots/panel-confirm.png)](../../docs/screenshots/panel-confirm.png) | [![panel dark](../../docs/screenshots/panel-dark.png)](../../docs/screenshots/panel-dark.png) |

The **Overview** tab is a live validation + progress rollup you can steer by — status strips that
are both legend and filter, search, sort, group-by-area, each phase row carrying its desired
outcome and opening that phase in Plan & models, and a *Ready now* card with the `/audit:run <id>`
to copy — plus a **Plan gate** card: the tier in force, where it came from (`planGate`, legacy
`enforce`, or the graded ladder), whether a bypass is armed right now, and the latest
[gate events](#installing-arms-global-hooks) as they land — and the Plan & models tab lists the
**building blocks it discovered** (skills · agents · MCP servers, from this repo + `~/.claude/` +
installed plugins) — the names that feed the autocomplete. The **Usage** tab is the token ledger
with the filters on top of it (see [Token usage](#token-usage)) — and its filters **persist**:
the state rides in the URL fragment (`#/usage!au=…`), so a filtered view is a share link the
way the report's is, and it is remembered per repo across reopens; clearing the filters clears
both. All of it scales, and all of it
works on a phone — the shots below are a 50-phase × 1000-task manifest, and the last one is that
same panel at 390px:

| Overview (live rollup) | Discovered building blocks | Usage (filters, sparklines, CSV) | On a phone |
|---|---|---|---|
| [![panel overview](../../docs/screenshots/panel-overview.png)](../../docs/screenshots/panel-overview.png) | [![panel building blocks](../../docs/screenshots/panel-blocks.png)](../../docs/screenshots/panel-blocks.png) | [![panel usage](../../docs/screenshots/panel-usage.png)](../../docs/screenshots/panel-usage.png) | [![the panel at 390px](../../docs/screenshots/panel-mobile.png)](../../docs/screenshots/panel-mobile.png) |

The **Policy** tab is the switchboard over [the capability policy](#capability-policy--policy): one row
per skill, subagent and MCP server this project can reach, each carrying the verdict the guard
hook would give it *and the reason it gives it* — resolved by the same function the hook calls, so
the preview cannot disagree with the enforcement. Audit's own components are shown locked, because
the panel refuses to write a policy denying them; a column per area says which areas are **live**
(their rules apply) and which are dormant; and the line above the table says whether the policy is
inert, enforcing, or *active but never seen to run here* — which is what a Claude Code version
that does not dispatch these matchers looks like, and the one thing a page full of denials must
not paper over.

| Policy (verdicts, with the reason each one holds) |
|---|
| [![the policy switchboard](../../docs/screenshots/panel-policy.png)](../../docs/screenshots/panel-policy.png) |

The **Proposals** tab is where parked phases live. `/audit:init` can synthesize a plan and
park all of it — nothing starts until you say so — and this is the surface that shows what is
waiting. Each proposal opens to what it would add: the phase, its tasks, the benefit, and any
open questions it left behind. **Materialize** writes that phase and its tasks into the plan
after showing you exactly what the write pulls in, including any proposal it depends on.
**Drop** archives one with a reason, and the reason is required: a dropped proposal is history
rather than a deletion, so a later reader can find why the work was declined — and **Revive**
puts it back with that history intact.

Every action here runs the same script `/audit:propose` runs, so the dependency closure, the
index lock and the revalidation happen in one place rather than twice.

| Proposals (parked phases, and what happens to them) |
|---|
| [![parked proposals](../../docs/screenshots/panel-proposals.png)](../../docs/screenshots/panel-proposals.png) |

The **Appearance** tab edits the look — of the panel *and* of every report rendered afterwards,
because the two share one token layer. A theme is that layer as **data**: token values in a
[DTCG](https://www.designtokens.org/tr/drafts/format/)-shaped JSON file, compiled into the
stylesheet when a page is served. The CSS itself is never stored and never uploaded, and a theme
can set values and nothing else — no rule, no `url()`, no `@import` — because a report is a file
that gets emailed and published. Colours are edited in **light/dark pairs, side by side** (a
colour set in one theme only vanishes in the other, and the sheet's own parity lint refuses it),
the column you are currently viewing is marked *previewing* and repaints as you type — the panel
IS the preview — and contrast is measured and **warned** about, never refused: your theme, your
readers. The chart palette opens behind a deliberate unlock, since it is validated for
colour-vision deficiency against these very surfaces. There are three ways back, and they are
different things: **revert** one row, **undo** one step (the trail rides the file, so it survives
a reload), or **reset**, which removes the theme file rather than writing one that happens to
equal the default. Export hands over a `.json` to send someone (or a one-way `.css` to read);
import takes only the `.json`, validated token by token.

Beyond colours: **density** is one multiplier over the eight-step spacing scale (compact ·
comfortable · spacious — type follows at a third of it, because a compact panel wants tighter
air rather than smaller words), the **shell metrics** (`--nav-w`, `--shell-gap`) are ordinary
tokens, and each view's **card order** is a list you move with ↑↓ — a card the theme never
heard of keeps its place, so a theme written today cannot hide a card added later. Both are
previewed live, on the tab they are about.

Where it lives, first hit wins: `.claude/audit.theme.json` in the project (committed, so a team
shares one look through git) → `~/.claude/audit.theme.json` (yours, everywhere) → the built-in
Slate & Teal. `ui.theme` in the config overrides the search with a preset name or a path.
**Save as…** keeps the current look under a name in `.claude/themes/<name>.json` *and* wears it;
the **theme** menu lists the built-in plus everything saved there, and switching is a one-key
config edit that leaves every file where it is. The default theme is read *out of* the shipped
stylesheet and compiles back to it byte for byte — so installing this changes nothing on screen
until you change a token.

| Appearance (tokens, light and dark together, live) |
|---|
| [![the appearance tab](../../docs/screenshots/panel-appearance.png)](../../docs/screenshots/panel-appearance.png) |

Every ⓘ in the panel — and the **Help** button in the topbar — opens the **help drawer**: the
field's dotted path, what it accepts, the default the hooks really fall back to, and the concept
page behind it, read against the form rather than instead of it. All of it is
[served by the panel itself](#asking-it-how-it-works), and none of it costs a token.

| Help drawer (schema words, the real default, the page behind it) |
|---|
| [![the help drawer](../../docs/screenshots/panel-help.png)](../../docs/screenshots/panel-help.png) |

## What you get

- **Commands** — one `/audit:<verb>` per action: running phases and tasks from a JSON
  manifest (per-task model + skills subagents, TDD/regression/gate-only test discipline,
  branch-per-phase git flow, gated phase sign-off), generating that manifest, tracking
  tasks and bugs, the report, the control panel, token usage and the setup diagnosis.
  [Commands](#commands) is the one list — every verb, its arguments and what it does —
  so it is not repeated here.
- **CI without Claude** — `scripts/status/audit-status.py --json | --gate` turns the manifest into
  a pipeline gate (fails on validator findings, open high-severity bugs, blocked tasks —
  tunable via `--fail-on`, which also carries the test-evidence conditions
  `failing-tests` and `no-test-evidence`, and `stranded-skills` for a plan naming a
  skill a clone would not load); see `docs/examples/azure-pipelines.yml`.
- **Pinned-tool agents** (`agents/`) — the plugin ships its own agent definitions instead of
  free-form ones: `audit-explorer` is **mechanically read-only** (no Edit/Write/
  Bash in its tool list — not a prompt request, a hard boundary), and `audit-reviewer` can
  analyze but cannot edit; the reviewer runs as a headless session started from its definition,
  and a task's writer is a plain session with no agent definition. `guide`
  is invoked by **you** rather than by the pipeline: it answers questions about the plugin
  from the plugin's own documents, with a citation per claim. See
  [Asking it how it works](#asking-it-how-it-works).
- **Hooks** (all launched via `py-launch.sh`, which resolves `python3` → `python` → `py`;
  the blocking guards fail **loud** — a manual-approval prompt naming which of the causes
  it hit — if no interpreter exists, if one exists and cannot run, or if the hook script is
  not beside the launcher; every hook has a 10 s timeout):
  - `require-plan.py` (PreToolUse + PostToolUse: Edit/Write/MultiEdit/NotebookEdit) —
    non-trivial edits must be planned in the manifest or opted out via a single-use keyword,
    **once there is a plan to check against**: it observes with no plan (one report per
    session), warns with a manifest that holds no phase, denies past the session's free
    file when the plan holds phases and none is running, and denies while a phase runs —
    `/audit:doctor` prints the active tier. A phase runs while it has work in flight — an
    `in_progress` task, or an `in_progress` phase with work left; one that only awaits
    sign-off does not hold it (`planGate` pins any single tier — including `ask`, which holds
    each out-of-plan edit for your approval; legacy `enforce: true` = `planGate: "deny"`).
    Every Bash WRITE form
    in `guard-secrets-read.py` grades identically, so `sed -i`, a `>` redirect and
    `python3 -c` all agree with `Edit` about the same file; the secret checks themselves are
    never graded. A refusal names its true cause —
    the running phase by id, or the config key that pinned the tier — and weighs the two
    ways forward: add a task covering the file (preferred), or the **human** types the
    bypass keyword in their own prompt; an agent reading it is told to ask, not to
    recommend the bypass.
    "Non-trivial" = change magnitude (added lines, chars/200, or removed lines) over the
    threshold, or a second distinct file in a session. The bypass is **transactional**:
    observed before the edit, consumed only after it actually happens — and it expires
    unused after 30 minutes.
  - `detect-plan-skip.py` (UserPromptSubmit) — arms that single-use opt-out when **your**
    prompt contains the bypass keyword (and tells you, naming the 30-minute expiry; hooks
    see only human prompts, which is what makes the keyword the human's and not an
    agent's); arms the **standing high-risk approval** when your prompt contains
    `#approve-high-risk` and revokes it on `#revoke-high-risk` (below); also warns once
    per session when
    `.claude/audit.config.json` is malformed (your custom rules would silently not apply).
  - `drive-without-model.py` (UserPromptSubmit) — on every config, a prompt
    that is exactly `/audit:run <id>` or `/audit:phase <id>` runs the drive's mechanical steps
    itself and ends the turn with no model request when the drive finishes or stops, showing
    its answer. It drives the tree your session stands in, with that tree's settings, and acts
    only on a prompt that names its target: `/audit:next`, whose target would be chosen from
    state the drive itself changes, passes through and runs as it does with no hook. So do a
    step that needs judgement or you, and plan mode. **On Windows the hook does not act at
    all**: no process there can be sent a signal another process can catch, so Esc would end
    only the launcher while the drive and its writers kept spending, and every verb passes
    through until a real run proves a stop there. Any failure of the hook sends the prompt on,
    a hook that cannot start included; `executor.driveWithoutModel: false` turns it off.
  - `guard-secrets-read.py` (PreToolUse: Read/Grep/Bash) — refuses a call naming a
    secret file (`.env`, credentials, signing material) beside a read verb the guard
    lists — the direct tool call, a listed shell read verb, `git show`, `source`,
    `cp`/`mv` — and leaves two classes open: a read that never names the file, and an
    unlisted verb naming it ([SECURITY.md](../../SECURITY.md#known-bypass-classes-accepted-documented)
    — this is name-based, not containment). It also refuses dumping env/token values, and shell writes into source files
    (`sed -i`, `tee`, `>` redirects) that bypass the plan gate. Multi-clause commands are
    judged per clause (a redirect in one clause plus an eval in another is not an
    eval-write), and its verdicts land in the same gate events feed the panel reads.
  - `guard-edits.py` (PreToolUse: edits) — blocks token-logging, project-defined banned
    patterns, edits of the installed plugin's own files, and bypass-state forgery; refuses a
    subagent's or writer/reviewer session's write to the audit config and asks before the main session's.
  - `guard-capabilities.py` (PreToolUse: Skill/Task/Agent/`mcp__*`) — enforces the
    project's **capability policy**: which skills, subagents and MCP tools may be used
    here, optionally scoped to the monorepo areas currently being worked on. Inert
    until a rule is written, and every refusal names the rule that produced it.
    `onViolation` chooses `deny` / `ask` / `warn`. See
    [Capability policy](#capability-policy--policy) — and its four honest limits in
    [SECURITY.md](../../SECURITY.md).
  - `guard-bash-writes.py` (PostToolUse: Bash + edits) — git-status diff check, **non-blocking**
    except in one place: when a shell command modifies a source file that no tool edit and no
    `in_progress` task accounts for, the model is told — in-band — that it just sidestepped
    the plan gate (the statically-undecidable residual of the PreToolUse checks). The one
    exception is the plan gate's deny tier: while a phase runs, the deny tier blocks an
    authored non-source path — a file outside every `in_progress` task's scope that the
    command itself named or alone could have written — with a `block` decision. PostToolUse
    cannot undo the write, so the file is left on disk and the model is told to remove it or
    widen the task. That
    class is **graded like the plan gate**: a repo with no manifest has no plan to be
    outside of, so it stays quiet there unless `enforce`/`planGate` says otherwise. It
    watches **one working tree** — the configured `gitRoot` — and a command that ran in
    another (an agent worktree, say) is told that rather than blamed for what is dirty
    here. Its
    journal and lock classes are not graded — they carry their own evidence.
  - `remind-tdd.py` (PostToolUse: edits) — **non-blocking** nudge when source
    changes with no test touched in the session; throttled, manifest-aware, configurable.
  - `journal-writes.py` (PreToolUse: edits — PostToolUse: edits + Bash) — **with
    `journal.enabled` true**, appends one
    hash-chained row to the **audit trail** for every write to the manifest or to
    `.claude/audit.config.json`, **whatever tool made it**: who, when, what, and the
    state it left behind. Unset — the default — it records an edit tool's write of
    the plan or the config as a light row (who and the state it left, no field
    diff) plus any unsandboxed Bash run, keeps no pre-image of the plan, and the
    plugin's own commands and the panel still write their
    rows; the one call it still judges is a write to the config that turns the key
    off, which it records as the trail's last row. The
    Pre pass caches the file's pre-image so the Post pass can record a **field-level
    diff** (`P2.3: status in_progress->done, completedAt set`) and emit the
    **completion records** (`task.complete`, `task.commit`, `phase.signoff`) —
    hook-emitted only, never appended by hand. Silent, never blocking. It is a hook
    rather than an instruction because a model that forgets to log a change leaves a
    gap indistinguishable from one somebody hid. See [Audit trail](#audit-trail).
  - Stale session state (incl. forgotten armed bypasses) is garbage-collected after 7 days,
    and `meter-usage.py` clears an ended session's state files — and, with
    `journal.enabled` not true, every pre-image file but a running session's copy of the
    config — when the next session starts.
- **`schema/audit-plan.schema.json`** — a JSON Schema (draft 2020-12) for the manifest, so
  editors and CI validate it — plus `scripts/manifest/validate-manifest.py`, a dependency-free
  referential validator (unique ids, dependency **cycles**, reciprocal bug↔task links,
  bidirectional fileIndex, typo warnings; exit 0 valid / 1 findings / 2 unreadable) the
  commands run after every manifest mutation.
- **Audit trail** — `scripts/governance/audit-journal.py`: an append-only, hash-chained record of what
  the plugin's own commands and the panel write to the plan and to the config — and, with
  `journal.enabled` true, of every tool call that writes either — `verify`-able from the CLI, from `/audit:doctor` and
  from CI. **Tamper-evident, not tamper-proof**, and it says so in every place it is
  described. See [Audit trail](#audit-trail).
- **Test evidence** — `scripts/governance/run-test-gate.py --record`: the run of a task's or a
  phase's gate, recorded **in the manifest** as that subject's record, which travels with the
  plan in every commit that carries it, with a disposable pointer on the task or phase naming
  it; a ledger an earlier release committed is still read. **Absent means no run was
  recorded — never "failed"**. See [Test evidence](#test-evidence).
- **`templates/`** — a config example and a starter manifest.
- **`skills/`** — two **thin** skills, `audit-codebase` and `audit-spend`. They exist so that
  "audit this codebase" and "what did that cost" reach the plugin at all: skills auto-trigger
  on what someone types, commands do not. They carry a routing table and name the command file
  to read — no procedure of their own, because two copies of a procedure is one copy and one
  lie. `audit-codebase` also says when **not** to use it: a one-shot look at the working diff
  belongs to `/review`, not to a manifest. See the decision record in `CONTRIBUTING.md`.

## What is enforced and what is followed

The guards are hooks; **the pipeline is a prompt.** Both halves are real and they hold
in different ways, so this section says which is which, rule by rule — the same shape
[SECURITY.md](../../SECURITY.md#fail-modes-by-design) uses for fail-open vs fail-loud,
because it is the same kind of claim.

The sorting question is the one the
[enforcement essay](../../docs/essays/enforcement-over-persuasion.md#the-claim) asks:
**what happens when the model does not comply?** If the answer names a returned
decision, the rule is in the first table. If the answer is "the orchestrator was told
not to", it is in the second — and that table's last column says what would catch a
breach anyway.

There is a third answer, and it is why the first table's last rows say *(after)*: a
rule nothing can refuse in advance can still be **re-derived from evidence afterwards**,
and a breach that cannot pass a gate is enforced even though no hook ever saw it.
`scripts/governance/verify-invariants.py` is that reader. It runs at Phase sign-off
(step 3, before the branch is deleted) and under
`/audit:status --gate --fail-on invariant-breach`, and it answers from git, the phase
shard, the journal, the usage ledger and the evidence record — or says it has no basis,
which is a third verdict rather than a quiet pass.

### Enforced by a hook or a script

Derived from `hooks/hooks.json` (which matcher reaches which hook) and from each hook's
decision core. Fail modes — what happens with no interpreter, and on an internal error —
are the table in [SECURITY.md](../../SECURITY.md#fail-modes-by-design).

| Rule | Mechanism | What happens when it is broken |
|---|---|---|
| A call naming a secret file beside a read verb the guard lists is refused — the `Read`/`Grep` tools, a listed shell read verb, `git show`, `git cat-file`, `source`, a copy-verb, an inline `python3 -c`, a heredoc fed to an interpreter, or an MCP server's own file tool. Two classes stay open: a read that never names the file, and an unlisted verb naming it ([SECURITY.md](../../SECURITY.md#known-bypass-classes-accepted-documented)) | `guard-secrets-read.py` — PreToolUse `Read\|Grep\|Bash\|mcp__.*` | **deny**, at every tier, manifest or not. Reading file *names* is never blocked. An MCP call is judged on the paths its payload names, at any depth, never on the server it was installed under — so a secret file is refused there whatever the operation, creating it included |
| Env values are never dumped (`printenv`, `env`) and token-like variables never echoed | `guard-secrets-read.py` | **deny**, ungraded |
| A **shell** write into a source file that no `in_progress` task covers — `sed -i`, `tee`, `>`/`>>`, heredoc redirects, inline-eval writes | `guard-secrets-read.py` | the plan gate's tier for that file: observe / warn / **ask** / **deny** — the same tier `Edit` would get, so the two channels agree on one file |
| No commit the manifest records is orphaned: force-push (`--force-with-lease` included), `--orphan`, `filter-branch`/`filter-repo`, `rebase`, an `--amend` of a recorded HEAD, `reset --hard <ref>` past a recorded SHA | `guard-history-rewrite.py` — PreToolUse `Bash` | **deny** while any `task.commit` is set; **inert** with none recorded, and `reset --hard` with no ref is always allowed |
| Only the skills, subagents and MCP tools the project's `policy` block permits | `guard-capabilities.py` — PreToolUse `Skill\|Task\|Agent\|mcp__.*` | `policy.onViolation`: **deny** (default) / **ask** / warn (a `systemMessage`, never an `allow`). Inert until a rule is written |
| Auth tokens are never logged via `console.*` / Sentry / `remoteLog` | `guard-edits.py` — PreToolUse `Edit\|Write\|MultiEdit\|NotebookEdit` | **deny**. Prefix-only debug (`token.slice(0, 6)`) is allowed. **Not reached through an MCP server's write tool**, and nothing replaces it: the rule grades the text that will become file bytes, and only an edit tool's fixed schema can name that text — grading every string in an MCP payload would refuse a commit message that quotes the pattern |
| The project's own banned patterns, per path (`guardEdits.customRules`) | `guard-edits.py` | **deny**. Ships empty — the plugin has no hardcoded project rules |
| The model does not edit the installed plugin's own files | `guard-edits.py` — PreToolUse edits **and `mcp__.*`** | **deny**, with a dev-mode exception when the plugin is checked out *inside* the repo. An MCP call naming a path in there is refused **whatever the operation**, as a secret path is one guard over: that directory sits outside the consuming repo, so nothing ordinary reads or writes it |
| The plan-first bypass cannot be armed by an agent | `guard-edits.py` refuses a forged `<stateDir>/plan-bypass-*.json` — through an edit tool, or through an MCP call whose payload carries a write basis; `detect-plan-skip.py` — UserPromptSubmit — arms it only from a submitted prompt | **deny** for the forgery. Hooks see human prompts only, which is what makes the keyword the human's |
| The standing high-risk approval is armed and revoked only by the owner's own prompt | `detect-plan-skip.py` — UserPromptSubmit — reads `#approve-high-risk` / `#revoke-high-risk` off the `prompt` of that payload and nothing else (`_config.owner_prompt`: not a tool result, not a file a payload names, not a subagent's prompt), and journals the prompt's words as a `risk.standing.armed` / `risk.standing.revoked` row; the drive reads only those journal rows, never a state file | **partly checked**. The journal is refused to edit tools, and each commit the approval lets through writes a `risk.standing.used` row naming the task, its scope digest and the arming row. The journal refuses the hook's rows to every other plugin writer, `audit-journal.py append` included, and the drive reads a row only when it carries the hook's writer and the owner kind (`_journal_io.OWNER_EVIDENCE`, `owner_row`). **Not held**: a same-user process can write such a row into the journal file by hand, or run the hook or the journal library with the runner's session marks stripped, and nothing here tells that row from the hook's own - it stays in the committed, attributed chain |
| The audit trail is append-only — no hand edits | `guard-edits.py` | **deny**. Nothing legitimate writes those files with an edit tool, or with an MCP write tool — both are refused. A *read* of a journal file is not: the trail is committed and meant to be read |
| An agent does not rewrite the audit config that governs it | `guard-edits.py` — PreToolUse edits **and `mcp__.*`** (a write basis in the payload), on the file `_config.load` reads, of the project or a linked worktree of it | **deny** to a subagent or a writer/reviewer session, naming `/audit:panel` and a hand edit as the owner's routes; **ask** from the main session. A Read, another file under `.claude/`, or a file merely named like it is untouched. **A shell-form write is not refused** — recorded by the journal only ([SECURITY.md](../../SECURITY.md#known-bypass-classes-accepted-documented)) |
| A non-trivial edit is covered by an `in_progress` task, or by a live single-use bypass | `require-plan.py` — PreToolUse edits **and `mcp__.*`**, an MCP call decided on the path `_mcp_plan_target` resolves | graded on evidence: it observes with no plan, warns with a manifest holding no phase, **denies** past the free file when the plan holds phases and none runs, and **denies** while a phase runs (`/audit:doctor` prints the active tier). `planGate` pins one tier by hand |
| A manifest or shard write while another **live** session holds the governing lock | `require-plan.py`, reading the lock `scripts/governance/audit-lock.py` wrote | **deny**, naming the holder. An abandoned lock allows, with a notice — [the full verdict table](../../SECURITY.md#the-one-denial-that-is-not-about-the-plan-0270) |
| With `journal.enabled` true, every write to the manifest or the config leaves a hash-chained row — including the derived `task.complete`, `task.commit` and `phase.signoff` rows — **whichever tool made it**, a shell command inside a `Bash` call and an MCP server's write tool included | `journal-writes.py` — PreToolUse and PostToolUse on edits, `Bash` and `mcp__.*` | records; never blocks. It is the **only** writer of those actions, which is why the orchestrator must not append them. The Post pass refreshes the pre-image it just recorded, so the baseline is the manifest as of the last row rather than as of the last edit |
| Token spend is attributed to a phase and a task | `meter-usage.py` — Stop / SubagentStop / SessionEnd | records; never blocks. Ledger rows carry `phaseId`, `taskId` and `model` |
| A shell write that no tool edit and no `in_progress` task accounts for is reported — **where a plan exists**, and **in the one tree the guard watches**, graded on the same evidence as the plan gate | `guard-bash-writes.py` — PostToolUse `Bash` + edits | non-blocking `additionalContext`, except that the deny tier blocks an authored non-source path (a `block` decision naming the file). PostToolUse cannot undo the write — the model is told, in-band, that it sidestepped the gate. With no manifest the class is silent: "no task covers this" is true of every file, so it carries nothing. `enforce`/`planGate` restores it. A command that ran in a **different working tree** is told so instead of being blamed for the watched tree's dirt — to guard a worktree, open its own session there (`/audit:worktree` prints the command). A command that only *walks* into one (`cd <worktree> && …`) is not caught by that notice, because the payload names the session's directory rather than the shell's; there the `cd` is the evidence, and the finding is reported with the authorship claim withdrawn. The same withdrawal covers a peer **agent** of this session — agents share one `session_id` and therefore one state file, so the per-session evidence cannot see them; the payload's `agent_id` is what names the writers inside a session |
| Source changed with no test touched this session | `remind-tdd.py` — PostToolUse edits | non-blocking nudge, throttled and manifest-aware |
| The explorer cannot write or run a shell; the reviewer cannot edit; the executor has no web tools and no nested agents | the `tools:` line in each `agents/*.md` | the capability is **absent from the harness** — not a request in a prompt. On older Claude Code the commands fall back to general subagents, and that absence goes with them |
| A task starts only when it is ready: own `blockedBy` and `dependsOn` and its phase's `blockedBy` satisfied | `scripts/manifest/audit-task.py start`, reading `_status_facts.unmet_refs()` — the answer `/audit:status` prints | exit **2**, nothing written, naming each unmet reference. `--force --reason` starts it anyway and its `task.start` row records `mode: forced`, the reason and the references. A re-start of a running task is the retry and is not refused; an `Edit` of `status` by hand is not refused either |
| `phase.baseRef` is `HEAD` **at phase entry** | `scripts/manifest/audit-task.py start`, which performs phase entry on a phase's first task: it cuts the branch from the resolved parent and records the commit it cut from - or, on a branch `/audit:worktree add` checked out, its fork point | exit **2**, nothing written, when HEAD is off the parent, detached, on a repository with no commit, or the branch name is illegal or taken by a branch the phase does not record. A `baseRef` written by hand is not refused; that it is on the parent is checked afterwards (`base-ref`, below) |
| A referentially broken manifest cannot pass as valid | `scripts/manifest/validate-manifest.py` | exit 0 valid / 1 findings / 2 unreadable. The checker is deterministic; *running it after each write* is the invariant below |
| *(after)* A task commit staged only paths its `files` cover (an entry covers itself and everything under it, with or without a trailing slash), its phase's manifest file and the two records beside it — the journal **and** the filed returns' folder, never the rest of the evidence directory, save rows an earlier release appended to a ledger file there — and **never** the index | `scripts/governance/verify-invariants.py` — `commit-scope` | exit **1**, naming the commit and the path. A recorded SHA git no longer has is `no-basis`, not a pass |
| *(after)* An audit-state commit — the one that keeps a failed run's record where no task commit will — carried the record and none of the work | same — `audit-state-scope` | exit **1**, naming the commit and the path: a file the task owns is implementation reaching git on a run nothing signed off, and the shared index gets its own sentence because it is what parallel phases would conflict on. **Not-applicable** where the journal records no such commit for the phase |
| *(after)* A committed `testEvidence` pointer names a run the repository actually holds | same — `evidence-committed` | exit **1**, naming the subject and the `runId` when neither the subject's own committed record nor a committed older row carries it — read from HEAD, so the question is what a **clone** receives rather than what this working tree happens to have. **Not-applicable** where the evidence directory sits outside the git root and cannot be committed at all |
| *(after)* No `push` reached a remote from the phase branch | same — `branch-history` | exit **1**, naming the remote-tracking ref (and the reflog's `update by push` when it is still there). Only THIS clone is read, which the basis says |
| *(after)* No forced update and no `git stash` touched the phase branch | same — `branch-history` | exit **1**. A force is caught by **ancestry** (the tip moved where the old tip cannot reach), not by matching reflog words. The two standing limits — one clone only, and a DROPPED stash leaving no reflog — are printed in the check's basis, so a `clean` here says what it rests on |
| *(after)* A `risk: "high"` task ran on neither a declared nor a metered `haiku` | same — `high-risk-model` | exit **1** from either source: `task.model` in the shard, or the ledger's `model` for that `taskId`. With no ledger the check reports `partial`, never `clean` |
| *(after)* `phase.baseRef` is on the branch the phase forks from | same — `base-ref` | exit **1** when `baseRef` is not an ancestor of the resolved parent, and when a branch exists with no `baseRef` recorded at all |
| A landing's stamp - the phase's `mergedAt` and its stored `done` - is committed where it was written | `scripts/git/close-phase.py`, committing it through `commit-task-work.py --state` (the index beside the shard when sharded) | the commit lands on the parent - in the main worktree switched to it when the parent was checked out nowhere and that worktree was clean - or, when it was not switched, on the phase branch with the parent fast-forwarded to it; a commit verb's refusal is exit **1**. A stamp in a tree holding any other branch is left and said |
| *(after)* No landed phase's stamp is left as an edit | `scripts/governance/verify-invariants.py` — `landing-committed` | exit **1** when a landed phase's `status` or `mergedAt` in the working tree differs from what HEAD commits, naming the file and both values. Read from the tree it runs in |

### Followed from the driver's steps and the agent prompts

Everything below is an instruction to the model, and none of it is read from reference prose any
more: the step driver (`scripts/governance/drive-phase.py`) prints each rule at the step it
applies to - its `STEPS` table, the "step" anchors below - and each agent reads its own in its
prompt, the bulleted rules the `agents/*.md` anchors below open with.
Every step a stop made, printed by `drive-phase.py next --signal`, carries `stopKind`, one of
`_decide.STOP_KINDS`, for a loop that scripts against the signal; the vocabulary may grow and is
not a compatibility promise.
`_refs.followed_anchor_drift()` fails the build when a row names anything else, or a step that
prints no rule; `tools/measure-context.py --gate` (in the source repository) holds that no pipeline
command makes the main loop read a reference file first. Nothing returns a decision when one of these rules is broken,
so the last column names the evidence that would show it afterwards — and where there is none,
it says so. An invariant with no basis is exactly what this table exists to stop presenting as
a guarantee.

| Invariant | Stated in | What makes it checkable |
|---|---|---|
| A `risk: "high"` task stops for human confirmation before its commit, unless a per-phase confirmation names it or the owner's standing approval is armed | step `decide-high-risk` | **nothing** for the asking — an `AskUserQuestion` that never happened leaves no trace. **Post-hoc** for the two early answers: a `risk.confirmed` row names the tasks it covers, and every commit under the standing approval is a `risk.standing.used` row naming the task, its scope digest and the arming row; `/audit:doctor` prints whether that approval is armed, since when, and how many commits went through it |
| The plan is written only through its verbs, each of which re-runs `validate-manifest.py` and rolls back on a finding, and never edited by hand to get past a refusal | step `stopped` | **partly checked**: `verify-invariants.py`'s `manifest-revalidated` reassembles the manifest at every commit the phase recorded and re-runs the validator on it, and counts the journal rows whose `stateHash` names bytes no commit preserved. A write between two commits, and that the validator ran *at the time*, remain unrecorded |
| `attempts` increments per execution, and `attempts >= maxAttempts` sets `status = "blocked"` and surfaces to the human | step `decide-gate-red` | **post-hoc**, from the shard: `attempts`, `maxAttempts` and `status` are all recorded |
| An infrastructure failure — gates could not run — is measured again (`rerun`) instead of burning a retry | step `decide-gate-red` | **post-hoc**, partly: a `rerun` is a second gate row under one start, a `retry` a second start with its attempt spent - both recorded. Whether the red was the runner's or the work's is the decision itself, and that is recorded nowhere |
| A gate whose run was cancelled before a verdict is launched again with no attempt spent, and once `CANCELLED_BOUND` runs of it in a row were cancelled the drive asks instead of launching it again | step `decide-gate-cancelled` | **post-hoc**, partly: each cancelled run is a record with status `cancelled` and its own launch token, and `attempts` stays as it was. The count itself is on the gate's launch file under `.claude/state/sessions/drive/`, which is not committed |
| A gate run that could not run (`could-not-run`), or timed out on a step that also names a failing check, is never sent to the writer: the drive measures the gate again itself, and once `CANCELLED_BOUND` such runs stand on one start it asks instead | step `decide-gate-unmeasured` | **post-hoc**, partly: each run is a record with its status and the basis of each step that reached no verdict, and each run the drive went past is a `gateUnmeasured` note on the task. Nothing records why the machine starved the run: the record holds the timeouts and its machine line, no load reading |
| A red that names no failing check - a block that did not report, a suite killed at its timeout, a change in the checkout's `.claude/` no suite is named for, a crash out of the project's code before the sweep's summary, a step the gate stopped at its own timeout - is measured again once per writer round: green is a flake, noted; the same shape again goes to the writer (`decide-gate-red-writer`) when the base was green on it, and is asked otherwise | step `decide-gate-unmeasured` | **post-hoc**: the red step carries `unattributed` with the rows that make it, the run the drive measured again is a `gateUnattributed` note and a flake a `gateFlake` note naming both runs, and the base reading is on the red's record |
| A red-first proof whose background child ended with no outcome is launched again with no attempt spent, and once `CANCELLED_BOUND` of them in a row are lost in one writer round at one HEAD the drive asks instead of launching it again | step `decide-proof-lost` | **not recorded**: each loss is a warning on the step's did-line, and the count is on the writer's hand-out under `.claude/state/sessions/drive/`, which is not committed |
| A writer session that ended with no claim to file is resumed (`resume`, no attempt spent), not retried | step `decide-no-executor-return` | **post-hoc**: `resume` leaves `attempts` as it was, a `retry` is a second start with its attempt spent - both visible in the shard |
| Test discipline follows `tests.mode` — `tdd` proves red first, `regression` locks the corrected behaviour, `gate-only` keeps the gate green | step `decide-red-refused` | **partly checked**: the gate run itself is recorded. `run-test-gate.py --record` writes the run as the task's record and points `task.testEvidence` at it, so *that a gate ran for this task, when, and what it answered* is a record — `--fail-on failing-tests` and `--fail-on no-test-evidence` are what read it. **The red-first run is the drive's, not the session's**: on a `tdd` task the drive runs `stamp-verification.py red` in a throwaway tree and puts the helper's block on `task.redFirst`, so a session's own word is not what is recorded. `task.verifiedBy` names the tests added, which stays a claim. See [Test evidence](#test-evidence) |
| The gate that becomes evidence is the orchestrator's own, run through `run-test-gate.py --record` rather than by hand | step `dispatch-gate` | **partly checked**: a run made through the script leaves a record and a pointer, and a `done` task or phase carrying no pointer is what `--fail-on no-test-evidence` names. A gate somebody ran by hand instead leaves no record at all, which reads exactly like a subject nobody gated |
| The writer session does not commit; the drive does | step `decide-writer-committed` | **nothing**: the commit's author is the same either way |
| The main loop starts only the sessions `next` printed - one task at a time in id order at width 1, together only as a wave of disjoint tasks, each in its own tree | step `dispatch-writer`, step `dispatch-wave` | **post-hoc**: two tasks sharing a file with overlapping `startedAt`/`completedAt` windows outside a recorded wave (`wave.start`/`wave.done` rows) |
| A test a task declares in `tests.add` is collected by the runner of its gate, checked before an executor is spent: a definite miss stops at the decision with `widen` or `block`, and a runner that cannot be read prints one line and runs | step `decide-scope-gap` | **post-hoc**: `widen` writes the runner config into the task's `files` and a `task.scope` journal row; a `block` is a recorded status. A miss the reading cannot see (a config it does not parse) is `could not tell` and is not stopped |
| A phase lock held by a live run is never taken over, and an abandoned one only with a human's yes | step `stop-lock` | *taking* it is not enforced; **writing against a live holder is** (first table). `scripts/governance/audit-lock.py status` reports what is held, with the basis per verdict |
| The plan's index lock held by a live run (`audit-task.py` exit 3) is waited out, never taken over or edited around | step `stop-index-lock` | *waiting* is not enforced; **writing against a live holder is** (first table). The driver gives the phase lock back on that stop, so none is left held for `audit-lock.py status` to read as abandoned |
| Sign-off runs in strict order: review → the fix tasks its findings become → the full `phase.testGate` → the invariant check → `/audit:phase signoff` records the verdict (the status itself is derived) | step `decide-triage` | **performed by the driver** on its own path: it runs the phase gate only once the triage is answered `sign-off`, after the fix tasks it added have closed. A gate run by hand before the review is not refused and leaves only a record the sign-off run replaces, so **nothing** records the order kept by hand. The gate step is recorded: sign-off records its own run, so `phase.testEvidence` says the phase's gate ran and what it answered, and a phase that reached `done` with none is what `--fail-on no-test-evidence` names. `phase.review.status` and `phase.summary` record the other outcomes, not the sequence |
| The sign-off merge is `--ff-only` into the resolved parent, never a rebase — and when that parent is not the development branch, the report says the work has not landed there | step `done` | **post-hoc**, from the merge shape and `phase.mergedAt` against the parent branch. That the *report* said so is not recorded |
| The writer session is started with `--task` naming the task id, so metering is per-task | step `dispatch-writer` | **post-hoc**: ledger rows fall back to phase level when the id is absent, so the gap shows in `/audit:usage` |
| Under `review.perTask: phase`, a task's answers are not routed around: work a task committed is not taken off its record before the landing (`reopen` then `cancel`, `move` or a `--no-change` close, or `repair-commits --apply`), the phase return is filed by the phase reviewer and never rewritten, and a phase lands through `close-phase.py` | step `stopped`, step `decide-triage` | **post-hoc, and partly nothing.** The property is asked only of a task that records a commit, and only at sign-off and at `close-phase.py`'s own merge. Work taken off its record leaves commits past `baseRef` that no task records — a group sign-off's accounting lists them (`audit-task.py signoff <P1,P2> --branch <name> --plan`), a single phase's does not. Who filed the phase return is **nothing**: `--role` and `--head` are the caller's word. A rewritten return is **nothing** the verbs see — the plan gate's default `exemptGlobs` holds `docs/audit/**`, and `guard-edits.py` keeps only the journal append-only — though git history shows the file changing after it was filed. A hand or PR merge is stamped by a later `close-phase.py` run without the property asked: **post-hoc**, from `phase.mergedAt` beside a merge commit `close-phase.py` did not make |
| Completion rows are hook-emitted and never appended by hand | step `stopped` | **enforced**: a hand edit of the journal is denied (first table) |

**How a row moves left.** The `post-hoc` rows are the ones worth building for: their
evidence already exists in git, the shard, the journal and the ledger, and what is
missing is the checker that reads it. The rows that carried that mark for a commit's file
list, a plain `push`, a stash, a high-risk task's model and `phase.baseRef` have moved —
`verify-invariants.py` reads them now, and a breach exits 1 at sign-off and under
`--fail-on invariant-breach` — once an `invariants-baseline.json` sits beside the manifest,
a breach it does not hold, for both alike, since both read it through `_invariants`. The ones left here still say `post-hoc` because nothing
reads them yet, and until something does they are policy, not guarantee.

The rows marked **nothing** cannot move at all without recording something that is not
recorded today, and naming them is the point: those are the ones a reader would otherwise
assume were covered. Moving one means adding a record first — not writing a checker that
infers the answer, which would be a verdict with no basis under it.

## Commands

Every action is its own `/audit:<verb>` (there is **no bare `/audit`**). Add `--dry-run` to
`next`/`run`/`phase` to preview without touching anything.

| Command | Arguments | What it does |
|---|---|---|
| `/audit:init` | `[scope/goals — you'll be interviewed for the rest]` | Multi-agent codebase audit that **generates** the manifest: interviews you for scope/dimensions/size, fans out parallel read-only explorers, synthesizes findings, then **presents the proposed phases for approval before writing** — approve to materialize, park everything as proposals, or choose per phase. The entry point every other command consumes. Offers a cheaper first step before any of that spends a token: `scripts/manifest/audit-task.py seed` writes the smallest manifest that validates — one phase, one task, a gate the caller names with `--gate` or an honestly empty one, never a guessed one — where nothing exists yet, and refuses rather than overwriting where something already does (`--no-task` leaves the placeholder task out; `/audit:phase add` creates a missing plan itself, so a first phase needs no seed). It turns the plan gate from **observing** (no manifest to check against) to **advisory** in the one call, with no interview and no invented findings; the phases below are for when there is real work to describe. |
| `/audit:propose` | `list \| materialize <PROP-id>\|--all \| drop <PROP-id>` | Parked-phase lifecycle: `list` what `/audit:init` parked, `materialize` a proposal into a live phase (lossless — the full phase travels in the proposal's payload), `drop` one with a recorded reason. |
| `/audit:status` | `[--gate [--ci-job]] [--fail-on <c1,c2,...>] [--phase <id>] [--view active\|archived\|all] [--json] [--section <key>] [--timeline <id>] [--color auto\|always\|never]` | Read-only rollup — phases, tasks, bugs, and the ready-now list, with per-phase progress and resumable-phase flags. **The table lists the work in hand by default**: `in_progress`, `blocked` and `pending` phases are shown and the finished ones fold into one line saying how many phases and task rows it left out and how to see them (`--view all` is the whole plan, byte for byte as before). A plan whose phases are all finished opens on everything instead, since an empty table answers nothing — the same three views and the same default the HTML report's toggle and the panel's Overview select already use. It matters because the render is printed verbatim, so its length is paid on every call and an archive only grows. **`--phase <id>` and `--view <segment>` scope the human render only** — the totals above the table stay whole-plan, and neither `--gate` nor `--json` is scoped by either, so `--phase P3 --gate` still gates on the whole manifest and `--view active --gate` still trips on a task in a finished phase; `--phase` wins when both are given. **`--section <key>`** (with `--json`) prints one top-level key of that same payload instead of all of it — a projection, never a reshape, so the bare `--json` output is untouched and no key stops being emitted; the orchestrator's budget check reads `--json --section usage` rather than carrying the whole rollup to reach one array. A key the payload does not have is a usage error naming the ones it has, because `null` cannot tell "metering is off" apart from "nothing was recorded". **`--timeline <id>`** prints where a task's or a phase's wall time went, step by step, with an `unattributed` row for the part of the window no stage covers, so the rows add up to the window; a human render, refused beside `--json`, `--gate` and `--short`. No locks, no mutations. |
| `/audit:next` | `[--dry-run]` | Execute the next ready task (by phase order, then task id), then report what's ready next. `--dry-run` previews the choice without mutating. |
| `/audit:run` | `<taskId> [--dry-run]` | Execute exactly one task by id (a phase id is refused with one line naming `/audit:phase <id>` and the tasks it would run, in waves when `executor.waveWidth` is above 1, one at a time otherwise), with status guards (offers reopen if `done`, attempt-reset if `blocked`, warns if `in_progress`) and unmet-blocker checks. Reopening a bugfix task reopens its linked bug. |
| `/audit:phase` | `<phaseId> [--dry-run] [--confirm-high-risk "<your words>"] \| add "<title>" --outcome "<what success is>" [--park] [--id <P7>] [--description TEXT] [--area a,b] [--gate <entry>] [--gate-clear] [--blocked-by id,id] [--review-skill NAME] [--parent-branch NAME] \| retarget <phaseId> [--gate <entry>] [--gate-clear] [--gate-set <entry> ...] [--gate-drop <entry>] [--area a,b] [--outcome TEXT] [--description TEXT] [--rename TITLE] [--parent-branch NAME] \| priority <phaseId> <tier> [--force] \| priority <phaseId> --clear \| cancel <phaseId> --reason "<why>" \| signoff <phaseId[,phaseId...]> --verdict VERDICT --summary TEXT [--review-outcome TEXT] [--no-evidence-reason TEXT] [--accept-open ID=REASON] [--carried ID=ID] [--branch NAME] [--plan] [--bind] [--accept SHA --reason TEXT] \| settle` | Everything a phase has done to it. **A bare `<phaseId>` runs it** — execute every ready task **one at a time, in id order** (or, with `executor.waveWidth` above 1, as waves of disjoint tasks) until none remain, then phase sign-off (phase review + test gate + optional runtime boot + merge). Serial is the default, not a limit of the plan: each task's gate is recorded while no other executor edits the tree it is measured in, so the measurement is of that task's work alone — and so a wide phase's wall clock grows with its task count; `--dry-run` previews the plan and mutates nothing. **`priority`** says which phase to reach for first among the work that is **already ready** — it never makes an unready task ready and never skips a dependency, so a pinned phase that is still waiting is skipped and `/audit:status` says so. Tier 1 is unique (a second holder is refused **by name**, or written anyway with `--force`, in which case the first in manifest order wins); `--clear` unpins. **`cancel`** closes a phase as **terminal but not done**, cascading to the work still open inside it and recording the reason, the moment and a `phase.cancel` journal row; an id that resolves to a task is refused, pointing at `/audit:task cancel`. **`add`** puts one more phase into a plan — or, on a repo with no plan, creates it with that phase as `P1` and no placeholder task — the verb nothing had: `/audit:init` writes a whole plan, `/audit:propose materialize` moves a parked one, and `/audit:task add` needs the phase to be there. Phases are minted on the development branch: on a phase branch it still writes, but the first time on that branch it warns and names **`--park`**, which writes the same phase as a parked proposal (`PROP-<n>-<suffix>`) to materialize after the branch merges. It continues the `P<n>` sequence over live **and** parked-proposal ids, initializes the whole new-phase template, appends the phase last, and in the sharded layout writes its new shard **and** the index stub pointing at it; `--outcome` is required (a phase whose success cannot be stated in a line is one sign-off cannot address) and the gate comes from `--gate`, from `--gate-clear` (the EMPTY gate, chosen deliberately) or from `meta.buildCommands`, with the report saying which. **`retarget`** corrects a phase that already exists — its gate, area, desired outcome, description or title. **The title is `--rename`, not `--title`**, because this verb's positional slot is already called `title` and carries the phase id; and a rename is refused once the phase is on a branch, because `_branch.slugify` turns the title into the branch's `{slug}` and the readers of that name part company afterwards — `close-phase.py` and `manage-worktrees.py` prefer the recorded `phase.branch` while `resolve-branch.py` composes from the title unconditionally, so a renamed phase in flight would have two names and no reader agreeing on which. `/audit:init` and `/audit:sync pull sprint` synthesize a phase and CHOOSE its `testGate`, and until this verb existed that choice was unreachable: an imported phase given `testGate: ["lint"]` on a repo where `lint` runs a Python pre-commit suite, over tasks touching only JSON and Markdown, could not pass its own sign-off, and every route out was outside the plugin. **`--gate-clear` is the load-bearing half** — `--gate` replaces, so without it there is no spelling for the EMPTY gate, which is a designed state rather than a hole (sign-off then rests on review alone). **`add` takes it too** — and did not until this was fixed: the flag sat on the shared parser, so `add-phase --gate-clear` was accepted, ignored, and the new phase inherited `meta.buildCommands` while the caller was told it had worked. It was the third verb of that exact shape. A done or cancelled phase is refused: its sign-off was given against the gate it had. **`signoff`** records the verdict a phase's `done` is derived from and stores the status it derives; every review finding still open must be given a disposition first — `--accept-open <findingId>="<reason>"` leaves it open on the human's recorded reason, `--carried <findingId>=<bug or task id>` names what now holds it — and a finding fixed through `add --fixes` is recorded as fixed by the task's own `done`, so the sign-off refuses a finding that is neither; a `passed` verdict needs a current recorded gate run or `--no-evidence-reason`; **`signoff P1,P2 --branch <name>`** signs off a group of phases built on one branch together — `--plan` prints the bind, the review scoped by the tasks' commits, one gate run owning every member's files, one invariants run and a `close-phase.py --branch` per phase, and the record writes every member in one write, all or nothing; **`settle`** stores every derived phase and bug value a plan carries stale — the command `validate-manifest`'s warning names. `add`, `retarget`, `priority`, `cancel`, `signoff` and `settle` are the reserved first tokens — any other first token is a phase id. **`--confirm-high-risk "<your words>"`** answers the run's high-risk gate **before** it starts, for an operator who will not be at the keyboard when a `risk: "high"` task reaches its commit: the words go into a `risk.confirmed` journal row unchanged, and the command prints the **task ids** the answer covers — this phase, `risk: "high"`, open work only, as the manifest stands at that moment. A high-risk task that is not on that printed list still stops and asks, including one that became high-risk afterwards, because an answer covering whatever appears next is the gate deleted rather than answered. A phase with no open high-risk task is refused rather than recorded as an empty row, and a journal that is off means there is no pre-given answer at all. **The standing approval** is the other early answer, and the default way of working: type `#approve-high-risk` in your **own** prompt and a high-risk task the per-phase list does not cover commits without asking, each one writing a `risk.standing.used` row with the task id and its scope digest, until you type `#revoke-high-risk`. Only the prompt hook arms it — no command, no file, no agent — and `--confirm-high-risk` keeps working unchanged beside it. |
| `/audit:review` | `<phaseId> [--full]` | Re-run **just** the phase sign-off for a phase whose tasks are already `done` — the recovery path after applying manual fixes. `--full` adds the third place afterward: `full-gate.py`, which runs `run-test-gate.py --full --record`, is read back as `whole`/`provisional`/`unknown`, and files what a red run taught. |
| `/audit:resume` | — | Continue an interrupted run: find the in-progress phase and resume from the first task whose commit is null. |
| `/audit:report` | `[--out-dir <dir>] [--share]` | Render a self-contained, interactive HTML + Markdown report (collapsible phases, filter/sort/search, Save-as-PDF, optional AI summary). `--share` publishes it as a Claude Code Artifact — a link a reviewer can open without installing anything — and asks before anything leaves the machine. Read-only; never mutates or locks the manifest. |
| `/audit:panel` | `[stop\|status] [--port <n>]` | Open / stop / check the local **control panel** (browser UI) to visually manage `.claude/audit.config.json` and the manifest's composition levers, with live validation and skill/agent discovery. See [Control panel](#control-panel). |
| `/audit:usage` | `[--by phase\|task\|model\|author\|agent\|attr\|branch\|session\|hour\|day\|month] [--phase <id>] [--author <who>] [--area <tag>] [--since 7d] [--json] [--format <fmt>] [--backfill] [--place-sessions]` | **Token spend, attributed** — per phase, task, model, author, area and time window (down to the calendar month), with cache economics, cost-per-task, a monthly overview and a usage trend. The script renders its own ASCII output (Claude prints it verbatim), so asking what you spent costs almost nothing. Read-only. |
| `/audit:layout` | `<sharded\|single-file> [--dry-run] [--renumber] [--force]` | Choose how the manifest is stored, **in either direction**: `sharded` splits it into an index plus one file per phase (fewer tokens per phase run, parallel-safe across worktrees), `single-file` assembles the shards back into one file. **`merge-driver install|uninstall|status`** sets up the git merge driver that merges the manifest by record, so branches that each add a phase, task or bug stop conflicting. A layout **choice**, not a version upgrade — both shapes are current, and staying on single-file never makes a manifest out of date. Either direction holds the index lock, backs up to `.claude/audit-backups/<manifest file name>.bak-<UTC>` (git-ignored), and re-validates the result or restores the backup. See [Sharded layout](#sharded-layout--parallel-phases). |
| `/audit:migrate` | `[--dry-run] [--renumber] [--force]` | **Legacy spelling of `/audit:layout sharded`** — it still works and does exactly that, kept so existing transcripts and runbooks resolve. **It will be removed in a future release**: switch anything written down to `/audit:layout sharded` while both spellings work. |
| `/audit:doctor` | `[--deep] [--json] [--color auto\|always\|never] [--transcript <path>]` | Diagnose the setup **before** it bites: which interpreter the hooks will resolve, whether `gitRoot` is a repo, config + manifest validity, shard integrity, **which plan-gate tier is active**, submodule conflicts that would fail at commit time, whether the `buildCommands` runners exist, **whether the skills the plan names would resolve from a clone or only here**, whether the hooks have ever fired here **and which copy of the plugin ran them**, the usage ledger, **the main-loop cache TTL trade from a named session and whether its later subagent dispatches started from cache** (`--transcript`; documentation only, no figure without it), **where the effective `includeGitInstructions` setting comes from** (read-only — a plugin cannot set it), whether the audit trail still holds, and whether the capability policy is inert, contradicted by the plan, or never actually enforced. Read-only; exits 1 on findings so CI can use it. |
| `/audit:logs` | `prune [--older-than DAYS] [--dry-run] [--json]` | Prune the local feeds this plugin writes under `logsDir` — today `<logsDir>/plan-gate-events.jsonl`, the file the plan gate appends to and the panel's **Plan gate** card renders. `prune` drops the rows that no longer belong: a `file` that resolves **outside this repository** (the plugin manages and references only the consuming repo), and a line that is not a JSON object (the panel's reader already discards those, so they occupy the file while showing up nowhere). `--older-than DAYS` adds an age pass and is **off unless given** — the feed already self-trims by size, and an old verdict is still a true record of this repo, so a default would be a number with no basis. Both counts print, including at zero, and removed rows are counted by class and never echoed. `--dry-run` reports the identical counts and writes nothing. **This one writes**: the verb is mandatory, and the blast radius is the one file — the journal is deliberately out of reach. |
| `/audit:version` | `[--offline] [--json]` | Which build of the plugin is running, and whether a newer one is published — the running copy's `plugin.json`; the marketplace it was installed from, what that clone offers, when it was refreshed and whether it **auto-updates**; every installed copy by scope and project (older ones marked); and the newest release on the repository `plugin.json` names. Each line says where it was read — two of them from Claude Code's own records, files it writes and does not document — and a source that could not be read says why. The verdict comes only from what was read: an unanswered feed is *could not be asked*, never *up to date*. When a newer release is published it prints `claude plugin marketplace update <marketplace>`, `claude plugin update audit@<marketplace>` and the restart, and exits 1 so a script can ask. Read-only; the release check is the plugin's one outbound request (`SECURITY.md` → *Outbound network*), skipped by `--offline`. |
| `/audit:guide` | `<question about the audit plugin>` | Answer a question about the plugin itself — what a config key does, how the plan gate grades, what the journal can and cannot prove — from the plugin's own README, reference docs, schemas and `SECURITY.md`, with a citation for every claim. Read-only and cheap; it changes nothing. |
| `/audit:worktree` | `<list\|add\|remove\|sweep\|task-add\|task-remove> [phaseId\|taskId]` · `[--base SHA]` `[--path DIR]` `[--force]` · sweep: `[--apply]` `[--remove-worktrees]` `[--delete-branches]` `[--prune]` `[--json]` | The **git worktrees** this plan owns. `list` shows each one with the phase it belongs to and whether its branch is contained in its parent; `add` sets one up so a phase can run in a parallel session and prints the `cd … && claude` line; `remove` takes one down (`--path <dir>` for one this plan does not name); **`task-add <taskId> --base <sha>`** cuts a detached tree for one task at that commit, outside the project, marked with the task; a tree already marked for the same task is **adopted** at the base it was cut from, not refused (its setup runs again unless the marker records that it completed), and `task-remove <taskId>` takes it down by that marker; `sweep` reports what may be reaped — **read-only until `--apply`**, which needs at least one verb. A worktree is reaped only when **the plugin created it**, its **phase has signed off** with no task left open and `mergedAt` recorded, its branch is contained in its parent, and its tree is clean — because removal also destroys ignored files (`.env`, `node_modules`) that `git status` never mentions. Anything else is reported and left alone. Never edits the manifest. |
| `/audit:task` | `add "<title>" [--phase <id>] [--description TEXT] [--files a,b] [--outputs pat,pat] [--tests-mode MODE] [--tests-add TEXT] [--gate CMD] [--gate-clear] [--failing-from RUNID] [--failing-blocks SUITE=LABEL,...] [--risk RISK] [--model NAME] [--skills a,b] [--blocked-by ids] [--depends-on ids] [--dry-run] [--from-file PATH] [--fixes findingIds] [--bug bugId] [--introduces KIND ...] \| scope <taskId> [--phase <phaseId>] [--files [+]a,b] [--waive "<path>: <why>"] [--tasks TASKS] [--tests-mode MODE] [--tests-add TEXT] [--gate CMD] [--replace] [--gate-add CMD] [--gate-clear] [--gate-set entry ...] [--gate-drop entry] [--description TEXT] [--rename TITLE] [--risk RISK] [--blocked-by ids] [--depends-on ids] [--introduces KIND ...] \| start <taskId> [--force --reason "<why>"] [--adopt a,b --reason "<why>"] \| done <taskId> [--commit <sha>] [--no-change --reason "<why>"] [--descriptive TEXT] [--technical TEXT] [--verified-by t1,t2] [--intent ANSWER] [--intent-basis TEXT] [--override-verdict TEXT] [--from-return] \| reopen <taskId> --reason "<why>" [--hands findingIds] \| move <taskId> --to <phaseId> \| block <taskId> --reason "<why>" \| unblock <taskId> --reason "<why>" \| hold <taskId> --reason "<why>" \| release <taskId> --reason "<why>" \| note <taskId> --text TEXT \| couple --test <path> --sources a,b --basis-run <runId> --basis-head <sha> [--phases id,id], or --test <path> --caught <runId> \| uncouple --test <path> \| mute --test <path> --reason TEXT --owner NAME --until <YYYY-MM-DD> --bug <bugId> \| unmute --test <path> \| trail-since --at <ISO UTC> --reason "<why>" \| build-command <key> [--command "<cmd>"] [--replace] [--remove] [--reason "<why>"] \| area <tag> [--root PATH] [--skills a,b] [--review-skill NAME] [--owner NAME] [--replace] [--remove] --reason "<why>" \| reindex \| cancel <id> --reason "<why>"` | Add a tracked task — every answer is a flag the caller may pass, and the command asks only for what is missing (including a skills step with the explicit `null — none applies` choice) before calling `scripts/manifest/audit-task.py`, which allocates the id under the index lock, initializes every orchestrator field, updates the `fileIndex`, revalidates from disk (rolling back on findings) and journals a `task.add` row. The task is then executable via `/audit:run`. **`start`** performs phase entry — on a phase's first task it cuts the phase branch from its resolved parent (or records the one `/audit:worktree add` checked out) and records `baseRef`, and it refuses a start from anywhere else; on the sharded layout it writes `phase.claim` for `$CLAUDE_CODE_SESSION_ID` in the same write, and refuses a phase another session has claimed unless `--force --reason`, which replaces the claim and journals the one it replaced — then promotes the task to `in_progress` — `status`, `startedAt`, `attempts += 1`, exactly the fields `reference/execute-task.md` → *Execute the task*, step 2 prescribes as an `Edit` — **without spawning anything**, through the same lock, revalidation and rollback, with a `task.start` journal row, and it records a **start snapshot** (every dirty path and a digest of its bytes, under the state directory) that the task commit and `done` use to tell this attempt's changes from older dirt; a re-start keeps the first snapshot and `done` removes it. A first start is refused, naming the path and the task, when one of its declared files holds an uncommitted change that another blocked or in_progress task which has spent an attempt also declares: finish that task, or set its change aside under that task's name. It exists because `add` writes `pending` and the plan gate resolves an allowed path only through `in_progress` tasks (`hooks/_config.in_progress_task_map`, which reads those tasks' `files` alone, never a `fileIndex` row), so a task added to a phase that is already running has its OWN declared files refused on its first `Edit` and `/audit:run` — which promotes *and* spawns — was the only verb that could clear it. It is deliberately **not** idempotent: `attempts` counts spawns, so a call on a task that is already `in_progress` is the retry step 4 prescribes and is reported as `RE-STARTED`. A `done` or `cancelled` task is refused by name, as is a start that would take `attempts` past `maxAttempts` — the `blocked` transition that follows owes an ADO echo and a human, so it stays the orchestrator's. A first start is also refused while a tracked file an edit to a declared file can reach — its own suite, a file quoting its text beside its path, a document section headed by its path — is neither declared nor waived; each is named, and answered with `scope <taskId> --files +<reader>` (a `+` value adds to the held list) or `scope <taskId> --waive "<reader>: <why>"`, recorded as a dated note. Once the human says try again, **`unblock <taskId> --reason`** takes a `blocked` task back to `pending` without running it and journals the reason as `task.unblock`: a task whose attempts have reached the ceiling has its spent count reset, one blocked with attempts left keeps its count; a pending or running task with attempts left is refused, since `start` still runs it. **`done`** is its twin at the other end: it closes a task against `--commit <sha>`, writing `status`, `completedAt`, `commit`, the two halves of `outcome` and `verifiedBy` in ONE write with a `task.done` journal row — the fields `reference/execute-task.md` → *Execute the task*, step 4 prescribed as two hand `Edit`s, which is how a task's completion once went into the phase shard **and** the manifest index, lost the index to a `git reset --hard`, and turned out never to have been in the shard at all. The SHA is required, because a done task carrying none is a state `/audit:doctor` already reports and `done` is terminal here; it must be an object id rather than `HEAD` or a branch, a SHA git can be asked about and does not have is refused, and one git could NOT be asked about (no git, or a shallow clone) is written and reported as unverified rather than accused. A `--commit` close is also refused, naming the paths, while the working tree (untracked files included) still changes files that commit does not carry - those the task's `files` cover, or for a task declaring none any change no other `in_progress` task covers. It is refused as well over a path no `in_progress` task covers that changed **during the attempt**, judged by the start snapshot, or by mtime against `startedAt` when there is none, with the basis named. A change that predates the attempt is not counted. Paths are read with `git status --porcelain -z`, so a name with a space or a non-ASCII byte matches its declared entry. The plan's journal, evidence and manifest files and the plugin's state directory are never counted, and the remedy offered is `/audit:task scope` or removing the file. `start` refuses a `tdd` or `regression` task that declares no `files` for the same reason. A task that was never started is refused too — `pending` with no attempt means the close would lay a terminal state over a hole. Closing the last open task does **not** close the phase: a phase reads `done` only once `/audit:phase signoff` has recorded the verdict and any branch has merged, so the close says sign-off is due and writes nothing on the phase. **`done --no-change --reason`** is the one close without a SHA — a task whose answer was that nothing needed to change, refused when one of its declared files changed since its start (a commit since `startedAt` touching it, or an uncommitted change) — recording the reason and the HEAD it examined in `outcome.noChange`, which `/audit:doctor`'s no-SHA warning reads to leave it out; **`--intent not-asked --intent-basis TEXT`** records an intent question deliberately not put, and sign-off and `/audit:status` name the done tasks carrying no answer at all. **Every close that passes `--commit` reads the reviewer's FILED return** for the task's current start and records its answer; without one it is refused unless it passes `--intent not-asked` with its basis, and a typed `--intent` that differs from the filed answer is refused. **`reopen`** puts a done task back to pending with the reason recorded. **`add
--failing-from <runId>`** gates a FIX task opened after a red sign-off run on that run's
OWN failing suites: the runId is looked up among the recorded runs - the plan's records and the evidence ledger's older rows - (never parsed), the run
must exist, be scoped to this phase and carry `status: failed`, else exit 2 naming which;
a step's `failingSuites` counts only when its `failingSuitesBasis` says the runner NAMED
them (never a tail excerpt), unioned with this task's own `--tests-add` paths and pointed
through the phase's path-scoped spelling, with `tests.gateBasis: failing-from-run:<runId>`.
A row naming no suite, or a phase with no path-scoped sibling, falls through to the
ordinary `tests.add` → `files` → phase-wide chain with the reason printed first — never an
empty gate. **`--failing-blocks SUITE=LABEL[,LABEL]`** (repeatable, with `--failing-from`)
names the staged blocks of that run's red the task owes, kept as `tests.failingBlocks`:
its gate's suites are theirs and it runs those blocks of the red and no other; a suite the
run did not name as failing is refused. **`add --dry-run`** builds and validates the task in memory and writes nothing; under `--json` every refusal is one `{ok: false, exit, refused, findings}` object; the list flags (`--files`, `--blocked-by`, `--depends-on`, `--verified-by`) repeat as well as split on commas. **`move`** renumbers a pending or blocked task into another open phase with the id `next-id task` names, rewrites every reference to it and writes `movedFrom` and a `task.move` row. **`block`** sets a task `blocked` with the reason in `blockedReason` (cleared by the next `start`), and **`note`** appends a dated `{at, text}` entry to `notes[]` — the one addition a started task takes. `cancel` closes a task — or a whole phase, cascading to the work still open inside it — as **terminal but not done**, recording the reason (into `outcome.descriptive` / the phase `summary`), the moment, and a `task.cancel`/`phase.cancel` journal row. A blank reason is refused: a status flipped with no why is the hand-edit the verb replaces. **`scope`** gives a **pending** task its `files` — and optionally `--tests-mode` / `--tests-add` / `--gate` / `--gate-clear` — through the same lock, revalidate-or-roll-back and journal row as `add`, **re-deriving** `fileIndex` rather than appending to it so files the task no longer claims are released. It exists because `/audit:sync pull sprint` imports tasks with `files: []` and told the reader to scope them, while no verb could: the only route was the hand edit this command replaces, and the plan gate matches an edit against a running task's `files` and its graded `outputs` patterns (`hooks/_config.in_progress_task_map`, which reads `files` alone and never a `fileIndex` row, and `in_progress_outputs`) — so a task holding `files: []` covered no edit of its own. `fileIndex` is derived from those `files` (`reindex` below), and a row of it alone opens no edit. A started task is refused, because its scope is what its attempts were judged against. `--gate-clear` is the only spelling for the EMPTY gate a task can reach — `--gate ""` writes a gate holding an empty command, which is a gate that cannot run rather than the absence of one — and it refuses alongside `--gate` for the reason `/audit:phase retarget` does. A `--gate` list that leaves out an entry the task holds is refused unless `--replace` says the drop is meant; `--gate-add` appends instead, and whenever a gate flag was passed the success line prints the gate the task now holds. **A `tdd` or `regression` task is refused it** (a mode `add` derived from the title included), because it owes a case nothing would run: pass `--gate <command>` or `--tests-mode gate-only`; `done` refuses the same state in a plan that already holds it, and asks it of the gate that would actually run the task, so a `tdd` or `regression` task declaring no gate of its own whose phase's `testGate` is empty is refused at the close too, with `/audit:phase retarget <phaseId> --gate <command>` named beside the task's own remedy (the writes leave that route to `done`, since a phase's gate is the phase's to change). **`add` takes it too**: creation is where the task's gate is DERIVED — from the task's own `tests.add` paths, else its `files`, else the phase's wide entry, with the report naming which source it took — and until `add` read the flag it accepted it and wrote the phase's gate anyway, so a new task nothing in the repo could grade had to be rescoped the moment it existed. **`scope` also reaches `--risk`, `--blocked-by` and `--depends-on`** — the fields of the new-task template that nothing could correct once set, since the panel's composition card reaches `model` and `skills` instead. A task parked behind a `dependsOn` id could only be freed by `cancel` plus a fresh `add`, losing the id, the journal continuity and the description somebody wrote; `risk` is the sharpest of them, because it feeds the executor's model floor and whether a commit needs human confirmation and it is judged before the work is looked at. An empty value of either id list empties the field — a comma list of ids has no value that reads as content, which is why they need no `--clear` twin — and a call that moved either one reports whether the task is ready now. The `model` is deliberately NOT re-derived from a new risk, and the report says so: that field belongs to `/audit:panel` and `add --model`. **`priority` moved.** `/audit:phase priority <phaseId> <tier\|--clear>` is the spelling — the field is `phase.priority` and no task has one — and `/audit:task priority` still works as the legacy spelling of it. `/audit:task cancel <phaseId>` likewise still closes a whole phase; `/audit:phase cancel` is where that is spelled now. **`couple`** and **`uncouple`** are the only writers of `meta.coupling`, the record a derived phase gate reads to widen itself back onto a test whose own run named a source it depends on. Neither takes a task or phase id — the positional slot is the manifest, `settle`'s own spelling. `couple --test <path> --sources a,b --basis-run <runId> --basis-head <sha> [--phases id,id]` appends a new entry, or, for a test already coupled, WIDENS the existing one: `sources` is unioned rather than replaced, and `basis` (`runId`/`head`/`phases`) and `learnedAt` stay exactly what the first call wrote — a re-couple's own `--basis-run`/`--basis-head`/`--phases` are still validated, but never written over the first call's basis, because a coupling is a fact that grows and is never silently replaced. `--test` must read as a suite path the project already recognises (`tests_add_path` and `is_suite_path` both have to accept it), each `--sources` value is checked the same way, and `--basis-run` is looked up in the evidence ledger rather than merely typed — a run id the ledger does not hold is refused, because a coupling states what taught it. `--basis-head` is asked of git exactly as `done --commit` asks it: a SHA git can be asked about and does not have is refused, and one git could NOT be asked about (no git, or a shallow clone) is written and reported as unverified rather than accused. `--phases` is checked against the plan being written into — an id it does not hold is refused, exit 2, by name — and it is the only flag that may be absent. `uncouple --test <path>` drops the one entry it names, and refuses, exit 2, a test carrying none — a no-op reporting success would hide that nothing was there to drop. **`mute`** and **`unmute`** are the only writers of `meta.muted`, the quarantine the gate runner reads: a muted suite still runs and its failure is still recorded, but does not fail the run. `mute --test <path> --reason TEXT --owner NAME --until <YYYY-MM-DD> --bug <bugId>` refuses, exit 2, a missing `--bug` — a quarantine must name the bug tracking the failure it hides — and a `--bug` the plan does not hold is refused by the validator's own finding on the revalidation, every written file rolled back, exit 1. `--until` is the last UTC day the mute holds; an unreadable or already-past day is refused, and on a test already muted a later `--until` extends the one entry while an earlier or equal one is refused. `unmute --test <path>` removes exactly that entry and refuses a test carrying none. An expired mute is a warning rather than a finding, so both verbs run on a plan that carries one. **`add --bug <bugId>`** makes the task a bug's fix and writes both halves of the link in one write — the task's `bugId` in its shard, the bug's `taskId` and `in_progress` in the index — refusing by name a bug another live task is already fixing. **`reindex`** re-derives `fileIndex` from the `files` every live task declares, under the index lock, revalidated, with a `plan.reindex` row: the repair the validator names when a shard edited by hand parts from the index, and the step `/audit:init` writes its file index with. **`build-command <key> --command "<cmd>"`** sets one `meta.buildCommands` key on a plan that exists, without a browser session: it adds an absent key, refuses one the plan holds (naming its current value) unless `--replace` is passed, writes the command byte for byte, refuses one carrying a machine path with the sentence the panel gives for the same field, and journals a `buildcommand.change` row naming the key, the old and the new value. **`--remove`** drops a key and is refused, naming each entry, while a phase's `testGate` or a task's `tests.gate` still names it. |
| `/audit:bug` | `add "<title>" [--severity SEVERITY] [--description TEXT] [--files a,b] [--repro TEXT] [--expected TEXT] [--actual TEXT] \| list [all\|<status>] \| fix <bugId> [--phase <id>] \| close <bugId> [wontfix\|not_a_bug\|fixed]` | Track bugs in the manifest's top-level `bugs[]`: `add` reports one — every answer is a flag, the dialogue asks only for what was not passed, and `audit-task.py bug-add` writes the bug in its whole shape with the allocator's id, under the index lock, revalidated, with a `bug.add` journal row — `list` shows the table, `fix` materializes a **red-first TDD** task in a `BF<n>` phase (repro test must fail on current code), `close` resolves it through `audit-task.py bug-close`, which writes the word and the reason under the index lock with a `bug.close` journal row — `wontfix` when the report is real and the fix will not be made, `not_a_bug` when somebody investigated and the behaviour turned out to be correct, which is a verified negative that used to have no row at all. No subcommand edits `bugs[]` or `fileIndex` by hand. |
| `/audit:sync` | `connect \| push [bugs\|tasks\|all] [--task <id> \| --phase <id>] \| pull [bugs\|sprint] \| parents \| status` | Sync the manifest with Azure DevOps work items — `connect` is the guided, read-only path to a first working connector (transport, which auth path is actually in effect, a Work-Items probe that proves access without creating anything, and the board's process template), writing `meta.ado` only at the end and only after you confirm; `push` mirrors bugs/tasks outward, `pull` imports assigned ADO bugs, `parents` caches the board's backlog levels and the parent-shaped items on it (read-only against ADO; it writes two `meta.ado` caches and no work item), `status` shows a drift table. Explicit, idempotent, one direction per invocation; configured via `meta.ado`. |

**`/audit:panel` sub-commands** — bare `/audit:panel` opens it (prints the
`http://127.0.0.1:<port>/…` URL and opens your browser), `/audit:panel stop` stops it,
`/audit:panel status` reports whether one is running; `--port <n>` pins the port. One panel
per project, tracked by a `.claude/audit-panel.json` pidfile — which stamps the build that
assembled the page, so `status` can say when the panel that is up is older than the plugin
now installed and needs a stop-and-start to pick the difference up. Beside it,
`.claude/audit-panel.log` holds the detached launch's stderr and gives a failed launch a
reason; the panel gitignores both.

**Headless entry points** (no Claude, run in CI or any terminal): `scripts/status/audit-status.py
--json | --gate` turns the manifest into a pipeline gate, `scripts/report/render-report.py` renders
the report, and `scripts/manifest/validate-manifest.py` runs the referential validator (exit 0 valid /
1 findings / 2 unreadable).

## Requirements

- **Claude Code** (plugin support).
- **Python 3.8+** reachable on PATH as `python3`, `python`, or `py` (CI sweeps every suite on 3.12, and on Linux on 3.8, the floor) — the hooks and the
  validator are dependency-free stdlib scripts.
- **POSIX `sh`** for the hook launcher. On **Windows** that means running Claude Code
  inside **Git Bash** (which also provides `sh`); with `cmd`/PowerShell-only sessions the
  hooks surface as non-blocking errors instead of running.
- **git** for `/audit:worktree`, sign-off's merge and the panel's worktree table. No version floor:
  the newline-safe `worktree list --porcelain -z` is used where git has it (2.36+) and the plain
  form where it does not, so Ubuntu 22.04 LTS (2.34) and Debian 11 (2.30) work unchanged. The
  output says which spelling answered.
- Optional: Node/`npx` for JSON-Schema validation with `ajv-cli` (skipped when absent);
  the `az` CLI + `azure-devops` extension for `/audit:sync`.

## Install

[QUICKSTART.md](../../QUICKSTART.md) has the install step, in order, with the one
case worth knowing before you type it (installing arms the guard hooks in **all**
your projects, not just this one). Come back here for everything after that —
commands appear as `/audit:status`, `/audit:doctor`, `/audit:next`, `/audit:run`,
`/audit:phase`, `/audit:review`, `/audit:resume`, `/audit:report`, `/audit:panel`,
`/audit:init`, `/audit:propose`, `/audit:task`, `/audit:bug`, `/audit:sync` — every
action is its own `/audit:<verb>` (there is no bare `/audit`). If they don't show up
immediately, run `/reload-plugins` (or restart the session).

## Making it travel with the repo

`/plugin install ... --scope project` does **not** travel. It writes a row into
`~/.claude/plugins/installed_plugins.json` keyed by the project's absolute path — a
file on *your* machine. A teammate who clones the repo gets none of it. The scope
means "while I am working in this folder", not "ships with this folder".

What actually travels is a committed `.claude/settings.json`, and it needs **two**
keys, not one:

```json
{
  "extraKnownMarketplaces": {
    "quality-gates": {
      "source": { "source": "github", "repo": "AleksandarBisevac/claude-plugins" }
    }
  },
  "enabledPlugins": {
    "audit@quality-gates": true
  }
}
```

The key under `extraKnownMarketplaces` must be the marketplace's own name
(`quality-gates`) — that match is enforced.

**Committing only `enabledPlugins` is the trap**, and it is a quiet one: everyone who
clones gets a flag enabling a plugin from a marketplace their machine has never heard
of. It keeps working for whoever added it, because their machine already registered
the marketplace by hand, so the mistake is invisible from the inside. Found in a real
repository doing exactly this.

**This is now checked rather than only documented.** Both keys are what the
[`portability`](#configuration-claudeauditconfigjson) grading reads: a skill or
subagent arriving through a plugin counts as travelling only when the committed file
declares it in both, and when exactly one is present the message names the one that is
missing. `/audit:doctor` reports it, `--fail-on stranded-skills` can fail a build over
it, and under the shipped `strict` the panel will not write such a name into the plan.

Two things to check before rolling this out to a team:

- **Enterprise policy can refuse the source.** If the organisation sets
  `strictKnownMarketplaces` in managed settings, the source is rejected *before*
  anything downloads. Ask first; a committed settings file cannot override it.
- **Do not commit `permissions` entries for this plugin's scripts.** Its commands run
  `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/..."`, which expands to a path containing
  both a home directory (different for every teammate) and the installed version
  (different after every upgrade). Such an allowlist rots silently: a dead entry does
  not fail, it just prompts again. Two repositories were found carrying entries
  pinned to a long-gone version and to a directory layout that has since changed, and
  nobody had noticed. Let each person accept the prompt once — it lands in their
  gitignored `settings.local.json`.

**Hooks do not wait for permissions.** The guard hooks are registered as
`PreToolUse`/`PostToolUse` commands and run as hooks, not through the permission
system. So the plan gate and the TDD reminder are live the moment the plugin is
enabled, before anyone approves anything. That is intended — see the next section —
but it surprises teams who expect a prompt first.

## Installing arms global hooks

The guard hooks activate in **every** project and session. That is the point — a guard you
have to remember to switch on is not a guard. But the plan gate observes with no plan,
warns with a manifest that holds no phase yet, and denies past the session's free file
once the plan holds phases — whether or not one is running (`/audit:doctor` prints the
active tier and which step of the ladder put it there), so installing it does not start
denying edits in repos that never opted in.

**The consequence to know about:** a project with a plan but no phase running now gets
refusals past its free file, where it used to get an advisory after the edit had landed.
Start a phase first, or pin `planGate: "warn"` to keep the old behaviour.

**The plan gate grades itself on what it actually knows:**

| Your repo | Plan gate | What you see |
|---|---|---|
| No audit manifest | **observes** | One line per session naming what it *would* have held. Nothing is blocked. |
| A manifest holding no phase yet | **warns** | An advisory noting the file is not covered by a running task. |
| A manifest holding phases, none `in_progress` | **denies past the free file** | The session's first small file is still free; the next edit to another file is refused **before it lands**, naming the two commands that add a phase (`/audit:phase add "<title>" --outcome "<…>"`) and start it (`/audit:phase <id>`). |
| A manifest + a phase `in_progress` | **denies** | Edits are held to the running plan (bypass: the **human** includes `#no-plan` in their own prompt — single-use, logged, expires unused after 30 minutes). |

The reasoning is the same one the cost report applies to itself: a claim needs the evidence
that makes it true. With no manifest there is no plan to check an edit against, so denying
there would be this plugin's strongest claim made on its weakest evidence. Grading it is
the thesis applied consistently, not a softening of it.

`planGate` in `.claude/audit.config.json` pins the gate to one tier by hand — `"observe"`,
`"warn"`, `"ask"` (every out-of-plan edit is held for your approval, one edit at a time) or
`"deny"` — as a decision you made, rather than a default that surprises a stranger. Unset,
the graded ladder above applies. It supersedes the legacy `enforce` key: `enforce: true`
means the same as `planGate: "deny"`, `planGate` wins when both are set, and a typo'd
`planGate` value falls back to the ladder — open, never to deny.

**Gate events.** Every verdict the plan gate reaches — a deny, a warn, an observe line, an
approved ask, a bypass armed / consumed / expired — leaves one JSON line in
`<logsDir>/plan-gate-events.jsonl` (it lives with the rest of `logsDir`, which ignores
itself — a `*` .gitignore inside; self-trimming past ~512KB; writing it never blocks anything).
**`/audit:logs prune` is how rows leave it** — the plugin both writes this file and shows it,
so cleaning it is the plugin's job and not a script you have to write; it removes rows naming
a path outside this repository and lines that are not JSON, prints what went and what stayed
at every count including zero, and touches nothing outside `logsDir`. The panel's
Overview tab reads it: a **Plan gate** card naming the active tier and where it came from,
whether a bypass is armed right now, and the latest events — so what the gate has been
deciding on your behalf is a glance, not an archaeology dig. And when the gate warns instead
of denying, the warning opens with *"Tell the human this verbatim"* — the agent reading it is
asked to relay it, not to weigh it silently. The explanation is said **once per session**: the
first uncovered file gets it in full, every later one gets a single line naming the file and
the running total of uncovered files, and the events feed still records every edit. It is not
asked for *"before continuing"*, because a warn is delivered on the PostToolUse pass — by the
time you read it the edit has already been made, and the tier stops nothing on purpose.

| The Plan gate card (tier, source, the latest verdicts) |
|---|
| [![the plan gate card with its events table](../../docs/screenshots/panel-gate.png)](../../docs/screenshots/panel-gate.png) |

**Only the plan gate is graded.** The secret-read guard, the token-logging ban and the
shell-write secret checks deny by default at every tier: reading `.env` is wrong whether or
not a plan exists, so those guards need no evidence to be right. Docs (`**/*.md`), tests
(`**/*.spec.*`, `**/*.test.*`), `docs/audit/**` and `.claude/**` are always exempt — but a
test-suffix glob only claims CODE: `tsconfig.test.json` is a build config that happens to be
named like a test, and since 0.36 the matcher refuses to exempt a data/markup format
(.json/.yaml/.toml/...) on a test glob's say-so, in every guard at once.

Scope or turn it off:

- **Disable for one project:** `claude plugin disable audit@quality-gates` in that project
  (or `/plugin` → Installed → audit → Disable). Re-enable with `claude plugin enable`.
- **Soften instead of disabling:** raise `trivialLineThreshold`, extend `exemptGlobs`, or
  set `tddReminder.enabled: false` in that repo's `.claude/audit.config.json` (see
  Configuration below).
- **Uninstall completely:** `/plugin uninstall audit@quality-gates`.
- What each guard does with **no** config and **no** manifest: plan-first **observes**,
  secret-read guard (active — you want this one), token-logging ban (active),
  TDD reminder (active, non-blocking, throttled).

## Quick start

[QUICKSTART.md](../../QUICKSTART.md) is the one page: the read-only `/audit:doctor`
check, the `/audit:usage --backfill` look at past spend, generating the manifest with `/audit:init`, running
one task and reading the report. Copying the starter manifest by hand instead of running
`/audit:init` is covered in [the manifest in one minute](#the-manifest-in-one-minute).

## Bugs

```
/audit:bug add "Login crashes on empty email"   # report → BUG-1 (severity, repro, expected/actual)
/audit:bug list                                 # open/triaged/in_progress bugs (list all | list <status>)
/audit:bug fix BUG-1                            # materialize a tdd task in a BF<n> bugfix phase
/audit:run BF1.1                                # repro test red → fix → green → commit; bug flips to fixed
/audit:bug close BUG-2 wontfix                  # real, and the fix will not be made
/audit:bug close BUG-3 not_a_bug                # looked at it; the behaviour is correct
```

A bug is not a plan — bugs live in the manifest's top-level `bugs[]` until `fix`
materializes one into a task whose repro test **must fail on current code first**
(`tests.mode: "tdd"`, `expectRedFirst: true` - the stored field is what the red-first
obligation is read from, so a tdd fix task naming no case, written with it false, owes none).
The orchestrator links them
(`bug.taskId ↔ task.bugId` — the validator enforces reciprocity) and flips the bug to
`fixed` + `fixedIn: <sha>` when the task commits.

## Configuration (`.claude/audit.config.json`)

Optional. Absent → safe defaults. **Present but malformed → defaults + a one-time
warning** (your custom patterns would otherwise silently not apply; the `/audit:*` commands also
refuse to run until it parses). Read by the hooks from `${CLAUDE_PROJECT_DIR}`.

| Key | Purpose | Default |
|---|---|---|
| `manifestPath` | Path to the manifest | `docs/audit/audit-plan.json` |
| `gitRoot` | Git repo root relative to the project dir (set when git/the workspace is in a subdir; keep in sync with manifest `meta.gitRoot`) | `.` |
| `exemptGlobs` | Globs exempt from plan-first (a test-suffix glob never claims a data/markup file — `tsconfig.test.json` is not a test) | `docs/audit/**`, `**/*.md`, `.claude/**`, `**/*.spec.*`, `**/*.test.*` |
| `planGate` | Pin the plan gate to one tier: `observe` \| `warn` \| `ask` (hold each out-of-plan edit for approval) \| `deny`. Unset → the graded ladder: observe (no manifest) → warn (no phase) → deny past the free file (phases, none running) → deny (a phase running) (see above). Wins over `enforce`; an unknown value falls back to the ladder | unset |
| `enforce` | Legacy (pre-0.34): `true` = always-deny, the same as `planGate: "deny"` — which wins when both are set | `false` |
| `trivialLineThreshold` | Max change magnitude for the 1st free code file/session | `80` |
| `stateDir` / `logsDir` | Where state + bypass log live (both self-ignore — a `*` .gitignore is written inside; the journal is the opposite: never ignore it) | `.claude/state` / `.claude/logs` |
| `bypassKeyword` | Single-use plan-first opt-out keyword | `#no-plan` |
| `secretPatterns.extra` | Extra secret-path regexes (added to the built-in set) | `[]` |
| `guardEdits.tokenVars` | Identifier names treated as auth tokens | `accessToken`, `refreshToken`, `idToken` |
| `guardEdits.customRules` | Project banned patterns `{pathPrefix, bannedPattern, message}`. `pathPrefix` is matched as a **substring** of the path the edit tool reported (usually absolute) — `realtime/` covers every `realtime/` directory in the tree, not only one root | `[]` |
| `bashWriteCheck.enabled` | PostToolUse git-status diff check for shell writes into source (a session's first pass baselines pre-existing dirt silently — only NEW dirt is attributed). Default-on, but the plan-coverage class is graded: no manifest, no report | `true` |
| `tddReminder.enabled` | Master switch for the non-blocking TDD nudge | `true` |
| `tddReminder.sourceGlobs` / `testGlobs` | What counts as source vs test files (source also feeds the shell-write guard) | common code (incl. `.ipynb`) / test patterns |
| `tddReminder.throttleMinutes` | Minimum gap between nudges | `10` |
| `tddReminder.inProgressPolicy` | Manifest interplay: `skip-gate-only` \| `skip-all` \| `warn-always` | `skip-gate-only` |
| `evidence.dir` | Where the older evidence ledger lives: **hash-chained** NDJSON files per writer per month, **committed** beside the manifest — unlike the usage ledger, which is local scratch. No run appends a row any more (a run's record is in the plan); the rows already there stay readable, and an edited one is a finding. Empty keeps it beside `manifestPath` | beside the manifest |
| `usage.enabled` | Meter token usage on Stop / SubagentStop | `true` |
| `usage.ledgerDir` | Where the monthly NDJSON ledger + scan cursors live (deliberately outside `stateDir`, which is GC'd) | `.claude/usage` |
| `usage.authorMode` | How the spender is recorded: `email` \| `name` \| `hash` \| `none` | `email` |
| `usage.shareInJournal` | Whether new committed `session.ran` journal rows carry the author, `costUsd` and the per-model token key (`modelTokens`). On adds no new kind of data (those rows already carry `costUsd`, journal-writes rows the resolved author) and is the only default under which per-person views reach a fresh clone. `false` leaves `actor.author` null and drops the other two from rows written from then on; **rows already committed are not rewritten** — the journal's hash chain covers them | `true` |
| `usage.showCost` | Show an equivalent API cost beside the tokens | `true` |
| `usage.backfillOnFirstRun` / `maxScanBytes` | On first sight of a transcript, read it from the start, up to this many bytes | `true` / `33554432` |
| `usage.currency` / `pricingAsOf` | Currency label, and the date this file's `usage.pricing` was accurate. Every cost names the table that priced it, with that table's date: the shipped table's date and page when the shipped table priced the rows, this date when `usage.pricing` here did, `meta.usage.pricingAsOf` when the plan's own table did. **"Rates undated" is said only of a project table that carries no date**, and a date beside no table dates nothing — the report's stale-price notice reads the same date the cost line does | `USD` / the shipped table's date |
| `usage.bands` | `{highUSD, outlierUSD}` absolute cost bands; both unset → calibrate from this project's own completed tasks | both unset |
| `usage.pricing` | Model id → either a flat `{in, out, cacheW5m, cacheW1h, cacheR}` row (in currency per **million** tokens, in effect for every date) or a list of `{effectiveFrom, rates}` rows for a rate that changed on a known date — `rates_for(model, table, at)` picks the row in effect on `at`. **Which table prices a project** is one decision every surface shares (`usage_ledger.resolve_pricing` — the report, `/audit:usage` and its `--backfill`, the panel and the meter hook all ask it): the manifest's `meta.usage.pricing` when it declares a non-empty table; else this key; else the shipped table. A declared table, from either place, is laid over the shipped table **model by model** — a model it names replaces that model's shipped row whole (so give every rate; an omitted one prices at zero), and every model it does not name keeps its shipped row. An empty table declares nothing. The shipped table carries no `_default` row: an unrecognized model with no row of its own — shipped, declared, or a project's own `_default` — is **unpriced**, never priced at a guess, and every surface that prints a cost says so rather than printing a fabricated figure. **A row is stamped at write time** with the rate it was priced at, that rate's own `effectiveFrom` (dated rows only), and the table's `asOf`/source, so a later rate change can never rewrite what an old row claims it cost: a stamped row is re-summed from its own stamp at read time, never re-resolved. An older, unstamped row is priced again at read time against the resolved table, at the rate in effect **on that row's own date** rather than today's; a row that cannot be priced again that way keeps its stored figure — the rate phrase beside the cost counts those rows rather than mixing two tables silently, and the meter hook's outlier advisory and session line, which print no rate phrase, count them in their own words | shipped table |
| `journal.enabled` | Which rows the tamper-evident audit trail holds. Unset: the plugin's own commands and the panel write theirs, and no row is written per tool call and no pre-image file kept. `true`: every manifest / config write is recorded as well, whichever tool made it. `false`: no row at all. See [`reference/config.md`](reference/config.md) | unset |
| `journal.dir` | Where the trail's monthly per-writer `.jsonl` files live; unset → beside the manifest, so one commit carries both the change and the record of it | unset |
| `journal.strictManifestState` | Opt-in confirmation prompt when an edit changes manifest **state** (a task/phase `status`, `completedAt`, `commit`, `attempts`): `off` \| `ask` — deliberately no `deny`, the orchestrator writes through the same tools | `off` |
| `ui.theme` | The look of the panel and the report: a shipped preset name (`slate-teal`) or a path to a theme file, absolute or relative to the project dir. Unset -> search `.claude/audit.theme.json` in the project, then `~/.claude/audit.theme.json`, then the built-in preset; every surface says which of the four it is wearing, and a path that is not a file is reported rather than silently ignored. Edited in the panel's **Appearance** tab | unset |
| `priority.maxTier` | Highest phase-priority tier the panel's control offers and `set-priority.py` suggests. **Advisory, and nothing is clamped to it**: a phase pinned above it keeps the tier it was given and sorts after every tier at or under the maximum. Priority re-sorts work that is *already* ready - it never makes an unready task ready and never skips a dependency | `9` |
| `portability` | Whether a skill / subagent / MCP server that would **not survive a clone** may be used here: `strict` \| `warn` \| `off`. A capability under `.claude/` travels; one in a home directory never does; one from a plugin travels only if the **committed** `.claude/settings.json` declares it in *both* `extraKnownMarketplaces` and `enabledPlugins` (see [Making it travel with the repo](#making-it-travel-with-the-repo)). `strict` offers only what travels and refuses to write anything else into the manifest; `warn` marks it and `/audit:doctor` still says so, but nothing is blocked; `off` says nothing. The verdict and its basis are computed either way — this key decides only what each surface does about it | `strict` |
| `readerDocs` | Documents that are readers of a section heading: paths or glob patterns relative to the checkout's top. A task changing a heading owes each one that refers to it; see [reference/config.md](reference/config.md) | unset (no heading owed) |
| `fixChangelogFragment` | Path pattern of the changelog fragment a fix task declares, `{id}` replaced by the new task's id (`changelog.d/{id}.fixed.md`). Set, every task scoped from findings (`/audit:task add --fixes`, the drive's fix tasks) declares that file; see [reference/config.md](reference/config.md) | unset (a fix task declares only what its findings name) |
| `executor.runsGate` | How much of a task's own gate the **executor** subagent runs before the orchestrator runs the same gate again with `--record` — only that recorded run is evidence. `never` (trust the recorded run entirely) \| `own-tests` (only the test(s) `tests.add` names) \| `full` (every command in `tests.gate`, unchanged from before this key existed). Resolved at spawn time, the same moment skills are; any other value is refused rather than read as the default | `own-tests` |
| `executor.waveWidth` | How many ready tasks with **disjoint declared files** the phase driver runs at once. Above 1, `next` opens a wave: each member is started in a detached worktree of its own at the phase HEAD, their executors are dispatched in one print, each gate is measured in its member's tree and recorded in the phase tree's ledger, and the members are integrated onto the phase tree one at a time in id order — an undeclared path or a conflict refused by name, an overlap re-gated on the phase tree — before each serial commit. `auto` is the core count less two (at least 1), printed with that basis. Absent or `1` is one task at a time in the phase tree, unchanged; `0` or any other value stops the drive by name. `/audit:init` writes `auto` into a config it creates | `1` |
| `executor.worktreeSetup` | A command run inside each new task worktree before its executor is dispatched, and in the phase checkout too - when `add` makes it and before every gate the drive launches there, at `waveWidth` 1 as well (a dependency install), and in the tree the drive builds at a red's base commit, so the base is measured in the environment the red was; a failed setup is could-not-run, never red, and a base whose setup failed is not measured. **It must make everything the gate needs** - the dependency install AND any code generation the gate reads (an ORM client generator, say): a gate red on every step at the task and at its base, both trees set up, is named the environment's and not sent back to the writer. **It must not rewrite files git tracks** (a formatter, a codegen step that touches the tree): the task's integration reads every changed path against the files it declared, so the rewrite surfaces as an `undeclared-change` decision on a task that changed nothing there | unset (no setup) |
| `executor.worktreeRoot` | Where task worktrees are made, as `<root>/<repo>-<taskId>`; relative to the git root. A root inside the project is refused | the directory above the git root |
| `executor.writerModel` | Every task's writer runs as a headless session (`run-agent-session.py`, at the effort `executor.writerEffort` sets), and a red task gate resumes that session. Set, every writer runs on this model whatever its task names: a full id (`claude-<family>-<version>`) pins it, and an alias (`fable`, `haiku`, `opus`, `sonnet`) is passed to `claude --model` unchanged, so Claude Code resolves it to its current model and the session record names the id it resolved to, with the alias beside it. Absent, each writer runs on its **task's own `model`**, read the same way; a task model that is neither an alias nor a full id stops the drive before the task starts, naming it. A phase's `review.model` is read the same way | unset: each task's own model |
| `executor.writerEffort` | The effort every session the drive runs is started at (`run-agent-session.py --effort`): each writer, each reviewer and the validation session. `low` \| `medium` \| `high` \| `xhigh` \| `max`. A value outside the list is refused by `validate-config` and stops the run before a task starts - it is never read as `high`. Every dispatch line names the basis: `executor.writerEffort <value>`, or `executor.writerEffort unset: documented default high` | `high` |
| `executor.writerBudgetUsd` | The most one writer session may spend, in USD (`run-agent-session.py --budget-usd`, enforced by the CLI). **Required for any run that writes**: absent, the drive stops before a task starts, naming this key - there is no default. The refusal recommends an amount and names the measured sessions it rests on (`WRITER_BUDGET_RECOMMENDED_USD` and `WRITER_BUDGET_MEASURED` in `scripts/config/_config_rules.py`); `/audit:init` asks for it | none: required |
| `executor.driveWithoutModel` | Whether a typed `/audit:run <id>` or `/audit:phase <id>` may run the drive from the UserPromptSubmit hook, ending the turn with no model request on done and on stop. Takes effect on every config, `executor.writerModel` set or not; `false` sends every such prompt to the model | `true` |
| `executor.autonomy` | Whether the step driver answers a decision that needs no judgement itself and goes on - a writer round resumed under the cap, a base measured, a tree recut, a moved test retried, a widen only for files on an allowlist no agent or guard reads (the task's own suite or a test it created, a `docs/` document, its own changelog fragment) and held by no other task, a source file beside one a running writer's task declares widened at the edit by the plan gate (a bounded number of times per task), a triage over a clean review signed off, open lows carried to `review.carryLowsTo` - journaling each answer and printing only what a human answers. `false` prints every decision. `reference/config.md` has the detail | `true` |
| `executor.phaseGateOnly` | Gate commands a task leaves to the phase gate: a script name matched by basename against the words of a gate command (`verify.sh`), or several words in a row (`playwright test`). A named command the phase's own `testGate` also runs is left out of the writer's prompt - listed as `Do not run <command>: left to the phase gate.` - and out of the task's recorded gate run (`run-test-gate.py --task`), whichever arm proposed the step; the evidence row lists each under `leftToPhaseGate` with this key as its basis, and a task gate of nothing but such commands records `no-checks`. A named command the phase gate does not hold is still run, by the writer and by the recorded run, each saying it would otherwise run nowhere. The phase gate runs every entry whatever this says. Not a list of non-empty strings is refused by name, by the writer's brief and by a task's recorded run, not read as empty | none: every gate command runs for every task and is listed for the writer to run, except one whose recorded mean outlives the Bash tool's foreground bound (`_evidence_io.FOREGROUND_BOUND_MS`), which the writer's prompt leaves to the drive's gate with that mean and its run count whether or not this key names it |
| `executor.sessionMcp` | Which MCP servers a writer session starts with: a list of project-relative paths to MCP config JSON files (those servers only, each passed to the session as `--mcp-config`), or the word `inherit` (every server your own setup and account carry). A path that leaves the project, or a file that is not there, stops the task before it starts, naming it. The project's own `.mcp.json` is never passed unless it is named here: Claude Code asks you before starting a project's servers, and this list is that approval written down. A reviewer gets no MCP server whatever this says | none: the writer runs with `--strict-mcp-config`, so connectors it has no use for are not in every request's context; its skills are unaffected |
| `review.perTask` | Where a task's three review answers (does the diff do what it asked, was its new test seen red, would an inherited test pass with the behaviour deleted) are given. Under every value, a task whose red-first did not come back `proved` (`could-not-prove`, `not-attempted`, `failed`, or none recorded) gets its own reviewer before it closes, when its risk is one `review.taskReviewRisk` lists; the step driver dispatches it. `phase`: a reviewer is dispatched for every task before its close, a proved red-first included, because red-first proves the writer's reading of the task and not the task — `done` records the intent as `deferred` and refuses an `--intent` word on a close with a commit (a fix task `add --fixes` recorded closes only `not-asked` with its basis); the phase review still answers every task, one already reviewed included, and sign-off, and `close-phase.py` at its own merge, refuse while a task that records a commit lacks its answers bound to it — `close-phase.py` asking the plan it is handed, the worktree's copy on disk and the branch tip's copy the merge brings in, and refusing a tip whose copy records no sign-off verdict, or that it cannot read when the plan is versioned (a plan git never commits is asked through its copy on disk). Under every value, sign-off — the driver's or `/audit:phase signoff` by hand — refuses while a filed phase return holds a `diverges`, `cannot-tell`, `not-proved` or `flagged` answer the driver's `--answer accept --reason` has not settled, and `close-phase.py` refuses to land a phase whose filed phase return holds one while no sign-off verdict is recorded. The followed table names what this does not hold. No phase re-review is owed for a fix task whose own reviewer is filed for the round it holds: that review read its diff. `always`: a reviewer per task before its close, the behaviour before this key existed. `signals`, the cheaper choice: a reviewer only where the red-first proof is not `proved` or the return disagrees with the recorded gate - or where a review this start already recorded is of an older writer round than the one the task holds, since the commit binds it. Recorded on the phase at its first start, so a mid-phase switch does not change that phase; any other value is refused rather than read as the default | `phase` |
| `review.maxRounds` | How many phase reviews a sign-off dispatches before the step driver stops and asks once — `decide round-cap`, printing the findings still open and the rounds' spend from the usage ledger with its rate basis (or `unpriced`): carry every open finding to a task or bug of the plan, one more round, or sign off accepting them open. A re-review is owed only for a fix task whose finding was `med` or `high`, or whose own gate went red, and none for a fix task whose own reviewer is filed for the round it holds; a fixed `low` closes on its green gate, and the triage recommends carrying an open `low` rather than fixing it. Counted from the filed phase returns, so a lost driver state re-derives the count; a positive integer, and 0 is refused rather than read as the default | `2` |
| `review.carryLowsTo` | A task or bug id the drive carries a triage's open `low` findings to under `executor.autonomy`; `null` prints that triage for a human | `null` |
| `review.taskReviewRisk` | The task risks (`low`, `med`, `high`, as `add --risk` records them) whose tasks get a per-task reviewer before they close, under every `review.perTask` value. A task whose risk is not listed closes without one: the drive notes the reason on its start, a close under `always` or `signals` records `not-asked` with that reason, and under `phase` the phase review still answers it at sign-off. A task with no risk recorded is reviewed. `["low", "med", "high"]` reviews every task, as before the key existed. Anything but a list of those words is refused, not read as the default. `reference/config.md` has the detail | `["med", "high"]` |
| `review.taskReviewModel` | The model every per-task reviewer session runs on, over the phase's `review.model`: a full model id, an alias (`fable`, `haiku`, `opus`, `sonnet`), or `writer` - the task's own writer model. Every phase the plugin adds names `review.model: sonnet`, so unset, a task written on `opus` is reviewed on `sonnet`, as before the key existed. The phase reviewer never reads it. Any other value is refused, not read as the default. `reference/config.md` has the detail | unset: the phase's `review.model`, else the writer's |
| `review.budgetUsd` | The per-task reviewer session's own budget in USD, passed as its `--budget-usd`. Unset, the reviewer runs under `executor.writerBudgetUsd` and its dispatch says so; the writer's own budget is never changed by it. A positive number: zero or text is refused, not read as unset. |
| `ci.cadence` | When a long phase asks CI about itself before it lands: `{closes: N, hours: H}`, either or both. When it is due — N closes since the last dispatch, or H hours of phase time since it at the close that makes it due, the step driver pushes the phase tip to `ci/<phase>` and dispatches the workflow there **without waiting**; the run is read at the next close (and at sign-off) and recorded on the phase as `ci` - the sign-off commit carries the last dispatched run's record, with a basis when CI's word could not be had - a red opens the phase's `ci.red` record naming the run, the commit and its failing jobs - it files no bug, and the drive holds sign-off and landing, and a release is held, while it is open - and a run still going is left alone rather than piled on. A cadence naming neither key, or a value below its minimum, is refused rather than read as landing only. `reference/config.md` has the detail | unset: landing only |
| `ci.workflow` | The workflow file `ci.cadence` dispatches on `ci/<phase>` | `ci.yml` |
| `ci.preflight` | The `audit-status --fail-on` conditions the project's CI status step fails on, e.g. `["invalid", "open-high-bugs"]`. Before a `ci.cadence` dispatch the step driver runs `audit-status.py --gate --ci-job --fail-on <these>` locally; a failing gate stops the drive with its words and nothing is dispatched. Anything but a non-empty list of strings is refused | unset: no preflight |
| `ci.pushCarry` | Whether a filed wave member's carry ref (`refs/audit/carry/<taskId>`, the commit holding its work between filing and close) is pushed to `origin`. `false` or absent: the carry stays in this repository, nothing is pushed, and a hand-off to another machine does not carry the work — only a tree-less member on the same clone is recut from it. `true`: the filing pushes the ref (a public `origin` then holds unfinished work), the next drive on another machine fetches it, and closing the task deletes it there. Only the JSON `true` or `false` is read; any other value is refused | `false` |
| `policy.enabled` | Enforce the capability policy below | `true` (and inert — the shipped rules allow everything) |
| `policy.onViolation` | What a violation does: `deny` \| `ask` \| `warn` | `deny` |
| `policy.{skills,agents,mcp}` | Per kind: `{default: "allow"\|"deny", allow: [pattern], deny: [pattern], areas: {tag: {allow, deny}}}` | `default: "allow"`, no rules |

Every key above has a control in the panel, and for most of them it is a box in the **Settings**
tab — grouped into *Paths & gate*, *Write guards*, *TDD reminder*, *Usage & pricing*,
*Audit trail*, *Execution order*, *Travelling with the repo*, *Executor's own gate* and
*Review*. Both
directions are build failures rather than discoveries:
the panel's own suite derives the form's controls from `_config_rules.py`'s key sets, so a key
documented here and unreachable there fails, and `_config_rules.config_vocab_drift()` compares
those same key sets against the schema and against the table above, so a key the plugin
*reads* and this page does not publish fails too. That second direction is new; `ui.theme` and
`priority.maxTier` were both live and unpublished before it existed.

Some keys deliberately have no Settings box — the exemption list is in the suite that would
otherwise fail each one, which is what keeps it from outliving its reason. `policy` is not a
value with a box but a rule set whose meaning is the verdict it produces for each installed
capability, so it has its own
endpoint (`/api/policy`, which serves those verdicts) rather than a generic text field. Legacy
`enforce` has no checkbox because the `planGate` select **is** its control — the select's
preset reads the legacy flag, and choosing a tier writes `planGate` while deleting `enforce`,
one statement of the gate's tier instead of two contradicting ones. And `ui.theme` belongs to
the **Appearance** tab, a token editor with a live preview and a contrast check; a text field
here holding a theme name beside it would be a second control writing one key, free to disagree
with the tab about which theme is on.

### Capability policy — `policy`

Which **skills, subagents and MCP tools** may be used in this repository. Shipped inert: every
kind defaults to `allow` with no rules, which cannot refuse anything, so a repo that writes
nothing behaves exactly as it did before 0.30.0.

```json
"policy": {
  "onViolation": "deny",
  "agents": {"default": "deny", "allow": ["audit:*", "code-reviewer"]},
  "mcp":    {"deny": ["mcp__prod-db__*"]},
  "skills": {"areas": {"api": {"deny": ["deploy-*"]}}}
}
```

Patterns are case-sensitive globs against the name the call uses: the Skill tool's `skill`
(`dataviz`, `audit:next`), the Task/Agent tool's `subagent_type` (a call naming none is
`general-purpose`), or the **whole** MCP tool name — so `mcp__github__*` is how you name a server.

Resolution, in order — and every verdict prints the rule that produced it:

1. **audit's own** commands, skills and agents are allowed whatever the policy says.
2. **deny** wins over allow — project-wide, or from any area with work in progress.
3. **allow** — project-wide, or from any active area (several active areas *union* their allow
   lists: the more permissive answer, deliberately).
4. **default** for the kind.

A pattern that matches nothing installed here is a quiet no-op — usually a typo or a removed
tool. `/audit:doctor` warns about such **dead patterns** (against this machine's discovered
inventory, with the honest hedge that a teammate may have the tool), and the panel's Policy
tab marks them beside the rules as written. Advisory both places, never a refusal.

`areas` rules are scoped to a `meta.areas` tag and are in force **only while a phase carrying that
tag has work `in_progress`** — a hook sees a tool name, not a directory, so "in this area" can only
mean "while this area is being worked on".

`/audit:doctor` reports it: whether it is inert, whether the plan references a skill the policy
would refuse (which would otherwise surface at phase sign-off), and whether the guard has ever
actually run here. `/audit:panel` → **Policy** is the same thing as a form: every discovered
capability with its verdict and the reason for it, the block itself listed in resolution order,
and the four limits above one click away — see the [control panel](#control-panel).

**What it does not do** — stated in full in [SECURITY.md](../../SECURITY.md): it governs the tool,
not the knowledge; it holds only while the plugin is enabled; subagents do not inherit parent hooks
on every Claude Code version, so inside one it may be advisory; and hooks cannot gate hooks. The
plugin's own components are not deniable through its own policy — a rule aimed at them is reported
as a finding rather than silently ignored, because *not removable quietly* is a claim this can
keep and *unremovable* is not.

### The manifest's `meta` block

`meta` is the manifest's global configuration — it keeps everything project-specific out of the
commands. All fields are optional except `version`; the orchestrator resolves them at run time.

| `meta` field | What it's for | Default |
|---|---|---|
| `version` | Manifest schema version (**required**). | `2` |
| `repo` / `title` | Repo name + human title (title heads the report + browser tab). | — |
| `developmentBranch` | Branch phase branches fork from and merge back into. | `main` |
| `branchPrefix` | Prefix for per-phase branches → `audit/<phaseId>-<slug>`. | `audit` |
| `merge` | What sign-off does once a phase's tasks are done — `{auto, removeWorktree, deleteBranch}`. **Absent reads as ON, per key**, so an existing plan behaves exactly as it did. `auto: false` is human-in-the-loop: the phase is reviewed, gated and committed, and the run stops before the merge and prints the command (that is a success, and nothing is stamped). | all on |
| `gitRoot` | Git repo root relative to the project dir (set when git lives in a subdir). | `.` |
| `reviewSkill` | Skill run at phase sign-off; `null` → tests are the signer. | `null` |
| `areas` | Registry of the areas a phase's `area` tag can name — `{tag: {root, description, reviewSkill?, skills?}}`. See below. | — |
| `runtimeBoot` | `{appRootPath, launch, verify}` smoke gate; `null` → skipped. | `null` |
| `nodePreamble` | Shell prefix run before build gates (e.g. `nvm use`). **`run-test-gate.py` applies it itself** — it spawns its own shell per command, so a preamble exported into a different one reaches nothing; prepend it yourself only to a command you type by hand. | `null` |
| `commit` | `{type, coauthor}` commit-message conventions. `coauthor` set asks for a task commit's `Co-Authored-By` trailer, which names the model the usage ledger recorded as that start's executor, or is left out when none is recorded; its own text is never written. A record commit (`--state`, sign-off) carries none. | `{chore, null}` |
| `buildCommands` | Map so gate entries like `test` resolve to a real command. More keys are **offered, never added**: `python3 scripts/status/_gate_feed.py --list-offered` names them (`provesCanFail`, `claimsMatchCode`, …) — the checks this project's own history learnt the hard way, each with what it asks of a change and what it costs to run. An entry that is a read of the diff and not a command (`claimsMatchCode`, or any value beginning `review-only:`) never enters a task or phase gate: derivation leaves it out and says so, the gate runner records it as not a command and stays green, and the sign-off reviewer's brief carries its sentence as an instruction. `/audit:init`'s recon step asks before any of them lands; a plan that declines them all is unchanged in every byte. | — |
| `ado` | Azure DevOps connector for `/audit:sync` + the orchestration echo — states, sprints, Remaining Work, comments; editable in the panel's ADO card (never store credentials). | `null` |
| `reportSummary` | Narrative shown in the report's **Summary** box (usually supplied read-only via `--summary-file`). | `null` |
| `reportBasename` | Custom report filename, e.g. `q3-audit` → `q3-audit.html/.md`. | `audit-report` |
| `reportGitAuthors` | `false` keeps git out of the report's "worked by" cell: a task's authors come from the usage ledger and the shared journal only, and a recorded commit SHA is never looked up for its author. | on |
| `phaseGate` | `{always, exclude}` — what a **new** phase's gate defaults to, and the one declared way to narrow it. `always` puts the named `buildCommands` keys first, in the order given; `exclude` leaves the named keys OUT (`always` outranks `exclude`: a key in both stays IN). Absent means today's behaviour exactly — every `buildCommands` key, in `buildCommands` order. | `{}` |
| `gateBudgetMs` | Advisory per-run cost budget (ms) for a phase's gate, read by `/audit:doctor`'s gate-economy row against a gate that has never failed. Absent means nothing is graded on cost. | `null` |
| `muted` | Quarantine: `[{test, reason, owner, until, bugId}]`, written only by `audit-task.py mute`/`unmute`. A muted suite still runs and is recorded, and a failure the mute may cover does not fail the run until `until` passes — see [Quarantine](#quarantine--metamuted). Absent means nothing is quarantined. | — |
| `trailSince` | The time from which the [audit trail](#audit-trail) claims to be complete. `/audit:task start` stamps it on a plan that has none and leaves it alone afterwards; `/audit:task trail-since` moves it and journals a `plan.trailSince` row; an event older than it with no journal row is a warning, not a finding. | absent: no complete trail claimed |

**No state a plan reaches may make the sign-off gate run FEWER suites than it does today, unless
the plan declares that narrowing and the gate itself prints it.** `meta.phaseGate.exclude` is the
one declared way to drop a `buildCommands` key from a new phase's default gate, and dropping every
key that runs a test suite is a decision a reader is owed rather than a silence: `run-test-gate.py`
prints `PHASE GATE RAN NO SUITE` when none of the steps it actually ran carries a recognised test
runner's summary, and the `excluded:` line names exactly the keys `exclude` dropped from THIS run
— never the whole declared list, so a phase whose `testGate` still carries a since-excluded key is
not told it skipped a suite it in fact ran. **`suiteReader`** is the predicate that decides
"suite-running" for both lines: the same counts reader (`run-test-gate.summary_reader`) the gate
already runs to count checks, recorded per step in the evidence row rather than guessed from a
gate entry's spelling — a wide key like `npm test` is not test-shaped by its name alone.

Per-phase, `desiredOutcome` states what success looks like — `/audit:status` shows it, task
subagents receive it, and sign-off must address it.

### Monorepo areas — `meta.areas`

A phase's `area` tag groups it in status, report and panel. **Registering** that tag gives it
properties:

```json
"areas": {
  "api":    {"root": "services/api", "description": "Django service",
             "reviewSkill": "backend-review", "skills": ["python-conventions"]},
  "mobile": {"root": "apps/mobile",  "description": "Expo app"}
}
```

`root` is relative to the project dir, like `task.files`. `/audit:init` proposes a registry when it
detects a workspace (pnpm/yarn workspaces, turbo, nx, lerna, `go.work`, a Cargo workspace, a `.sln`)
and tags the phases it generates.

Three things resolve against it:

- **Review skill** — `phase.reviewSkill ?? meta.areas[tag].reviewSkill ?? meta.reviewSkill`. The
  first level that is **present** answers; an explicit `null` is an answer (skip review), not a
  fall-through.
- **Executor skills** — `meta.defaultSkills` first, then the phase's areas' `skills`, then the
  `skills` of every area whose `root` holds one of the task's declared files, then `task.skills`,
  deduped, first occurrence wins (the widest level loads first).
  `task.skills: null` is the explicit opt-out — an answer, not a miss — and STOPS the area
  default; `[]` or absent means unconsidered, and the validator warns (never refuses) when a
  task resolves to zero skills without having answered.
- **Advisory owner** — `meta.areas[tag].owner`, written the way `usage.authorMode` records authors
  (git `user.email` under the default mode): who to coordinate with, never an assignee. Advisory
  only — when someone else edits a covered file in an owned area, the plan gate adds a
  once-per-session heads-up; `/audit:status` and the panel display it; nothing gates or assigns.

With several tags on one phase, **written order decides**. `/audit:status` prints the resolved
reviewer and where it came from (`review: backend-review (area api)`), and `/audit:doctor` warns
when a root is not a directory or a phase tag has no entry.

**Registration is optional in both directions and nothing is deprecated by it.** A free-text tag
with no entry stays legal — the validator warns only in a manifest that registers areas at all,
where an unregistered tag is nearly always a typo — and a registered area no phase uses is fine
too. A single-app repo writes none of this and behaves exactly as before.

**Areas filter every surface, through one read-time join.** A ledger row carries a `phaseId`, the
phase carries the tags, and nothing about an area is ever written into a row — so re-tagging a
phase re-attributes its whole ledger history on the next read, no backfill, because area is a
property of the plan, not of the moment the tokens were spent. On that one join: `/audit:status`
prints a `BY AREA` block (per tag: phases and done/total tasks, with an `untagged` footer);
`/audit:usage` takes `--area <tag>`, shows a `BY AREA` table in the dashboard and carries `byArea`
in `--json`; the report grows area chips that gate phases like the status chips do and travel in
the shareable hash as `a=`; and the panel's Usage tab gains an area select beside the other
filters. Two honest edges, stated wherever they apply: a phase tagged with several areas counts
under **each** of its tags, so area rows can sum past the total; and `untagged` is a real bucket —
phases with no tags, phases the plan does not know, and rows that never carried a phase.

| An area chip on: tagged phases stay, the rest — untagged included — are gone, and `a=` rides the hash |
|---|
| [![the example report filtered to one area: the chip is pressed, only the phases carrying that tag remain](../../docs/screenshots/areas.png)](../../docs/screenshots/areas.png) |

## Reports

`/audit:report` renders the manifest to a shareable report — **one self-contained file, zero
network fetches, read-only** (it never mutates the manifest). Under the hood it runs:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/report/render-report.py" <manifestPath> \
  [--out-dir DIR] [--format html|md|both|artifact] [--summary-file PATH] [--basename NAME]
```

- **HTML** — collapsible phase rows (a 40-phase audit opens as ~40 lines, not one endless scroll),
  a phase text search + phase-status chips, a per-phase task-status filter, click-to-sort columns,
  a **Save as PDF** button (browser print, all phases expanded, either orientation), and a
  **Download .md** button.
  Every manifest value is HTML-escaped; the page fetches nothing.
- **Markdown** (`audit-report.md`) — renders inline on GitHub / in PRs.
- **Summary box** — pass `--summary-file` (a 2–4 sentence narrative) or set `meta.reportSummary`;
  `/audit:report` composes one for you. The quantitative "Overall" line is always present.
- **Filenames** — default `audit-report.html/.md`; override with `--basename` or `meta.reportBasename`.

### Sharing it as a link — `/audit:report --share`

A file on disk is shareable only by sending the file, and `file://` links do not travel. `--share`
publishes the same report as a **Claude Code Artifact**: a URL a reviewer opens in a browser,
having installed nothing.

It asks first, every time, and names what is in the page before publishing — phase and task
titles, `desiredOutcome` prose, the file paths under audit, commit hashes, open bugs, and the
spend when `usage.showCost` is on. A `--share` in the arguments is a request, not consent. The page
is private until you share it from its own menu.

Mechanically it is `--format artifact`, which writes `<basename>.artifact.html` beside the normal
outputs and never overwrites them. That file is the report without a document wrapper, because the
host supplies its own `<!doctype>`, `<head>` and `<body>` — publishing the standalone file would
nest a second document inside the first. It also withholds the report's own theme toggle, since
the host owns the theme there and stamps the same `data-theme` attribute; the report's stylesheet
already answers to it in both directions, so the viewer's choice wins.

Re-rendering an audit and publishing it to the **same** URL is the intended loop. A stale audit
link that still resolves is worse than no link at all.

See the [live demo](https://aleksandarbisevac.github.io/claude-plugins/) and the
[worked example](../../examples/). The same script runs headless in CI to publish the report as an
artifact (see `docs/examples/azure-pipelines.yml`).

## Token usage

The most common question testers ask is "what did that cost?" — so the plugin meters it.

**You can answer it before installing anything else.** `--backfill` reads the Claude Code
transcripts already in `~/.claude/projects/`, so it works in a repo with no manifest, no
config and no prior runs. It runs no agent and no analysis — a script reads the files and
prints a table, so it costs one ordinary turn — and the only thing it leaves in the working
tree is a self-ignoring ledger under `.claude/usage/` (`ensure_ledger_dir` in
`scripts/usage/usage_ledger.py` drops a `.gitignore` marker inside on creation, so `git
status` stays clean):

```bash
/audit:usage --backfill               # no agent: past spend, from transcripts already on disk
```

Expect every row to read **Uncategorized**. Native tooling can price a *session* or a
*model*; attributing spend to a **phase and a task** requires a plan to attribute it to,
which is what the manifest is for. Once phases run:

```bash
/audit:usage                          # the dashboard
/audit:usage --by task --since 7d     # one focused table, last week
/audit:usage --by month               # spend by calendar month
/audit:usage --author sara@acme.io    # who spent what
/audit:usage --area api               # one area's spend ('untagged' works too)
/audit:usage --json                   # for CI (byMonth, byArea, monthly included)
```

```
USAGE  repo acme-store   window last 30d (2026-07-07 -> 2026-08-06)

  Total   122.2M tokens   ~$119.29 equiv   928 msgs   8 sessions   3 authors
          in 58.3K - out 1.2M - cache write 6.2M - cache read 114.7M   (cache hit 95%)

  BY PHASE                    tokens     cost   msgs  share
  P4   Report accessibility   29.8M    $27.87    198  [##########........]  24%
  P1   Manifest sharding      26.2M    $25.03    176  [#########.........]  21%
  Uncategorized             921.6K     $5.70     31  [..................]  <1%
```

**How the numbers are obtained.** Claude Code does not hand token counts to hooks, but it does
hand them a `transcript_path`, and the transcript records `usage` per assistant message. A
`Stop` / `SubagentStop` / `SessionEnd` hook tails that file from a saved byte offset and appends
to `.claude/usage/<YYYY-MM>.jsonl`. One trap is worth naming: a single `usage` block is repeated
across every transcript entry sharing its `message.id`, so anything that sums entries naively
over-reports spend by roughly 2.4x. The ledger dedups by message id — but a subagent's repeats of
one id are not identical the way a main session's are: its `output_tokens` grows across them,
with or without a `stop_reason`, so the ledger keeps a running per-field tally for every id still
in its ring and a later entry adds only what it exceeds that tally by, never the whole count
again. A selftest pins both halves.

**What a cost figure says about its own rates.** Every cost is printed beside one rate phrase
(`rate_basis_phrase` in `scripts/usage/_usage_economics.py`), and the phrase states what the
figure rests on rather than only naming a table. It says how many rows were summed at the rate
stamped on them when they were written and how many were priced again at the rate in effect on
their own date. It also counts the rows that keep the figure they were stored with. It states
the routing every rate assumes:
rows are priced at global routing; the ledger does not read a request's inference geo.
The transcript does carry that field, but the ledger keeps only token counts and the model, so a
request pinned to one region is priced as if it were not. Tokens on a model no rate covers are
**unpriced**. They are never summed as `$0.00`: the phrase says how many tokens a total leaves
out and on which models, and a row whose every token is unpriced reads `unpriced` in its cost
cell — in `/audit:usage`'s tables, the report's ranked lists and Markdown tables, and the
panel's ranked lists.

**Claude Code's built-in git instructions cost cache on every turn that carries them, and a
plugin cannot turn them off for you** — `plugin.json` carries only `agent` and
`subagentStatusLine`, nothing that reaches `includeGitInstructions` or
`CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS`. **Set `includeGitInstructions: false` in the project's
own `.claude/settings.json`** rather than at user level: a user-level setting removes them
from every session on the machine, including ones that are not this plugin's, while a
project-level one is scoped to the repository that actually knows it does not need them — every
mutating step here goes through `/audit:*` and the hooks, never git instructions a human typed
by hand. `/audit:doctor`'s `git instructions` row reads the effective value back (env var, then
`.claude/settings.local.json`, then `.claude/settings.json`, then the user's own) and names
which one decided, so the recommendation above can be checked rather than taken on faith.

**The driver commits, the executors never do.** A task's own work lands under an orchestrator's
worktree with no commit of its own; the driver script (`drive-phase.py`) is what runs `git
commit` once the filed return has been checked, by script rather than by an agent typing the
command — see the table above ("The subagent does not commit; the orchestrator does") for the
same rule stated as a guard.

**A phase boundary is a context boundary.** Driving several phases back to back in one
never-cleared orchestrator context buys nothing: everything a phase needs lives on disk
(manifest, journal, evidence, drive state, briefs), and a long-lived context pays to re-read all
of it on every further request. So `/audit:phase`'s own loop states it as the step: once a
`done` print carries `chain: clear context, then re-enter with /audit:phase <next>`, clear
context and run that command fresh rather than continuing the same conversation into the next
phase. `/audit:status` and the step driver's own entry view name what that costs while you
decide: `orchestrator context: <tokens> tok (<model>)`, read from the live session's own
transcript via `$CLAUDE_CODE_SESSION_ID` — or `orchestrator context: unknown (<reason>)` when the
transcript cannot be read, never a guess, and absent entirely outside a live session. Past the
model's own long-prompt cliff, the same line prices what one further request this size would cost
at the dated table.

**Attribution**, most precise first — nothing is ever dropped:

| Level | How | Precision |
|---|---|---|
| task | each subagent has its own transcript, labelled with the task id — or, for an agent that was continued rather than replaced, the task named on the first line of the message that handed it the next one | exact, even for parallel tasks |
| phase | the session that claimed the phase (`phase.claim.sessionId`) | orchestrator spend |
| window | exactly one task's `startedAt`/`completedAt` window contains the message | best-effort |
| unattributed | everything else — ad-hoc edits, `#no-plan`, pre-install sessions (shown as **Uncategorized**) | still counted |

A repo that has not run a phase since installing will show everything as **Uncategorized**. That is
the design, not a failure: off-pipeline work is exactly what you would otherwise never see.

**Month by month.** One function (`monthly_activity`) rolls the calendar up — ledger spend beside
plan progress: tasks by their `completedAt` month, bugs by `reportedAt`, fixes by the month their
linked task completed (the same derivation the bug list uses), phases by `mergedAt` — and three
surfaces render it, so their numbers cannot drift: a `MONTHLY` table in the CLI dashboard, a
Month-by-month table in the report's Usage section, and a clickable Monthly card in the panel that
scopes the view to the month you pick. All three appear only once the ledger spans two calendar
months — a one-month table would restate the totals — and all three state the same scope split:
ledger columns follow whatever filters are in force, plan columns count the **whole project** by
event month. `--by month` groups any focused table the same way, `--json` carries `byMonth` and
`monthly`, and the panel's chart adds a **last 12 months** preset plus a forced day/week/month bin
(calendar months, not 30-day windows).

| The panel's Monthly card — ledger columns that follow the filters, plan columns that count the whole project |
|---|
| [![the Monthly card: tokens, cost and messages per calendar month beside project-wide tasks done, bugs, fixes and merges](../../docs/screenshots/panel-monthly.png)](../../docs/screenshots/panel-monthly.png) |

**Cost bands.** Tasks are sorted into `typical` / `high` / `outlier` by what they cost, and the
threshold is the project's **own** median and p90 — so it means something on day one with no
configuration and re-calibrates as the work grows. Pin absolute numbers instead with
`usage.bands.highUSD` / `usage.bands.outlierUSD` when you have a real budget (the panel's
**Settings → Usage & pricing** edits the pair and checks it as you type); a malformed or
inverted pair falls back to the relative basis rather than banding anything wrongly. Below five
completed tasks nothing is banded at all — percentiles off three samples are noise, and a
confidently wrong band is worse than none. Every surface prints the thresholds it used, because
"this task is an outlier" is a claim and a claim whose basis is invisible cannot be checked.

Not to be confused with a task's `risk`, which is the risk of the *change* and is what model
routing compares within.

**One recommendation, heavily gated.** Where the ledger's own evidence supports moving work to a
cheaper model, all three surfaces say so:

```
WHAT THE EVIDENCE SUPPORTS
low work is running on claude-opus-5 - 7 task(s) at 1.0 mean attempts
  those same tokens cost $94.65 at claude-sonnet-5 rates vs $157.75  ->  $63.10 less (40%)
  claude-sonnet-5 has already run 5 task(s) in this band here, at 1.0 mean attempts
upper bound, not a forecast: the same tokens re-priced at the other model's rates
```

Every condition exists to stop this becoming the glib advice the routing table was built to
avoid. It compares **within one risk band** only, because hard work is routed to the strong model
on purpose. The cheaper model must already have run **at least three tasks in that band in this
repo** — otherwise "sonnet would be cheaper" is a price-list observation, not a finding. Its mean
attempts must be no worse, because a model that retries twice is not cheaper. Both models need
real rates in the table — an unpriced model (no row at all) is excluded rather than guessed
at. And the saving must clear both a percentage
and an absolute floor. On a well-routed project the output is silence, which is the correct
answer rather than a gap.

The figure is a **re-priced counterfactual, not a forecast**: the same token counts at the other
model's rates, both sides at today's prices so they share one rate epoch. A different model would
not emit the same tokens, so it is an upper bound.

**Per-phase budgets.** Put `budgetUSD` on a phase and the report and panel show spend against it:

```json
{ "id": "P1", "title": "Auth hardening", "budgetUSD": 40, "tasks": [ … ] }
```

```
Budget
P2 Input validation   ██████████  130%   $32.53 of $25.00 · over
P1 Auth hardening     ███████░░░   70%   $28.22 of $40.00
All budgeted phases                      $60.74 of $65.00
2 phase(s) have no budgetUSD set and are not listed — they are not phases at zero.
```

This ties spend to the **plan** rather than to the calendar, which is the comparison a
manifest-driven pipeline can make and a date-range dashboard cannot. It is optional and the block
renders only when at least one phase declares a budget. Phases without one are counted in a
footnote rather than drawn as a bar at 0% — an unbudgeted phase is not a phase at zero. The bar
caps at the track but the percentage does not, so an overrun reads as 130% rather than as a bar
that merely looks full. `budgetUSD` must be a positive number; `0`, a negative, a boolean or a
string is a validation finding, not a silent "no budget".

**A budget can gate, not just report.** Three surfaces read the same computed block, so they can
never disagree about what counts as over:

- **`/audit:status`** prints a line per budgeted phase, flagged `WARN` at 80% and `OVER` at 100%.
- **The pipeline**, with no Claude session involved:
  `audit-status.py <manifest> --gate --fail-on over-budget` (or `budget-80`) exits 1 and names the
  phase and both numbers — `P2 at 130% ($32.53 of $25.00)` — because "2 phases over budget" sends
  the reader hunting for which.
- **A run**, interactively: at 80% the orchestrator says so once per phase per session; at 100% it
  **asks before starting the next task** — continue, stop and resume later, or raise `budgetUSD` to
  a number you give it. It never raises the budget for you.

Neither budget condition is in the `--gate` default. Spend is a signal, not a defect: a phase at
105% may be entirely justified, and failing someone's merge over it unasked is how a gate becomes
something people switch off. Opt in when a budget is a commitment rather than an estimate.

The interactive gate is on **starting** work, never on finishing it — a task already mid-edit is
not interrupted for spend, because stopping there strands a half-finished change. And no budget
surface says anything when `usage.showCost` is false: naming dollars would leak exactly what that
setting exists to hide.

**One advisory, once.** When the task in flight passes `outlier`, the metering hook says so — in
the session, while there is still time to split or re-scope it:

```
[audit] P1.9 has cost $225.00, past this project's p90 completed task ($5.00).
        Consider splitting it or re-scoping before the next attempt.
        This is advice, not a gate — nothing is blocked.
```

It fires once per task per session (a warning that repeats every turn is a warning nobody reads)
and blocks nothing. A `Stop` hook could not block even if it wanted to — in that contract
`decision: "block"` means "do not stop, keep going" — and stopping a task mid-edit on spend would
strand a half-finished change, unlike a plan or test gate, which are recoverable.

**And one line at the end.** On `SessionEnd` the same hook says what the session cost, where the
work happened rather than only in a dashboard you have to remember to open:

```
[audit] this session: 250.2K tokens · ~$6.01 · 2 messages · 1 task(s): P1.9
```

A session that recorded nothing says nothing — reading code and asking questions should not
produce a row of zeros. When some of the session's rows could not be priced again and kept the
cost stored when they were written, the line says how many, beside the cost; the advisory says
the same of the ledger its threshold is read from.

**Export from the panel.** `/audit:panel` has an **Export report** button that renders the
standalone HTML report and its Markdown twin, then opens it. The report already carries
Save-as-PDF via its print stylesheet, so there is no PDF machinery involved. It is served back
through the panel's own origin: a browser will not follow a `file://` link from an `http://`
page, so handing over a filesystem path would be a button that silently does nothing.

**Cost is labelled `equiv`.** It is computed from a price table in
`.claude/audit.config.json` (`usage.pricing`, USD per million tokens), not from a bill —
subscription plans carry no per-token charge. Keeping the table in config means a rate change is
a one-line edit in your repo, not a plugin release. A row is **stamped**, at write time, with the
rate it was priced at (the dict itself, not just the dollar figure), that rate's own
`effectiveFrom` when it came from a dated row, and the table's own `asOf`/source — and the ledger
is never rewritten, so a later rate change can never change what an old row claims it cost: a
stamped row is re-summed from its own stamp, exactly as written, however many times the table
changes afterwards. An older row written before the stamp existed carries none, and is priced
again at read time, at the rate in effect **on that row's own date** (never "today") against
whichever table the resolver chose; a row that cannot be priced again that way is counted beside
the cost rather than mixed in. A model with no row at all — shipped, declared, or a project's own
`_default` — prices to nothing: its tokens are counted, its `costUSD` stays unset, and every
surface says `unpriced` beside its tokens, with the total naming how many tokens that leaves out.

**Privacy.** Rows carry counts, model ids, timestamps, branch and author — never prompt content.
Transcripts are read-only. `usage.authorMode` accepts `email` (default), `name`, `hash`
(pseudonymous but still groupable) or `none`; `usage.enabled: false` turns the whole thing off.
The ledger ignores itself by default — every writer drops a `*` .gitignore inside the dir
(unlike the journal, which must be tracked), and `/audit:doctor` warns about a ledger file
that is tracked and says to `git rm --cached` it, because the rows carry person identities.
**A team does not share the ledger; it shares the journal.** Every committed `session.ran`
journal row carries its session's author and the per-model token totals, under
`usage.authorMode` (how the person is spelled) and `usage.shareInJournal` (on by default;
`false` keeps the author, cost and per-model tokens off rows written from then on), so each
clone that pulls the journal sees every teammate's spend per person without a single ledger
file being tracked. Nothing here forces an ignored ledger file into git or sets a merge rule
on one: the journal is committed by the pipeline already, and `.cursors` and the monthly
`*.jsonl` stay on the machine that metered them. What the shared rows cannot give is the ledger's per-turn detail —
one total per session and model, one timestamp, no cache, hour or agent split — which is why
the tiles, the trend and the phase and model charts stay ledger-only.

**Who spent it, honestly scoped.** Tasks carry no assignee field, so a person is read off one
of three bases, and every surface says which one it used rather than blending them:

* **git** — the author of the commit a task's work landed in (the commit the plan records, else
  the commit whose `Audit-Task` trailer names the task), spelled as `usage.authorMode` spells a
  person. It is the one basis any clone can answer, and it is what the task table's author cell
  reads first, in the report's task drawer.
* **the shared journal** — the committed `session.ran` rows' author and per-model tokens. It
  fills a task's cell when git has no commit for it in this clone, and it is the second source
  of the per-author spend views in the report and the panel (below), counted only for a session the local ledger does not
  already hold, so a session in both counts once.
* **the local ledger** — this machine's per-turn rows. It fills a task's cell when git has no
  commit for it, and the per-author spend views count it first, so on the machine that ran a
  session the ledger wins.

The per-author spend views of the report (By author, the author chips, each author by model) and
the panel (the Author select and the person header) read the ledger plus the journal's sessions
the ledger lacks, and print how much of each figure came from which. `/audit:usage --by author`
counts this machine's ledger only. A task
cell is not a spend figure: it names who did the task, and it is left out when none of the three
bases names anyone, never filled with a guess.

Sessions that plugin 3.6 through 3.9 ran wrote no `session.ran` row, so their spend sits in
`unattributed` and no basis above can place it. `/audit:usage --place-sessions` places those
rows once, onto the task their stream file under `<stateDir>/sessions/` names; a second run
places nothing and says so. It rewrites the ledger's month files, which stay local, so run it on
each machine whose past you want attributed.

The report's Usage section grows **author chips** (only when those views hold more than one
author, since a set of one has nothing to compare) that scope that section's per-author views and
nothing else — the tiles and trend above stay project-wide, the task table has no author to filter
by, and the page says so. The panel, where the author filter already is the drill-down, adds a
**person header** when one is selected: their all-time share of the spend, models used, phases and
tasks touched with a status split, and active range — all-time on purpose, because the tiles below
already answer the filtered question.

| Author chips in the report (one selected, the section scoped) | The panel's person header (all-time strip + status split) |
|---|---|
| [![the report's usage section with one author chip pressed: the summary line names them and the per-author views narrow to their row](../../docs/screenshots/authors.png)](../../docs/screenshots/authors.png) | [![the panel's usage tab with an author selected: a person header states their all-time footprint and touched work above the filtered tiles](../../docs/screenshots/panel-person.png)](../../docs/screenshots/panel-person.png) |

The same data drives a **Usage section in `/audit:report`** (stat tiles, per-phase stacked bars by
model, a daily trend, a day x hour heatmap with **calendar navigation** — day/week/month/year,
arrows bounded by the data, the shown period always named — author chips and the month-by-month
table) and a **Usage tab in `/audit:panel`** with live
filtering by model, author, phase, task, agent, attribution, area, free text and an absolute date
window, sparklined KPI tiles with a trend against the previous period, **the same
calendar-navigated heatmap** driven by the persisted filters, and **Export CSV** of
exactly the rows behind the current view. The report adds a **header filter row** in its top bar
(author, area, a worked-from/to date range — each labelled with the section it narrows, every
choice a shareable `#` link that prints as a named line), renders **Ready now as a definition list** (id, title, area chips, what cleared it),
splits long plans into **active / pending / archived segments** behind a named **View**
(active & pending, archived, all — the archive holds both terminal states, `done` and
`cancelled`) with per-segment **CSV export, chart PNG export (redrawn from data) and
print-to-PDF of one segment**, and shows each area's registered **owner** beside its tag —
advisory, the panel's own wording. Each task row **opens in place** for the parts a table
cannot hold: the full outcome, both timestamps, the whole commit sha (one press copies it),
the model, the work item and what the task waits on. A search that matches rows the current
view hides says so, and offers the one press that shows them; the view and every filter
survive a reload, including over `file://` where the URL fragment cannot be written.

**Does the plan pay for itself?** That is the argument the whole product rests on, and it is
exactly the kind of claim this README refuses everywhere else without a basis — so rather than
assert one ratio, `/audit:usage --json` carries a `planCost` block naming the comparisons
that are actually honest, each **answered or refused on its own**:

* a task's own **narrowed** gate against its **phase's** gate, on the same task — from the
  [test evidence](#test-evidence) ledger's `gateSource`;
* a gate run that **reused** a verdict against the run it repeated — from the same ledger's
  reuse identity;
* one task's **spend** against the spend of its **sibling tasks in the same phase** — from this
  section's own ledger, reusing cost bands' sample floor scoped to one phase instead of the
  whole project.

A single number here would be the most quotable figure this product could print and the least
checkable, so there isn't one: each comparison names its subjects (which task, which phase,
which run) when the history supports it, and says so plainly when it does not —
`"verdict": "could-not-prove"`, never a ratio computed over a history too thin to carry it. Run
it over your own project's ledgers to see which of those comparisons yours can answer:

```bash
/audit:usage --json | python3 -c "import json,sys;print(json.dumps(json.load(sys.stdin)['planCost'],indent=2))"
```

An ordinary gate run measures a task's gate under exactly the scope its manifest declares, and a
tree is only ever reused when its content, its declared gate and its declared files all match a
prior run — so the first two comparisons need a **deliberate** second run under the other scope,
or a genuine repeat, before they have anything to compare. On a project too young to have taken
either, the honest answer is that history does not carry them yet, not a ratio built from what
little there is.

## Audit trail

Who changed the plan, when, and to what. The plugin's own commands and the panel's saves
append a row to an append-only, hash-chained journal for each change they make to the
manifest (index or phase shard) and to `.claude/audit.config.json`; with `journal.enabled`
true the `journal-writes.py` hook also appends one for every tool call that writes either.
Each row carries the change, the person, the session, how the write arrived, and a hash of
the document it left behind. Unset is the default, and it records no tool call: a write no
command made shows up to `verify` as a document that changed since the last row that recorded
it, not as a row. The plugin also appends rows about what ran and what was decided,
listed under [*Rows about sessions, gates and drive decisions*](#rows-about-sessions-gates-and-drive-decisions).

```
docs/audit/journal/2026-08.<writerId>.jsonl        # one file per writer per month
{"v":1,"ts":"2026-08-10T09:12:44Z","actor":{"author":"dev@example.com","via":"panel",…},
 "action":"composition.write","target":"docs/audit/audit-plan.json",
 "summary":"1 change(s): P1.2 model: sonnet -> opus","stateHash":"sha256:…",
 "prev":"<the row before this one>","hash":"<this row>"}
```

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/audit-journal.py" verify   # 0 intact · 1 broken
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/audit-journal.py" show --limit 20
```

`verify` catches an **edited**, **deleted** or **reordered** row (the chain breaks at that
point), a file **renamed** into another writer's slot (the first row's `prev` is derived from
the file's own name), a **torn tail** from an interrupted write, **out-of-band drift** —
a manifest that moved with no row to explain it, which is what a shell write or a `git
checkout` looks like from here — and, once a journal file has been committed, a **rewritten
committed past**: every row the committed copy carries must still be in the working copy,
with its content unchanged and in the same order, so the "rewrite the whole file and
recompute every hash" forgery stops verifying the moment the journal is in git. (A
byte-for-byte prefix is still the fast path, since it implies presence, content and order at
once; it stopped being the *rule* when `merge` began re-linking rows.) It also catches a
journal file **git tracks that is not in the working tree at all** — the one thing every pass
above walks past, because they all read the files that are on disk and a deleted file has no
rows to read. `/audit:doctor` runs the same check; a broken chain, a changed committed past
and a tracked file that is gone are its only journal FINDINGs, because they are the only ones
that cannot happen by accident.

**Tamper-evident, not tamper-proof**, and the difference is the whole honest claim: absolute
immutability of local files does not exist — you own the disk, and with no secret key (there
is nowhere on your own machine to keep one you cannot read) a forger who rewrites every hash
forward produces a chain that verifies. The ceiling is tamper-evidence plus **three
cross-anchors** that have to be forged *consistently*:

1. the **hash-chained journal** itself, with its field-level diffs and completion records;
2. **git history** — the journal is staged into every task commit, so its committed past is
   pinned by every clone that has it;
3. the **usage ledger**, re-derivable at any time from Claude Code's own read-only
   transcripts (`/audit:usage --backfill`) and joined to tasks by `taskId`.

A forger must rewrite all three and keep them agreeing; a single-surface forgery — a
hand-flipped `done` with no `task.complete` row, a fabricated `task.commit` SHA git has
never seen, a rewritten journal whose committed past changed — is a `/audit:doctor` FINDING
(`check_completions` and the journal check). **Insertion is the exception, and it is a
WARNING rather than a FINDING**: a row spliced in *between* committed rows, with the file
re-chained around it, leaves every committed row present, unchanged and in order — which is
also precisely what `audit-journal.py merge` does to resolve a divergence. **Nothing
distinguishes them**, and that is a property of the check rather than a gap waiting for a
fix: neither a merge commit nor a `journal.merge` row is required for the warning to be
the harmless one, so `/audit:doctor` reports how many rows arrived rather than which ones,
says it cannot tell a merge from a splice, and sends you to `audit-journal.py show` to read
them and judge for yourself. **That row is budgeted and says so**: it spends a fixed width on
the warnings themselves and then says how many it left out, its repair line carries one cause
per class it recognised and **quotes any warning it has no cause for** — an unrecognised
warning is the one worth reading, because a recognised one is a class somebody has already
thought about — and `audit-journal.py verify` is the whole list either way. Deleting the file is the same class of act; this paragraph used
to call it *"loud rather than silent"* and that was not true of the code — the walks read what
was on disk, so a deleted file was not a file with missing rows but a file in nobody's list,
and `verify` came back clean. It is loud now because `verify` compares what git **tracks**
against the working tree, and names a committed file that is gone. A file that was never
committed still leaves nothing behind when it goes; that is what the doctor's *never
committed* warning is for. It is a smoke detector wired to three alarms, not a vault. See
[SECURITY.md](../../SECURITY.md#the-audit-trail-tamper-evident-not-tamper-proof).

### Rows about sessions, gates and drive decisions

4.0.0 adds the rows below to the trail, except `task.testEvidence` and `phase.testEvidence`:
3.9.0 wrote those already, and 4.0.0 adds the verdict keys to them. The rows whose `action` is
an event (`session.ran`, `full.run`, `phase.ci`, `drive.stop`, `drive.answer`, `base.run`,
`plan.trailSince`) and
`owner.prompt` name no document, so their `stateHash` is empty. `full.run` names no task or
phase either: its only id is the run's, and its `target` is empty. `plan.trailSince` is about the
plan, so its `target` is empty too. The others of these name a task or a phase.

| `action` | Appended when | `details` keys |
|---|---|---|
| `session.ran` | a writer or reviewer session the plugin started has ended | `taskId` or `phaseId`, `subject`, `role`, `purpose`, `session`, `model`, `effort`, `budgetUsd`, `costUsd`, `exitReason`, `exit`, `durationMs`, `numTurns`, `record`, `resumed`, `lastMessage`, `modelTokens` - the result event's `modelUsage` per model, in the usage ledger's token fields (`in`, `out`, `cacheR`, `cacheW5m`, `cacheW1h`; cache creation arrives with no TTL split, so it is all `cacheW5m`), absent when the result carried none. Whether `modelUsage` includes the session's subagents is inferred, not measured. The row's `actor.author` is the person `usage.authorMode` resolves, as the ledger's author column is, and null under `none` |
| `task.testEvidence`, `phase.testEvidence` | a recorded gate run moved the plan's pointer | in 3.9.0 already: `runId`, `field`, `from`, `to`, `taskId`, `phaseId`; added by 4.0.0: `status`, `failed`, `failTail`, `gateDigest`, `durationMs`, `scope`. The copy another phase of a group sign-off takes holds `phaseId`, `runId` and `fromPhase` only |
| `full.run` | a full run was recorded in the plan | `runId`, `status`, `head`, `scope`, `durationMs` |
| `base.run` | a task run's red steps were run at its base commit, whether or not the plan kept the run | `runId`, `taskId`, `phaseId`, `status`, `failed`, `failTail`, `gateDigest`, `durationMs`, `scope`, `head` (the base commit) |
| `phase.ci` | a CI record was written on a phase | `phaseId`, `runId`, `head`, `conclusion`, `basis` |
| `drive.stop` | the drive stopped at a decision | `phaseId`, `taskId`, `decision`, `subject`, `options`, `basis` |
| `drive.answer` | an answer was applied to a stop | `phaseId`, `taskId`, `word`, `reason`, `decision`, `subject`, `parent`, `basis` |
| `plan.trailSince` | `/audit:task trail-since` moved `meta.trailSince` | `from`, `to`, `reason`, `toBefore`, `toGraded` |
| `owner.prompt` | your typed prompt carried an option word of an open stop | `word`, `phaseId`, `decision`, `subject`, `parent`, `basis` |
| `task.writerClaim` | a writer's claim was recorded on a task | `taskId`, `phaseId`, `changes` |
| `review.return` | a reviewer's answer was recorded on a task or a phase | `taskId` (on a task), `phaseId`, `changes` |
| `task.hold` | `/audit:task hold` parked a task | `taskId`, `phaseId`, `reason`, `changes` |
| `task.release` | `/audit:task release` put a held task back to pending | `taskId`, `phaseId`, `reason`, `changes` |
| `task.model` | `/audit:task set-model` changed the model of a task that was not running | `taskId`, `phaseId`, `from`, `to`, `attempt`, `reason` (when given) |

A row holds the keys its writer had a value for, so one listed here can be absent. Nothing
checks this table against the code; `DETAILS_KEYS` in `scripts/governance/_journal_io.py` is
the list of keys a row may keep. `lastMessage` and `failTail` are excerpts of an agent's
message and of failing output, and **they are committed with the journal**: machine paths are
redacted, secrets are not looked for.

**Who wrote a row** is in `actor`, on every row from 4.0.0:

| `actor.kind` | The row was written by |
|---|---|
| `owner` | the prompt hook, from words you typed |
| `panel` | a save in the control panel |
| `drive` | a drive started by the run command you typed |
| `session` | a Claude session: `actor.role` is `writer` or `reviewer` in a session the plugin started, `main` in your own session (which does not tell your `!cmd` from the model's call) |
| `ci` | a process in CI |
| `shell` | a process showing none of these |

A kind is not proof of a person; [SECURITY.md](../../SECURITY.md#the-audit-trail-tamper-evident-not-tamper-proof)
says what it can prove. These rows are advisory: a failed append blocks nothing.
`/audit:doctor` looks for the rows of these events only, where the plan still holds them: a
task's session, a gate run, a phase's CI run, the drive's stop and answer, and a writer's claim.
It names each one with no row as its own finding when it is later than `meta.trailSince` or
carries no time of its own - such an event cannot be shown to be older, so it is not excused;
gaps older than `meta.trailSince` are only counted, in one warning.
`/audit:status --gate --fail-on trail-gap` fails a build on the same. Neither one checks for a
`review.return`, `task.hold`, `task.release` or `owner.prompt` row.
Which writers say a failed append themselves is in SECURITY.md's *Fail modes*, whose table
has no row for `review.return`, `task.hold` or `task.release`.

The **completion records** are journal rows the `journal-writes` hook derives from the
manifest diff — `task.complete` (a task's status moved to done), `task.commit` (its commit
moved null → SHA), `phase.signoff` (a phase reached done — its derived status, moved by its
inputs: a verdict recorded by `/audit:phase signoff`, or the merge stamped after one; a stored
`status` flipped by hand, or storing what the derivation already answered, is recorded as an
edit and signs nothing off) — plus `task.move`, written by
`/audit:task move` when a task is renumbered into another phase. The hook derives them from
a pre-image it refreshes after every row it writes, so **which tool wrote the manifest is
not part of the answer** - and a merge that brings a finished task in from another branch
derives no second completion for it, since that one was recorded where the work ran: a shell command inside a `Bash` call is recorded like an edit. Two
limits are said out loud rather than left to be found — a path the hook has no pre-image for
yet is seeded and claimed nothing about, and a path that moved with no parseable pre-image
gets a row that states that the completion records were not derived from it. The hook is the
only writer of the first three; never append them by hand (two writers means duplicate
rows). Tokens are
deliberately not in these rows — metering lands on Stop/SessionEnd, so any number written at
completion time would be wrong; the ledger is the anchor for spend.

The journal lives beside the manifest so the same commit carries the change and the record of
it (the orchestrator stages it with each task commit), and one file per writer means two
sessions in two worktrees never conflict on it. **One writer on two branches still can** — that
is the case the naming scheme does not cover, ordinary while a phase is paused, and
`audit-journal.py merge` is what resolves it: it re-chains the union in timestamp order,
changing no row's content and refusing rather than guessing when two rows claim the same
moment about one target (rows about different targets are ordered by content, and the order is
recorded). An evidence ledger file is merged by the same verb, where two runs are about one
target whenever any reader of the ledger would file them under one subject, moved task ids
included; commit the journal file the merge names with the ledger, since its row anchors the
re-chained bytes. Do NOT add the journal directory to
`.gitignore` — git history is one of the trail's three anchors, and it can only pin what is
committed; an ignored journal quietly downgrades the trail from three anchors to two.
(`/audit:doctor` warns when journal files sit uncommitted for more than a week.) Edits to it
are refused by `guard-edits.py`;
a shell write into it cannot be refused, so `guard-bash-writes.py` reports it after the fact.
`journal.enabled` takes three values. Unset (the default) keeps the commands' and the panel's
rows and records no tool call; `true` records every tool call's write as well, which is what
the completion records above and the field-level diffs of an edit need; `false` writes no row
at all. Turning it from `true` to unset or to `false` by an edit is itself journalled as a
final `config.edit` row (the last will), and `/audit:doctor` says per-call recording is off
and which of the two put it there, or that the trail was running and has been turned off. For extra friction, `journal.strictManifestState: "ask"` surfaces a
confirmation prompt on any edit that changes manifest state.

**Growth.** The journal grows one file per writer (session) per month, and only for sessions
that actually write the manifest or the config — a solo developer sees roughly 20–60 files a
month in heavy use, a team of 3–4 perhaps 150+, each file a few KB of NDJSON. That is small
by design: the files are meant to be tracked, and git stores appends to them cheaply.
Verification cost is flat too — `verify` asks git about the whole directory once and pays the
per-file check only for files with uncommitted changes, so a year of history does not make
the doctor slower. There is deliberately **no compactor**: each file's chain is seeded from
its own basename and every row's hash covers its `prev`, so merging or rewriting old files
would be indistinguishable from the forgery the chain exists to catch. If a directory of
years-old files ever bothers you, retire them without touching a byte:
`audit-journal.py archive [--before YYYY-MM]` moves whole month-files into
`journal/archive/` with `git mv` — the chain seeds from the basename and survives only
untouched bytes, which is exactly what a move preserves — and `verify` and the doctor
follow them there (reported as `archive/<name>`). The current month never archives, and
an untracked file moves by plain rename (it has no committed history for git to carry).

## Test evidence

Whether a gate actually ran, when, and what it answered — kept where the plan is kept.
`task.verifiedBy` names the tests a task says it added; this is the record of the run, and
the two are different kinds of statement.

**"Tests passed" means something different at each place a gate runs, and `VERIFIED` is the one
word every surface uses for each of them** — the places are the members of
`_manifest_vocab.VERIFIED`: `task` (a task's own gate), `sign-off` (a phase's sign-off gate) and
`whole` (the [third place](#the-third-place), the whole product). Never "all tests passed": that
phrase does not say which place is meant, and the status table, the
report, the panel and `/audit:doctor` all render the same word for the same place rather than a
paraphrase of it.

The orchestrator runs each gate through the script rather than by hand, and `--record` is
what writes it down:

```bash
# a task's gate, after the subagent returns
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/run-test-gate.py" \
    <manifestPath> <phaseId> --task <taskId> --record
# the phase's own sign-off gate
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/run-test-gate.py" \
    <manifestPath> <phaseId> --record
```

A task's run is its own gate **plus every suite its change can break**: the recorded related
listing (`meta.phaseGate.derived.listing.related`), a Python import graph, the e2e runner's
changed listing (`listing.e2eChanged`), and every e2e spec when nothing
recorded can say which ones a source change reaches. Each joins as a step named
`affected/<arm>: <suites>`. A listing that cannot answer widens the task's run to the phase gate
with the reason printed, never to an empty selection; the phase's own sign-off gate stays the
wide one.

A task or phase run is written once, as its **record in the plan**: `lastRun` on the task or
the phase, in its shard - the run whole, its steps, the state it tested and what it observed -
with the `testEvidence` pointer below beside it, in one locked write. No row is appended to the
evidence ledger for it and no journal row anchors one; the record is the run's only copy, and
it is replaced by the subject's next run. A `--full` run is recorded the same way, as the plan's
one **full-run record** (`meta.lastFullRun` in the index): the newest full run of any verdict,
in the record's shape and byte bound, with its steps, its observations and its selection miss,
beside the newest *measured* full run (`meta.lastMeasuredFullRun`, the shape a phase holds a
run in) that bounds the next run's selection miss; each phase it can certify still holds it in
`fullGateRuns`. No run appends a row any more. The **evidence ledger** keeps every row an
earlier release wrote - never rewritten, migrated or deleted, and still read beside the
records:

```
docs/audit/evidence/2026-08.<writerId>.jsonl       # one file per writer per month
{"v":1,"runId":"…","ts":"…","scope":"task","taskId":"P2.1","status":"passed",
 "steps":[{"name":"test","command":"npm test","exit":0,"durationMs":…}],
 "testedState":{"head":"…","scopeDigest":"…","dirtyDigest":"…","…Basis":"…"},
 "observations":{"ranTotal":…,"treeMutated":[…],"coverage":[…],"…Basis":"…"},
 "prev":"…","hash":"…"}
```

Append-only, split per writer per month so parallel worktrees never conflict on it, and
**committed** beside the manifest — unlike the usage ledger, which is local scratch — so a
recorded run reaches whoever clones the plan.

**And hash-chained, with the same chain as the audit trail.** `prev` is the previous row's
`hash`, the first row's is derived from the file's own name, and
`audit-journal.py verify` reads **both** records and exits non-zero when either has
findings — so a recorded `failed` edited into a `passed` is a FINDING rather than a silent
rewrite of the thing a green gate points at. Tamper-**evident**, not tamper-proof, exactly
as the trail is; [SECURITY.md](../../SECURITY.md) has what that does and does not cover. A
ledger written before this shipped has rows carrying neither key: those are reported as a
counted warning naming what is unprotected, never as tampering. No run appends to a ledger
file any more - a full run records into the plan - so those rows at the head of the file stay
unchained.

Then a `testEvidence` pointer on the task or the phase that ran:

```json
"testEvidence": {"runId": "…", "status": "passed", "at": "2026-08-10T09:12:44Z"}
```

The pointer **names a run and is not its copy**: the subject's record beside it, or for a done
task the run its commit's trailers name. Deleting it is always safe — the record still holds
the run and the next one writes it back; `runId` is **opaque**, so look the run up by it and
never parse it; and anything worth counting or comparing is read from the record (or a row an
earlier release wrote) rather than from a second copy free to disagree with it. [COMPATIBILITY.md](../../COMPATIBILITY.md) is where
that promise is written down.

**Absent means no run was recorded. It never means failed.** A manifest written before the
field existed, a task nobody has run yet and a block somebody deleted are one state, and
every surface owes the reader that reading rather than the worst one.

A recorded run answers with `passed`, `failed`, `gate-mutated` (every command came back
green **and** the gate rewrote files the work under test declares, so its exit code
describes bytes the gate itself produced — not a failing test, and it signs nothing off),
`no-checks` (it ran and found nothing to check), `timed-out` or `cancelled` (stopped rather
than answered), `could-not-run` (the runner never started — emphatically not a failing
test), or `empty-gate` (no gate was configured). That list may gain members in a later
release, so anything switching on it needs a default arm naming the word it did not
recognise instead of folding it into `failed`.

**The verdict and the observations are separate marks, never one word.** A gate can fail
*and* rewrite the tree, and a reader who fixes the failure would meet the rewrite afterwards
in a commit. So the badge says what the run answered, and what else it noticed sits beside
it: the tree moved, the tree could not be compared, the runner named none of the files the
work under test declares, coverage or the check count was not knowable from this runner's
output. Every one of those is three-valued on purpose — "nobody could look" is not "nothing
was found".

**And a step that did not come back zero says which checks failed.** `steps[].failing` carries
the names the runner gave them where the summary reader recognises the runner, and a capped tail
of that step's output where it does not; `steps[].failingBasis` is what tells those two apart, so
a reader never mistakes a stack frame for a test name. It is bounded — a fixed number of lines,
each held to the trail's value length, on non-zero steps only — and every line is put through the
same path redaction as the rest of the record before it is written, because the ledger is
committed and a stack frame names the machine that produced it.

**Where you see it**

- `/audit:status` — a `tests` column on tasks that have a verdict, and a `tests <word>`
  clause on a phase's head line.
- `/audit:status --gate --fail-on failing-tests` — a task or phase whose recorded verdict
  cannot sign work off. `--fail-on no-test-evidence` asks the opposite question: a `done`
  task **or phase** carrying no pointer at all. Neither is in the default set, deliberately:
  a plan that has never recorded a run must not fail every build the day the plugin is
  upgraded. Both report what the manifest says — whether the `runId` still resolves belongs
  to `/audit:doctor` and to `--fail-on invariant-breach`.
- The [report](#reports) and the [control panel](#control-panel) — the badge, the marks
  beside it, and the run behind them: the steps and their exit codes, the state that was
  tested, and the earlier runs for the same subject. A plan pointing at no run grows no
  column at all, so a manifest written before this existed renders exactly as it did.
- `/audit:doctor` — the plan and the ledger read against each other: a pointer naming a run
  this checkout does not carry, or a record that is ahead of the plan. Advisory, both ways.
- `verify-invariants.py`'s `evidence-committed` — the same question asked of what a **clone**
  would receive, where it is a gate rather than a warning.

**A refused record is a designed state, and a loud one.** Another live writer may hold the
plan's index lock past the record's wait, and then nothing holds the run — no row is written
beside a record — so the run exits 3 with a line saying no file holds it and to re-run the
gate once the lock is free.

**A failed run needs a commit of its own.** A task commit stages the task's shard, which
holds its newest run; a run a later run of the same task replaced is not kept. What is not
durable at all is a run whose task or phase never subsequently commits — a red gate leaves the task
`in_progress` and commits nothing at all. `scripts/governance/commit-task-work.py
<manifestPath> <phaseId> --state` makes that record durable **without staging any of the work**; it
is idempotent and safe to call when nothing is wrong, and `verify-invariants.py`'s
`audit-state-scope` grades what it staged.

Do not add the evidence directory to `.gitignore`, for the journal's reason one noun over: a
row that is not committed - an earlier release's, or a full run's - is a pointer that will not
travel with the plan a clone receives.
`evidence.dir` moves the directory; unset keeps it beside `manifestPath`.

**What it does not prove.** That a gate ran and what it answered — not that a `tdd` task's
test was red before the fix. The recorded run is the drive's, made after the writer session
ends, so a red-then-green cycle inside the session records the green run and nothing
before it. Red-first is the block the drive files from the red-first helper, and this record
does not promote it.

**The derived gate.** With `meta.phaseGate.mode` set, `scripts/governance/derive-phase-gate.py`
computes a phase's sign-off gate from what the phase's own tasks already declare — their
`tests.add` entries, an import-graph listing verified against the runner's own version, which
test files changed since the phase's `baseRef`, the newest recorded failure, and any
`meta.coupling` entry a touched file's sources match — and records the result on
`phase.testGateDerived`/`phase.testGateBasis`. **`mode: "shadow"` is where every phase starts**:
the derived gate is written beside the wide `testGate` for comparison, and sign-off still runs
the wide gate — nothing narrows what actually signs a phase off until an operator sets
`mode: "enforce"`. Whatever it narrows to, the basis it prints for a real narrowing is one fixed
sentence: **"selected by import graph and recorded couplings only"** — never a claim that it also
looked at what the phase's own tasks touched, or at anything else `derive-phase-gate.py` was not
handed as a fact to read. `/audit:doctor`'s shadow-recall row is how an operator decides when a
shadow phase's recall is good enough to flip that switch.

## The third place

A phase's own gate and a task's own gate both measure the SCOPE that phase or task declares — the
files it touched. Neither ever measures the whole product, and a plan can carry `meta.fullGate`
for exactly that third measurement: a list of `buildCommands` keys (or `meta.coupling` aliases)
run with `--full` instead of a phase or a task, recorded with `scope: "full"` and no subject ids
at all, because the claim is not about one phase's files.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/run-test-gate.py" <manifestPath> --full --record
```

`scripts/governance/full-gate.py` is the one command a pre-push hook or a CI step reaches for
instead of spelling that out itself:

```bash
# .husky/pre-push
python3 "$AUDIT_PLUGIN/scripts/governance/full-gate.py" docs/audit/audit-plan.json || exit 1
```

It runs the command above as a subprocess and exits with its code — nothing here re-implements a
full run. With no `meta.fullGate` declared it exits 0, saying so: a plan that names no third place
must not have every push refused over a gate nobody asked for.

**CI fails the build; the plan keeps the run a release reads.** A developer's `--no-verify` skips
a pre-push hook outright, and a laptop that never pushes never runs it at all; a CI job runs on
every push regardless. `docs/examples/azure-pipelines.yml` runs the `--full --record` step there:
a red full run fails the build, and the status gate after it (`--fail-on
stale-full-run,unknown-full-run`) reads the run that step just recorded. But a CI build throws its
checkout away, and the record goes with it: **a full run recorded in CI never reaches the plan
that the release guard and a sign-off read**, and nothing carries it there now that
`import-evidence.py` is gone. What a release depends on is a full run recorded into the plan it
reads, then committed: `full-gate.py <manifest>` (the pre-push hook above) or
`run-test-gate.py <manifest> --full --record` in the checkout that keeps the plan, or
`/audit:review <phase> --full`. The CI step calls `run-test-gate.py` rather than `full-gate.py`
because a coupling or a bug filed in a throwaway checkout would be filed into nothing; learning
from a red full run happens where the plan is kept, with `full-gate.py <manifest>`.

`full-gate.py <manifest> --learn-from <runId>` runs no gate. It reads that run where every
recorded run is read - the plan's full-run record, or an older full run's frozen ledger row while
that row is there - and files what it taught through the same function a red local run uses, so
the rules below hold unchanged. The plan keeps only the newest full run, so a full run a newer one
replaced is no longer held. It refuses, exit 1 with one reason line, a run id neither place holds
(naming any file it could not read in full), a run that is not full scope, and a green run. It
exits 1 too when a learning verb fails, and 0 once the learning ran, printing why when it filed
nothing. Learning from the same run twice files nothing new. `--writer`, which named a CI build's
ledger file, is gone with the row it named: passed to either command it is a usage error, exit 2.

**Whole, provisional, unknown, not declared.** `/audit:status`, the report, the panel and
`/audit:doctor` all read a merged phase's full-run coverage off the same words, the members of
`_manifest_vocab.FULL_STATUS`. `whole` means a green, measured, clean, verbatim full run settles the phase's own `mergedHead`,
by either route. The first is ancestry, not equality: the run's `testedState.head` contains
`mergedHead`, because a full run measured one commit still covers everything a later,
purely-that-phase's-own commit added on top. The second is the tree: the run recorded its content
identity, and git names no path differing between its head and `mergedHead` outside the identity's
recorded paths — which is how a `--no-ff` merge made past the run still reads whole. Ancestry wins
where both hold, a run recorded before identities existed is judged by ancestry alone, and a
phase settled by the second route says so, with the reuse limit: the environment, the clock, the
network and any flaky check were not measured again. `provisional` names the reason the strongest
claim does not hold — the newest full run is stale, dirty, unmeasured, or neither contains
`mergedHead` nor holds its identity there — and `unknown` is a phase that records no `mergedHead`, or one git itself cannot
answer about, most often a shallow clone with no ancestry to ask: `fetchDepth: 0` in CI is what
keeps that second answer available at all.
`not_declared` means the plan names no runnable `meta.fullGate` entry (none, or only review-only ones), so there is no third place to ask and
nothing about the phase is provisional. This repository's own release guard refuses a release
over a `provisional` phase.

### What a red full run teaches

A phase signed off on a derived gate ran a subset of the suites; the third place runs all of them.
A suite the runner **named** failing at the third place that no derived gate listed, among the
phases merged since the newest earlier **measured** full run (green, clean and verbatim against
the declared gate, whether or not its row names a tested head), is a **selection miss**, and
`run-test-gate.py --full` prints one line for each, ending in the commands that would file it or
the reason none can be printed (`selection_lines`). With no earlier measured run to bound
"merged since", or one whose row names no head, nothing is asked and a
`SELECTION MISS not asked:` line gives the reason. So does a ledger that could not be read in
full: the bounding run may sit on the line that read lost, so no miss is asked and the line names
the files. A runner names a suite from whatever directory it was started in, so each name is
first pinned to the one tracked file it names (`_evidence_io.pin_suite`, over `git ls-files`
from the project); a name that fits no tracked file, or several, is never counted as listed and
gets a `SELECTION MISS not asked of <name>:` line instead. As printed for a recorded run, by a
fixture with one miss in a phase named `checkout`, the plugin's and the project's absolute paths
shown here as `<plugin>` and `<project>`:

```text
SELECTION MISS: tests/test_cart.py failed at the third place and no derived sign-off gate in checkout listed it. remedy: python3 <plugin>/scripts/manifest/audit-task.py couple --test tests/test_cart.py --sources src/cart.py,src/price.py --basis-run RUN-1 --basis-head abc1234 --phases checkout <project>/docs/audit/audit-plan.json --project-dir <project>; python3 <plugin>/scripts/manifest/audit-task.py bug-add 'SELECTION MISS: tests/test_cart.py' --severity med --description 'full run RUN-1 at abc1234 failed tests/test_cart.py, and no derived sign-off gate in checkout listed it' --files tests/test_cart.py <project>/docs/audit/audit-plan.json --project-dir <project>
SELECTION MISS not asked of tests/test_c.py: tests/test_c.py names each of pkg1/tests/test_c.py, pkg2/tests/test_c.py - one name, several suites, so it names none of them
```

**What it asks of you:** everything after `remedy:` is commands only, joined by `; ` and
shell-quoted, and runs as printed from any directory — the interpreter is spelled out, and the
script, the manifest and the project are absolute paths. The suite it names is the pinned path, a
file the plan can open. `couple` records that this suite depends on the
files of those phases' tasks, so a later derived gate touching them runs it, and `bug-add` files
the miss as a bug. When those tasks declare no files, or more files than one printed `--sources`
argument carries (`_evidence_io.MAX_PATHS`), the parenthesis after `remedy` says why and only the
`bug-add` follows. A run made without `--record` prints `remedy: none printed` and asks for a
re-run with `--record`, because a coupling must name the run that taught it.

`full-gate.py` does that filing itself after a red run, and the run stays red: it runs the
`couple` and `bug-add` for each miss the runner named, and a `couple --caught` for each suite the
plan already coupled that the runner named failing, which refreshes that coupling's
`lastCaught`. Each miss is filed under its pinned path; a name that pins to no tracked file, or to
several, still files its bug — the failure happened — with no `--files` and no coupling, and a
line saying why. When the run's row is not among the ledger's readable rows and some ledger file
could not be read in full, it names that file rather than calling the run absent. Both scripts
find the project the way the rest of the plugin does, from the manifest
(`_panel_write.project_of_manifest`) unless `--project-dir` names it, so the run records into and
learns from the ledger that manifest's plan reads. A suite the row lists as its own selection miss is never that row's catch — the
row says no derived gate ran it — so a coupling a miss creates or widens is not credited by the
same row, whichever order imported rows are learned in. It learns nothing from a failure read off the tail of the output, from a run it was
told was not recorded, or from a green run, and says why on its own `[full-gate]` lines. A name
that fits several coupled suites credits none of them (`_evidence_io.resolve_named`). Nothing
removes a coupling on its own: `/audit:doctor`'s coupling row names one that has gone
`UNCOUPLE_AFTER_FULL_RUNS` green measured full runs without a catch, and
`audit-task.py uncouple --test <path>` is yours to run.
`/audit:review <phaseId> --full` runs `full-gate.py`, so a red run there files what it taught the
same way. A red run recorded by CI is learned from after its shard is imported, through
`full-gate.py <manifest> --learn-from <runId>` (above); nothing learns from it inside the pipeline.

### Quarantine — `meta.muted`

A suite whose failure a bug already tracks can be muted while it is fixed, through `mute` and
`unmute`, the only writers of `meta.muted`:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py" mute --test tests/test_cart.py \
    --reason "fails on CI, tracked" --owner <name> --until <YYYY-MM-DD> --bug <bugId>
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py" unmute --test tests/test_cart.py
```

A muted suite still **runs and is recorded** — its step keeps its exit and the names that
failed, and carries a `muted` marker — but its failure does not fail the run. It **teaches
nothing**: `full-gate.py` files no coupling, bug or catch from a muted step. `until` is the last
UTC day the mute holds; after it the runner stops honouring the entry, the failure **blocks
again**, and `validate-manifest.py` warns with the command to lift or extend it. A mute naming no
bug in `bugs[]` is a validator finding.

**A mute never holds inside its own bug's fix task.** A task run (`run-test-gate.py … --task
<id>`) whose task is the `taskId` of the muted bug does not honour that mute: the gate would go
green whether the fix worked or not. **Nor once the bug is closed**: a mute whose bug is closed
by its effective status is not honoured, and `validate-manifest.py` warns
(`rules.muted.bug-closed`) with `audit-task.py unmute --test <path>` to lift it. Both are printed
on the step's `muted:` line as the reason the failure blocks (`run-test-gate.withheld_mutes`).

**The mute fails closed.** It holds only for a **direct** call of a runner on
`run-test-gate.py`'s `MUTE_RUNNERS` (optionally through `npx`, `yarn exec` or `pnpm exec`), when
the runner named every failure it tallied and every file it blamed is muted. A package script
(`npm test`, `yarn test`), a task runner (`make`, `tox`, …), a script file, a compound command or
a runner off that list keeps the gate red, and the step's `muted:` line says why. A failure a
direct call cannot show: a jest reporter error exits with jest's failed-tests code and prints
nothing, so a mute beside it still holds.

**A flaky step.** Playwright's `N flaky` block — tests that failed, then passed on its own retry —
is recorded on the step as `flaky`, with the names and the basis, on a step that passed as well
as on one that failed; a passing step with a flaky test still passes. Beside a muted failure it
**refuses the mute**: Playwright fails a run on flaky tests when `failOnFlakyTests` is set, which
the command cannot show, so the failure blocks. The plugin re-runs a step only when the
operating system killed it — by its exit status, or by jest's own report naming every failure as
a killed worker — and never re-runs a test failure to see it go green.

## Azure DevOps (optional)

> The detailed field guide — setup walkthrough, every key with an example, recipes
> (Scrum, sprints, shared-sprint pull, identity mapping), the echo contract and
> troubleshooting — lives in [`docs/ado-connector.md`](../../docs/ado-connector.md).
> This section is the summary.

**First, check whether the board already has an owner.** If the project has its own
Azure DevOps integration — a script under `.claude/scripts/`, a pipeline task, anything
that already updates work items — then enabling this connector puts **two writers on the
same cards**: board state, sprint stamp, Remaining Work and comments are all written by
both. Nothing detects that for you.

The connector is built to sit beside such a tool rather than fight it: keep
`meta.ado.enabled: false`, which stops every write, and use `/audit:sync status` — it is
read-only and gives you the drift table, which is the part you actually want when
somebody else owns the writing. Turn writes on only once you have decided this plugin
owns the link.

Add `meta.ado` to the manifest — or fill in the **ADO connector card** on the panel's
Plan & models tab, which edits the same block — and `/audit:sync` links the tracker to
your board:

```json
"ado": { "organization": "<org>", "project": "<project>",
         "areaPath": null, "iterationPath": null,
         "types": { "bug": "Bug", "task": "Task" },
         "identityMap": { "ana@corp.com": "ana.k@company.com" } }
```

That minimal block behaves as it always has. The rest of `meta.ado`, all optional
(contract in `reference/tracker-sync.md`; the panel's ADO card has a control for every
key below except those marked *not in the panel card*, which it carries through a save
untouched):

| Key | What it does |
|---|---|
| `enabled` | master switch; `false` freezes push/pull/echo, keeps links, `status` still reports |
| `echo` | **absent = ON**: the orchestrator best-effort UPDATES already-linked items on task done/blocked/reopen and phase sign-off — state, Remaining Work, comments. Never creates items; `/audit:sync push` reconciles whatever it missed |
| `phaseWorkItems` | absent = ON: push creates one PBI per phase (`types.pbi`; null = auto-detect per process template, written back) and parent-links its items |
| `stateMap` | manifest status → ADO state per transition and kind (`task`/`bug`/`phase` — phase items carry a different vocabulary). A `null` value = never move that card. Defaults name **Agile** states — Scrum projects should set it (doctor carries the advisory) |
| `tag` | provenance tag on pushed/echoed items (default `audit-plugin`; `null` = none). Always merged into existing tags, never replacing; pairs with `pull.tags` for per-repo symmetry on shared sprints |
| `onComplete.remainingWork` | written on a task's done move (e.g. `0`); `null` = never touch the field |
| `comments` | opt-in generated comments: `onBlocked` (attempts + outcome + blockers), `onComplete` (sign-off note + commit) |
| `sprint` | `{ "team": "<team>" }` — resolve the team's CURRENT iteration at push time and stamp items into it; drift is reported and restamped after rollover |
| `pull` | sprint-pull scoping for shared sprints: `areaPath` and/or `tags` say which items belong to THIS repo; with neither, `pull sprint` refuses to import blind |
| `parentWorkItem` | the **existing** work item audit work hangs under — a Feature or Epic already on the team's backlog. The manifest-wide **fallback**: a phase declaring its own `adoParent` wins. Absent/null = a free-standing branch nobody planning from that board will see. Not in the panel card |
| `conventions` | what an item must look like to **belong** on this board — `requiredFields`, `descriptionMustContain`, `tagVocabulary`, `requireParent`. A property of the BOARD: absent means there is no standard to meet, not that the check failed. Graded by `scripts/manifest/_ado_conventions.py`, the same code each CREATE is run through. Not in the panel card |
| `fields` | `{work item type: {ADO field: literal}}` — what this project **supplies** to a governed board, merged into the create payload *before* `conventions` grades it. A field the connector already maps, or one ADO reports read-only, is refused at validation (`scripts/manifest/_ado_fields.py`). Not in the panel card |
| `connection` | **cache written by `/audit:sync connect`**, never by hand: what a read-only probe proved about this board — the process template, the phase-level type, whether `stateMap` is needed, which auth PATH was in effect (a word naming a mechanism, never a token), plus `fetchedAt` and `basis`. Absent = never probed, which is not a defect. No expiry date: neither transport can be asked for one, and a date nothing can supply would read as "does not expire" |
| `hierarchy` · `parentCandidates` | **caches written by `/audit:sync parents`**, never by hand: this project's backlog type ranks, and the parent-shaped items on the board at the moment of the fetch. Each carries a `fetchedAt` and a `basis`. Absent = never fetched, so every parent link reports `not verified` and the create proceeds |

One more key is not `meta.ado` at all: **`phases[].adoParent`** — where THIS phase
hangs, overriding `parentWorkItem` for that phase alone. A sibling of the phase's `ado`
link and never a field inside it, because `ado` is written only by sync and this is
authored. Three states, and they are three different answers: **absent** falls through
to `meta.ado.parentWorkItem`; an **object** (`{id, type, title, url, source,
observedAt}`, only `id` required) names the parent, and its `type` is the basis the
hierarchy check reads; explicit **null** means it hangs under nothing even when the
fallback is set — uncategorised on purpose, which is a legitimate outcome and never an
error. ADO does not enforce its own type hierarchy on an API-created link, so the
plugin checks it: structurally offline (an item under itself, a declared loop) and, when
`meta.ado.hierarchy` has been fetched, by backlog rank. A parent is applied at CREATE
only — a later change is reported by `status` as parent drift and never written behind
whoever moved the card.

`identityMap` (optional) maps a **ledger identity** — the same form `usage.authorMode`
records authors and `meta.areas[*].owner` is written in — to that person's ADO email/UPN.
Advisory in every direction: `push` **proposes** `--assigned-to` for a create whose area
owner is mapped (one batched question per person; never silently, never on updates), `pull`
reverse-maps a known assignee into `reportedBy`'s ledger form (existing rows are never
rewritten), `status` shows mapped/unmapped coverage. The validator checks shape only and
warns on duplicate values.

- `/audit:sync connect` — the guided path to a first working connector, and read-only until
  its last step. It checks the transport (MCP tools, else `az` + the `azure-devops`
  extension), reports **which auth path is in effect for this organization** — a stored PAT
  is per-organization, and when several paths are present it says so instead of
  picking one, because a board command that succeeds proves the *organization* is reachable
  and never which identity reached it — proves access with one **Work Items** query (the only
  scope this connector needs: `Work Items → Read & write`), and reads that same query for the
  board's **process template**, which decides `types.pbi` and whether `stateMap` is needed.
  It writes `meta.ado` and nothing else, only after you confirm, and never a token.
  `meta.ado.connection` keeps what it proved and when — including which auth path, which is
  what turns a later 401 into an expired token rather than a broken configuration.
- `/audit:sync push [bugs|tasks|all] [--task <id> | --phase <id>]` — create/update work
  items (PBIs per phase when `phaseWorkItems`); shows the plan and asks before the first
  write; write-back `ado: {id, url, lastSyncedAt}` per item makes re-runs converge.
- `/audit:sync pull [bugs|sprint]` — import unlinked ADO bugs, or the current sprint's
  PBIs/tasks as **parked proposals** (`/audit:propose materialize` moves them into the
  live plan; a re-pull imports nothing).
- `/audit:sync parents` — cache the board's backlog levels and its parent-shaped work
  items into `meta.ado.hierarchy` / `meta.ado.parentCandidates`. Read-only against ADO:
  it creates nothing, moves nothing and writes no `adoParent`. No hierarchy table ships
  with the plugin — a Bug is a requirement on one board and a task on the next — so
  without this the type check reports `not verified` rather than grading against a guess.
- `/audit:sync status` — read-only drift table (manifest state vs ADO state, sprint
  drift, parent drift, enabled/echo line).

Cards move via `System.State` only — a board column not backed by a state is reported
as unreachable, never faked. Link creation is journaled (`ado.link`); `lastSyncedAt`
bumps deliberately are not. Auth belongs to `az login` (locally) or the
`AZURE_DEVOPS_EXT_PAT` variable (CI) — the plugin never stores or prints credentials.
For pipelines, `docs/examples/azure-pipelines.yml` shows the validate → gate → report flow.

## Git repo in a subdirectory (monorepo / workspace)

The orchestrator runs **git** commands in the git root (`git -C <gitRoot>`) and stages task files with
the `gitRoot` prefix stripped; **build/gate commands run from the project dir** exactly as the manifest
gives them (so a subdir gate reads `cd test && npx nx …`). If your git repo (or Nx/Turborepo workspace)
lives in a subdirectory of where you open Claude Code — so the project dir is NOT itself a git repo —
set the git root in both places:

```jsonc
// manifest meta
"gitRoot": "test"
// .claude/audit.config.json
"gitRoot": "test"
```

`/audit:init` detects this and sets `meta.gitRoot` for you (older 0.2.0 manifests used `meta.workspaceRoot`,
which the orchestrator still reads as a fallback). Task `files` stay project-dir-relative (e.g. `test/src/foo.ts`);
the orchestrator strips the prefix when staging. The `/audit:*` commands **preflight** this: if the resolved git root
isn't a git repo they stop with guidance instead of failing mid-run. Prefer keeping the manifest **inside**
the git root (e.g. `test/docs/audit/audit-plan.json`) so its status history can be committed.

## Asking it how it works

Two answers, and the cheap one comes first.

**The panel serves its own field documentation.** `GET /api/help?path=<dotted path>` answers any
config or manifest path with the description the **schema** gives it — extracted at request time
from `schema/audit-config.schema.json` and `schema/audit-plan.schema.json`, never re-typed, so
what the panel tells you and what your editor validates against cannot drift apart. The bare
`GET /api/help` carries no field table, because the drawer asks per path; it carries four
concept pages — how the plan gate grades itself, how an area resolves a
reviewer, how a capability policy reaches a verdict, what the journal can and cannot prove — and
each of those derives its rule from the code that executes it (the tier table is
`_config.plan_gate_mode`'s own answers; the policy page is a worked example run through the
guard's resolver). It costs nothing to ask and nothing to answer.

In the panel that is the **ⓘ beside every field** and the **Help** button in the topbar; the
drawer opens beside the form so the control and its explanation are on screen together, and a
field that belongs to one of the four pages offers it. A path into your own document
(`usage.pricing.claude-opus-4-1.in`) is resolved onto the shape that documents it
(`usage.pricing.<name>.in`) **by the server** — the browser is handed an answer rather than the
machinery to compute one, so a second matcher cannot drift into disagreeing with the first.

**`audit:guide` is the conversational half.** A subagent (`Read`/`Grep`/`Glob`, `model: haiku`)
that answers questions about this plugin from this plugin's documents — README, `reference/`,
the schemas, `commands/*.md`, and [SECURITY.md](../../SECURITY.md) — with a file-and-line
citation for every claim, and "the documents do not say" when they do not. Ask for it by name:

> Use the audit:guide subagent: what does `planGate: "ask"` change, and what stays graded?

It is **mechanically read-only** — no Edit, no Write, no Bash — so it explains the command to
run and never claims to have run it. And it is deliberately **not** a skill: a skill
auto-triggers, which would quietly bill a model for questions the panel already answers for
free. You choose when it is worth a model.

## Troubleshooting

- **An `/audit:*` command stops with "git root is not a git repository".** Your git repo is in a
  subdir — set `gitRoot` (see above). This is the preflight doing its job.
- **A permission prompt keeps reappearing after `/plugin update`.** Claude Code may have captured an
  allow-rule pinned to the old version's cache path (e.g. `…/audit/0.2.0/scripts/…`). After an update
  the path becomes `…/0.6.1/…`; remove the stale pinned entry from `.claude/settings.local.json` (the
  commands invoke scripts via `${CLAUDE_PLUGIN_ROOT}`, which tracks the current version automatically).
- **Guards don't fire at all.** Ensure Python is reachable (`python3`, `python`, or `py`) and, on
  Windows, that you're in Git Bash (see Requirements). A missing interpreter makes the blocking guards
  prompt for manual approval rather than silently passing.
- **A guard says something this release does not say.** `CLAUDE_PLUGIN_ROOT` is fixed when a
  session starts, so a session that began before an upgrade goes on running the copy it started
  with — however many times the plugin is updated underneath it. The hooks are the half that
  keeps running the old copy, and nothing in the session can make them reload it: **start a new
  session**. `/audit:doctor`'s `running plugin` row is how you find out, and it grades three
  ways — the copy that ran the hooks matches the one the command is running from, it does not,
  or it could not be determined (which is not the same as matching).
- **`.claude/state` / `.claude/logs` showing up as untracked.** Any hook run makes them
  self-ignore (a `*` .gitignore inside; `/audit:doctor`'s hygiene check verifies it); the plugin
  garbage-collects entries older than 7 days but never commits them.
- **Journal files showing up as untracked.** The opposite case: untracked journal files are work
  not yet committed, not clutter — stage and commit them (the orchestrator does this with each
  task commit). Never add the journal directory to `.gitignore`; the git anchor only pins
  committed history.
- **Git submodules.** The orchestrator commits from one repo (the git root); files inside a
  submodule belong to a separate nested repo the parent can't stage. The `/audit:*` commands preflight
  this — if a `task.files` entry is inside a submodule they **stop** and tell you to either point `meta.gitRoot` at
  that submodule (to audit it directly) or drop those files from the task. Plan-first / secret guards
  still apply to submodule paths by path; only the per-task commit and the PostToolUse shell-write
  check are submodule-boundary limited.

## Repos without tests

"Test-driven" needs tests to drive. In a repo with **no test runner**, gate entries are
empty and `testGateGreen` passes **vacuously** — the discipline silently does nothing.
Do one of: set a real `meta.buildCommands.test` (add a runner first — even one smoke test),
or put explicit `"manual: <checklist>"` entries in `phase.testGate` so sign-off surfaces
human action items instead of green-lighting nothing. `/audit:init` detects your build
commands and will tell you when it finds none.

## Concurrency & the sharded layout

<a id="sharded-layout--parallel-phases"></a>
Mutating subcommands hold a lock in the **shared git dir**
(`$(git rev-parse --git-common-dir)/audit-locks/`): a brief **index lock**
(structural writes + id allocation), a per-phase **shard lock** (a phase run), and a
**`usage` lock** for `/audit:usage --backfill`, which rewrites the monthly ledger files.
Every one of them is taken through the same library, so a writer that cannot see another
writer's lock is a bug rather than a design. Taking, judging
and releasing a lock is `scripts/governance/audit-lock.py`, not prose — a lock held by a **live** run is
**waited for** and then refuses with the holder's info, and one whose holder is **gone** offers a
confirmed takeover. The wait is short by design: it covers a lock taken for one structural write,
which is the case that clears on its own, and buys nothing against a phase lock that is held for a
whole run. `--wait 0` reads the refusal at once. **A lock this run already holds is its own
answer** — *already yours*, the work may proceed, and the release belongs to the hold that took it,
because releasing on that answer would drop the lock out from under the step still using it; a
shell reads that answer as success, since "you already have it" is not a failure to take it.
It decides live-versus-abandoned by probing the holder's pid on this host rather than by the lock's age:
a healthy 90-minute phase run is not a crashed one, and a run that died after ten minutes should
not hold its lock for another fifty. Age remains the fallback when liveness is unknowable — no pid
recorded, or a lock from another machine. `status` and `report` never lock. Because the lock lives inside `.git/`, it
never shows up in `git status` and needs no `.gitignore` entry. (No git repo → there is no lock
scheme at all, and a mutating command says so rather than coordinating against nothing. The
**panel** is the one caller with a documented fallback: it drops to `<manifestPath>.lock` in the
working tree, which coordinates within a single clone only. That fallback is bound to the
no-repository case and to nothing else — a panel using it in a repository would be guarding one
clone while every command guarded the git dir, which is two runs each holding something.)

**Sharded layout — parallel phases.** Run **`/audit:layout sharded`** to split the manifest into an
*index* (`meta` · `bugs` · `fileIndex`) plus one file per phase (`phases/<phaseId>.json`). Then a
phase command loads **only its own phase** (fewer tokens at scale), and because two phase branches
edit different shard files — the work inside a phase never touches the shared index, and bug status
is **derived** from the linked task — **two phases run in parallel from separate git worktrees and
merge back with no manifest conflict** — as long as each branch only RUNS its phase. Anything that
ADDS a record (a phase, a task, a bug, a `fileIndex` row) appends to the index, so two branches that
each add one conflict there, in either layout; `/audit:layout merge-driver install` is the repair
(below). Ids are allocated under the index lock, which is per clone: two branches or two clones can
still mint the same `max+1` id, and git — or the driver — reports that as a conflict. What the index does carry per phase is a **mirror** of that phase's own `status`, so
execution order is readable without opening every shard; the shard body stays the source of truth
and the mirror is refreshed only when the phase itself moves, so each branch touches one stub of
its own.

**It is a choice, and it goes both ways.** `/audit:layout single-file` assembles the shards back
into one file under the same index lock, the same `.bak-<UTC>` and the same re-validate-or-restore.
Neither shape is legacy: a single-file manifest never goes out of date, and installing a newer
plugin never makes a layout change due. What decides it is how you work — parallel phases across
worktrees, or a plan big enough that loading every phase to run one costs real context, versus one
session and a handful of phases.

**Merging the manifest by record.** Every writer appends at a list tail, so on a team two
branches that each add a different phase or bug conflict on the same lines — nothing disagrees, but
in a plan of hundreds of phases a human cannot tell that hunk from a real one.
`/audit:layout merge-driver install` sets up a git merge driver that merges the manifest by record
instead: records matched by `id`, `fileIndex` rows as sets, and the result the same whichever way
you merge. What is left is what a person must decide — one field changed two ways, a delete against
a change, one id minted on both sides — shown as a marker block around that record alone. It writes
two lines to `.gitattributes` (commit them), one git config key for this clone (every teammate runs
the install once), and a small shim in the git dir that survives plugin upgrades. A clone without
it gets git's ordinary line merge, so nothing breaks for a teammate who has not installed.

Two things the reverse direction costs, said before you run it rather than after. The shard files
are **still on disk** once they are assembled, no longer read by anything and still looking
authoritative — `git rm` them in the same commit as the assembled file. And a phase branch created
for the sharded layout edits `phases/<phaseId>.json`, so merging it into a branch that no longer
reads shards puts that work in a file nothing assembles: the merge succeeds and the plan does not
change. `/audit:layout` refuses while any `phase-*` lock is held for exactly that reason, and names
the open worktrees before it writes.

To run two phases at once:

Use **`/audit:worktree add <phaseId>`** — it sets the worktree up, derives the phase branch, and
prints the `cd … && claude` line for you:

```
/audit:worktree add P2    # → ../<repo>-P2 on branch audit/p2-…; open a session there, run /audit:phase P2
/audit:worktree add P3    # → a second worktree for P3, in parallel
```
(Or do it by hand: `git worktree add ../audit-P2 -b audit/p2 develop`, one Claude session per worktree.)

**You do not have to clean up afterwards.** Sign-off lands each phase on its resolved parent and
then removes the worktree and deletes the branch, because `meta.merge` says so and all three of its
switches default to on. The shards do not conflict, so two phases merging back is not a merge
conflict waiting to happen.

Two things are worth knowing before you rely on that:

- **A run cannot remove the worktree it is standing in.** Git would delete the caller's own
  directory, silently, with exit 0 — so the plugin refuses and hands you the command to finish from
  the main tree. Sign-off in a worktree therefore merges and stamps, and the last step is one
  command elsewhere.
- **Nothing is ever reaped over uncommitted work**, and never with `--force` on the plugin's own
  initiative — `git worktree remove` also destroys ignored files (`.env`, `node_modules`) that
  `git status` never mentioned.
- **Nothing the plugin did not create is ever reaped, at all.** `add` records that it made a
  worktree; the sweep touches only worktrees carrying that record. A worktree you opened yourself,
  or a colleague's, looks exactly like the plugin's from the outside — same branch shape, same
  merge state — so nothing but an explicit record can tell them apart, and guessing deletes
  somebody's working copy.

For the worktrees that outlived a run — an interrupted session, an abandoned phase, or a repository
that filled up before any of this existed — `/audit:worktree sweep` reports what may go and what
stays and why. It is read-only until you name a verb:

```
/audit:worktree sweep                                    # what would go, and what stays and why
/audit:worktree sweep --apply --remove-worktrees --delete-branches
```

**A repository can hold many worktrees and have none the sweep may touch.** That is the normal
state of a repository that predates this, or one where the worktrees were made by hand, and the
output says so in its own words rather than reporting a clean sheet. Those come down one at a time,
named by you:

```
/audit:worktree remove --path ../my-repo-experiment
```

## Extending (three layers, no plugin editing)

An installed plugin is read-only (a `/plugin update` overwrites in-place edits — and since
0.3.0 `guard-edits` blocks runtime self-edits too), so extend it via:

1. **Configure** — `.claude/audit.config.json` + manifest `meta.*`. Covers most per-project needs
   (globs, thresholds, branch, custom guard rules, token names, review skill, boot gate).
2. **Extend additively** — your repo's own `.claude/skills/`, `.claude/hooks/`, `.claude/agents/`
   compose with the plugin's. Add project skills/hooks without touching the plugin. (e.g. a project
   review skill stays in your repo; set `meta.reviewSkill` to its name and sign-off calls it.)
3. **Fork** — for deep changes, fork this repo or disable a plugin hook and ship your own. Rarely
   needed because the hooks are config-driven.

## The manifest in one minute

`meta` (global config) · `phases[]` (each with `tasks[]`, a `desiredOutcome`, a `testGate`) ·
`fileIndex` (file → task ids, validated bidirectionally) · `bugs[]` (tracker; outside phases
until materialized) · `deferred` · `proposals[]` (parked phases — full phase payloads that
`/audit:init` wrote but the user has not approved yet; `/audit:propose` materializes or drops
them, and their ids stay reserved while parked). A task carries `model`, `skills`,
`blockedBy`/`dependsOn` (cycle-checked), `files`, `tests` (`mode` + `add` + `gate`), `risk`,
optional `bugId`, and orchestrator-written `status`/`commit`/`outcome`.

A phase or task is `pending`, `in_progress`, `blocked`, `done` or **`cancelled`**; a task alone
may also be **`held`**, parked on purpose with its reason in `blockedReason` (`/audit:task hold`
and `release`), outside the ready set and the gate's blocked count. The last
two of the first five are TERMINAL and the report files both under **Archived**: `done` is the work landed,
`cancelled` is the work will not be done — the feature was dropped, the approach abandoned,
the phase closes with whatever landed. It is the phase/task twin of a bug's `wontfix`, and
nothing is deleted to express it (the history, the commits and the outcome stay). Readiness
treats a cancelled blocker as settled, so a plan never deadlocks on work nobody will do, and
a task that was waiting on one becomes ready — worth a look before it runs. Set it with
`/audit:task cancel <taskId> --reason "<why>"` for a task and
`/audit:phase cancel <phaseId> --reason "<why>"` for a phase (the task spelling still takes a
phase id, as the legacy spelling of the phase one). Either records the reason, the moment and a
journal row, and cascades to the work still open inside a cancelled phase; `/audit:sync`
maps it to the tracker's own word (`Removed` on Azure DevOps).

A phase runs on an
`audit/<id>-<slug>` branch, commits per task, and merges into `meta.developmentBranch` after
sign-off (ff, or `--no-ff` with your confirmation when the branch advanced).

Validate anytime — in-session:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/validate-manifest.py" docs/audit/audit-plan.json
```

or from a checkout of this repo (exit 0 = valid, 1 = findings, 2 = unreadable):

```bash
python3 plugins/audit/scripts/manifest/validate-manifest.py docs/audit/audit-plan.json
```

**No Claude session at all**, and you'd rather fill the manifest in by hand than run
`/audit:init`: copy the starter (from your repo root, any terminal):

```bash
mkdir -p docs/audit .claude
curl -fsSL https://raw.githubusercontent.com/AleksandarBisevac/claude-plugins/v4.0.0/plugins/audit/templates/audit-plan.starter.json -o docs/audit/audit-plan.json
curl -fsSL https://raw.githubusercontent.com/AleksandarBisevac/claude-plugins/v4.0.0/plugins/audit/templates/audit.config.example.json -o .claude/audit.config.json   # optional
```

> The starter's `meta.buildCommands` are **npm examples** — replace them with your repo's
> real lint/test/typecheck commands. Inside a Claude Code session the installed plugin's
> files are also reachable at `${CLAUDE_PLUGIN_ROOT}` (that's how the commands invoke the
> validator); `claude plugin list` shows what's installed. Not a Node project? The
> [worked example](../../examples/) carries a second phase in a different ecosystem
> (`workertest: "go test ./..."` beside the storefront's `test: "npm test"`) so the shape
> of a `meta.buildCommands` entry and a `tests.gate` reference is not tied to npm's
> spelling of either.

**With no checkout and no plugin**, validate the *shape* against the published JSON Schema:

```bash
curl -fsSL https://raw.githubusercontent.com/AleksandarBisevac/claude-plugins/v4.0.0/plugins/audit/schema/audit-plan.schema.json -o /tmp/audit-plan.schema.json
npx ajv-cli validate --spec=draft2020 -s /tmp/audit-plan.schema.json -d docs/audit/audit-plan.json
```

That is a genuinely smaller check, and the difference is worth knowing before you rely on it.
JSON Schema validates structure; it cannot express **reference integrity**, so a `blockedBy`
naming a task that does not exist passes the schema and fails the validator. Everything in the
validator's cross-item half — dangling blockers, duplicate ids, a `fileIndex` pointing at a
deleted path, an area tag no area declares — is outside what the schema can say.

> **There is no "download one file and run it" form, and there has not been one since v0.14.0.**
> The validator gained sibling imports on 2026-07-24 and stopped being a standalone script that
> afternoon; a `curl` of it alone now stops with
> `audit plugin: walked to the filesystem root … without finding _output.py`. It is named here
> because the instruction was published for 26 releases after it stopped working, and anyone who
> copied it deserves to know why rather than to find it quietly gone.
