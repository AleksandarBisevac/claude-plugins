---
name: fixing-process-stalls
description: What to do when a drive, gate, landing, merge or CI run stops, or needs a hand workaround, for a reason other than the code under test — a reader refusing, a tree reading stale plan state, a gate red for a missing tool, a merge nobody has a verb for, CI red on bookkeeping. A process stall outranks every other open item: unblock the run with the smallest step, file the cause in the manifest at once, and fix it next, ahead of the queue. Use whenever a run stops or you route around the tooling by hand, and before choosing what to work on next.
---

# Fixing process stalls

A defect in the process that builds the code costs every task after it, and it is paid again each
time somebody quietly works around it. So it is not triaged with the rest: it goes first.

## Is it a stall, or a failure of the code?

One test: **did the run stop, or did a person have to route around the tooling, while the code was
fine?** If yes, it is a stall. If the code under test is wrong, it is an ordinary bug.

| A stall | Not a stall |
|---|---|
| the drive refuses to start or step for a reason that is not the task's code: a reader refusal, a tree reading stale plan state, two tasks each red at base on the other's suite | a task's own test going red because its change is wrong |
| a gate red for a reason that is not the code under test: a tool or `node_modules` missing from a tree, a lint no task gate runs, a timeout from load | a gate red because the lint it runs found a real defect |
| landing or merging needing hand work: no worktree for main, no verb to take main into a phase branch, a merge driver not installed | a merge conflict inside code two tasks both edited |
| CI red on bookkeeping: a bug CI filed itself blocking the next run | CI red on a failing suite |

When you cannot tell, ask the question once more of the failing line: would a person who had never
seen this task's diff still hit it? If so, the cause is in the process.

## The order

1. **Unblock the current run with the smallest step** that lets it continue. This is a workaround,
   and it is named as one.
2. **Record the cause in the manifest now**, while you can still see it: `/audit:bug`, or a task in
   the earliest live phase. The record names the cause, not the workaround, and carries the command
   that shows it.
3. **Fix it next**, ahead of the queue. A task already in flight may finish; no new task, bug or
   phase starts until the fix has landed.

A stall is never filed as a low and never waits in a followups list for a later phase. A bug the
tooling cannot see stops nothing, which is why the manifest is the place and a session note is not.

## The second occurrence

When the same kind of stall shows up again, a hand workaround is no longer acceptable for it: the
first occurrence was a defect, the second is a defect somebody chose to keep. Look the kind up in the
manifest before working around it; if its fix has not landed, the fix is the next thing done, not a
second workaround.

## What not to do

- **Keep a private followups list.** Nothing reads it, so it stops nothing.
- **Batch stalls with lows.** A batch is worked when the queue is quiet, and a stall is what keeps
  the queue from being quiet.
- **Route around one silently.** Every workaround is named in the run's report beside the id it was
  filed under. A workaround with no id is a stall nobody can find again.

## Before you hand it over

`before-you-claim` applies to the record you write: the cause is a sentence the code can confirm, so
show the line or the command that reproduces it, and cite the constraint rather than a register id.
