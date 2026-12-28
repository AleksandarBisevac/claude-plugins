#!/usr/bin/env python3
"""
The cases for `_manifest_phases.py` — the one walk, and what a phase carries.

`_walk_phases` is the only function in the validator that produces rather than
consumes: it visits each phase and each task once and returns a five-key INDEX
that every check in `_manifest_crossrefs` then reads. The suite treats that
index as the module's real output — a rule that stops emitting a finding is
visible from `validate()`, but an index that quietly stops recording a task id
is not, and it would silently turn four downstream checks into no-ops.

THE WALK STAYS ONE PASS. `task_files` holds only tasks whose `files` is a
non-empty list, because that is the question `_check_file_index` asks of it;
a task with no files is ABSENT rather than mapped to `[]`, and a case pins that
distinction because the fileIndex check reads it with `.items()`.

The per-phase rules here are the ones a schema cannot express: a parallel-run
claim left on a finished phase, an `area` that normalises to no tags at all, a
`budgetUSD` of zero, and a phase marked done over tasks that are not finished —
where FINISHED means done or cancelled, since a cancelled task is settled.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _manifest_phases as M                       # noqa: E402
import _manifest_io as _mio                        # noqa: E402
import _manifest_vocab as _vocab                   # noqa: E402
import _manifest_rules as _rules                   # noqa: E402


def _phase(**kw):
    p = {"id": "P0", "title": "P", "status": "pending", "tasks": []}
    p.update(kw)
    return p


def _task(tid, **kw):
    t = {"id": tid, "title": tid, "status": "pending"}
    t.update(kw)
    return t


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the index ---
    idx, f, w = M._walk_phases([_phase(tasks=[
        _task("P0.1", files=["src/a.ts"]), _task("P0.2")])])
    check("mp1 the walk records every phase and task id in document order",
          idx["phase_ids"] == ["P0"] and idx["task_ids"] == ["P0.1", "P0.2"],
          idx)
    check("mp2 ...and `task_files` holds ONLY the tasks with a non-empty "
          "`files` list: a task with none is absent rather than mapped to [], "
          "which is exactly the question _check_file_index asks of it",
          idx["task_files"] == {"P0.1": ["src/a.ts"]}, idx["task_files"])
    check("mp3 ...and `task_by_id` indexes the task OBJECT, which is what "
          "makes the bug<->task link checkable from one side",
          idx["task_by_id"]["P0.2"]["title"] == "P0.2", "")
    idx, f, w = M._walk_phases([_phase(tasks=[_task("P0.1", bugId="BUG-1")])])
    check("mp4 ...and a task's bugId is recorded as a (where, id, bugId) link "
          "rather than resolved here - resolution needs the bugs[] half the "
          "walk has not seen",
          idx["bug_links"] == [("task P0.1", "P0.1", "BUG-1")],
          idx["bug_links"])
    idx, f, w = M._walk_phases([_phase(tasks=[])])
    check("mp5 a phase with no tasks still yields every index key, so a "
          "downstream check can read them without asking whether the walk "
          "found anything",
          sorted(idx) == ["bug_links", "phase_ids", "task_by_id", "task_files",
                          "task_ids"], sorted(idx))

    # --- the per-object rules ---
    _, f, _ = M._walk_phases(["not a phase"])
    check("mp6 a non-object phase is a finding naming its index, and the walk "
          "continues rather than raising", len(f) == 1 and "phases[0]" in f[0],
          f)
    _, f, _ = M._walk_phases([_phase(status="doing")])
    check("mp7 a status outside the vocabulary is a finding that prints the "
          "vocabulary", len(f) == 1 and "not in" in f[0], f)
    _, f, _ = M._walk_phases([_phase(status="done", tasks=[
        _task("P0.1", status="pending")])])
    check("mp8 a phase marked done over an unfinished task is a finding - "
          "sign-off means EVERY task is done or cancelled",
          any("not finished" in x for x in f), f)
    _, f, _ = M._walk_phases([_phase(status="done", tasks=[
        _task("P0.1", status="cancelled")])])
    check("mp9 ...but a CANCELLED task is settled, so a phase that signed off "
          "around it is not a slip - the case that fails if TERMINAL is "
          "narrowed back to `done`", f == [], f)

    _, f, _ = M._walk_phases([_phase(tasks=[
        _task("P0.1", status="held", blockedReason="waiting on the vendor")])])
    check("mph1 a held task carrying its reason is no finding: %r" % (f,), f == [])
    _, f, _ = M._walk_phases([_phase(tasks=[_task("P0.1", status="held")])])
    check("mph2 SECOND DIRECTION OF mph1: a held task with NO reason is one "
          "finding naming the task and the missing reason, since a hold that "
          "records no why is a task parked for ever: %r" % (f,),
          len(f) == 1 and "P0.1" in f[0] and "held" in f[0] and "reason" in f[0])
    _, f, _ = M._walk_phases([_phase(tasks=[
        _task("P0.1", status="held", blockedReason="  ")])])
    check("mph3 ...and a blank reason is no reason: %r" % (f,), len(f) == 1)
    _, f, _ = M._walk_phases([_phase(status="done", tasks=[
        _task("P0.1", status="held", blockedReason="waiting")])])
    check("mph4 a phase marked done over a HELD task is the same slip as over a "
          "pending one - held is not finished, so sign-off cannot pass it: %r"
          % (f,), any("not finished" in x for x in f))
    _, f, _ = M._walk_phases([_phase(tasks=[
        _task("P0.1", status="pending", blockedReason="stale")])])
    check("mph5 the reason is demanded of a HELD task alone - a pending task "
          "carrying one is not this rule's: %r" % (f,), f == [])
    _, f, w = M._walk_phases([_phase(status="done",
                                     claim={"sessionId": "s", "branch": "b"})])
    check("mp10 a claim left on a finished phase is a WARNING: it is stale "
          "bookkeeping, not a broken document",
          any("stale claim" in x for x in w), w)
    _, f, w = M._walk_phases([_phase(claim={"sessionId": "s"})])
    # Read off the recommended set, so the case follows it: the claim holds
    # only `sessionId`, so every other recommended key is named, in order.
    _mp11_want = "claim is missing %s" % ", ".join(
        k for k in _vocab.CLAIM_KEYS if k != "sessionId")
    check("mp11 ...and a claim missing the keys that identify its holder is a "
          "warning naming them: %r" % (_mp11_want,),
          len(_vocab.CLAIM_KEYS) > 1
          and len([x for x in w if _mp11_want in x]) == 1, w)
    _, f, w = M._walk_phases([_phase(claim="mine")])
    check("mp12 ...while a non-object claim is a FINDING: it is a shape the "
          "orchestrator would misread", len(f) == 1 and "claim must be" in f[0],
          f)

    _, f, _ = M._walk_phases([_phase(area=3)])
    check("mp13 `area: 3` is a finding, because it normalises to NO tags at "
          "all - the phase silently leaves every grouping and resolves "
          "against no area", len(f) == 1 and "area must be" in f[0], f)
    _, f, _ = M._walk_phases([_phase(area=["app", "web"])])
    check("mp14 ...and a list of tags is legal, which is the case that fails "
          "if the shape check is tightened to a bare string", f == [], f)

    _, f, _ = M._walk_phases([_phase(budgetUSD=0)])
    check("mp15 a budget of zero is a finding pointing at the exit: omit the "
          "key for 'no budget', because a zero renders as a phase at 0%",
          len(f) == 1 and "greater than 0" in f[0], f)
    _, f, _ = M._walk_phases([_phase(budgetUSD=True)])
    check("mp16 ...and a boolean budget is a finding too: bool is an int "
          "subclass, so `true` would otherwise pass as the number 1",
          len(f) == 1 and "must be a number" in f[0], f)

    _, f, w = M._walk_phases([_phase(tasks=[_task("T9")])])
    check("mp17 a task id that does not follow its phase's prefix is a "
          "WARNING, never a finding: legacy free-form ids stay legal",
          f == [] and any("phase's prefix" in x for x in w), (f, w))

    _, f, w = M._walk_phases([_phase(tasks=[_task("P0.4-k7m")])])
    check("mp17b a task id carrying a branch suffix (`P0.4-k7m`, minted off the "
          "development branch) FOLLOWS its phase's prefix - the hand-move warning "
          "must not fire on every task a side branch adds",
          not any("phase's prefix" in x for x in w), w)
    _, f, w = M._walk_phases([_phase(tasks=[_task("P0.4-K7M")])])
    check("mp17c ...while a tail outside the suffix alphabet still warns",
          any("phase's prefix" in x for x in w), w)

    # --- _check_areas, the registry half ---
    f, w = M._check_areas({"meta": {"areas": {"app": {"root": "src"}}},
                           "phases": [_phase(area="app")]})
    check("mp18 a registered tag a phase uses is silent",
          f == [] and w == [], "f=%r w=%r" % (f, w))
    f, w = M._check_areas({"meta": {"areas": {"app": {"root": "src"}}},
                           "phases": [_phase(area="ap")]})
    check("mp19 ...and an unregistered tag is a WARNING once the manifest "
          "registers areas at all, because then it is nearly always a typo",
          f == [] and any("has no entry in meta.areas" in x for x in w), w)
    f, w = M._check_areas({"meta": {}, "phases": [_phase(area="ap")]})
    check("mp20 ...while a project that tags freely and registers NOTHING "
          "gets no warning: that is the v0.16 feature used as designed, and "
          "this is the case that fails if the gate goes away",
          f == [] and w == [], "f=%r w=%r" % (f, w))

    # --- the aliases ---
    _names = ("_check_claim", "_check_area_tag", "_check_areas",
              "_walk_phases")
    _forked = [n for n in _names if getattr(_rules, n) is not getattr(M, n)]
    check("mp21 every name `_manifest_rules` re-exports from here IS this "
          "module's function: %r" % (_forked,), _forked == [])
    check("mp22 ...and TERMINAL here is `_manifest_io`'s tuple, not a second "
          "list of the words that mean finished", M.TERMINAL is _mio.TERMINAL)
    _shared = ("_unknown_keys", "_safe_list", "_require_fields", "_check_ado",
               "STATUS", "TESTS_MODE", "RISK", "CLAIM_KEYS", "KNOWN_PHASE",
               "KNOWN_TASK")
    _drift = [n for n in _shared if getattr(M, n) is not getattr(_vocab, n)]
    check("mp23 ...and every word and shape check it reads is "
          "`_manifest_vocab`'s object: %r" % (_drift,), _drift == [])

    # mp24-mp26: the U-BOARD wiring. `_ado_tracked` owns the rule and this file
    # owns whether the walk ASKS it — two separate failures, and the wiring is the
    # one that disappears without a trace: the rule keeps passing its own suite
    # while no manifest is ever graded by it.
    _ph = _phase(tasks=[_task("P0.1")])
    _ph["adoTracked"] = "yes"
    _idx, _f, _w = M._walk_phases([_ph])
    check("mp24 a phase's mistyped `adoTracked` reaches the walk's findings - "
          "the rule lives in `_ado_tracked`, and this is the case that goes red "
          "if the walk stops asking it: %r" % (_f,),
          [x for x in _f if "adoTracked" in x] != [])
    # THE SCOPE HALF, and it is the direction that would go unnoticed: a task
    # inherits its phase's answer and declares nothing, so a finding on a TASK
    # would be the validator refusing a key the resolver never reads.
    _ph2 = _phase(tasks=[_task("P0.1")])
    _ph2["tasks"][0]["adoTracked"] = "yes"
    _idx2, _f2, _w2 = M._walk_phases([_ph2])
    check("mp25 ...while the same value on a TASK raises no adoTracked finding: "
          "the declaration is a phase's alone and a task inherits, so grading it "
          "here would refuse a key nothing reads: %r" % (_f2,),
          [x for x in _f2 if "adoTracked" in x] == [])
    _ph3 = _phase(tasks=[_task("P0.1")])
    _ph3["adoTracked"] = False
    _idx3, _f3, _w3 = M._walk_phases([_ph3])
    check("mp26 ...and a WELL-FORMED declaration is silent, so the check cannot "
          "be satisfied by one that always fires: %r" % (_f3,),
          [x for x in _f3 if "adoTracked" in x] == [])

    # --- tm: a task's timing record, as the walk and the validator read it -----
    # The key is additive: a plan without it must read exactly as before, and a
    # well-formed one must raise nothing - not even the unknown-key warning,
    # which is what a validator whose vocabulary missed the key would say.
    def _tm_stage(**over):
        st = {"kind": "writer", "startedAt": "2026-01-01T00:00:00Z",
              "ms": 1000, "basis": "result:writer", "round": 1}
        st.update(over)
        return st

    def _tm_plan(timing):
        task = _task("P1.1", files=["src/a.ts"], timing=timing)
        return {"meta": {"version": 2, "buildCommands": {"test": "true"}},
                "phases": [_phase(id="P1", testGate=["test"], tasks=[task])],
                "fileIndex": {"src/a.ts": ["P1.1"]}, "bugs": []}

    def _tm_said(found):
        return [x for x in found if "timing" in x]

    _tm_good = {"firstStartedAt": "2026-01-01T00:00:00Z",
                "stages": [_tm_stage(), _tm_stage(kind="gate", runId="r1",
                                                  basis="journal:gate.run")]}
    _tm_f, _tm_w = _rules.validate(_tm_plan(_tm_good))
    _tm_wf, _tm_ww = M._walk_phases(_tm_plan(_tm_good)["phases"])[1:]
    check("tm1 a task carrying a well-formed timing validates with no finding "
          "and no warning naming it - the unknown-key warning included: f=%r "
          "w=%r walk=%r" % (_tm_said(_tm_f), _tm_said(_tm_w),
                            _tm_said(_tm_wf + _tm_ww)),
          _tm_said(_tm_f) == [] and _tm_said(_tm_w) == []
          and _tm_said(_tm_wf + _tm_ww) == [])
    _tm_bare = _tm_plan(None)
    del _tm_bare["phases"][0]["tasks"][0]["timing"]
    _tm_bf, _tm_bw = _rules.validate(_tm_bare)
    check("tm2 ...and a task without the key validates exactly as before: "
          "nothing about timing is asked of a plan that never writes it: "
          "f=%r w=%r" % (_tm_bf, _tm_bw),
          _tm_said(_tm_bf) == [] and _tm_said(_tm_bw) == [])
    _tm_bad = {
        "kind": _tm_stage(kind="lunch"),
        "ms": _tm_stage(ms=-5),
        "basis": dict((k, v) for k, v in _tm_stage().items() if k != "basis"),
    }
    _tm_hits = {}
    for _tm_field, _tm_st in sorted(_tm_bad.items()):
        _tm_t = {"firstStartedAt": "2026-01-01T00:00:00Z",
                 "stages": [_tm_stage(), _tm_st]}
        _tm_hits[_tm_field] = [x for x in _rules.validate(_tm_plan(_tm_t))[0]
                               if "timing" in x]
    check("tm3 a stage with an unknown kind, a negative ms or no basis is a "
          "validator FINDING naming the task and the stage (stages[1], the bad "
          "one, never stages[0]) - one finding each, not a warning: %r"
          % (_tm_hits,),
          all(len(v) == 1 and "P1.1" in v[0] and "stages[1]" in v[0]
              and _tm_field in v[0] for _tm_field, v in _tm_hits.items())
          and sorted(_tm_hits) == ["basis", "kind", "ms"])
    _tm_shape = {
        "not-object": [x for x in _rules.validate(_tm_plan("soon"))[0]
                       if "timing" in x],
        "stages-not-list": [x for x in _rules.validate(_tm_plan(
            {"firstStartedAt": "2026-01-01T00:00:00Z", "stages": "x"}))[0]
            if "timing" in x],
    }
    check("tm4 ...and a timing that is not an object, or whose stages is not a "
          "list, is a finding naming the task rather than a crash or a silent "
          "pass: %r" % (_tm_shape,),
          all(v and all("P1.1" in x for x in v) for v in _tm_shape.values()))

    # --- ta: what a `tests.add` entry NAMES, and where it must name one ---------
    # The schema documents `tests.add` as FREE PROSE, and `audit-task.py`'s
    # `files` union treated every entry as a path on the premise that a tdd
    # task "creates the file it names in tests.add BY DEFINITION". True of the
    # tasks that name one, false of the field: the scope filled up with
    # assertions and `fileIndex` grew keys no path can ever match.
    #
    # EVERY PARSER FIXTURE BELOW IS A STRING THIS REPOSITORY'S OWN PLAN CARRIES,
    # in both shapes. The writer's premise and the suite's fixtures were once
    # written by one hand and encoded one assumption, so the cases agreed with
    # the parser that a sentence is a path - which is what a hand-written
    # fixture costs when it is a mutation of reality.
    _ta_named = [
        ("test_audit_task.py: an append-only widen is accepted on an "
         "in_progress task", "test_audit_task.py"),
        ("check-git-pipeline.py: the route against a real git repository",
         "check-git-pipeline.py"),
        ("tests/test__refs.py: a doc telling you to print output "
         "verbatim", "tests/test__refs.py"),
        ("tests/q.test.ts", "tests/q.test.ts"),
        # Both live `files` entries in this repository's plan, and neither
        # carries an extension - which is the whole reason the dotfile arm
        # exists rather than a bare "must contain a dot" rule.
        (".gitignore: the shard directory is not ignored", ".gitignore"),
        (".gitattributes: assets carry LF only", ".gitattributes"),
    ]
    _ta_wrong = [(e, want, M.tests_add_path(e))
                 for e, want in _ta_named if M.tests_add_path(e) != want]
    check("ta1 the documented `<path>: <what it asserts>` shape yields exactly "
          "its leading path - a bare path with no colon yields itself, and a "
          "DOTFILE counts, because `.gitignore` and `.gitattributes` are both "
          "real entries here and neither has an extension: %r" % (_ta_wrong,),
          _ta_wrong == [])
    _ta_prose = [
        "ado shape cases in validate-manifest --selftest (a1-a4)",
        # BUILT, not written: `_output.prose_number_claims()` reads every `.py`
        # this repo keeps, this suite included, and the live entry really does
        # open with a case count.
        "%d selftest cases incl. exit-code matrix and readiness rule" % (14,),
        "CI runs --gate on this manifest",
        "require-plan selftests a4-a6: custom-path manifest + lock allowed",
        "validator w5: gitRoot/description/details/notes silent",
        "a sub-cent spend renders as <$0.01 through the tile",
        "flaky",
        "P29.3",
        "cli/panel parity: both surfaces agree",
    ]
    _ta_invented = [(e, M.tests_add_path(e))
                    for e in _ta_prose if M.tests_add_path(e) is not None]
    check("ta2 SECOND-DIRECTION CASE: an entry that names no file yields None "
          "and never a token pulled out of prose - a leading word guessed at "
          "would be a path nobody typed, written into `files` and into the "
          "index, which is the same defect one word narrower. Four of these "
          "carry a colon, one is a single word, one ends in a dotted number "
          "and one has a SLASH in its first word, so no single test decides "
          "them all: %r" % (_ta_invented,), _ta_invented == [])
    # The same defect, one shape narrower, and it shipped in the first draft:
    # a separator with no filename after it. Driven then - `--tests-add "n/a"`
    # put `n/a` into `files` AND into `fileIndex`, a key no path can match.
    _ta_bare = ["/", "\\", "n/a", "n/a: not applicable here", "docs/",
                "a//b", "/: nothing"]
    _ta_slipped = [(e, M.tests_add_path(e))
                   for e in _ta_bare if M.tests_add_path(e) is not None]
    check("ta2b ...and a SEPARATOR is not a path either: every segment has to "
          "be non-empty and the last one has to look like a filename, so a "
          "bare `/`, an `n/a` and a trailing-slash directory all name no file. "
          "An entry naming a DIRECTORY names no file, which is exactly what "
          "this is asked: %r" % (_ta_slipped,), _ta_slipped == [])
    check("ta3 ...and `P29.3` is not a filename: an extension has to start "
          "with a LETTER, or a bare id would read as a path the moment "
          "somebody wrote one into the field: %r"
          % (M.tests_add_path("P29.3: the widening lands"),),
          M.tests_add_path("P29.3") is None
          and M.tests_add_path("P29.3: the widening lands") is None)
    check("ta4 ...and a non-string, an empty string and whitespace are all "
          "None rather than a crash: the field is free prose, and a manifest "
          "reaches this parser before anything has graded it: %r"
          % ([M.tests_add_path(v) for v in (None, 7, "", "   ", [])],),
          [M.tests_add_path(v) for v in (None, 7, "", "   ", [])]
          == [None] * 5)

    # --- what a runner printed AS A TEST IT RAN, moved here from
    # `run-test-gate.py` (_TEST_MARKS, _TEST_DIRS, _subject_of, _segments,
    # _is_suite_path) and from `audit-task.py` (_gate_entry_paths), beside
    # `tests_add_path` above - the same filename bound, asked of a different
    # field by two entry points that cannot import one another. -------------
    check("sp1 `is_suite_path` is public here and gained ONE widening in the "
          "move: a pytest `test_` PREFIX outside a test directory reads as a "
          "suite path too - the plan gate's own default `exemptGlobs` already "
          "grants `**/test_*.*` a test-file reading, and this file had none "
          "at all: %r" % (getattr(M, "is_suite_path", None),),
          hasattr(M, "is_suite_path")
          and M.is_suite_path("pkg/test_orders.py") is True)
    check("sp2 ...and the widening is CLASSIFICATION ONLY: `subject_of` stays "
          "SUFFIX-only, because a bare prefix would re-spell a path onto "
          "another file's stem, and an ordinary `testing.py` outside a test "
          "directory still reads as ordinary source - the ALLOW pair this "
          "widening must not touch",
          hasattr(M, "subject_of") and hasattr(M, "is_suite_path")
          and M.subject_of("pkg/test_orders.py") is None
          and M.is_suite_path("src/testing.py") is False)
    # A file whose cases are its own `--selftest` mode is a suite only where
    # the suite command is derived (`_suite_command.is_selftest_file`, from its
    # source or its tests.add entry); a printed path carries neither, so the
    # runner-output reading stays the three signals of a path.
    check("sp2b a file run by its own --selftest mode, its name and directory "
          "marking no test, is NOT a suite path to runner-output "
          "classification - that reading lives where the suite command is "
          "derived: %r" % (M.is_suite_path("tools/gate-parity.py"),),
          M.is_suite_path("tools/gate-parity.py") is False
          and not hasattr(M, "is_selftest_file"))
    check("sp3 `gate_entry_paths` moved here too, beside the filename bound "
          "it shares with `tests_add_path` - a gate entry's flags, selectors "
          "and shard fractions read as what they are and not as paths: %r"
          % (getattr(M, "gate_entry_paths", None),),
          hasattr(M, "gate_entry_paths")
          and M.gate_entry_paths("npm test -- src/a.test.ts")
          == ["src/a.test.ts"]
          and M.gate_entry_paths("yarn test --shard 1/4") == [])
    # A gate entry runs in a POSIX shell, so its words are the ones that shell
    # reads: a quoted path is one word, returned as the name it spells.
    _sq_found = M.gate_entry_paths(
        "pytest -k \"a or b\" 'tests/test old.py' tests/x.py \"tests/d q.py\"")
    check("sp5 `gate_entry_paths` reads a QUOTED path as the one file it "
          "names, unquoted, and a quoted selector as no path at all: %r"
          % (_sq_found,),
          _sq_found == ["tests/test old.py", "tests/x.py", "tests/d q.py"])
    # The direction a read-every-word-through-the-shell mutation breaks: a
    # word carrying no quote is its own spelling, backslash included, exactly
    # as the whitespace split always returned it.
    _sq_plain = M.gate_entry_paths(
        "npm test -- --shard 1/4 src/a.test.ts tests\\win.py e2e.spec")
    check("sp6 an entry with NO quote in it reads exactly as the whitespace "
          "split always read it: %r" % (_sq_plain,),
          _sq_plain == ["src/a.test.ts", "tests\\win.py", "e2e.spec"])
    check("sp4 `TEST_MARKS`, `TEST_DIRS` and `path_segments` are public here "
          "too - the whole group `run-test-gate.py` used to carry under a "
          "leading underscore, MOVED rather than copied",
          hasattr(M, "TEST_MARKS") and ".test" in M.TEST_MARKS
          and hasattr(M, "TEST_DIRS") and "tests" in M.TEST_DIRS
          and hasattr(M, "path_segments")
          and M.path_segments("src/a/b.py") == ["src", "a"])

    # THE RULE, driven through the WALK it now rides - one phase carrying the
    # same offending entry at four statuses, so what separates the verdicts is
    # the status and nothing else about the task.
    _TA_PROSE = "cart total is correct with two stacked percentage discounts"
    _TA_NAMED = "src/cart/total.ts: two stacked percentage discounts"

    def _ta_walk(rows):
        """(findings, warnings) for one phase of `(id, status, mode, entries)`.

        Through `_walk_phases` and not through a rule of its own, which is the
        point of this check's second draft: the check rides the pass that already
        visits every task with its phase, beside the expectRedFirst rule about
        the same field. A rule with a walk of its own was a third pass and a
        second copy
        of this filter.
        """
        tasks = [_task(tid, status=status,
                       tests={"mode": mode, "add": entries,
                              "expectRedFirst": mode == "tdd", "gate": []})
                 for tid, status, mode, entries in rows]
        _idx, _f, _w = M._walk_phases([_phase(status="in_progress",
                                              tasks=tasks)])
        return _f, [x for x in _w if "tests.add" in x]

    _ta_live_f, _ta_live_w = _ta_walk([("P0.1", "pending", "tdd", [_TA_PROSE])])
    _ta_live_one = (_ta_live_f or [""])[0]
    check("ta5 a PENDING tdd task whose tests.add entry names no file is a "
          "FINDING, and the line names the task and the entry - the union "
          "promises commit-scope a path there, so an entry it cannot read is "
          "a case file the task will create and the plan gate will refuse. A "
          "finding and not a warning because the deprecation "
          "COMPATIBILITY.md announced at 2.3.0 is the enforcement 3.0.0 "
          "carries: %r"
          % (_ta_live_f,),
          _ta_live_w == [] and len(_ta_live_f) == 1
          and "P0.1" in _ta_live_one and _TA_PROSE in _ta_live_one
          and "<path>: <what it asserts>" in _ta_live_one)
    check("ta5b ...and the line still carries the BASIS that makes the "
          "refusal checkable rather than an opinion, and it no longer speaks "
          "of a release still to come - that phrasing was only ever true "
          "while 3.0.0 had not shipped: %r"
          % (_ta_live_one[-90:],),
          "COMPATIBILITY.md" in _ta_live_one
          and "FINDING AT 3.0.0" not in _ta_live_one
          and "BECOMES A FINDING" not in _ta_live_one)
    # A related defect, one module over: the first draft emitted
    # `phases[P0].tasks[P0.1]: …`, which is the shape reserved for a task with
    # NO id, so `_warning_groups.locator()` returned None and the line could
    # never be grouped or attributed to its phase - silently opting out of the
    # module built for exactly that. Riding the walk gives it `twhere` for free.
    import _warning_groups as _wg
    _ta_loc = _wg.locator(_ta_live_one)
    check("ta5c ...and the line is ATTRIBUTABLE: `locator()` parses it as a "
          "task-kind line whose ident is the task id, the same shape every "
          "per-item message in this walk carries whether it lands in "
          "findings or warnings - `_wg.collapse()` never reads a finding, but "
          "nothing about the SHAPE itself is warning-only. "
          "`phases[..].tasks[i]` is reserved for a task with no id and parses "
          "as nothing: %r"
          % (_ta_loc,),
          _ta_loc is not None and _ta_loc[0] == "task"
          and _ta_loc[1] == "P0.1"
          and "%s %s: %s" % _ta_loc == _ta_live_one)
    _ta_prog_f, _ta_prog_w = _ta_walk([("P0.1", "in_progress", "tdd",
                                        [_TA_PROSE]),
                                       ("P0.2", "blocked", "tdd",
                                        [_TA_PROSE])])
    check("ta6 ...and so is an in_progress or blocked one: the rule is about "
          "whether a commit can still be graded against the task, and all "
          "three of those states still have one coming: %r" % (_ta_prog_f,),
          len(_ta_prog_f) == 2 and _ta_prog_w == [])
    _ta_done_f, _ta_done_w = _ta_walk([("P0.1", "done", "tdd", [_TA_PROSE]),
                                       ("P0.2", "cancelled", "tdd",
                                        [_TA_PROSE])])
    check("ta7 SECOND-DIRECTION CASE: a DONE or CANCELLED tdd task carrying "
          "the same entry draws nothing - the exemption is part of the rule "
          "rather than a carve-out, because a settled task's tests.add is a "
          "RECORD whose scope stays append-only once settled, so a line there "
          "would be permanent with no remedy: %r" % (_ta_done_w,),
          _ta_done_w == [] and _ta_done_f == [])
    _ta_ok_f, _ta_ok_w = _ta_walk([("P0.1", "pending", "tdd",
                                    [_TA_NAMED, "tests/x.spec.ts"])])
    check("ta8 SECOND-DIRECTION CASE: a pending tdd task whose entries all "
          "name a file is silent, findings and warnings alike - a rule that "
          "fires on the shape it is asking for is a rule somebody routes "
          "around: %r" % ((_ta_ok_f, _ta_ok_w),),
          _ta_ok_f == [] and _ta_ok_w == [])
    _ta_other_f, _ta_other_w = _ta_walk([("P0.1", "pending", "regression",
                                          [_TA_PROSE]),
                                         ("P0.2", "pending", "gate-only",
                                          [_TA_PROSE])])
    check("ta9 SECOND-DIRECTION CASE: the same entry on a REGRESSION or "
          "gate-only task says nothing - the field is free prose and most of "
          "this plan's own entries are that shape, so the parse is total "
          "exactly where the union promises something and best-effort "
          "everywhere else: %r" % ((_ta_other_f, _ta_other_w),),
          _ta_other_f == [] and _ta_other_w == [])
    _ta_notdd_f, _ta_notdd_w = _ta_walk([("P0.1", "pending", "regression",
                                          ["a guard for the total"])])
    _ta_empty_idx, _ta_empty_f, _ta_empty_w = M._walk_phases([])
    check("ta10 a plan with no tdd task, and no phase at all, are both silent "
          "- a legitimate input for a body of behaviour-preserving work, and a "
          "line saying so would print on the starter template: %r"
          % ((_ta_notdd_w, _ta_empty_w),),
          _ta_notdd_f == [] and _ta_notdd_w == []
          and (_ta_empty_f, _ta_empty_w) == ([], []))
    # THE VACUITY GUARD, and its shape CHANGED with the move. While the rule
    # had a walk of its own, two counts off the document caught a walk that
    # read nothing. Inside `_walk_phases` there is no second walk to compare
    # against - a count taken from the pass it grades could not fail, which is
    # this suite's own rule about circular verifications - so what makes the
    # silence above meaningful is that the rule rides the pass every other
    # check rides: the INDEX it builds is the evidence the loop ran, and the
    # dozens of cases above would go red with it.
    _ta_tied_tasks = [_task("P0.1", status="pending",
                            tests={"mode": "tdd", "add": [_TA_PROSE],
                                   "expectRedFirst": True, "gate": []})]
    _ta_tied_idx, _ta_tied_f, _ta_tied_w = M._walk_phases(
        [_phase(status="in_progress", tasks=_ta_tied_tasks)])
    check("ta11 the rule rides the SHARED walk, and the index proves the pass "
          "ran: the same call that raises this finding also records the task "
          "id, so a loop that stopped visiting tasks would take this finding "
          "and every downstream check's evidence with it - which is what "
          "makes silence here mean 'nothing was owed' rather than 'nothing "
          "was read': %r"
          % ((_ta_tied_idx["task_ids"],
              len([x for x in _ta_tied_f if "tests.add" in x])),),
          _ta_tied_idx["task_ids"] == ["P0.1"]
          and len([x for x in _ta_tied_f if "tests.add" in x]) == 1)
    # #6's reconciliation, pinned rather than argued. The expectRedFirst rule
    # asks whether a red-first task named a case AT ALL and reads `expectRedFirst`,
    # which is
    # what DECLARES that intent; this rule asks whether the case it named can be
    # found, and the `files` union it exists for does not read that field at
    # all. So a hand-edited `expectRedFirst: false` exempts one and not the
    # other, and the difference in their guards is the difference in subject.
    _ta_norf = [_task("P0.1", status="pending",
                      tests={"mode": "tdd", "add": [_TA_PROSE],
                             "expectRedFirst": False, "gate": []}),
                _task("P0.2", status="pending",
                      tests={"mode": "tdd", "add": [],
                             "expectRedFirst": False, "gate": []})]
    _ta_rf_idx, _ta_rf_f, _ta_rf_w = M._walk_phases(
        [_phase(status="in_progress", tasks=_ta_norf)])
    check("ta12 `expectRedFirst: false` exempts the expectRedFirst rule and "
          "NOT this one, which is deliberate: that field declares the "
          "red-first intent that rule is about, and the `files` union this "
          "rule exists for never reads "
          "it - so requiring it here would let a hand edit opt a task out of a "
          "rule about a field it has no bearing on: %r"
          % ([x[:60] for x in _ta_rf_f],),
          len([x for x in _ta_rf_f if "tests.add entry names no file" in x]) == 1
          and [x for x in _ta_rf_w if "expectRedFirst and no tests.add" in x]
          == [])
    # #10: a hand-edited string `add` used to yield one warning per non-slash
    # character - ten of them for `"src/a.ts: x"` - which is the warning class
    # people learn to skip. One TYPE finding is the answer, and it is a finding
    # rather than a deprecation because the schema has always declared an array,
    # so a string never validated against it.
    _ta_str = [_task("P0.1", status="pending",
                     tests={"mode": "tdd", "add": "src/a.ts: x",
                            "expectRedFirst": True, "gate": []})]
    _ta_s_idx, _ta_s_f, _ta_s_w = M._walk_phases(
        [_phase(status="in_progress", tasks=_ta_str)])
    check("ta13 a non-array tests.add is ONE type finding and no per-character "
          "warnings - iterating the string produced ten of them, about a shape, "
          "which is exactly the class a reader learns to skip: %r"
          % ((_ta_s_f, [x[:40] for x in _ta_s_w]),),
          len([x for x in _ta_s_f if "tests.add must be an array" in x]) == 1
          and [x for x in _ta_s_w if "names no file" in x] == [])
    _ta_v_f, _ta_v_w = _rules.validate(
        {"meta": {"version": 2}, "phases": [
            _phase(status="in_progress", desiredOutcome="d", testGate=["lint"],
                   tasks=[
                _task("P0.1", status="pending",
                      tests={"mode": "tdd", "add": [_TA_PROSE],
                             "expectRedFirst": True, "gate": []})])]})
    check("ta14 ...and the rule reaches `validate()` through the walk, which is "
          "the only reason any of the above is a gate: read off the FINDING "
          "list with the warnings asserted empty in the same breath - a "
          "manifest whose only defect is this shape no longer validates, "
          "which is the enforcement `COMPATIBILITY.md` named 3.0.0 for: %r"
          % ([x[:70] for x in _ta_v_f],),
          any("names no file" in x for x in _ta_v_f) and _ta_v_w == [])


    # --- the derived gate, read back ---
    _TG_WIDE = ["npm test"]
    _TG_NARROW = ["npm test -- src/a.test.ts"]

    def _tg_walk(pgate, tgate, status="pending", basis=None):
        tests = {"mode": "gate-only", "add": [], "gate": tgate}
        if basis is not None:
            tests["gateBasis"] = basis
        ph = _phase(status="in_progress", testGate=pgate, tasks=[
            _task("P0.1", status=status, tests=tests)])
        _i, _f, _w = M._walk_phases([ph])
        return _f, [x for x in _w if "testGate verbatim" in x]

    _tg_f, _tg_w = _tg_walk(_TG_WIDE, list(_TG_WIDE))
    check("tg1 a task whose tests.gate is its phase's testGate verbatim is "
          "named: /audit:init step 5.3 narrows a task gate to the task's own "
          "paths and reaches the wide one only as its last arm, and until this "
          "line nothing looked at which arm it took: %r" % ((_tg_f, _tg_w),),
          _tg_f == [] and len(_tg_w) == 1 and "task P0.1" in _tg_w[0])
    _tg_nf, _tg_nw = _tg_walk(_TG_WIDE, _TG_NARROW)
    check("tg2 ALLOW CASE: a task whose gate is genuinely narrower than its "
          "phase's says nothing - that is the outcome the rule asks for, so a "
          "line here would fire on the plans that got it right and teach the "
          "reader to skip the class: %r" % ((_tg_nf, _tg_nw),),
          _tg_nf == [] and _tg_nw == [])
    _tg_ef, _tg_ew = _tg_walk([], [])
    check("tg3 ALLOW CASE: a phase with no testGate at all raises nothing, "
          "even though the two empty gates ARE equal - there is no wide gate "
          "for a task to have copied, and a phase nothing can prove done is "
          "`audit-task.py`'s subject rather than this rule's: %r"
          % ((_tg_ef, _tg_ew),),
          _tg_ef == [] and _tg_ew == [])
    _tg_emptytask = _tg_walk(_TG_WIDE, [])[1]
    check("tg4 ...and an EMPTY task gate under a wide phase gate is silent "
          "too: that is a designed state with a report of its own on the two "
          "verbs that write it, and it is the opposite of the defect here: %r"
          % (_tg_emptytask,), _tg_emptytask == [])
    _tg_done = _tg_walk(_TG_WIDE, list(_TG_WIDE), status="done")[1]
    _tg_cancelled = _tg_walk(_TG_WIDE, list(_TG_WIDE), status="cancelled")[1]
    check("tg5 a FINISHED task carrying the wide gate is exempt, on the "
          "red-first rule's reasoning above: its gate has already run, so the "
          "line would name nothing anybody can act on - and the settled tasks "
          "are the bulk of a mature plan, which is how a class gets skipped: %r"
          % ((_tg_done, _tg_cancelled),),
          _tg_done == [] and _tg_cancelled == [])
    # --- ...and what the task RECORDS about why it is wide ---
    # The line used to offer two routes and only one of them existed: narrow it,
    # or write the reason into the task's `description` - which nothing here
    # reads, so an operator who took the advice saw the same line for ever.
    # `tests.gateBasis` is the derivation's own answer as data, and it is what
    # separates a project that cannot narrow from a task that did not.
    _tg_ns = _tg_walk(_TG_WIDE, list(_TG_WIDE), basis="phase-no-spelling")[1]
    check("tg8 a task recording that NOTHING IN THIS PROJECT declares a "
          "path-scoped gate entry is silent: the derivation established there "
          "was no spelling to narrow with, and asking again for a narrowing "
          "nothing can produce is the line that cannot be answered: %r"
          % (_tg_ns,), _tg_ns == [])
    _tg_decl = _tg_walk(_TG_WIDE, list(_TG_WIDE), basis="declared")[1]
    check("tg9 ...and so is a task whose gate a caller NAMED outright - that "
          "is the deliberate wide gate the old line asked for in prose, "
          "recorded through `/audit:task scope --gate`, which is a route this "
          "check actually reads: %r" % (_tg_decl,), _tg_decl == [])
    _tg_np = _tg_walk(_TG_WIDE, list(_TG_WIDE), basis="phase-no-paths")[1]
    check("tg10 SECOND-DIRECTION CASE: the OTHER wide arm still fires, and it "
          "is the one that matters - a sibling records the spelling and this "
          "task named no file to point a gate at, so narrowing IS possible "
          "here and the line says which arm it read: %r" % (_tg_np,),
          len(_tg_np) == 1 and "phase-no-paths" in _tg_np[0])
    _tg_fns = _tg_walk(_TG_WIDE, list(_TG_WIDE), basis="files-no-suite")[1]
    check("tg10b a fix task recording that its files hold NO SUITE is silent: "
          "the wide gate is the answer there, and the line would otherwise "
          "advise narrowing to exactly the files that are no test: %r"
          % (_tg_fns,), _tg_fns == [])
    _tg_unknown = _tg_walk(_TG_WIDE, list(_TG_WIDE), basis="something-newer")[1]
    check("tg11 SECOND-DIRECTION CASE: a word this build does not know is NOT "
          "folded into the two that silence the line - a vocabulary read as an "
          "allow-list would go quiet on every basis a later plugin invents, "
          "which is the direction that loses the warning: %r" % (_tg_unknown,),
          len(_tg_unknown) == 1)
    _tg_prose = _tg_walk(_TG_WIDE, list(_TG_WIDE))[1]
    check("tg12 ...and the line no longer offers the route that changes "
          "nothing it reads: a reason written into the task's `description` is "
          "prose no rule here opens, and advice that cannot work is worse than "
          "no advice: %r" % (_tg_prose,),
          len(_tg_prose) == 1 and "description" not in _tg_prose[0]
          and "scope" in _tg_prose[0])
    _tg_blank = _tg_walk(_TG_WIDE, ["npm test", "  "])[1]
    check("tg6 a blank entry beside the copy does not buy a task out of the "
          "rule: both sides normalise to the entries that will actually run, "
          "so the pair orders the same one command and is the same gate: %r"
          % (_tg_blank,), len(_tg_blank) == 1)
    _tg_vf, _tg_vw = _rules.validate(
        {"meta": {"version": 2}, "phases": [
            _phase(status="in_progress", testGate=_TG_WIDE, tasks=[
                _task("P0.1", status="pending",
                      tests={"mode": "gate-only", "add": [],
                             "gate": list(_TG_WIDE)})])]})
    check("tg7 ...and it reaches `validate()` through the walk as a WARNING "
          "with the findings empty in the same breath: some tasks legitimately "
          "want the wide gate, and a validator that refused a plan written "
          "before this rule existed is one people stop running: %r"
          % ([x[:70] for x in _tg_vw],),
          _tg_vf == []
          and len([x for x in _tg_vw if "testGate verbatim" in x]) == 1)
    # The two routes the line offers go through `scope --gate`, which refuses a
    # list leaving out a held entry unless `--replace` says the drop is meant.
    # A narrowed list leaves out held entries by definition, so the narrowing
    # route has to carry `--replace`; declaring the wide gate as the answer
    # restates the same list, drops nothing, and takes a bare `--gate`.
    _tg_route = _tg_walk(_TG_WIDE, list(_TG_WIDE))[1]
    _tg_line = _tg_route[0] if len(_tg_route) == 1 else ""
    check("tg13 the narrowing route the line prescribes is the call `scope` "
          "accepts - `--gate \"<command>\" --replace` - and the declaring "
          "route restates the phase's entries with a bare `--gate`, so "
          "neither is a call the verb refuses: %r" % (_tg_route,),
          "--gate \"<command>\" --replace" in _tg_line
          and "--gate \"<each entry of the phase gate>\"" in _tg_line
          and _tg_line.count("--replace") == 1)

    # --- wgv: a derived wide gate the recorded spelling has made stale -------
    # A task stored before the project recorded how to run a subset carries the
    # phase's gate with `phase-no-spelling`; tg8 keeps that silent while no
    # spelling exists. Once one does, a pending task whose derivation now
    # narrows is a stale derived value, and `settle` is the verb that writes it.
    _wg_suite = "tests/test_a.py: the case"

    def _wg_tdd(tid, basis="phase-no-spelling", gate=None, add=None, **kw):
        return _task(tid, tests={
            "mode": "tdd", "add": [_wg_suite] if add is None else add,
            "expectRedFirst": True,
            "gate": ["test"] if gate is None else gate, "gateBasis": basis},
            attempts=kw.pop("attempts", 0), **kw)

    def _wg_plan(spelled, tasks):
        meta = {"version": 2, "buildCommands": {"test": "true"}}
        if spelled:
            meta["phaseGate"] = {"derived": {
                "listing": {"all": "lister --all",
                            "related": "lister --related {paths}"},
                "spelling": "runner {paths}",
                "verifiedOn": {"command": "echo v", "answer": "v"}}}
        return {"meta": meta, "phases": [
            _phase(status="in_progress", testGate=["test"], tasks=tasks)]}

    def _wg_lines(plan):
        f, w = _rules.validate(plan)
        return f, [x for x in w if "settle" in x and "P0." in x]

    _wg_all = [
        _wg_tdd("P0.1"),                                       # stale
        _wg_tdd("P0.2", basis="declared"),
        _wg_tdd("P0.3", basis="cleared", gate=[]),
        _wg_tdd("P0.4", status="in_progress", attempts=1,
                startedAt="2026-01-01T00:00:00Z"),
        _wg_tdd("P0.5", attempts=1),                           # put back
        _wg_tdd("P0.6", add=[]),                               # still wide
    ]
    _wg_f, _wg_w = _wg_lines(_wg_plan(True, _wg_all))
    check("wgv1 with a spelling recorded, the validator warns about the ONE "
          "pending, never-attempted task whose stored wide gate the derivation "
          "now narrows, names `settle`, and says nothing about a declared or "
          "cleared gate, a started task, a task put back after an attempt, or "
          "one whose derivation still gives the wide gate: f=%r w=%r"
          % (_wg_f, _wg_w),
          len(_wg_w) == 1 and "P0.1" in _wg_w[0]
          and not any(t in _wg_w[0] for t in
                      ("P0.2", "P0.3", "P0.4", "P0.5", "P0.6")))
    _wg_nf, _wg_nw = _wg_lines(_wg_plan(False, _wg_all))
    check("wgv2 SECOND DIRECTION: the same tasks under a plan that records NO "
          "spelling draw no such line - the wide gate is still the "
          "derivation's answer there, which tg8 holds: %r" % (_wg_nw,),
          _wg_nw == [])

    # --- jp: a value that is several entries joined by commas ----------------
    # One predicate for the validator's joined-key warning and the verb's
    # list-flag reader: the value holds two or more comma parts and EVERY part
    # names an entry on its own. A literal comma inside an entry - an
    # argument, or prose - leaves a part that names none.
    _jp_keys = ("lint", "test")
    _jp_rows = [
        ("lint,test", ["lint", "test"]),
        (" lint , test ", ["lint", "test"]),
        ("lint,tset", None),
        ("lint", None),
        ("eslint a.ts,b.ts", None),
        ("lint,,test", None),
        ("", None),
    ]
    _jp_bad = [(v, want, M.joined_entry_parts(v, lambda p: p in _jp_keys))
               for v, want in _jp_rows
               if M.joined_entry_parts(v, lambda p: p in _jp_keys) != want]
    check("jp1 `joined_entry_parts` returns the parts only when every comma "
          "part names an entry - a typo part, a lone entry, an argument "
          "carrying a comma, an empty part and an empty value all return "
          "None; rows that disagree: %r" % (_jp_bad,), _jp_bad == [])

    # A tests.add entry is `<path>` or `<path>: <what it asserts>`, and the
    # prose half may carry a comma and a file name of its own. Once a part
    # carries prose, a later part is a second entry only when it opens with
    # `<path>:` too; a bare file name after it is the sentence going on.
    _jt_rows = [
        ("tests/a.py,tests/b.py", ["tests/a.py", "tests/b.py"]),
        ("tests/a.py: sums x,tests/b.py: rounds y",
         ["tests/a.py: sums x", "tests/b.py: rounds y"]),
        ("tests/a.py, tests/b.py: rounds y",
         ["tests/a.py", "tests/b.py: rounds y"]),
        ("tests/test_x.py: reads _config.py, _deps.py", None),
        ("tests/a.py: sums x, tests/b.py", None),
        ("tests/a.py: asserts x, y and z", None),
        ("tests/a.py", None),
        ("tests/a.py,,tests/b.py", None),
    ]
    _jt_bad = [(v, want, M.joined_tests_add_parts(v)) for v, want in _jt_rows
               if M.joined_tests_add_parts(v) != want]
    check("jp2 `joined_tests_add_parts` reads a value as several tests.add "
          "entries only when each part is a whole entry: bare paths, or "
          "`<path>: <text>` parts, or bare paths then described ones - a bare "
          "file name AFTER a described part is that part's prose, so the "
          "value is one entry; rows that disagree: %r" % (_jt_bad,),
          _jt_bad == [])

    # --- tr: what a ONE-SHOT REPAIR may do to an entry written before the rule --
    # The finding above refuses, and a refusal with no migration behind it
    # strands every plan written before the rule. `repair-tests-add.py` is that
    # migration and this is the derivation under it: the ONLY path it may write
    # is one the entry itself already spells, so the cases below are mostly
    # about what it REFUSES to read as a path.
    _tr_graded = [
        # (task, graded?) - the filter the walk and the migration share, so a
        # repair cannot be offered for an entry nothing warned about.
        (_task("P0.1", status="pending",
               tests={"mode": "tdd", "add": ["x"]}), True),
        (_task("P0.2", status="in_progress",
               tests={"mode": "tdd", "add": ["x"]}), True),
        (_task("P0.3", status="blocked",
               tests={"mode": "tdd", "add": ["x"]}), True),
        (_task("P0.4", status="done",
               tests={"mode": "tdd", "add": ["x"]}), False),
        (_task("P0.5", status="cancelled",
               tests={"mode": "tdd", "add": ["x"]}), False),
        (_task("P0.6", status="pending",
               tests={"mode": "regression", "add": ["x"]}), False),
        (_task("P0.7", status="pending",
               tests={"mode": "gate-only", "add": ["x"]}), False),
        (_task("P0.8", status="pending"), False),
        (_task("P0.9", status="pending", tests="nope"), False),
        ("not a task", False),
    ]
    _tr_filter = [(t.get("id") if isinstance(t, dict) else t, want,
                   M.tests_add_graded(t))
                  for t, want in _tr_graded if M.tests_add_graded(t) != want]
    check("tr1 `tests_add_graded` is the ONE filter the walk's finding and the "
          "migration both read: tdd and not settled, in both directions - a "
          "second expression of it would offer to repair entries nothing "
          "complained about, or skip ones flagged on every run, and the "
          "neighbouring rule about this same field was born as exactly such a "
          "copy and had drifted before anyone read the two together: %r"
          % (_tr_filter,), _tr_filter == [])
    _tr_walked = M._walk_phases([_phase(status="in_progress", tasks=[
        t for t, _want in _tr_graded if isinstance(t, dict)])])[1]
    _tr_flagged = sorted(set(
        _wg.locator(x)[1] for x in _tr_walked
        if "tests.add entry names no file" in x and _wg.locator(x)))
    check("tr2 ...and the WALK really reads it: the tasks flagged over one "
          "phase are exactly the ones the filter accepts, so the migration's "
          "offer and the validator's complaint cannot come apart: %r"
          % (_tr_flagged,),
          _tr_flagged == sorted(t["id"] for t, want in _tr_graded
                                if want and isinstance(t, dict)))
    _tr_mentions = [
        ("a case in tests/cart.spec.ts for stacked discounts",
         ["tests/cart.spec.ts"]),
        ("covers `tests/test__refs.py` end to end",
         ["tests/test__refs.py"]),
        ("see (src/cart/total.ts), which rounds half-up",
         ["src/cart/total.ts"]),
        ("tests/a.spec.ts asserts what src/a.ts computes",
         ["tests/a.spec.ts", "src/a.ts"]),
        ("tests/a.spec.ts twice: tests/a.spec.ts again",
         ["tests/a.spec.ts"]),
    ]
    _tr_read = [(e, want, M.tests_add_mentions(e))
                for e, want in _tr_mentions if M.tests_add_mentions(e) != want]
    check("tr3 a path an entry MENTIONS is read out of it, wrapping punctuation "
          "and backticks stripped, deduped, in the order the entry names them - "
          "moving an author's own token to the front is reading the entry, "
          "which is the only derivation that is not an invention: %r"
          % (_tr_read,), _tr_read == [])
    _tr_prose = [
        # ORDINARY PROSE, and every one of these passes the FILENAME test on its
        # own: `e.g.` is a dot and a letter. The separator is what refuses them.
        "e.g. the total is wrong", "i.e. rounding, not truncation",
        "Node.js rounds this differently", "in the U.S. locale",
        "flaky", "P29.3: the widening lands",
        "ado shape cases in validate-manifest --selftest (a1-a4)",
        "CI runs --gate on this manifest",
        # A SEPARATOR with no filename after it, which the lead rule already
        # refuses and this must refuse for the same reason.
        "n/a", "the docs/ directory", "a//b is not a path",
    ]
    _tr_invented = [(e, M.tests_add_mentions(e))
                    for e in _tr_prose if M.tests_add_mentions(e)]
    check("tr4 SECOND-DIRECTION CASE: ordinary prose mentions NO path, and the "
          "bound on a mention is stricter than the bound on a declaration for "
          "exactly this reason - a lead token is a declaration and a filename "
          "is enough, a token inside a sentence is a mention and must carry a "
          "separator too, or `e.g.` becomes a path nobody typed: %r"
          % (_tr_invented,), _tr_invented == [])
    _tr_partial = ["the case at a/b.py:12 covers it",
                   "documented at https://example.com/rounding.html"]
    _tr_truncated = [(e, M.tests_add_mentions(e))
                     for e in _tr_partial if M.tests_add_mentions(e)]
    check("tr5 SECOND-DIRECTION CASE: a token that is not the WHOLE answer "
          "names nothing - a line suffix and a URL scheme both parse to a "
          "prefix of themselves, and writing that prefix would be this "
          "migration inventing the path it exists not to invent: %r"
          % (_tr_truncated,), _tr_truncated == [])
    _tr_ok = ["src/cart/total.ts: two stacked percentage discounts",
              "tests/q.test.ts", ".gitignore: the shard directory is ignored"]
    _tr_touched = [(e, M.tests_add_repair(e)) for e in _tr_ok
                   if M.tests_add_repair(e) != (M.REPAIR_NAMED, None)]
    check("tr6 SECOND-DIRECTION CASE: an entry ALREADY in the documented shape "
          "is left exactly alone - a migration that rewrites what it is "
          "migrating to would churn every plan it is run on and would make the "
          "second run differ from the first: %r" % (_tr_touched,),
          _tr_touched == [])
    _TR_LOOSE = "a case in tests/cart.spec.ts for stacked discounts"
    _tr_verdict, _tr_new = M.tests_add_repair(_TR_LOOSE)
    check("tr7 an entry that spells its path in prose is REWRITTEN to open with "
          "it, and the entry comes back as the TAIL of its own replacement: "
          "nothing its author wrote is lost, which is what lets a reader trust "
          "the result by looking at it and what makes the rewrite safe on a "
          "task already under way - a prefix can only ADD to the paths an "
          "entry names: %r" % (_tr_new,),
          _tr_verdict == M.REPAIR_REWRITE
          and _tr_new == "tests/cart.spec.ts: " + _TR_LOOSE
          and _tr_new.endswith(_TR_LOOSE))
    check("tr8 ...and the replacement is a ROUND TRIP through the rule being "
          "repaired to: `tests_add_path` reads back exactly the path the entry "
          "mentioned, so the repair produces the shape the validator asks for "
          "rather than one that merely looks like it: %r"
          % (M.tests_add_path(_tr_new),),
          M.tests_add_path(_tr_new) == "tests/cart.spec.ts")
    _TR_NONE = "the cart total is right with two stacked percentage discounts"
    check("tr9 SECOND-DIRECTION CASE: an entry naming no file is UNNAMED with "
          "no replacement at all - never a path derived from the task's files, "
          "from a naming convention or from the phase. A sentence is visibly "
          "not a path; a wrong path is not, and it is the wrong one that "
          "reaches `files` and the fileIndex: %r"
          % (M.tests_add_repair(_TR_NONE),),
          M.tests_add_repair(_TR_NONE) == (M.REPAIR_UNNAMED, None))
    _TR_TWO = "tests/a.spec.ts asserts what src/a.ts computes"
    check("tr10 SECOND-DIRECTION CASE: an entry naming more than one file is "
          "AMBIGUOUS and is handed back, not resolved by taking the first - "
          "picking one would be a convention this field has never had, and the "
          "author is the only reader who knows which holds the case: %r"
          % (M.tests_add_repair(_TR_TWO),),
          M.tests_add_repair(_TR_TWO) == (M.REPAIR_AMBIGUOUS, None))
    check("tr11 ...while the SAME path named twice is one path, so a sentence "
          "that repeats its file is repairable rather than refused: %r"
          % (M.tests_add_repair("tests/a.spec.ts twice: tests/a.spec.ts "
                                "again"),),
          M.tests_add_repair("tests/a.spec.ts twice: tests/a.spec.ts again")[0]
          == M.REPAIR_REWRITE)
    check("tr13 ...and the FINDING itself names the migration - a refusal "
          "over a plan generated before the shape was asked for strands the "
          "plan unless the line that reports it also says what to run: %r"
          % (_ta_live_one[-170:],),
          "repair-tests-add.py" in _ta_live_one)
    _tr_junk = [M.tests_add_repair(v) for v in (None, 7, "", "   ", [])]
    check("tr12 a non-string, an empty string and whitespace are UNNAMED "
          "rather than a crash: the field is free prose and a migration reaches "
          "a manifest before anything has graded it: %r" % (_tr_junk,),
          _tr_junk == [(M.REPAIR_UNNAMED, None)] * 5)

    # --- what a review recorded (`rv*`) ---
    # A finding with no shape is one no later run can act on. The rule is a
    # WARNING throughout, and `rv2` is the case that says so out loud.
    _rv_good = {"id": 1, "severity": "med", "file": "src/a.ts:10-12",
                "issue": "unescaped input", "resolution": "escape it"}

    def _rv(review):
        _idx, _f, _w = M._walk_phases([_phase(review=review)])
        return _f, _w

    _f, _w = _rv({"findings": [_rv_good]})
    check("rv1 a finding carrying the whole shape says nothing - without this "
          "floor every case below would pass against a rule that warns about "
          "everything: %r" % (_w,),
          _f == [] and _w == [])

    _f, _w = _rv({"findings": ["the login form does not escape its input"]})
    check("rv2 a plain-string finding is a WARNING and the phase stays VALID. "
          "This is the whole back-compat contract: every plan written before "
          "the shape carries free text, and a validator that refused documents "
          "the product itself wrote is one people stop running. Asserted on the "
          "findings list being EMPTY, not merely on a warning being present - a "
          "version that emitted both would pass a presence check: %r / %r"
          % (_f, _w),
          _f == [] and len(_w) == 1 and "not a finding object" in _w[0])

    _f, _w = _rv({"findings": [{"id": 2, "severity": "med",
                                "file": "src/a.ts"}]})
    check("rv3 a finding missing fields NAMES them, in a stable order, so the "
          "line is the repair: %r" % (_w,),
          _f == [] and len(_w) == 1
          and "missing issue, resolution" in _w[0])

    _f, _w = _rv({"findings": [dict(_rv_good, severity="medium")]})
    check("rv4 a severity outside the vocabulary is named WITH the vocabulary. "
          "'medium' rather than a nonsense word on purpose: the near-miss is "
          "the one a reader argues with, and the line has to answer it: %r"
          % (_w,),
          _f == [] and len(_w) == 1 and "'medium'" in _w[0]
          and "low, med, high" in _w[0])

    _f, _w = _rv({"preExistingNotCharged": [{"id": 3}]})
    check("rv5 the other list the review block holds findings in is graded the "
          "same way - one record shape, or a reader that can parse one list and "
          "not the other is two readers: %r" % (_w,),
          _f == [] and len(_w) == 1 and "preExistingNotCharged" in _w[0])

    _idx, _f, _w = M._walk_phases([
        _phase(id="P1", review={"findings": ["a"]}),
        _phase(id="P2", review={"findings": ["b", "c"]})])
    _rv_bodies = set(line.split(": ", 1)[1] for line in _w)
    check("rv6 two phases with the same problem produce the SAME warning body, "
          "so `_warning_groups` folds them into one line - and one finding at a "
          "time is what buried the warning standing next to it the last time a "
          "per-item rule met a real manifest: %r" % (sorted(_rv_bodies),),
          _f == [] and len(_w) == 2 and len(_rv_bodies) == 1)

    _f, _w = _rv({"findings": "not a list"})
    check("rv7 a review whose findings are not a list, and a review that is not "
          "an object, say nothing rather than raising: the validator's contract "
          "is that it never raises on arbitrary input, and a finding-shape rule "
          "is reached on documents nothing has graded yet: %r"
          % (_w + _rv("nope")[1],),
          _f == [] and _w == [] and _rv("nope") == ([], []))

    check("rv8 the vocabulary and the field list are the SAME objects "
          "`_manifest_rules` re-exports, so a consumer reaching them through "
          "the import it already spells cannot get a second opinion",
          _rules.FINDING_FIELDS is M.FINDING_FIELDS
          and _rules.FINDING_SEVERITY is M.FINDING_SEVERITY
          and _rules._check_review is M._check_review)

    # --- gate entries that are several entries, and running phases that ------
    # --- state no outcome or run no gate --------------------------------------
    # ADDITIVE WARNINGS, NEVER FINDINGS: each is a state a plan may be in on
    # purpose (an empty gate is designed), so the line names it and refuses
    # nothing. Every rule here has its allow case beside it.
    _gw_build = {"lint": "echo l", "typecheck": "echo t", "test": "echo 1 passed"}

    def _gw(pgate, tgate=None, status="in_progress", outcome="ship it",
            tstatus="in_progress", build=None):
        tests = {"mode": "gate-only", "add": []}
        if tgate is not None:
            tests["gate"] = tgate
        ph = _phase(status=status, testGate=pgate, tasks=[
            _task("P0.1", status=tstatus, tests=tests)])
        if outcome is not None:
            ph["desiredOutcome"] = outcome
        _f, _w = _rules.validate({"meta": {"version": 2, "buildCommands":
                                           _gw_build if build is None
                                           else build},
                                  "phases": [ph], "fileIndex": {}, "bugs": []})
        return _f, _w

    _gw_f, _gw_w = _gw(["lint,typecheck,test"])
    _gw_hit = [x for x in _gw_w if "commas into ONE entry" in x]
    check("gw1 a testGate entry `lint,typecheck,test` whose every part IS a "
          "buildCommands key is ONE shell command no shell can find - the "
          "warning names the entry and the split spelling, and nothing is "
          "refused: %r" % ((_gw_f, _gw_hit),),
          _gw_f == [] and len(_gw_hit) == 1
          and "'lint,typecheck,test'" in _gw_hit[0]
          and '["lint", "typecheck", "test"]' in _gw_hit[0])
    _gw_tf, _gw_tw = _gw(["lint"], tgate=["lint,test"])
    check("gw2 ...and the same on a task's tests.gate, naming the task: %r"
          % ([x for x in _gw_tw if "commas into ONE entry" in x],),
          len([x for x in _gw_tw if "commas into ONE entry" in x
               and "task P0.1" in x]) == 1)
    _gw_done = _gw(["lint"], tgate=["lint,test"], tstatus="done")[1]
    _gw_fin = _gw(["lint,test"], status="done", tstatus="done")[1]
    check("gw2b ALLOW: a FINISHED task's or phase's gate has already run, so the "
          "line would name nothing anybody can act on - this repo's own plan "
          "carries such an entry, on a done task: %r"
          % ([x for x in _gw_done + _gw_fin if "commas into ONE entry" in x],),
          not [x for x in _gw_done + _gw_fin if "commas into ONE entry" in x])
    _gw_af, _gw_aw = _gw(["lint", "npx eslint a.ts,b.ts", "lint,deploy"],
                         build=dict(_gw_build, **{"a,b": "echo ab"}))
    # `a` and `b` are keys too, so only the entry being a key ITSELF keeps
    # this one quiet.
    _gw_aw2 = _gw(["a,b"], build=dict(_gw_build, **{"a,b": "echo ab",
                                                    "a": "echo a",
                                                    "b": "echo b"}))[1]
    check("gw3 ALLOW, three ways: a literal command holding a comma, an entry "
          "only PART of which names a key, and an entry that is itself a key "
          "are all left alone - only an entry whose every part is a key is the "
          "split spelling written as one: %r"
          % ([x for x in _gw_aw + _gw_aw2 if "commas into ONE entry" in x],),
          not [x for x in _gw_aw + _gw_aw2 if "commas into ONE entry" in x])

    _gw_nf, _gw_nw = _gw(["lint"], outcome=None)
    _gw_bw = _gw(["lint"], outcome="   ")[1]
    check("gw4 a RUNNING phase with no desiredOutcome, or a blank one, is "
          "named - sign-off grades a phase against it: %r"
          % ([x for x in _gw_nw + _gw_bw if "desiredOutcome" in x],),
          len([x for x in _gw_nw if "desiredOutcome" in x]) == 1
          and len([x for x in _gw_bw if "desiredOutcome" in x]) == 1)
    _gw_dw = _gw(["lint"], outcome=None, status="done", tstatus="done")[1]
    _gw_sw = _gw(["lint"])[1]
    _gw_uw = _gw(["lint"], outcome=None, status="pending", tstatus="pending")[1]
    check("gw5 ALLOW: a FINISHED phase with no outcome is history nobody can "
          "act on, a phase not yet running has not reached the sign-off that "
          "reads it, and a phase that states one says nothing: %r"
          % ([x for x in _gw_dw + _gw_sw + _gw_uw if "desiredOutcome" in x],),
          not [x for x in _gw_dw + _gw_sw + _gw_uw if "desiredOutcome" in x])

    _gw_ew = _gw([])[1]
    _gw_pw = _gw([], tgate=None, status="in_progress", tstatus="pending")[1]
    check("gw6 a RUNNING phase (derived: a task in flight) with an EMPTY "
          "testGate is named, as a designed state and not a fault - its "
          "sign-off rests on review alone: %r"
          % ([x for x in _gw_ew + _gw_pw if "EMPTY testGate" in x],),
          len([x for x in _gw_ew if "EMPTY testGate" in x]) == 1
          and len([x for x in _gw_pw if "EMPTY testGate" in x]) == 1)
    _gw_qw = _gw([], status="pending", tstatus="pending")[1]
    _gw_gw = _gw(["lint"])[1]
    check("gw7 ALLOW: a phase that is not running, and a running one with a "
          "gate, say nothing about the gate: %r"
          % ([x for x in _gw_qw + _gw_gw if "EMPTY testGate" in x],),
          not [x for x in _gw_qw + _gw_gw if "EMPTY testGate" in x])
    _gw_sd = _gw([], outcome=None, status="in_progress", tstatus="done")[1]
    check("gw8 a phase whose tasks are all finished and whose SIGN-OFF IS DUE "
          "is still asked both questions - that is the moment sign-off reads "
          "the outcome and runs the gate, so a rule that went quiet there "
          "would go quiet exactly when it matters: %r"
          % ([x for x in _gw_sd if "desiredOutcome" in x
              or "EMPTY testGate" in x],),
          _mio.signoff_due(_phase(status="in_progress", tasks=[
              _task("P0.1", status="done")]))
          and len([x for x in _gw_sd if "desiredOutcome" in x]) == 1
          and len([x for x in _gw_sd if "EMPTY testGate" in x]) == 1)
    # --- `outputs`: the only key on a task that can WIDEN the plan gate -------
    # A FINDING AND NOT A WARNING, which is the decision rather than an
    # oversight: a warning leaves the entry in the file, and the gate would then
    # be deciding for itself which half of the plan to believe.
    _i, f, _w = M._walk_phases([_phase(tasks=[
        _task("P0.1", outputs=["docs/audit/evidence/**", "docs/reports/*.md"])])])
    check("mo1 an anchored pattern is clean - which is the case that fails if "
          "the rule ever refuses everything and makes the key useless",
          f == [], f)
    _i, f, _w = M._walk_phases([_phase(tasks=[_task("P0.1", outputs=["**"])])])
    check("mo2 ...and a pattern reaching the whole tree is a FINDING naming the "
          "entry: a task that covers the whole tree turns the plan gate off "
          "through the door built to keep it on, and a warning would leave it "
          "in the file: %r" % (f,),
          len(f) == 1 and "'**'" in f[0] and "outputs" in f[0])
    _i, f, _w = M._walk_phases([_phase(tasks=[
        _task("P0.1", outputs="docs/**")])])
    check("mo3 a non-array `outputs` is the SHAPE finding this level owes, "
          "which is why the rule module declines to give it - two sentences "
          "about one mistake in front of the reader: %r" % (f,),
          any("must be an array" in x for x in f))
    check("mo4 the rule this walk asks is `_task_outputs`' own function and "
          "not a second reading of 'too wide' - the writer, this walk and the "
          "plan gate are three readers of ONE expression, and the half that is "
          "easiest to relax is a copy in the validator",
          M._touts.output_problems is not None
          and M._touts.output_problems(["**"])[0][0] == "**")

    # A MOVEDFROM CHAIN THE ALLOCATOR WOULD NEVER HAVE MADE: an old id a live task
    # holds, or one two chains both claim. Verb-made plans cannot reach either;
    # a hand edit can, and the evidence join would then move runs silently.
    _i, _f, w = M._walk_phases([_phase(id="P0", tasks=[
        _task("P0.1"),
        _task("P0.2", movedFrom={"id": "P0.1", "phase": "P0", "at": "t"}),
        _task("P0.3", movedFrom={"id": "P9.1", "phase": "P9", "at": "t"}),
        _task("P0.4", movedFrom={"id": "P8.1", "phase": "P8", "at": "t",
                                 "previous": {"id": "P9.1", "phase": "P9"}})])])
    _mw = [x for x in w if "movedFrom" in x and ("live task" in x or "both" in x)]
    check("mo5 a movedFrom id a live task holds, and one two chains both claim, "
          "are each WARNED about by name: %r" % (_mw,),
          len(_mw) == 2 and any("P0.1" in x for x in _mw)
          and any("P9.1" in x for x in _mw))
    _i, _f, w = M._walk_phases([_phase(id="P0", tasks=[
        _task("P0.2", movedFrom={"id": "P1.1", "phase": "P1", "at": "t",
                                 "previous": {"id": "P2.1", "phase": "P2"}})])])
    check("mo6 SECOND DIRECTION: a clean chain draws neither: %r" % (w,),
          not [x for x in w if "live task" in x or "both" in x])

    # --- the one phase-gate default -------------------------------------------
    check("pg1 `phase_gate_default` exists and puts `always` FIRST, then every "
          "OTHER buildCommands key in buildCommands order: %r"
          % (getattr(M, "phase_gate_default", None)
             and M.phase_gate_default(
                 {"buildCommands": {"test": "x", "lint": "y", "coverage": "z"},
                  "phaseGate": {"always": ["lint"]}}),),
          hasattr(M, "phase_gate_default")
          and M.phase_gate_default(
              {"buildCommands": {"test": "x", "lint": "y", "coverage": "z"},
               "phaseGate": {"always": ["lint"]}})["entries"]
          == ["lint", "test", "coverage"])
    check("pg2 ...and `exclude` naming every key with no `always` empties the "
          "default - the mutation to prove this is watched, not merely "
          "asserted (skip the empty check -> red)",
          hasattr(M, "phase_gate_default")
          and M.phase_gate_default(
              {"buildCommands": {"test": "x", "lint": "y", "coverage": "z"},
               "phaseGate": {"exclude": ["test", "lint", "coverage"]}})
              ["entries"] == [])
    check("pg3 ...and with NO meta.phaseGate at all, the default is every "
          "buildCommands key, in buildCommands order - byte-identical to "
          "before this field existed (mutation: sort the keys -> red)",
          hasattr(M, "phase_gate_default")
          and M.phase_gate_default(
              {"buildCommands": {"zeta": "x", "alpha": "y", "mid": "z"}})
              ["entries"] == ["zeta", "alpha", "mid"])
    check("pg4 `phase_gate_suite_gap` answers the CERTAIN arm with no evidence "
          "at all: a default emptied by `exclude` with no `always` runs no "
          "suite, whatever the ledger says",
          hasattr(M, "phase_gate_suite_gap")
          and M.phase_gate_suite_gap(
              {"meta": {"buildCommands":
                        {"test": "x", "lint": "y", "coverage": "z"},
                        "phaseGate":
                        {"exclude": ["test", "lint", "coverage"]}}})
              is not None
          and "phase gate runs no suite" in M.phase_gate_suite_gap(
              {"meta": {"buildCommands":
                        {"test": "x", "lint": "y", "coverage": "z"},
                        "phaseGate":
                        {"exclude": ["test", "lint", "coverage"]}}}))
    check("pg5 ...and WITHOUT exclude the default is today's set, so the gap "
          "is never asked - a manifest with no phaseGate at all draws no "
          "'runs no suite' sentence",
          hasattr(M, "phase_gate_suite_gap")
          and M.phase_gate_suite_gap(
              {"meta": {"buildCommands": {"test": "x"}}}) is None)
    check("pg6 a blank-string buildCommands key never enters the default gate, "
          "with no meta.phaseGate at all (mutation: drop the build_keys filter "
          "-> red)",
          hasattr(M, "phase_gate_default")
          and M.phase_gate_default(
              {"buildCommands": {"": "x", "lint": "y"}})["entries"]
          == ["lint"])
    _ro_meta = {"buildCommands": {"test": "x", "notes": "review-only: read it",
                                  "claimsMatchCode": "python3 check.py"},
                "phaseGate": {"always": ["notes", "test"]}}
    _ro = M.phase_gate_default(_ro_meta) if hasattr(M, "phase_gate_default") else {}
    check("pg7 a value declaring itself `review-only:` and a catalog read-only "
          "key never enter the default gate, `always` included, and the skip "
          "is returned by name: %r" % (_ro,),
          _ro.get("entries") == ["test"]
          and sorted(_ro.get("reviewOnly") or []) == ["claimsMatchCode", "notes"])
    check("pg8 ALLOW: `is_review_only` reads the prefix only, any case, and a "
          "command merely mentioning it is a command: %r"
          % ([getattr(M, "is_review_only", lambda v: "missing")(v)
              for v in ("review-only: x", "  Review-Only: x", "pytest",
                        "echo review-only: x", None, "")],),
          [getattr(M, "is_review_only", lambda v: "missing")(v)
           for v in ("review-only: x", "  Review-Only: x", "pytest",
                     "echo review-only: x", None, "")]
          == [True, True, False, False, False, False])
    # --- a sign-off step is not a gate command ----------------------------------
    _so_cmds = {"test": "x", "lint": "y", "lintProbe": "python3 tools/probe.py"}
    _so = M.phase_gate_default({"buildCommands": _so_cmds}) \
        if hasattr(M, "phase_gate_default") else {}
    check("pg9 a plan naming `lintProbe` and no phaseGate defaults a new "
          "phase's gate WITHOUT it, ordinary keys kept in buildCommands order, "
          "and the skip is returned by name and named in the basis: %r" % (_so,),
          _so.get("entries") == ["test", "lint"]
          and _so.get("signoffOnly") == ["lintProbe"]
          and "lintProbe" in (_so.get("basis") or "")
          and "sign-off" in (_so.get("basis") or ""))
    _so_always = M.phase_gate_default(
        {"buildCommands": _so_cmds,
         "phaseGate": {"always": ["lintProbe", "lint"],
                       "exclude": ["test"]}})
    check("pg10 `always` naming it does not put it back: a sign-off step is "
          "skipped exactly as a read is, so the explicit declaration cannot "
          "turn the probe into a gate step either: %r" % (_so_always,),
          _so_always["entries"] == ["lint"]
          and _so_always["signoffOnly"] == ["lintProbe"])
    # ALLOW, and the over-fire direction: a skip that dropped every key, or
    # that swallowed the review-only list into its own, passes pg9 alone.
    _so_mix = M.phase_gate_default(
        {"buildCommands": {"test": "x", "lintProbe": "p",
                           "claimsMatchCode": "c",
                           "notes": "review-only: read it"}})
    _so_none = M.phase_gate_default({"buildCommands": {"test": "x", "lint": "y"}})
    check("pg11 ALLOW: an ordinary key stays in the default, a review-only key "
          "is still skipped and reported under its own name, a sign-off key "
          "under its own, and a plan naming no sign-off key reports none and "
          "keeps the basis it always had: %r" % ((_so_mix, _so_none),),
          _so_mix["entries"] == ["test"]
          and sorted(_so_mix["reviewOnly"]) == ["claimsMatchCode", "notes"]
          and _so_mix["signoffOnly"] == ["lintProbe"]
          and _so_none["entries"] == ["test", "lint"]
          and _so_none["signoffOnly"] == []
          and _so_none["basis"] == "no meta.phaseGate: default is every "
                                   "buildCommands key, in buildCommands order")
    _so_keys = ["test", "lintProbe"]
    _so_phase = _phase(status="in_progress", testGate=["test", "lintProbe"],
                       desiredOutcome="x")
    _so_w = M._check_phase_intent(_so_phase, "phase P0", _so_keys)
    _so_hit = [x for x in _so_w if M._output.finding_code(x)
               == "phases.signoff_only_gate.in-gate"]
    _so_ok = M._check_phase_intent(
        _phase(status="in_progress", testGate=["test"], desiredOutcome="x"),
        "phase P0", _so_keys)
    check("pg12 a phase testGate naming `lintProbe` is reported, saying the key "
          "runs at sign-off and not as a gate step, and naming the key once; "
          "a gate of ordinary keys draws nothing of that class: %r"
          % (_so_w,),
          len(_so_hit) == 1 and "lintProbe" in _so_hit[0]
          and "at sign-off" in _so_hit[0] and "not as a gate step" in _so_hit[0]
          and [x for x in _so_ok if M._output.finding_code(x)
               == "phases.signoff_only_gate.in-gate"] == [])
    _, _f, _tw = M._walk_phases(
        [_phase(tasks=[_task("P0.1", tests={"gate": ["lintProbe"]}),
                       _task("P0.2", tests={"gate": ["test"]})])], _so_keys)
    _so_tw = [x for x in _tw if M._output.finding_code(x)
              == "phases.signoff_only_gate.in-gate"]
    check("pg13 a task's tests.gate naming it is reported against that task "
          "alone, the task gating on an ordinary key is not: %r" % (_so_tw,),
          len(_so_tw) == 1 and "P0.1" in _so_tw[0] and "P0.2" not in _so_tw[0])
    _so_pg = [M._output.finding_code(x) for x in M._check_phase_gate(
        {"meta": {"buildCommands": _so_cmds,
                  "phaseGate": {"always": ["lintProbe"]}}})]
    _so_pg_ex = [M._output.finding_code(x) for x in M._check_phase_gate(
        {"meta": {"buildCommands": _so_cmds,
                  "phaseGate": {"exclude": ["lintProbe"]}}})]
    check("pg14 `meta.phaseGate.always` naming it is reported beside the "
          "always/exclude overlap; `exclude` naming it is the harmless "
          "spelling and draws nothing: %r" % ((_so_pg, _so_pg_ex),),
          _so_pg == ["phases.signoff_only_gate.in-gate"] and _so_pg_ex == [])
    # --- the pre-gate is not a gate step ---------------------------------------
    # The task gate runs it as a stage of its own ahead of the gate, so a phase
    # gate defaulted with it would run it a second time beside that stage.
    _pre_cmds = {"test": "x", "preGate": "make quick", "lint": "y"}
    _pre = M.phase_gate_default({"buildCommands": _pre_cmds})
    _pre_always = M.phase_gate_default(
        {"buildCommands": _pre_cmds, "phaseGate": {"always": ["preGate", "lint"]}})
    check("pg15 a plan declaring `preGate` defaults a new phase's gate WITHOUT "
          "it, `always` naming it included, and the skip is returned by name "
          "and named in the basis: %r" % ((_pre, _pre_always),),
          _pre.get("entries") == ["test", "lint"]
          and _pre.get("preGate") == ["preGate"]
          and "preGate" in (_pre.get("basis") or "")
          and _pre_always.get("entries") == ["lint", "test"])
    # ALLOW, and the over-fire direction: a skip that dropped every key, or
    # read a near-miss spelling as the pre-gate, passes pg15 alone.
    _pre_near = M.phase_gate_default(
        {"buildCommands": {"test": "x", "pregate": "p"}})
    _pre_none = M.phase_gate_default({"buildCommands": {"test": "x", "lint": "y"}})
    check("pg16 ALLOW: a near-miss spelling is an ordinary key and stays in the "
          "default, and a plan declaring no pre-gate reports none and keeps "
          "the basis it always had: %r" % ((_pre_near, _pre_none),),
          _pre_near["entries"] == ["test", "pregate"]
          and _pre_near.get("preGate") == []
          and _pre_none["entries"] == ["test", "lint"]
          and _pre_none.get("preGate") == []
          and _pre_none["basis"] == "no meta.phaseGate: default is every "
                                    "buildCommands key, in buildCommands order")


    # --- meta.coupling: shape, plus the two new coded warnings -----------------
    cp_phase_ids = set(["P1", "P2"])
    cp_ok = [{"test": "tests/test_a.py", "sources": ["src/a.ts"],
             "basis": {"runId": "RUN-1", "head": "deadbeef",
                      "phases": ["P1"]}}]
    check("cp1 a coupling entry whose `basis.head` reads as an object id and "
          "whose `basis.phases` are all held by the plan draws nothing: %r"
          % (M._check_coupling(cp_ok, cp_phase_ids),),
          M._check_coupling(cp_ok, cp_phase_ids) == [])
    cp_bad_head = [{"test": "tests/test_a.py", "sources": ["src/a.ts"],
                    "basis": {"runId": "RUN-1", "head": "not-a-sha",
                             "phases": ["P1"]}}]
    w = M._check_coupling(cp_bad_head, cp_phase_ids)
    check("cp2 a `basis.head` that does not read as an object id (7-40 hex "
          "characters) draws a CODED warning - `couple` itself asks git "
          "before writing this field, so a bad value here means the "
          "manifest was edited by hand: %r" % (w,),
          len(w) == 1 and M._output.finding_code(w[0])
          == "phases.coupling.head-shape" and "not-a-sha" in w[0])
    cp_bad_phase = [{"test": "tests/test_a.py", "sources": ["src/a.ts"],
                     "basis": {"runId": "RUN-1", "head": "deadbeef",
                              "phases": ["P1", "P404"]}}]
    w = M._check_coupling(cp_bad_phase, cp_phase_ids)
    check("cp3 a `basis.phases` entry that is not a phase id in the plan "
          "draws a CODED warning naming it: %r" % (w,),
          len(w) == 1 and M._output.finding_code(w[0])
          == "phases.coupling.phase-id" and "P404" in w[0])
    check("cp4 SECOND DIRECTION: a clean entry with an object-id head and "
          "every phase held by the plan draws neither coded warning",
          M._check_coupling(cp_ok, cp_phase_ids) == [])


    # --- meta.phaseGate.derived.listing: the commands derive-phase-gate.py
    # actually runs, coded like `_check_coupling`'s siblings - shape split
    # from value the same way `budgetusd-number`/`budgetusd-greater-than`
    # split below, since a reader filtering by code needs to tell "wrong
    # type" from "wrong content" apart --------------------------------------
    _dl_verified = {"command": "npm run list-tests", "at": "t"}
    _dl_related_noplaceholder = M._check_phase_gate_derived(
        {"listing": {"related": "find-related-tests"},
         "verifiedOn": _dl_verified}, set())
    check("dl1 a `listing.related` with no {paths} placeholder is the "
          "PLACEHOLDER code naming it - derive-phase-gate.py fills {paths} "
          "in per phase, so a related command without one lists the same "
          "suites for every phase: %r" % (_dl_related_noplaceholder,),
          len(_dl_related_noplaceholder) == 1
          and M._output.finding_code(_dl_related_noplaceholder[0])
          == "phases.phase_gate_derived.listing-related-placeholder"
          and "find-related-tests" in _dl_related_noplaceholder[0])
    _dl_related_blank = M._check_phase_gate_derived(
        {"listing": {"related": "   "}, "verifiedOn": _dl_verified}, set())
    check("dl2 ...and a blank `listing.related` string is the SHAPE code, "
          "not the placeholder one - a blank string has no content to check "
          "for {paths} in the first place: %r" % (_dl_related_blank,),
          len(_dl_related_blank) == 1
          and M._output.finding_code(_dl_related_blank[0])
          == "phases.phase_gate_derived.listing-related-shape")
    _dl_all_blank = M._check_phase_gate_derived(
        {"listing": {"all": ""}, "verifiedOn": _dl_verified}, set())
    check("dl3 a blank `listing.all` is the SHAPE code - derive-phase-gate.py "
          "runs `all` as-is with no path filter, so a blank one runs an "
          "empty command: %r" % (_dl_all_blank,),
          len(_dl_all_blank) == 1
          and M._output.finding_code(_dl_all_blank[0])
          == "phases.phase_gate_derived.listing-all-shape")
    _dl_all_nonstring = M._check_phase_gate_derived(
        {"listing": {"all": 3}, "verifiedOn": _dl_verified}, set())
    check("dl4 ...and a non-string `listing.all` is the same SHAPE code: %r"
          % (_dl_all_nonstring,),
          len(_dl_all_nonstring) == 1
          and M._output.finding_code(_dl_all_nonstring[0])
          == "phases.phase_gate_derived.listing-all-shape")
    _dl_ok = M._check_phase_gate_derived(
        {"listing": {"related": "find-related {paths}", "all": "list-all"},
         "verifiedOn": _dl_verified}, set())
    check("dl5 ALLOW CASE: a schema-correct listing (related carries {paths}, "
          "all is a non-blank string with no {paths} in it) draws neither "
          "coded warning: %r" % (_dl_ok,), _dl_ok == [])
    _dl_null = M._check_phase_gate_derived({"listing": None}, set())
    _dl_absent = M._check_phase_gate_derived({}, set())
    check("dl6 ALLOW CASE: a null or absent `listing` draws nothing - no "
          "listing command is known, and that is not a shape defect: %r"
          % ((_dl_null, _dl_absent),),
          _dl_null == [] and _dl_absent == [])
    _dl_all_haspaths = M._check_phase_gate_derived(
        {"listing": {"related": "find-related {paths}",
                     "all": "list-all {paths}"},
         "verifiedOn": _dl_verified}, set())
    check("dl7 a `listing.all` carrying {paths} is the PATHS-PRESENT code - "
          "`_gather_facts` never substitutes into `all`, so the literal "
          "token reaches the shell and the command fails silently at gate "
          "time: %r" % (_dl_all_haspaths,),
          len(_dl_all_haspaths) == 1
          and M._output.finding_code(_dl_all_haspaths[0])
          == "phases.phase_gate_derived.listing-all-paths-present"
          and "list-all {paths}" in _dl_all_haspaths[0])
    _dl_e2e = M._check_phase_gate_derived(
        {"listing": {"e2eChanged": "playwright test --list --only-changed"},
         "verifiedOn": _dl_verified}, set())
    _dl_e2e_blank = M._check_phase_gate_derived(
        {"listing": {"e2eChanged": " "}, "verifiedOn": _dl_verified}, set())
    _dl_e2e_ok = M._check_phase_gate_derived(
        {"listing": {"e2eChanged": "playwright test --list {paths}"},
         "verifiedOn": _dl_verified}, set())
    check("dl8 `listing.e2eChanged` is held to `related`'s two rules - no "
          "{paths} is its PLACEHOLDER code, blank its SHAPE code - and a "
          "well-formed one draws nothing: %r" % ((_dl_e2e, _dl_e2e_blank,
                                                   _dl_e2e_ok),),
          [M._output.finding_code(x) for x in _dl_e2e]
          == ["phases.phase_gate_derived.listing-e2e-changed-placeholder"]
          and [M._output.finding_code(x) for x in _dl_e2e_blank]
          == ["phases.phase_gate_derived.listing-e2e-changed-shape"]
          and _dl_e2e_ok == [])

    # --- the phase-gate family as one check: it RETURNS its lines, each coded,
    # rather than writing into a list the caller hands it ----------------------
    _gf_meta = {"buildCommands": {"lint": "x", "test": "y"},
                "phaseGate": {"always": ["lint,test", "nope", "lint"],
                              "exclude": ["lint", "zz"], "mode": "loud",
                              "derived": 5, "smoke": ""},
                "gateBudgetMs": -1,
                "coupling": [5, {"test": "t", "sources": ["a"],
                                 "basis": {"runId": "r"}},
                             {"test": "t", "sources": ["a"],
                              "basis": {"runId": "r"}}]}
    _gf_manifest = {"meta": _gf_meta, "phases": [{"id": "P1"}]}
    _gf_before = json.dumps(_gf_manifest, sort_keys=True)
    _gf = M._check_phase_gate(_gf_manifest)
    _gf_codes = [M._output.finding_code(x) for x in _gf]
    check("gf1 _check_phase_gate takes the manifest alone and RETURNS every "
          "line of the family, each carrying its own code, in the order the "
          "checks run: %r" % (_gf_codes,),
          isinstance(_gf, list) and _gf_codes == [
              "phases.comma_joined_gate.joined-keys",
              "phases.phase_gate.unknown-key",
              "phases.phase_gate.unknown-key",
              "phases.phase_gate.always-and-exclude",
              "phases.phase_gate.mode",
              "phases.phase_gate_derived.object",
              "phases.phase_gate.smoke-shape",
              "phases.phase_gate.budget-greater-than",
              "phases.coupling.entry-object",
              "phases.coupling.duplicate-test"])
    check("gf2 ...and leaves the manifest it read exactly as it was",
          json.dumps(_gf_manifest, sort_keys=True) == _gf_before)
    # The over-fire direction: a check that coded every line by emitting one
    # unconditionally would pass gf1; a plan with none of the three keys, and
    # one with all three well formed, must draw nothing.
    _gf_clean = M._check_phase_gate(
        {"meta": {"buildCommands": {"lint": "x"},
                  "phaseGate": {"always": ["lint"], "mode": "shadow"},
                  "gateBudgetMs": 60000,
                  "coupling": [{"test": "t", "sources": ["a"],
                                "basis": {"runId": "r"}}]},
         "phases": []})
    check("gf3 SECOND DIRECTION: a plan whose phaseGate, gateBudgetMs and "
          "coupling are all well formed draws nothing, and neither does one "
          "carrying none of them: %r" % (_gf_clean,),
          _gf_clean == [] and M._check_phase_gate({"meta": {}}) == []
          and M._check_phase_gate({}) == [])

    # --- which gate entries are a task's OWN -------------------------------
    # `run-test-gate.py --own` runs these and the executor brief prints that
    # command only when there are some, so both ask this one function. Each
    # dropped entry below is dropped for a different clause: a build key
    # spelled exactly as the task's own test path (so only the build-key
    # clause can drop it), an entry naming no path, one naming another
    # task's test beside this one's.
    _og_add = ["tests/test_mine.py: sums exactly"]
    _og_gate = ["tests/test_mine.py", "unit:api", "python3 tests/test_mine.py",
                "python3 tests/test_mine.py tests/test_other.py"]
    _og_man = {"meta": {"buildCommands": {
        "tests/test_mine.py": "npx playwright test"}}}
    _og_own = getattr(M, "own_gate_entries", lambda *a: "missing")(
        _og_man, _phase(testGate=["python3 tests/test_mine.py"]),
        _task("P0.1", tests={"mode": "tdd", "add": _og_add, "gate": _og_gate}))
    check("og1 a task's own gate entries are the ones naming nothing but its "
          "tests.add paths - a build key spelled as that path, a pathless entry "
          "and an "
          "entry naming another test beside its own are all dropped: %r"
          % (_og_own,),
          _og_own == ["python3 tests/test_mine.py"])
    _og_borrowed = getattr(M, "own_gate_entries", lambda *a: "missing")(
        _og_man, _phase(testGate=["python3 tests/test_mine.py"]),
        _task("P0.1", tests={"mode": "tdd", "add": _og_add}))
    check("og2 SECOND DIRECTION: the identical entry on the PHASE's testGate "
          "is nothing of the task's own - a task measured by its phase's gate "
          "has no own entries: %r" % (_og_borrowed,),
          _og_borrowed == [])

    # --- what shape a gate entry has ---------------------------------------
    # `python3 a/test_x.py a/test_y.py` runs the first suite with the second as
    # its ARGUMENT, so the second never runs as a suite. The allow cases below
    # are what stop the predicate firing on every entry that merely names two
    # paths: a spelled sweep entry names suites too, and a suite may be given a
    # non-suite argument.
    _gx_ask = getattr(M, "gate_entry_shape_problem", lambda *a: "missing")
    _gx_two = ("python3 tests/test__config.py "
               "tests/test_commit_task_work.py")
    _gx_twice = "python3 tests/test__config.py " \
                "tests/test__config.py"
    _gx_repeat = ("python3 tools/sweep-selftests.py a/test_x.py a/test_y.py "
                  "a/test_x.py")
    _gx_bad = [_gx_ask(e) for e in (_gx_two, _gx_twice, _gx_repeat)]
    _gx_keys = {"python3 a/test_x.py a/test_y.py": "true"}
    _gx_quiet = [(e, _gx_ask(e, _gx_keys)) for e in (
        "python3 a/test_x.py a/test_y.py",
        "python3 tools/sweep-selftests.py a/test_x.py a/test_y.py",
        "python3 tests/test__config.py",
        "python3 tests/test__config.py --selftest",
        "python3 a/test_x.py --out report.json",
        "node tools/check.mjs a/test_x.py a/test_y.py", "lint", "npm test", "")]
    check("gx1 the gate-entry shape predicate reports an entry whose first path "
          "word is a suite file followed by another suite path, and an entry "
          "naming one path twice, and reports nothing for a buildCommands key, "
          "a spelled sweep entry or a single-suite entry",
          all(isinstance(r, str) and r for r in _gx_bad)
          and all(r is None for _e, r in _gx_quiet)
          and _gx_ask(None) is None and _gx_ask(7) is None,
          (_gx_bad, [(e, r) for e, r in _gx_quiet if r is not None]))
    check("gx2 ...and the reason names the paths it objects to, so the refusal "
          "built from it can show the entry's own words: %r" % (_gx_bad,),
          "test_commit_task_work.py" in _gx_bad[0]
          and "test__config.py" in _gx_bad[1]
          and "a/test_x.py" in _gx_bad[2])

    # HANDED THE SWEEP'S ROOTS (a verb about to write), the predicate also reads
    # whether each command runs what it names. The allow pair is what stops it
    # firing on every sweep entry or every suite: a `--selftest` tool file the
    # sweep runs beside a suite, and a bare suite carrying its flag.
    _gr_roots = ("tests", "tools", ".claude/hooks")
    _gr_build = {"vitest": "npx vitest run"}
    _gr_allow = [(e, _gx_ask(e, _gr_build, _gr_roots)) for e in (
        "python3 tests/test_x.py --selftest",
        "python3 tools/sweep-selftests.py tests/test_a.py tools/gate-parity.py",
        "python3 tools/gate-parity.py", "lint")]
    check("gxr1 gate_entry_shape_problem, given the sweep's roots, accepts a "
          "bare suite carrying --selftest and a sweep entry naming a suite "
          "and a --selftest tool file: %r" % (_gr_allow,),
          all(r is None for _e, r in _gr_allow))
    _gr_mjs = "tools/ui-tests/x.test.mjs"
    _gr_bad = [_gx_ask(e, _gr_build, _gr_roots) for e in (
        "python3 tests/test_x.py",
        "python3 tools/sweep-selftests.py tests/test_a.py " + _gr_mjs,
        "python3 tools/sweep-selftests.py docs/style.css")]
    _gr_unread = [_gx_ask(e, _gr_build) for e in (
        "python3 tests/test_x.py",
        "python3 tools/sweep-selftests.py tests/test_a.py " + _gr_mjs)]
    check("gxr2 ...and refuses a bare suite naming --selftest and the spelling "
          "that runs it, a sweep handed a .mjs naming it and its vitest "
          "command, and a sweep handed a stylesheet saying no runner runs it; "
          "without the roots (the validator) neither is read: %r"
          % ((_gr_bad, _gr_unread),),
          all(isinstance(r, str) for r in _gr_bad)
          and "`python3 tests/test_x.py --selftest`" in (_gr_bad[0] or "")
          and (_gr_bad[1] or "").count(repr(_gr_mjs)) == 1
          and ("`npx vitest run %s`" % _gr_mjs) in (_gr_bad[1] or "")
          and "tests/test_a.py" not in (_gr_bad[1] or "")
          and "no runner of this plan runs it" in (_gr_bad[2] or "")
          and _gr_unread == [None, None])

    # What the predicate must leave alone, each one an entry an author can write
    # correctly and was refused with a sentence that was not true of it, and the
    # one shape an interpreter option must not hide. The last group is the
    # OTHER direction: a check that went quiet on everything would pass the
    # first group, so the same entries with a real fault stay refused.
    _gx3_quiet = [(e, _gx_ask(e)) for e in (
        "python3 a/test_x.py && python3 a/test_y.py",
        "python3 a/test_x.py; python3 a/test_y.py | tee out.txt",
        "python3 a/test_x.py || python3 a/test_y.py",
        "python3 a/test_x.py\npython3 a/test_y.py",
        "pytest a/test_x.py::t1 a/test_x.py::t2",
        "pytest a/test_x.py a/test_x.py::t2",
        "python3 tools/r.py --in docs/p.json --out docs/p.json",
        "python3 a/test_x.py > a/test_y.py",
        "python3 -m pytest a/test_x.py a/test_y.py",
        "node --test a/x.test.mjs a/y.test.mjs")]
    _gx3_caught = [(e, _gx_ask(e)) for e in (
        "python3 -u a/test_x.py a/test_y.py",
        "python3 -X dev a/test_x.py a/test_y.py",
        "python3 -uB a/test_x.py a/test_y.py",
        "python3 -Xdev a/test_x.py a/test_y.py",
        "python3 a/test_ok.py && python3 a/test_x.py a/test_y.py",
        "python3 a/test_x.py && python3 a/test_y.py a/test_y.py",
        "pytest a/test_x.py::t1 a/test_x.py::t1")]
    check("gx3 a chained entry of two single-suite commands, two node ids of "
          "one file, and a tool given one path as input and output draw no "
          "shape problem, while an interpreter option before a suite list "
          "still does",
          all(r is None for _e, r in _gx3_quiet)
          and all(isinstance(r, str) and r for _e, r in _gx3_caught),
          ([(e, r) for e, r in _gx3_quiet if r is not None],
           [(e, r) for e, r in _gx3_caught if not r]))
    check("gx4 ...and the sentence of a chained entry names only the command at "
          "fault: %r" % (_gx3_caught[4][1],),
          "test_y.py" in _gx3_caught[4][1] and "test_ok.py" not in _gx3_caught[4][1]
          and "a/test_x.py" in _gx3_caught[4][1])

    # The flag set above is Python's: another runner's options are not read by it.
    _gx5_quiet = [(e, _gx_ask(e)) for e in (
        "bash -s a/test_x.sh a/test_y.sh",
        "sh -x a/test_x.sh a/test_y.sh",
        "node -r pre a/x.test.mjs a/y.test.mjs",
        "ruby -w a/test_x.rb a/test_y.rb")]
    _gx5_caught = [(e, _gx_ask(e)) for e in (
        "bash a/test_x.sh a/test_y.sh",
        "python3.11 -u a/test_x.py a/test_y.py",
        "py -u a/test_x.py a/test_y.py")]
    check("gx5 an option of a runner that is not Python's leaves the entry "
          "unread, while Python's plain options before a suite list still draw "
          "the shape problem",
          all(r is None for _e, r in _gx5_quiet)
          and all(isinstance(r, str) and r for _e, r in _gx5_caught),
          ([(e, r) for e, r in _gx5_quiet if r is not None],
           [(e, r) for e, r in _gx5_caught if not r]))
    # An entry the shell reader cannot delimit (an unbalanced quote) is split on
    # whitespace, and a redirection written into one word names a file written
    # to, not an argument of the command.
    _gx6_quiet = [(e, _gx_ask(e)) for e in (
        "python3 a/test_x.py >a/test_y.py 'unbalanced",
        "python3 a/test_x.py 2>a/test_y.py 'unbalanced",
        "python3 a/test_x.py > a/test_y.py 'unbalanced",
        "python3 a/test_x.py &>a/test_y.py 'unbalanced")]
    _gx6_caught = [(e, _gx_ask(e)) for e in (
        "python3 a/test_x.py a/test_y.py 'unbalanced",
        "python3 a/test_x.py >out.txt a/test_y.py 'unbalanced")]
    check("gx6 the unbalanced-quote fallback drops a redirection target that is "
          "attached to its operator, as the delimited reading does, and still "
          "reports a real second suite",
          all(r is None for _e, r in _gx6_quiet)
          and all(isinstance(r, str) and r for _e, r in _gx6_caught),
          ([(e, r) for e, r in _gx6_quiet if r is not None],
           [(e, r) for e, r in _gx6_caught if not r]))

    # --- what an open finding is -------------------------------------------
    _of_ph = {"review": {"findings": [
        {"id": "fa", "status": "fixed"},
        {"id": "fb", "fixTask": "P0.9"},
        {"id": "fc", "fixTask": "P0.9", "commit": "abc"},
        {"id": "fd", "status": "carried"},
        {"id": "fe"}, "legacy string"]}}
    _of_ids = [f["id"] for f in M.open_findings(_of_ph)]
    check("of1 a finding naming a fix task with no commit is open, as is one "
          "with no disposition; fixed, carried and fix-plus-commit are settled, "
          "and a legacy string is not counted: %r" % (_of_ids,),
          _of_ids == ["fb", "fe"] and M.open_findings({}) == []
          and M.SETTLED_STATUS == ("fixed", "accepted-open", "carried"))

    # --- which of a task's files its gate reaches ----------------------------
    # Each declared path beside the affected-test derivation's answer for it:
    # the suites it selects, a widening it could not answer past, and whether a
    # declared entry is the unscoped call that runs the selection. The gate runs
    # `tests/test_a.py` and `tests/test_doc.py`. Each row's verdict differs, and
    # the paths are chosen so a comparator that read the path's NAME (a document
    # always a gap, a suite never one) would disagree with this one on a row.
    _gr_runs = ["tests/test_a.py", "tests/test_doc.py"]
    _gr_answers = {
        "src/a.py": {"suites": ["tests/test_a.py"], "widen": None,
                     "settled": False},
        "src/b.py": {"suites": ["tests/test_b.py", "tests/test_c.py"],
                     "widen": None, "settled": False},
        "CHANGELOG.md": {"suites": ["tests/test_doc.py"], "widen": None,
                         "settled": False},
        "COMPATIBILITY.md": {"suites": [], "widen": None, "settled": False},
        "tools/verify.sh": {"suites": [], "settled": False,
                            "widen": "unrecognised: no arm reads tools/verify.sh"},
        "tests/test_a.py": {"suites": [], "widen": None, "settled": False},
        "tests/test_e.py": {"suites": ["tests/test_e.py"], "widen": None,
                            "settled": True},
        "tests/test_f.py": {"suites": [], "widen": None, "settled": False},
    }
    _gr_asked = ["src/a.py", "src/b.py", "CHANGELOG.md", "COMPATIBILITY.md",
                 "tools/verify.sh", "tests/test_a.py", "tests/test_e.py",
                 "tests/test_f.py", "src/unasked.py"]
    _gr_gaps = M.gate_reach_gaps(_gr_asked, _gr_runs, _gr_answers)
    _gr_paths = [g.get("path") for g in _gr_gaps]
    _gr_why = dict((g.get("path"), g.get("why")) for g in _gr_gaps)
    _gr_suites = dict((g.get("path"), g.get("suites")) for g in _gr_gaps)
    check("gr1 a declared path is a gap exactly when no suite the gate runs is "
          "one the derivation selects for it: a suite the gate runs, a selected "
          "suite the gate runs and a selection a declared unscoped call runs "
          "are reached - a document whose reading suite the gate runs included "
          "- and the rest are named in declaration order, a suite the gate "
          "does not run among them: %r" % (_gr_gaps,),
          _gr_paths == ["src/b.py", "COMPATIBILITY.md", "tools/verify.sh",
                        "tests/test_f.py", "src/unasked.py"])
    check("gr2 each gap says why in the derivation's own terms: the suites it "
          "selects that the gate does not run - as a list beside the reason, "
          "never joined into it - no suite at all, the widening reason "
          "verbatim as its own `cause` beside the fixed clause, on that gap "
          "alone, and a path it was never asked about named as unasked "
          "rather than counted as reached: %r" % ((_gr_gaps, _gr_suites),),
          _gr_suites.get("src/b.py") == ["tests/test_b.py", "tests/test_c.py"]
          and "tests/test_b.py" not in _gr_why.get("src/b.py", "")
          and "selects" in _gr_why.get("src/b.py", "")
          and _gr_suites.get("COMPATIBILITY.md") == []
          and "no suite" in _gr_why.get("COMPATIBILITY.md", "")
          and [g.get("cause") for g in _gr_gaps
               if g.get("path") == "tools/verify.sh"]
          == ["unrecognised: no arm reads tools/verify.sh"]
          and "unrecognised" not in _gr_why.get("tools/verify.sh", "")
          and "cannot say" in _gr_why.get("tools/verify.sh", "")
          and [g.get("path") for g in _gr_gaps if "cause" in g]
          == ["tools/verify.sh"]
          and "not asked" in _gr_why.get("src/unasked.py", ""))
    # SECOND DIRECTION: a comparator that named every path, or every path but
    # the ones the gate runs itself, fails here - every path below is reached.
    _gr_quiet = M.gate_reach_gaps(
        ["src/a.py", "CHANGELOG.md", "tests/test_a.py", "tests/test_e.py"],
        _gr_runs, _gr_answers)
    check("gr3 SECOND-DIRECTION CASE: a task whose every declared path is "
          "reached gets no gap at all, and nothing asked gets nothing back: %r"
          % ((_gr_quiet, M.gate_reach_gaps([], _gr_runs, _gr_answers)),),
          _gr_quiet == [] and M.gate_reach_gaps([], _gr_runs, _gr_answers) == [])
    # The reason's length is the sentence's, not the selection's: a wide phase
    # selecting a great many suites for one file says the same reason as a
    # narrow one, and the suites travel as the list a writer can cap.
    _gr_many = ["tests/test_w%03d.py" % (i,) for i in range(300)]
    _gr_wide = M.gate_reach_gaps(
        ["src/w.py"], _gr_runs,
        {"src/w.py": {"suites": _gr_many, "widen": None, "settled": False}})
    check("gr4 a gap's reason does not grow with the suites it selects - the "
          "same sentence for a wide selection as for a narrow one, every "
          "suite in the list beside it: %r"
          % ([(g.get("why"), len(g.get("suites") or [])) for g in _gr_wide],),
          len(_gr_wide) == 1
          and _gr_wide[0].get("why") == _gr_why.get("src/b.py")
          and _gr_wide[0].get("suites") == _gr_many)
    # A suite is named and compared at the path the derivation read it at -
    # where the tree keeps its suites - never re-rooted under a layout this
    # repository retired: a comparison that re-rooted it would print a path no
    # run holds, and would miss the run that holds it.
    _gr_src = "plugins/audit/scripts/git/close-phase.py"
    _gr_at = {_gr_src: {"suites": ["tests/test_close_phase.py"],
                        "widen": None, "settled": False}}
    _gr_named = M.gate_reach_gaps([_gr_src], [], _gr_at)
    _gr_ran = M.gate_reach_gaps([_gr_src], ["tests/test_close_phase.py"],
                                _gr_at)
    check("gr5 a selected suite is named at tests/test_<name>.py, never under "
          "plugins/audit/tests/, and the gate running it at that path reaches "
          "the file: %r" % ((_gr_named, _gr_ran),),
          [g.get("suites") for g in _gr_named] == [["tests/test_close_phase.py"]]
          and "plugins/audit/tests/" not in repr(_gr_named)
          and _gr_ran == [])

    # --- what a derived gate's slot may be handed ---------------------------
    # Each path beside the kind it is and whether a suite-taking slot and a
    # source-taking slot take it. `jest.config.js` and `.eslintrc.js` carry a
    # source extension and are configs; a folder named `tests` makes a suite
    # of any file in it, as `is_suite_path` reads it.
    _sk_rows = (
        ("src/Card.test.tsx", "suite", True, True),
        ("tests/test_a.py", "suite", True, True),
        ("src/Card.tsx", "source", False, True),
        ("plugins/x/_mod.py", "source", False, True),
        ("docs/guide.md", "document", False, False),
        ("NOTES.txt", "document", False, False),
        (".github/workflows/ci.yml", "workflow", False, False),
        (".gitlab-ci.yml", "workflow", False, False),
        ("jest.config.js", "config", False, False),
        (".eslintrc.js", "config", False, False),
        ("setup.cfg", "config", False, False),
        ("package.json", "config", False, False),
        ("tools/check.sh", "other", False, False),
        ("src/a.css", "other", False, False),
    )
    _sk_bad = [(p, M.path_kind(p), M.slot_takes(p, False), M.slot_takes(p, True))
               for p, kind, suite_slot, source_slot in _sk_rows
               if (M.path_kind(p), M.slot_takes(p, False), M.slot_takes(p, True))
               != (kind, suite_slot, source_slot)]
    check("pks1 `path_kind` and `slot_takes`: a suite is taken by every slot, a "
          "source only by one that relates sources to tests, a document, "
          "workflow, config or other file by none; rows that disagree: %r"
          % (_sk_bad,), not _sk_bad)
    # KIND BEFORE DIRECTORY: a file under a test directory is a suite only when
    # nothing else it is says otherwise - a config (conftest.py, *.config.*, a
    # setup file), a document, a fixture or data file is never one, and a
    # suite is otherwise told by its test mark or `test_` prefix, the
    # directory deciding only for a source-extension file with neither.
    _kd_rows = (
        ("tests/conftest.py", "config"), ("conftest.py", "config"),
        ("e2e/playwright.config.ts", "config"), ("test/setup.ts", "config"),
        ("src/setupTests.ts", "config"), ("jest.setup.js", "config"),
        ("tests/global-setup.ts", "config"),
        ("__tests__/README.md", "document"),
        ("tests/fixtures/a.json", "fixture"), ("tests/fixtures/helper.py", "fixture"),
        ("src/__mocks__/api.ts", "fixture"), ("tests/data/cases.csv", "fixture"),
        ("tests/__snapshots__/a.test.ts.snap", "fixture"),
        ("__tests__/order.ts", "suite"), ("tests/_harness.py", "suite"),
        ("tests/test_setup.py", "suite"), ("src/foo.test.ts", "suite"),
        ("e2e/y.spec.ts", "suite"), ("src/app.config.ts", "config"),
        # A TEST MARK IS READ BEFORE A CONFIG NAME: a suite whose subject is a
        # setup file or a config is still a suite. Only on a source file - a
        # data file carrying the mark stays what its extension says - and
        # never under a fixture folder, which still decides first.
        ("src/setup.test.ts", "suite"), ("src/app.config.test.ts", "suite"),
        ("test/global-setup.spec.ts", "suite"),
        ("src/setup.test.json", "config"), ("src/setup.test.snap", "config"),
        ("src/__mocks__/setup.test.ts", "fixture"),
    )
    _kd_bad = [(p, M.path_kind(p), M.slot_takes(p, False), M.slot_takes(p, True))
               for p, kind in _kd_rows
               if (M.path_kind(p), M.slot_takes(p, False), M.slot_takes(p, True))
               != (kind, kind == "suite", kind == "suite")]
    # A related slot relates modules of its runner's language: given the
    # extensions it relates, a path outside them - source or suite - is not
    # taken, and one inside is (the allow rows).
    _ts = frozenset([".ts"])
    _lang = [M.slot_takes(p, _ts) for p in (
        "src/y.py", "tests/test_y.py", "src/y.ts", "src/y.test.ts")]
    check("pks3 `path_kind` decides by kind before directory - config, "
          "document, fixture or data first, a suite only by its test mark, "
          "its `test_` prefix, or a test directory holding a source file - and "
          "a related slot takes only its runner's language; rows that "
          "disagree: %r, language: %r" % (_kd_bad, _lang),
          not _kd_bad and _lang == [False, False, True, True])

    # --- live_holder: the task a finding is held by, while it is to run ---
    _lh = {"tasks": [{"id": "T.1", "status": "pending"},
                     {"id": "T.2", "status": "in_progress"},
                     {"id": "T.3", "status": "done"},
                     {"id": "T.4", "status": "cancelled"}]}

    def _held(**f):
        got = getattr(M, "live_holder", lambda _p, _f: "absent")(_lh, f)
        return got.get("id") if isinstance(got, dict) else got
    check("mp-lh1 RED-FIRST: live_holder answers the fixTask task, else the "
          "heldBy task, while pending or in progress: %r"
          % ([_held(fixTask="T.1", heldBy="T.2"), _held(heldBy="T.2"),
              _held(fixTask="T.3", heldBy="T.1")],),
          _held(fixTask="T.1", heldBy="T.2") == "T.1"
          and _held(heldBy="T.2") == "T.2"
          and _held(fixTask="T.3", heldBy="T.1") == "T.1")
    check("mp-lh2 TWIN: a done or cancelled holder, an unknown id, and a finding "
          "naming neither hold nothing: %r"
          % ([_held(fixTask="T.3"), _held(heldBy="T.4"), _held(heldBy="T.9"),
              _held()],),
          [_held(fixTask="T.3"), _held(heldBy="T.4"), _held(heldBy="T.9"),
           _held()] == [None, None, None, None])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__manifest_phases.py --selftest\n")
    raise SystemExit(2)
