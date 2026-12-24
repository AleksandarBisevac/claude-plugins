#!/usr/bin/env python3
"""
The cases for `gen-demo-manifest.py`, moved out of it - the entry-point shape.

Hyphenated, so the file name substitutes underscores and the module comes through
`_loader.load_script`; see `test_migrate_manifest.py` for that rule. `M` is the
module under test.

`_loader` is imported under its own name, the way `gen-demo-manifest.py` itself
imports it, because several cases load OTHER production scripts through it -
`gen-demo-usage.py` for the ledger's author list, `validate-config.py` and
`validate-manifest.py` to run the plugin's real validators over the generated
fixture. Those are loads of modules, not reads of their source; the fixture is
asserted against the same validators a user's manifest meets.

Every path is either under one `tempfile.mkdtemp()`, removed in `finally`, or
resolved by `_loader` from `scripts/`. Nothing is derived from this file's location.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import PLUGIN_ROOT, REPO_ROOT, safe_stdio  # noqa: E402
import _evidence_view                              # noqa: E402
import _json_schema                                # noqa: E402  (the repo's reader of the published schema)
import _loader                                     # noqa: E402
import _manifest_vocab                             # noqa: E402
import _priority                                   # noqa: E402
import _report_html                                # noqa: E402

M = _loader.load_script("gen-demo-manifest.py", root=_harness.DEMO_DIR, modname="gen_demo_manifest")

# Identifiers that could reach the machine the generator runs on, the account
# running it, the clock, or a random id. A lease carries no host, so none of its
# values may come from the first of those, and the generator's own docstring claims
# the third ("no wall-clock"); neither was a checkable property before this.
_BANNED_MODULES = ("socket", "uuid", "platform", "getpass", "pwd", "time",
                   "subprocess")
_BANNED_NAMES = ("gethostname", "getfqdn", "gethostbyname", "uname", "getlogin",
                 "getuser", "environ", "getenv", "now", "utcnow", "today")


# --- source scanner -----------------------------------------------------------
def _machine_reads(src):
    """Sorted identifiers in `src` that reach the machine, the account or the clock.

    AST, and the parser is doing two things a substring scan cannot. The banned
    words have to be SPELLABLE in the comments and docstrings that explain why they
    are banned, and a text scan finds them there; and `datetime.timedelta` contains
    the substring `time.time`, so a text scan reports the fixture's own arithmetic
    as a wall-clock read. Both were measured on this file before this function
    replaced the grep that produced them.

    WHAT IT CANNOT SEE, and the direction is the same for every item — it
    UNDER-counts, so a clean result means "none of the known spellings", never "no
    machine read":

      * a name assembled at runtime (`getattr(os, "envi" + "ron")`) - nothing
        static reads that;
      * an identity source whose spelling is in neither tuple;
      * a read performed by a module this file imports rather than by this file -
        the scan takes one source text, and `_loader`, `_output` and `_demo_cast`
        are not it;
      * a value read out of a FILE the generator opens, which is not an identifier
        at all.
    """
    hits = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in _BANNED_MODULES:
                    hits.add(root)
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _BANNED_MODULES:
                hits.add(root)
        elif isinstance(node, ast.Attribute):
            if node.attr in _BANNED_NAMES:
                hits.add(node.attr)
        elif isinstance(node, ast.Name):
            if node.id in _BANNED_NAMES:
                hits.add(node.id)
    return sorted(hits)


def _cli_claim_options(src):
    """Sorted `add_argument` option strings in `src` that mention a claim.

    The lease has no argv path on purpose, and that absence is what keeps `docs/`
    claim-free structurally rather than by anyone remembering. Read from the AST so
    the reason can say the word.

    WHAT IT CANNOT SEE, under-counting in every case: an option that does not spell
    "claim" (`--lease`, `--live`), an option string built by concatenation, and any
    route to a lease that is not an `add_argument` at all. The behavioural case at
    the end of this suite covers the last of those for the command AS IT STANDS by
    loading what `main()` wrote; neither case can cover a caller reaching
    `generate(with_claim=True)` from Python by hand, and nothing in the tree
    compares the committed `docs/demo-large.html` to a fresh render byte for byte
    (CI asserts its CONTENT, deliberately, because the render stamps a wall-clock).
    So a lease could still reach a published page by that route, and this suite
    would stay green - which is the honest shape of the guarantee.
    """
    out = set()
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node.func, "attr", None) != "add_argument":
            continue
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if "claim" in arg.value.lower():
                    out.add(arg.value)
    return sorted(out)


# --- gate scope ---------------------------------------------------------------
# The flag the fixture's phase gates narrow with. Spelled here rather than read off
# `M.PHASE_GATE_COMMAND`, which is the point: taking it from the generator would
# make the reader below agree with the generator by construction, and a comparison
# whose two sides came from one place cannot go red.
_PROJECT_FLAG = "--selectProjects"


def _covered_prefixes(manifest, phase):
    """`(prefixes, unreadable)` - what this phase's TEST entries prove, off the plan.

    INDEPENDENT OF HOW THE GENERATOR BUILT IT, which is the only way this can go
    red for the right reason. `generate()` writes `test:<area>` straight from the
    phase's own `area` tag; this walks the other chain - the entry, through
    `meta.buildCommands`, to the project flag, through the `meta.areas` registry,
    to a root, to a path prefix - so a phase gate pointed at the wrong area's
    project, or narrowed to one task's paths, arrives here as a scope that covers
    nothing rather than as a match.

    ONLY THE TEST-FAMILY ENTRIES ARE MEASURED, and skipping the others is what
    keeps the answer from being vacuous: `yarn lint` carries neither a path nor a
    selector, so a rule reading "no selector means the whole tree" over every entry
    would let the lint step alone prove coverage for a phase whose test entry had
    been deleted.

    AN ENTRY THIS CANNOT READ IS RETURNED, NEVER DROPPED. A gate whose scope is
    unknown is a finding of its own, and an empty `unreadable` is half the claim -
    filtering it away would let a phase gate whose spelling nobody recognises read
    as a phase with nothing to answer for.
    """
    meta = manifest.get("meta") or {}
    build = meta.get("buildCommands") or {}
    areas = meta.get("areas") or {}
    wide = build.get("test") or ""
    prefixes, unreadable = [], []
    for entry in (phase.get("testGate") or []):
        command = build.get(entry, entry)
        if not wide or not command.startswith(wide):
            continue                        # not a test-family entry
        rest = command[len(wide):].split()
        if not rest:
            prefixes.append("")             # the whole tree
            continue
        if len(rest) != 2 or rest[0] != _PROJECT_FLAG:
            unreadable.append(entry)
            continue
        root = (areas.get(rest[1]) or {}).get("root")
        if not root:
            unreadable.append(entry)
            continue
        prefixes.append(root.rstrip("/") + "/")
    return prefixes, unreadable


# --- the screenshot tool's panel boot wait ------------------------------------
# The tab strip is static markup in panel.html, so waiting for `.tab` proves the
# page parsed and nothing about whether boot() has adopted /api/state and
# /api/registry yet. The panel preconditions read `STATE.viewer` and `REG.skills`
# right after that wait; read too early they see `null` and an empty registry and
# report a foreign identity and every manifest skill as undeclared, when
# neither is true.
_TAB_WAIT = "waitForSelector('.tab'"
_BOOT_WAIT = "await waitForPanelBoot("


def _tab_waits_without_boot(src):
    """Line numbers of every static-tab wait NOT followed by the boot wait.

    The next statement is what is read: blank lines and `//` comments between the
    two are skipped, anything else there is a read that could land before boot."""
    lines = src.splitlines()
    bare = []
    for i, line in enumerate(lines):
        if _TAB_WAIT not in line or line.strip().startswith(("//", "*")):
            continue
        following = [ln.strip() for ln in lines[i + 1:]
                     if ln.strip() and not ln.strip().startswith("//")]
        if not following or not following[0].startswith(_BOOT_WAIT):
            bare.append(i + 1)
    return bare


def _boot_wait_cases(check):
    check("bw1 the boot-wait scanner flags a static-tab wait followed by a "
          "fixed sleep, and passes one followed by the boot wait or named in a "
          "comment",
          _tab_waits_without_boot(
              "await p.waitForSelector('.tab', { timeout: 1 });\n"
              "await p.waitForTimeout(400);\n") == [1]
          and _tab_waits_without_boot(
              "await p.waitForSelector('.tab', { timeout: 1 });\n"
              "// why\n\n"
              "await waitForPanelBoot(p, 'x');\n") == []
          and _tab_waits_without_boot(
              "// a comment naming waitForSelector('.tab') is not a wait\n")
          == [])
    src = open(os.path.join(REPO_ROOT, "tools", "capture-screenshots.mjs"),
               encoding="utf-8").read()
    waits = src.count(_TAB_WAIT)
    bare = _tab_waits_without_boot(src)
    check("bw2 every panel page the screenshot tool opens waits for boot() to "
          "adopt the server's state before it reads STATE or REG - a static-tab "
          "wait plus a fixed sleep let the identity and skills preconditions "
          "read the page's initial null and empty registry on a loaded machine "
          "(%d static-tab wait(s), bare at lines %r)" % (waits, bare),
          waits > 0 and bare == [])
    body = src[src.find("async function waitForPanelBoot("):]
    body = body[:body.find("\n}\n")]
    check("bw3 ...and the boot wait asks for what boot() delivers - the "
          "server's state adopted and the Settings view rendered from it - "
          "rather than for more time",
          "STATE" in body and "#guards" in body
          and "waitForTimeout" not in body)


# --- cases --------------------------------------------------------------------
def _cases(check):
    m = M.generate(n_phases=12, n_tasks=6, seed=11)

    # determinism
    a = json.dumps(M.generate(n_phases=9, n_tasks=4, seed=11), sort_keys=True)
    b = json.dumps(M.generate(n_phases=9, n_tasks=4, seed=11), sort_keys=True)
    check("deterministic: two runs are byte-identical", a == b)
    check("seed changes the output",
          a != json.dumps(M.generate(n_phases=9, n_tasks=4, seed=12),
                          sort_keys=True))

    # shape
    check("phase count honoured", len(m["phases"]) == 12)
    check("task count honoured", all(len(p["tasks"]) == 6 for p in m["phases"]))
    ids = [p["id"] for p in m["phases"]]
    check("phase ids unique", len(ids) == len(set(ids)))
    tids = [t["id"] for p in m["phases"] for t in p["tasks"]]
    check("task ids unique", len(tids) == len(set(tids)))

    # A REVIEW'S FINDINGS IN BOTH SHAPES: one resolved - its fixTask a task of
    # the same phase and its commit that task's own - and one still open. A
    # fixture carrying only one shape documents only one.
    _rv = [(p, f) for p in m["phases"]
           for f in ((p.get("review") or {}).get("findings") or [])]
    _tasks = dict((t["id"], t) for p in m["phases"] for t in p["tasks"])
    _resolved = [(p, f) for p, f in _rv if f.get("fixTask")]
    _open = [(p, f) for p, f in _rv if not f.get("fixTask")]
    check("the demo's review findings carry a RESOLVED one - fixTask a task of its "
          "own phase, commit that task's recorded commit - and an unresolved one "
          "with neither field: %d resolved, %d open" % (len(_resolved), len(_open)),
          _resolved != [] and _open != []
          and all(f["fixTask"] in [t["id"] for t in p["tasks"]]
                  and f.get("commit") == _tasks[f["fixTask"]].get("commit")
                  and f.get("commit")
                  and f.get("resolution", "").startswith(
                      "fixed in %s (%s)" % (f["fixTask"], f["commit"][:12]))
                  for p, f in _resolved)
          and all("commit" not in f for _p, f in _open))

    # every status represented — the whole point of the fixture
    pst = {p["status"] for p in m["phases"]}
    check("all four phase statuses present",
          pst == {"done", "in_progress", "blocked", "pending"}, sorted(pst))
    tst = {t["status"] for p in m["phases"] for t in p["tasks"]}
    check("all four task statuses present",
          tst == {"done", "in_progress", "blocked", "pending"}, sorted(tst))
    check("exactly one in_progress phase",
          sum(1 for p in m["phases"] if p["status"] == "in_progress") == 1)

    # THE PIN. A plan pinning no phase renders no Sort select, so a fixture with
    # none left that control out of every committed page the browser gate
    # measures. It sits on the running phase so the pin reorders no ready work:
    # among the phases with anything left to do, execution order is the order
    # they were written in.
    pinned = [(p["id"], p["status"], p["priority"]) for p in m["phases"] if "priority" in p]
    check("pin1 exactly one phase is pinned, at tier 1, and it is the phase in "
          "progress - so the report draws its Sort select",
          [(s, t) for _i, s, t in pinned] == [("in_progress", 1)]
          and _report_html.any_phase_pinned(m), repr(pinned))
    _live = [p["id"] for p in m["phases"] if p["status"] != "done"]
    _ran = [p["id"] for p in _priority.order(m["phases"]) if p["status"] != "done"]
    check("pin2 ...and the pin moves no phase with work left: their execution order "
          "is their written order", _ran == _live, repr((_ran[:4], _live[:4])))

    # the constraint naive randomisation gets wrong
    bad = [p["id"] for p in m["phases"] if p["status"] == "done"
           and any(t["status"] != "done" for t in p["tasks"])]
    check("no done phase holds an unfinished task", not bad, bad)

    # done tasks carry the evidence the report renders
    done = [t for p in m["phases"] for t in p["tasks"] if t["status"] == "done"]
    check("done tasks have commit + completedAt",
          all(t.get("commit") and t.get("completedAt") for t in done))
    check("done tasks have a startedAt for the ledger generator to fill",
          all(t.get("startedAt") for t in done))

    # referential integrity
    fi = m["fileIndex"]
    check("fileIndex is bidirectional",
          all(t["id"] in fi.get(t["files"][0], [])
              for p in m["phases"] for t in p["tasks"]))
    linked = [b for b in m["bugs"] if b.get("taskId")]
    check("two reciprocal bug<->task links exist - the live one and the fixed "
          "one, which are closed by different rules", len(linked) == 2)
    unpaired = [b["id"] for b in linked
                if not [t for p in m["phases"] for t in p["tasks"]
                        if t["id"] == b["taskId"] and t.get("bugId") == b["id"]]]
    check("every linked task points back at its bug: %r" % (unpaired,),
          bool(linked) and unpaired == [])
    bst = {b["status"] for b in m["bugs"]}
    # The vocabulary, asked of the vocabulary. The literal set that stood here
    # named four of the five states and read as complete, so the fixture could
    # skip `fixed` — the only terminal state carrying evidence (`fixedIn`) —
    # and this case agreed with it.
    vocab = _loader.load_script("_manifest_vocab.py",
                                modname="manifest_vocab_demo_bugs")
    check("the bug lifecycle covers every state _manifest_vocab.BUG_STATUS "
          "defines, not a literal list that can fall behind it",
          bst == set(vocab.BUG_STATUS),
          "fixture=%r vocab=%r" % (sorted(bst), sorted(vocab.BUG_STATUS)))
    fixed = [b for b in m["bugs"] if b.get("status") == "fixed"]
    check("...and a fixed bug carries the commit that closed it, taken from the "
          "task it links to rather than invented",
          bool(fixed) and all(
              b.get("fixedIn")
              and b["fixedIn"] == ({t["id"]: t for p in m["phases"]
                                    for t in p["tasks"]}
                                   .get(b.get("taskId"), {})).get("commit")
              for b in fixed),
          repr([(b["id"], b.get("fixedIn")) for b in fixed]))

    # surfaces that need both states
    check("some tasks have skills and some do not",
          any("skills" in t for p in m["phases"] for t in p["tasks"])
          and any("skills" not in t for p in m["phases"] for t in p["tasks"]))
    # v0.37 B1: the fixture shows all three skill states - a list, the absent
    # key ("unconsidered"), and exactly one explicit null (the opt-out), so the
    # panel's opted-out chip and the needs-skills distinction have a live
    # subject in the committed screenshots.
    check("exactly one task is explicitly opted out of skills (null)",
          sum(1 for p in m["phases"] for t in p["tasks"]
              if "skills" in t and t["skills"] is None) == 1)
    check("every area declares a default skill, so the unresolved-skills "
          "advisory stays silent on a fixture meant to validate quietly",
          all(isinstance(v.get("skills"), list) and v["skills"]
              for v in m["meta"]["areas"].values()))
    # The review-skill chain is only observable if every level of it is present:
    # `phase.reviewSkill ?? areas[tag].reviewSkill ?? meta.reviewSkill`, plus the
    # explicit null that STOPS the fallback rather than deferring to it. Asked
    # through the product's own resolver, so this reads the rule rather than
    # restating it.
    areas_lib = _loader.load_script("_areas.py", modname="areas_demo_review")
    resolved = [areas_lib.resolve_review_skill(m, p) for p in m["phases"]]
    # Sources of a NAMED reviewer, not of any answer. Measured: the set of raw
    # sources was satisfied by the explicit null alone, so deleting every
    # phase-level override left this green - the case was reading the null as
    # proof that phases can override, which is the opposite of what it says.
    named_sources = {src for skill, src in resolved if skill}
    check("the demo exercises every level of the review-skill chain with a NAMED "
          "reviewer - phase override, area default and meta fallback",
          {"phase", "meta"} <= named_sources
          and any(str(s).startswith("area ") for s in named_sources),
          sorted(named_sources))
    check("...including the explicit null, which is the answer 'tests sign this "
          "one off' and not a missing value",
          any(skill is None and "reviewSkill" in p
              for (skill, _src), p in zip(resolved, m["phases"])))

    # `tests.add` and `tests.expectRedFirst` are one contract in two keys: the
    # same sentence in `add` means "must fail first" under tdd and "written after
    # the fix" under regression, and `expectRedFirst` is what says which.
    # `audit-task.py` writes `expectRedFirst = mode == "tdd"`; a fixture that
    # disagreed would document the opposite of what the product does. Presence
    # alone does not catch that - measured, by setting it to a constant False.
    _tests = [(t["id"], t["tests"]) for p in m["phases"] for t in p["tasks"]]
    _mismatched = [tid for tid, ts in _tests
                   if ts.get("expectRedFirst") != (ts.get("mode") == "tdd")]
    check("expectRedFirst agrees with the test mode on every task, the way "
          "/audit:task add writes the pair: %r" % (_mismatched[:5],),
          bool(_tests) and _mismatched == [])
    check("...and both values of expectRedFirst occur, so the pairing is "
          "observed rather than satisfied by one constant",
          {ts.get("expectRedFirst") for _tid, ts in _tests} == {True, False})
    # --- a task gate and a phase gate are two questions ---------------------
    # A PHASE gate asks whether the repository is still whole and runs once, over
    # everything the phase's tasks touched together. A TASK gate asks whether ONE
    # diff did what it was asked to and runs on every attempt. `/audit:init` gave
    # every task the wide entry, so a plan running two phases at once asked for a
    # whole worker fan-out per task; on a suite that boots a database per worker
    # the machine ran out of cores and gates went red for reasons no diff
    # explained. Nothing guessed wrong - the plan asked for it, which is why the
    # repair is in what a generated plan SAYS and why it is checkable here.
    #
    # The derivation is called DIRECTLY first. Every file this generator invents
    # sits under a registered area root, so the "cannot narrow" arm has no subject
    # in the plan above - and a conditional whose other arm nothing reads is the
    # half of this rule that would ship unproven.
    _roots = ["src/web"]
    _narrow = M._task_gate("done", ["src/web/rates.ts"], _roots)
    check("a task file under a registered root is narrowed with the runner's own "
          "source-to-test mode and names that file: %r" % (_narrow,),
          _narrow == [M.TASK_GATE_COMMAND % "src/web/rates.ts"])
    _live = M._task_gate("in_progress", ["src/web/rates.ts"], _roots)
    check("...and a task still moving adds the counted runner, scoped to the same "
          "paths: %r" % (_live,),
          _live == [M.TASK_GATE_COMMAND % "src/web/rates.ts",
                    M.TASK_COUNTED_COMMAND % "src/web/rates.ts"])
    # THE SECOND DIRECTION, and the one a reader cuts as vacuous: a derivation
    # that ALWAYS narrows is as wrong as one that never does, because a gate
    # narrowed on a resemblance trades a false red for a false green and only one
    # of those gets noticed.
    _wide_arm = M._task_gate("done", ["ops/deploy.yaml"], _roots)
    check("a file under NO registered root keeps the WIDE entry - there is "
          "nothing to narrow by, and the honest default is the wide gate: %r"
          % (_wide_arm,),
          _wide_arm == [M.TASK_GATE_KEY])
    _wide_live = M._task_gate("blocked", ["ops/deploy.yaml"], _roots)
    check("...and the wide arm still declares the counted runner, so the honest "
          "default is a gate and not an absence: %r" % (_wide_live,),
          _wide_live == [M.TASK_GATE_KEY, M.COUNTED_KEY])
    # A root is a PATH boundary, not a string prefix. `src/website/` is not inside
    # `src/web/`, and this fixture value is chosen because it is the one that tells
    # `startswith(root + "/")` apart from `startswith(root)`.
    _sibling = M._task_gate("done", ["src/website/rates.ts"], _roots)
    check("a directory that merely begins with a root's NAME is not inside it, so "
          "it narrows to nothing and takes the wide entry: %r" % (_sibling,),
          _sibling == [M.TASK_GATE_KEY])

    # ...and now the plan the generator actually publishes.
    _graded = [(p, t) for p in m["phases"] for t in p["tasks"]
               if (t["tests"].get("gate") or [])]
    _wide_cmd = m["meta"]["buildCommands"]["test"]
    _unnarrowed = sorted(t["id"] for _p, t in _graded
                         for e in t["tests"]["gate"]
                         if e in (M.TASK_GATE_KEY, _wide_cmd))
    check("no task in the generated plan is gated by the whole suite - the "
          "default that put the full suite on every task is the fault this "
          "fixture must not publish: %r" % (_unnarrowed[:5],),
          bool(_graded) and _unnarrowed == [])
    _unscoped = sorted((t["id"], e) for _p, t in _graded
                       for e in t["tests"]["gate"]
                       if not all(f in e for f in t["files"]))
    check("...and every entry of a task's gate names every file that task "
          "touches, so a gate cannot have been narrowed to nothing: %r"
          % (_unscoped[:5],),
          bool(_graded) and _unscoped == [])
    _counted = sorted((t["id"], e) for _p, t in _graded
                      for e in t["tests"]["gate"] if "pre-commit" in e)
    _counted_wide = sorted(tid for tid, e in _counted if e == M.COUNTED_KEY)
    check("the counted runner is still declared and is scoped too - `no-checks` "
          "has to stay reachable, and a counted gate left repo-wide would have "
          "kept the same fault one runner along: %r" % (_counted_wide,),
          bool(_counted) and _counted_wide == [])

    # THE INVARIANT THAT MATTERS MORE. Gate coverage is a hard requirement at the
    # PHASE, and a case watching only the task side would be satisfied by a task
    # gate narrowed to nothing. So this asks the other question: does the phase's
    # own gate still prove every file every task under it touched?
    _uncovered, _unreadable, _by_selector = [], [], []
    for _p in m["phases"]:
        if not _p.get("testGate"):
            continue
        _pref, _bad = _covered_prefixes(m, _p)
        _unreadable.extend((_p["id"], e) for e in _bad)
        if any(_pref):
            _by_selector.append(_p["id"])
        for _t in _p["tasks"]:
            _uncovered.extend((_t["id"], f) for f in _t["files"]
                              if not any(f.startswith(x) for x in _pref))
    check("every phase gate still proves every file every task under it touches - "
          "narrowing a TASK's gate does not narrow the PHASE's, which is the "
          "requirement init.md calls hard: %r" % (_uncovered[:5],),
          bool(m["phases"]) and _uncovered == [])
    check("...and every test-family entry of every phase gate resolves to a scope "
          "this reader can measure, so an unrecognised spelling is a finding "
          "rather than a phase with nothing to answer for: %r" % (_unreadable[:5],),
          _unreadable == [])
    check("...and the coverage above is not vacuous: some phase earns it through a "
          "project SELECTOR resolved via meta.areas, not through a wide entry that "
          "covers everything by default: %r" % (_by_selector[:3],),
          bool(_by_selector))
    # `_covered_prefixes` FAILS LOUD, and this is the arm the plan above cannot
    # show: with every phase gate readable, `_unreadable == []` is green whether
    # the reader reports an unrecognised spelling or silently drops it. So ask the
    # reader directly, with scopes it can and cannot resolve.
    _probe = {"meta": {"buildCommands": {"test": "yarn test"},
                       "areas": {"web": {"root": "src/web"}}}}
    _read = _covered_prefixes(_probe,
                              {"testGate": ["yarn test --selectProjects web"]})
    check("the coverage reader resolves a project selector through meta.areas to "
          "the registered root's path prefix: %r" % (_read,),
          _read == (["src/web/"], []))
    _unknown = _covered_prefixes(_probe, {"testGate": ["yarn test --shard 1/4"]})
    check("...and a test entry whose scope it cannot read is REPORTED, never "
          "dropped and never taken for the whole tree - a spelling nobody "
          "recognised must not pass for a phase with nothing to answer for: %r"
          % (_unknown,),
          _unknown == ([], ["yarn test --shard 1/4"]))
    _ghost = _covered_prefixes(
        _probe, {"testGate": ["yarn test --selectProjects ghost"]})
    check("...and so is a selector naming a project no meta.areas entry "
          "registers, which is a scope with no root to measure rather than a "
          "root of nothing: %r" % (_ghost,),
          _ghost == ([], ["yarn test --selectProjects ghost"]))

    _phase_narrowed = sorted((_p["id"], e) for _p in m["phases"]
                             for e in (_p.get("testGate") or [])
                             for _t in _p["tasks"] for f in _t["files"] if f in e)
    check("no phase gate entry names an individual task's file - narrowing "
          "EVERYTHING is the other way this rule breaks, and it destroys the one "
          "gate that can see an interaction no single task could: %r"
          % (_phase_narrowed[:5],),
          _phase_narrowed == [])

    # Every reviewer the fixture names must be a name the screenshot fixture's
    # HOME declares, which is `SKILL_POOL` (tools/capture-screenshots.mjs
    # BIG_USER_SKILLS). A reviewer outside the pool draws "discovery knows no
    # such skill" across the committed panel shots - a defect the fixture would
    # have invented for itself.
    named = {p["reviewSkill"] for p in m["phases"]
             if p.get("reviewSkill")} | {m["meta"]["reviewSkill"]} | {
        a["reviewSkill"] for a in m["meta"]["areas"].values()
        if a.get("reviewSkill")}
    outside = sorted(named - set(M.SKILL_POOL))
    check("every reviewSkill the fixture spells is in SKILL_POOL, the set the "
          "screenshot fixture's HOME declares: %r" % (outside,),
          bool(named) and outside == [])

    budgets = [p.get("budgetUSD") for p in m["phases"] if p.get("budgetUSD")]
    check("some phases carry a budget and some do not",
          budgets and len(budgets) < len(m["phases"]))
    check("every budget is a positive number",
          all(isinstance(b, (int, float)) and not isinstance(b, bool) and b > 0
              for b in budgets))
    check("a phase is gated behind another",
          any(p.get("blockedBy") for p in m["phases"]))
    check("area tags present", all(p.get("area") for p in m["phases"]))
    # v0.34: the registry, with advisory owners. Owners are gen-demo-usage.py's
    # own ledger authors — read from that script, never restated — so the panel's
    # person header shows a real "owns:" line and doctor's owner-vs-ledger join
    # has a true match. One area stays ownerless: the no-owner case must render.
    used_tags = {p["area"] for p in m["phases"]}
    reg = m["meta"].get("areas") or {}
    ledger_authors = set(_loader.load_script("gen-demo-usage.py", root=_harness.DEMO_DIR, modname="gen_demo_usage").DEFAULT_AUTHORS)
    reg_owners = {k: v.get("owner") for k, v in reg.items() if "owner" in v}
    check("meta.areas registers every tag the phases use",
          used_tags <= set(reg), sorted(used_tags - set(reg)))
    check("advisory owners are the ledger's own authors, on some areas "
          "but not all",
          bool(reg_owners) and set(reg_owners.values()) <= ledger_authors
          and len(reg_owners) < len(reg), repr(reg_owners))

    # no wall-clock leaked in
    check("timestamps derive from the fixed base (no wall-clock)",
          m["meta"]["createdISO"] == "2026-04-01T09:00:00Z")

    # The date printed beside a dollar figure is a CLAIM, and its basis is the
    # rate table the figure was priced from. The fixture declares its own frozen
    # table (`CONFIG_PRICING`, written into its config), so the date it prints is
    # that table's own, `CONFIG_PRICING_AS_OF` - never the shipped table's, which
    # moves whenever the shipped rates are corrected while the demo's figures do
    # not. Measured before the first version of this case existed: setting the
    # literal to "2019-01-01" left every suite in the tree green, with the demo
    # page dating its costs years off the table that produced them.
    demo_as_of = (m["meta"].get("usage") or {}).get("pricingAsOf")
    check("the demo dates its rates to its OWN declared table's date - the "
          "frozen CONFIG_PRICING is what prices it, so any other date prints a "
          "basis the numbers did not come from",
          isinstance(M.CONFIG_PRICING_AS_OF, str)
          and bool(M.CONFIG_PRICING_AS_OF.strip())
          and demo_as_of == M.CONFIG_PRICING_AS_OF,
          "demo=%r declared table=%r" % (demo_as_of, M.CONFIG_PRICING_AS_OF))

    # --- schema coverage -----------------------------------------------------
    # The fixture is what the project SHOWS, so a schema field it never carries
    # is a feature nobody sees working. Measured before this existed: 129 fields
    # defined, 75 carried, 54 missing - and nothing in the tree could say so.
    # The field set comes out of the schema FILE, so a field added there tomorrow
    # arrives here as a gap rather than passing forever.
    schema = M.load_schema()
    cov = M.schema_coverage(m, schema)
    # Vacuity first, and it is not ceremony: every case below is a set
    # comparison, and all of them pass over an empty schema. A filter that
    # narrowed to nothing would read as "all clear".
    check("the coverage lint reads a schema that actually declares fields - "
          "an empty field set makes every case below vacuously green",
          len(cov["defined"]) > 100, len(cov["defined"]))
    check("...and it observes the fixture rather than the schema twice over",
          len(cov["covered"]) > 100,
          "covered=%d of %d" % (len(cov["covered"]), len(cov["defined"])))
    check("every schema field the demo fixture does not carry has an explicit, "
          "reasoned exemption in gen-demo-manifest.SCHEMA_EXEMPTIONS: %r"
          % (cov["gaps"],), cov["gaps"] == [])
    check("...and no exemption is stale - one naming a field the schema dropped, "
          "or one the fixture now carries, is a reason nobody pays: %r"
          % (cov["stale"],), cov["stale"] == [])
    _mute = sorted(k for k, v in M.SCHEMA_EXEMPTIONS.items()
                   if not (isinstance(v, str) and len(v.strip()) >= 40))
    check("every exemption states a reason, not a shrug: %r" % (_mute,),
          bool(M.SCHEMA_EXEMPTIONS) and _mute == [])
    # The property that makes the lint worth having, asked directly: a field
    # ADDED to the schema must arrive as a gap. Asked with a doctored copy of
    # the real schema rather than by editing the file, because the claim is
    # about the derivation being live - a lint built from a snapshot of today's
    # fields would pass this suite for ever while the schema moved underneath it.
    _grown = json.loads(json.dumps(schema))
    _grown["$defs"]["phase"]["properties"]["hypotheticalNewField"] = {"type": "string"}
    _grown_gaps = M.schema_coverage(m, _grown)["gaps"]
    # Stated as a DIFFERENCE rather than as an equality against the whole gap
    # list: an equality here goes red for every unrelated gap as well, which
    # makes it a second copy of the case above instead of an independent one.
    check("a field added to the schema arrives as an unexplained gap - the field "
          "set is read from the schema, not snapshotted",
          sorted(set(_grown_gaps) - set(cov["gaps"]))
          == ["phase.hypotheticalNewField"], repr(_grown_gaps[:4]))
    # ...and the mirror: a field REMOVED from the schema must strand its
    # exemption rather than leaving a reason nobody reads.
    _shrunk = json.loads(json.dumps(schema))
    del _shrunk["$defs"]["phase"]["properties"]["reviewFindings"]
    check("a field dropped from the schema strands its exemption",
          "phase.reviewFindings" in M.schema_coverage(m, _shrunk)["stale"],
          repr(M.schema_coverage(m, _shrunk)["stale"]))

    # The pair `/audit:task amend` writes - `task.supersededBy` on the cancelled
    # task, `task.replaces` on its successor. The demo plan holds no amended task,
    # so each is an exemption with a reason naming the verb, never a gap.
    _amend_pair = ["task.replaces", "task.supersededBy"]
    check("the schema declares the amend pair, the fixture carries neither, and "
          "each is exempt with a reason that names the verb that writes it: %r"
          % (_amend_pair,),
          all(k in cov["defined"] and k not in cov["covered"]
              and k not in cov["gaps"]
              and "/audit:task amend" in M.SCHEMA_EXEMPTIONS.get(k, "")
              for k in _amend_pair))
    # The twin on a near input: once a task of the fixture DOES carry one of the
    # pair, that one's exemption is stale and the other's still stands.
    _amended = json.loads(json.dumps(m))
    _amended["phases"][0]["tasks"][0]["supersededBy"] = "P1.99"
    _amended_stale = M.schema_coverage(_amended, schema)["stale"]
    check("a fixture task carrying `supersededBy` strands that exemption alone, "
          "and `replaces` stays exempt: %r" % (_amended_stale,),
          "task.supersededBy" in _amended_stale
          and "task.replaces" not in _amended_stale)

    # A parked proposal's `payload` is a whole phase, `$ref`s and all, so a walk
    # that ENTERED it would let a phase nobody runs answer for the live plan.
    # Measured before OPAQUE_FIELDS existed: deleting `tests.add` from every live
    # task left the lint green, because the payload still carried one. Asked on a
    # copy, because the claim is about the walk rather than today's fixture.
    _hollow = json.loads(json.dumps(m))
    for _p in _hollow["phases"]:
        for _t in _p["tasks"]:
            (_t.get("tests") or {}).pop("add", None)
    check("a parked proposal's payload does not answer for the live plan - the "
          "walk records `proposal.payload` and does not enter it",
          "tests.add" in M.schema_coverage(_hollow, schema)["gaps"],
          repr(M.schema_coverage(_hollow, schema)["gaps"][:4]))
    _payload_tasks = [_t for _x in _hollow["proposals"]
                      for _t in (((_x.get("payload") or {}).get("phase") or {})
                                 .get("tasks") or [])]
    check("...and the payload still carries the field that was stripped, so the "
          "case above is about the walk and not about an empty payload",
          bool(_payload_tasks)
          and any("add" in (_t.get("tests") or {}) for _t in _payload_tasks))

    # The owner rule, asserted from the other side: an inline object's keys
    # (meta.ado's `organization`, meta.usage's `showCost`) belong to no named
    # def, and attributing them to the parent would report coverage of `meta`
    # fields the schema never declared.
    _stray = sorted(M.manifest_fields(m, schema) - set(cov["defined"]))
    check("the walker attributes nothing the schema does not declare - inline "
          "objects contribute no fields to their parent: %r" % (_stray,),
          _stray == [])

    # --- the lease, and the exemption that holds it back ------------------------
    # `phase.claim` and its fields are the one region SCHEMA_EXEMPTIONS holds
    # back on POLICY: the default output is rendered into committed artifacts,
    # so a lease there publishes a demo permanently held by a session that does
    # not exist. That reason is
    # about publishing, and nothing showed it was about publishing rather than
    # about the generator being unable to produce a claim at all - while
    # `_manifest_phases._check_claim` had no fixture that reached it: its first
    # statement is `if "claim" not in phase: return`, so the validator's walk
    # over this fixture entered and returned on every phase at every size.
    #
    # `claim.host` IS THE ONE CLAIM FIELD NO LEASE CARRIES, because no claim the
    # plugin writes carries it (the shard is committed). So the lease covers the
    # exemptions for the fields it HAS, and `_unwritten` is read off the lease
    # rather than listed, with the host asserted to be the whole of it.
    _claim_exempt = sorted(k for k in M.SCHEMA_EXEMPTIONS
                           if k == "phase.claim" or k.startswith("claim."))
    _claimed = M.generate(n_phases=12, n_tasks=6, seed=11, with_claim=True)
    _claim_cov = M.schema_coverage(_claimed, schema)
    _newly = sorted(set(_claim_cov["covered"]) - set(cov["covered"]))
    _lease_keys = set(k for p in _claimed["phases"]
                      for k in (p.get("claim") or {}))
    _unwritten = sorted(k for k in _claim_exempt
                        if k.startswith("claim.") and k[6:] not in _lease_keys)
    _written = sorted(set(_claim_exempt) - set(_unwritten))
    check("with_claim covers EXACTLY the %d schema field(s) SCHEMA_EXEMPTIONS "
          "holds back for the lease that a lease carries, and nothing else - "
          "the host, which no claim the plugin writes carries, is the only one "
          "it leaves out - which is what makes the exemption a policy about the "
          "published artifact rather than a gap in the generator: %r"
          % (len(_written), (_newly, _unwritten)),
          bool(_written) and _newly == _written
          and _unwritten == ["claim.host"],
          "exempt=%r" % (_claim_exempt,))
    check("...and every one of those exemptions goes STALE against that same "
          "document, which is why coverage is measured on the DEFAULT fixture: "
          "an exemption for a field the fixture carries is a reason nobody pays",
          sorted(_claim_cov["stale"]) == _written, _claim_cov["stale"])

    # Determinism, both halves. The lease must not draw from `rng`, and it must
    # not move a byte of the default run - `docs/demo-large.html` (the 40x5
    # scale demo that verify.sh's `manifests` slice renders) and the `docs/screenshots/panel-*` set are rendered from
    # that run and are committed.
    check("with_claim is deterministic: two runs are byte-identical",
          json.dumps(M.generate(n_phases=9, n_tasks=4, seed=11, with_claim=True),
                     sort_keys=True)
          == json.dumps(M.generate(n_phases=9, n_tasks=4, seed=11,
                                   with_claim=True), sort_keys=True))
    _bare = json.loads(json.dumps(_claimed))
    _dropped = 0
    for _p in _bare["phases"]:
        _dropped += 1 if _p.pop("claim", None) is not None else 0
    check("...and it moves no default byte: dropping the %d lease(s) from a "
          "with_claim run reproduces the default run exactly, so nothing "
          "rendered from this fixture into docs/ moves" % (_dropped,),
          _dropped > 0
          and json.dumps(_bare, sort_keys=True) == json.dumps(m, sort_keys=True))

    _leased = [p for p in _claimed["phases"] if "claim" in p]
    check("exactly one phase holds the lease and it is the LIVE one - a claim "
          "on a finished phase is the stale-claim warning, not the feature: %r"
          % ([(p["id"], p["status"]) for p in _leased],),
          len(_leased) == 1 and _leased[0]["status"] == "in_progress")
    _lease = _leased[0]["claim"]
    _starts = sorted(t["startedAt"] for t in _leased[0]["tasks"]
                     if t.get("startedAt"))
    check("...and every value has a basis: the branch is the phase's own, `at` "
          "is its own earliest task start, and there is no host - the shape "
          "`audit-task start` writes into a committed shard",
          _lease["branch"] == _leased[0].get("branch")
          and bool(_starts) and _lease["at"] == _starts[0]
          and "host" not in _lease, repr(_lease))
    check("...and `_claim_for` refuses a phase with no basis rather than "
          "filling one in - no started task, and no branch to name",
          M._claim_for({"id": "P1", "status": "in_progress", "branch": "b",
                        "tasks": [{"id": "P1.1"}]}) is None
          and M._claim_for({"id": "P1", "status": "in_progress",
                            "tasks": [{"id": "P1.1", "startedAt": "x"}]}) is None
          and M._claim_for({"id": "P1", "status": "done", "branch": "b",
                            "tasks": [{"id": "P1.1", "startedAt": "x"}]}) is None)
    _stamp_err = None
    try:
        M._stamp_claims([{"id": "P1", "status": "pending", "tasks": []}])
    except ValueError as exc:                      # the documented contract
        _stamp_err = str(exc)
    check("...and stamping nothing is an ERROR, not an empty list: a "
          "claim-free manifest returned under with_claim would make every case "
          "above assert a path nothing entered",
          bool(_stamp_err) and "no basis" in _stamp_err, repr(_stamp_err))

    # A fixture value read off the machine or the clock would publish whoever
    # ran the generator, and "we were careful" is not a property. Read the source.
    _gdm_src = open(_loader.script_path("gen-demo-manifest.py",
                                    root=_harness.DEMO_DIR),
                    encoding="utf-8").read()
    check("the source scanner sees a machine read when there is one, and does "
          "not invent one - the measurement that makes the case below mean "
          "something rather than being an empty parse",
          _machine_reads("import socket\nh = socket.gethostname()\n")
          == ["gethostname", "socket"]
          and _machine_reads("import datetime\nx = datetime.datetime.utcnow()\n")
          == ["utcnow"]
          and _machine_reads("import datetime\nd = datetime.timedelta(days=1)\n")
          == [])
    _reads = _machine_reads(_gdm_src)
    check("...and gen-demo-manifest.py performs none of them, so no value in "
          "the fixture, a lease's included, can publish the machine that "
          "generated it and no timestamp anywhere comes from the clock: %r"
          % (_reads,),
          _reads == [])
    _cli_claim = _cli_claim_options(_gdm_src)
    check("no argv reaches the lease: every committed artifact goes through "
          "main() (the scale-demo step of verify.sh's `manifests` slice, "
          "tools/capture-screenshots.mjs), so "
          "the absence of a flag is what keeps docs/ claim-free structurally "
          "rather than by habit: %r" % (_cli_claim,), _cli_claim == [])
    check("...and the scanner would see such a flag if one were added - it "
          "reads add_argument's own option strings, so this is a measurement",
          _cli_claim_options(
              "p.add_argument('--with-claim', action='store_true')\n")
          == ["--with-claim"])

    # Every phase declares the tier its orchestrator runs at. Without it
    # `gen-demo-usage` mapped `None` through `TIER_TO_MODEL.get(tier,
    # DEFAULT_MODEL)` and all 148 orchestrator rows in the 40x5 demo printed
    # `claude-sonnet-5` as though the manifest had chosen it - a model
    # attribution produced by a fallback, which is a claim with no basis.
    _tierless = [p["id"] for p in m["phases"] if not p.get("model")]
    check("every phase declares phase.model, so no orchestrator ledger row is "
          "attributed by gen-demo-usage's DEFAULT_MODEL fallback: %r"
          % (_tierless[:5],),
          len(m["phases"]) > 1 and _tierless == [])
    # ...and it is a DERIVED tier, not a constant: the phase declares the tier
    # its TYPICAL task needs, which a task's own `model` then overrides. A
    # generator that stamped one literal on every phase satisfies the case above
    # and puts the fallback back by hand.
    _by_phase = {p["id"]: p["model"] for p in m["phases"]}
    _expected = {p["id"]: M.RISK_MODEL[max(
        M.RISKS, key=lambda r, ts=p["tasks"]: (
            [t["risk"] for t in ts].count(r), M.RISKS.index(r)))]
        for p in m["phases"]}
    check("phase.model is the modal risk of the phase's own tasks - a basis, "
          "not a default", _by_phase == _expected,
          repr(sorted(k for k in _expected if _by_phase.get(k) != _expected[k])))
    # The measurement that sent the first basis back: "the riskiest task" is
    # also derived, and at five tasks per phase it answered `opus` for all 40 —
    # as uniform as the fallback it replaced. A derived value that answers the
    # same for everybody has become a constant again, so the spread is pinned.
    check("...and the fixture spans more than one orchestrator tier, so the "
          "by-model chart has something to separate",
          len(set(_by_phase.values())) > 1, sorted(set(_by_phase.values())))
    _big = M.generate(n_phases=40, n_tasks=5, seed=11)
    # THE SIZES THAT ARE ACTUALLY PUBLISHED, asked separately from the fixture
    # every other case here uses. `docs/demo-large.html` is rendered at 40x5 and
    # the panel screenshots at 6x3, and the run plan is derived from the phase and
    # task STATUSES `_phase_plan` and `_task_statuses` hand out - which move with
    # both flags. A spread that holds at 12x6 and quietly loses `no-checks` at the
    # size somebody photographs is a state nobody would ever see go missing.
    _published = {}
    for _np, _nt in ((6, 3), (40, 5)):
        _doc = M.generate(n_phases=_np, n_tasks=_nt, seed=11)
        _tasks = [t for p in _doc["phases"] for t in p["tasks"]]
        _published["%dx%d" % (_np, _nt)] = {
            "verdicts": sorted(set(r["status"] for r in M.evidence_rows(
                _doc, M.EVIDENCE_POINTER_ROOT))),
            "unpointed": len([t for t in _tasks
                              if not t.get(M._evidence_io.POINTER_KEY)]),
            "ungated": len([t for t in _tasks
                            if not (t.get("tests") or {}).get("gate")]),
        }
    # ...and the phase that declares no gate is one NOTHING RAN AGAINST. Taking
    # the gate off a phase the fixture records runs for would publish a plan whose
    # own record says a gate ran that the plan does not declare - and the states
    # above all survive that, so only this asks the question.
    _ungated = {}
    for _np, _nt in ((6, 3), (40, 5), (12, 6)):
        _doc = M.generate(n_phases=_np, n_tasks=_nt, seed=11)
        _no_gate = [p for p in _doc["phases"] if not p.get("testGate")]
        _ran = set(i.get("phaseId") for _s, i, _t, _a, _r
                   in M._evidence_specs(_doc))
        _ungated["%dx%d" % (_np, _nt)] = (
            [p["id"] for p in _no_gate],
            sorted(p["id"] for p in _no_gate if p["id"] in _ran))
    # ...and a phase whose gate is ALL BLANK declares none either: the one
    # normaliser (`_manifest_io.declared_gate_entries`) drops a blank entry, so
    # a sign-off row fed one would record a run of a command nobody declared.
    _blank = M.generate(n_phases=12, n_tasks=6, seed=11)
    # A phase the fixture DOES record a sign-off run for, so the case is about
    # the blank gate and not about a phase that earned no run anyway.
    _with_signoff = set(i.get("phaseId") for _s, i, _t, _a, _r
                        in M._evidence_specs(_blank) if _s == "phase")
    _signed = [p for p in _blank["phases"] if p.get("id") in _with_signoff]
    for _p in _signed[:1]:
        _p["testGate"] = ["  "]
    _blank_runs = [(_s, i) for _s, i, _t, _a, _r in M._evidence_specs(_blank)
                   if _s == "phase" and _signed
                   and i.get("phaseId") == _signed[0]["id"]]
    check("a signed-off phase whose testGate is ALL BLANK earns no sign-off run "
          "in the fixture - it declares no gate, exactly as the runner reads "
          "it: %r" % (_blank_runs,),
          bool(_signed) and _blank_runs == [])
    check("the phase that declares no gate is one the fixture records NO run "
          "against, at every size - a gateless phase with a run recorded "
          "would publish a plan that contradicts itself: %r" % (_ungated,),
          all(len(names) == 1 and with_runs == []
              for names, with_runs in _ungated.values()))
    check("both published sizes carry a verdict either way, a gate that checked "
          "nothing, a gate that passed and rewrote what it was grading, work "
          "with no run recorded against it, and a task nothing grades: %r"
          % (_published,),
          all(v["verdicts"] == ["failed", "gate-mutated", "no-checks", "passed"]
              and v["unpointed"] > 0 and v["ungated"] == 1
              for v in _published.values()))
    _big_tiers = sorted({p["model"] for p in _big["phases"]})
    check("...at the 40x5 scale the published demo is rendered from, too - "
          "where the first basis tried collapsed to a single tier",
          len(_big_tiers) > 1, _big_tiers)

    # haiku is never routed to high risk
    check("no high-risk task is routed to haiku",
          not [t for p in m["phases"] for t in p["tasks"]
               if t.get("risk") == "high" and t.get("model") == "haiku"])

    # small-N edge: all four statuses still representable
    tiny = M.generate(n_phases=3, n_tasks=1, seed=11)
    check("edge: 3 phases still yield 3 distinct phase statuses",
          len({p["status"] for p in tiny["phases"]}) == 3)

    # round-trip through the real loader + the real validator
    tmp = tempfile.mkdtemp(prefix="gen-demo-manifest-selftest-")
    try:
        written = M.write_manifest(m, tmp)
        _ledger = [w for w in written if w.endswith(".jsonl")]
        check("wrote an index + one shard per phase + the config, and NO "
              "evidence ledger: a run is recorded in the plan and the release "
              "appends no row, so a fixture carrying one would be a ledger the "
              "recorder can no longer produce",
              len(written) == len(m["phases"]) + 2 and _ledger == []
              and written[len(m["phases"]) + 1].endswith("audit.config.json"),
              repr([os.path.basename(w) for w in written[-3:]]))
        check("ro1 ...and no evidence directory is left beside the plan, even "
              "an empty one: %r" % (sorted(os.listdir(tmp)),),
              not os.path.exists(M._evidence_io.evidence_dir(
                  tmp, {"manifestPath": "audit-plan.json"})))
        cfg_path = os.path.join(tmp, ".claude", "audit.config.json")
        check("a .claude/audit.config.json is written beside the manifest",
              os.path.exists(cfg_path))
        cfg = json.load(open(cfg_path, encoding="utf-8"))
        check("the config points manifestPath at the generated manifest "
              "(without it the panel reports 'no manifest')",
              cfg.get("manifestPath") == "audit-plan.json", repr(cfg))
        vc = _loader.load_script("validate-config.py", modname="validate_config")
        cf, cw = vc.validate_config(cfg)
        check("the generated config passes the plugin's config validator",
              not cf and not cw, "; ".join((cf + cw)[:3]))
        # A ROW IS PRICED ONCE, WITH THE PROJECT'S OWN TABLE. Without this the
        # fixture carried no `usage.pricing` at all, so `gen-demo-usage.py` priced
        # every row at the shipped `DEFAULT_PRICING` and every committed artifact
        # moved whenever that table did.
        cfg_usage = cfg.get("usage") or {}
        check("the generated config declares a usage.pricing table beside the "
              "manifest's own meta.usage.pricingAsOf",
              isinstance(cfg_usage.get("pricing"), dict)
              and bool(cfg_usage.get("pricing"))
              and cfg_usage.get("pricingAsOf") == m["meta"]["usage"]["pricingAsOf"],
              repr(cfg_usage))
        mio = M._load_manifest_io()
        back = mio.load_manifest(os.path.join(tmp, "audit-plan.json"))
        check("sharded round-trip preserves phase count",
              len(back["phases"]) == len(m["phases"]))
        check("sharded round-trip preserves task count",
              sum(len(p["tasks"]) for p in back["phases"])
              == sum(len(p["tasks"]) for p in m["phases"]))
        check("round-trip preserves phase status (shards carry it, stubs do not)",
              [p["status"] for p in back["phases"]]
              == [p["status"] for p in m["phases"]])
        # `priority` is index-only: written anywhere but the stub it is read from
        # nowhere, so the pin has to survive the split onto the stub.
        _idx = json.load(open(os.path.join(tmp, "audit-plan.json"), encoding="utf-8"))
        check("pin3 the sharded write keeps the pin on the index stub, and no shard "
              "body carries it",
              [(p["id"], p.get("priority")) for p in _idx["phases"] if "priority" in p]
              == [(p["id"], p["priority"]) for p in m["phases"] if "priority" in p]
              and [(p["id"], p.get("priority")) for p in back["phases"] if "priority" in p]
              == [(p["id"], p["priority"]) for p in m["phases"] if "priority" in p]
              and not mio.index_only_in_bodies(os.path.join(tmp, "audit-plan.json")),
              repr([p.get("priority") for p in _idx["phases"]]))

        # --- the recorded runs, end to end (the five retired exemptions) ---
        # THE FAILURE THOSE EXEMPTIONS WERE HOLDING SHUT was a pointer naming a
        # run nothing answers to, and it can only be checked against what was
        # WRITTEN: the pointers and the records they name both land in the plan's
        # own files, and a run is recorded nowhere else - the release appends no
        # row, and this generator writes no ledger. This is the report's OWN
        # reader, pointed at the fixture the generator just wrote.
        # THROUGH THE BOUNDARY, the way `render-report.py` reads it. Without it
        # every gap classifies as `sinceBoundary` and the fixture's pre-recorder
        # phase renders `No evidence` - which is exactly the state this fixture
        # now exists to show is NOT what a mid-flight adopter's plan says.
        _ev_bd = M._evidence_io.boundary_for(os.path.join(tmp,
                                                          "audit-plan.json"), tmp)
        _ev = _evidence_view.load_evidence(back, os.path.join(tmp,
                                                              "audit-plan.json"),
                                           project_dir=tmp, boundary=_ev_bd)
        check("the written fixture carries recorded runs the report can read at "
              "all, from the plan alone - `load_evidence` returns None when "
              "nothing points at a run, and every case below would then be "
              "judging an empty dict",
              _ev is not None and _ev["rows"] > 0 and _ev["files"] == 0
              and _ev["unreadable"] == 0,
              repr(None if _ev is None else
                   (_ev["rows"], _ev["files"], _ev["unreadable"])))
        _dangling = sorted(
            [t for t, v in _ev["tasks"].items() if v["key"] == "dangling"]
            + [q for q, e in _ev["phases"].items()
               if e["own"]["key"] == "dangling"])
        check("...and NOT ONE pointer dangles. A block whose `runId` neither a "
              "record nor a ledger row answers to renders as `Pointer without "
              "evidence`, and "
              "publishing that state by accident on the page this project shows "
              "itself with is the whole reason those exemptions existed: %r"
              % (_dangling,), _dangling == [])
        _keys = sorted(set(v["key"] for v in _ev["tasks"].values()))
        check("...and the fixture reaches the states A ships: a verdict either "
              "way, a gate that exited 0 having checked nothing, a gate that "
              "exited 0 having rewritten the files it was grading, work not run "
              "yet, work that finished before this plan could record anything, "
              "and a subject nothing grades - each one a different sentence "
              "with a different repair: %r" % (_keys,),
              _keys == ["before-recording", "failed", "gate-mutated",
                        "no-checks", "no-evidence", "no-gate", "passed"])
        # THE KEY AND THE STATE, PINNED TOGETHER. `SCHEMA_EXEMPTIONS` held
        # `meta.evidenceSince` back until a surface could tell `Before recording`
        # apart from `No evidence`, on the argument that a field published
        # without its state demonstrates nothing. Carrying the key and excusing
        # nobody would be that same gap wearing a covered field, so the two are
        # asserted in one place: the boundary is DERIVED off the runs the plan
        # holds rather than typed, and there are subjects on both sides of it.
        _since = (back.get("meta") or {}).get("evidenceSince") or {}
        _excused = sorted(t for t, v in _ev["tasks"].items()
                          if v["key"] == "before-recording")
        _after = sorted(t for t, v in _ev["tasks"].items()
                        if v["key"] == "no-evidence")
        check("the fixture is a MID-FLIGHT ADOPTER, which is what makes the "
              "boundary visible: `meta.evidenceSince` names the earliest run "
              "the plan holds, and the plan carries done subjects on both sides "
              "of it - %d excused, %d not" % (len(_excused), len(_after)),
              _since.get("at") == _ev_bd["at"]
              and _since.get("at") == M._evidence_io.earliest_recorded(
                  M.published_rows(back, tmp))
              and str(_since.get("basis") or "").strip() != ""
              and bool(_excused) and bool(_after),
              repr((_since.get("at"), _excused[:3], _after[:3])))
        check("...and the phase those subjects sit in records NOTHING, which is "
              "the fact that puts them before the boundary - a fixture whose "
              "every phase recorded would carry the key and excuse nobody",
              _ev["phases"][back["phases"][0]["id"]]["own"]["key"]
              == "before-recording"
              and back["phases"][0].get("testEvidence") is None
              and not [r for r in M.evidence_rows(back, tmp)
                       if r.get("phaseId") == back["phases"][0]["id"]],
              repr(back["phases"][0]["id"]))
        _flags = sorted(set(k for v in _ev["tasks"].values()
                            for k, _w in v["flags"]))
        check("...with the observations beside them, each of which is a thing a "
              "run noticed about ITSELF rather than a verdict: %r" % (_flags,),
              "no-overlap" in _flags and "checks-unknown" in _flags
              and "coverage-unknown" in _flags and "tree-mutated" in _flags)
        _histories = sorted(t for t, v in _ev["tasks"].items() if v["history"])
        check("...and NO subject carries an earlier run: the plan holds the "
              "newest run of each subject and nothing older, so a fixture that "
              "showed an `Earlier runs` disclosure would show a history only a "
              "ledger an earlier release wrote could hold: %r" % (_histories,),
              _histories == [])
        _full = (back.get("meta") or {}).get(M._evidence_io.FULL_RECORD_KEY)
        check("ro2 the plan carries the demo's one full run as its full-run "
              "record, in the recorder's own shape, and nothing else holds it: "
              "%r" % (_full and _full.get("runId"),),
              isinstance(_full, dict) and "taskId" not in _full
              and _full == M._evidence_io.run_record(
                  [r for r in M.evidence_rows(back, tmp)
                   if r.get("scope") == "full"][0]))
        _measured = (back.get("meta") or {}).get(
            M._evidence_io.FULL_MEASURED_KEY)
        check("ro3 ...and the newest MEASURED full run beside it, which the "
              "selection miss of the next red run is bounded by: %r"
              % (_measured and _measured.get("runId"),),
              isinstance(_measured, dict)
              and _measured.get("runId") == _full["runId"])
        _read = M._evidence_io.read_rows(
            tmp, config={"manifestPath": "audit-plan.json"},
            manifest_path=os.path.join(tmp, "audit-plan.json"))
        check("ro4 read back through the one reader, every run is a RECORD and "
              "the ledger is reported absent: %r"
              % (sorted(set(_read["rowSources"])), ),
              _read["files"] == 0 and _read["ledgerAbsent"]
              and _read["rows"] and _read["records"] == len(_read["rows"])
              and _read["unreadablePlanFiles"] == []
              and sum(1 for r in _read["rows"] if r.get("scope") == "full") == 1)
        # THE EXAMPLE-LEDGERS CHECK AGREES, which is the other reader of a
        # pointer: it resolves a `runId` against the records a plan holds as well
        # as against the frozen rows, so a generated plan with no ledger is a
        # tree it answers for. A commit a plan names is the one finding left out:
        # the history here is the generator's own, which no clone of this
        # repository holds.
        _cel = _loader.load_script("check-example-ledgers.py",
                                   root=_harness.TOOLS_DIR,
                                   modname="check_example_ledgers_demo")
        _schema = os.path.join(tmp, _cel.SCHEMA_REL.replace("/", os.sep))
        os.makedirs(os.path.dirname(_schema), exist_ok=True)
        shutil.copy(os.path.join(_cel.REPO, _cel.SCHEMA_REL.replace("/", os.sep)),
                    _schema)
        _frows, _fcounts, _fproblem = _cel.findings(tmp)
        _pointerish = [f for f in _frows if "cannot resolve" not in f[2]]
        check("ro5 check-example-ledgers resolves every cached pointer of the "
              "generated plan against its records with no ledger at all: %r"
              % (_fcounts,),
              _fproblem is None and _pointerish == []
              and _fcounts.get("ledgers") == 0
              and _fcounts.get("pointers", 0) > 0
              and _fcounts.get("resolved") == _fcounts.get("pointers"),
              repr((_fproblem, _pointerish[:2])))

        # The two roots that must not disagree. `generate()` derives the
        # pointers from rows built against a placeholder root, and the cases here
        # read rows built against the directory the fixture was written to;
        # nothing a pointer caches is a path, so the two are the same three
        # fields either way - asserted rather than trusted, because it is what
        # keeps the stamped pointers in step with those rows.
        _rows_a = M.evidence_rows(m, M.EVIDENCE_POINTER_ROOT)
        _rows_b = M.evidence_rows(m, tmp)
        check("rows built against the placeholder root and against the written "
              "directory agree on every field a pointer caches",
              [M._evidence_io.pointer_for(r) for r in _rows_a]
              == [M._evidence_io.pointer_for(r) for r in _rows_b]
              and bool(_rows_a))
        # ...and the rule that produces them reads no pointer, which is what
        # makes calling it before and after stamping safe. `m` is already
        # stamped here; a second stamping must be a no-op.
        _twice = json.loads(json.dumps(m))
        M._stamp_pointers(_twice, M.evidence_rows(_twice,
                                                  M.EVIDENCE_POINTER_ROOT))
        check("stamping a manifest that is already stamped changes nothing - the "
              "run plan is derived from the plan's statuses and never from the "
              "pointers it writes",
              json.dumps(_twice, sort_keys=True)
              == json.dumps(m, sort_keys=True))

        # THE COPY, PUT AGAINST THE ORIGINAL. `_status_of` spells the two arms of
        # `run-test-gate.run_status` a generated plan can reach, because a demo
        # generator reaching sideways into the gate runner is an edge `_deps`
        # refuses. A copy nothing compares is the defect; this is the comparison,
        # and it runs over EVERY row rather than a representative one, so an arm
        # only some rows take cannot slip through.
        _gate = _loader.load_script("run-test-gate.py", modname="run_test_gate")
        # EVERY INPUT IS READ OFF THE ROW rather than passed as a constant:
        # `run_status` grew a fourth input when the interrupt path learned to
        # record and a fifth when the tree bracket reached the verdict,
        # and hardcoding absence for either would assert that this generator
        # never fabricates such a run instead of comparing what it did
        # fabricate. `cancelledBy` is absent on every row today, and the day one
        # carries it this comparison still holds it to the real rule.
        #
        # THE FIFTH ARGUMENT IS THE REFUSED SET, and `treeMutated` is the right
        # list to hand it ONLY because of what `_run_plan` does: a mutating run's
        # changed paths are the task's own declared `files`, so every path here
        # is owned and the whole set IS the owned half. `_status_of` rests on the
        # same property and states it; if the generator ever moves a file the
        # work does not declare, the real `run_status` will read a shorter list
        # than this line hands it and the disagreement lands here rather than in
        # a published fixture.
        # ...AND THE SIXTH IS READ OFF THE ROW FOR THAT SAME REASON, in the
        # spelling a LEDGER ROW has it: `row_for` carries the bounded sentence
        # (`attributionBasis`) and not the raw path list, and the arm only asks
        # whether there is one. A row that names dirt outside the declared scope
        # beside a red that measured nothing is a run whose verdict the real
        # function moves, so hardcoding None here would compare the copy against
        # a rule this one does not have.
        def _real(r):
            return _gate.run_status(r["steps"], r["failed"],
                                    r["observations"]["ranTotal"],
                                    r.get("cancelledBy"),
                                    r["observations"]["treeMutated"],
                                    r.get("attributionBasis"))

        _disagreed = [(r["runId"], r["status"], _real(r))
                      for r in _rows_b if r["status"] != _real(r)]
        check("every verdict the fixture publishes is the one the REAL "
              "`run_status` reads off the same steps - the demo spells that "
              "precedence itself and this is what stops the copy drifting: %r"
              % (_disagreed,),
              _disagreed == [] and len(_rows_b) > 1
              and len(set(r["status"] for r in _rows_b)) > 1)

        # THE BANNERS, PUT AGAINST THE ORIGINAL the same way: `_banners_of`
        # spells the one arm a fixture run reaches, and the real
        # `verdict_banners` reads every run's own result. Both arms must occur,
        # or a copy that always answered one word would pass.
        _results = [r for _s, _i, _t, _a, r in M._evidence_specs(m)]
        _banner_gap = [(r.get("banners"), _gate.verdict_banners(r))
                       for r in _results
                       if r.get("banners") != _gate.verdict_banners(r)]
        check("every run's banners are the ones the REAL `verdict_banners` "
              "prints for the same result, and the fixture holds runs with the "
              "banner and runs without it: %r" % (_banner_gap,),
              _banner_gap == [] and any(r.get("banners") for r in _results)
              and any(r.get("banners") == [] for r in _results))

        # THE RECORD IS THE RECORDER'S, read back off the stamped plan: each
        # subject's `lastRun` is `run_record` over the newest row `evidence_rows`
        # builds for it, its pointer is derived from that record, and the records
        # agree across both roots for the pointer case's reason.
        _best = M._evidence_io.latest_by_subject(_rows_a)
        _held = [(t.get("id"), t) for p in m["phases"] for t in [p] + p["tasks"]
                 if M._evidence_io.RECORD_KEY in t]
        _wrong = [i for i, t in _held
                  if t[M._evidence_io.POINTER_KEY]
                  != M._evidence_io.pointer_from_record(
                      t[M._evidence_io.RECORD_KEY])
                  or t[M._evidence_io.RECORD_KEY]["runId"]
                  not in [r["runId"] for r in _best.values()]]
        check("every stamped subject carries the record `run_record` builds from "
              "its newest row and the pointer derived from it, the gate's source "
              "and digest on each, and the records agree across both "
              "roots: wrong=%r held=%d" % (_wrong, len(_held)),
              _held and _wrong == []
              and all(t[M._evidence_io.RECORD_KEY].get("gateSource")
                      and t[M._evidence_io.RECORD_KEY].get("gateDigest")
                      for _i, t in _held)
              and [M._evidence_io.run_record(r) for r in _rows_a]
              == [M._evidence_io.run_record(r) for r in _rows_b])

        vm = _loader.load_script("validate-manifest.py", modname="validate_manifest")
        findings, warnings = vm.validate(back)
        check("the plugin's own validator reports no findings", not findings,
              "; ".join(findings[:3]))
        check("the validator reports no warnings", not warnings,
              "; ".join(warnings[:3]))

        # --- the claim path, end to end ------------------------------------
        # generate -> split into shards -> load back -> the real validator's
        # walk. This is the leg nothing had: `_check_claim` returns on its
        # first line when a phase carries no claim, so the walk above proves
        # only that it was called.
        cdir = os.path.join(tmp, "leased")
        M.write_manifest(_claimed, cdir)
        cidx = json.load(open(os.path.join(cdir, "audit-plan.json"),
                              encoding="utf-8"))
        _stub_claims = [p.get("id") for p in cidx["phases"] if "claim" in p]
        check("the lease is written into the phase SHARD and not mirrored onto "
              "the index stub - that is what makes a same-phase double-claim a "
              "shard merge conflict instead of a silent overwrite: %r"
              % (_stub_claims,), _stub_claims == [])
        _shard_rel = [p["shard"] for p in cidx["phases"]
                      if p.get("id") == _leased[0]["id"]]
        _shard = json.load(open(os.path.join(cdir, _shard_rel[0]),
                                encoding="utf-8"))
        check("...and the shard body carries it, which is the round-trip leg "
              "the hand-built stub fixture in test__manifest_io.py does not "
              "take", bool(_shard_rel)
              and _shard.get("claim") == _lease,
              repr(_shard.get("claim")))

        cback = mio.load_manifest(os.path.join(cdir, "audit-plan.json"))
        _held = [p for p in cback["phases"] if p.get("claim")]
        cf, cw = vm.validate(cback)
        check("the lease survives the split and reassembly and the real "
              "validator walks it clean: %d phase(s) claimed, %d finding(s), "
              "%d warning(s)" % (len(_held), len(cf), len(cw)),
              len(_held) == 1 and not cf and not cw,
              "; ".join((cf + cw)[:3]))

        # A clean walk over a lease and a clean walk over no lease print the
        # same nothing, so the case above is only evidence if the SAME document
        # goes red when the lease goes wrong. Two controls, one per branch of
        # `_check_claim` a demo fixture can reach.
        _stale_doc = json.loads(json.dumps(cback))
        _finished = [p for p in _stale_doc["phases"] if p["status"] == "done"]
        _finished[0]["claim"] = dict(_held[0]["claim"])
        _sf, _sw = vm.validate(_stale_doc)
        check("...control: the same lease on a DONE phase draws the stale-claim "
              "warning - which is exactly what a committed fixture would "
              "publish, and the reason SCHEMA_EXEMPTIONS holds phase.claim back",
              bool(_finished) and not _sf
              and len(_sw) == 1 and "stale claim" in _sw[0],
              "; ".join((_sf + _sw)[:3]))
        _thin_doc = json.loads(json.dumps(cback))
        _thin = [p for p in _thin_doc["phases"] if p.get("claim")][0]
        # The key dropped is one the validator RECOMMENDS, read off its own
        # set, so this control follows the set rather than a spelling of it.
        _thin_key = [k for k in _manifest_vocab.CLAIM_KEYS
                     if k in _thin["claim"]][-1]
        del _thin["claim"][_thin_key]
        _tf, _tw = vm.validate(_thin_doc)
        check("...control: dropping a recommended key (%s) from the "
              "round-tripped lease draws exactly one warning naming it, so the "
              "clean result above is a walk that ENTERED `_check_claim` rather "
              "than one that returned on its first line" % (_thin_key,),
              not _tf and len(_tw) == 1
              and ("claim is missing %s" % (_thin_key,)) in _tw[0],
              "; ".join((_tf + _tw)[:3]))

        single = M.write_manifest(M.generate(n_phases=4, n_tasks=2, seed=11),
                                  os.path.join(tmp, "flat"), single_file=True)
        _single_ledger = [w for w in single if w.endswith(".jsonl")]
        check("--single-file writes one manifest plus the config and no ledger - "
              "the runs are records in the one file, so collapsing the plan "
              "neither needs a ledger nor leaves a pointer without its record",
              len(single) == 2 and _single_ledger == []
              and all(t.get(M._evidence_io.RECORD_KEY) for p in json.load(
                  open(single[0], encoding="utf-8"))["phases"]
                  for t in p["tasks"] if t.get("testEvidence")),
              repr([os.path.basename(w) for w in single]))
        flat = json.load(open(single[0], encoding="utf-8"))
        check("--single-file is meta.version 2", flat["meta"]["version"] == 2)
        f2, w2 = vm.validate(flat)
        check("the single-file form also validates clean", not f2 and not w2,
              "; ".join((f2 + w2)[:3]))

        check("CLI exits 2 on --phases 0", M.main([tmp, "--phases", "0"]) == 2)
        cli_dir = os.path.join(tmp, "cli")
        check("CLI exits 0 on a normal run",
              M.main([cli_dir, "--phases", "5", "--tasks", "3"]) == 0)
        # The behavioural half of "no argv reaches the lease": the AST case
        # above says no flag exists, this says the command as it stands writes
        # a claim-free fixture. Both, because a flag is not the only way one
        # could arrive.
        cli_doc = mio.load_manifest(os.path.join(cli_dir, "audit-plan.json"))
        cli_claims = [p["id"] for p in cli_doc["phases"] if p.get("claim")]
        check("...and what it wrote holds no lease, which is the property "
              "every committed artifact depends on: %r" % (cli_claims,),
              bool(cli_doc["phases"]) and cli_claims == [])
    finally:
        _harness.remove_tree(tmp)


# --- the fixture's git history -------------------------------------------------
def _isolated_git_env():
    """The environment this suite asks git in: the caller's, minus every `GIT_*`
    variable (a hook exports `GIT_DIR`, and a `GIT_DIR` inherited here would
    point every question at somebody else's repository), with no global and no
    system configuration - so no user setting can answer in the fixture's place.
    """
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("GIT_"))
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _git_out(root, args):
    """(returncode, stdout text) from the REAL git, or (None, why) when it could
    not be started - which a case reports as a failure, never as agreement."""
    try:
        proc = subprocess.Popen(["git", "-C", root] + list(args),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=_isolated_git_env())
    except OSError as exc:
        return None, "git could not be run: %s" % (exc,)
    out, err = proc.communicate()
    text = out.decode("utf-8", "replace")
    if proc.returncode != 0:
        text += err.decode("utf-8", "replace")
    return proc.returncode, text


def _commit_header(root, sha):
    """`{"author": line, "committer": line, "parents": [sha]}` read by git."""
    code, text = _git_out(root, ["cat-file", "commit", sha])
    if code != 0:
        return None
    head = text.split("\n\n", 1)[0].splitlines()
    out = {"parents": []}
    for line in head:
        key, _sp, rest = line.partition(" ")
        if key == "parent":
            out["parents"].append(rest)
        elif key in ("author", "committer", "tree"):
            out[key] = rest
    return out


def _epoch_of(iso):
    moment = datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")
    return int((moment - datetime.datetime(1970, 1, 1)).total_seconds())


def _history_cases(check):
    """The demo fixture is a git repository, so `full_status` can answer WHOLE.

    Every question here goes to the REAL git binary, never to the generator's
    own reading of what it wrote: a history that only this file believes in is
    the defect the fixture exists to retire.
    """
    m = M.generate(n_phases=12, n_tasks=6, seed=11)
    tmp = tempfile.mkdtemp(prefix="gen-demo-history-selftest-")
    try:
        one, two = os.path.join(tmp, "one"), os.path.join(tmp, "two")
        M.write_manifest(m, one)
        M.write_manifest(json.loads(json.dumps(m)), two)
        back = M._load_manifest_io().load_manifest(
            os.path.join(one, "audit-plan.json"))
        merged = [p for p in back["phases"] if p.get("mergedAt")]
        heads = [p["mergedHead"] for p in merged if p.get("mergedHead")]
        code, head_out = _git_out(one, ["rev-parse", "--verify", "-q",
                                        "HEAD^{commit}"])
        kinds = [_git_out(one, ["cat-file", "-t", h]) for h in heads]
        check("tg1 the written fixture is a git repository the real git "
              "resolves, and every mergedHead it stamps is a commit in it",
              code == 0 and bool(heads)
              and all(k == (0, "commit\n") for k in kinds),
              repr((code, head_out.strip()[:120], kinds[:3])))
        fsck = _git_out(one, ["fsck", "--strict", "--no-dangling"])
        check("tg2 ...and git's own integrity check passes over every object "
              "the generator wrote by hand", fsck[0] == 0, fsck[1][:200])

        # DETERMINISM, TWO WAYS. The two trees must agree - but two writes a
        # few milliseconds apart would agree on a wall-clock date too, so the
        # second half pins WHERE each date comes from: the phase's own
        # `mergedAt`, which no clock and no machine can move.
        code2, head_two = _git_out(two, ["rev-parse", "--verify", "-q",
                                         "HEAD^{commit}"])
        objects = []
        for root in (one, two):
            base = os.path.join(root, ".git", "objects")
            objects.append(sorted(
                os.path.join(d, f)[len(base):]
                for d, _dirs, files in os.walk(base) for f in files))
        check("tg3 two writes of one plan build the SAME history: one HEAD, "
              "one set of objects", code2 == 0 and head_out == head_two
              and objects[0] == objects[1] and bool(objects[0]),
              repr((head_out.strip(), head_two.strip())))
        headers = dict((p["id"], _commit_header(one, p["mergedHead"]))
                       for p in merged if p.get("mergedHead"))
        _dates = [(pid, h and h.get("committer"), p["mergedAt"])
                  for pid, h, p in ((p["id"], headers[p["id"]], p)
                                    for p in merged if p.get("mergedHead"))]
        _wrong = [(pid, line, at) for pid, line, at in _dates
                  if not line or not line.endswith(
                      "> %d +0000" % (_epoch_of(at),))]
        check("tg4 every merge commit is dated at its phase's own mergedAt, "
              "author and committer alike - no clock reaches the history: %r"
              % (_wrong[:3],),
              bool(_dates) and not _wrong
              and all(h["author"] == h["committer"]
                      for h in headers.values() if h))
        _who = sorted(set(h["author"].rsplit(" ", 2)[0]
                          for h in headers.values() if h))
        check("tg5 ...and authored by the fixture's one fixed identity, so no "
              "machine's user reaches a published page: %r" % (_who,),
              _who == [getattr(M, "HISTORY_IDENTITY", None)])

        # THE THREE ANSWERS, asked the way every surface asks them: the real
        # run reader, the real gate resolution, the real `full_status`
        # putting the real git to work.
        ev = M._evidence_io
        rows = ev.read_rows(one, config={"manifestPath": "audit-plan.json"},
                            manifest_path=os.path.join(one, "audit-plan.json")
                            )["rows"]
        declared = [c for _n, c in ev.resolved_commands(
            back, back["meta"].get("fullGate"))]
        answers = dict((p["id"], ev.full_status(rows, p, one, declared))
                       for p in merged)
        words = [answers[p["id"]]["answer"] for p in merged]
        vocab = _loader.load_script("_manifest_vocab.py",
                                    modname="manifest_vocab_history")
        check("tg6 the fixture shows one phase WHOLE, the rest of the recorded "
              "merges PROVISIONAL, and the merge that recorded no head "
              "UNKNOWN: %r" % (words,),
              words.count(vocab.FULL_STATUS_WHOLE) == 1
              and words.count(vocab.FULL_STATUS_UNKNOWN) == 1
              and words.count(vocab.FULL_STATUS_PROVISIONAL)
              == len(words) - 2 and len(words) >= 3)
        full_rows = [r for r in rows if r.get("scope") == ev.FULL_SCOPE]
        whole = [p for p in merged if answers[p["id"]]["answer"]
                 == vocab.FULL_STATUS_WHOLE]
        why = [ev._full_disqualification(r, declared) for r in full_rows]
        check("tg7 the one full-scope row is whole-making BY THE RULES - "
              "passed, measured, counted with a basis, every step timed, a "
              "tree measured clean, and the commands meta.fullGate resolves "
              "to, verbatim and in order: %r" % (why,),
              len(full_rows) == 1 and why == [None]
              and full_rows[0]["observations"]["ranTotal"] > 0
              and full_rows[0]["observations"]["dirtyOutside"] == []
              and [s["command"] for s in full_rows[0]["steps"]] == declared,
              repr(full_rows[:1])[:300])
        run_head = (full_rows[0].get("testedState") or {}).get("head") \
            if full_rows else None
        check("tg8 ...and its head CONTAINS the whole phase's merge without "
              "equalling it, so WHOLE is reached by ancestry and not by a "
              "string match", bool(whole) and run_head is not None
              and run_head != whole[0]["mergedHead"]
              and _git_out(one, ["merge-base", "--is-ancestor",
                                 whole[0]["mergedHead"], run_head])[0] == 0
              and answers[whole[0]["id"]]["runId"] == full_rows[0]["runId"],
              repr((run_head, whole[:1] and whole[0].get("mergedHead"))))
        _gate = _loader.load_script("run-test-gate.py",
                                    modname="run_test_gate_history")
        check("tg9 the row's countsBasis is the sentence the REAL runner "
              "writes for those steps - the generator spells it and this is "
              "what stops the copy drifting",
              bool(full_rows) and full_rows[0]["observations"]["countsBasis"]
              == _gate.counts_basis(full_rows[0]["steps"], ()),
              repr(full_rows[0]["observations"]["countsBasis"]
                   if full_rows else None))
        # Along the one line of history, a commit is never older than its
        # parent: the run sits after the merge it measured and before the next.
        _chain, _sha = [], head_out.strip()
        while _sha:
            h = _commit_header(one, _sha)
            if h is None:
                _chain.append(None)
                break
            _chain.append(int(h["committer"].rsplit(" ", 2)[1]))
            _sha = h["parents"][0] if h["parents"] else ""
        check("tg10 the history reads forward in time: every commit is dated "
              "no earlier than its parent",
              None not in _chain and len(_chain) > 2
              and _chain == sorted(_chain, reverse=True), repr(_chain))

        # NEVER OVER A REPOSITORY IT DID NOT MAKE. A real one, built by the real
        # git with a remote in its config and a branch at a commit of its own,
        # is refused - exit 2, its config and ref bytes untouched, and no plan
        # or ledger left behind, which a refusal arriving after those writes
        # would have left.
        real = os.path.join(tmp, "real")
        os.makedirs(real)
        _made = [_git_out(real, ["-c", "init.defaultBranch=main", "init", "-q",
                                 "--template="]),
                 _git_out(real, ["remote", "add", "origin",
                                 "https://example.invalid/somebody.git"]),
                 _git_out(real, ["-c", "user.name=Somebody",
                                 "-c", "user.email=somebody@example.invalid",
                                 "-c", "commit.gpgSign=false", "commit", "-q",
                                 "--allow-empty", "--no-verify", "-m", "theirs"])]
        _cfg = os.path.join(real, ".git", "config")
        _ref = os.path.join(real, ".git", "refs", "heads", "main")

        def _bytes(path):
            try:
                with open(path, "rb") as fh:
                    return fh.read()
            except OSError:
                return None

        _before = (_bytes(_cfg), _bytes(_ref))
        _code = M.main([real, "--phases", "5", "--tasks", "2"])
        check("tg11 a directory already holding a REAL repository is refused "
              "with exit 2, its config and branch ref left byte for byte as "
              "they were, and no plan or ledger written beside them: %r"
              % (_code,),
              [c for c, _o in _made] == [0, 0, 0]
              and None not in _before and _code == 2
              and (_bytes(_cfg), _bytes(_ref)) == _before
              and not os.path.exists(os.path.join(real, "audit-plan.json"))
              and not os.path.exists(os.path.join(real, "evidence")),
              repr([o[:80] for _c, o in _made]))
        linked = os.path.join(tmp, "linked")
        os.makedirs(linked)
        with open(os.path.join(linked, ".git"), "w") as fh:
            fh.write("gitdir: %s\n" % (os.path.join(real, ".git"),))
        _code = M.main([linked, "--phases", "5", "--tasks", "2"])
        check("tg12 a `.git` FILE - a linked worktree's pointer - is refused "
              "the same way, before anything is written, rather than crashing "
              "half way: %r" % (_code,),
              _code == 2 and os.path.isfile(os.path.join(linked, ".git"))
              and os.listdir(linked) == [".git"])
        again = os.path.join(tmp, "again")
        _codes = [M.main([again, "--phases", "5", "--tasks", "2"])
                  for _i in range(2)]
        check("tg13 ...while a re-run over the generator's OWN output is "
              "allowed, because what is there is byte for byte what it would "
              "write: %r" % (_codes,), _codes == [0, 0]
              and _git_out(again, ["fsck", "--strict", "--no-dangling"])[0] == 0)
    finally:
        _harness.remove_tree(tmp)


def _newline_cases(check):
    """The demo's plan is committed (`docs/demo-large.html` is rendered from it)
    and diffed against a fresh run, so its bytes may not depend on the platform
    that wrote them."""
    import test__journal_io as J
    tmp = tempfile.mkdtemp(prefix="gdm-nl-")
    try:
        probe = os.path.join(tmp, "probe.txt")

        def plain():
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("a\nb\n")
        J._under_crlf_default(plain)
        check("gnl0 THE SIMULATION BITES: a text-mode write naming no newline "
              "writes CRLF under it, so the case below can fail: %r"
              % (J._bytes_of(probe),),
              J._bytes_of(probe) == b"a\r\nb\r\n")
        m = M.generate(n_phases=4, n_tasks=3, seed=11)
        written = J._under_crlf_default(lambda: M.write_manifest(m, tmp))
        raw = b"".join(J._bytes_of(p) for p in written)
        check("gnl1 the demo plan and config are written with LF under a CRLF "
              "default: %d files, %d bytes, %d carriage returns"
              % (len(written), len(raw), raw.count(b"\r")),
              bool(written) and raw.count(b"\n") > 0 and b"\r" not in raw)
    finally:
        _harness.remove_tree(tmp)


def _full_row_cases(check):
    """The demo's full-run row is the runnable full gate and nothing else."""
    m = M.generate(n_phases=12, n_tasks=6, seed=11)
    ev = M._evidence_io

    def full_steps(manifest):
        return [[s for s in res.get("steps")] for scope, _i, _t, _a, res
                in M._evidence_specs(manifest) if scope == ev.FULL_SCOPE]

    base = full_steps(m)
    plain = [c for _n, c in ev.full_gate(m)["commands"]]
    check("fr1 the demo's full-run row publishes the commands full_gate "
          "resolves: %r" % (plain,),
          len(base) == 1 and bool(plain)
          and [s["command"] for s in base[0]] == plain)
    withread = json.loads(json.dumps(m))
    withread["meta"]["fullGate"] = (list(withread["meta"]["fullGate"])
                                    + ["claimsMatchCode"])
    with_steps = full_steps(withread)
    _rec = m["meta"].get(ev.FULL_RECORD_KEY) or {}
    check("fr3 the full-run record the plan carries holds the same commands, in "
          "the same order, as the full-run row built from the declared gate",
          [s["command"] for s in (_rec.get("steps") or [])] == plain)
    check("fr2 a review-only entry in the demo's fullGate is left out of the "
          "row, as the runner leaves it out",
          ev.full_gate(withread)["reviewOnly"] == ["claimsMatchCode"]
          and len(with_steps) == 1
          and [s["command"] for s in with_steps[0]] == plain)


def _timing_cases(check):
    """A finished task's timing record agrees with the run its pointer names."""
    m = M.generate(n_phases=12, n_tasks=6, seed=11)
    tt = M._task_timing
    rows = M._evidence_io.latest_by_subject(
        M.evidence_rows(m, M.EVIDENCE_POINTER_ROOT))
    tasks = [t for p in m["phases"] for t in p["tasks"]]
    done = [t for t in tasks if t["status"] == "done"]
    timed = [t for t in tasks if "timing" in t]
    check("tmd1 every finished task, and only a finished one, carries a timing "
          "record that grades clean and opens at the task's start "
          "(%d finished, %d timed)" % (len(done), len(timed)),
          bool(done) and [t["id"] for t in timed] == [t["id"] for t in done]
          and all(not tt.timing_problems(t["timing"])
                  and t["timing"]["firstStartedAt"] == t["startedAt"]
                  for t in timed))
    gated, bad = [], []
    for t in timed:
        gates = [s for s in t["timing"]["stages"] if s["kind"] == "gate"]
        row = rows.get(("task", t["id"]))
        if row is None:
            if gates:
                bad.append((t["id"], "gate stage with no run"))
            continue
        gated.append(t["id"])
        if not (len(gates) == 1 and gates[0]["ms"] == row["durationMs"]
                and gates[0]["runId"] == row["runId"]
                == t["testEvidence"]["runId"]):
            bad.append((t["id"], gates, row["durationMs"], row["runId"]))
    # Both shapes, counted: a fixture where every finished task had a run, or
    # none did, would show only one of the two states a reader meets.
    check("tmd2 a gate stage is the length and id of the run the task's "
          "pointer names, and a task no run measured carries none "
          "(%d gated of %d timed): %r" % (len(gated), len(timed), bad[:2]),
          not bad and 0 < len(gated) < len(timed))
    # The summary's window and attributed share against figures read off the
    # record here by other means - the stamps through `datetime`, the stages
    # by their own lengths - since its parts adding up to its window holds by
    # construction and can say nothing.
    def _stamp(value):
        return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")

    off = []
    for t in timed:
        s = tt.summarize(t)
        window = int((_stamp(t["completedAt"])
                      - _stamp(t["timing"]["firstStartedAt"])).total_seconds()
                     * 1000)
        staged = sum(st["ms"] for st in t["timing"]["stages"])
        if not (s["missing"] == [] and s["windowMs"] == window
                and s["attributedMs"] == staged
                and s["unattributedMs"] == window - staged > 0):
            off.append((t["id"], s["windowMs"], window, s["attributedMs"],
                        staged))
    check("tmd3 every record's window is its completion less its first start, "
          "its attributed share is its stages' lengths, and part of the window "
          "is left unattributed (%d records): %r" % (len(timed), off[:2]),
          bool(timed) and not off)
    schema_path = os.path.join(PLUGIN_ROOT, "schema", "audit-plan.schema.json")
    doc = _json_schema.load_document(schema_path)
    refused = [(t["id"], f, u) for t in timed
               for f, u in [_json_schema.check_findings(
                   doc["$defs"]["timing"], t["timing"], doc, t["id"])]
               if f or u]
    check("tmd4 every record the generator writes validates under the "
          "published schema's `timing` definition, stamp patterns included, "
          "with nothing left unread (%d records): %r"
          % (len(timed), refused[:2]),
          bool(timed) and not refused)


def _all_cases(check):
    _timing_cases(check)
    _full_row_cases(check)
    _newline_cases(check)
    _cases(check)
    _history_cases(check)
    _boot_wait_cases(check)


def _selftest():
    return _harness.run(_all_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_gen_demo_manifest.py --selftest\n")
    raise SystemExit(2)
