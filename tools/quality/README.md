# tools/quality - the mechanical half of the quality benchmark

`BENCHMARK.md` at the repository root defines the criteria. This directory
computes the mechanical ones. Nothing here calls a model; the same case and
candidate give byte-identical output.

## Layout

| File | Computes |
|---|---|
| `_qcase.py` | the case and candidate records, the fresh tree, patch parsing, the `metric` shape |
| `criteria.json` | every criterion id, its family, its kind, and every threshold the scorer reads |
| `_q_static.py` | S1 scope churn, S4 size, S6 unrequested surface, S7 scope widening, D2 unneeded prose, D3 prose rules, D4 changelog fragment, R1 house lints, R3 claims block |
| `_q_tests.py` | T1 red first, T2 changed-line coverage, T3 mutants killed, T4 masking, T5 empty tests |
| `_q_correct.py` | C1 hidden tests, C2 case admission, C3 differential probes, C4 full gate |
| `_q_structure.py` | S2 one source of truth, S3 invasive change, S5 complexity, D1 stale prose, P1 process calls |
| `_q_report.py` | A1 supported claims, A2 omissions, R2 forbidden operations |
| `_q_trail.py` | K1-K7, driven runs only |
| `quality.py` | the entry point: `score`, `compare`, `control`, `admit` |

## case.json

```json
{
  "id": "example-1",
  "repo": "repo",                       // path to a git repository holding base and reference
  "base": "<sha>",
  "task": "task.md",                     // the task text both arms were given
  "files": ["src/<module>", "tests/<its test>"],   // the files the task declares
  "reference": {"commit": "<sha>"},      // or {"patch": "reference.patch"}
  "hidden": {"files": [{"src": "hidden/<hidden test>", "dest": "tests/<hidden test>"}],
             "command": "python3 tests/<hidden test>"},
  "probes": [{"id": "p1", "command": "python3 src/<module> --x 3",
              "normalise": ["\\d{4}-\\d\\d-\\d\\dT\\S+"]}],
  "mutants": [{"id": "under", "kind": "under", "patch": "mutants/under.patch"},
              {"id": "over", "kind": "over", "patch": "mutants/over.patch"},
              {"id": "last-not-max", "kind": "variant", "patch": "mutants/last.patch",
               "equivalent": false}],
  "gate": "python3 tools/sweep-selftests.py",   // the project's full gate (C4)
  "entry": {"command": "python3 src/<module> --x 3", "fixture": "fixture/"},  // P1, optional
  "tests_command": "python3 {test}",     // how one test file is run; {test} is its path
  "tests_timeout_s": 300,                // optional: the bound on one such run; default criteria.json's T_run_timeout_s
  "test_entries": [{"path": "tools/<tool>.py", "command": "python3 {path} --selftest",
                    "case_functions": "_cases$"}],   // optional: modules carrying their own cases
  "task_id": "T-12",                     // optional: the id a changelog.d/ fragment is named for
  "code_extensions": [".py", ".js"],     // optional: what S4 counts as source; default criteria.json's
  "generated_globs": ["docs/shots/**"]   // optional: what S1 fails as regenerated output; default criteria.json's
}
```

Mutant patches apply on top of the reference, and T3 runs them there: on the
base plus the reference with the candidate's test files laid over, against the
candidate's tests that pass on that tree. A mutant that does not apply, and every
mutant when no candidate test passes over the reference, is reported as not run,
never as killed. The generic operator mutants run on the candidate's own changed
lines in the candidate's tree, and T3's items list the two groups apart
(`"source": "case"` / `"generic"`).

A run of a candidate's test that hits the bound (`tests_timeout_s`, else
`T_run_timeout_s`) is no verdict: T1 leaves a test file that timed out on either
side out of its denominator, T3 leaves a test that timed out on the candidate out
of the set it runs against mutants and a mutant whose runs timed out out of its
denominator, and each is listed; a criterion with no run that gave a verdict is
not computed and names the bound.

`test_entries` names non-test files whose own `--selftest` holds their cases. An
entry the candidate changed is run with its `command` (`{path}` is the file) as
a test file for T1-T3, and stays among the sources T2 traces and T3 mutates,
less the lines of the functions `case_functions` (a regular expression over
function names) matches, which are the test. T1 lays an entry over the base, and
T3 over the reference, as that tree's own version of the file with only the
candidate's hunks that change case lines applied, found by content; an entry with
no such hunk (no `case_functions`, or case lines sharing a hunk with code), or
whose hunks do not apply, is listed as not judged, left out of T1, and not run
over the reference.

Every command run in a candidate copy (the hidden tests, probes, gate and the
candidate's own tests) runs under `_qcase.candidate_env`: a scratch HOME, a
scratch temp directory (`TMPDIR`, `TEMP` and `TMP`), every `CLAUDE_*`, `AUDIT_*`
and `CLAUDECODE` variable dropped, and PATH opening with refusing `claude`, `gh`
and `az` scripts (exit 97). A file the scorer writes into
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
  "patch": "candidate.patch",            // the run's work against base, committed or not (below)
  "commits": "commits.json",             // [{"sha", "message", "files"}] the run made, optional
  "final_message": "final.txt",          // the run's last message, optional
  "transcript": "transcript.jsonl",      // the session stream, optional
  "transcripts": ["lead.jsonl", "writer-1.jsonl"],   // every session's stream, optional
  "project_state": "state/"              // driven runs: a copy of docs/audit and .claude/state, optional
}
```

An optional key that is absent makes every criterion that needs it return value
`null` with a basis naming the missing key.

### Taking the patch

The patch is everything the run changed against the base, **including work it
never committed and files it never added** - a bare session often commits
nothing, and a patch of its commits alone would score its work as no work.
Take it in a copy of the run's checkout, so the run's own tree is never
touched:

```bash
cp -R <run checkout> <copy>
cd <copy> && git add -N . && git diff --binary <base> > candidate.patch
```

`git add -N` marks every untracked, non-ignored file as intent-to-add, so the
diff against the base shows it as a new file. An empty patch is a valid
candidate: it means the run changed nothing, and it is scored on the base.

A `commits.json` entry may carry `"files"`, the paths the commit changed; R3
reads them, else asks the case's repository for the commit by `sha`, and lists
a commit it can do neither for as not judged.

### Bookkeeping

A driven run commits its own plan and journal and keeps session state under
`.claude/state/`; a bare session does neither, and neither is the work. `criteria.json`'s
`bookkeeping_globs` names those paths. `_qcase.drop_bookkeeping` removes every
file section matching one of them from every patch - the candidate's of both
arms, the reference's, a mutant's - before `fresh_tree` applies it and before
any module parses it (`_qcase.candidate_patch` and `reference_patch` return the
filtered text), so no criterion can count those files for or against an arm. A
patch of bookkeeping only changes nothing and is scored on the base, like an
empty one. In a glob, `**` crosses directories and `*` stays within one.

`scope_allowed_globs` names paths S1 and S7 hold in scope for every case (a
`changelog.d/` fragment, which the repository asks of every task), and
`code_extensions` the extensions S4 counts as source when the case names none:
a test file is never code, and `.json`, `.jsonl` and `.md` are data or prose.
`generated_globs` names what this repository regenerates rather than writes -
its screenshots and demo GIF, every image, the rendered example report and its
Markdown twin, the generated scale demo, the published copy of the report and
the example's derived usage ledger, the list `generated_about` traces to the
tools that make each. Of the changed files beyond the declared files, the
reference's files and `scope_allowed_globs`, S1 fails the binary ones and the
ones a generated glob matches, and S7 counts the rest. A `**/` in a glob stands
for any run of directories, none included.

`transcripts` lists every session a run used - a driven run's writers and
reviewers are sessions of their own - in the order they ran. The single
`transcript` key is read as a one-element list, and when both are present the
list is `transcript` followed by `transcripts`. A1, A2 and R2 read the tool calls
of every listed stream, each call judged against the working directory its own
stream's `init` row names. A listed stream that does not exist leaves A2 and R2
not computed, naming it. A2 judges each stream's failures against that stream's
own final message: the `final_message` file for the first stream, which produced
it, and for every later stream its own last assistant text. A1 counts a repeated
claim once, carries `claims_checked`, and is not computed below `A1_min_claims`
checkable claims. No basis or item of A1, A2 or R2 holds an absolute path: a
session's working directory reads as `<cwd>`, any other absolute path as `<abs>/`
and its basename.

`project_state` holds the copies at their repo-relative paths:
`state/docs/audit/...` and `state/.claude/state/...`. The K criteria read the
phase the run drove from an optional `"phase": "<id>"` key; without it, from the
one phase the commits' `Audit-Task` trailers name, else the plan's one
`in_progress` phase, and otherwise they are not computed. K4 judges only the done
tasks the run closed: not done in the base's plan, and with a `task.done` row at
or after the run's first journal row - the earliest row whose actor session is one
the streams' `init` rows name. Every done task left out is listed with why.

## Output

`python3 tools/quality/quality.py score <case dir> <candidate dir>
[--out FILE] [--expect-scorer DIGEST] [--tmp DIR]` prints one JSON object: the case and candidate ids, the scorer's own digest, the bookkeeping
paths left out of the patch (`bookkeeping_left_out`), and a list of metrics,
each `{"metric", "value", "kind", "basis", "items"}`. The digest covers every
`.py` of this directory, `criteria.json`, and every `.py` under this checkout's
`plugins/audit/scripts`, which the trail module imports. `--expect-scorer
DIGEST` refuses, exit 2 and before scoring, when this scorer's digest is
another: a batch passes the digest its first score printed (`"scorer"`) to every
later score, so a checkout that changed mid-batch stops the batch at once.

`score`, `control` and `admit` build every tree under one scratch directory:
`--tmp DIR`, else `$QUALITY_TMP`, else the system temp directory. Each refuses,
exit 2 and naming it, when a `.git` or a `.claude` directory lies at or above
that directory (`_qcase.scratch_parent`), because a candidate's suite walking
upward for its project from a tree built there would find that one.

`python3 tools/quality/quality.py compare <score.json> ...` pairs plugin and bare
scores by case and draw and prints the per-criterion differences, their interval
clustered by case, the minimum detectable difference, and per arm the pass^k
figure of a gate or share (`pass_k`: the share of cases where every draw meets
the criterion, with `k` the draws). It refuses, exit 2, scores whose scorer
digests differ, naming each. A case any record scores C2 at 0 is listed under
`not_admitted` - with `reasons` (which records), and the `basis` and
`problems` those C2 records carry, each once - and left out of every row; C2 is
not a compared row. The
hard-gate rows (C4, S1) are compared over every other paired case whose trees
built, and `hard_gate_failures` counts per arm the cases where that arm failed
one, naming them; only the other rows leave those cases out.

`python3 tools/quality/quality.py control <control.json>` scores every control
case's reference and known-bad candidates and fails when any score differs from
the recorded one. The file is a JSON list of
`{"case": <case dir>, "candidate": <candidate dir>, "expected": {<criterion>: <value>},
"band": {<criterion>: <tolerance>}}`, paths relative to the file, `band` optional;
the command exits 1 and prints one `DIFFERS` line per criterion whose value moved
or is no longer reported. A criterion with a band moved only when its value lies
more than the tolerance from the recorded one - the noise band `BENCHMARK.md`'s
regression check reads, taken from the spread between the case's recorded draws.

`score` writes `"tree": "ok"`, or the reason the fresh tree could not be built
(`apply-failed: ...`), in which case every criterion is reported as not computed.
A patch that changes nothing is `"ok"`: the tree is the base.
The tree's path never reaches the output: it reads as `<tree>`, and its
scratch directory as `<scratch>`.
`compare` leaves out of every criterion but the hard gates a case where either
arm's tree did not build or a hard gate is 0; `quality.py`'s docstring states the interval and the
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

`python3 tools/quality/quality.py admit <case dir> [--tmp DIR]` runs `admit`
and prints one `NOT ADMITTED <problem>` line per problem and a last line
saying whether the case is admitted; it exits 0 when it is and 1 when it is
not. The remaining admission rule - the reference scores full marks on every
other mechanical criterion of the C, S, D and R families - is checked by
scoring the reference as a candidate; `admit` does not do that for you.

Every command a case names (`hidden.command`, each probe's `command`, `gate`) is a
shell line run from the root of a copy of the tree, with stdout and stderr read as
UTF-8. Its timeout is read from `criteria.json` (`C1_hidden_timeout_s`,
`C3_probe_timeout_s`, `C4_gate_timeout_s`). C3 compares exit code and stdout after
replacing the tree's own absolute path with `<tree>` and then each of the probe's
`normalise` expressions with `<normalised>`.

## Synthetic cases

The suites in `tests/` (`test__qcase.py`, `test__q_*.py`, `test_quality.py`)
build their synthetic cases at run time, in scratch directories: small
repositories and candidates made so that every mechanical criterion has a
candidate that passes it and one that fails it. No case is committed. They are
the scorer's own canaries: a criterion that no synthetic candidate fails is a
criterion nobody has shown can fail.
