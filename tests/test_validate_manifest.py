#!/usr/bin/env python3
"""
The cases for `validate-manifest.py` - the command, which is all that file is now.

`validate-manifest.py` is hyphenated, so it comes through `_loader.load_script`
and this file substitutes underscores; see `test_migrate_manifest.py` for both
halves of that rule. `M` is the module under test.

WHY THIS SUITE IS SHORT AND NOT 131. It was 131, when the rules lived in the
same file. They do not: `_panel_state` (L5), `audit-doctor`, `audit-status` and
`migrate-manifest` all needed `validate()` and all four reached it with
`_loader.load_script("validate-manifest.py")`, which `_deps.layer_violations()`
reads as a real edge - four of the seventeen entries in `KNOWN_LAYER_DEBT` were
this one file being used as a library by modules that could not import it. The
rules moved to `_manifest_rules.py` at layer 2, their cases moved to
`test__manifest_rules.py`, and what is left here is what is genuinely about the
COMMAND: the three-way exit code, and the usage error.

THAT IS THE WHOLE OBSERVABLE CONTRACT OF A CLI, AND IT IS WORTH ASSERTING
SEPARATELY. `validate()` returning findings and `main()` exiting 1 are two claims,
and the second is the one a CI job depends on. A suite that only called
`validate()` would stay green through a `main()` that printed the findings and
returned 0.

`_valid_manifest()` is a local copy of the fixture `test__manifest_rules.py` also
carries. Deliberate: the two suites are separately runnable files and CI runs each
on its own, so a fixture reached across test files would make one of them depend
on the other being present.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import copy
import io
import json
import os
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402

M = _loader.load_script("validate-manifest.py", modname="validate_manifest")


def _run(argv):
    """`(exit code, stdout)` — the printed lines are half this command's contract.

    Counting them is the point rather than looking for one: the whole subject of
    c12 is HOW MANY lines a block of identical warnings becomes, and a presence
    assertion is green either way.
    """
    buf, real = io.StringIO(), sys.stdout
    sys.stdout = buf
    try:
        code = M.main(argv)
    finally:
        sys.stdout = real
    return code, buf.getvalue()


def _skills_plan(counts):
    """A plan whose untagged phases hold tasks resolving no skills.

    The leading TAGGED phase is what makes the rule fire at all — `_check_skills`
    is gated on the manifest using skills somewhere, so without it the block
    under test is empty and c12 would pass over nothing.
    """
    phases = [{"id": "PT", "title": "T", "status": "pending", "area": "core",
               "tasks": [{"id": "PT.1", "title": "t", "status": "pending"}]}]
    for pid, n in counts:
        phases.append({"id": pid, "title": pid, "status": "pending",
                       "tasks": [{"id": "%s.%d" % (pid, i + 1), "title": "t",
                                  "status": "pending", "skills": []}
                                 for i in range(n)]})
    return {"meta": {"version": 2,
                     "areas": {"core": {"root": "src",
                                        "skills": ["writing-python"]}}},
            "phases": phases}


# --- the fixture the exit-code cases start from -------------------------------
def _valid_manifest():
    return {
        "meta": {"version": 2},
        "phases": [
            {"id": "P0", "title": "Phase", "status": "pending", "tasks": [
                {"id": "P0.1", "title": "Task", "status": "pending",
                 "tests": {"mode": "regression"}, "risk": "low",
                 "files": ["src/a.ts"],
                 "blockedBy": [], "dependsOn": []},
                {"id": "P0.2", "title": "Task 2", "status": "pending",
                 "dependsOn": ["P0.1"], "bugId": "BUG-1"},
            ]},
        ],
        "fileIndex": {"src/a.ts": ["P0.1"]},
        "bugs": [
            {"id": "BUG-1", "title": "A bug", "status": "in_progress",
             "taskId": "P0.2"},
        ],
    }


# --- cases --------------------------------------------------------------------
def _cases(record):
    # --- CLI exit codes: 0 valid · 1 findings · 2 usage/unreadable ---
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(_valid_manifest(), fh)
        record("c5 CLI accepts valid file (exit 0)", M.main([path]) == 0)
        bad = copy.deepcopy(_valid_manifest())
        bad["phases"][0]["tasks"][0]["status"] = "doing"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(bad, fh)
        record("c6 CLI reports findings (exit 1)", M.main([path]) == 1)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        record("c7 CLI rejects unparseable file (exit 2)", M.main([path]) == 2)
        record("c8 CLI usage error (exit 2)", M.main([]) == 2)
    finally:
        if os.path.exists(path):
            os.unlink(path)

    # --- the extraction contract ------------------------------------------------
    # c9-c11 are what stops the split silently becoming a fork. A copy of the
    # rules pasted back into this file would keep c5-c8 green forever: it would
    # validate, exit 1 on findings, and drift from `_manifest_rules` for as long
    # as nobody compared them. These three compare them.
    import _manifest_rules                                        # noqa: E402
    record("c9 the command validates through `_manifest_rules` and not through a "
           "second copy - `M.validate` IS that module's own function object, so "
           "a re-implementation here fails by identity rather than by drifting: "
           "%r" % (getattr(M.validate, "__module__", None),),
           M.validate is _manifest_rules.validate)
    # The other direction of the same mutation: a facade that re-exported every
    # private checker would put the rules' whole surface back on this command,
    # which is exactly what the layer split was for. This is the case that goes
    # red if the aliases creep back, and it reads vacuous next to c9 by design.
    _leaked = sorted(n for n in ("_check_meta", "_walk_phases", "_index_bugs",
                                 "_check_unique_ids", "_check_refs_and_cycles",
                                 "_check_file_index", "_check_bugs",
                                 "_check_proposals", "_check_areas",
                                 "_check_model_typos", "_check_skills",
                                 "check_ado_meta")
                     if hasattr(M, n))
    record("c10 ...and it re-exports NONE of the rules' internals - the command's "
           "surface is `main` plus the one function it calls, so `_manifest_rules` "
           "stays the only place a checker can be reached: %r" % (_leaked,),
           _leaked == [])
    record("c11 `main` is this file's own, not the rules module's - the half that "
           "did NOT move, asserted so that a later tidy cannot quietly relocate "
           "the exit codes too",
           callable(getattr(M, "main", None))
           and not hasattr(_manifest_rules, "main"))

    # --- meta.phaseGate / meta.gateBudgetMs -----------------------------------
    _pg_base = _valid_manifest()
    _pg_base["meta"]["buildCommands"] = {"test": "x", "lint": "y", "coverage": "z"}

    _pg_empty = copy.deepcopy(_pg_base)
    _pg_empty["meta"]["phaseGate"] = {"exclude": ["test", "lint", "coverage"]}
    _pg_empty_w = M.validate(_pg_empty)[1]
    record("c26 a meta.phaseGate.exclude that removes every buildCommands key "
           "validates (still additive) and WARNS 'phase gate runs no suite': "
           "%r" % ([x for x in _pg_empty_w if "no suite" in x],),
           any("phase gate runs no suite" in x for x in _pg_empty_w))

    _pg_bad = copy.deepcopy(_pg_base)
    _pg_bad["meta"]["phaseGate"] = {"always": ["lint", "nope"]}
    _pg_bad_w = M.validate(_pg_bad)[1]
    record("c27 an `always` entry that names no buildCommands key is warned by "
           "name: %r" % ([x for x in _pg_bad_w if "phaseGate" in x],),
           any("nope" in x and "phaseGate" in x for x in _pg_bad_w))

    _pg_budget = copy.deepcopy(_pg_base)
    _pg_budget["meta"]["gateBudgetMs"] = True
    _pg_budget_w = M.validate(_pg_budget)[1]
    # THE SUBSTRING IS "positive integer", NOT MERELY THE KEY NAME: the key
    # alone is not proof of the type check - an unrecognised key ALSO draws a
    # warning naming it (the typo-catcher), so a case asking only "is
    # `gateBudgetMs` mentioned anywhere" would stay green even with the shape
    # check deleted, the moment the key itself is merely known.
    record("c28 a boolean `gateBudgetMs` is warned as the wrong SHAPE, the "
           "same `bool is an int subclass` rule budgetUSD is held to - not "
           "merely named as an unrecognised key: %r"
           % ([x for x in _pg_budget_w if "gateBudgetMs" in x],),
           any("gateBudgetMs" in x and "positive integer" in x
               for x in _pg_budget_w))

    # --- ALLOW: a reordering is not a narrowing -------------------------------
    _pg_none_w = M.validate(_pg_base)[1]
    record("c29 a manifest with no meta.phaseGate at all gains no new warning "
           "from this rule: %r" % ([x for x in _pg_none_w
                                    if "phaseGate" in x or "no suite" in x],),
           not any("phaseGate" in x or "no suite" in x for x in _pg_none_w))
    _pg_ok = copy.deepcopy(_pg_base)
    _pg_ok["meta"]["phaseGate"] = {"always": ["lint"]}
    _pg_ok_w = M.validate(_pg_ok)[1]
    record("c30 ...and `always: [lint]` ALONE validates clean - a reordering of "
           "the default gate is not a narrowing, so it draws none of this "
           "rule's warnings: %r" % ([x for x in _pg_ok_w
                                     if "phaseGate" in x or "no suite" in x],),
           not any("phaseGate" in x or "no suite" in x for x in _pg_ok_w))

    # --- P79.1 THE REPRO: mode and coupling shape checks ----------------------
    _pg_mode = copy.deepcopy(_pg_base)
    _pg_mode["meta"]["phaseGate"] = {"mode": "enforced"}
    _pg_mode_w = M.validate(_pg_mode)[1]
    record("c36 an invalid `meta.phaseGate.mode` ('enforced' - neither of the "
           "two real words) draws a warning naming the field: %r"
           % ([x for x in _pg_mode_w if "phaseGate.mode" in x],),
           any("phaseGate.mode" in x for x in _pg_mode_w))

    _pg_coupling = copy.deepcopy(_pg_base)
    _pg_coupling["meta"]["coupling"] = [{"test": "tests/test_x.py",
                                         "sources": ["src/x.py"]}]
    _pg_coupling_w = M.validate(_pg_coupling)[1]
    record("c37 a `meta.coupling` entry with no `basis` at all draws a warning "
           "naming the missing `basis.runId`: %r"
           % ([x for x in _pg_coupling_w if "coupling" in x],),
           any("coupling" in x and "basis.runId" in x
               for x in _pg_coupling_w))

    # --- THE REPRO: meta.fullGate and phase.mergedHead ------------------------
    # Before this rule existed, a `fullGate` entry naming no `buildCommands`
    # key and a `mergedHead` that is not a SHA both validated with no warning
    # naming them - the third place had no shape check at all.
    _fg_bad = copy.deepcopy(_pg_base)
    _fg_bad["meta"]["fullGate"] = ["nope"]
    _fg_bad["phases"][0]["mergedHead"] = "not-a-sha"
    _fg_bad_w = M.validate(_fg_bad)[1]
    record("c38 a `meta.fullGate` entry naming no `buildCommands` key draws a "
           "warning naming it: %r"
           % ([x for x in _fg_bad_w if "fullGate" in x],),
           any("fullGate" in x and "nope" in x for x in _fg_bad_w))
    record("c39 ...and a phase `mergedHead` that is not a full hex SHA draws "
           "a warning naming it, at the phase rather than at meta: %r"
           % ([x for x in _fg_bad_w if "mergedHead" in x],),
           any("mergedHead" in x and "not-a-sha" in x and "phase P0" in x
               for x in _fg_bad_w))

    # --- ALLOW: neither key present validates exactly as before ---------------
    _fg_none_w = M.validate(_pg_base)[1]
    record("c40 a plan with neither `fullGate` nor `mergedHead` draws no "
           "warning from this rule: %r"
           % ([x for x in _fg_none_w
               if "fullGate" in x or "mergedHead" in x],),
           not any("fullGate" in x or "mergedHead" in x for x in _fg_none_w))

    # --- ALLOW: a real buildCommands key and a real full SHA are quiet --------
    _fg_ok = copy.deepcopy(_pg_base)
    _fg_ok["meta"]["fullGate"] = ["coverage"]
    _fg_ok["phases"][0]["mergedHead"] = "a" * 40
    _fg_ok_w = M.validate(_fg_ok)[1]
    record("c41 a `fullGate` entry that IS a buildCommands key and a "
           "`mergedHead` that IS a full 40-hex SHA validate in silence: %r"
           % ([x for x in _fg_ok_w
               if "fullGate" in x or "mergedHead" in x],),
           not any("fullGate" in x or "mergedHead" in x for x in _fg_ok_w))

    # --- the comma-joined spelling reuses `_comma_joined_gate` ----------------
    _fg_comma = copy.deepcopy(_pg_base)
    _fg_comma["meta"]["fullGate"] = ["test,coverage"]
    _fg_comma_w = M.validate(_fg_comma)[1]
    record("c42 a `fullGate` entry that is several buildCommands keys joined "
           "by commas into ONE entry is warned the same way `phaseGate` is - "
           "reusing `_comma_joined_gate` rather than re-deriving the shape: %r"
           % ([x for x in _fg_comma_w if "fullGate" in x],),
           any("fullGate" in x and "shell can find" in x
               for x in _fg_comma_w))

    # --- a stub fallen behind its shard -------------------------------------
    # `validate()` reads the assembled manifest, where the body wins, so the stub's
    # stale copy is invisible to it - and the stub is what the index alone answers.
    import _manifest_io as _mio                                   # noqa: E402
    stub_root = tempfile.mkdtemp(prefix="vm-stub-")
    try:
        spath = os.path.join(stub_root, "audit-plan.json")
        _mio.save_sharded(spath, _valid_manifest())
        code_ok, out_ok = _run([spath])
        with open(spath, encoding="utf-8") as fh:
            idx = json.load(fh)
        idx["phases"][0]["status"] = "done"
        with open(spath, "w", encoding="utf-8") as fh:
            json.dump(idx, fh)
        code_st, out_st = _run([spath])
        stub_lines = [ln for ln in out_st.splitlines()
                      if "index stub mirrors" in ln]
        record("c24 a stub mirroring a status its shard no longer holds is ONE "
               "warning naming the phase, both values and the settle command, and "
               "the plan stays valid: %r" % (stub_lines,),
               code_st == 0 and len(stub_lines) == 1
               and "phase P0: index stub mirrors status as done while its "
               "shard holds pending" in stub_lines[0]
               and _mio.stale_stubs(spath) == [("P0", "status", "done", "pending")]
               and "audit-task.py\" settle" in stub_lines[0])
        record("c25 SECOND DIRECTION: the same plan before the stub was touched says "
               "nothing about stubs - the case that goes red when the warning fires "
               "unconditionally: %r" % (out_ok,),
               code_ok == 0 and "index stub" not in out_ok)
    finally:
        import shutil                                             # noqa: E402
        shutil.rmtree(stub_root, ignore_errors=True)

    fd2, path2 = tempfile.mkstemp(suffix=".json")
    os.close(fd2)
    try:
        _cases_output(record, path2)
        _cases_test_evidence(record, path2)
        _cases_gate_evidence(record, path2)
        _cases_muted(record, path2)
        _cases_bug_value_types(record, path2)
        _cases_success_line(record, path2)
        _cases_schema_parity(record, path2)
        _cases_run_record_schema(record, path2)
        _cases_full_run_record(record, path2)
        _cases_ci_record(record, path2)
        _cases_reader_rules(record)
        _cases_never_raises(record, path2)
        _cases_directory_entries(record)
        _cases_default_skills(record, path2)
        _cases_note_origin(record)
        _cases_written_twice(record)
    finally:
        if os.path.exists(path2):
            os.unlink(path2)


def _twice(text, old, new):
    """`text` with its one `old` replaced by `new` - an edit that must land."""
    assert text.count(old) == 1, old
    return text.replace(old, new, 1)


def _vd_said(line, root):
    """`(file relative to root, pointer)` of one `FINDING: <file>: <pointer>
    is written twice ...` line."""
    _tag, path, rest = line.split(": ", 2)
    return (os.path.relpath(path, root).replace(os.sep, "/"),
            rest.split(" ", 1)[0])


def _cases_written_twice(record):
    """(vd) The validator names every key a plan file writes twice - any
    object, every file, both layouts - each as a finding at its pointer."""
    import shutil                                                 # noqa: E402
    import _manifest_io as _mio                                   # noqa: E402
    tmp = tempfile.mkdtemp(prefix="validate-twice-")
    try:
        plan = _valid_manifest()
        one = os.path.join(tmp, "one", "audit-plan.json")
        os.makedirs(os.path.dirname(one))
        text = json.dumps(plan)
        text = _twice(text, '"version": 2', '"version": 2, "version": 2')
        text = _twice(text, '"title": "Phase"',
                      '"title": "Phase", "title": "Phase uno"')
        text = _twice(text, '"files": ["src/a.ts"]',
                      '"files": ["src/a.ts"], "files": []')
        with open(one, "w", encoding="utf-8") as fh:
            fh.write(text)
        code, out = _run([one])
        found = sorted(_vd_said(ln, os.path.dirname(one))
                       for ln in out.splitlines()
                       if ln.startswith("FINDING: ") and "written twice" in ln)
        record("vd1 RED-FIRST: a one-file plan writing three keys twice - in "
               "`meta`, on a phase, on a task - is three findings, each naming "
               "the file and the key's pointer, and the plan is invalid (exit "
               "1): %r / %r" % (code, found),
               code == 1 and found == [
                   ("audit-plan.json", "/meta/version"),
                   ("audit-plan.json", "/phases/0/tasks/0/files"),
                   ("audit-plan.json", "/phases/0/title")]
               and "INVALID: 3 finding(s)" in out)
        root = os.path.join(tmp, "sharded")
        os.makedirs(root)
        index = os.path.join(root, "audit-plan.json")
        two = copy.deepcopy(plan)
        two["phases"].append({"id": "P2", "title": "Two", "status": "pending",
                              "tasks": [{"id": "P2.1", "title": "t",
                                         "status": "pending", "files": []}]})
        _mio.save_sharded(index, two)
        edits = ((index, '"phases": [', '"phases": [],\n  "phases": ['),
                 (os.path.join(root, "phases", "P0.json"), '"id": "P0",',
                  '"id": "P0",\n  "id": "P0",'),
                 (os.path.join(root, "phases", "P2.json"), '"status": "pending",\n'
                  '      "files"', '"status": "pending",\n      "status": '
                  '"done",\n      "files"'))
        for path, old, new in edits:
            with open(path, encoding="utf-8") as fh:
                body = fh.read()
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(_twice(body, old, new))
        code_s, out_s = _run([index])
        named = sorted(_vd_said(ln, root) for ln in out_s.splitlines()
                       if ln.startswith("FINDING: ") and "written twice" in ln)
        record("vd2 RED-FIRST: ...and a sharded plan writing a key twice in "
               "its index and in two shards is a finding for each, naming "
               "the file that holds it: %r / %r" % (code_s, named),
               code_s == 1 and named == [
                   ("audit-plan.json", "/phases"),
                   ("phases/P0.json", "/id"),
                   ("phases/P2.json", "/tasks/0/status")])
        escaped = os.path.join(tmp, "escaped.json")
        with open(escaped, "w", encoding="utf-8") as fh:
            fh.write(_twice(json.dumps(plan), '"title": "Phase"',
                            '"title": "Phase", "\\u0074itle": "Phase uno"'))
        code_e, out_e = _run([escaped])
        said = [ln for ln in out_e.splitlines() if ln.startswith("FINDING: ")]
        record("vd4 RED-FIRST: a key written once literally and once with an "
               "escape is a finding saying one copy is spelled with escapes: "
               "%r / %r" % (code_e, said),
               code_e == 1 and len(said) == 1
               and "/phases/0/title is written twice (one copy is spelled with "
               "escapes) - which copy" in said[0])
        # THE OVER-FIRE: the same plan with each key written once has no
        # finding of this kind.
        clean = os.path.join(tmp, "clean.json")
        with open(clean, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        code_c, out_c = _run([clean])
        record("vd3 ...and the plan with each key written once validates with "
               "no key said written twice: %r" % ((code_c, out_c[-160:]),),
               code_c == 0 and "written twice" not in out_c)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cli(argv):
    """`(exit, stdout)` of this command run as the main loop runs it: a process."""
    import subprocess
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")
    done = subprocess.run(
        [sys.executable, _loader.script_path("validate-manifest.py")] + argv,
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _cases_success_line(record, path):
    """A valid plan, said in one line; an invalid one, and `--verbose`, in full."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(_skills_plan((("P0", 7), ("P1", 5))), fh)
    code, short = _cli([path])
    lines = short.splitlines()
    record("sl1 a valid plan prints ONE line within the byte bound - the OK "
           "line, which names the file it read and the warnings it counted, "
           "and that `--verbose` prints them: %r" % (short,),
           code == 0 and len(lines) == 1
           and len(lines[0].encode("utf-8")) <= 200
           and lines[0].startswith("OK: %s valid" % (path,))
           and "--verbose" in lines[0])
    vcode, verbose = _cli([path, "--verbose"])
    record("sl2 ...and `--verbose` prints what `--verbose` always printed, "
           "every warning on its own line, byte for byte",
           vcode == 0 and verbose == _run([path, "--verbose"])[1]
           and len(verbose.splitlines()) > 1)
    bad = _skills_plan((("P0", 7),))
    bad["phases"][1]["tasks"][0]["status"] = "doing"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(bad, fh)
    bcode, refused = _cli([path])
    record("sl3 an INVALID plan prints in full, exactly as it always did - the "
           "deny twin of sl1: %r" % (refused[-120:],),
           bcode == 1 and refused == _run([path])[1]
           and "FINDING: " in refused and "INVALID: " in refused)


def _cases_bug_value_types(record, path):
    """A bug value the published schema refuses validated in 3.0.1, so inside
    the 3.x line it is a warning and the command still exits 0 - the half a CI
    job and every mutating verb's pre-check actually read."""
    plan = _valid_manifest()
    plan["bugs"][0]["files"] = "src/a.ts"
    plan["bugs"][0]["severity"] = 3
    f, w = M.validate(plan)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    code, out = _run([path])
    typed = [x for x in w if "the published schema refuses this value; "
             "validate-manifest will refuse it from 4.0.0 (a warning in 3.x)" in x]
    record("c49 a bug whose `files` is a string and whose `severity` is a "
           "number VALIDATES in this major line: no finding, one warning per "
           "field naming 4.0.0, and validate-manifest exits 0: %r"
           % ((f, typed, code),),
           f == [] and code == 0 and len(typed) == 2
           and any("files is string" in x for x in typed)
           and any("severity is integer" in x for x in typed))

    # THE ENTRY POINT LOADS THE SCHEMA, ONCE, AND HANDS IT IN. The loader is
    # replaced by a counter for the span of one run: handed the schema, the
    # rules read nothing, so exactly one read means main() loaded it and
    # passed it; two would mean the rules fell back to their own.
    import _manifest_crossrefs as _xr                             # noqa: E402
    real = _xr.load_plan_schema
    reads = []

    def counting(root=None):
        reads.append(root)
        return real(root)

    def broken(root=None):
        raise OSError("schema gone")
    _xr.load_plan_schema = counting
    try:
        code_once, out_once = _run([path])
    finally:
        _xr.load_plan_schema = real
    record("c50 validate-manifest reads the schema ONCE and hands it to the "
           "rules, which type the bug values with it (reads %d, exit %d)"
           % (len(reads), code_once),
           len(reads) == 1 and code_once == 0 and "files is string" in out_once)
    _xr.load_plan_schema = broken
    try:
        code_gone, out_gone = _run([path])
    finally:
        _xr.load_plan_schema = real
    record("c51 FAIL LOUD AT THE ENTRY POINT: a schema the command cannot read is "
           "a FINDING saying the install is broken, and it exits 1: %r"
           % ((code_gone, out_gone[:300]),),
           code_gone == 1 and "install is broken" in out_gone
           and "FINDING" in out_gone)


# --- the published schema, applied to the whole plan ---------------------------
# Where `ajv` (CI's `ajv-cli validate --spec=draft2020 --all-errors`) rejects each
# planted violation, as the path this command's lines name. Recorded from a real
# ajv run over the same plants; ajv names an extra key's PARENT with the key in
# `params`, and the line here names the key itself.
SCHEMA_PLANTS = (
    ("null where a string is required",
     lambda m: m["phases"][0].__setitem__("title", None),
     ["phases[0].title"]),
    ("a value off its enum",
     lambda m: m["phases"][0]["tasks"][0].__setitem__("status", "bogus"),
     ["phases[0].tasks[0].status"]),
    ("an extra key where additionalProperties is false",
     lambda m: m["meta"].__setitem__(
         "ado", {"stateMap": {"phase": {"pending": "New"}, "sprint": 1}}),
     ["meta.ado.stateMap.sprint"]),
    ("a minimum and an enum at once",
     lambda m: (m["phases"][0].__setitem__("priority", 0),
                m["phases"][0]["tasks"][0]["tests"].__setitem__("mode", None)),
     ["phases[0].priority", "phases[0].tasks[0].tests.mode"]),
)
SCHEMA_PLANS = ("plugins/audit/templates/audit-plan.starter.json",
                "docs/audit/audit-plan.json",
                "examples/acme-store/audit-plan.json")
LIVE_PLANS = ("docs/audit/audit-plan.json",)


def _schema_lines(lines):
    """The lines the whole-plan schema check raised, by their rule code."""
    import _output                                                 # noqa: E402
    return [x for x in lines
            if (_output.finding_code(x) or "").startswith("rules.schema.")]


def _cases_schema_parity(record, path):
    """validate-manifest applies the published schema to the WHOLE plan, and
    rejects (under --strict) exactly where ajv rejects."""
    import _manifest_io as _mio                                   # noqa: E402
    import _manifest_rules                                        # noqa: E402
    import _output                                                 # noqa: E402
    schema, unreadable = _manifest_rules.load_validation_schema()
    clean = {}
    for rel in SCHEMA_PLANS:
        full = os.path.join(_output.REPO_ROOT, rel)
        f, w = M.validate(_mio.load_manifest(full), schema=schema)
        # The live plan is mutable: --strict exits 1 on any finding it carries,
        # so its exit code is the gate's own validate step, not this suite's.
        code = 0 if rel in LIVE_PLANS else _run([full, "--strict"])[0]
        clean[rel] = (_schema_lines(f + w), code)
    record("sp1 ALLOW: the starter, this repository's own plan and the shipped "
           "example - three plans ajv accepts - carry no schema line, and the "
           "frozen two pass --strict: %r" % (clean,),
           unreadable == [] and all(lines == [] and code == 0
                                    for lines, code in clean.values()), clean)
    starter = os.path.join(_output.REPO_ROOT, SCHEMA_PLANS[0])
    with open(starter, "r", encoding="utf-8") as fh:
        base = json.load(fh)
    faults = {}
    for name, plant, expected in SCHEMA_PLANTS:
        plan = copy.deepcopy(base)
        plant(plan)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        f, w = M.validate(plan, schema=schema)
        lines = _schema_lines(f + w)
        named = sorted(x.split(" ", 1)[0] for x in lines)
        code, out = _run([path, "--strict"])
        if (named != sorted(expected) or code != 1
                or not all(("FINDING: " + e) in out for e in expected)):
            faults[name] = (named, code, out[-400:])
    record("sp2 RED-FIRST: each planted violation - null where a string is "
           "required, a value off its enum, an extra key where "
           "additionalProperties is false, a minimum - is named at exactly the "
           "path ajv rejects, once, and --strict exits 1 on it: %r" % (faults,),
           faults == {}, faults)
    plan = copy.deepcopy(base)
    plan["phases"][0]["priority"] = 0
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    f, w = M.validate(plan, schema=schema)
    code, out = _run([path, "--verbose"])
    record("sp3 ...and WITHOUT --strict a value only the schema refuses is a "
           "WARNING naming 4.0.0 and the plan still validates, exit 0 - "
           "COMPATIBILITY.md's 'Validation stays additive' within 3.x: %r"
           % ((_schema_lines(f), _schema_lines(w), code),),
           _schema_lines(f) == [] and len(_schema_lines(w)) == 1
           and "will refuse it from 4.0.0" in _schema_lines(w)[0]
           and code == 0 and "phases[0].priority 0" in out)

    held = {}
    for label, task_map in (("held", {"held": "On Hold"}),
                            ("neighbour", {"held": "On Hold", "heldd": "x"})):
        plan = copy.deepcopy(base)
        plan["meta"]["ado"] = {"stateMap": {"task": task_map}}
        held[label] = _schema_lines(M.validate(plan, schema=schema)[0]
                                    + M.validate(plan, schema=schema)[1])
    record("sp4 meta.ado.stateMap.task names `held` - the state the built-in "
           "map and the hold verb already speak - and the schema accepts it "
           "(no schema line), while a key beside it that no map knows is "
           "still named, so the allowance is the one key and not the object: "
           "%r" % (held,),
           held["held"] == []
           and [x.split(" ", 1)[0] for x in held["neighbour"]]
           == ["meta.ado.stateMap.task.heldd"], held)


_RR_AT = "2026-11-18T10:00:00Z"


def _rr_run(run_id, status="passed"):
    return {"runId": run_id, "status": status, "at": _RR_AT,
            "steps": [{"name": "sweep", "exit": 0}]}


def _rr_record():
    """A record carrying a repeated run and a red's kept base run - every
    place a run record sits inside a record."""
    out = _rr_run("VR", "failed")
    out["repeatedRun"] = _rr_run("VS")
    out["baseRed"] = {"verdict": "no-base", "baseRuns": [_rr_run("VB")]}
    return out


def _rr_shapes():
    """`[(label, record)]` - the well-formed record and each way one of its
    runs breaks the run record's shape: a required key gone, `steps` not a
    list, a step not an object, and each container the wrong type."""
    shapes = [("well-formed", _rr_record())]
    places = (("the record", lambda r: r),
              ("its repeated run", lambda r: r["repeatedRun"]),
              ("its kept base run", lambda r: r["baseRed"]["baseRuns"][0]))
    for where, at in places:
        for key in ("runId", "status", "at", "steps"):
            rec = _rr_record()
            del at(rec)[key]
            shapes.append(("%s without %s" % (where, key), rec))
        for label, value in (("steps 5", 5), ("a step 5", [5])):
            rec = _rr_record()
            at(rec)["steps"] = value
            shapes.append(("%s with %s" % (where, label), rec))
    for label, plant in (
            ("a repeated run 5", lambda r: r.update(repeatedRun=5)),
            ("a repeated run null", lambda r: r.update(repeatedRun=None)),
            ("a base reading 5", lambda r: r.update(baseRed=5)),
            ("base runs 5", lambda r: r["baseRed"].update(baseRuns=5)),
            ("a base run 5", lambda r: r["baseRed"].update(baseRuns=[5]))):
        rec = _rr_record()
        plant(rec)
        shapes.append((label, rec))
    return shapes


def _vfr_said(path, meta_extra):
    """`(exit code, lines naming the plan's full-run keys)` of the validator
    over `_valid_manifest` with `meta_extra` merged into its meta."""
    plan = _valid_manifest()
    plan["meta"].update(meta_extra)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    code, out = _run([path, "--verbose"])
    return code, [ln for ln in out.splitlines()
                  if "lastFullRun" in ln or "lastMeasuredFullRun" in ln]


def _cases_full_run_record(record, path):
    """(vfr) The plan's full-run record (`meta.lastFullRun`) is a run record:
    the validator takes the writer's shape and says, as it says a subject's
    record, a full record its reader would refuse; the newest measured full
    run (`meta.lastMeasuredFullRun`) is held to the shape a phase's held run
    is."""
    well = dict(_rr_run("VF-RED", "failed"),
                selectionMiss=[{"test": "tests/test_a.py", "phases": ["P0"],
                                "sources": ["src/a.ts"]}])
    measured = {"runId": "VF-GREEN", "at": _RR_AT, "head": "a" * 40,
                "status": "passed", "entries": 1,
                "digest": "sha256:" + "0" * 64}
    good = _vfr_said(path, {"lastFullRun": well,
                            "lastMeasuredFullRun": measured})
    record("vfr1 ALLOW: a full run's record carrying its selection miss, and "
           "the newest measured full run in a held run's shape, validate with "
           "nothing said about either: %r" % (good,),
           good == (0, []))
    steps = _vfr_said(path, {"lastFullRun": dict(well, steps=5)})
    miss = _vfr_said(path, {"lastFullRun": dict(
        well, selectionMiss=[{"phases": ["P0"]}])})
    share = _vfr_said(path, {"lastFullRun": dict(
        well, sharedWithRepeated=["status"])})
    red = _vfr_said(path, {"lastMeasuredFullRun": dict(measured,
                                                        status="failed")})
    record("vfr2 RED-FIRST: a full run's record that is not the record's "
           "shape - steps a number, a selection miss naming no test, a share "
           "rewriting its status - and a newest measured run whose status is "
           "not passed are each said, naming the key and the release that "
           "refuses it, and the plan still validates in 3.x: %r"
           % ((steps, miss, share, red),),
           all(code == 0 and len(said) == 1 and "(a warning in 3.x)" in said[0]
               for code, said in (steps, miss, share, red))
           and "lastFullRun.steps" in steps[1][0]
           and "selectionMiss" in miss[1][0]
           and "sharedWithRepeated" in share[1][0]
           and "lastMeasuredFullRun" in red[1][0])


_CI_SHA_RED = "a" * 40
_CI_SHA_GREEN = "b" * 40


def _ci_run(run_id, sha, conclusion, at):
    return {"runId": run_id, "sha": sha, "conclusion": conclusion, "at": at}


def _ci_written():
    """A phase's `ci` as `full-gate.py` leaves it after a red run and the green
    one that closed it: the newest run, `history` of both, and the closed `red`."""
    red = _ci_run("101", _CI_SHA_RED, "failure", "2026-12-01T10:00:00Z")
    red["failing"] = [{"job": "sweep", "steps": ["Run the sweep"]}]
    unread = _ci_run("102", _CI_SHA_RED, "timed_out", "2026-12-01T11:00:00Z")
    unread["failingWhy"] = "the failing jobs could not be read (gh); open the run"
    green = _ci_run("103", _CI_SHA_GREEN, "success", "2026-12-01T12:00:00Z")
    held = dict(unread, openedBy="101", closedBy="103", closedSha=_CI_SHA_GREEN,
                closedAt=green["at"])
    return dict(green, supersedes="102", history=[red, unread, green], red=held)


def _ci_said(path, ci):
    """`(exit code, lines naming the phase's ci)` of the validator over
    `_valid_manifest` with `ci` as its phase's."""
    plan = _valid_manifest()
    plan["phases"][0]["ci"] = ci
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    code, out = _run([path, "--verbose"])
    return code, [ln for ln in out.splitlines() if ".ci" in ln]


def _cases_ci_record(record, path):
    """(cir) A phase's `ci` declares what `full-gate.py` keeps beside the run:
    `red` and `history` are typed, so a shape the writer never writes is said."""
    good = _ci_said(path, _ci_written())
    record("cir1 ALLOW: a ci record as full-gate.py writes it - the newest run, "
           "a history of runs read and unread, and a closed red record - "
           "validates with nothing said about ci: %r" % (good,),
           good == (0, []))
    open_red = _ci_written()
    open_red["red"] = dict(open_red["history"][0], openedBy="101")
    open_ok = _ci_said(path, open_red)
    record("cir2 ALLOW: an open red record (no closedBy) validates: %r"
           % (open_ok,), open_ok == (0, []))
    bad = {}
    for label, plant in (
            ("red a string", lambda c: c.update(red="red")),
            ("red without openedBy", lambda c: c["red"].pop("openedBy")),
            ("history a string", lambda c: c.update(history="runs")),
            ("a history entry a number", lambda c: c["history"].append(5)),
            ("a history entry's failing a string",
             lambda c: c["history"][0].update(failing="sweep")),
            ("red's failing a job without steps",
             lambda c: c["red"].update(failing=[{"job": "sweep"}]))):
        ci = _ci_written()
        plant(ci)
        bad[label] = _ci_said(path, ci)
    record("cir3 RED-FIRST: a ci whose red is a string, whose red names no "
           "openedBy, whose history is not a list of runs, or whose failing is "
           "not a list of jobs is each said once, at the key, and the plan "
           "still validates in 3.x: %r" % (bad,),
           all(code == 0 and len(said) == 1 and "(a warning in 3.x)" in said[0]
               for code, said in bad.values()))


def _cases_run_record_schema(record, path):
    """The published schema types the run a repeat carries and each kept base
    run as a run record, as the reader reads them - a warning in 3.x - and the
    reader and the schema agree about every shape walked; the share rules no
    schema keyword here states are said by the validator too."""
    import _evidence_io as _ev                                     # noqa: E402
    import _json_schema as _js                                     # noqa: E402
    import _manifest_rules                                         # noqa: E402
    schema, _unread = _manifest_rules.load_validation_schema()
    lines = {}
    for label, plant in (
            ("repeatedRun.steps", lambda r: r["repeatedRun"].update(steps=5)),
            ("baseRed.baseRuns[0].steps",
             lambda r: r["baseRed"]["baseRuns"][0].update(steps=5))):
        plan = _valid_manifest()
        rec = _rr_record()
        plant(rec)
        plan["phases"][0]["tasks"][0]["lastRun"] = rec
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        code, out = _run([path, "--verbose"])
        lines[label] = (code, [ln for ln in out.splitlines()
                               if ("lastRun.%s" % (label,)) in ln])
    record("rr1 RED-FIRST: The schema types both as a run record (a warning in "
           "3.x) - a carried run and a kept base run whose `steps` is a number "
           "are each a schema warning at their own path, naming the release "
           "that refuses it, and the plan still validates: %r" % (lines,),
           all(code == 0 and len(said) == 1 and "(a warning in 3.x)" in said[0]
               for code, said in lines.values()))
    walked = []
    for label, rec in _rr_shapes():
        reader = _ev.record_problem(rec, schema)
        found = _js.check_findings({"$ref": "#/$defs/lastRun"}, rec, schema,
                                   "lastRun")[0]
        walked.append((label, reader is None, not found))
    differ = [w for w in walked if w[1] != w[2]]
    record("rr2 RED-FIRST: THE READER AND THE SCHEMA AGREE about every shape "
           "walked - each run a record holds, each required key gone, each "
           "container the wrong type - %d shape(s), the well-formed one read "
           "by both; where they differ: %r" % (len(walked), differ),
           len(walked) == 24 and differ == []
           and walked[0] == ("well-formed", True, True)
           and all(not r for _l, r, _s in walked[1:]))
    both = _rr_record()
    both["sharedWithRepeated"] = ["steps"]
    never = _rr_record()
    never["sharedWithRepeated"] = ["status"]
    said = {}
    for label, rec in (("both arms", both), ("a never-shared key", never)):
        plan = _valid_manifest()
        plan["phases"][0]["tasks"][0]["lastRun"] = rec
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        code, out = _run([path, "--verbose"])
        why = str((_ev.record_problem(rec, schema) or {}).get("why"))
        said[label] = (code, why, [ln for ln in out.splitlines()
                                   if "sharedWithRepeated" in ln])
    record("rr3 RED-FIRST: A RECORD HOLDING `steps` BESIDE A `steps` SHARE is "
           "said as what to repair - the reader's sentence and a validator "
           "warning name `steps` and the share, never 'matches more than one' "
           "alone - and a share naming a key the writer never shares is said "
           "by the validator as the reader says it: %r" % (said,),
           all(code == 0 and "sharedWithRepeated" in why
               and "more than one" not in why and lines_
               and any("(a warning in 3.x)" in ln for ln in lines_)
               for code, why, lines_ in said.values())
           and "`steps`" in said["both arms"][1]
           and "`status`" in said["a never-shared key"][1])


# Where `_ru_project` writes the record's `status` twice, as the validator's
# finding names it: the plan file is refused whole by the door it reads through.
_RU_TWICE_AT = "/phases/0/tasks/0/lastRun/status"

# Each way a record breaks a rule of the reader's, planted in the plan's text,
# beside one the schema itself refuses: (label, field the warning names, plant).
_RU_SHAPES = (
    ("at empty", "lastRun.at", lambda r: r.update(at="")),
    ("at not a time", "lastRun.at", lambda r: r.update(at="not a time")),
    ("at no such day", "lastRun.at",
     lambda r: r.update(at="2026-13-45T99:00:00Z")),
    ("a repeated run's at", "lastRun.repeatedRun.at",
     lambda r: r.update(repeatedRun=dict(_rr_run("RU-SRC"),
                                         at="not a time"))),
    ("status written twice", "lastRun.status", None),
    ("steps beside a share of them", "lastRun.sharedWithRepeated",
     lambda r: r.update(sharedWithRepeated=["steps"],
                        repeatedRun=_rr_run("RU-SRC"))),
    ("steps not a list (the schema's)", "lastRun.steps",
     lambda r: r.update(steps=5)))


def _ru_project(root, plant):
    """A git project at `root` whose one-file plan's task P1.1 - on its
    phase's gate, a command that passes - holds a red record with `plant`
    applied, or, with None, the record's `status` written twice."""
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    os.makedirs(os.path.join(root, "src"))
    with open(os.path.join(root, "src", "a.py"), "w") as fh:
        fh.write("A = 1\n")
    rec = _rr_run("RU-RED", "failed")
    if plant is not None:
        plant(rec)
    plan = {"meta": {"version": 2, "buildCommands": {
                "chk": '"%s" -c "pass"' % (sys.executable,)}},
            "phases": [{"id": "P1", "title": "One", "status": "in_progress",
                        "testGate": ["chk"], "tasks": [
                            {"id": "P1.1", "title": "t",
                             "status": "in_progress", "files": ["src/a.py"],
                             "lastRun": rec}]}],
            "fileIndex": {"src/a.py": ["P1.1"]}}
    text = json.dumps(plan)
    if plant is None:
        text = text.replace('"status": "failed"',
                            '"status": "failed", "status": "passed"', 1)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w") as fh:
        fh.write(text)
    _harness.git(None, "init", "-q", root)
    _harness.git(root, "config", "user.name", "ru")
    _harness.git(root, "config", "user.email", "ru@example.invalid")
    _harness.git(root, "add", "-A")
    _harness.git(root, "commit", "-q", "-m", "base")
    return mpath


def _cases_reader_rules(record):
    """(ru) A record the plugin's reader refuses and the schema accepts - an
    `at` that names no moment, a field written twice, a share that rewrites a
    verdict - is a warning in the channel and the sentence a record the
    schema refuses gets, naming its file and field; and the remedy the reader
    prints, run as printed, records over it and takes the warning away."""
    import subprocess                                              # noqa: E402
    import _evidence_io as _ev                                     # noqa: E402
    rtg = _loader.script_path("run-test-gate.py")
    seen, twice_first = [], []
    env = dict((k, v) for k, v in os.environ.items()
               if k != "CLAUDE_PROJECT_DIR")

    def run_all(root, commands):
        out = []
        for command in commands:
            done = subprocess.run(
                [sys.executable, rtg] + command.split()[1:], cwd=root,
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out.append((done.returncode,
                        done.stdout.decode("utf-8", "replace")))
        return out
    for label, field, plant in _RU_SHAPES:
        root = _harness.fixture_root("validate-reader-rules-")
        try:
            mpath = _ru_project(root, plant)
            code, out = _run([mpath, "--verbose"])
            # A KEY WRITTEN TWICE IS THE DOOR'S FINDING: the plan file is
            # refused whole, the key named at its pointer, rather than one
            # record warned about in a plan that otherwise validates.
            said = [ln for ln in out.splitlines()
                    if (ln.startswith("FINDING: ") and _RU_TWICE_AT in ln
                        if plant is None else
                        field in ln and "(a warning in 3.x)" in ln)]
            entries = _ev.plan_unreadable(mpath, root)["unreadableRecords"]
            commands = [c for e in entries for c in _ev.rerecord_commands(e)]
            if plant is None:
                # A KEY WRITTEN TWICE IS NOT RECORDED OVER: the file is left
                # as it is, the sentence naming the way out - the copy not
                # meant deleted by hand - which is then taken.
                said_first = _ev.unreadable_records_sentence(entries) or ""
                first = run_all(root, commands)
                with open(mpath) as fh:
                    held = fh.read()
                # The hand step itself, not "by hand": the general advice
                # already offers to repair a field by hand.
                twice_first.append((
                    "copy of each key written twice that is not meant" in
                    said_first and bool(first) and all(
                        code_ != 0 and "written twice" in text
                        for code_, text in first),
                    said_first[-200:], [(c, t[-200:]) for c, t in first]))
                with open(mpath, "w") as fh:
                    fh.write(held.replace('"status": "failed", "status": '
                                          '"passed"', '"status": "failed"', 1))
            ran = [(c, t[-300:]) for c, t in run_all(root, commands)]
            after_code, after = _run([mpath, "--verbose"])
            left = [ln for ln in after.splitlines() if "lastRun" in ln]
            seen.append((label, code, said, commands, ran, after_code, left,
                         _ev.plan_unreadable(mpath, root)
                         ["unreadableRecords"]))
        finally:
            _harness.remove_tree(root)
    wrong = [s for s in seen if not _ru_ok(s)]
    record("ru1 RED-FIRST: each record the reader refuses is one warning, in "
           "the channel and sentence a schema-refused record gets, naming its "
           "file and field - an `at` that names no moment, a repeated run's, "
           "a share beside the field it shares - or, for a field written "
           "twice, the one finding naming its file and pointer - and "
           "the reader's own remedy, run as printed, records over it - for a "
           "key written twice, once the copy not meant is deleted by hand, "
           "as the sentence says, the command refusing before that - after "
           "which neither the validator nor the reader names a record: "
           "wrong %r of %d shapes; key written twice %r"
           % (wrong, len(seen), twice_first),
           len(seen) == len(_RU_SHAPES) and wrong == []
           and len(twice_first) == 1 and twice_first[0][0] is True)


def _ru_ok(seen):
    """Whether one shape's run (`_cases_reader_rules`' row) is the answer:
    one warning naming the file and field (the reader's spelling, or the
    schema's for the shape it refuses), the one remedy, run and green, then
    nothing said and nothing unreadable."""
    label, code, said, commands, ran, after_code, left, lost = seen
    field = dict((lab, f) for lab, f, _p in _RU_SHAPES)[label]
    twice = dict((lab, p) for lab, _f, p in _RU_SHAPES)[label] is None
    named = len(said) == 1 and (
        ("docs/audit/audit-plan.json: task P1.1's %s" % (field,)) in said[0]
        or ("phases[0].tasks[0].%s" % (field,)) in said[0]
        or (twice and "audit-plan.json" in said[0].replace(os.sep, "/")
            and _RU_TWICE_AT in said[0]))
    return (code == (1 if twice else 0) and named
            and commands == ["run-test-gate.py docs/audit/audit-plan.json P1 "
                             "--task P1.1 --record"]
            and [r[0] for r in ran] == [0]
            and after_code == 0 and left == [] and lost == [])


def _cases_never_raises(record, path):
    """validate() never raises: every value of the shipped example, replaced
    by a list or an object, is a finding or a warning, never a TypeError."""
    import _manifest_io as _mio                                   # noqa: E402
    import _manifest_rules                                        # noqa: E402
    import _output                                                 # noqa: E402
    base = _mio.load_manifest(os.path.join(
        _output.REPO_ROOT, "examples", "acme-store", "audit-plan.json"))
    base.setdefault("bugs", []).append(
        {"id": "BUG-90", "title": "t", "status": "open", "taskId": "P1.1"})
    schema, _u = _manifest_rules.load_validation_schema()
    leaves = []

    def walk(node, at):
        if isinstance(node, dict):
            for key, val in node.items():
                walk(val, at + [key])
        elif isinstance(node, list):
            for i, val in enumerate(node[:2]):
                walk(val, at + [i])
        elif isinstance(node, (str, int)) and not isinstance(node, bool):
            leaves.append(at)
    walk(base, [])
    raised = {}
    for at in leaves:
        for bad in (["x"], {"a": 1}):
            plan = copy.deepcopy(base)
            node = plan
            for key in at[:-1]:
                node = node[key]
            node[at[-1]] = bad
            try:
                _manifest_rules.validate(plan, schema=schema)
            except Exception as exc:                  # the defect under test
                raised.setdefault(type(exc).__name__, []).append(at)
    record("nr1 RED-FIRST: no value of the shipped example (bug ids and taskIds "
           "included), replaced by a list or an object, makes validate() raise "
           "- %d leaves walked: %r" % (len(leaves), raised),
           raised == {} and len(leaves) > 100, raised)
    plan = _valid_manifest()
    plan["bugs"][0]["id"] = ["BUG-1"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    code, out = _run([path])
    record("nr2 ...and the command names the field rather than reporting an "
           "internal validator error: %r" % (out[-300:],),
           code == 1 and "internal validator error" not in out
           and "'id' must be a string, got an array" in out)


def _cases_output(record, path):
    """The printed contract: how many lines a repeated warning becomes."""
    # The plan the defect was measured on — four untagged phases holding
    # 7 + 5 + 1 + 6 tasks, which is what produced the block this collapses.
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(_skills_plan((("P0", 7), ("P1", 5), ("BF1", 1), ("P8", 6))), fh)
    code, text = _run([path])
    warn_lines = [ln for ln in text.splitlines() if ln.startswith("WARNING: ")]
    vcode, vtext = _run([path, "--verbose"])
    vwarn = [ln for ln in vtext.splitlines() if ln.startswith("WARNING: ")]
    record("c12 a rule that fires once per task prints ONE line naming the count "
           "and the phases, and `--verbose` still prints every one - counted on "
           "both sides, because a collapse that also emitted the members would "
           "satisfy either assertion alone: %d line(s), %d with --verbose"
           % (len(warn_lines), len(vwarn)),
           code == 0 and vcode == 0
           and len(warn_lines) == 1 and len(vwarn) == 19
           and warn_lines[0].startswith("WARNING: 19 tasks in 4 phases "
                                        "(P0, P1, BF1, P8; --verbose names each): ")
           and text.rstrip().endswith("1 warning line(s), 19 item(s))"))

    # The negative that pairs with it, and the reason findings were left alone:
    # a finding stops the command and is read item by item. Three of them share
    # one body here, so a collapse applied to the wrong list would print one.
    bad = _valid_manifest()
    for task in bad["phases"][0]["tasks"]:
        task["blockedBy"] = ["ZZ"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(bad, fh)
    fcode, ftext = _run([path])
    flines = [ln for ln in ftext.splitlines() if ln.startswith("FINDING: ")]
    record("c13 findings that share one body are NOT collapsed - two identical "
           "messages naming two tasks stay two lines, and the INVALID tail still "
           "counts them: %d line(s)" % (len(flines),),
           fcode == 1 and len(flines) == 2
           and "INVALID: 2 finding(s)" in ftext)

    # --- the summary has to be derivable from the body ---------------------------
    # The defect this pins closed printed a pair of WARNING lines and a total in
    # the twenties, both true, with nothing on the surface joining them. So the
    # assertion is not the literal tail: it is the tail rebuilt FROM THE LINES the
    # same run printed, which is the only thing that makes the number checkable
    # and the only shape that would have failed before the fix.
    plan = _skills_plan((("P0", 7), ("P1", 5), ("BF1", 1), ("P8", 6)))
    plan["meta"]["nonsenseKey"] = 1          # a second, differently-shaped warning
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    tcode, ttext = _run([path])
    tlines = [ln for ln in ttext.splitlines() if ln.startswith("WARNING: ")]
    _, vtext2 = _run([path, "--verbose"])
    titems = [ln for ln in vtext2.splitlines() if ln.startswith("WARNING: ")]
    record("c15 when the collapse does something, the OK line names BOTH the "
           "lines it printed and the items behind them - rebuilt from this run's "
           "own output, so a total nobody can reach from the body fails here: "
           "%d line(s), %d item(s), tail %r"
           % (len(tlines), len(titems), ttext.rstrip()[-40:]),
           tcode == 0 and len(tlines) == 2 and len(titems) == 20
           and ttext.rstrip().endswith(
               M.warning_tail(len(tlines), len(titems)) + ")")
           and ttext.rstrip().endswith("2 warning line(s), 20 item(s))"))

    # THE SECOND DIRECTION, and it reads vacuous by design: a tail that named two
    # numbers unconditionally would satisfy c15 for ever while telling a reader of
    # an ordinary one-warning run to reconcile a number with itself. This is the
    # only case that fails when `warning_tail` stops being conditional.
    lone = _valid_manifest()
    lone["meta"]["nonsenseKey"] = 1
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(lone, fh)
    lcode, ltext = _run([path])
    llines = [ln for ln in ltext.splitlines() if ln.startswith("WARNING: ")]
    record("c16 ...and when nothing collapsed there is ONE number, because the "
           "two counts are then the same fact and a reader can count the lines: "
           "%d line(s), tail %r" % (len(llines), ltext.rstrip()[-30:]),
           lcode == 0 and len(llines) == 1
           and ltext.rstrip().endswith(", 1 warning(s))")
           and "item(s)" not in ltext)
    record("c17 warning_tail is silent when there is nothing to count - a plan "
           "with no warnings must not grow a `0` where the tail used to be "
           "absent: %r" % (M.warning_tail(0, 0),),
           M.warning_tail(0, 0) == ""
           and M.warning_tail(1, 1) == ", 1 warning(s)"
           and M.warning_tail(2, 20) == ", 2 warning line(s), 20 item(s)")

    record("c14 `--verbose` is a flag and not the path - passing it alone is "
           "still the usage error it was, so the flag cannot be mistaken for a "
           "manifest and silently validate nothing",
           M.main(["--verbose"]) == 2)


def _cases_test_evidence(record, path):
    """The evidence recorder's manifest keys through the front door.

    Two of them now, at three levels: `testEvidence` on a task and on a phase,
    and `meta.evidenceSince` on the document's header. They share a suite because
    they share the command's entire involvement in them - the typo-catcher, and
    the back-compat claim that a plan carrying neither validates identically -
    and because the three level sets are separate literals, so a case at one
    level says nothing about the other two.

    `testEvidence` is a POINTER at the append-only evidence ledger kept beside
    the manifest; `meta.evidenceSince` says when that ledger could first have
    held anything at all. Both are worth driving from here rather than from the
    sets: "the key is in `_manifest_vocab.KNOWN_TASK`" is a fact about a literal,
    while "a real key draws no warning and a misspelt one does" is the consequence
    a user sees, and only the second fails when the level stops consulting the set.
    """
    good = {"runId": "2026-08-26T14:03:11Z.7f3a91", "status": "failed",
            "at": "2026-08-26T14:03:11Z"}

    def _out(plan):
        """`(exit code, FINDING lines, WARNING lines)` for one manifest."""
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        code, text = _run([path])
        return (code,
                [ln for ln in text.splitlines() if ln.startswith("FINDING: ")],
                [ln for ln in text.splitlines() if ln.startswith("WARNING: ")])

    bare = _out(_valid_manifest())

    _task_ok = _valid_manifest()
    _task_ok["phases"][0]["tasks"][0]["testEvidence"] = dict(good)
    task_ok = _out(_task_ok)
    # A CASE collision, because that is the hint's mechanism: `_unknown_keys` folds
    # case and looks the key up, so `testevidence` names the key it was meant to be
    # and `testEvidenc` would only get the generic line. The generic line is the one
    # this key already drew before it was declared, so it proves nothing.
    _task_typo = _valid_manifest()
    _task_typo["phases"][0]["tasks"][0]["testevidence"] = dict(good)
    task_typo = _out(_task_typo)
    record("c18 a task carrying `testEvidence` validates in silence, and a "
           "misspelling of it draws a did-you-mean naming the real key - the PAIR, "
           "because silence on its own is also what a validator that has stopped "
           "looking produces, and a hint on its own would fire for a set that holds "
           "the key at the wrong level: %r / %r" % (task_ok, task_typo),
           task_ok == (0, [], [])
           and task_typo[0] == 0 and task_typo[1] == []
           and len(task_typo[2]) == 1
           and "task P0.1" in task_typo[2][0]
           and "did you mean 'testEvidence'" in task_typo[2][0])

    _phase_ok = _valid_manifest()
    _phase_ok["phases"][0]["testEvidence"] = dict(good)
    phase_ok = _out(_phase_ok)
    _phase_typo = _valid_manifest()
    _phase_typo["phases"][0]["testevidence"] = dict(good)
    phase_typo = _out(_phase_typo)
    record("c19 ...and the same pair holds one level up, on the phase - the key is "
           "declared at both levels and the two sets are separate literals, so a "
           "task-only case would pass over a phase that never learned the word: "
           "%r / %r" % (phase_ok, phase_typo),
           phase_ok == (0, [], [])
           and phase_typo[0] == 0 and phase_typo[1] == []
           and len(phase_typo[2]) == 1
           and "phase P0" in phase_typo[2][0]
           and "did you mean 'testEvidence'" in phase_typo[2][0])

    _both = _valid_manifest()
    _both["phases"][0]["testEvidence"] = dict(good)
    _both["phases"][0]["tasks"][0]["testEvidence"] = dict(good)
    both = _out(_both)
    record("c20 a manifest carrying NO `testEvidence` anywhere gets the same "
           "verdict as one carrying it at both levels - which is the whole "
           "back-compat claim, since absent means 'no evidence recorded' and the "
           "field is additive. The misspelt run is what stops that equality being "
           "a validator that answers the same thing to everything: %r / %r"
           % (bare, both),
           bare == (0, [], []) and both == bare and task_typo != bare)

    # What the command sees INSIDE the block, now that the published schema is
    # applied to the whole plan. `additionalProperties` is permissive at this
    # level and no `_unknown_keys()` call descends into the block, so a cached
    # `attempt` (cut on purpose: a count beside the thing that produces it is
    # this repo's most-repeated defect) still passes unseen - the schema admits
    # it. A `status` the schema's enum does not declare is the schema's line: a
    # WARNING in 3.x, exactly where ajv refuses it.
    _inside = _valid_manifest()
    _inside["phases"][0]["tasks"][0]["testEvidence"] = dict(good, attempt=3,
                                                            status="green")
    _inside["phases"][0]["tasks"][0]["zzzProbe"] = 1
    inside = _out(_inside)
    _in_schema = [x for x in inside[2] if "published schema refuses" in x]
    record("c21 INSIDE the block, the cached `attempt` passes unseen while the "
           "`status` no enum declares is ONE schema warning naming that path - "
           "and the sibling probe on the same task draws its typo warning in the "
           "same run, so the pairing is a fact about the level: %r" % (inside,),
           inside[0] == 0 and inside[1] == []
           and len(inside[2]) == 2 and len(_in_schema) == 1
           and "phases[0].tasks[0].testEvidence.status" in _in_schema[0]
           and "attempt" not in " ".join(inside[2])
           and any("'zzzProbe'" in x and "testEvidence" not in x
                   for x in inside[2]))


    # `meta.evidenceSince` through the same door, one level up. The command's
    # whole involvement is the typo-catcher here too, and the level is a SEPARATE
    # literal from the two above - so a task-and-phase pair would pass over a
    # `meta` that never learned the word.
    _meta_ok = _valid_manifest()
    _meta_ok["meta"]["evidenceSince"] = {
        "at": "2026-06-02T15:38:00Z",
        "runId": "2026-06-02T15:38:00Z.4c1ba7",
        "basis": "the first run this plan recorded"}
    meta_ok = _out(_meta_ok)
    _meta_typo = _valid_manifest()
    _meta_typo["meta"]["evidencesince"] = {"at": "2026-06-02T15:38:00Z"}
    meta_typo = _out(_meta_typo)
    record("c22 a plan stating `meta.evidenceSince` validates in silence, and a "
           "misspelling draws a did-you-mean naming the real key - the PAIR, for "
           "c18's reason, and at a level with its own literal set. The key says "
           "when this plan could FIRST have recorded a run, so a warning about a "
           "correct one would push somebody to delete the thing that excuses "
           "their pre-recorder work: %r / %r" % (meta_ok, meta_typo),
           meta_ok == (0, [], [])
           and meta_typo[0] == 0 and meta_typo[1] == []
           and len(meta_typo[2]) == 1
           and "did you mean 'evidenceSince'" in meta_typo[2][0])

    record("c23 ...and a plan carrying NO boundary gets the same verdict as one "
           "carrying it, which is the whole back-compat claim: the key is "
           "additive, absent means 'nothing here says when recording began', and "
           "every plan written before it existed validates exactly as it did. "
           "The misspelt run is what stops that equality being a validator "
           "answering the same thing to everything: %r / %r" % (bare, meta_ok),
           bare == (0, [], []) and meta_ok == bare and meta_typo != bare)


def _cases_gate_evidence(record, path):
    """The EVIDENCE ARM of 'phase gate runs no suite' - the sentence `validate()`
    cannot print on its own, because it is handed the assembled manifest and
    not the ledger beside it.

    `_check_meta` already asks the CERTAIN arm with no evidence at all
    (`c26` above pins it): a default left EMPTY after `meta.phaseGate.exclude`
    is a warning regardless. This command is the caller that has the PATH, so
    it is the one that can read the ledger and ask the second arm - only when
    the certain one stayed quiet, and only when `exclude` names something at
    all, so an ordinary plan with no `phaseGate` never pays for a ledger read.
    """
    plan = _valid_manifest()
    plan["meta"]["buildCommands"] = {"lint": "eslint .", "test": "pytest -q"}
    plan["meta"]["phaseGate"] = {"exclude": ["test"]}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    project = os.path.dirname(os.path.abspath(path))
    evidence_dir = os.path.join(project, "evidence")
    os.makedirs(evidence_dir, exist_ok=True)
    ledger_path = os.path.join(evidence_dir, "2026-09.gate-evidence-cases.jsonl")

    def _write_ledger(step):
        with open(ledger_path, "w", encoding="utf-8") as fh:
            if step is not None:
                fh.write(json.dumps({"steps": [step]}) + "\n")

    def _warnings():
        code, text = _run([path])
        return code, [ln for ln in text.splitlines()
                      if ln.startswith("WARNING: ")]

    saved_env = os.environ.pop("CLAUDE_PROJECT_DIR", None)
    try:
        _write_ledger({"name": "lint", "suiteReader": "none"})
        code_silent, w_silent = _warnings()
        record("c31 THE REPRO: a phase gate whose only surviving key "
               "(`lint`) never once recorded a suite in the ledger prints "
               "'phase gate runs no suite as far as the ledger shows' - the "
               "arm `validate()` alone cannot reach: %r"
               % ([x for x in w_silent if "no suite" in x],),
               code_silent == 0
               and any("phase gate runs no suite as far as the ledger shows"
                       in x and "lint" in x for x in w_silent))

        _write_ledger({"name": "lint", "suiteReader": "jest"})
        code_running, w_running = _warnings()
        record("c32 ALLOW: the same plan with the ledger recording `jest` "
               "for `lint` prints no such warning - the arm is a claim about "
               "the LEDGER and not about the plan's shape alone: %r"
               % ([x for x in w_running if "no suite" in x],),
               code_running == 0
               and not any("no suite" in x for x in w_running))

        os.remove(ledger_path)
        code_none, w_none = _warnings()
        record("c33 ...and NO ledger at all reads the same as a ledger that "
               "never ran the key - the certain arm already covers 'exclude "
               "removed everything'; this is 'something is left, and as far "
               "as recording goes it has never run': %r"
               % ([x for x in w_none if "no suite" in x],),
               code_none == 0
               and any("no suite" in x for x in w_none))

        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        with open(ledger_path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"steps": [{"name": "lint",
                                            "suiteReader": "none"}]}) + "\n")
            fh.write("{not json, a torn line\n")
        code_torn, w_torn = _warnings()
        record("c35 AN UNREADABLE LEDGER IS SAID, NEVER READ AS 'NO SUITE' - "
               "a torn/unparseable line draws its OWN distinct warning naming "
               "the ledger file, and NOT the 'runs no suite' sentence: a "
               "partial read is not a partial answer to this question, "
               "because the missing row could as easily have been the one "
               "recording `jest`: %r" % (w_torn,),
               code_torn == 0
               and any("could not be fully read" in x
                      and "gate-evidence-cases.jsonl" in x
                      and "not 'phase gate runs no suite'" in x
                      for x in w_torn)
               and not any(x.startswith("WARNING: phase gate runs no suite")
                          for x in w_torn))

        _write_ledger({"name": "lint", "suiteReader": "none"})
        held = copy.deepcopy(plan)
        held["phases"][0]["tasks"][0]["lastRun"] = {
            "runId": "VR-RED", "status": "failed",
            "at": "2026-11-18T12:00:00Z", "steps": 5}
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(held, fh)
        code_rec, w_rec = _warnings()
        record("su1 RED-FIRST: A PLAN RECORD THAT WOULD NOT READ IS SAID, NEVER "
               "READ AS 'NO SUITE' - the run it held may be the one recording a "
               "suite, so the warning names the record and the field and says "
               "this is not 'phase gate runs no suite': %r" % (w_rec,),
               code_rec == 0
               and any("not 'phase gate runs no suite'" in x
                       and "lastRun.steps" in x and "P0.1" in x
                       for x in w_rec)
               and not any(x.startswith("WARNING: phase gate runs no suite")
                           for x in w_rec))

        with open(path, "w", encoding="utf-8") as fh:
            json.dump(_valid_manifest(), fh)
        code_plain, w_plain = _warnings()
        record("c34 ALLOW: a plan with no `meta.phaseGate` at all never asks "
               "the ledger question in the first place - no `no suite` "
               "warning, whatever a ledger sitting beside it might say: %r"
               % ([x for x in w_plain if "no suite" in x],),
               code_plain == 0 and not any("no suite" in x for x in w_plain))
    finally:
        if saved_env is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = saved_env
        import shutil                                              # noqa: E402
        shutil.rmtree(evidence_dir, ignore_errors=True)


# --- meta.muted: a quarantine is only as honest as the bug it names ------------
def _muted_plan(entry):
    """`_valid_manifest()` carrying ONE `meta.muted` entry - BUG-1 is in bugs[].

    The dates are far enough either side of any real clock that the cases do
    not depend on the day they run: the validator reads today's date, and a
    case that pinned a near date would go red on its own some morning.
    """
    plan = _valid_manifest()
    plan["meta"]["muted"] = [entry]
    return plan


def _mute(**over):
    """A well-formed, unexpired entry naming a bug the plan holds, with `over`
    replacing or (value None) removing fields."""
    entry = {"test": "e2e/cart.spec.ts", "reason": "races the payment stub",
             "owner": "checkout team", "until": "2999-12-31", "bugId": "BUG-1"}
    for key, value in over.items():
        if value is None:
            entry.pop(key, None)
        else:
            entry[key] = value
    return entry


def _cases_muted(record, path):
    """A mute with no bug, or naming one the plan does not hold, is a FINDING;
    an expired one is a WARNING and the plan stays valid.

    Asserted through `main()` as well as `validate()`, because the exit code is
    the half a CI job and every mutating verb's pre-check actually read.
    """
    def _cli(plan):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        return _run([path])

    def _muted_lines(lines):
        # Both spellings: the rule's own lines open `meta.muted[i]`, while the
        # typo-catcher names an unknown key as `meta: unknown key 'muted'`.
        return [x for x in lines if "meta.muted" in x or "'muted'" in x]

    no_bug = _muted_plan(_mute(bugId=None))
    f_nb, w_nb = M.validate(no_bug)
    code_nb, _out_nb = _cli(no_bug)
    record("c43 a meta.muted entry with NO bugId is a finding naming the entry "
           "and the field, and the command exits 1 on it - a mute nothing "
           "tracks is a failure hidden until somebody happens to look: %r"
           % (_muted_lines(f_nb),),
           code_nb == 1
           and len(_muted_lines(f_nb)) == 1
           and "meta.muted[0]" in _muted_lines(f_nb)[0]
           and "bugId" in _muted_lines(f_nb)[0])

    # WELL-SHAPED AND ABSENT: `BUG-7` matches the bug-id pattern and bugs[]
    # lacks it, so only the membership check can make this case pass - a check
    # of the id's shape alone would accept it.
    ghost = _muted_plan(_mute(bugId="BUG-7"))
    f_gh, _w_gh = M.validate(ghost)
    code_gh, _out_gh = _cli(ghost)
    record("c44 a meta.muted entry whose bugId names a bug bugs[] does not hold "
           "is a finding QUOTING that id, and the command exits 1 - a bugId "
           "that resolves to nothing tracks nothing either: %r"
           % (_muted_lines(f_gh),),
           code_gh == 1
           and len(_muted_lines(f_gh)) == 1
           and "'BUG-7'" in _muted_lines(f_gh)[0])

    expired = _muted_plan(_mute(until="2000-01-01"))
    f_ex, w_ex = M.validate(expired)
    code_ex, _out_ex = _cli(expired)
    exp_lines = [x for x in w_ex if "meta.muted[0]" in x and "expired" in x]
    record("c45 an EXPIRED until is a WARNING, never a finding: the plan stays "
           "valid (exit 0, no meta.muted finding) so the verb that lifts or "
           "extends the mute can still run, and the one warning names the "
           "test, the date and both commands: %r" % (exp_lines,),
           code_ex == 0
           and _muted_lines(f_ex) == []
           and len(exp_lines) == 1
           and "e2e/cart.spec.ts" in exp_lines[0]
           and "2000-01-01" in exp_lines[0]
           and "unmute --test" in exp_lines[0]
           and "mute --test" in exp_lines[0].replace("unmute --test", ""))

    ok = _muted_plan(_mute())
    f_ok, w_ok = M.validate(ok)
    code_ok, _out_ok = _cli(ok)
    record("c46 ALLOW: a well-formed, unexpired entry naming a bug the plan "
           "holds validates clean - exit 0, and no finding or warning mentions "
           "meta.muted at all, the case that goes red if the rule over-fires "
           "or the key is left out of the known vocabulary: %r"
           % (_muted_lines(f_ok) + _muted_lines(w_ok),),
           code_ok == 0
           and _muted_lines(f_ok) == [] and _muted_lines(w_ok) == [])

    closed = _muted_plan(_mute())
    closed["bugs"][0]["status"] = "wontfix"
    f_cl, w_cl = M.validate(closed)
    code_cl, out_cl = _cli(closed)
    cl_lines = [x for x in w_cl if "meta.muted[0]" in x and "closed" in x]
    record("c48 RED-FIRST: a mute naming a CLOSED bug is a WARNING, never a "
           "finding - exit 0 - and the one warning names the bug, its status "
           "and the unmute command, and the command prints it: %r"
           % ((code_cl, cl_lines),),
           code_cl == 0 and _muted_lines(f_cl) == []
           and len(cl_lines) == 1
           and "BUG-1 is closed (wontfix)" in cl_lines[0]
           and "unmute --test e2e/cart.spec.ts" in cl_lines[0]
           and "BUG-1 is closed (wontfix)" in (out_cl or ""))

    absent = _valid_manifest()
    f_ab, w_ab = M.validate(absent)
    record("c47 ALLOW: no meta.muted at all says nothing about it - absent "
           "means nothing is quarantined, which is not a defect: %r"
           % (_muted_lines(f_ab) + _muted_lines(w_ab),),
           _muted_lines(f_ab) == [] and _muted_lines(w_ab) == [])


def _cases_directory_entries(record):
    """A directory in a task's `files` is warned, and the exit code is untouched.

    The project is a throwaway directory holding a `.git` entry (so the walk from
    the manifest stops here and not at whatever repository the suite sits in)
    and a real `src/lib` directory; the SAME plan with a file entry is the
    baseline the exit code is compared with.
    """
    import shutil
    import tempfile
    root = tempfile.mkdtemp(prefix="validate-dirent-")
    try:
        os.makedirs(os.path.join(root, ".git"))
        os.makedirs(os.path.join(root, "src", "lib"))
        os.makedirs(os.path.join(root, "docs", "audit"))
        with open(os.path.join(root, "src", "a.ts"), "w", encoding="utf-8") as fh:
            fh.write("x\n")
        manifest = os.path.join(root, "docs", "audit", "audit-plan.json")

        def _plan_with(entry):
            plan = _valid_manifest()
            plan["phases"][0]["tasks"][0]["files"] = [entry]
            plan["fileIndex"] = {entry: ["P0.1"]}
            return plan

        def _run_plan(entry):
            with open(manifest, "w", encoding="utf-8") as fh:
                json.dump(_plan_with(entry), fh)
            return _run([manifest, "--verbose"])

        code_dir, out_dir = _run_plan("src/lib")
        code_file, out_file = _run_plan("src/a.ts")
        warned = [ln for ln in out_dir.splitlines()
                  if "P0.1" in ln and "src/lib" in ln]
        record("dd1 a plan whose task lists an existing project directory in "
               "files draws a warning naming the task and the entry, and the "
               "exit code is the one the same plan without the entry gets",
               len(warned) == 1 and warned[0].startswith("WARNING: ")
               and code_dir == code_file == 0
               and "scope should list paths" not in out_file
               and "directory" not in out_file,
               repr((code_dir, code_file, warned, out_file)))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _cases_default_skills(record, path):
    """`meta.defaultSkills` through the command: a list is accepted and silent, a
    non-list or a list with a non-string entry is a FINDING (exit 1), and the key
    is a known one - it draws no 'unknown key' warning, which is what the
    vocabulary has to say before a plan may carry it."""
    def _run_with(value):
        plan = _valid_manifest()
        plan["meta"]["defaultSkills"] = value
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        return _run([path, "--verbose"])

    code_ok, out_ok = _run_with(["writing-python", "no-silent-pass"])
    record("dsk1 a list of skill names is accepted (exit 0) and draws neither a "
           "finding nor an unknown-key warning: %r" % (out_ok,),
           code_ok == 0 and "defaultSkills" not in out_ok
           and "unknown" not in out_ok)
    code_str, out_str = _run_with("writing-python")
    record("dsk2 a bare string is refused (exit 1) by a FINDING naming the key: %r"
           % (out_str,),
           code_str == 1 and any(ln.startswith("FINDING: ")
                                 and "meta.defaultSkills" in ln
                                 for ln in out_str.splitlines()))
    code_num, out_num = _run_with(["ok", 7])
    record("dsk3 a list holding a non-string entry is refused (exit 1) too - the "
           "per-entry half of the rule, which dsk2 cannot reach: %r" % (out_num,),
           code_num == 1 and "meta.defaultSkills" in out_num)


def _cases_note_origin(record):
    """A task note's `origin` and `from` are described by the schema: strings
    validate silently, and a `from` that is not a string is named at its path."""
    import _manifest_rules                                        # noqa: E402
    schema, unreadable = _manifest_rules.load_validation_schema()

    def _lines_for(note):
        plan = _valid_manifest()
        plan["phases"][0]["tasks"][0]["notes"] = [note]
        found, warned = M.validate(plan, schema=schema)
        return _schema_lines(found + warned)

    carried = {"at": "2026-12-01T10:00:00Z", "text": "use the retry path",
               "origin": "operator", "from": "P0.1"}
    record("nf1 ALLOW: a carried operator note - `origin` and `from` both "
           "strings - draws no schema line: %r" % (_lines_for(carried),),
           unreadable == [] and _lines_for(carried) == [])
    bad = _lines_for(dict(carried, **{"from": 7}))
    record("nf2 a `from` that is a number is named at the note's path, once, so "
           "nf1 is quiet because the key is described and not because the note "
           "is unchecked: %r" % (bad,),
           len(bad) == 1 and "notes[0].from" in bad[0], bad)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_validate_manifest.py --selftest\n")
    raise SystemExit(2)
