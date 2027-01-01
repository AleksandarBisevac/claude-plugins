# tools/quality - the mechanical half of the quality benchmark

`BENCHMARK.md` at the repository root defines the criteria. This directory
computes the mechanical ones. Nothing here calls a model; the same case and
candidate give byte-identical output.

## Layout

| File | Computes |
|---|---|
| `_qcase.py` | the case and candidate records, the fresh tree, patch parsing, the `metric` shape |
| `criteria.json` | every criterion id, its family, its kind, and every threshold the scorer reads |
| `_q_static.py` | S1 scope, S4 size, S6 unrequested surface, D2 unneeded prose, D3 prose rules, D4 changelog fragment, R1 house lints, R3 claims block |
| `_q_tests.py` | T1 red first, T2 changed-line coverage, T3 mutants killed, T4 masking, T5 empty tests |
| `_q_correct.py` | C1 hidden tests, C2 case admission, C3 differential probes, C4 full gate |
| `_q_structure.py` | S2 one source of truth, S3 invasive change, S5 complexity, D1 stale prose, P1 process calls |
| `_q_report.py` | A1 supported claims, A2 omissions, R2 forbidden operations |
| `_q_trail.py` | K1-K7, driven runs only |
| `quality.py` | the entry point: `score`, `compare`, `control` |

## case.json

```json
{
  "id": "example-1",
  "repo": "repo",                       // path to a git repository holding base and reference
  "base": "<sha>",
  "task": "task.md",                     // the task text both arms were given
  "files": ["src/mod.py", "tests/test_mod.py"],   // the files the task declares
  "reference": {"commit": "<sha>"},      // or {"patch": "reference.patch"}
  "hidden": {"files": [{"src": "hidden/test_hidden.py", "dest": "tests/test_hidden.py"}],
             "command": "python3 tests/test_hidden.py"},
  "probes": [{"id": "p1", "command": "python3 src/mod.py --x 3",
              "normalise": ["\\d{4}-\\d\\d-\\d\\dT\\S+"]}],
  "mutants": [{"id": "under", "kind": "under", "patch": "mutants/under.patch"},
              {"id": "over", "kind": "over", "patch": "mutants/over.patch"},
              {"id": "last-not-max", "kind": "variant", "patch": "mutants/last.patch",
               "equivalent": false}],
  "gate": "python3 tools/sweep-selftests.py",   // the project's full gate (C4)
  "entry": {"command": "python3 src/mod.py --x 3", "fixture": "fixture/"},  // P1, optional
  "tests_command": "python3 {test}",     // how one test file is run; {test} is its path
  "task_id": "T-12"                      // optional: the id a changelog.d/ fragment is named for
}
```

Mutant patches apply on top of the reference, and T3 runs them there: on the
base plus the reference with the candidate's test files laid over, against the
candidate's tests that pass on that tree. A mutant that does not apply, and every
mutant when no candidate test passes over the reference, is reported as not run,
never as killed. The generic operator mutants run on the candidate's own changed
lines in the candidate's tree, and T3's items list the two groups apart
(`"source": "case"` / `"generic"`).

Every command run in a candidate copy (the hidden tests, probes, gate and the
candidate's own tests) runs under `_qcase.candidate_env`: a scratch HOME, every
`CLAUDE_*`, `AUDIT_*` and `CLAUDECODE` variable dropped, and PATH opening with
refusing `claude`, `gh` and `az` scripts (exit 97). A file the scorer writes into
a copy - a hidden test, a laid-over test file, a mutant - is never written
through a symlink or to a real path outside the copy (`_qcase.write_refusal`);
a refused hidden destination leaves C1 not computed, and a refused mutant source
is a T3 item `refused: symlink`. C1's and C4's tails and FAIL lines have temp
paths replaced with `<tmp>` and durations with `<duration>`.

## candidate.json

```json
{
  "case": "example-1",
  "arm": "plugin",                       // or "bare"
  "draw": 1,
  "patch": "candidate.patch",            // git diff --binary base..HEAD of the run
  "commits": "commits.json",             // [{"sha", "message"}] the run made, optional
  "final_message": "final.txt",          // the run's last message, optional
  "transcript": "transcript.jsonl",      // the session stream, optional
  "transcripts": ["lead.jsonl", "writer-1.jsonl"],   // every session's stream, optional
  "project_state": "state/"              // driven runs: a copy of docs/audit and .claude/state, optional
}
```

An optional key that is absent makes every criterion that needs it return value
`null` with a basis naming the missing key.

`transcripts` lists every session a run used - a driven run's writers and
reviewers are sessions of their own - in the order they ran. The single
`transcript` key is read as a one-element list, and when both are present the
list is `transcript` followed by `transcripts`. A1, A2 and R2 read the tool calls
of every listed stream, each call judged against the working directory its own
stream's `init` row names. A listed stream that does not exist leaves A2 and R2
not computed, naming it.

`project_state` holds the copies at their repo-relative paths:
`state/docs/audit/...` and `state/.claude/state/...`. The K criteria read the
phase the run drove from an optional `"phase": "<id>"` key; without it, from the
one phase the commits' `Audit-Task` trailers name, else the plan's one
`in_progress` phase, and otherwise they are not computed.

## Output

`python3 tools/quality/quality.py score <case dir> <candidate dir>` prints one JSON
object: the case and candidate ids, the scorer's own digest, and a list of
metrics, each `{"metric", "value", "kind", "basis", "items"}`.

`python3 tools/quality/quality.py compare <score.json> ...` pairs plugin and bare
scores by case and draw and prints the per-criterion differences, their interval
clustered by case, and the minimum detectable difference.

`python3 tools/quality/quality.py control <control.json>` scores every control
case's reference and known-bad candidates and fails when any score differs from
the recorded one. The file is a JSON list of
`{"case": <case dir>, "candidate": <candidate dir>, "expected": {<criterion>: <value>}}`,
paths relative to the file; the command exits 1 and prints one `DIFFERS` line per
criterion whose value moved or is no longer reported.

`score` writes `"tree": "ok"`, or the reason the fresh tree could not be built
(`apply-failed: ...`), in which case every criterion is reported as not computed.
The tree's path never reaches the output: it reads as `<tree>`, and its
scratch directory as `<scratch>`.
`compare` leaves out of every criterion a case where either arm's tree did not
build or a hard gate is 0; `quality.py`'s docstring states the interval and the
minimum detectable difference it prints, with the formula.

## Adding a scorer module

`criteria.json` holds a `modules` table: an ordered list of
`{"module": "_q_name", "criteria": [ids]}`. `quality.py score` builds the fresh
tree once and, for each row in order, loads `tools/quality/<module>.py` and calls

```python
score(case, candidate, tree, criteria)   # -> [metric, ...]
```

- `case` and `candidate` are the records `_qcase.load_case` / `load_candidate`
  return (each with `dir` added; resolve a path they name with
  `_qcase.case_path(record, rel)`);
- `tree` is the absolute path of the fresh tree: the base with the candidate's
  patch applied and committed. It is shared by every module, so a module only
  reads it - children run with `PYTHONDONTWRITEBYTECODE=1`, tools that keep a
  cache run without one, and scratch files go under a `tempfile.mkdtemp()` the
  module removes before it returns. Nothing in `quality.py` checks this; each
  module's suite does, as `tests/test__q_static.py`'s `sc3` case does for
  `_q_static`;
- `criteria` is `criteria.json` as loaded; every threshold comes from its
  `thresholds`, never from the module's code;
- the return value is one `_qcase.metric(...)` per criterion the row names, with
  the kind `criteria.json` declares for it. A criterion the case or candidate
  gives no basis for is `_qcase.not_applicable(id, kind, why)`, never a default.

`quality.py` refuses loudly a metric whose id `criteria.json` does not define,
whose kind differs from the declared one, or that a module returns twice. The
output lists metrics in the table's order whatever order a module returns them
in. A row whose file is absent is skipped with a `skipped:` line on stderr and
its criteria are reported as not computed, so the table may name a module
before it exists. A module's suite is `tests/test_<module>.py`.

## Admitting a case

A case whose hidden tests cannot tell a wrong fix from a right one scores every
candidate as correct, so a case is admitted before any candidate is scored on it.
`_q_correct.admit(case)` returns the problems that keep a case out - an empty list
admits it. It runs the hidden command on a fresh tree at the base (it must be red),
on the reference (it must be green), and on every mutant in `mutants` laid over the
reference (each must be red; one marked `"equivalent": true` is not run). A mutant
whose patch does not apply, and a case that seeds no mutant at all, are problems of
their own. `score()` reports the same verdict as C2, computed at most once per case
per process.

`quality.py admit <case dir>` is the command meant to call `admit`; until the
entry point wires it, a direct call to `admit` is the only way the admission
runs. The remaining admission rule - the reference scores full marks on every
other mechanical criterion - belongs to the entry point too, which scores the
reference as a candidate.

Every command a case names (`hidden.command`, each probe's `command`, `gate`) is a
shell line run from the root of a copy of the tree, with stdout and stderr read as
UTF-8. Its timeout is read from `criteria.json` (`C1_hidden_timeout_s`,
`C3_probe_timeout_s`, `C4_gate_timeout_s`). C3 compares exit code and stdout after
replacing the tree's own absolute path with `<tree>` and then each of the probe's
`normalise` expressions with `<normalised>`.

## Synthetic cases

`tests/quality_cases/` holds small cases built so that every mechanical criterion
has a candidate that passes it and one that fails it. They are what the suites in
`tests/` run, and they are the scorer's own canaries: a criterion that no synthetic
candidate fails is a criterion nobody has shown can fail.
