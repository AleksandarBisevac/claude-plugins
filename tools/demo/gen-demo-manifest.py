#!/usr/bin/env python3
"""
Synthetic LARGE audit manifest for demos, screenshots and CI — stdlib only.

Two of this repo's most visible artifacts were built from a manifest that was never
committed: `docs/demo-large.html` (the "big audit" scale demo) and the
`docs/screenshots/panel-*.png` set, which exists to back the claim that the
composition table stays usable at 50 phases x 20 tasks. Neither could be
regenerated, so both drifted — on the day this file was written the panel shots
showed three tabs against a UI that had already grown a fourth.

That clause is history and is now written as history. It stood here in the present
tense, carrying two live counts ("the six panel-*.png" and "a UI that has four"),
long after both went wrong: there are sixteen shots today, the UI has six tabs, and
the shots have matched it ever since they became regenerable. Nothing lints prose,
so the only numbers that belong in it are the ones that cannot rot.

This generates that fixture on demand instead of storing it. Nothing it writes needs
committing: the same flags always produce the same bytes, so CI can build the
fixture, capture from it, and throw it away.

    gen-demo-manifest.py <out-dir> [--phases 50] [--tasks 20] [--seed 11]
                                   [--single-file] [--selftest]

WHAT IT DELIBERATELY CONTAINS. A fixture that only holds healthy rows exercises
none of the surfaces that matter, so this one carries every state a reader can
filter on: all four phase statuses and all four task statuses, a phase gated behind
another (`blockedBy`) and a task gated behind a phase, a pinned phase (`priority`, so
the report draws its Sort select), cross-task `dependsOn`,
budgets both under and over, `area` tags so the monorepo grouping has something to
group, tasks with and without `skills` so the panel's "needs skills" filter has
both sides, all three levels of the review-skill chain plus the explicit null that
stops it, sign-off with and without findings, work deferred out of scope, a parked
proposal and a materialized one, and every bug state `_manifest_vocab.BUG_STATUS`
defines including the reciprocal bug<->task links.

WHAT KEEPS THAT LIST HONEST. Not this paragraph — prose is not linted, and the
fixture had drifted 54 fields behind the schema before anything noticed.
`schema_coverage()` below derives the field set FROM THE SCHEMA FILE and requires
every field to be either carried here or named in `SCHEMA_EXEMPTIONS` with the
reason it is not, so a field added to the schema tomorrow arrives as a gap.

WHAT IT DELIBERATELY DOES NOT CONTAIN — AND CAN BE ASKED TO. `phase.claim` is a
live lease, and this generator's default output is what the committed
`docs/demo-large.html` and panel screenshots are rendered from, so the default
carries none. `generate(with_claim=True)` stamps one, for a suite that throws its
fixture away, and there is no CLI flag that reaches it. That opt-in is what makes
the exemption a policy about publishing rather than a gap in the generator, and it
is the only thing that puts a fixture in front of
`_manifest_phases._check_claim`. See the section above `_claim_for`.

DETERMINISTIC BY CONSTRUCTION. A fixed seed, a fixed base date, no wall-clock. The
validator's rules are respected by construction rather than by luck — in
particular a `done` phase never contains an unfinished task, which is the
constraint that makes naive random status assignment produce an invalid manifest.
`tests/test_gen_demo_manifest.py` pins determinism, referential
integrity, schema coverage and that constraint - this file carries no inline
`--selftest` any more, and its cases live there with byte-identical labels. The
count they once stood at is deliberately not written here: it rots, and this
docstring has already carried two numbers that did.
"""
import argparse
import datetime
import hashlib
import json
import os
import random
import sys
import zlib

# The path bootstrap, adapted: this file lives in tools/demo/, outside scripts/, so
# the anchor is found by the known layout rather than by walking up for `_output.py`
# (the same shape as `tools/where.py`). `tools/demo/` goes on the path too, because
# the three demo files reach each other by bare basename.
_here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(_here))
_scripts = os.path.join(REPO, "plugins", "audit", "scripts")
for _p in (_scripts, _here):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()

import _claude_home  # noqa: E402  (a usage error names this copy and a newer installed one)
import _evidence_io  # noqa: E402  (the recorder's own row builder, record shape and pointer shape)
import _manifest_io as _mio  # noqa: E402  (recorded_attempt: one reading of `attempts`, shared with the recorder)
import _loader  # noqa: E402  (the one way scripts/ loads a sibling script as a library)
import _demo_cast  # noqa: E402  (the demo's author identities, shared with gen-demo-usage)
import _task_timing  # noqa: E402  (the one builder of a task's `timing` record and its stages)

# --- demo vocab -----------------------------------------------------------------
# No wall-clock anywhere: every timestamp is derived from this.
BASE = datetime.datetime(2026, 4, 1, 9, 0, 0)

AREAS = ("backend", "web", "mobile", "infra")
RISKS = ("low", "med", "high")
# Mirrors the example manifest: haiku for low risk, sonnet for med, opus for high.
# The audit's own rule forbids haiku for `risk: high` — respected by construction.
RISK_MODEL = {"low": "haiku", "med": "sonnet", "high": "opus"}
TEST_MODES = ("tdd", "regression", "gate-only")

SKILL_POOL = ("clean-typescript", "pragmatic-testing", "web-security",
              "safe-incremental-refactor", "structured-code-review")

TITLE_VERBS = ("Harden", "Validate", "Escape", "Memoize", "Rate-limit", "Deduplicate",
               "Normalize", "Cache", "Instrument", "Guard", "Simplify", "Backfill")
TITLE_NOUNS = ("the checkout payload", "the session cookie", "the product query",
               "the catalog selector", "the auth middleware", "the price rounding",
               "the image pipeline", "the retry policy", "the audit log",
               "the feature flags", "the webhook handler", "the search index")

# The fixture's OWN declared rate table, written into `.claude/audit.config.json`
# by `write_config()` - a literal, the same way `examples/acme-store`'s committed
# config carries one, rather than a read of `_usage_core.DEFAULT_PRICING`. A row
# is priced once, with the project's own table: pointing this at the shipped
# constant would mean every committed artifact `gen-demo-usage.py` prices from
# this fixture moves the day that constant does, which is the drift a declared
# table exists to stop. The figures were copied from the shipped table while it
# was dated CONFIG_PRICING_AS_OF and are frozen there on purpose, so they are free
# to fall behind it; `tests/test_gen_demo_manifest.py` pins the shape and the
# date this table carries, never the figures.
#
# CONFIG_PRICING_AS_OF is that date, and the one the fixture's
# `meta.usage.pricingAsOf` prints beside every figure priced from this table.
# It is NOT the shipped table's date: that moves when the shipped rates do, and a
# demo dated by it would claim a basis its numbers did not come from.
CONFIG_PRICING_AS_OF = "2026-08-06"
CONFIG_PRICING = {
    "_default":          {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
    "claude-opus-5":     {"in":  5.0, "out": 25.0, "cacheW5m":  6.25, "cacheW1h": 10.0, "cacheR": 0.5},
    "claude-sonnet-5":   {"in":  3.0, "out": 15.0, "cacheW5m":  3.75, "cacheW1h":  6.0, "cacheR": 0.3},
    "claude-haiku-4-5":  {"in":  1.0, "out":  5.0, "cacheW5m":  1.25, "cacheW1h":  2.0, "cacheR": 0.1},
    "claude-fable-5":    {"in": 10.0, "out": 50.0, "cacheW5m": 12.50, "cacheW1h": 20.0, "cacheR": 1.0},
}


# --- generation -----------------------------------------------------------------
def _load_manifest_io():
    return _loader.load_script("_manifest_io.py", modname="_manifest_io")


def _expects_red_first(mode, tests_add):
    """`expectRedFirst` as `/audit:task add` writes it: the one rule is
    `audit-task._expects_red_first`, asked rather than copied."""
    verb = _loader.load_script("audit-task.py", modname="audit_task_for_demo")
    return verb._expects_red_first(mode, tests_add)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(rng):
    return "".join(rng.choice("0123456789abcdef") for _ in range(7))


def _phase_plan(n_phases):
    """Assign a status to each phase so the mix is representative AND valid.

    Ordering is load-bearing. `done` phases come first because the validator
    rejects a done phase holding an unfinished task, and a reader scanning the
    composition table expects finished work above live work. Exactly one phase is
    `in_progress` — that is what the runtime permits and what makes the "resumable"
    line in `/audit:status` meaningful.
    """
    if n_phases < 4:                       # keep all four states representable
        return (["done"] * max(0, n_phases - 3)
                + ["in_progress", "blocked", "pending"][:n_phases])
    n_done = max(1, int(n_phases * 0.35))
    n_blocked = max(1, int(n_phases * 0.08))
    plan = ["done"] * n_done + ["in_progress"]
    plan += ["blocked"] * n_blocked
    plan += ["pending"] * (n_phases - len(plan))
    return plan[:n_phases]


def _task_statuses(phase_status, n_tasks, rng):
    """Task statuses consistent with the phase's own status."""
    if phase_status == "done":
        return ["done"] * n_tasks
    if phase_status == "in_progress":
        # A live phase mid-flight: some finished, one running, one stuck, rest queued.
        out = ["done"] * max(1, n_tasks // 3)
        if len(out) < n_tasks:
            out.append("in_progress")
        if len(out) < n_tasks:
            out.append("blocked")
        return (out + ["pending"] * (n_tasks - len(out)))[:n_tasks]
    return ["pending"] * n_tasks           # blocked + pending phases: nothing started


def _tests_add(mode, rel):
    """The tests a task promises to author, in the wording its MODE gives them.

    `audit-task.py` writes `expectRedFirst` beside this list, and
    the schema says the list's meaning is mode-dependent. So the two must be
    generated together or the fixture would ship a manifest that disagrees with
    itself about what its own tests are for.

    THE `tdd` ENTRY LEADS WITH ITS PATH, and that ordering is load-bearing rather
    than a house style: `tests_add_path` extracts the path an entry NAMES so
    `commit_scope` will allow the file the task is declared to create, and a
    `tdd` entry that names none is a finding. The `regression` wording keeps the
    path mid-sentence on
    purpose - that mode promises no new file, so nothing derives a path from it.
    """
    if mode == "tdd":
        return ["%s: a failing repro that must go red on current code" % rel]
    if mode == "regression":
        return ["a guard locking %s's corrected behaviour" % rel]
    return []                              # gate-only authors no test at all


# The one runner `run-test-gate.ran_count` recognises, and the only way a row in
# this fixture can carry a check COUNT at all. Spelled here rather than inline
# because two things read it: the gate a task declares, and the step the recorded
# run reports against that gate.
COUNTED_KEY = "precommit"
TASK_GATE_KEY = "test"
# A gate entry is either a key `meta.buildCommands` resolves or a literal command,
# and the split here follows the SCOPE rather than a formatting preference. A key
# gives a step row a short name and leaves the command to say what it was, which
# matters because `run_gate` names a step after the ENTRY: an entry that is a whole
# shell command renders the same string twice on that row, once as the name and once
# as the command. So every gate whose scope is SHARED is a key.
#
# A TASK GATE IS THE ONE SCOPE THAT CANNOT BE SHARED, which is why the two below are
# literals. `commands/init.md` step 5.3 states the rule this encodes: a phase gate
# asks whether the repository is still whole and covers everything the phase touched
# together, while a task gate asks whether ONE diff did what it was asked to and is
# narrowed to that task's own files. No shared key can spell a scope that is
# different for every task, and on a task row the duplicated string IS the scope,
# which is the whole subject.
BUILD_COMMANDS = {"test": "yarn test", "lint": "yarn lint", "build": "yarn build",
                  COUNTED_KEY: "pre-commit run --all-files"}
PHASE_GATE_KEY = "test:%s"
PHASE_GATE_COMMAND = "yarn test --selectProjects %s"
# The path-scoped spellings, one per runner this fixture declares. Both take the
# task's OWN files and nothing else, which is what makes the entry DERIVED rather
# than chosen: `_task_gate` is handed `files` and the registered roots, and has no
# other material to narrow by.
TASK_GATE_COMMAND = "yarn test --findRelatedTests %s"
TASK_COUNTED_COMMAND = "pre-commit run --files %s"


def _build_commands():
    """`meta.buildCommands`, including the per-area gate each phase signs off with.

    The per-area entries are what keep a forty-phase monorepo demo from showing the
    same gate on every phase, and they are KEYS rather than literals for the reason
    above.
    """
    out = dict(BUILD_COMMANDS)
    for tag in AREAS:
        out[PHASE_GATE_KEY % tag] = PHASE_GATE_COMMAND % tag
    return out


def _ungated_phase(statuses):
    """Which phase declares NO gate at all, or None when the plan has no room for one.

    THE FIXTURE NEEDS A SUBJECT NOTHING GRADES. `No gate configured` and
    `No evidence` are two different sentences with two different repairs -- nothing
    here can be measured, versus it can be and never was -- and a fixture where
    every phase declares a `testGate` renders only the second of them, so the
    surfaces that tell them apart go unphotographed. The last phase is the one
    chosen because it is the one whose work has not started under any plan size, so
    an absent gate there reads as a phase nobody has written one for yet rather
    than as a gate somebody deleted.

    None below three phases, and that is derived rather than a floor: `_phase_plan`
    has no `pending` phase to spare until then, and taking the gate off a phase
    that is RUNNING would leave the fixture's own recorded runs with nothing to
    have run.
    """
    return len(statuses) if statuses and statuses[-1] == "pending" else None


def _task_gate(tstatus, files, roots):
    """The gate entries this task declares -- DERIVED from the files it touches.

    A TASK GATE IS NOT A SMALL PHASE GATE, and giving every task the phase's gate
    is the fault this signature exists to remove. The full suite on every
    task meant a plan running two phases at once asked for a whole worker fan-out
    per task; on a suite that boots a database per worker the machine runs out of
    cores and gates start going red for reasons no diff explains. Nothing guessed
    wrong there - the plan asked for it, which is why the repair is in what a plan
    is GENERATED to say.

    DERIVED, NEVER GUESSED. The narrowing reads `files` against the registered area
    roots and nothing else. A file under a root is narrowed with the runner's own
    source-to-test mode; a file under NONE of them has nothing to narrow by, so the
    wide key is the honest answer and the caller is expected to record why. A guess
    in that position trades a false red for a false green, and only one of those
    gets noticed. That branch is reached by no task this generator writes - every
    file it invents sits under an area root - so `tests/test_gen_demo_manifest.py`
    calls this function directly for it. A derivation whose "cannot" arm is
    exercised only by the fixture that never needs it would be a rule with one arm.

    TWO SHAPES ON PURPOSE, unchanged in reason and now narrowed in scope too.
    `ran_count` recognises exactly one runner, so a fixture whose every gate is
    `yarn test` reports "check count not knowable" on every row it will ever render,
    and can never reach `no-checks` -- a gate that exited 0 having checked NOTHING,
    which is the distinction this whole feature exists to draw. A fixture where
    every gate is counted loses the other half, which is what a real project's gate
    reports most of the time. So the fixture carries both, and the counted one is
    path-scoped the same way: a counted gate left repo-wide would have kept the
    fault above one runner along.

    WHICH TASK GETS WHICH IS DECIDED BY ROLE, NOT BY AN INDEX. The tasks a reader
    opens first are the ones still moving - the running task and the stuck one -
    and those are where a check count is worth showing. An `(pi + ti)` parity was
    tried first and measured: the running task's index moves with `--tasks`, so the
    parity landed differently across the sizes this generator is actually run at
    and the `no-checks` row appeared or vanished with the flags. A fixture state
    that comes and goes with a command-line argument is a state no gate can pin.
    """
    counted = tstatus in ("in_progress", "blocked")
    scoped = [f for f in files
              if any(f.startswith(r.rstrip("/") + "/") for r in roots)]
    if not scoped:
        return [TASK_GATE_KEY] + ([COUNTED_KEY] if counted else [])
    paths = " ".join(scoped)
    return ([TASK_GATE_COMMAND % paths]
            + ([TASK_COUNTED_COMMAND % paths] if counted else []))


def _review_findings(area, pi, tasks):
    """Sign-off findings in the STRUCTURED shape `agents/audit-reviewer.md` emits.

    The schema tolerates a plain string for back-compat and prefers the object;
    the demo shows the preferred one, because a fixture is also documentation of
    what to write. Each finding names a real file from the phase it belongs to -
    a `file` pointing nowhere is the kind of detail a reader checks first.

    BOTH SHAPES A REVIEW HOLDS, one each: the first finding RESOLVED the way
    `audit-task.py resolve-finding` writes it - `fixTask` a task of this phase,
    `commit` that task's own recorded commit, the resolution led by the fix - and
    the second still open, carrying neither field. Ids are `<phaseId>-R<n>`, the
    shape the `finding` verb allocates.
    """
    graded = ("low", "med", "high")
    pid = str(tasks[0]["id"]).rsplit(".", 1)[0] if tasks else "P0"
    out = []
    for i, task in enumerate(tasks[:2]):
        asked = "Cover it with a gate on the empty input."
        finding = {"id": "%s-R%d" % (pid, i + 1),
                   "severity": graded[(pi + i) % len(graded)],
                   "file": "%s:%d-%d" % (task["files"][0], 12 + 7 * i, 20 + 7 * i),
                   "issue": "The %s path is not covered for the empty-input case."
                            % area,
                   "resolution": asked}
        if i == 0 and task.get("commit"):
            finding.update(fixTask=task["id"], commit=task["commit"],
                           resolution="fixed in %s (%s): %s"
                           % (task["id"], task["commit"][:12], asked))
        out.append(finding)
    return out


def _phase_model(tasks):
    """The phase's DEFAULT executor tier, or None when there is no basis.

    The schema reads `model` as the tier the orchestrator spawns, and a task's
    own `model` overrides it - so a phase declares the tier its TYPICAL task
    needs, which is the modal risk among its tasks. Ties break upward, because
    the audit's own routing rule forbids haiku on high risk: a default that
    over-serves is recoverable, one that under-serves is a rule violation.

    "The riskiest task" was tried first and measured: at five tasks a phase
    almost always holds one `high`, so all 40 phases came out `opus` and the
    orchestrator ledger was as uniform as the DEFAULT_MODEL fallback it replaced
    - a basis, but one that answers the same for everybody, which is how a
    derived value quietly becomes a constant again.

    A phase with no risk-bearing task has NO basis, so it declares no tier.
    Falling back to a plausible-looking one is what this whole change is against.
    """
    risks = [t.get("risk") for t in tasks if t.get("risk") in RISK_MODEL]
    if not risks:
        return None
    modal = max(RISKS, key=lambda r: (risks.count(r), RISKS.index(r)))
    return RISK_MODEL[modal]


def _demo_areas():
    """The `meta.areas` registry, advisory owners included (v0.34).

    The owner identities are `_demo_cast.DEFAULT_AUTHORS`, imported rather than
    restated — an owner the ledger has never seen is exactly the mismatch
    /audit:doctor warns about, and this fixture exists to show the join working.
    They used to be read off `gen-demo-usage.py` through `_loader`, which is one
    entry point loading another for one name: the last of the seventeen edges
    `_deps.KNOWN_LAYER_DEBT` recorded. `infra` stays ownerless on purpose: the
    no-owner case must render too. Every entry carries a root because the
    validator warns on a rootless area and the selftest holds the fixture to zero
    warnings.
    """
    authors = _demo_cast.DEFAULT_AUTHORS
    blurb = {"backend": "Service and API passes",
             "web": "Storefront web passes",
             "mobile": "Mobile app passes",
             "infra": "Build and deploy passes"}
    out = {}
    for i, tag in enumerate(AREAS):
        entry = {"root": "src/%s" % tag, "description": blurb[tag],
                 # v0.37 B1/B2: every area declares a house default, so every
                 # task RESOLVES to something (area-first merge on show in the
                 # panel) and the unresolved-skills advisory has nothing to say
                 # about a fixture that is supposed to validate silently.
                 "skills": [SKILL_POOL[i % len(SKILL_POOL)]]}
        if tag != "infra":
            entry["owner"] = authors[i % len(authors)]
        # The MIDDLE of `phase.reviewSkill ?? areas[tag].reviewSkill ??
        # meta.reviewSkill`, and the level a monorepo actually uses: backend and
        # mobile get different reviewers because they are different codebases.
        # Not every area declares one — an area that stays silent is what makes
        # the fall-through to meta.reviewSkill observable.
        if tag in ("backend", "mobile"):
            entry["reviewSkill"] = SKILL_POOL[(i + 1) % len(SKILL_POOL)]
        out[tag] = entry
    return out


# --- the lease, on request and never in the published fixture --------------------
# `phase.claim` is the one region of the schema `SCHEMA_EXEMPTIONS` below holds back
# on POLICY rather than on capability, and telling those two apart is the whole
# point of this section.
#
# A claim is a LIVE LEASE — which session, on which branch, is running this phase
# right now — released when the phase finishes. The DEFAULT output of
# this generator is what `docs/demo-large.html` and the `docs/screenshots/panel-*`
# set are built from, and both are COMMITTED. A lease in that output publishes a
# demo permanently held by a session that does not exist, `/audit:doctor` reports it
# as a stale claim on the page that exists to show a healthy run.
#
# Every word of that is about what this generator PUBLISHES; none of it is about
# what it can produce. So the lease is available on request and by nothing else:
# `generate(with_claim=True)` stamps one, and there is deliberately NO CLI FLAG that
# reaches it. Every command that produces a committed artifact — the scale-demo step
# in `.github/workflows/ci.yml`, `tools/capture-screenshots.mjs` — goes through
# `main()`, so the absence of the flag is what keeps `docs/` lease-free
# structurally, rather than by anyone remembering. A flag would put the published
# mistake one word away on the command line and buy nothing: nobody wants a claimed
# demo, and the one caller that needs a lease is a suite that deletes its fixture in
# a `finally`.
#
# WHY THE OPT-IN EXISTS AT ALL. Without it `_manifest_phases._check_claim` had no
# fixture that reached it: its first statement is `if "claim" not in phase: return`,
# so the validator's walk over this fixture entered and returned on every phase at
# every size. That is a traversal, not coverage — and it left the exemption above
# unfalsifiable, because nothing could show the generator was holding the lease back
# rather than unable to produce one.
#
# EVERY VALUE IS A FIXED LITERAL OR DERIVED FROM THE FIXTURE. Nothing here reads the
# machine, the environment or the clock, and that is a structural property rather
# than a matter of care: `tests/test_gen_demo_manifest.py` parses this file and
# fails on an identifier that could reach any of them.
#
# NO `host`, though the schema allows one: the lease has the shape `audit-task
# start` writes, and that verb writes none because the shard a claim lives in is
# committed and a machine name there would be published.
CLAIM_SESSION_PREFIX = "demo-session"


def _claim_for(phase):
    """The lease a phase is entitled to, or None when it is entitled to none.

    Only an `in_progress` phase holds one. `_manifest_phases._check_claim` warns
    about a claim left on a done, blocked or cancelled phase, so stamping one there
    would make the fixture demonstrate the warning instead of the feature.

    `at` is the moment the session picked the phase up, taken from the phase's own
    earliest task start: the fixture already knows when work on the phase began, and
    a second timestamp invented beside it would be a figure with no basis. A phase
    with no started task, or no branch to name, has no such moment — it gets no
    lease rather than a filled-in one.
    """
    if phase.get("status") != "in_progress":
        return None
    starts = sorted(t.get("startedAt") for t in phase.get("tasks") or []
                    if t.get("startedAt"))
    if not starts or not phase.get("branch"):
        return None
    return {
        "sessionId": "%s-%s" % (CLAIM_SESSION_PREFIX, str(phase.get("id")).lower()),
        "branch": phase["branch"],
        "at": starts[0],
    }


def _stamp_claims(phases):
    """Attach a lease to every phase entitled to one; returns the ids stamped.

    Raises rather than returning an empty list. A `with_claim=True` that stamped
    nothing would hand back a claim-free manifest under a name saying otherwise,
    and a case asserting "the validator walks the lease clean" over that document
    would be asserting nothing — the exact silent pass this fixture exists to end.
    """
    stamped = []
    for phase in phases:
        claim = _claim_for(phase)
        if claim is None:
            continue
        phase["claim"] = claim
        stamped.append(phase.get("id"))
    if not stamped:
        raise ValueError(
            "with_claim=True stamped no lease: no phase was in_progress with a "
            "branch and a started task, so there was no basis for one - and a "
            "claim-free manifest returned under this flag would read as coverage "
            "of a path nothing entered")
    return stamped


def generate(n_phases=50, n_tasks=20, seed=11, repo="demo", with_claim=False):
    """Build an ASSEMBLED manifest dict (the sharded split happens on write).

    `with_claim` stamps the parallel-run lease on the one `in_progress` phase. It
    is OFF for every published artifact and no CLI flag turns it on — the section
    comment above `_claim_for` says why, and `SCHEMA_EXEMPTIONS` records what the
    default fixture therefore does not carry. It draws nothing from `rng` and runs
    after the loop, so the default bytes are the same bytes either way.
    """
    rng = random.Random(seed)
    statuses = _phase_plan(n_phases)
    ungated = _ungated_phase(statuses)
    # THE ONE MERGED PHASE THAT NEVER RECORDS `mergedHead` - the earliest `done`
    # phase, on purpose: it is the same phase a mid-flight adopter's earliest
    # work already sits behind (see `_pre_recorder_phase`), so a phase this old
    # having no ancestry pointer either is one fact, not two. `full_status`
    # answers UNKNOWN for it. Every OTHER merged phase gets a REAL commit of the
    # fixture's own git history (`demo_history`), and one full-scope run whose
    # head contains exactly the first of those merges - so that phase reads
    # WHOLE and every later one PROVISIONAL, all three answered by git rather
    # than asserted here.
    first_done_pi = next(
        (i + 1 for i, s in enumerate(statuses) if s == "done"), None)
    # Built ONCE and read twice - by `_task_gate`, which narrows a task's gate
    # against these roots, and by `meta.areas` below. Two calls would be two
    # registries that could disagree about the boundary a gate was derived from,
    # and the derivation is only honest while the roots it read are the roots the
    # plan publishes. Nothing here draws on `rng`, so hoisting it moves no byte.
    areas = _demo_areas()
    area_roots = sorted(entry["root"] for entry in areas.values())
    phases, file_index, cursor = [], {}, BASE

    for pi, pstatus in enumerate(statuses, start=1):
        pid = "P%d" % pi
        area = AREAS[(pi - 1) % len(AREAS)]
        p_start = cursor
        cursor += datetime.timedelta(days=3)

        tasks = []
        for ti, tstatus in enumerate(_task_statuses(pstatus, n_tasks, rng), start=1):
            tid = "%s.%d" % (pid, ti)
            risk = RISKS[rng.randrange(len(RISKS))]
            started = p_start + datetime.timedelta(hours=4 * (ti - 1))
            rel = "src/%s/mod%02d_%02d.ts" % (area, pi, ti)
            # The one task nothing grades. It authors no test and declares no
            # gate, and it sits in the phase that declares none either - both
            # halves are needed, because `run-test-gate.gate_of` falls back to the
            # phase's gate and a task alone cannot be ungated.
            ungraded = pi == ungated and ti == n_tasks
            mode = ("gate-only" if ungraded
                    else TEST_MODES[(pi + ti) % len(TEST_MODES)])
            task = {
                "id": tid,
                "title": "%s %s" % (TITLE_VERBS[(pi + ti) % len(TITLE_VERBS)],
                                    TITLE_NOUNS[(pi * 3 + ti) % len(TITLE_NOUNS)]),
                "status": tstatus,
                "model": RISK_MODEL[risk],
                "risk": risk,
                "files": [rel],
                "tests": {
                    "mode": mode,
                    # `add` and `expectRedFirst` are the two halves of the TDD
                    # contract and they only mean anything together: the same
                    # sentence in `add` describes a test that must FAIL first
                    # under 'tdd' and a guard written AFTER the fix under
                    # 'regression'. `gate-only` adds no test, so its `add` is
                    # empty on purpose - the fixture carries that case too,
                    # because an always-populated list never shows it.
                    "add": _tests_add(mode, rel),
                    "expectRedFirst": _expects_red_first(
                        mode, _tests_add(mode, rel)),
                    "gate": ([] if ungraded
                             else _task_gate(tstatus, [rel], area_roots)),
                    # WHICH ARM PRODUCED THAT LIST, in `/audit:task`'s own
                    # vocabulary. Every file this generator invents sits under a
                    # registered area root, so the derivation above narrows by
                    # the task's own `files` every time; the one ungraded task
                    # declares no gate at all, which is the empty gate chosen
                    # rather than defaulted to. Both words are what the
                    # validator reads when it asks whether a wide gate is a
                    # default or an answer -- and a fixture that carried neither
                    # would be a fixture the rendered surfaces never show it on.
                    "gateBasis": "cleared" if ungraded else "files",
                },
                "attempts": 0,
                "maxAttempts": 3,
            }
            # Prose and reference links on a SLICE of tasks, never all of them:
            # the report has to render a task with a description and a task
            # without one, and a fixture where every optional field is always
            # present shows only half of what the surfaces do.
            if (pi + ti) % 2 == 0:
                task["description"] = (
                    "%s so the behaviour is pinned by a test rather than by "
                    "convention." % task["title"])
            if (pi + ti) % 7 == 0:
                task["docs"] = ["docs/architecture/%s.md" % area]
            # Only some tasks carry skills, so the panel's "needs skills" filter has
            # both sides to show. Exactly ONE task (P1.1) is explicitly opted
            # out (v0.37 B1): `skills: null` is the answer "none applies" that
            # also stops the area default, and the demo shows all three states.
            if pi == 1 and ti == 1:
                task["skills"] = None
            elif (pi + ti) % 3 == 0:
                task["skills"] = [SKILL_POOL[(pi + ti) % len(SKILL_POOL)]]
            # A within-phase dependency chain, so the readiness rule has real work.
            if ti > 1 and (pi + ti) % 5 == 0:
                task["dependsOn"] = ["%s.%d" % (pid, ti - 1)]
            # ...and the other kind of wait, which is not the same rule wearing a
            # second name: `dependsOn` orders tasks inside a phase, `blockedBy` is
            # the HARD GATE that can name a PHASE. A task waiting on the previous
            # phase is the documented use, and the readiness list has to show both
            # or a reader cannot tell them apart.
            if pi > 1 and tstatus == "pending" and (pi + ti) % 9 == 0:
                task["blockedBy"] = ["P%d" % (pi - 1)]

            if tstatus in ("done", "in_progress", "blocked"):
                task["startedAt"] = _iso(started)
                task["attempts"] = 1 if tstatus != "blocked" else 3
            if tstatus == "done":
                task["completedAt"] = _iso(started + datetime.timedelta(hours=3))
                task["commit"] = _sha(rng)
                task["verifiedBy"] = ["tests"]
                task["outcome"] = {
                    "technical": "Reworked %s and covered it with a regression test." % rel,
                    "descriptive": "The behaviour is now checked automatically.",
                }
            if tstatus == "blocked":
                task["outcome"] = {
                    "technical": "Gate red after 3 attempts; needs a human decision.",
                    "descriptive": "Left for review — the fix touches shared code.",
                }
            tasks.append(task)
            file_index.setdefault(rel, []).append(tid)

        phase = {
            "id": pid,
            "title": "%s pass %d" % (area.capitalize(), pi),
            "status": pstatus,
            "area": area,
            "desiredOutcome": (
                "Everything under src/%s that this phase touches is validated and "
                "covered by a test that would fail without the fix." % area),
            "testGate": ["lint", PHASE_GATE_KEY % area],
            "tasks": tasks,
        }
        # Removed rather than never written, so every other phase keeps the key
        # order the fixture has always had - a reordered manifest is a diff
        # nobody asked for on every shard at once.
        if pi == ungated:
            del phase["testGate"]
        # THE TIER THIS PHASE'S ORCHESTRATOR RUNS AT. It was absent, and
        # `gen-demo-usage` maps an absent tier through
        # `TIER_TO_MODEL.get(tier, DEFAULT_MODEL)` - which cannot fail, so all 148
        # orchestrator rows of the 40x5 demo (31% of 482) printed
        # `claude-sonnet-5` as though the manifest had chosen it. A model
        # attribution produced by a fallback is a claim with no basis, on the page
        # this project uses to show what it does.
        tier = _phase_model(tasks)
        if tier:
            phase["model"] = tier
        if pi % 3 == 1:
            phase["description"] = (
                "Free-text context for the %s pass: what a reader needs to know "
                "before opening the tasks." % area)
        if pi % 5 == 2:
            phase["docs"] = ["docs/architecture/%s.md" % area,
                             "docs/runbooks/%s-oncall.md" % area]
        # The middle of the documented resolution chain
        # (phase.reviewSkill ?? areas[tag].reviewSkill ?? meta.reviewSkill) needs
        # all three levels present to be visible at all. An explicit null is the
        # fourth state and not a miss: it is how a phase says "tests sign this
        # one off", and it STOPS the fallback rather than deferring to it.
        if pi % 6 == 3:
            phase["reviewSkill"] = SKILL_POOL[pi % len(SKILL_POOL)]
        elif pi % 6 == 0:
            phase["reviewSkill"] = None
        # Budgets on a slice of phases only — an unbudgeted phase must render as
        # "no budget", never as a phase at zero, and the report needs both cases.
        if pi % 4 == 1:
            spendy = pstatus == "done" and pi % 8 == 1
            phase["budgetUSD"] = 18.0 if spendy else 60.0   # the 18.0 ones run over
        # WHEN THE PHASE STARTED, on the phases that have. It is stamped by
        # whichever writer promoted the phase, so a phase still pending carries
        # none -- which is the same three-state shape the tasks above use, and a
        # fixture that stamped every phase would show only one of them.
        if pstatus in ("done", "in_progress", "blocked"):
            phase["startedAt"] = _iso(p_start)
        if pstatus == "done":
            phase["baseRef"] = _sha(rng)
            phase["branch"] = "audit/%s-%s" % (pid.lower(), area)
            phase["mergedAt"] = _iso(p_start + datetime.timedelta(days=2))
            # THE PARENT BRANCH'S COMMIT RIGHT AFTER THIS PHASE MERGED - on
            # every merged phase but `first_done_pi` (the comment above
            # `first_done_pi` says why that one carries none). Reserved here so
            # the key keeps its place in the shard, and filled after the loop
            # from `demo_history`, which needs every merge to exist first. It
            # draws nothing from `rng`.
            if pi != first_done_pi:
                phase["mergedHead"] = None
            phase["summary"] = (
                "Met the desired outcome: every touched file under src/%s is "
                "validated and the phase gate is green." % area)
            # Sign-off carries the evidence that makes "passed" mean something:
            # who signed (tool), at which tier (model), and — on some phases —
            # the findings that were raised and resolved before it passed. A
            # review that only ever says "no findings" shows the reviewer's
            # empty state and nothing else, so the fixture carries both.
            phase["review"] = {
                "tool": "audit-reviewer",
                "model": RISK_MODEL["high"],
                "status": "passed",
                "outcome": "No actionable findings on the phase diff.",
                "findings": [],
            }
            if pi % 4 == 1:
                phase["review"]["findings"] = _review_findings(area, pi, tasks)
                fixed = [f for f in phase["review"]["findings"] if f.get("fixTask")]
                phase["review"]["outcome"] = (
                    "%d finding(s) raised on the phase diff: %d fixed before "
                    "sign-off, %d triaged as a follow-up."
                    % (len(phase["review"]["findings"]), len(fixed),
                       len(phase["review"]["findings"]) - len(fixed)))
        elif pstatus == "in_progress":
            phase["baseRef"] = _sha(rng)
            phase["branch"] = "audit/%s-%s" % (pid.lower(), area)
        elif pstatus == "blocked":
            phase["blockedBy"] = ["P%d" % max(1, pi - 1)]
        phases.append(phase)

    # Connector v2 (meta.ado): a linked phase and task, so the panel's ADO card
    # renders its 'linked' banner from EVIDENCE (links sync would have written)
    # and the browser check can assert it. Deterministic values on purpose —
    # the demo is regenerated, never stored.
    phases[0]["ado"] = {
        "id": 4700,
        "url": "https://dev.azure.com/demo-org/%s/_workitems/edit/4700" % repo,
        # The sprint a push stamped this item into. Recorded so `/audit:status`
        # can report sprint DRIFT after a rollover — which it cannot do from
        # `meta.ado.iterationPath`, because that is the mode, not the stamp.
        "iterationPath": "%s\\Sprint 12" % repo,
        "lastSyncedAt": "2026-08-06T12:00:00Z",
        # Where the card came from. BOTH values appear across the fixture's three
        # links (this one and the task below were created by a push; the bug's was
        # imported), because a state the fixture does not carry is a state no
        # surface renders and no gate can assert — the reasoning that put a
        # `dropped` proposal in here too.
        "origin": "created"}
    phases[0]["tasks"][0]["ado"] = {
        "id": 4711,
        "url": "https://dev.azure.com/demo-org/%s/_workitems/edit/4711" % repo,
        "lastSyncedAt": "2026-08-06T12:05:00Z",
        "origin": "created"}

    # A PIN, ON THE PHASE THE RUN IS ALREADY ON. A plan that pins any phase is
    # what makes the report draw its Sort select and rank every phase row, and a
    # fixture with no pin left that control out of every committed page and
    # every layout measurement taken of one. Which phase carries it is chosen so
    # the pin demonstrates the control and reorders nothing else: the
    # in-progress phase is already first among the phases with work ready, so
    # the ready list keeps its written order, while sorting the table by
    # execution order still visibly lifts that phase above the finished ones.
    # Nothing here draws on `rng`.
    for phase in phases:
        if phase["status"] == "in_progress":
            phase["priority"] = 1
            break

    # The merges' real commits, now that every merge exists. Nothing here draws
    # on `rng`, so no byte generated above moves because this runs.
    _stamp_history(phases)

    # After the loop and outside it: the lease draws nothing from `rng`, so the
    # default run's bytes cannot move whichever way this flag is set.
    if with_claim:
        _stamp_claims(phases)

    manifest = {
        "meta": {
            "version": 3,
            "repo": repo,
            "title": "%s — %d-phase scale audit" % (repo, n_phases),
            "createdISO": _iso(BASE),
            "developmentBranch": "main",
            "branchPrefix": "audit",
            # Carried because the panel has a card that renders this, and the
            # demo is where that screenshot comes from. The template is the full
            # four-placeholder shape rather than the default, so the picture shows
            # a convention a reader can learn something from - and `initials` is
            # fixed rather than derived, because the derived one would be whoever
            # ran the generator and would put a real person into a committed image.
            "branch": {"template": "{type}/{initials}/{phase}-{slug}",
                       "defaultType": "feature",
                       "types": ["feature", "bugfix", "hotfix", "release",
                                 "docs", "refactor", "test", "chore"],
                       "initials": "ab", "slugMaxLength": 30},
            # Carried rather than exempted, and NOT at its defaults on purpose. The
            # panel grows a card that renders this policy and the demo is where that
            # screenshot comes from, so an all-default block would paint a card that
            # teaches nothing. `auto: false` is the human-in-the-loop shape a team
            # landing work through pull requests actually writes, which is the one
            # worth a reader seeing.
            "merge": {"auto": False, "removeWorktree": True,
                      "deleteBranch": True},
            "gitRoot": ".",
            "reportBasename": "demo-large",
            "reportSummary": (
                "A synthetic manifest at %d phases x %d tasks, generated to show that "
                "the report and the control panel stay legible at scale. Every phase "
                "and task status is represented, along with budgets, area tags, a "
                "gated phase and a full bug lifecycle."
                % (n_phases, n_tasks)),
            "buildCommands": _build_commands(),
            # THE THIRD PLACE: the buildCommands keys a full suite would run at,
            # beyond a task's own gate and a phase's sign-off gate. Declared so
            # `full_status` has a question to answer for every merged phase
            # above (`meta.fullGate`'s own SCHEMA_EXEMPTIONS row, once here,
            # named the surface that would retire it - this is that surface).
            # The counted entry is IN it on purpose: a full run whose every step
            # printed nothing countable "counted nothing", which
            # `_evidence_io._full_disqualification` refuses to call whole, and
            # the fixture's whole-making run has to be one the rules accept.
            "fullGate": ["build", "lint", COUNTED_KEY],
            # The build/runtime half of the configuration, which the orchestrator
            # prose reads and the committed acme example already declares. The
            # demo declared none of it, so the scale page showed a project with
            # no commit convention, no node hint and no smoke gate — three
            # answers a real audit always has, even when the answer is null.
            "commit": {"type": "fix", "coauthor": None},
            "node": "20.x",
            "nodePreamble": None,
            "runtimeBoot": {"appRootPath": "src",
                            "launch": "yarn dev --port 4173",
                            "verify": "GET http://localhost:4173/health is 200"},
            # The BOTTOM of the review-skill chain: the default reviewer when
            # neither the phase nor its area names one. Spelled from SKILL_POOL
            # so panel discovery resolves it — a name nothing on disk answers to
            # draws "discovery knows no such skill" across the screenshots.
            "reviewSkill": SKILL_POOL[4],
            # Declared, like the acme example declares it. Without it the demo
            # rendered real dollar figures and, since the renderer refuses to
            # invent a rate date, correctly labelled them "rates undated" — an
            # honest report of a badly-formed manifest, on the page that exists
            # to show what a well-formed one looks like. The fixture was the
            # defect there, not the renderer.
            "usage": {"ledgerDir": ".claude/usage", "showCost": True,
                      "pricingAsOf": CONFIG_PRICING_AS_OF},
            "areas": areas,
            # Connector v2: configured so the ADO card has a form to show; the
            # links above make its banner read 'linked' rather than 'unverified'.
            "ado": {"organization": "demo-org", "project": repo,
                    "areaPath": None, "iterationPath": None,
                    "types": {"bug": "Bug", "task": "Task"},
                    "identityMap": {"dev@demo.example":
                                    "dev@demo-corp.example.com"}},
        },
        "phases": phases,
        "fileIndex": file_index,
        "bugs": _bugs(phases),
        # Work this audit decided NOT to do, which is a result and not an
        # omission: /audit:status prints it and the acme example carries it.
        "deferred": {
            "note": "Out of scope for this cycle — tracked for the next audit.",
            "target": "the Q3 platform audit",
            "items": [
                "Move the storefront catalog page to server components",
                {"title": "Replace the bespoke retry wrapper with the platform one",
                 "reason": "Blocked on the platform release that ships it.",
                 "target": "the Q3 platform audit"},
            ],
        },
        "proposals": _proposals(n_phases),
    }
    # The record and pointer each subject keeps at its newest recorded run. LAST,
    # and outside the loop for `_stamp_claims`'s reason: it draws nothing from
    # `rng`, so no byte generated above can move because this exists. It writes
    # nothing either - the rows are a VALUE here, the record a run leaves is the
    # only copy of it, and this fixture writes no ledger row for any run, which
    # is what keeps this function as pure as its docstring says.
    pointer_rows = evidence_rows(manifest, EVIDENCE_POINTER_ROOT)
    _stamp_pointers(manifest, pointer_rows)
    # ...and the plan's one full run, its record and the newest measured run
    # beside it, as `run-test-gate.py --full --record` writes them.
    _stamp_full_run(manifest, pointer_rows)
    # ...and WHEN this plan could first have recorded a run at all, off the runs
    # the plan holds. Derived from them exactly as the recorder derives it on the
    # first `--record`: the fixture must be a plan the plugin could have
    # produced, and a boundary typed here would be a second answer to what
    # `meta.evidenceSince` is.
    _stamp_since(manifest, published_rows(manifest, EVIDENCE_POINTER_ROOT))
    # ...and where each finished task's wall time went, off the same rows: a gate
    # stage is the length of the run the task's pointer names, never a figure
    # typed here. Last, for the same reason as the two above: nothing in it draws
    # on `rng`, so no byte generated before it moves.
    _stamp_timing(manifest, pointer_rows)
    return manifest


# --- schema coverage -------------------------------------------------------------
# The fixture is what the project SHOWS. A schema field it never carries is a
# feature nobody sees working, and the gap is invisible because nothing compares
# the two documents: the demo sat ~54 fields behind the schema for four releases
# and no check could say so.
#
# THE FIELD SET IS DERIVED FROM THE SCHEMA FILE, never typed here. A hand-typed
# list goes stale exactly the way the fixture did - `_manifest_vocab.KNOWN_*` is
# the second copy that already exists - so a field added to the schema tomorrow
# shows up here as an unexplained gap rather than passing forever.
#
# Every gap is then one of two things and never a third: covered by the fixture,
# or named below with the reason it is not. A lint that skips quietly is the thing
# this repo keeps rediscovering, so `schema_coverage()` also reports STALE
# exemptions - an excuse for a field the schema dropped, or for one the fixture now
# carries, is a reason nobody is paying and it has to go.
ROOT_OWNER = "<root>"
SCHEMA_REL = ("schema", "audit-plan.schema.json")

# Fields whose VALUE the coverage walk records but does not enter. `payload` is a
# whole phase parked losslessly inside a proposal — same `$ref`s, same task and
# `tests` shapes — so walking into it lets a phase NOBODY RUNS answer for the live
# plan. Measured: deleting `tests.add` from every live task left the lint green,
# because the parked payload still carried one. A fixture exists to show the
# surfaces working, and no surface renders a staged payload.
OPAQUE_FIELDS = frozenset(["proposal.payload"])

SCHEMA_EXEMPTIONS = {
    # A fix task's owed blocks are written by the drive when a phase gate's
    # red in staged blocks is traced to its culprit. REVISIT when the fixture
    # holds a fix task filed from a traced red.
    "tests.failingBlocks":
        "names the staged blocks a fix task owes of the red run it was opened "
        "from; the fixture's fix tasks were opened from no traced red.",
    # The timing record's trace id and a stage's span end and wait reason are
    # written by the drive (`first_start` with the task's id, the step clock at
    # a close). REVISIT when the fixture's tasks are given drive steps or waits,
    # or a rendered surface prints a trace id.
    "timing.traceId":
        "names the W3C trace a task's sessions export spans into; no rendered "
        "surface prints it, and the fixture's tasks ran no session that exported one.",
    "timingStage.endedAt":
        "is the end of a stage whose span holds steps timed inside it - a drive "
        "call's envelope; the fixture's stages are each one stretch of their own.",
    "timingStage.reason":
        "is what a queued or decision stage waited on; the fixture's tasks record "
        "no such wait, so the report's time-by-step section shows none.",
    # A finding's disposition fields are written by `done` (fixed) and by
    # `signoff --accept-open` / `--carried`; the demo plan's findings are all
    # resolved through `resolve-finding`, which predates them. REVISIT when a
    # rendered surface (the report's findings list or the panel) shows a
    # disposition, so the fixture has something to demonstrate.
    "finding.status":
        "is the disposition the sign-off records (fixed, accepted-open, carried); "
        "no rendered surface shows it yet, so stamping it into the fixture would "
        "publish a field with nothing to read it.",
    "finding.acceptedReason":
        "is the human's recorded reason beside an accepted-open finding; the demo "
        "plan accepts none open, and no surface renders the reason yet.",
    "finding.carriedTo":
        "names the bug or task a carried finding moved to; the demo plan carries "
        "none, and no surface renders where a finding was carried yet.",
    "finding.heldBy":
        "names the task a re-open handed an open finding back to; the demo plan's "
        "findings are all resolved, so none is open to hand back, and no surface "
        "renders the holder yet.",
    # `phase.testEvidence`, `task.testEvidence` and the three fields of the block
    # were all exempt here, on one reason: nothing wrote a run, so a hand-stamped
    # pointer would have named an id that resolved to nothing. Each row named its
    # own revisit trigger - "the day the test gate records" - and the recorder
    # exists now, so the rows are gone and the fixture carries the block for real.
    # See the `recorded runs` section: the pointers and the records they name
    # are generated together, from the plan's own statuses.
    #
    # `meta.evidenceSince` was the seventh, and its trigger has fired the same
    # way. It read "REVISIT with the surface that tells `Before recording` apart
    # from `No evidence`", because a key that changed a GATE verdict and nothing
    # a reader could see would have been a field published without its state.
    # That surface exists, so the fixture is a mid-flight adopter now: its first
    # finished phase records nothing (`_pre_recorder_phase`), the key is derived
    # off the remaining rows by the recorder's own `since_from_rows`, and the
    # subjects behind it render the sentence the exemption was waiting for.
    "meta.trailSince":
        "marks from when a plan's trail is meant to be complete. No rendered "
        "surface reads it yet, so a stamped value would publish a boundary that "
        "divides nothing. REVISIT when a surface counts the history before it "
        "apart.",
    "meta.reportGitAuthors":
        "switches the report's 'worked by' cell off git, for a plan whose "
        "recorded commits belong to another repository's history. This fixture "
        "generates its own repository, so its commits ARE the plan's and the "
        "demo shows the git-authored cell on purpose; the worked example under "
        "examples/ is the plan that sets it. REVISIT if this fixture stops "
        "generating its own history.",
    "<root>.$schema":
        "names a URL so an EDITOR can validate a document while a human types it. "
        "This fixture is generated into a temp directory, rendered, and thrown "
        "away - nothing ever opens it. Stamping it means either a fourth "
        "hand-typed copy of the schema URL (there is no shared constant) or file "
        "I/O inside a generate() documented as pure; CI validates the generated "
        "manifest against the schema BY PATH instead.",
    # `meta.phaseGate` and `meta.gateBudgetMs` shape what `/audit:phase add`
    # derives a NEW phase's gate from and what its cost is graded against - no
    # rendered surface shows either one yet, not the report, not the panel, not
    # /audit:status. The fixture is generated already-finished phases with
    # gates that already ran, so a demo carrying either field would be a lever
    # nothing downstream reads. REVISIT when a rendered surface reads one.
    "meta.phaseGate":
        "the one phase-gate default (`always`/`exclude`), read by "
        "`_manifest_phases.phase_gate_default` when a NEW phase is added, plus "
        "`mode`/`derived`/`smoke` - what a derived sign-off gate would run and "
        "whether it replaces the wide one. No rendered surface shows any of "
        "it yet - the demo's phases are already generated with a testGate, so "
        "this field would be a lever nothing downstream reads. REVISIT when "
        "derive-phase-gate.py has a rendered surface.",
    "meta.gateBudgetMs":
        "advisory cost budget for a phase's gate, in milliseconds. No "
        "rendered surface shows it yet, same reason as meta.phaseGate above.",
    "meta.coupling":
        "what a derived phase gate LEARNED beside its declared arms - no "
        "derivation has run yet to learn anything from this fixture, and no "
        "rendered surface reads the field either. REVISIT when "
        "derive-phase-gate.py has a rendered surface.",
    # `meta.coupling[].lastCaught` has no row of its own and needs none: the
    # coverage walk does not enter `meta.coupling`'s items, so the row above
    # already answers for every field an entry can carry.
    "meta.muted":
        "the suites QUARANTINED from blocking a run, each naming the bug that "
        "tracks it. No rendered surface reads the key - not the report, not the "
        "panel, not /audit:status - so a mute carried here would be a key "
        "nothing downstream shows, the same reason meta.phaseGate above is "
        "exempt. REVISIT when a rendered surface shows a muted suite.",
    "meta.defaultSkills":
        "the plan-wide default skill list `_areas.resolve_skills` reads before "
        "the areas' and a task's own, so a session starts with those skills "
        "loaded. It changes no figure the report or the panel renders - they "
        "show a task's own skills and an area's, never the resolved list - so "
        "a value carried here would be a lever nothing the demo shows reads, "
        "and stamping it would move the committed rendered artifacts. REVISIT "
        "when a rendered surface shows the resolved skill list.",
    # A planned test's former 'must fail if' line is retired: the schema still
    # accepts it so no plan that validated stops validating, and nothing reads
    # it any more - not the drive, not a rendered surface. Removing the key is
    # a 4.0.0 item beside meta.muted.
    "tests.falsifiers":
        "a planned test's former falsifier, keyed by its tests.add entry - "
        "retired and read by nothing; the schema keeps accepting it so a plan "
        "that carries one still validates, and no rendered surface shows it.",
    "falsifier.file":
        "the file a retired falsifier's mutation named - unread for "
        "tests.falsifiers' own reason above, the object it sits in.",
    "falsifier.find":
        "the text a retired falsifier's mutation replaced - unread for "
        "tests.falsifiers' own reason above.",
    "falsifier.replace":
        "what a retired falsifier's `find` became in the mutant - unread for "
        "tests.falsifiers' own reason above.",
    "falsifier.command":
        "the argument vector a retired falsifier ran on the copy - unread for "
        "tests.falsifiers' own reason above.",
    "falsifier.timeout":
        "the seconds a retired falsifier run might take - unread for "
        "tests.falsifiers' own reason above.",
    "phase.testGateBasis":
        "which derivation produced `testGateDerived` beside it - unreachable "
        "for the same reason: the fixture's phases carry a plain `testGate` "
        "with no derivation ever having run against it, and no rendered "
        "surface reads the field. REVISIT when derive-phase-gate.py has a "
        "rendered surface.",
    "phase.testGateDerived":
        "what `derive-phase-gate.py` computed for a phase's sign-off gate, "
        "beside the wide `testGate` array - unreachable and unread for "
        "`testGateBasis`'s own reason above, the pair this follows exactly.",
    "phase.mergedHeadAt":
        "when close-phase.py recorded a `mergedHead` AFTER the fact, with the "
        "branch already gone - the one case where the head is the parent's head "
        "at that moment rather than the merge's own commit. Every head this "
        "fixture stamps IS its merge's own commit (`demo_history` builds each "
        "one at its phase's `mergedAt`), so carrying the key would publish a "
        "second reading of a head that has only the first.",
    "phase.ci":
        "the phase's newest CI run, written by `full-gate.py --ci-run` from a "
        "GitHub run; the demo dispatches no CI, and no rendered surface - "
        "status, the report, the panel, the doctor, the lookup - reads the "
        "key, so a value would be a run nothing ran and nothing shows.",
    "ci.runId": "a field of phase.ci, exempt for its reason.",
    "ci.sha": "a field of phase.ci, exempt for its reason.",
    "ci.conclusion": "a field of phase.ci, exempt for its reason.",
    "ci.at": "a field of phase.ci, exempt for its reason.",
    "ci.basis": "a field of phase.ci, exempt for its reason.",
    "ci.supersedes": "a field of phase.ci, exempt for its reason.",
    "ci.failing": "a field of phase.ci, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ci.failingWhy": "a field of phase.ci, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ci.history": "a field of phase.ci, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ci.red": "a field of phase.ci, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.at": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.closedAt": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.closedBy": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.closedSha": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.conclusion": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.failing": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.failingWhy": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.openedBy": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.runId": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRed.sha": "a field of phase.ci.red, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.at": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.basis": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.conclusion": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.failing": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.failingWhy": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.runId": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "ciRun.sha": "a field of an entry of phase.ci.history, exempt for the reason phase.ci gives: the demo dispatches no CI, so there is no run or red record to carry.",
    "phase.fullGateRuns":
        "the full runs a phase holds, written when a full run is recorded "
        "through `run-test-gate.py` and offered to every phase it can certify; "
        "the demo's one full run is the plan's own record (`meta.lastFullRun`), "
        "which every surface reads through `read_rows` beside what the plan "
        "holds, so the phases already read from it and a held copy would be the "
        "same run twice.",
    "phase.drive":
        "the record a drive leaves on a phase while it runs - the decision it "
        "parked (`stop`) and the operator's word that ended it (`answer`). The "
        "demo's phases are all finished and none parked a decision, and no "
        "rendered surface - status, the report, the panel - reads the key yet, "
        "so a record carried here would be a stop nothing ever raised.",
    "phase.stageTiming":
        "the timings a drive records for a phase's own steps - the deferred "
        "suites' run, the invariant check, the lint probe - each written by the "
        "step as it runs. The demo's phases were never driven, and no rendered "
        "surface reads the key yet, so a record carried here would be timings "
        "nobody measured.",
    "phaseStage.kind":
        "a field of one `phase.stageTiming` entry, which the demo does not "
        "carry for the reason `phase.stageTiming` states.",
    "phaseStage.startedAt":
        "a field of one `phase.stageTiming` entry, which the demo does not "
        "carry for the reason `phase.stageTiming` states.",
    "phaseStage.endedAt":
        "a field of one `phase.stageTiming` entry, which the demo does not "
        "carry for the reason `phase.stageTiming` states.",
    "phaseStage.seconds":
        "a field of one `phase.stageTiming` entry, which the demo does not "
        "carry for the reason `phase.stageTiming` states.",
    "phaseStage.head":
        "a field of one `phase.stageTiming` entry, which the demo does not "
        "carry for the reason `phase.stageTiming` states.",
    "phaseStage.basis":
        "a field of one `phase.stageTiming` entry, which the demo does not "
        "carry for the reason `phase.stageTiming` states.",
    "task.sessions":
        "the sessions a task's current start ran, which the step driver writes "
        "as it reads each outcome back and reads again to resume one. The "
        "demo's tasks are never run by a driver - none dispatched a session - "
        "and no rendered surface reads the key; timing reads its lengths, and "
        "the demo's stages already carry a writer's time, so a record carried "
        "here would be a session nothing ran.",
    "task.sessionWidens":
        "the paths a writer's session widened a task by at its edits, which "
        "only `audit-task.py scope --in-session` writes, under the plan's "
        "lock, beside the path it adds to `files`. The demo's tasks were never "
        "run in a writer session, so nothing widened them, and no rendered "
        "surface reads the key.",
    "task.writerClaim":
        "the writer's claim record of a task's current start - its return and "
        "the digest of the declared work its gate graded - which the schema "
        "marks readOnly because only `file-return --role executor` writes it, "
        "through the plan's locked write. The demo's tasks were never run, so "
        "no writer filed a return, and a record carried here would be a claim "
        "nobody made over a digest no gate computed; no rendered surface reads "
        "the key - `done` and the commit do, and the demo runs neither.",
    "task.startSnapshot":
        "the marker of a task's current start, which only `/audit:task start` "
        "writes - naming a record of the tree's dirty paths kept in git's own "
        "directory of the clone that started it - and `done` and `cancel` "
        "remove. The demo's tasks were never started against a tree, so a "
        "marker carried here would name a record no clone holds; no rendered "
        "surface reads the key - the commit and the close do, and the demo "
        "runs neither.",
    "task.reviewerRecord":
        "the reviewer's answer for a task's current start - its findings, "
        "intent answer and the writer's record round it reviewed - which the "
        "schema marks readOnly because only `finding --role reviewer` writes "
        "it, through the plan's locked write. The demo's tasks were never "
        "run, so no reviewer answered, and a record carried here would be a "
        "review nobody made; the report reads intent off `intentCheck`, which "
        "the demo already carries.",
    "phase.reviewerRecords":
        "the phase reviews recorded for a phase, one per head its brief was "
        "computed at, which the schema marks readOnly because only `finding "
        "--role reviewer --head` writes them, through the plan's locked "
        "write. The demo's phases were never reviewed by a drive, so no head "
        "was briefed, and a record carried here would be a review of a commit "
        "no brief named; the report reads findings off `review.findings`, "
        "which the demo already carries.",
    "drive.stop":
        "the decision a drive parked on a phase - a field of phase.drive, "
        "exempt for its reason.",
    "drive.answer":
        "the word that answered a parked decision - a field of phase.drive, "
        "exempt for its reason.",
    "drive.autoAnswered":
        "how many times the drive answered a decision itself under "
        "executor.autonomy - a field of phase.drive, exempt for its reason.",
    # `meta.fullGate` and `phase.mergedHead` WERE EXEMPT HERE, both on the same
    # reason: no rendered surface read either field yet. The report now does
    # (`_report_html._verified_line`), so both rows are gone and `generate()`
    # carries the fields for real - see the comment above `first_done_pi` for
    # which merge reads WHOLE, which PROVISIONAL and which UNKNOWN, and
    # `demo_history` for the git repository that lets the first of those be
    # answered at all.
    #
    # `meta.branch` WAS EXEMPT HERE and is carried now. Its row read "REVISIT
    # when the panel grows a meta.branch card: the demo is where its screenshot
    # comes from" -- and the panel grew one, and nothing said so. The trigger had
    # been true for releases while the exemption sat unchanged, so every capture of
    # that card was of an empty convention.
    #
    # THE GENERAL DEFECT IS NOT CLOSED BY CARRYING THE KEY. An exemption's REVISIT
    # condition is checked by nobody: the suite asserts every schema field is
    # carried or exempted, and never asks whether a row's own stated trigger has
    # come true. That is the same shape this project has recorded under other
    # names, and it is recorded here rather than papered over by this deletion.
    # `task.redFirst` AND ITS THREE FIELDS. The block records what happened to a
    # task's red-first proof - `proved`, `could-not-prove` with the refusal
    # verbatim, or `not-attempted`. No exemption here carries a REVISIT trigger,
    # deliberately: `phase.priority`'s row was re-armed once and then dropped
    # because the reason never depended on the trigger - and later the field
    # itself went into the fixture, so the report's Sort select is drawn on a
    # committed page.
    "task.redFirst":
        "what happened to the task's RED-FIRST PROOF, which no rendered surface "
        "reads: not the report, not the panel, not /audit:status. The fixture is "
        "what those surfaces are built from, so a block here would be a key "
        "nobody ever sees. The second half is about what carrying it would SAY: "
        "the only value a healthy demo plan could hold is `proved` on every tdd "
        "task, which a demo plan already implies, and the word worth showing is "
        "`could-not-prove` - publishing a fixture whose proofs were refused would "
        "advertise a refused proof as the normal state of a finished plan.",
    "redFirst.status":
        "one of the three words, and unreachable for the reason the block itself "
        "is: a status inside an object the fixture does not carry has nowhere to "
        "sit. Coverage for the vocabulary is the schema enum plus "
        "_refs.red_first_drift(), which reads the documents that name it.",
    "redFirst.basis":
        "the observation under the status - the red that was watched, or the "
        "refusal verbatim. Same reason as the block above; and a fabricated "
        "refusal in a published fixture would be a quoted sentence nobody said, "
        "which is the one thing a field carrying VERBATIM text may not show.",
    "redFirst.at":
        "when the proof was attempted. Same reason as the block above, with one "
        "of its own: every other timestamp this generator stamps is derived from "
        "the plan's own dates, and an attempt has no date in a fixture where no "
        "attempt happened.",
    # `task.intentCheck` AND ITS FIELDS, on `task.redFirst`'s own argument: no
    # rendered surface reads it (not the report, not the panel), and the fixture
    # is what those surfaces are built from, so a block here would be a key
    # nobody ever sees. `/audit:status` and sign-off read only its ABSENCE, and
    # only on a phase whose sign-off is due - which this fixture has none of, so
    # a block here would not reach them either. REVISIT when a rendered surface
    # reads it - the report is the obvious first one, since `outcome` already
    # renders beside it.
    "task.intentCheck":
        "whether the closed diff does what the task's description asked, per the "
        "reviewer's own per-task call. No rendered surface reads it yet, the same "
        "reason `task.redFirst` is exempt above; this fixture is what those "
        "surfaces are built from.",
    "intentCheck.basis":
        "why an intent question was deliberately not put, beside `not-asked`. "
        "Unreachable for the reason the block itself is, and a fabricated reason "
        "in a published fixture would be a quoted sentence nobody said.",
    "intentCheck.answer":
        "one of the four words, and unreachable for the reason the block itself "
        "is: an answer inside an object the fixture does not carry has nowhere to "
        "sit. Coverage for the vocabulary is the schema enum.",
    "intentCheck.commit":
        "the SHA the answer was recorded beside. Same reason as the block above; "
        "and a fabricated SHA in a published fixture is a commit git was never "
        "asked about, which `/audit:doctor` already treats as a finding when a "
        "real manifest carries one.",
    "intentCheck.at":
        "when the answer was recorded. Same reason as the block above, with "
        "`redFirst.at`'s own addition: every other timestamp here is derived "
        "from the plan's own dates, and a close that never happened has no date "
        "to derive one from.",
    "intentCheck.return":
        "the filed reviewer return an answer was read from. Same reason as the "
        "block above, and a path to a return no reviewer filed would name a "
        "file the fixture does not hold.",
    "intentCheck.redFirst":
        "the phase review's red-first grade for a task, written by sign-off. "
        "Same reason as the block above.",
    "intentCheck.redFirstBasis":
        "the evidence behind that grade, verbatim from the review. Same reason "
        "as the block above, and a fabricated basis would be a quoted sentence "
        "nobody said.",
    "intentCheck.inheritedTests":
        "the phase review's inherited-test answer for a task. Same reason as "
        "the block above.",
    "intentCheck.inheritedTestsBasis":
        "the gate commands that answer read. Same reason as "
        "`intentCheck.redFirstBasis`.",
    # `task.outputs` AND THE WHOLE `decisions[]` BLOCK, on `task.redFirst`'s
    # argument rather than a trigger of their own: no rendered surface reads
    # either, and the fixture is what those surfaces are built from.
    "task.outputs":
        "the patterns for what a task PRODUCES, which exist so the plan gate can "
        "sanction a write the task's `files` could not enumerate. Nothing renders "
        "them - not the report, not the panel, not /audit:status - and no gate "
        "runs against a generated fixture, so an entry here would be a key nobody "
        "ever sees doing a job nothing in the demo performs. Coverage is "
        "tests/test__task_outputs.py (the rule and the matcher), "
        "tests/test__manifest_phases.py (the finding) and tests/test__config.py "
        "plus tests/test_require_plan.py (the gate that honours one).",
    "<root>.decisions":
        "the record of what was DECIDED about a plan, so an approval is held "
        "where the work is planned instead of in a conversation. A decision is "
        "reached through the BLOCKER machinery - a task or a phase names it in "
        "`blockedBy` and the same resolver settles it - and no surface renders "
        "the block itself. So a fixture carrying one has two ways to go and both "
        "are worse than absence: a decision nothing references is a block nobody "
        "reads, and a task blocked by `DEC-1` renders `blocked by DEC-1` in a "
        "report that has no decisions section for a reader to resolve it "
        "against. Coverage is tests/test__manifest_crossrefs.py (the shape, the "
        "vocabulary and the two fields a settled decision owes) and "
        "tests/test__manifest_io.py (the resolver that clears one).",
    "decision.id":
        "a field of decisions[], which this fixture does not take.",
    "decision.title":
        "a field of decisions[], which this fixture does not take: the question, "
        "and an invented one is a decision nobody made.",
    "decision.status":
        "a field of decisions[], which this fixture does not take. It is the "
        "same five words a phase and a task carry, and the vocabulary's coverage "
        "is the schema enum plus the crossrefs cases.",
    "decision.question":
        "a field of decisions[], which this fixture does not take.",
    "decision.answer":
        "a field of decisions[], which this fixture does not take - and the one "
        "that may least be invented: it carries the decider's own words, so a "
        "fabricated answer in a published demo is a quoted sentence nobody said.",
    "decision.decidedBy":
        "a field of decisions[], which this fixture does not take. It names a "
        "PERSON, and the three fictional identities this generator may use are "
        "_demo_cast's, for authorship rather than for attributing an approval.",
    "decision.decidedAt":
        "a field of decisions[], which this fixture does not take: an instant "
        "for an answer nobody gave.",
    "decision.notes":
        "a field of decisions[], which this fixture does not take.",
    "decision.files":
        "a field of decisions[], which this fixture does not take. It is "
        "informational even on a real plan - a decision opens no file, and the "
        "plan gate reads task `files` and `outputs` alone.",
    "phase.parentBranch":
        "which branch THIS phase forks from and merges into. Absent means "
        "`meta.developmentBranch`, which is the answer for every phase in this "
        "fixture and for most phases anywhere. Setting it on a demo phase would "
        "name a story branch that does not exist in a generated manifest nobody "
        "clones, so the field would be decoration rather than a demonstration.",
    "phase.branchType":
        "the `{type}` segment. Same reason as `meta.branch`: it is an input to a "
        "name, and the name itself is what the fixture carries and the report "
        "renders.",
    "phase.shard":
        "written by `_manifest_io.split_manifest` onto the INDEX stub, never by "
        "this generator. `generate()` returns the ASSEMBLED manifest, in which a "
        "shard pointer would name a file that form does not have; the write path "
        "is pinned by the sharded round-trip cases.",
    "phase.claim":
        "a LIVE lease: which session and branch is running this phase right "
        "now, released when the phase finishes. The DEFAULT output is what "
        "docs/demo-large.html and the panel screenshots are built from and both "
        "are committed, so a lease there publishes a demo permanently held by a "
        "session that does not exist, and /audit:doctor reports it as a stale "
        "claim on the page that exists to show a healthy run. THIS IS A POLICY "
        "ABOUT WHAT IS PUBLISHED, NOT A GAP IN THE GENERATOR: "
        "generate(with_claim=True) stamps one for a suite that throws its fixture "
        "away, and no CLI flag reaches it. See the section above _claim_for.",
    "phase.adoParent":
        "which EXISTING Azure DevOps work item this phase hangs under. The "
        "fixture carries no `meta.ado` at all - the demo is a plan, not a "
        "connected board - so a parent id here would name a work item in a "
        "project the demo does not have, and every surface that renders it "
        "would print a link to nothing. Coverage is "
        "tests/test__ado_parent.py (the resolution and the hierarchy tiers) "
        "and tests/test_resolve_ado_parent.py (the door). It carried a REVISIT "
        "trigger naming a connector card - the same one meta.branch carried, and "
        "fired just as unread. Dropped, and the reason stands without it: "
        "the fixture has no meta.ado, so an id here would name a work item in a "
        "project the demo does not have however much of a card the panel grows.",
    "task.adoParent":
        "the same field one level down, honoured only when "
        "meta.ado.phaseWorkItems is false. Same reason and same revisit "
        "trigger as phase.adoParent: without a meta.ado there is no project "
        "for an id to mean anything in.",
    "phase.adoTracked":
        "whether a phase belongs on the shared board. The fixture carries no "
        "meta.ado, so there is no board for a phase to be kept off - the field "
        "would render as a distinction without a difference on every surface, "
        "and the report's phase list would show one phase marked 'not tracked' "
        "against a plan that tracks nothing anywhere. It is also the one ADO "
        "field with a VISIBLE default: absent means tracked, so a fixture that "
        "omits it is already demonstrating the common case. Coverage is "
        "tests/test__ado_tracked.py (the resolution and the inheritance) and "
        "tests/test_resolve_ado_tracked.py (the door). It shared phase.adoParent's "
        "REVISIT trigger and was dropped with it: no board, no distinction, "
        "whatever the panel paints.",
    "adoParent.id":
        "a field of adoParent, which this fixture does not take. An id is the "
        "one part that cannot be invented: it names a real work item on a real "
        "board, and a made-up one in a published demo is a link readers "
        "follow into a 404.",
    "adoParent.type":
        "a field of adoParent, which this fixture does not take: it is the "
        "BASIS for the backlog-rank check, and a type name with no project "
        "behind it grades against a hierarchy nobody fetched.",
    "adoParent.title":
        "a field of adoParent, which this fixture does not take: the title of "
        "a work item this demo does not link to is not a fact about the demo.",
    "adoParent.url":
        "a field of adoParent, which this fixture does not take: a URL into an "
        "organization the demo does not have is the one thing worse than an "
        "absent link, because it looks clickable.",
    "adoParent.source":
        "a field of adoParent, which this fixture does not take. Absent means "
        "unrecorded, which is the honest state for a declaration nobody "
        "wrote; stamping 'declared' here would put a provenance on nothing.",
    "adoParent.observedAt":
        "a field of adoParent, which this fixture does not take: the moment a "
        "basis nobody observed was observed is not a fact, and this generator "
        "is deterministic with no wall-clock by construction.",
    "claim.at":
        "a field of phase.claim, which the default fixture does not take: the "
        "timestamp a lease nobody holds would carry is not a fact about the demo. "
        "Under with_claim it is the phase's own earliest task start.",
    "claim.branch":
        "a field of phase.claim, which the default fixture does not take: the "
        "branch a lease nobody holds would name is not a fact about the demo. "
        "Under with_claim it is the phase's own branch, not a second invention.",
    "claim.host":
        "a field of phase.claim that no claim the plugin writes carries: the "
        "shard a claim lives in is committed, so a host name there would publish "
        "the machine that wrote it, and `audit-task start` writes none. Neither "
        "the default fixture nor with_claim carries one, so the lease the suite "
        "builds has the shape the plugin writes.",
    "claim.sessionId":
        "a field of phase.claim, which the default fixture does not take: a "
        "session id invented for a published fixture is exactly the stale claim "
        "/audit:doctor reports. Under with_claim it is CLAIM_SESSION_PREFIX and "
        "the phase id, in a document no artifact is rendered from.",
    "phase.reviewFindings":
        "the schema itself calls it legacy (pre-plugin manifests), informational, "
        "and not read by the orchestrator. Measured: no reader anywhere under "
        "scripts/, hooks/, commands/ or agents/ - only the schema and "
        "`_manifest_vocab.KNOWN_PHASE`. The demo shows what the plugin does.",
    "phase.request":
        "the request a phase was planned from, written only by `audit-task.py "
        "add --from-file`; its one reader is the sign-off reviewer's brief, "
        "which no rendered surface shows. A demo request would be prose "
        "invented for a plan nobody asked for. REVISIT when the report or "
        "the panel renders it.",
    "phase.openChoices":
        "written beside phase.request by the same verb and read by the same "
        "brief, for the same reason: no rendered surface shows it.",
    # `review.perTask`'s recorded value and the fix-task key, on
    # `task.intentCheck`'s argument: they decide how a close and a landing are
    # held, and no rendered surface reads either.
    "phase.reviewPerTask":
        "the config's review.perTask as it read at the phase's first start, "
        "read by `done`, the step driver and the landing property - none of "
        "them a rendered surface, and nothing in a generated fixture closes or "
        "lands.",
    "task.reviewPerTask":
        "the same value copied onto the task at its first start, for the same "
        "reason as the phase's.",
    "phase.reviewTaskRisk":
        "the config's review.taskReviewRisk as it read at the phase's first "
        "start, read only by the step driver when it decides whether a task "
        "gets a per-task reviewer - no rendered surface, and nothing in a "
        "generated fixture is driven.",
    "task.reviewTaskRisk":
        "the same list copied onto the task at its first start, for the same "
        "reason as the phase's.",
    "task.fixes":
        "the review findings a task was added to fix, written by `add --fixes` "
        "beside each finding's fixTask; read only by `done` and the landing "
        "property, which no rendered surface shows.",
    "review.noEvidenceReason":
        "written only for a `passed` sign-off that no gate run backs, and the demo's "
        "phases are signed off on runs the plan records - a reason beside a run "
        "would claim the run did not exist.",
    "review.readReturns":
        "the content signatures of the phase returns a sign-off read; the demo "
        "files no phase return, so a fixture value would sign evidence it does "
        "not ship, and only close-phase reads it.",
    "review.acceptedCommits":
        "written only by a GROUP sign-off that took an unrecorded commit into its "
        "review; the demo signs no group off, and a fixture value would name a "
        "commit on a branch the demo does not have.",
    "testEvidence.gradedBy":
        "written only on a group member's copy of its carrier's pointer; the demo "
        "signs no group off, so every pointer it carries is its subject's own run.",
    # `lastRun` is stamped beside each pointer by `_recorded`, through the
    # recorder's own `run_record` over the run's row, so a field the record
    # copies off the row is carried wherever the fixture has a value for it -
    # the gate's source and digest, the banners, the start. The rows below are
    # the fields the demo has no honest value for, each with its own reason.
    "lastRun.selectionMs":
        "the time a recorded run spent choosing what to run; the fixture is "
        "handed its gate by `_manifest_io.gate_entries` and times no selection, "
        "so a figure would be a duration nothing measured and no surface renders.",
    "lastRun.verdictSource":
        "absent means MEASURED (`_evidence_io.VERDICT_SOURCE`'s rule) and every "
        "demo run is a measurement, so the absence the record copies off the row "
        "is the true answer rather than a gap.",
    "lastRun.reusedFrom":
        "names the run a repeated verdict copied; no demo run repeats another "
        "run's verdict.",
    "lastRun.reuseKey":
        "the content identity the next run of the same subject compares itself "
        "with; nothing runs the demo again and its tree has no content to hash, "
        "so a key would be a lever nothing reads.",
    "lastRun.leftToPhaseGate":
        "written only when `executor.phaseGateOnly` leaves a gate entry to the "
        "phase gate; the demo's config sets none, so no run left anything out.",
    "lastRun.machine":
        "the machine line a recorded run printed beside its verdict; the demo's "
        "runs are generated, not run, so nothing printed one to keep.",
    "lastRun.attribution":
        "the attribution line a recorded run printed beside its verdict, for "
        "lastRun.machine's reason: the demo runs nothing that prints it.",
    "lastRun.launch":
        "the token a caller handed `run-test-gate.py --launch` to find a run it "
        "started in the background; the demo launches nothing.",
    "lastRun.replacedLaunches":
        "the launched runs a record replaced; the demo launches nothing, so no "
        "record replaced a launched one.",
    "lastRun.recordCut":
        "what a record dropped past `_evidence_io.RECORD_MAX_BYTES`; the demo's "
        "runs are a few steps wide and no record of them comes near the bound, so "
        "a cut would be one nothing made.",
    "lastRun.sharedWithRepeated":
        "the paths a repeat's record holds only in the run it carries; no demo "
        "record is a repeat, so none carries a run to share a field with.",
    "lastRun.followersOwed":
        "the generated files a red run's changes owe a re-render of; the demo "
        "declares no follower recipe, so no run owes one.",
    "lastRun.followersUnread":
        "how many follower recipes a run could not read, for "
        "lastRun.followersOwed's reason: there is no recipe to read.",
    "lastRun.gateReach":
        "the reach reading a real gate takes over the declared files with its "
        "suites; the demo's runs are generated, not run, and its tree has no "
        "suite to reach a file with.",
    "lastRun.gateReachNotAsked":
        "why the reach reading was not taken; for lastRun.gateReach's reason no "
        "run asked it, so there is nothing to say was not asked.",
    "lastRun.treeMutatedDropped":
        "a count of moved paths past `MAX_PATHS`; no demo run moves that many.",
    "lastRun.coverageDropped":
        "a count of coverage paths past `MAX_PATHS`; no demo run names that many.",
    "lastRun.dirtyOutsideDropped":
        "a count of dirty paths past `MAX_PATHS`; no demo run is that dirty.",
    "lastRun.selectionMiss":
        "written only on a full run's record (`meta.lastFullRun`), which the "
        "demo does not carry (that row's reason); the records it stamps are "
        "task and phase records, and no record of either kind names one.",
    "lastRun.selectionMissDropped":
        "a count of selection misses past `MAX_PATHS`, for "
        "lastRun.selectionMiss's reason: no demo record names a miss.",
    "lastRun.baseOf":
        "set only on a base run measured for a red task run (`--base-of`); the "
        "demo measures no base.",
    "lastRun.cancelledBy":
        "the signal that cancelled a run; no demo run was cancelled, and a "
        "cancelled run is no verdict a surface shows.",
    "lastRun.attributionBasis":
        "why a red run's attribution line said what it did, for "
        "lastRun.attribution's reason: the demo runs nothing that prints it.",
    "lastRun.narrowed":
        "written only by a phase gate `meta.phaseGate` narrowed; the demo sets no "
        "narrowing mode.",
    "lastRun.shadow":
        "written only by a phase gate run in `meta.phaseGate` shadow mode; the "
        "demo sets no such mode.",
    "lastRun.runner":
        "which wrapper wrote a run; absent is the gate itself "
        "(`_evidence_io.RUNNER_KEY`'s rule), and every demo run is the gate's.",
    "lastRun.sessionId":
        "the session a run was recorded from; the demo's runs are generated "
        "outside any session, so an id would name a session that never was.",
    "lastRun.gradedBy":
        "written only on a group member's copy of its carrier's record, for "
        "testEvidence.gradedBy's reason: the demo signs no group off.",
    "lastRun.stepsDropped":
        "counted only when a run has more steps than the record keeps "
        "(`_evidence_io.MAX_STEPS`); no demo gate is that wide.",
    "lastRun.muted":
        "the steps a quarantine excused in a run; the demo's config mutes no "
        "suite (meta.muted is exempt above), so no run carries one.",
    "lastRun.groupWith":
        "written only on a run that measured a group of phases as one, for "
        "lastRun.gradedBy's reason: the demo signs no group off.",
    "lastRun.baseRed":
        "a red run's reading against its base; the demo measures no base, so "
        "no run carries one.",
    "lastRun.repeatedRun":
        "the run a repeated verdict copied, carried whole; for "
        "lastRun.reusedFrom's reason, no demo run repeats another run's verdict.",
    "lastRun.repeatedRunUnread":
        "says a repeated verdict's source run could not be carried; for "
        "lastRun.reusedFrom's reason, no demo run repeats another run's verdict.",
    "review.preExistingNotCharged":
        "defined by the schema and by nothing else - no reader, no writer, and not "
        "even a `_manifest_vocab` entry. A fixture value would demonstrate nothing.",
    "task.movedFrom":
        "written by /audit:task move, and its whole purpose is to let a reader join "
        "HISTORICAL ledger rows filed under the task's old id. `gen-demo-usage.py` "
        "derives the demo's ledger from THIS manifest's current ids, so a "
        "`movedFrom` here would advertise a join to rows the demo does not have - "
        "the fixture would contradict itself.",
    # A CORRECTED TASK AND ITS SUCCESSOR, written together by /audit:task amend:
    # the cancelled task names the id that replaced it, the successor names it back.
    # The demo plan has no task that was attempted and then corrected, and a
    # pair invented for the fixture would be a cancelled task nobody ran.
    "task.supersededBy":
        "written by /audit:task amend on the task it cancels, naming the "
        "successor that carries the corrected work. No rendered surface reads "
        "the link, and the demo has no cancelled task with a successor to name.",
    "task.replaces":
        "written by /audit:task amend on the successor it adds, naming the task "
        "it replaces with the reason and the moment. The demo plan has no "
        "amended task, so a value here would name a cancelled task the fixture "
        "does not hold.",
    # THREE KEYS THE VERBS FOR HAND EDITS WRITE, each on the argument its row
    # states: no rendered surface reads any of them, so a value here is a key
    # nobody sees. REVISIT when the report or the panel renders one.
    "task.blockedReason":
        "why a task is blocked, written by /audit:task block. The report and the "
        "panel render the status and not the reason, so a reason here would be a "
        "key no rendered surface shows.",
    "task.notes":
        "the append-only log /audit:task note writes. No rendered surface reads "
        "it, and a fabricated note in a published fixture would be a dated "
        "sentence nobody wrote.",
    "outcome.noChange":
        "a close with no commit because nothing needed to change, written by "
        "/audit:task done --no-change. Read by /audit:doctor only, which the "
        "fixture is not rendered through; every demo close carries a commit.",
}


def load_schema():
    """The manifest JSON Schema, read from the plugin's own copy.

    By path from `_output.PLUGIN_ROOT` rather than from `__file__`: this file may
    sit at any depth under `scripts/` and `depth_sensitive_paths()` forbids the
    alternative.
    """
    path = os.path.join(_output.PLUGIN_ROOT, *SCHEMA_REL)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _deref(schema, node):
    """(def name, node) after following `$ref`; name is None for an inline node."""
    name, cur, hops = None, node, 0
    while isinstance(cur, dict) and "$ref" in cur and hops < 20:
        name = str(cur["$ref"]).split("/")[-1]
        cur = (schema.get("$defs") or {}).get(name) or {}
        hops += 1
    return (name, cur)


def _property_maps(node):
    """Every `properties` map a node contributes - its own and each oneOf/anyOf
    branch's, because `finding` declares its object shape inside a oneOf."""
    if not isinstance(node, dict):
        return []
    out = []
    if isinstance(node.get("properties"), dict):
        out.append(node["properties"])
    for branch in list(node.get("oneOf") or []) + list(node.get("anyOf") or []):
        if isinstance(branch, dict) and isinstance(branch.get("properties"), dict):
            out.append(branch["properties"])
    return out


def schema_fields(schema):
    """Every `<owner>.<field>` the schema DEFINES; owner is `<root>` or a $def name.

    Owners are named things only. An object the schema spells out inline - the
    sub-keys of `meta.ado`, of `meta.usage` - has no name to attribute a field to,
    and attributing them to the parent would count `meta.organization` as a `meta`
    field the schema never declared.
    """
    out = set()
    for props in _property_maps(schema):
        for key in props:
            out.add("%s.%s" % (ROOT_OWNER, key))
    for name, node in (schema.get("$defs") or {}).items():
        for props in _property_maps(node):
            for key in props:
                out.add("%s.%s" % (name, key))
    return out


def _walk_fields(schema, node, data, owner, out):
    """Record `<owner>.<field>` for every schema-declared key `data` carries.

    Descending into an INLINE object drops the owner (None), which is the same
    rule `schema_fields` applies from the other side; a `$ref` picks a new one up.
    An `OPAQUE_FIELDS` entry is recorded and then not entered.
    """
    name, cur = _deref(schema, node)
    if name is not None:
        owner = name
    if not isinstance(cur, dict):
        return
    for branch in list(cur.get("oneOf") or []) + list(cur.get("anyOf") or []):
        _walk_fields(schema, branch, data, owner, out)
    props = cur.get("properties") if isinstance(cur.get("properties"), dict) else {}
    if isinstance(data, dict):
        extra = cur.get("additionalProperties")
        for key, val in data.items():
            if key in props:
                field = "%s.%s" % (owner, key) if owner is not None else None
                if field is not None:
                    out.add(field)
                if field in OPAQUE_FIELDS:
                    continue
                _walk_fields(schema, props[key], val, None, out)
            elif isinstance(extra, dict):
                _walk_fields(schema, extra, val, None, out)
    if isinstance(data, list) and isinstance(cur.get("items"), dict):
        for item in data:
            _walk_fields(schema, cur["items"], item, None, out)


def manifest_fields(manifest, schema=None):
    """Every `<owner>.<field>` the manifest actually CARRIES (presence, not value:
    `skills: null` is an answer and counts, which is the point of that key)."""
    schema = load_schema() if schema is None else schema
    out = set()
    _walk_fields(schema, schema, manifest, ROOT_OWNER, out)
    return out


def schema_coverage(manifest, schema=None):
    """What the fixture exercises, what it skips on purpose, and what it just misses.

    `gaps` is the answer the lint reads: a schema field the fixture does not carry
    and `SCHEMA_EXEMPTIONS` does not explain. `stale` is the same question
    backwards, and it is what stops the exemption list becoming a place to put
    things: an entry naming a field the schema no longer defines, or one the
    fixture now carries, is an unpaid reason.
    """
    schema = load_schema() if schema is None else schema
    defined = schema_fields(schema)
    carried = manifest_fields(manifest, schema) & defined
    exempt = set(SCHEMA_EXEMPTIONS)
    return {"defined": sorted(defined),
            "covered": sorted(carried),
            "exempt": sorted((exempt & defined) - carried),
            "gaps": sorted(defined - carried - exempt),
            "stale": sorted((exempt - defined) | (exempt & carried))}


# --- proposals + bugs + output ---------------------------------------------------
def _proposals(n_phases):
    """Parked phases: what /audit:init synthesized and the user did not approve.

    ALL THREE states, because each is validated by DIFFERENT rules and a fixture
    carrying two of them proves two thirds of the feature. A still-PROPOSED
    payload RESERVES its phase and task ids (allocation counts them alongside live
    ids), so its phase sits one past the last live one; a MATERIALIZED record has
    already become a live phase, so its payload id is the live id on purpose and
    `materializedAs` has to name a phase that exists; a DROPPED record must carry
    a `notes` justification, which the validator now requires rather than trusting
    a command's prose to have asked for it.

    The dropped one is here rather than exempted from the schema-coverage lint
    because this fixture is what the panel screenshots and docs/demo-large.html
    are rendered from: a state absent here is a state no rendered surface ever
    shows and no browser gate can assert. An archive nobody can see is the defect
    the drop pair exists to prevent.
    """
    parked = "P%d" % (n_phases + 1)
    props = [{
        "id": "PROP-1",
        "name": "Observability pass",
        "status": "proposed",
        "origin": "audit:init",
        "createdISO": _iso(BASE + datetime.timedelta(days=1)),
        "scope": "src/infra, src/backend",
        "benefit": "Every failing request can be traced to the call that made it.",
        "technicalNote": "Needs the tracing SDK pinned before the first task runs.",
        "openQuestions": ["Which sampling rate does the platform team run?"],
        # The branch it was parked on: sign-off lists what a branch parked once that
        # branch lands. `/audit:init` runs on the development branch.
        "branch": "main",
        "materializedAs": None,
        "materializedAt": None,
        "payload": {"phase": {
            "id": parked,
            "title": "Observability pass",
            "status": "pending",
            "area": "infra",
            "desiredOutcome": "Traces and structured logs on every request path.",
            "testGate": ["yarn test --selectProjects infra"],
            "tasks": [{"id": "%s.%d" % (parked, i),
                       "title": "Instrument the %s boundary" % tag,
                       "status": "pending", "model": RISK_MODEL["med"],
                       "risk": "med", "files": ["src/infra/trace_%02d.ts" % i],
                       "tests": {"mode": "regression",
                                 "add": ["a guard asserting the span is emitted"],
                                 "expectRedFirst": False,
                                 "gate": ["yarn test --selectProjects infra"]},
                       "attempts": 0, "maxAttempts": 3}
                      for i, tag in enumerate(("http", "queue"), start=1)],
        }},
    }]
    if n_phases < 2:
        return props            # nothing live for a materialized record to name
    props.append({
        "id": "PROP-2",
        "name": "Web storefront pass",
        "status": "materialized",
        "origin": "audit:init",
        "createdISO": _iso(BASE + datetime.timedelta(days=1)),
        "scope": "src/web",
        "benefit": "The storefront's own passes stop riding on the backend phase.",
        "technicalNote": "Materialized unchanged; the payload is kept as the record.",
        "openQuestions": [],
        "materializedAs": "P2",
        "materializedAt": _iso(BASE + datetime.timedelta(days=2)),
        "payload": {"phase": {"id": "P2", "title": "Web pass 2",
                              "status": "pending", "area": "web", "tasks": []}},
    })
    props.append({
        "id": "PROP-3",
        "name": "Rewrite the importer in Rust",
        "status": "dropped",
        "origin": "audit:init",
        "createdISO": _iso(BASE + datetime.timedelta(days=1)),
        "scope": "src/import",
        "benefit": "Faster imports.",
        "technicalNote": "Parked, then declined.",
        "openQuestions": [],
        # The drop pair. `notes` is REQUIRED once status is dropped: a dropped
        # proposal is history rather than a deletion, so it has to say why.
        "notes": "declined - the importer is being replaced wholesale in Q4, so "
                 "rewriting it first is work with no reader",
        "droppedAt": _iso(BASE + datetime.timedelta(days=3)),
        "payload": {"phase": {"id": "P%d" % (n_phases + 2),
                              "title": "Importer rewrite",
                              "status": "pending", "tasks": []}},
    })
    return props


def _first_task(phases, phase_status, task_status):
    """The first task in document order matching (phase status, task status).

    Two nested loops with a break out of each were how this used to find the one
    task a bug links to, and it could only ever find one thing. Naming the pair it
    matches on lets a second link ask for a different one without a second copy of
    the walk.
    """
    for ph in phases:
        if ph.get("status") != phase_status:
            continue
        for task in ph.get("tasks") or []:
            if task.get("status") == task_status:
                return task
    return None


def _bugs(phases):
    """A full bug lifecycle, including two reciprocal bug<->task links.

    The link has to be reciprocal in both directions or the validator rejects it,
    and the linked task has to be a real id — which is why this runs after the
    phases exist rather than generating ids it hopes will be there.

    "Full" now means what `_manifest_vocab.BUG_STATUS` means. It did not: the
    fixture stopped at four of the five states and skipped `fixed`, so the only
    terminal state that carries EVIDENCE — `fixedIn`, the commit of the task that
    closed it — was the one state the demo never rendered.
    """
    running = _first_task(phases, "in_progress", "in_progress")
    closed = _first_task(phases, "done", "done")
    bugs = [
        {"id": "BUG-1", "title": "Product images 404 intermittently on Safari",
         "status": "open", "severity": "med", "reportedBy": "qa",
         "reportedAt": _iso(BASE + datetime.timedelta(days=5)),
         "description": "Some catalog images fail to load on first paint in Safari.",
         "repro": "Open the catalog in Safari with an empty cache.",
         "expected": "Every image loads.", "actual": "Two or three 404 briefly.",
         "files": ["src/web/image_pipeline.ts"]},
        {"id": "BUG-2", "title": "Checkout is slow on 3G mobile",
         "status": "triaged", "severity": "low", "reportedBy": "support",
         "reportedAt": _iso(BASE + datetime.timedelta(days=7)),
         "description": "Checkout takes over ten seconds on a throttled connection.",
         "files": ["src/web/checkout.ts", "src/backend/pricing.ts"]},
        {"id": "BUG-4", "title": "Dark-mode label contrast below AA",
         "status": "wontfix", "severity": "low", "reportedBy": "design",
         "reportedAt": _iso(BASE + datetime.timedelta(days=11)),
         "notes": "Superseded by the design-token refresh; tracked there instead."},
        # The OTHER closed answer, and the one a report has to be able to show:
        # somebody investigated and the reported behaviour turned out to be
        # correct. It sits beside `wontfix` here because the two render in the
        # same colour and are told apart only by their label, so a fixture
        # carrying one of them proves nothing about the other.
        {"id": "BUG-6", "title": "Coupon stacking order looks wrong in the log",
         "status": "not_a_bug", "severity": "low", "reportedBy": "support",
         "reportedAt": _iso(BASE + datetime.timedelta(days=13)),
         "description": "The pricing log shows discounts applied in the reverse "
                        "of the order the customer entered them.",
         "repro": "Apply two coupons and read the pricing log.",
         "expected": "Entry order.", "actual": "Reverse entry order.",
         "notes": "Investigated: the log prints the evaluation order and the "
                  "total is correct either way. Closed as not a bug.",
         "files": ["src/backend/pricing.ts"]},
    ]
    if running is not None:
        bugs.insert(2, {
            "id": "BUG-3",
            "title": "Cart total off by one with stacked discounts",
            "status": "in_progress", "severity": "high", "reportedBy": "qa",
            "reportedAt": _iso(BASE + datetime.timedelta(days=9)),
            "description": "Two stacked percentage discounts round the wrong way.",
            "repro": "Apply a 10% and a 5% discount to a 19.99 item.",
            "expected": "17.09", "actual": "17.10",
            "files": ["src/backend/pricing.ts"],
            "taskId": running["id"],
            # The connector's third link kind. The phase and task links below
            # prove the panel's ADO banner reads EVIDENCE; a bug link is what
            # /audit:sync writes for the tracker's own bug type.
            "ado": {"id": 4722,
                    "url": "https://dev.azure.com/demo-org/demo/_workitems/edit/4722",
                    "lastSyncedAt": "2026-08-06T12:10:00Z",
                    # `imported`: a bug somebody else filed on the board, adopted
                    # by `pull bugs`. The other two links say `created`, so the
                    # fixture carries both origins and the doctor's split cannot
                    # be asserted from a single-value fixture that proves nothing.
                    "origin": "imported"},
        })
        running["bugId"] = "BUG-3"
    if closed is not None:
        bugs.append({
            "id": "BUG-5",
            "title": "Logout leaves the session cookie in place",
            "status": "fixed", "severity": "high", "reportedBy": "security",
            "reportedAt": _iso(BASE + datetime.timedelta(days=3)),
            "description": "The session cookie survives logout and still authenticates.",
            "repro": "Log in, log out, replay the old cookie.",
            "expected": "Logout clears the cookie and kills the server session.",
            "actual": "The old cookie still authenticates.",
            "files": ["src/backend/auth_middleware.ts"],
            "taskId": closed["id"],
            # The evidence that makes `fixed` different from `wontfix`: the
            # commit of the task that closed it, taken from that task rather
            # than invented, so the report's link lands somewhere real.
            "fixedIn": closed.get("commit"),
        })
        closed["bugId"] = "BUG-5"
    return bugs


# --- the fixture's git history ---------------------------------------------------
# WHY THE FIXTURE CARRIES A REPOSITORY. `full_status` answers WHOLE only when git
# says a green full run's head CONTAINS a phase's `mergedHead`, and a fixture
# rendered in a directory with no repository can never get that answer: every
# ancestry question comes back "could not be asked". So the fixture is a real git
# repository - `meta.gitRoot` is "." - whose commits are the merges `generate()`
# stamps, plus the one commit a full run measured.
#
# WRITTEN AS LOOSE OBJECTS, NEVER BY RUNNING GIT. The objects are plain bytes
# (`<kind> <size>\0<body>`, named by their sha1, stored zlib-deflated), so this
# file builds them itself and no git process ever runs a write. That is the
# isolation, and it is total rather than configured: no hook, no signing key, no
# template, no `init.defaultBranch`, no identity and no `GIT_*` variable of the
# caller's can reach a commit, because nothing that would read one is invoked.
# It is also why this file still imports no process or environment module (the
# suite pins that). Every identity and every date comes from the plan: a merge is
# dated at its phase's `mergedAt`, the run's commit an hour after the merge it
# measured, and the one author is `HISTORY_IDENTITY`. So a commit's sha is a
# function of the plan alone, the same on every machine and every run - the
# rendered page carries those shas, and it is compared byte for byte.
#
# The compressed FILE bytes may differ between zlib builds; the object NAMES
# cannot, because a name is the sha1 of the uncompressed bytes. Only names reach
# a rendered page.
#
# ONLY THE MERGES AND THE RUN'S COMMIT ARE REAL OBJECTS. Every task's `commit` and
# every phase's `baseRef` is still a stable fake drawn from `rng`, named by no
# object here - so a reader that asks git about THOSE (the doctor's commit trail,
# for one) will call them dangling in this fixture, and that is a property of the
# fixture rather than a finding about the product.
#
# AND IT NEVER WRITES OVER A REPOSITORY IT DID NOT MAKE. `history_refusal()` is
# asked before the manifest, the ledger or a single object is written: a `.git`
# already in the directory is accepted only when its HEAD, config and branch ref
# are byte for byte what this history would write - which is the generator's own
# earlier output and nothing else. Pointed at a real project, it refuses rather
# than replace that project's config and move its branch with no reflog entry.
HISTORY_IDENTITY = "Demo Dev <dev@demo.example>"
HISTORY_BRANCH = "main"
HISTORY_FILE = "HISTORY.md"
# How long after the merge it measured the full run's commit sits, and how long
# after that commit the run was recorded. Both inside the gap before the next
# phase merges, which `generate()` spaces days apart.
RUN_COMMIT_HOURS = 1
RUN_RECORDED_HOURS = 1


def _git_object(kind, body):
    """`(sha, raw)` for one git object - the name git would give it, and the
    bytes it names."""
    raw = ("%s %d" % (kind, len(body))).encode("ascii") + b"\0" + body
    return hashlib.sha1(raw).hexdigest(), raw


def _epoch(iso):
    """A manifest stamp as whole epoch seconds, read as UTC - with no clock."""
    moment = datetime.datetime.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ")
    return int((moment - datetime.datetime(1970, 1, 1)).total_seconds())


def _history_commit(text, parent, iso, message):
    """`[(sha, raw)]` for a one-file tree holding `text` and the commit over it;
    the commit is LAST."""
    blob = _git_object("blob", text.encode("utf-8"))
    tree = _git_object("tree", b"100644 " + HISTORY_FILE.encode("ascii")
                       + b"\0" + bytes.fromhex(blob[0]))
    stamp = "%s %d +0000" % (HISTORY_IDENTITY, _epoch(iso))
    lines = ["tree %s" % (tree[0],)]
    if parent:
        lines.append("parent %s" % (parent,))
    lines += ["author %s" % (stamp,), "committer %s" % (stamp,), "",
              message, ""]
    return [blob, tree, _git_object("commit",
                                    "\n".join(lines).encode("utf-8"))]


def demo_history(phases):
    """The fixture's git history as a value: `{"objects": [(sha, raw)], "tip",
    "heads": {phaseId: sha}, "run": {"head", "at", "phaseId"} or None}`.

    PURE. It reads only which phases carry a `mergedHead` KEY, their ids and
    their `mergedAt`, and never the value in the key - `generate()` calls it
    to FILL those keys, and `write_history()` calls it again on the finished
    plan to write the same objects, so a value it read would make the second
    call depend on the first.

    ONE LINE OF HISTORY: a root commit at the plan's start, then each merge in
    the order the phases merged. The full run's commit sits right after the
    FIRST merge that records a head, so that run's head contains that merge and
    none of the later ones - WHOLE for exactly one phase, PROVISIONAL for the
    rest, by ancestry. `run` is None when no merged phase records a head, which
    is the honest shape of a plan too small to have one: nothing is fabricated
    to fill it.
    """
    merged = sorted((p for p in (phases or [])
                     if isinstance(p, dict) and p.get("mergedAt")
                     and "mergedHead" in p),
                    key=lambda p: _epoch(p["mergedAt"]))
    text = "# Demo history\n\nThe merges this plan's phases landed.\n"
    objects = _history_commit(text, None, _iso(BASE),
                              "Start the demo project")
    tip = objects[-1][0]
    heads, run = {}, None
    for phase in merged:
        text += "\n- %s merged from %s\n" % (phase.get("id"),
                                             phase.get("branch") or "its branch")
        commit = _history_commit(text, tip, phase["mergedAt"],
                                 "Merge %s" % (phase.get("id"),))
        objects += commit
        tip = heads[phase.get("id")] = commit[-1][0]
        if run is None:
            at = _at(phase["mergedAt"], RUN_COMMIT_HOURS)
            text += "\n- the full suite ran here\n"
            commit = _history_commit(text, tip, at, "Record the full run")
            objects += commit
            tip = commit[-1][0]
            run = {"head": tip, "at": at, "phaseId": phase.get("id")}
    return {"objects": objects, "tip": tip, "heads": heads, "run": run}


def _stamp_history(phases):
    """Fill every reserved `mergedHead` with its merge's commit; returns the
    history it stamped from."""
    history = demo_history(phases)
    for phase in phases:
        if phase.get("id") in history["heads"]:
            phase["mergedHead"] = history["heads"][phase["id"]]
    return history


def _history_files(history):
    """`[(path under .git, text)]` - every non-object file the history writes,
    and exactly the bytes `history_refusal` compares an existing one against."""
    return [("HEAD", "ref: refs/heads/%s\n" % (HISTORY_BRANCH,)),
            ("config", "[core]\n\trepositoryformatversion = 0\n"
                       "\tbare = false\n"),
            (os.path.join("refs", "heads", HISTORY_BRANCH),
             "%s\n" % (history["tip"],))]


def history_refusal(manifest, out_dir):
    """Why the history cannot be written into `out_dir`, or None when it can.

    ASKED BEFORE ANYTHING IS WRITTEN, by `write_manifest`, so a refusal leaves
    the directory exactly as it was found - a refusal that arrived after the
    manifest and the config had landed would leave a half-built fixture behind.

    TWO REFUSALS:
      * a `mergedHead` naming anything but the commit `demo_history` builds -
        publishing it would point at a commit the repository does not hold;
      * a `.git` that is already there and is not this history's own: a FILE
        (a linked worktree's pointer), a link, or a directory whose HEAD, config
        or branch ref differs by a single byte from what would be written. That
        last is somebody's repository, and writing here would replace its
        config and move its branch.
    """
    history = demo_history(manifest.get("phases") or [])
    stale = sorted(p.get("id") for p in (manifest.get("phases") or [])
                   if p.get("id") in history["heads"]
                   and p.get("mergedHead") != history["heads"][p["id"]])
    if stale:
        return ("mergedHead does not name the fixture's own merge commit on %s; "
                "stamp it with generate()" % (", ".join(stale),))
    git_dir = os.path.join(out_dir, ".git")
    if not os.path.lexists(git_dir):
        return None
    if os.path.islink(git_dir) or not os.path.isdir(git_dir):
        return ("%s already exists and is not a directory (a linked worktree's "
                "pointer, or a link), so this is somebody's repository and the "
                "demo history will not be written into it" % (git_dir,))
    for rel, text in _history_files(history):
        path = os.path.join(git_dir, rel)
        try:
            with open(path, "rb") as fh:
                held = fh.read()
        except OSError:
            held = None
        if held != text.encode("ascii"):
            return ("%s already holds a git repository this generator did not "
                    "write (%s is not the demo history's), and writing here would "
                    "replace its config and move its branch - point the generator "
                    "at an empty directory" % (git_dir, rel.replace(os.sep, "/")))
    return None


def write_history(manifest, out_dir):
    """Write the plan's history into `out_dir/.git`; returns the `.git` path.

    Raises ValueError with `history_refusal`'s reason rather than write over
    anything - the caller that writes more than this asks first.
    """
    refusal = history_refusal(manifest, out_dir)
    if refusal is not None:
        raise ValueError(refusal)
    history = demo_history(manifest.get("phases") or [])
    git_dir = os.path.join(out_dir, ".git")
    for sub in (os.path.join("objects", "info"), os.path.join("objects", "pack"),
                os.path.join("refs", "heads"), os.path.join("refs", "tags")):
        os.makedirs(os.path.join(git_dir, sub), exist_ok=True)
    for sha, raw in history["objects"]:
        path = os.path.join(git_dir, "objects", sha[:2], sha[2:])
        if os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(zlib.compress(raw))
    for rel, text in _history_files(history):
        with open(os.path.join(git_dir, rel), "w", encoding="ascii",
                  newline="\n") as fh:
            fh.write(text)
    return git_dir


# --- recorded runs ------------------------------------------------------------
# THE RECORD IS THE SOURCE OF TRUTH AND `testEvidence` IS A CACHE, and this fixture
# has to publish both or it publishes a lie: a pointer whose `runId` no record
# answers to renders as `Pointer without evidence`, and a demo is the one place
# that state must never appear by accident. A run is recorded in the plan and no
# release appends a row for it, so there is NO LEDGER in this fixture: a frozen
# ledger an earlier release wrote is history, which a committed example keeps
# and a generator that writes what the release writes has nothing to add to.
#
# `SCHEMA_EXEMPTIONS` used to hold this whole region back, and the reason it gave
# was that nothing wrote a run: a hand-stamped block would have named an id that
# resolved to nothing. The recorder exists now, so the exemption's own revisit
# trigger has fired and the rows below are generated the way every other field
# here is - from the plan's own statuses, with no clock and nothing drawn from
# `rng`, so the published bytes do not move between two runs of one command.
#
# EVERY ROW GOES THROUGH `_evidence_io.row_for`, never typed as JSON. That function
# owns the allow-list, the rule that stores a command verbatim only where the plan
# publishes it, and the three-valued observations; a second spelling here would be
# a second answer to what a row IS, and the first thing it would get wrong is the
# difference between an empty list and a null.
EVIDENCE_VIA = "cli"
# The root the POINTER pass measures a path against. Nothing a pointer caches is a
# path -- it is an id, a word and a stamp -- so any root answers identically; a
# constant is what makes that a property of the code rather than of whichever
# directory the command happened to be run from.
EVIDENCE_POINTER_ROOT = "."
# What a step is worth in wall clock. Derived from the subject so two steps differ
# and two runs differ, and fixed so a regenerated demo is byte-identical.
_MS_BASE = 4000
_MS_SPREAD = 57000
# `run-test-gate.SAMPLE_BUDGET`, which bounds the step names a count's basis
# quotes. Restated for `_counts_basis`'s reason, and compared by the same case.
COUNTS_SAMPLE_BUDGET = 160


def _hex(seed, width):
    """A stable hex token for a fixture value that must look real and not move."""
    return hashlib.sha256(str(seed).encode("utf-8")).hexdigest()[:width]


def _at(iso, hours=0):
    """`iso` moved by whole hours, in the manifest's own stamp format."""
    moment = datetime.datetime.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ")
    return _iso(moment + datetime.timedelta(hours=hours))


def _run_steps(resolved, seed, red, zero):
    """One step per gate entry -- and the check count `ran_count` could produce.

    `resolved` is `run-test-gate._resolved`'s shape, `[(entry, command)]`, and the
    step is NAMED FOR THE ENTRY rather than for the program: that is what the
    runner records, and a fixture that named the program instead would render a
    column no real run ever fills that way.

    `ran` IS NOT INVENTED. `ran_count` recognises one runner and reports `None` for
    every other, so a step whose command is not that runner carries a null here
    too. A fixture that stamped a count on `yarn test` would publish a number this
    plugin cannot produce from that command's output, which is the same defect as
    a badge with no basis.

    `red` names the entry that came back non-zero; `zero` makes the counted step
    report that it checked nothing, which is what `no-checks` is made of.
    """
    steps = []
    for i, pair in enumerate(resolved):
        name, command = pair
        ran = None
        if "pre-commit" in command:
            ran = 0 if zero else 4 + (i + len(command)) % 29
        steps.append({"name": name, "command": command,
                      "exit": 1 if name == red else 0, "ran": ran,
                      "durationMs": _MS_BASE + int(
                          _hex("%s-%s-%d" % (seed, name, i), 4), 16)
                          % _MS_SPREAD})
    return steps


def _run_result(resolved, owns, head, seed, red=None, zero=False, mutated=(),
                overlap=None, gateSource=None, gateDigest=None):
    """`run_gate`'s answer for one run of `commands`, assembled rather than run.

    The VERDICT is not stated by the caller either -- `_status_of` reads it off the
    steps, so a fixture cannot publish a word its own steps do not support, and
    `tests/test_gen_demo_manifest.py` puts every row through the runner's real
    `run_status` to keep that reading honest.
    """
    steps = _run_steps(resolved, seed, red, zero)
    counts = [st["ran"] for st in steps if st["ran"] is not None]
    ran_total = sum(counts) if counts else None
    failed = [st["name"] for st in steps if st["exit"] != 0]
    return {
        "steps": steps,
        "testedState": {
            "head": head,
            "headBasis": ("repository HEAD at execution time; it does not "
                          "identify the tested state, because a task gate runs "
                          "before the task commit"),
            "scopeDigest": "sha256:" + _hex("scope-%s" % (seed,), 64),
            "scopeBasis": "%d declared file(s); %d read, 0 missing"
                          % (len(owns), len(owns)),
            "dirtyDigest": "sha256:" + _hex("dirty-%s" % (seed,), 64),
            "dirtyBasis": "git described the tree before the run; %d dirty "
                          "path(s)" % (len(mutated) + 1,)},
        "treeMutated": list(mutated),
        "treeBasis": "git described the tree before and after",
        "ranTotal": ran_total,
        "durationMs": sum(st["durationMs"] for st in steps),
        "status": _status_of(failed, ran_total, mutated),
        "overlap": overlap,
        "coverageBasis": (
            "this runner printed no file paths, so coverage is not knowable "
            "from its output" if overlap is None
            else "the runner named %d path(s); the work under test declares %d "
                 "file(s)" % (len(owns) * 3 + 4, len(owns))),
        "failed": failed,
        "gateSource": gateSource,
        _evidence_io.GATE_DIGEST_KEY: gateDigest,
        _evidence_io.BANNERS_KEY: _banners_of(overlap),
    }


def _banners_of(overlap):
    """The banners `run-test-gate.verdict_banners` prints for a run of this
    fixture, for its row to keep: `NO OVERLAP` when the runner named paths and
    none was this work's. The other banner is never reached here, because every
    path a fixture run moves is the task's own (`_status_of` says why), so the
    foreign half it reads is empty. STATED HERE AND CHECKED THERE, for
    `_status_of`'s reason: `tests/test_gen_demo_manifest.py` puts every run
    through the real function."""
    if overlap is not None and not overlap:
        return [_evidence_io.BANNER_NO_OVERLAP]
    return []


def _gate_said(source, entries, build):
    """Which declaration a run's steps came from and the digest of that gate, as
    `run-test-gate.py` records both: the source `_manifest_io.gate_entries`
    answered and `_evidence_io.gate_digest` over the entries as declared - the
    recorder's own two derivations, so the fixture names no gate it did not
    run."""
    return {"gateSource": source,
            "gateDigest": _evidence_io.gate_digest(entries, build)}


def _status_of(failed, ran_total, mutated):
    """The word `run-test-gate.run_status` would reach for these steps.

    STATED HERE AND CHECKED THERE. Loading the gate runner to ask it would be an
    edge from this layer to its own, which `_deps` refuses - and rightly: an entry
    point reaching sideways into another entry point is how a demo generator ends
    up owning a runner's start-up cost. So the fixture spells the two arms it can
    actually reach, and `tests/test_gen_demo_manifest.py` puts every row it
    produces through the real `run_status` and fails if the two disagree. A copy
    nothing compares is the defect; a copy something compares is a fixture.

    THE ARMS THIS FIXTURE CANNOT REACH ARE NOT SPELLED. `timed-out` and
    `could-not-run` come from a wrapper observing a kill or a missing binary, and
    a generated plan has neither - so they are absent rather than unreachable
    branches nothing enters. And the zero is read as a POSITIVE zero: `None` means
    this runner does not report a count and must not be mistaken for "nothing ran".

    `mutated` IS THE REFUSED SET AND NOT MERELY THE CHANGED ONE. The real
    `run_status` reads `attributed_mutations`' owned half, because the foreign
    half is the one nothing can attribute; what makes the same list serve both
    here is `_run_plan`, which sets a mutating run's changed paths to the task's
    OWN declared `files` and nothing else. So every path this generator moves is
    owned by construction, and the two readings coincide - which is a property of
    the fixture rather than of the rule, and the day the generator learns to move
    somebody else's file this argument stops holding and the comparison in
    `tests/test_gen_demo_manifest.py` is what will say so.
    """
    if failed:
        return "failed"
    if ran_total == 0:
        return "no-checks"
    if mutated:
        return "gate-mutated"
    return "passed"


def _pre_recorder_phase(manifest):
    """The phase whose work finished BEFORE this plan started recording, or None.

    THE FIXTURE HAS TO BE A MID-FLIGHT ADOPTER OR IT DEMONSTRATES NOTHING. Every
    run below is generated from the plan's own statuses in one pass, so without
    this the earliest run would sit at or before the earliest `completedAt` and
    the boundary would excuse nothing - which is exactly the reason
    `SCHEMA_EXEMPTIONS` held `meta.evidenceSince` back until the surface that
    tells `Before recording` apart from `No evidence` existed. A fixture that
    carried the key and no subject it excused would publish the field without
    publishing the state, which is the same shape of gap the exemption was
    written against.

    THE FIRST PHASE, AND ONLY WHEN IT IS FINISHED AND SOMETHING ELSE RECORDS. A
    plan adopted mid-flight has its earliest work behind the boundary, so the
    first phase is the honest one to hold back - and it is held back only when a
    LATER phase still records, because a fixture with no runs at all would name
    no boundary, stamp no key, and take the records, the pointers and every state
    that depends on them down with it at the small sizes the shape cases use.
    """
    phases = [p for p in (manifest.get("phases") or []) if isinstance(p, dict)]
    recordable = [p for p in phases
                  if p.get("status") in ("done", "in_progress")]
    if len(recordable) < 2 or phases[0].get("status") != "done":
        return None
    return phases[0].get("id")


def _evidence_specs(manifest):
    """`[(scope, ids, identity, result)]` -- every run this fixture tells, the earlier attempts included.

    PURE, AND IT READS NO `testEvidence`. `generate()` derives from it the record
    and pointer each run earns, and the cases call it again on the stamped plan,
    where every pointer exists. A rule that consulted the pointers would hand the
    two callers different answers and put the records out of step with the plan
    they were stamped into - which is the one failure a fixture publishing both
    must not have.

    THE SHAPE OF THE STORY, and it is A's: work that finished passed, the phase
    that finished signs itself off, the task still running shows a gate that
    checked nothing, the stuck task shows a red per attempt, and everything not
    started yet points at no run at all.
    """
    build = ((manifest.get("meta") or {}).get("buildCommands") or {})
    pre_recorder = _pre_recorder_phase(manifest)
    out = []
    for pi, phase in enumerate(manifest.get("phases") or [], start=1):
        pstatus = phase.get("status")
        if pstatus not in ("done", "in_progress"):
            continue
        # The phase that finished before this plan could record anything. Its
        # subjects earn no rows and therefore no pointers, which is what makes
        # `Before recording` a state a reader of the demo can actually see -
        # `pi` is NOT renumbered around it, so the observation slices below land
        # on the same phases they landed on before this existed.
        if phase.get("id") == pre_recorder:
            continue
        head = phase.get("baseRef")
        for ti, task in enumerate(phase.get("tasks") or [], start=1):
            tstatus = task.get("status")
            if tstatus not in ("done", "in_progress", "blocked"):
                continue
            # WHICH GATE is `_manifest_io.gate_entries`' answer, the one the
            # runner the demo imitates resolves by.
            entries, source = _mio.gate_entries(phase, task)
            resolved = [(e, build.get(e, e)) for e in entries]
            gate = _gate_said(source, entries, build)
            if not resolved:
                continue                    # the ungated task: nothing to record
            owns = list(task.get("files") or [])
            ids = {"phaseId": phase.get("id"), "taskId": task.get("id")}
            # The observation slices, in this file's own idiom: a marker that is
            # always on and a marker that is never on are the same marker.
            mutated = owns if (pi + ti) % 4 == 0 else []
            overlap = [] if (pi + ti) % 5 == 0 else list(owns)
            # THE SAME READING THE RECORDER USES, and not a number written here.
            # A generator may only emit rows the recorder could have produced, so
            # `attempts` is read through the one rule rather than defaulted: a
            # task recording nothing gets a row with NO attempt, and a task
            # recording 0 gets no row at all, because it has not run.
            recorded = _mio.recorded_attempt(task)
            if tstatus == "done":
                out.append(("task", ids, _at(task.get("completedAt")), recorded,
                            _run_result(resolved, owns, head,
                                        "%s-done" % ids["taskId"],
                                        mutated=mutated, overlap=overlap, **gate)))
            elif tstatus == "in_progress":
                # NOTHING RAN, AND THE GATE STILL EXITED 0. Nothing printed a path
                # either, so coverage is UNKNOWN rather than empty - the two are
                # different answers and this is where the fixture shows it.
                out.append(("task", ids, _at(task.get("startedAt"), 2), recorded,
                            _run_result(resolved, owns, head,
                                        "%s-live" % ids["taskId"],
                                        zero=True, overlap=None, **gate)))
            else:
                # One row per attempt, because the task records three of them.
                # The plan keeps the newest of a subject's runs and nothing
                # older (`published_rows`), so the pointer names the last
                # attempt - a red one, the stuck task's state.
                for attempt in range(1, (recorded or 0) + 1):
                    out.append(("task", ids, _at(task.get("startedAt"),
                                                 8 * (attempt - 1)), attempt,
                                _run_result(resolved, owns, head,
                                            "%s-a%d" % (ids["taskId"], attempt),
                                            red=resolved[0][0],
                                            overlap=overlap, **gate)))
        # The phase's own declaration through the one normaliser: an all-blank
        # `testGate` runs nothing, so it earns no sign-off run.
        phase_gate = _mio.declared_gate_entries(phase.get("testGate"))
        if pstatus == "done" and phase_gate and phase.get("mergedAt"):
            owns = sorted(set(f for t in (phase.get("tasks") or [])
                              for f in (t.get("files") or [])))
            out.append(("phase", {"phaseId": phase.get("id")},
                        _at(phase.get("mergedAt"), -1), None,
                        _run_result([(e, build.get(e, e))
                                     for e in phase_gate],
                                    owns, phase.get("baseRef"),
                                    "%s-signoff" % (phase.get("id"),),
                                    overlap=owns,
                                    **_gate_said("phase", phase_gate, build))))
    # THE THIRD PLACE'S ONE RUN: `meta.fullGate`, measured at the history's run
    # commit. Resolved the way the runner resolves it, so its steps publish the
    # exact commands `full_status` compares them with.
    run = demo_history(manifest.get("phases") or [])["run"]
    full = _evidence_io.full_gate(manifest)["commands"]
    if run is not None and full:
        out.append((_evidence_io.FULL_SCOPE, {},
                    _at(run["at"], RUN_RECORDED_HOURS), None,
                    _full_run_result(full, run["head"])))
    return out


def _counts_basis(steps):
    """The sentence `run-test-gate.counts_basis` writes for these steps when no
    two of them shared a suite.

    STATED HERE AND CHECKED THERE, for `_status_of`'s reason: loading the
    runner would be an edge `_deps` refuses, so the fixture spells the arms it
    reaches and `tests/test_gen_demo_manifest.py` compares the sentence with the
    real function's. The shared-suite clause is not spelled because no step
    here shares a suite with another.
    """
    if not steps:
        return "no step reported, so there is no count to explain"
    counted = [st for st in steps if st.get("ran") is not None]
    silent = [str(st.get("name")) for st in steps if st.get("ran") is None]
    if not counted:
        return ("no step printed a summary this reader can count (%s), so the "
                "size of this gate is not knowable from its output"
                % (_output.some_of(silent, budget=COUNTS_SAMPLE_BUDGET),))
    if silent:
        return ("%d of %d step(s) printed a summary this reader counted; %s "
                "did not, so this total is a floor and not a size"
                % (len(counted), len(steps),
                   _output.some_of(silent, budget=COUNTS_SAMPLE_BUDGET)))
    return ("counted from each runner's own summary line, over %d step(s)"
            % (len(steps),))


def _full_run_result(resolved, head):
    """`run_gate`'s answer for the fixture's one full run, shaped the way
    `run-test-gate.py --full` shapes it - and whole-making by the rules
    `_evidence_io._full_disqualification` applies, each one met by a
    measurement rather than waived: the verdict read off the steps, a counted
    total with the sentence that explains it, a duration on every step, and a
    dirty-tree observation that was TAKEN and found nothing.

    The coverage question is suppressed, not answered, as the runner does for
    a whole-product run: it declares no files, and "declares nothing" would be
    false about what a full run covers.
    """
    result = _run_result(resolved, [], head, "full-%s" % (head,))
    state = dict(result["testedState"])
    state["dirtyBasis"] = "git described the tree before the run; 0 dirty path(s)"
    result["testedState"] = state
    result["countsBasis"] = _counts_basis(result["steps"])
    result["dirtyOutside"] = []
    result["coverageBasis"] = None
    return result


def evidence_rows(manifest, project):
    """Every recorded run, spelled by the recorder's own writer.

    `project` is the root a path in a row is measured against. Every path this
    fixture declares is repo-relative already, so the answer is the path itself
    whatever root is handed over -- which is why the pointer pass may hand over a
    placeholder and the write pass hands over the directory the fixture lands in.
    Nothing the POINTER caches is a path, so the two passes cannot disagree.
    """
    rows = []
    for scope, ids, ts, attempt, result in _evidence_specs(manifest):
        identity = {"runId": "%s.%s" % (ts, _hex("%s-%s-%s" % (
            scope, ids.get("taskId") or ids.get("phaseId"), attempt), 6)),
            "ts": ts, "via": EVIDENCE_VIA,
            # When the run began: its stamp less the length its steps add up
            # to, so the start and the length a reader meets are one story.
            _evidence_io.STARTED_KEY: _task_timing.stamp_less(
                ts, result.get("durationMs"))}
        if attempt is not None:
            identity["attempt"] = attempt
        published = [st["command"] for st in result["steps"]]
        rows.append(_evidence_io.row_for(project, result, scope, ids, identity,
                                         published=published))
    return rows


def published_rows(manifest, project):
    """The runs this fixture's plan HOLDS, as rows: the newest of each subject
    and the full run - which is every run the plan carries a record of.

    `evidence_rows` is every run the story tells, an earlier attempt of the
    stuck task included; a plan keeps the newest run of a subject and nothing
    older, so a boundary dated from an attempt no record holds would name a run
    the plan cannot resolve, and the recorder's own derivation over what the
    plan holds is the one the fixture must agree with.
    """
    rows = evidence_rows(manifest, project)
    best = _evidence_io.latest_by_subject(rows)
    keep = set(r["runId"] for r in best.values())
    return [r for r in rows
            if r.get("runId") in keep or r.get("scope") == _evidence_io.FULL_SCOPE]


def _stamp_full_run(manifest, rows):
    """Carry the full run as `meta.lastFullRun`, and as `meta.lastMeasuredFullRun`
    when it measured the declared gate; returns the run id, or None for none.

    THE RECORDER'S OWN PAIR: `run_record` over the row, and
    `measured_full_summary` over the same row and the commands it published, as
    `run-test-gate._record_full_run` hands `write_full_record`. A phase holds the
    run too (`phase.fullGateRuns`) where the recorder offers it to every phase it
    can certify; this fixture's one run answers every phase from the record,
    which `read_rows` reads beside the subjects', so a held copy would be the
    same run twice.
    """
    full = [r for r in rows if r.get("scope") == _evidence_io.FULL_SCOPE]
    if not full:
        return None
    row = full[-1]
    published = [st["command"] for st in row["steps"]]
    manifest["meta"][_evidence_io.FULL_RECORD_KEY] = _evidence_io.run_record(row)
    measured = _evidence_io.measured_full_summary(row, published)
    if measured is not None:
        manifest["meta"][_evidence_io.FULL_MEASURED_KEY] = measured
    return row.get("runId")


def _stamp_pointers(manifest, rows):
    """Point every subject at its newest recorded run; returns the ids stamped.

    `latest_by_subject` is the recorder's own rule for which run a pointer names,
    borrowed rather than re-decided: a fixture that pointed at the FIRST of a
    stuck task's attempts would publish a plan that disagrees with what
    `--reconcile` would write the moment anybody ran it.
    """
    best = _evidence_io.latest_by_subject(rows)
    stamped = []
    for phase in (manifest.get("phases") or []):
        row = best.get(("phase", str(phase.get("id"))))
        if row is not None:
            phase.update(_recorded(row))
            stamped.append(phase.get("id"))
        for task in (phase.get("tasks") or []):
            row = best.get(("task", str(task.get("id"))))
            if row is not None:
                task.update(_recorded(row))
                stamped.append(task.get("id"))
    return stamped


def _recorded(row):
    """The two keys `run-test-gate.py --record` writes for the run `row` is:
    the record (`_evidence_io.run_record`) and the pointer derived from it, so
    the fixture's pair is the recorder's pair and cannot name two runs."""
    record = _evidence_io.run_record(row)
    return {_evidence_io.RECORD_KEY: record,
            _evidence_io.POINTER_KEY: _evidence_io.pointer_from_record(record)}


def _stamp_since(manifest, rows):
    """Stamp `meta.evidenceSince` the way the recorder would; returns the block.

    THE RECORDER'S OWN DERIVATION, borrowed rather than re-decided, for the
    reason every row here goes through `_evidence_io.row_for`: the moment and the
    `runId` have to come off the SAME row or the block's own `basis` is false,
    and a fixture that got that wrong would publish provenance pointing at a run
    that did not date anything.

    None WHEN THERE ARE NO ROWS, and then no key is written - which is the
    honest state for a plan that has recorded nothing, and is what the smallest
    fixtures answer. `write_evidence_since` refuses on the same condition and
    says so; here there is nobody to say it to.
    """
    block = _evidence_io.since_from_rows(rows)
    if block is not None:
        manifest["meta"][_evidence_io.SINCE_KEY] = block
    return block


def _stamp_timing(manifest, rows):
    """Give every finished task its `timing` record; returns the ids stamped.

    BUILT BY `_task_timing`, the module every writer of the record uses, so the
    fixture cannot publish a stage shape the validator would grade differently.

    THE GATE STAGE IS READ OFF THE TASK'S OWN NEWEST RUN: its length is that row's
    `durationMs`, it ends at the row's `ts`, and it names the row's `runId` - so
    the stage and the run its pointer names cannot disagree. A finished task with
    no row (the phase before recording began, the one ungraded task) carries the
    writer stage alone, which is the honest state for work no run measured, and
    keeps both shapes on the page.

    The writer stage opens the window and runs a fixed fraction of it, so every
    record leaves part of `firstStartedAt -> completedAt` unattributed: a fixture
    whose stages tiled the window exactly would never show the remainder
    `summarize` exists to report. Only finished tasks carry it - a task still
    running has no window to account for yet.
    """
    best = _evidence_io.latest_by_subject(rows)
    stamped = []
    for phase in (manifest.get("phases") or []):
        for task in (phase.get("tasks") or []):
            started, done = task.get("startedAt"), task.get("completedAt")
            if task.get("status") != "done" or not started or not done:
                continue
            window_ms = int((_epoch(done) - _epoch(started)) * 1000)
            stages = [_task_timing.make_stage(
                "writer", started, window_ms // 3,
                "the writer session's own result (duration_ms)", round=1)]
            row = best.get(("task", str(task.get("id"))))
            if row is not None and isinstance(row.get("durationMs"), int):
                ms = row["durationMs"]
                # Whole seconds before the run's stamp, rounded UP: a stamp
                # carries no fraction, and rounding down would end the stage
                # after the moment its own run was recorded.
                stages.append(_task_timing.make_stage(
                    "gate", _iso(datetime.datetime.strptime(
                        row["ts"], "%Y-%m-%dT%H:%M:%SZ")
                        - datetime.timedelta(seconds=(ms + 999) // 1000)),
                    ms, "the recorded gate run's durationMs",
                    run_id=row.get("runId")))
            timing = _task_timing.first_start({}, started)
            for stage in stages:
                timing = _task_timing.append_stage({"timing": timing}, stage)
            task["timing"] = timing
            stamped.append(task.get("id"))
    return stamped


def write_config(out_dir, manifest):
    """Write `.claude/audit.config.json` pointing at the manifest we just wrote.

    Without this the fixture is unusable by the very surfaces it exists to
    photograph: `manifestPath` defaults to `docs/audit/audit-plan.json`, so the
    control panel opened on this directory reports "No manifest — run /audit:init"
    and the Overview tab renders its empty state. The committed acme example carries
    the same file for the same reason.

    `portability: "off"` because the fixture is a scratch directory that nobody
    clones, and it is true of it rather than convenient: SKILL_POOL names real
    skills that live on somebody's machine and in no repository, so the honest
    grading marks every one of them. A demo covered in "would not survive a clone"
    would be reporting a property of the FIXTURE as if it were a property of the
    product, and the marks would land in a committed artifact this repo diffs
    byte-for-byte against a fresh render.

    `usage.pricing` is `CONFIG_PRICING`, the same acme-style literal table
    `gen-demo-usage.py` then reads beside this file to price the ledger - the
    fix that made a committed ledger stop moving every time the shipped
    `DEFAULT_PRICING` does. `usage.pricingAsOf` is read off `manifest` rather than
    restated as a second literal, so the two can never name different dates for
    the same table - trimmed the same way every other reader of this key
    trims it (`panel/_panel_paths.py`, `panel/_panel_usage.py`,
    `report/_usage_load.py`, `status/audit-status.py`, `usage/audit-usage.py`),
    so a hand-edited manifest's padded or blank date is not this generator's
    own fifth answer to what the OTHER five already agree on.
    """
    cfg_dir = os.path.join(out_dir, ".claude")
    os.makedirs(cfg_dir, exist_ok=True)
    path = os.path.join(cfg_dir, "audit.config.json")
    _as_of_raw = ((manifest.get("meta") or {}).get("usage") or {}).get("pricingAsOf")
    pricing_as_of = (_as_of_raw.strip() or None) if isinstance(_as_of_raw, str) else None
    # Through the plugin's one JSON writer rather than a `json.dump` of its own:
    # a fixture written with a second escaping is a fixture that re-spells itself
    # the first time a real command touches it.
    _load_manifest_io().atomic_write_json(
        path, {"manifestPath": "audit-plan.json", "portability": "off",
               "usage": {"pricingAsOf": pricing_as_of, "pricing": CONFIG_PRICING}},
        indent=2)
    return path


def write_manifest(manifest, out_dir, single_file=False):
    """Write the plan, its config and its git history into `out_dir`.

    Raises ValueError, having written NOTHING, when `history_refusal` refuses the
    directory - asked first, because every write below is one a refusal must not
    leave behind.
    """
    refusal = history_refusal(manifest, out_dir)
    if refusal is not None:
        raise ValueError(refusal)
    mio = _load_manifest_io()
    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "audit-plan.json")
    if single_file:
        flat = dict(manifest)
        flat["meta"] = dict(manifest["meta"])
        flat["meta"]["version"] = 2
        mio.atomic_write_json(index_path, flat, indent=2)
        written = [index_path]
    else:
        written = mio.save_sharded(index_path, manifest)
    written.append(write_config(out_dir, manifest))
    # NO LEDGER BESIDE THEM. The records the pointers name are in the plan files
    # just written, and the release appends no evidence row, so a directory of
    # rows here would be a fixture of a ledger the recorder can no longer produce.
    # A pointer resolving to nothing renders as `Pointer without evidence`, the
    # one state a demo must never show by accident; `generate()` stamps the record
    # beside every pointer, and the cases pin that no pointer dangles.
    # ...AND THE HISTORY THE HEADS NAME, beside them in the same directory,
    # because `meta.gitRoot` is ".". Not listed in `written`: it is a directory
    # of objects, and `main()` names it on a line of its own.
    write_history(manifest, out_dir)
    return written


# --- cli ------------------------------------------------------------------------
def main(argv):
    ap = argparse.ArgumentParser(
        prog="gen-demo-manifest.py",
        description="Generate a deterministic large audit manifest for demos and screenshots.")
    ap.add_argument("out_dir")
    ap.add_argument("--phases", type=int, default=50)
    ap.add_argument("--tasks", type=int, default=20)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--repo", default="demo")
    ap.add_argument("--single-file", action="store_true",
                    help="write one file (meta.version 2) instead of index + shards")
    _claude_home.attach_usage_hint(ap)
    args = ap.parse_args(argv)

    if args.phases < 1 or args.tasks < 1:
        sys.stderr.write("ERROR: --phases and --tasks must be >= 1\n")
        return 2

    manifest = generate(n_phases=args.phases, n_tasks=args.tasks,
                        seed=args.seed, repo=args.repo)
    try:
        written = write_manifest(manifest, args.out_dir,
                                 single_file=args.single_file)
    except ValueError as exc:
        sys.stderr.write("ERROR: %s\n" % (exc,))
        return 2
    n_tasks = sum(len(p["tasks"]) for p in manifest["phases"])
    print("wrote %d phase(s), %d task(s), %d bug(s) to %s"
          % (len(manifest["phases"]), n_tasks, len(manifest["bugs"]), args.out_dir))
    # NAMED RATHER THAN COUNTED OFF THE END OF THE LIST: the config is the one
    # file the plan's own writer does not return, and `write_manifest` appends it
    # last. The shard count comes off the manifest, which is what it is a count OF.
    print("  %s" % (written[-1],))
    if not args.single_file:
        print("  + %d shard(s)" % (len(manifest["phases"]),))
    print("  %s (git history, %s at %s)"
          % (os.path.join(args.out_dir, ".git"), HISTORY_BRANCH,
             demo_history(manifest["phases"])["tip"][:12]))
    return 0


if __name__ == "__main__":
    from _output import safe_stdio  # same dir; sys.path[0] when run as a command
    safe_stdio()
    raise SystemExit(main(sys.argv[1:]))
