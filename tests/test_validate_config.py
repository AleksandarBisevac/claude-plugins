#!/usr/bin/env python3
"""
The cases for `validate-config.py` - the command, which is all that file is now.

Hyphenated, so the file name substitutes underscores and the module comes through
`_loader.load_script`; see `test_migrate_manifest.py` for that rule. `M` is the
module under test.

WHY THIS SUITE IS SHORT. It was 84 cases, when the rules lived in the same file.
They do not: `_panel_settings` (L2), `_panel_state` (L5) and `audit-doctor` (L7)
all needed them and all three reached this entry point with
`_loader.load_script("validate-config.py")` — three of the seventeen entries in
`_deps.KNOWN_LAYER_DEBT`, one of them from layer 2, the deepest inversion the
table had. The rules moved to `_config_rules.py`, their cases moved to
`test__config_rules.py`, and what is left here is the command's own contract: the
three-way exit code, and that it is a front end rather than a second validator.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import PLUGIN_ROOT, safe_stdio       # noqa: E402
import _loader                                     # noqa: E402
import _config_rules                               # noqa: E402
import _journal_io                                 # noqa: E402

M = _loader.load_script("validate-config.py", modname="validate_config")


# --- cases --------------------------------------------------------------------
def _cases(check):
    # exit-code contract
    check("main usage error -> 2", M.main([]) == 2)
    check("main missing file -> 2", M.main(["/no/such/file.json"]) == 2)

    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        check("cc0 an empty config is valid and exits 0", M.main([path]) == 0)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"planGate": "sideways"}, fh)
        check("cc1 a findings config exits 1 - the half a `validate_config()` "
              "call alone would not catch, since a main() that printed the "
              "findings and returned 0 would still look right",
              M.main([path]) == 1)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"executor": {"waveWidth": 0}}, fh)
        check("cc1w a config whose executor.waveWidth is 0 exits 1: a width of "
              "nothing is a finding, never a drive that runs no task",
              M.main([path]) == 1)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"review": {"maxRounds": 0}}, fh)
        check("cc1r a config whose review.maxRounds is 0 exits 1: a cap of no "
              "review round is a finding, never a sign-off that reviews nothing",
              M.main([path]) == 1)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"executor": {"waveWidth": "auto"}}, fh)
        check("cc1a a config whose executor.waveWidth is 'auto' exits 0",
              M.main([path]) == 0)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check("cc2 an unparseable file exits 2, not 1: it is a usage failure, "
              "not an invalid config", M.main([path]) == 2)
    finally:
        if os.path.exists(path):
            os.unlink(path)

    # --- the extraction contract ------------------------------------------------
    check("cc3 the command validates through `_config_rules` and not through a "
          "second copy - `M.validate_config` IS that module's own function "
          "object, so a re-implementation here fails by identity rather than by "
          "drifting: %r" % (getattr(M.validate_config, "__module__", None),),
          M.validate_config is _config_rules.validate_config)
    # The other direction: a facade that re-exported the key sets and enums would
    # put the rules' whole surface back on the command, which is what the layer
    # split was undoing. Reads vacuous next to cc3, and is the only case that
    # fails if the aliases creep back.
    _leaked = sorted(n for n in ("KNOWN_ROOT", "KNOWN_POLICY", "POLICY_KINDS",
                                 "KNOWN_POLICY_KIND", "PLAN_GATE_MODES",
                                 "AUTHOR_MODES", "IN_PROGRESS_POLICY",
                                 "STRICT_MANIFEST_STATE")
                     if hasattr(M, n))
    check("cc4 ...and it re-exports NONE of the rules' key sets or enums - the "
          "command's surface is `main` plus the one function it calls: %r"
          % (_leaked,),
          _leaked == [])

    # --- dated pricing rows: the new shape `rates_for(model, table, at)` reads
    # beside the flat legacy row (COMPATIBILITY.md) --------------------------
    _dated_rates = {"in": 2.0, "out": 10.0, "cacheW5m": 2.5, "cacheW1h": 4.0,
                    "cacheR": 0.1}
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"usage": {"pricing": {"claude-dated-9": [
                {"effectiveFrom": "2026-01-01", "rates": _dated_rates},
                {"effectiveFrom": "2026-06-01", "rates": _dated_rates},
            ]}}}, fh)
        check("cc5 a usage.pricing row given as a LIST of "
              "{effectiveFrom, rates} entries validates and exits 0",
              M.main([path]) == 0)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"usage": {"pricing": {"claude-dated-9": [
                {"effectiveFrom": "not-a-date", "rates": _dated_rates},
            ]}}}, fh)
        check("cc6 ...and a malformed effectiveFrom is refused BY NAME, not by "
              "a generic shape finding",
              M.main([path]) == 1)
        f, _ = _config_rules.validate_config(
            {"usage": {"pricing": {"claude-dated-9": [
                {"effectiveFrom": "not-a-date", "rates": _dated_rates}]}}})
        check("cc6b ...and the finding names the field: %r" % (f,),
              any("effectiveFrom" in x for x in f))
    finally:
        if os.path.exists(path):
            os.unlink(path)


def _project(config):
    """A scratch project holding `.claude/audit.config.json` = `config`; returns
    `(root, config_path)`. The caller removes `root` in `finally`."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, ".claude"))
    path = os.path.join(root, ".claude", "audit.config.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(config, fh)
    return root, path


def _run_set(path, arg, mark=None):
    """`(exit code, stdout, stderr)` of `validate-config.py PATH --set ARG` with
    the writer-session mark set to `mark` (None: absent), the environment put back."""
    name = _journal_io.WRITER_SESSION_ENV
    before = os.environ.get(name)
    if mark is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = mark
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = M.main([path, "--set", arg])
    finally:
        if before is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = before
    return code, out.getvalue(), err.getvalue()


def _bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _journal_text(root):
    """Every journal row under the scratch project, as one string."""
    found = []
    for base, _dirs, names in os.walk(root):
        for n in sorted(names):
            if n.endswith(".jsonl"):
                with open(os.path.join(base, n), encoding="utf-8") as fh:
                    found.append(fh.read())
    return "\n".join(found)


def _set_cases(check):
    # a budget the validator accepts is written, and the journal row names it
    root, path = _project({"planGate": "warn"})
    try:
        code, out, err = _run_set(path, "executor.writerBudgetUsd=2.5")
        with open(path, encoding="utf-8") as fh:
            back = json.load(fh)
        check("sv1 --set writes 2.5 and the bytes reread equal it, the other "
              "key kept: %r / %r" % (code, back),
              code == 0 and back == {"planGate": "warn",
                                     "executor": {"writerBudgetUsd": 2.5}})
        rows = _journal_text(root)
        check("sv1j ...and the journal holds a config.write row naming the key "
              "and its door, not the panel: %r" % (out + err,),
              "config.write" in rows and "executor.writerBudgetUsd" in rows
              and "validate-config" in rows and '"via": "panel"' not in rows
              and "(journaled)" in out)
        before = _bytes(path)
        code, out, _ = _run_set(path, "executor.writerBudgetUsd=2.5")
        check("sv1u ...the same value again writes nothing and says so: %r" % (out,),
              code == 0 and "nothing written" in out and _bytes(path) == before)
        code, _, _ = _run_set(path, 'executor.writerEffort="medium"')
        with open(path, encoding="utf-8") as fh:
            back = json.load(fh)
        check("sv1e a valid executor.writerEffort is written beside the budget: %r"
              % (back,), code == 0 and back["executor"] == {
                  "writerBudgetUsd": 2.5, "writerEffort": "medium"})
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # refusals: every one leaves the file byte-identical, and says why
    root, path = _project({"planGate": "warn"})
    try:
        before = _bytes(path)
        for label, arg, mark, want in (
                ("sv2 a key off the list", "policy.enabled=false", None,
                 "not settable"),
                ("sv2b a top-level key off the list", "planGate=\"off\"", None,
                 "not settable"),
                ("sv3 a budget of 0", "executor.writerBudgetUsd=0", None,
                 "writerBudgetUsd"),
                ("sv3b a budget of -1", "executor.writerBudgetUsd=-1", None,
                 "writerBudgetUsd"),
                ("sv3c a budget that is a string", 'executor.writerBudgetUsd="2"',
                 None, "writerBudgetUsd"),
                ("sv3d an effort off the vocabulary",
                 'executor.writerEffort="frantic"', None, "writerEffort"),
                ("sv3e a value that is not JSON", "executor.writerEffort=high",
                 None, "not JSON"),
                ("sv3f no equals sign", "executor.writerBudgetUsd", None,
                 "KEY=VALUE"),
                ("sv4 a writer session", "executor.writerBudgetUsd=2.5", "writer",
                 "writer session"),
                ("sv4r a reviewer session", "executor.writerBudgetUsd=2.5",
                 "reviewer", "reviewer session"),
                ("sv4u an unrecognised mark", "executor.writerBudgetUsd=2.5",
                 "whatever", "whatever session")):
            code, out, err = _run_set(path, arg, mark)
            check("%s is refused (exit 1), naming why, the file byte-identical: "
                  "%r" % (label, (code, out + err)),
                  code == 1 and want in out + err and _bytes(path) == before
                  and not _journal_text(root))
        # the other direction: a blank mark is no mark, so the same call writes
        code, _, _ = _run_set(path, "executor.writerBudgetUsd=2.5", "  ")
        check("sv4b a blank session mark is no mark: the call is written",
              code == 0)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # a project with no config yet: --set creates it holding only the key
    root = tempfile.mkdtemp()
    try:
        path = os.path.join(root, ".claude", "audit.config.json")
        code, out, err = _run_set(path, "executor.writerBudgetUsd=2.5")
        with open(path, encoding="utf-8") as fh:
            back = json.load(fh)
        check("sv4c --set on a project with no config creates it holding only the "
              "key, so the budget refusal's command works there: %r / %r"
              % ((code, out, err), back),
              code == 0 and back == {"executor": {"writerBudgetUsd": 2.5}})
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # a file that is not the project's config is not written to
    fd, stray = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        before = _bytes(stray)
        code, _, err = _run_set(stray, "executor.writerBudgetUsd=2.5")
        check("sv5 a path that is not <project>/.claude/audit.config.json is "
              "refused: %r" % (err,),
              code == 1 and "audit.config.json" in err and _bytes(stray) == before)
    finally:
        os.unlink(stray)

    # the same file under a second spelling of its directory is the project's
    # config; a different file under a symlinked directory is not
    root, real = _project({"planGate": "warn"})
    other, stray_cfg = _project({"planGate": "off"})
    try:
        link = os.path.join(root, "alias")
        stray_link = os.path.join(root, "alias2")
        try:
            os.symlink(os.path.join(root, ".claude"), link, target_is_directory=True)
            os.symlink(os.path.join(other, ".claude"), stray_link,
                       target_is_directory=True)
        except (OSError, NotImplementedError, AttributeError):
            link = None     # a platform that grants no symlink: the cases below are off
        if link is None:
            print("sv8 skipped: this platform grants no symlink")
        else:
            code, _, err = _run_set(os.path.join(link, "audit.config.json"),
                                    "executor.writerBudgetUsd=2.5")
            with open(real, encoding="utf-8") as fh:
                back = json.load(fh)
            check("sv8 the project's config reached through a symlinked .claude "
                  "is written, not refused as another file: %r" % ((code, err, back),),
                  code == 0 and back.get("executor") == {"writerBudgetUsd": 2.5})
            before = _bytes(stray_cfg)
            code, _, err = _run_set(os.path.join(stray_link, "audit.config.json"),
                                    "executor.writerBudgetUsd=2.5")
            check("sv8d a different file behind a symlink is refused, naming both "
                  "paths, and left byte-identical: %r" % (err,),
                  code == 1 and "is not that file" in err
                  and os.path.join(stray_link, "audit.config.json") in err
                  and os.path.join(root, ".claude", "audit.config.json") in err
                  and _bytes(stray_cfg) == before)
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(other, ignore_errors=True)

    # the pure half, no project needed
    key, value, problem = M.set_request("executor.writerEffort=\"high\"", {})
    check("sv6 set_request parses the value as JSON: %r"
          % ((key, value, problem),),
          (key, value, problem) == ("executor.writerEffort", "high", None))
    check("sv6m the mark is judged before the key: an off-list key inside a "
          "writer session is refused for the SESSION",
          "writer session" in (M.set_request(
              "x=1", {_journal_io.WRITER_SESSION_ENV: "writer"})[2] or ""))
    mixed = "proj" + "/" + ".claude" + "/" + "x" + os.sep + ".." + os.sep + "audit.config.json"
    check("sv9 a path is shown in the host's spelling (normpath), and an absent "
          "one stays absent: %r" % (M._shown(mixed),),
          M._shown(mixed) == os.path.join("proj", ".claude", "audit.config.json")
          and M._shown(None) is None)
    # sv9 pins `_shown` alone, and on a POSIX host normpath leaves a path as it
    # was, so a call site printing the raw path would pass it. A marker in its
    # place shows which lines `_set` routes through it: the refusal's expected
    # config and the OK line's written path.
    real_shown = M._shown
    M._shown = lambda p: "<<shown:%s>>" % (p,)
    root, path = _project({"planGate": "warn"})
    fd, stray = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({}, fh)
        code, out, err = _run_set(stray, "executor.writerBudgetUsd=2.5")
        check("sv9r the refusal names the expected config through _shown, not "
              "raw: %r" % (err,),
              code == 1 and "<<shown:" in err and "audit.config.json>>" in err)
        code, out, err = _run_set(path, "executor.writerBudgetUsd=2.5")
        written = [x for x in out.splitlines() if x.startswith("OK: ")]
        check("sv9w the OK line names the written path through _shown, not "
              "raw: %r" % (out + err,),
              code == 0 and len(written) == 1
              and "written to <<shown:" in written[0]
              and "audit.config.json>>" in written[0])
    finally:
        M._shown = real_shown
        os.unlink(stray)
        shutil.rmtree(root, ignore_errors=True)
    check("sv9x the real _shown is back after the marker case",
          M._shown is real_shown)
    check("sv7 plain validation still takes one argument and refuses two that "
          "are not --set", M.main(["a", "b"]) == 2)


def _schema_known_cases(check):
    # Every key the published schema lists for a block is a key the validator
    # knows: the sets are compared with what the schema says, not with a list
    # typed here, so a key added to one and not the other turns this red.
    schema_path = os.path.join(PLUGIN_ROOT, "schema",
                               "audit-config.schema.json")
    with open(schema_path, encoding="utf-8") as fh:
        props = json.load(fh)["properties"]
    blocks = {"executor": _config_rules.KNOWN_EXECUTOR,
              "review": _config_rules.KNOWN_REVIEW,
              "ci": _config_rules.KNOWN_CI,
              "usage": _config_rules.KNOWN_USAGE,
              "tddReminder": _config_rules.KNOWN_TDD,
              "journal": _config_rules.KNOWN_JOURNAL,
              "evidence": _config_rules.KNOWN_EVIDENCE,
              "priority": _config_rules.KNOWN_PRIORITY,
              "guardEdits": _config_rules.KNOWN_GUARD,
              "secretPatterns": _config_rules.KNOWN_SECRET,
              "bashWriteCheck": _config_rules.KNOWN_BASHW}
    for block, known in sorted(blocks.items()):
        missing = sorted(set(props[block]["properties"]) - known)
        check("sk1 every %s key the schema lists is known to the validator "
              "(unknown to it: %r)" % (block, missing), missing == [])
    check("sk2 the root keys the schema lists are all known",
          sorted(set(props) - _config_rules.KNOWN_ROOT) == [])

    executor_keys = sorted(props["executor"]["properties"])
    check("sk3 the schema's executor keys include taskGateAlways, so the "
          "per-key loop below covers it", "taskGateAlways" in executor_keys)
    for key in executor_keys:
        # A value of the right shape for each key; the case is about the
        # unknown-key warning, so a wrong-typed value would add its own finding.
        value = {"runsGate": "own-tests", "maxHours": 3, "waveWidth": 1,
                 "worktreeSetup": "true", "worktreeRoot": "/tmp",
                 "writerModel": "opus", "writerBudgetUsd": 2.5,
                 "writerEffort": "high", "phaseGateOnly": True,
                 "driveWithoutModel": True, "sessionMcp": [],
                 "taskGateAlways": ["tests/test_x.py"],
                 "commitSeconds": 600, "taskGateBlockShare": 0.5}.get(key)
        _findings, warnings = _config_rules.validate_config(
            {"executor": {key: value}})
        unknown = [w for w in warnings if "unknown executor key" in w]
        check("sk4 executor.%s validates without an unknown-key warning: %r"
              % (key, unknown), unknown == [])
    check("cs1 executor.commitSeconds is a schema key and a known executor key",
          "commitSeconds" in executor_keys
          and "commitSeconds" in _config_rules.KNOWN_EXECUTOR)
    for bad in (0, -1, "600", True, None):
        findings, _w = _config_rules.validate_config(
            {"executor": {"commitSeconds": bad}})
        hits = [f for f in findings if "executor.commitSeconds" in f]
        check("cs2 executor.commitSeconds %r is a finding: %r" % (bad, hits),
              len(hits) == 1)
    for good in (2, 0.5, 86400):
        findings, warnings = _config_rules.validate_config(
            {"executor": {"commitSeconds": good}})
        check("cs3 executor.commitSeconds %r is accepted with no finding and no "
              "warning: %r" % (good, findings + warnings),
              findings == [] and warnings == []
              and _config_rules.commit_seconds_setting(
                  {"executor": {"commitSeconds": good}}) == good)
    check("cs4 an absent executor.commitSeconds reads as None - the built-in "
          "bound, never a second literal",
          _config_rules.commit_seconds_setting({}) is None)
    check("bs1 executor.taskGateBlockShare is a schema key and a known executor "
          "key", "taskGateBlockShare" in executor_keys
          and "taskGateBlockShare" in _config_rules.KNOWN_EXECUTOR)
    for bad in (0, -0.5, 1.5, "0.5", True, None):
        findings, _w = _config_rules.validate_config(
            {"executor": {"taskGateBlockShare": bad}})
        hits = [f for f in findings if "executor.taskGateBlockShare" in f]
        check("bs2 executor.taskGateBlockShare %r is one finding, and the "
              "setting refuses it rather than reading the default: %r"
              % (bad, hits), len(hits) == 1
              and _config_rules.task_gate_block_share_setting(
                  {"executor": {"taskGateBlockShare": bad}})[0] is None)
    for good in (0.1, 0.5, 1):
        findings, warnings = _config_rules.validate_config(
            {"executor": {"taskGateBlockShare": good}})
        check("bs3 executor.taskGateBlockShare %r is accepted with no finding "
              "and no warning: %r" % (good, findings + warnings),
              findings == [] and warnings == []
              and _config_rules.task_gate_block_share_setting(
                  {"executor": {"taskGateBlockShare": good}}) == (good, None))
    check("bs4 an absent executor.taskGateBlockShare reads as the one default "
          "constant",
          _config_rules.task_gate_block_share_setting({}) == (
              _config_rules.TASK_GATE_BLOCK_SHARE_DEFAULT, None))
    # the twin: the warning still fires for a key the schema does not list
    _findings, warnings = _config_rules.validate_config(
        {"executor": {"taskGateAlwayz": []}})
    check("sk5 a misspelt executor key still draws the unknown-key warning: %r"
          % (warnings,),
          any("unknown executor key 'taskGateAlwayz'" in w for w in warnings))


def _selftest():
    return _harness.run(lambda check: (_cases(check), _set_cases(check),
                                       _schema_known_cases(check)))


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_validate_config.py --selftest\n")
    raise SystemExit(2)
