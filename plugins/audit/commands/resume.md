---
description: 'Audit pipeline: resume an interrupted run — find the in-progress phase and continue from the first uncommitted task.'
allowed-tools: Read, Edit, Bash, Agent, Skill, Glob, Grep, AskUserQuestion
---

# /audit:resume — continue an interrupted run

For a run a crash, a lost session or an interrupted `/audit:phase`, `/audit:next` or `/audit:run`
left behind. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/status/audit-status.py" --short`: the
phase it flags resumable is the one to continue, and the `stop note` lines under the flag say where the
run stopped - the drive's last stop on the phase, and which task an executor was handed for its
current start. None flagged → say so and stop.

**Sweep the interrupted session's record first**, before anything else touches the tree:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/commit-task-work.py" <manifestPath> <phaseId> --state
```

It commits the phase's manifest file with the manifest index beside it, the journal and the
evidence directory, and never a task's `files` - so the rows a torn-down gate wrote reach git, and the
interrupted task's own edits stay untrusted and unstaged. With nothing uncommitted it says so and
commits nothing; run it on every resume rather than deciding first.

**Then the step driver continues the phase.** It decides from the plan and git - the task's status in
its shard, the stop note the drive wrote when it handed the executor its brief, and the verdict
commits git holds - so a task in progress resumes at the step it stopped on, whether or not
`.claude/state` survived: an agent that filed nothing becomes a named decision rather than a silent
second dispatch:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/drive-phase.py" next <phaseId> --signal
```

Do what its one line says, `audit <phase> <verb> <subject> ... | <basis> | next: <command>`,
until `done`; the whole step is `next <phaseId> --explain <subject>`.

- `dispatch` → an Agent per subject (`subagent_type`, `model`: the basis), the prompt
  `Follow the brief this prints: python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/drive-phase.py" brief --manifest "<manifest>" --project-dir "<project>" --role <role> <id>`.
  Wait for each one-line hand-back, then `next <phaseId> --signal`.
  With `executor.writerModel` set, a writer's `dispatch` is a `run:` line under `--explain`
  instead: run it in background Bash and call next after it exits. The session is its own
  process under its own --budget-usd, set by executor.writerBudgetUsd; it is not drawn from this
  session's budget, so launch the run: line as printed.
- `judge`, `wait` → do `next:`; `ask` → the human first (AskUserQuestion), then `next:` with
  their option; `review` → read it whole under `--explain`, and answer.
  **The operator's words go in VERBATIM**: a `--reason` is theirs, unparaphrased, and reaches the
  hash-chained journal.
- `done` → report the outcome, and stop.
- `stop` → relay it to the human whole, as `--explain` prints it.

**An interrupted task's uncommitted edits are untrusted.** The step names them - the changed paths
of the tree, against the newest verdict commit git holds for the task, or the absence of one - on its
did-line, and leaves them in place. Never discard them, and never let a commit settle them, without
the human's confirmation (AskUserQuestion). Nothing but this sentence enforces that: the drive's own
steps restore and commit nothing of a task's files.
