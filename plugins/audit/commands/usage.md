---
description: 'Audit pipeline: token spend attributed by phase, task, model, author and time — with cache economics, cost-per-task and a usage trend. Read-only (never mutates the manifest).'
disable-model-invocation: true
argument-hint: '[--by phase|task|model|author|agent|attr|branch|session|hour|day|month] [--phase <id>] [--author <who>] [--area <tag>] [--since 7d] [--format md|ascii] [--json] [--backfill] [--place-sessions]'
allowed-tools: Bash
---

# /audit:usage — where the tokens went

Run

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/usage/audit-usage.py" --format md $ARGUMENTS
```

**Print its stdout verbatim in your own reply** — a tool result is collapsed behind the tool
call, so running the command is not delivering it. **Do NOT re-format, summarize, re-tabulate,
or "improve" it.** Whether it goes in a code fence depends on the format, and only on that:
the default `md` output is printed **unfenced**, because it is already markdown (pipe tables,
bullets) and a fence would disable the table rendering it exists for; `ascii` output is printed
**inside a fenced block**, because it is fixed-width text that only lines up in one. The script renders its own final output for a
reason: a usage tool that spends a pile of tokens laying out its own tables every time you ask
what you spent is self-defeating. Reading the numbers back to the user costs roughly as much as
the report describes. Just show it. (A user-supplied `--format ascii` in the arguments wins over
the default above — argparse takes the last occurrence; print that verbatim too, fenced as
said above.)

The only thing worth adding is a single line of interpretation when something in the output is
genuinely notable — a phase that cost several times its peers, a cache hit rate that collapsed, a
model routed somewhere it shouldn't be. Otherwise say nothing.

Read-only: this never takes the audit lock and never touches the manifest. The exceptions are
`--place-sessions` (below), which rewrites the month files holding the rows it places under the
same lock, and `--backfill`, which rewrites the monthly ledger files and takes the shared `usage` lock for the
duration — the same claim, in the same place, that `audit-lock.py status` and `/audit:doctor`
report. That lock excludes only another backfill. The metering hook runs on every turn and never
takes it. What it takes instead is the month's own lock, across each append's open, write and
close; the backfill takes that same lock only around each month's last read and replace. So while
a month is swapped no appender is mid-write or holding the file open, appending goes on through the
rebuild, and the rows appended since the backfill read the month are carried into the new file —
those of sessions it did not re-read. A project with no git repository has no lock scheme at
all; there the backfill says so in its own output rather than inventing a guard nothing else can
see.

What that still leaves open, stated rather than implied closed:

- **A session the backfill re-reads, metered while it runs** — another session of this project
  ending a turn in the window. Its rows from the window are dropped with the rest of that
  session's old rows, and whichever of the hook's cursor and the backfill's is saved last decides
  whether its next turn re-reads them or skips them, so that session's spend can come out short
  or doubled. Run `--backfill` again once no other session of the project is active; it rebuilds
  every session it reads from the transcripts. The session running the backfill is exposed only
  through a subagent of its own finishing in the window: its own `Stop` metering runs when the
  turn ends, after the backfill has finished.
- **A writer that does not take the month's lock** — an append that could not have it within its
  wait and wrote anyway, a filesystem that refuses locks altogether, or a copy of the hook older
  than the lock. If it opened the month file before the replace and writes after it, the backfill
  reads that row through a descriptor it held across the replace, until a short settle period
  passes with no byte added and no half-written line waiting, with a bounded number of re-checks.
  A row such a writer lands after that is lost. On a platform that refuses to replace an open
  file there is no descriptor to read after the replace: the backfill reads the old file one last
  time, closes it and replaces it, so a row such a writer lands between that read and the replace
  is lost. An append that takes the lock is never lost this way.

A month with no file yet is created empty before its rebuild and held the same way, so a row the
hook appends while the backfill writes that month is carried like any other.

A month file the backfill could not rewrite cleanly is named in its output, and the backfill
exits non-zero. A session whose rows all sit in months that failed keeps its old cursor, which
matches a month whose replace was refused. A session that also has rows in a month that was
rewritten has its cursor saved, because that month already holds every row of the session and
an old cursor would have the next metering pass append them there again; its rows in the failed
month are missing until the next `--backfill`. Run it again.

## Arguments

Pass `$ARGUMENTS` through unchanged. Nothing here needs interpreting on your side.

| Flag | Effect |
|---|---|
| `--by phase\|task\|model\|author\|agent\|day\|month\|hour\|session\|branch\|attr` | one focused table instead of the dashboard |
| `--phase <id>` `--task <id>` `--model <name>` `--author <who>` | narrow the rows (`--model`/`--author` match on substring) |
| `--area <tag>` | only spend whose phase carries this area tag (`untagged` selects spend no area owns) |
| `--attr task\|phase\|window\|unattributed` | filter by attribution precision |
| `--since 7d\|2w\|3m\|YYYY-MM-DD`, `--until YYYY-MM-DD` | bound the window |
| `--top N` | cap TOP TASKS (default 10) |
| `--no-cost` | tokens only, no dollar figures |
| `--format md\|ascii` | `md` (the default above) renders pipe tables for this chat surface; `ascii` is the fixed-width terminal shape for pipes, logs and CI |
| `--color auto\|always\|never` | ANSI color for humans at a real terminal (`auto` = TTY with `NO_COLOR` unset; this chat surface is a pipe, so it stays plain; `md` never colors) |
| `--json` | machine-readable, for CI - keeps the cost fields beside `showCost`, which the payload carries at top level, rather than withholding either |
| `--backfill` | re-read every transcript and rebuild the ledger |
| `--place-sessions` | place, once, the unattributed rows of sessions plugin 3.6-3.9 ran on the task their stream file names (see below) |
| `--state-dir <dir>` | where `--place-sessions` looks for `sessions/` - by default the config's `stateDir` |

## Placing sessions run by plugin 3.6-3.9

Plugin 3.6.0 through 3.9.0 recorded no `session.ran` row for a writer or reviewer session it
started, so that spend sits in `unattributed` and nothing at read time can place it. What each
such session did leave is its stream, `<stateDir>/sessions/<task>.<role>.<stamp>.<pid>.jsonl`,
whose events carry the session id. `--place-sessions` reads those files and rewrites the
session's unattributed ledger rows onto the task the file names, and onto its phase from the
plan; a phase review's stream names a phase. The rows carry attribution `session`, the same
shape the read-time placement gives a session the plan does record.

- A session the plan's `sessions[]` or the journal already claim is skipped: it is placed at
  read time already, and a stream file does not overrule the record.
- Every stream it could not place is named with the reason: no `session_id` in the stream, the
  task not in the plan, the session claimed by two places, no ledger rows for it, or a file
  name that is not the 3.6-3.9 format.
- It prints, per task, the sessions, rows and tokens it placed. A second run finds those rows
  placed, opens no month file and says it placed nothing.
- It rewrites under the same `usage` lock and the same month-at-a-time replace as `--backfill`,
  and exits non-zero, naming the month, when a month file was not rewritten cleanly. Run it
  again.

## What the numbers mean

- **Attribution.** Subagent spend is matched to a task exactly (each subagent owns its own
  transcript). Orchestrator spend is matched to whichever phase claimed the session. Anything else
  — ad-hoc edits, `#no-plan` work, sessions predating the ledger — lands in `unattributed` and is
  still counted. A run showing everything as `unattributed` is normal on a repo that has not run a
  phase since metering was installed.
- **Cost is labelled `equiv`** because it is computed from a price table, not from a bill.
  Subscription plans carry no per-token charge, so treat it as "what this would have cost on the
  API", not as money spent.
- **Cache read dominating the token total is healthy** — it is the cheapest tier by a factor of
  fifty. A high cache hit rate means the prompt prefix is stable and being reused.
- **Area is a property of the plan, joined at read time** — a row carries a `phaseId` and the
  phase carries the tags, so re-tagging a phase re-attributes its whole ledger history on the next
  read, with no backfill. A phase tagged with several areas counts its rows under **each** tag, so
  the `BY AREA` rows can sum past the total — the output says so when it applies. `untagged` is
  where spend with no area lands (untagged phase, unknown phase, or no phase on the row).
- **`MONTHLY` appears once the rows in view span two calendar months** — one month would restate
  the totals line. Its ledger columns follow the filters; its plan columns (tasks done, bugs,
  fixed, merged) count the **whole project** by event month, and the footer says so. `--by month`
  is the same bucketing as a plain grouped table.

## When there is no data

The output says so and points at `--backfill`. Metering is a `Stop` / `SubagentStop` / `SessionEnd`
hook, so a brand-new install has nothing until a turn completes. `--backfill` reads the transcripts
already on disk and is idempotent — running it twice leaves identical totals.
