---
description: 'Audit pipeline: re-run Phase sign-off for a phase on demand (e.g. after fixes) — review, test gate, invariant check, optional runtime boot, merge.'
argument-hint: '<phaseId> [--full]'
allowed-tools: Read, Edit, Bash, Skill, Glob, Grep, AskUserQuestion
---

# /audit:review — re-run a phase's sign-off

`$ARGUMENTS` = the phase id, plus optional `--full`. For a phase whose tasks are all closed - the
recovery path after fixes. The step driver runs sign-off; run it, do exactly what it prints, and
run it again:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/drive-phase.py" next <phaseId> --signal
```

Its one line is `audit <phase> <verb> <subject> ... | <basis> | next: <command>`; the whole
step is `next <phaseId> --explain <subject>`. `--explain` only reads and says it changed nothing, while `next --signal` drives and its did field says what it changed, or `changed nothing`: what starts work is the `run:` line, which you run.

- `dispatch` → the `run:` line under `--explain`, never an Agent: a writer's, a reviewer's
  and the phase reviewer's are each a headless session. Run it in background Bash and call next after it exits. The session
  is its own process under its own --budget-usd, set by executor.writerBudgetUsd; it is not drawn
  from this session's budget, so launch the run: line as printed.
- `judge`, `wait` → do `next:`; `ask` → the human first (AskUserQuestion), then `next:` with
  their option; `review` → read the triage whole under `--explain`, and answer.
  **The operator's words go in VERBATIM**: a `--reason` is theirs, unparaphrased, and reaches the
  hash-chained journal.
- `done` → report the verdict and where the phase landed, and stop.
- `stop` → relay it to the human whole, as `--explain` prints it.

Once every task is closed it dispatches the phase reviewer, records the review's findings in one
write and prints one `review` step, the triage; `sign-off` with the summary then runs the phase gate, the
invariants check, the verdict, the commit, the landing and the lock release as one step, and
stops before the verdict when the phase gate is red - unless every red block of a staged suite
names the one task that turned it red, run alone at the phase's task commits: then one fix task
per block is filed against that task and the drive runs it. A phase already signed off goes straight to
its commit and landing, which are safe to re-run: a branch already in its parent reports
`already-contained` and keeps its `mergedAt`.

**Every actionable finding gets a NEW TASK, and the drive creates and starts it** - you do not
hand the operator a command. Answer the triage `fix --fix <findingId>[,<findingId>]`: each named
finding becomes a task through `/audit:task add --fixes`, which the drive then runs the way
`/audit:run` runs one. The plan gate opens a file only through a RUNNING task, so a fix made
any other way is refused on its first edit; `/audit:task scope` on a done task opens nothing.

The reviewer is **`phase.reviewSkill ?? meta.areas[tag].reviewSkill ?? meta.reviewSkill`** - the
first level that is present answers, and an explicit `null` is an answer (no review; the tests
sign). `/audit:status --phase <phaseId>` prints the resolved skill and its basis.

A re-run after the branch was deleted is legitimate: the invariants check answers `no-basis` for
`branch-history` - the evidence is gone, not a problem with this run.

**`--full`** runs the third place after sign-off completes:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/governance/full-gate.py" <manifest> [--project-dir <dir>]
```

It measures the whole product rather than this phase and exits with the runner's code. Read its
answer afterwards in `/audit:status`'s tests column and `/audit:doctor`'s `full run` row. A plan
with no `meta.fullGate` prints that it names no third place and exits 0. A red run files what it
taught - a coupling and a bug per selection miss - under `[full-gate]`, and stays red: report the
coupling and the bug with the rest of the sign-off.
