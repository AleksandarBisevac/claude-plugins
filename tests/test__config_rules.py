#!/usr/bin/env python3
"""
The cases for `_config_rules.py` - every rule .claude/audit.config.json is held to.

THIS SUITE USED TO BE `test_validate_config.py` AND IT FOLLOWED ITS SUBJECT.
The rules were `validate-config.py`'s body until three modules that are not
commands needed them: `_panel_settings` (L2) reads the enum tuples so the panel's
Settings form offers exactly what the validator accepts, and `_panel_state` (L5)
and `audit-doctor` (L7) each want `validate_config`. All three reached it through
`_loader.load_script("validate-config.py")`, which `_deps.layer_violations()`
counts, so three of the seventeen `KNOWN_LAYER_DEBT` entries were that one file
being used as a library — the `_panel_settings` one from layer 2, the deepest
inversion in the table. The rules moved to `_config_rules.py` at layer 2 (and
`_panel_settings` moved up to layer 3 to make the edge downward), and the cases
about the rules moved with them. What stayed in `test_validate_config.py` is what
is genuinely about the COMMAND: the exit codes.

`M` is a plain `import` now rather than a `_loader.load_script`, which is the
whole point of the move made visible in one line. Nothing else about these cases
changed: same labels, same order.

`_policy` is imported under its own name, the way `_config_rules.py` imports it,
because the last case in the policy group asserts IDENTITY - that this validator's
key sets ARE `_policy`'s objects and not a fourth copy of the same shape. That case
only means anything if both sides name the same module object, which they do:
`load_script` does not touch `sys.modules`, so `M`'s own `import _policy` resolves
to the very object imported here.

ONE PATH WAS RE-POINTED. The "shipped template passes its own validator" case reads
`../templates/audit.config.example.json` relative to the file it was written in.
From `tests/` the same `..` lands on the plugin directory too - by coincidence, not
by construction - so it is spelled off `_harness.SCRIPTS_DIR`'s parent instead. That
file is a shipped JSON TEMPLATE, not another module's source.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import shlex
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402  (load_hooks_config, load_script)
import _config_rules as M                          # noqa: E402


# --- cases --------------------------------------------------------------------
def _cases(check):
    _review_budget_cases(check)
    _task_review_model_cases(check)
    _task_review_risk_cases(check)
    _task_gate_paths_cases(check)
    _gate_resources_cases(check)
    f, w = M.validate_config({})
    check("empty config is valid", not f and not w)

    full = {
        "manifestPath": "docs/audit/audit-plan.json", "gitRoot": ".",
        "exemptGlobs": ["**/*.md"], "enforce": False, "trivialLineThreshold": 80,
        "stateDir": ".claude/state", "logsDir": ".claude/logs",
        "bypassKeyword": "#no-plan",
        "secretPatterns": {"extra": [r"\.secretrc$"]},
        "guardEdits": {"tokenVars": ["accessToken"],
                       "customRules": [{"pathPrefix": "src/", "bannedPattern": r"x\(", "message": "no"}]},
        "bashWriteCheck": {"enabled": True},
        "tddReminder": {"enabled": True, "sourceGlobs": ["**/*.ts"],
                        "testGlobs": ["**/*.test.*"], "throttleMinutes": 10,
                        "inProgressPolicy": "skip-all"},
        "usage": {"enabled": True, "ledgerDir": ".claude/usage",
                  "authorMode": "hash", "showCost": True,
                  "backfillOnFirstRun": False, "maxScanBytes": 1024,
                  "currency": "USD", "pricingAsOf": "2026-08-06",
                  "pricing": {"_default": {"in": 5.0, "out": 25.0, "cacheW5m": 6.25,
                                           "cacheW1h": 10.0, "cacheR": 0.5}}},
    }
    f, w = M.validate_config(full)
    check("fully-populated valid config passes", not f and not w)

    f, w = M.validate_config({"enforce": True})
    check("enforce:true is valid", not f and not w)
    f, w = M.validate_config({"enforce": False})
    check("enforce:false is valid", not f and not w)
    f, w = M.validate_config({"enforce": "true"})
    check("enforce as a string is a finding, not a silent truthy",
          any("enforce" in x for x in f))
    f, w = M.validate_config({"enforce": 1})
    check("enforce as a number is a finding", any("enforce" in x for x in f))
    f, w = M.validate_config({"enforce": False})
    check("enforce is a known root key (no unknown-key warning)", not w)

    # --- planGate (v0.34 B1) ---------------------------------------------------
    # The hook fails OPEN on a typo (never to deny), which is exactly why the
    # validator must fail LOUD on one: a value the gate silently reads as unset
    # would otherwise sit in the file looking like a decision.
    for _tier in ("observe", "warn", "ask", "deny"):
        f, w = M.validate_config({"planGate": _tier})
        check("planGate %r is a legal, known value (no finding, no warning)"
              % _tier, not f and not w)
    f, w = M.validate_config({"planGate": "denny"})
    check("a typo'd planGate is a FINDING - the hook would silently read it "
          "as unset", any("planGate" in x for x in f))
    f, w = M.validate_config({"planGate": True})
    check("a non-string planGate is a finding", any("planGate" in x for x in f))
    f, w = M.validate_config({"planGate": "deny", "enforce": True})
    check("planGate + enforce together is a WARNING naming the winner - the "
          "file still works, planGate wins",
          not f and any("planGate" in x and "enforce" in x for x in w))
    f, w = M.validate_config({"planGate": "observe", "enforce": False})
    check("...and it fires whichever way they point (enforce:false is still "
          "a second, losing statement about the same gate)",
          not f and any("planGate" in x and "enforce" in x for x in w))
    _hcfg = _loader.load_hooks_config(modname="audit__config_vc_selftest")
    check("PLAN_GATE_MODES IS the hooks' own tier tuple - the panel's select "
          "reads this validator, so a tier the gate honours can never be "
          "missing from the form",
          tuple(M.PLAN_GATE_MODES) == tuple(_hcfg.PLAN_GATE_TIERS))

    # The `//comment` convention is what this plugin's own template ships; warning
    # about it made the template fail its own validator nine times over.
    f, w = M.validate_config({"//": "a note", "//gitRoot": "why", "gitRoot": "."})
    check("`//` comment keys are not warned about", not f and not w)

    # Every policy the hook implements must validate. `warn-always` was documented
    # in four places, implemented in remind-tdd.py, covered by its selftests — and
    # rejected here, so following the documentation produced an invalid config.
    for _pol in ("skip-gate-only", "skip-all", "warn-always"):
        f, w = M.validate_config({"tddReminder": {"inProgressPolicy": _pol}})
        check("inProgressPolicy %r validates (the hook implements it)" % _pol,
              not f and not w)
    f, w = M.validate_config({"tddReminder": {"inProgressPolicy": "nonsense"}})
    check("an unimplemented inProgressPolicy is still a finding",
          any("inProgressPolicy" in x for x in f))
    _tmpl = os.path.join(os.path.dirname(_harness.SCRIPTS_DIR),
                         "templates", "audit.config.example.json")
    with open(_tmpl, encoding="utf-8") as _fh:
        f, w = M.validate_config(json.load(_fh))
    check("the shipped template passes its own validator cleanly",
          not f and not w)

    # ui: the theme key accepts absent, a preset name, or a path
    check("ui: absent is fine", M.validate_config({})[0] == [])
    check("ui: a preset name validates",
          M.validate_config({"ui": {"theme": "slate-teal"}})[0] == [])
    check("ui: a path validates",
          M.validate_config({"ui": {"theme": ".claude/themes/midnight.json"}})[0] == [])
    check("ui: explicit null is an answer",
          M.validate_config({"ui": {"theme": None}})[0] == [])
    check("ui: a non-string theme is a finding",
          M.validate_config({"ui": {"theme": 3}})[0] != [])
    check("ui: a blank theme is a finding",
          M.validate_config({"ui": {"theme": "  "}})[0] != [])
    check("ui: a non-object ui is a finding",
          M.validate_config({"ui": "dark"})[0] != [])
    check("ui: an unknown ui key warns rather than refusing",
          M.validate_config({"ui": {"themee": "x"}})[0] == []
          and M.validate_config({"ui": {"themee": "x"}})[1] != [])
    f, w = M.validate_config({"usage": {"authorMode": "nope"}})
    check("usage.authorMode enum enforced", any("authorMode" in x for x in f))
    # a privacy switch must not be read from a spelling: "false" is a string and
    # would otherwise be accepted, then read as the default (on)
    for bad in ("false", 0, None, []):
        f, w = M.validate_config({"usage": {"shareInJournal": bad}})
        check("usage.shareInJournal %r is refused as non-boolean" % (bad,),
              any("usage.shareInJournal must be a boolean" in x for x in f))
    for good in (True, False):
        f, w = M.validate_config({"usage": {"shareInJournal": good}})
        check("usage.shareInJournal %r is accepted and not an unknown key" % (good,),
              f == [] and not any("shareInJournal" in x for x in w))
    f, w = M.validate_config({"usage": {"maxScanBytes": -1}})
    check("negative usage.maxScanBytes -> finding",
          any("maxScanBytes" in x for x in f))
    f, w = M.validate_config({"usage": {"enabled": "yes"}})
    check("non-bool usage.enabled -> finding",
          any("usage.enabled" in x for x in f))
    f, w = M.validate_config({"usage": {"pricing": {"m": {"in": -1}}}})
    check("negative rate -> finding", any("pricing" in x for x in f))
    f, w = M.validate_config({"usage": {"pricing": {"m": "cheap"}}})
    check("non-object rate row -> finding", any("pricing" in x for x in f))
    f, w = M.validate_config({"usage": {"pricing": {"m": {"inn": 1}}}})
    check("unknown rate key -> warning only",
          not f and any("pricing" in x for x in w))
    f, w = M.validate_config({"usage": {"bogusKey": 1}})
    check("unknown usage key -> warning only", not f and len(w) == 1)

    # --- usage.bands ---------------------------------------------------------
    # The key is in DEFAULTS and the README tells you to set it; it was not in
    # KNOWN_USAGE, so doing what the documentation says produced a warning from the
    # plugin's own validator. This is the test for "the documented key is a real key".
    f, w = M.validate_config({"usage": {"bands": {"highUSD": 4, "outlierUSD": 12}}})
    check("the documented usage.bands pair validates clean - no unknown-key warning",
          not f and not w)
    # null is the shipped default and MEANS something: calibrate from the project.
    f, w = M.validate_config({"usage": {"bands": {"highUSD": None,
                                                  "outlierUSD": None}}})
    check("null thresholds are the default, not a missing value", not f and not w)
    f, w = M.validate_config({"usage": {"bands": {}}})
    check("an empty bands object is valid", not f and not w)
    f, w = M.validate_config({"usage": {"bands": {"highUSD": -1}}})
    check("a negative threshold -> finding",
          any("usage.bands.highUSD" in x for x in f))
    f, w = M.validate_config({"usage": {"bands": {"outlierUSD": "12"}}})
    check("a string threshold -> finding",
          any("usage.bands.outlierUSD" in x for x in f))
    f, w = M.validate_config({"usage": {"bands": {"highUSD": True,
                                                  "outlierUSD": 2}}})
    check("a bool threshold is rejected (not a number)",
          any("usage.bands.highUSD" in x for x in f))
    f, w = M.validate_config({"usage": {"bands": []}})
    check("non-object bands -> finding",
          any("usage.bands must be" in x for x in f))
    f, w = M.validate_config({"usage": {"bands": {"highUsd": 4}}})
    check("a misspelled band key -> warning only (the real one is highUSD)",
          not f and any("usage.bands" in x for x in w))
    # Inverted is a WARNING: cost_bands falls back to the relative basis, so the file
    # is not misread — and a finding would make the panel refuse to save a config
    # that works.
    f, w = M.validate_config({"usage": {"bands": {"highUSD": 20, "outlierUSD": 5}}})
    check("an inverted pair warns rather than failing - the runtime falls back "
          "instead of misclassifying", not f and any("fall back" in x for x in w))
    f, w = M.validate_config({"usage": {"bands": {"highUSD": 5, "outlierUSD": 5}}})
    check("high == outlier is legal (the runtime's own predicate is high <= outlier)",
          not f and not w)

    # --- journal --------------------------------------------------------------
    f, w = M.validate_config({"journal": {"enabled": True,
                                          "dir": "docs/audit/journal"}})
    check("the documented journal pair validates clean", not f and not w)
    f, w = M.validate_config({"journal": {"enabled": False}})
    check("turning the journal off is a legal config", not f and not w)
    f, w = M.validate_config({"journal": {"dir": None}})
    check("a null dir is the default, not a missing value - it means beside the "
          "manifest", not f and not w)
    f, w = M.validate_config({"journal": {"enabled": "true"}})
    check("a string `enabled` is a finding, not a silent truthy",
          any("journal.enabled" in x for x in f))
    f, w = M.validate_config({"journal": {"dir": ""}})
    check("an EMPTY dir is a finding - it would put the journal, and the guard "
          "that protects it, at the repository root",
          any("journal.dir" in x for x in f))
    f, w = M.validate_config({"journal": {"dir": 3}})
    check("a non-string dir is a finding", any("journal.dir" in x for x in f))
    f, w = M.validate_config({"journal": []})
    check("non-object journal -> finding", any("journal must be" in x for x in f))

    # --- evidence -------------------------------------------------------------
    # The same shape one record over, and the same trap: `dir` is joined onto the
    # project path, so an empty string puts the file at the repository ROOT - and
    # this record is COMMITTED, so that mistake ships rather than sitting in
    # somebody's scratch directory.
    f, w = M.validate_config({"evidence": {"dir": "docs/audit/evidence"}})
    check("the documented evidence dir validates clean", not f and not w)
    f, w = M.validate_config({"evidence": {"dir": None}})
    check("a null evidence dir is the DEFAULT and not a missing value - it means "
          "beside the manifest, so a repo that moves its plan takes the record of "
          "its runs along", not f and not w)
    f, w = M.validate_config({"evidence": {"dir": ""}})
    check("an EMPTY evidence dir is a finding - it would put a COMMITTED record "
          "at the repository root, which is the version of this mistake that "
          "ships: %r" % (f,), any("evidence.dir" in x for x in f))
    f, w = M.validate_config({"evidence": {"dir": 3}})
    check("a non-string evidence dir is a finding, paired with the empty one "
          "above so neither branch can be the only reason this passes",
          any("evidence.dir" in x for x in f))
    f, w = M.validate_config({"evidence": []})
    check("non-object evidence -> finding", any("evidence must be" in x for x in f))
    f, w = M.validate_config({"evidence": {"enabled": True}})
    check("`enabled` is NOT a key here and a warning says so - recording is "
          "opt-in at the call site, and a second off switch would be two keys "
          "expressing one thing: %r" % (w,),
          not f and any("evidence" in x for x in w))
    f, w = M.validate_config({"journal": {"enabledd": True}})
    check("a misspelled journal key -> warning only",
          not f and any("journal" in x for x in w))

    # --- executor.runsGate ------------------------------------------------------
    # `portability`'s shape: a FINDING, not a warning, because only a finding
    # refuses the panel's save - and a value outside the vocabulary is exactly
    # the typo hooks/_config.executor_gate_policy refuses to fold into the
    # default rather than store and read back as neither word.
    for _runs in M.RUNS_GATE_MODES:
        f, w = M.validate_config({"executor": {"runsGate": _runs}})
        check("%r validates clean" % (_runs,), not f and not w)
    f, w = M.validate_config({"executor": {"runsGate": "sometimes"}})
    check("a value outside the vocabulary is a FINDING, not a silent read of "
          "the default: %r" % (f,),
          any("executor.runsGate" in x for x in f))
    f, w = M.validate_config({"executor": []})
    check("non-object executor -> finding", any("executor must be" in x for x in f))
    f, w = M.validate_config({"executor": {"runGate": "full"}})
    check("a misspelled executor key -> warning only, and no finding hides "
          "behind it: %r" % ((f, w),),
          not f and any("executor" in x for x in w))

    # --- review.perTask ---------------------------------------------------------
    # Where a task's three review answers are given. `executor.runsGate`'s shape
    # for the same reason: a FINDING refuses the panel's save, and a typo stored
    # anyway would be read back as neither word.
    for _per in M.REVIEW_PER_TASK_MODES:
        f, w = M.validate_config({"review": {"perTask": _per}})
        check("rv1 %r validates clean" % (_per,), not f and not w)
    f, w = M.validate_config({"review": {"perTask": "sometimes"}})
    check("rv2 a review.perTask outside the vocabulary is a FINDING: %r" % (f,),
          any("review.perTask" in x for x in f))
    f, w = M.validate_config({"review": "phase"})
    check("rv3 a non-object review -> finding",
          any("review must be" in x for x in f))
    f, w = M.validate_config({"review": {"perTsk": "phase"}})
    check("rv4 a misspelled review key -> warning only: %r" % ((f, w),),
          not f and any("review" in x for x in w))
    check("rv5 the modes mirror hooks/_config.py's, and the default the hooks "
          "ship is `phase`: %r" % ((M.REVIEW_PER_TASK_MODES,
                                    _hcfg.REVIEW_PER_TASK_MODES,
                                    _hcfg.DEFAULTS.get("review")),),
          tuple(M.REVIEW_PER_TASK_MODES) == tuple(_hcfg.REVIEW_PER_TASK_MODES)
          and (_hcfg.DEFAULTS.get("review") or {}).get("perTask") == "phase")
    _defs = {"review": {"perTask": "phase"}}
    check("rv6 the reading: the key when set, the shipped default when absent, "
          "and a value outside the vocabulary refused with a problem rather "
          "than read as the default",
          M.review_per_task_mode({"review": {"perTask": "always"}}, _defs)
          == ("always", None)
          and M.review_per_task_mode({}, _defs) == ("phase", None)
          and M.review_per_task_mode(None, _defs) == ("phase", None)
          and M.review_per_task_mode({"review": {"perTask": "x"}}, _defs)[0]
          is None
          and "review.perTask" in (M.review_per_task_mode(
              {"review": {"perTask": "x"}}, _defs)[1] or ""))
    with open(os.path.join(os.path.dirname(_harness.SCRIPTS_DIR), "schema",
                           "audit-plan.schema.json"), "r", encoding="utf-8") as fh:
        _pdefs = json.load(fh)["$defs"]
    check("rv7 the value a phase and a task record is the config's vocabulary, "
          "in the plan schema's own enums",
          [(_pdefs[k]["properties"].get("reviewPerTask") or {}).get("enum")
           for k in ("phase", "task")]
          == [list(M.REVIEW_PER_TASK_MODES)] * 2)

    # --- review.maxRounds --------------------------------------------------------
    # How many phase reviews a sign-off runs before it stops and asks once. A
    # cap of 0 would read as "no review at all, successfully", so it is refused
    # by name rather than folded into the default - the waveWidth shape.
    for _cap in (1, 2, 7):
        f, w = M.validate_config({"review": {"maxRounds": _cap}})
        check("rx1 review.maxRounds %r validates clean: %r" % (_cap, (f, w)),
              not f and not w)
    for _bad in (0, -1, True, "2", 1.5, None):
        f, w = M.validate_config({"review": {"maxRounds": _bad}})
        check("rx2 review.maxRounds %r is a FINDING naming the key: %r"
              % (_bad, f), any("review.maxRounds" in x for x in f))
    _rdefs = {"review": {"perTask": "phase", "maxRounds": 2}}
    check("rx3 the reading: the key when set, the shipped default when absent, "
          "and 0 refused by name with no value rather than read as the default",
          M.review_max_rounds({"review": {"maxRounds": 5}}, _rdefs) == (5, None)
          and M.review_max_rounds({}, _rdefs) == (2, None)
          and M.review_max_rounds(None, _rdefs) == (2, None)
          and M.review_max_rounds({"review": {"maxRounds": 0}}, _rdefs)[0] is None
          and "review.maxRounds" in (M.review_max_rounds(
              {"review": {"maxRounds": 0}}, _rdefs)[1] or ""))
    check("rx4 the hooks ship review.maxRounds 2, and the reading with no "
          "defaults handed in is that shipped value: %r"
          % ((_hcfg.DEFAULTS.get("review"), M.review_max_rounds({})),),
          (_hcfg.DEFAULTS.get("review") or {}).get("maxRounds") == 2
          and M.review_max_rounds({}) == (2, None))
    with open(os.path.join(os.path.dirname(_harness.SCRIPTS_DIR), "schema",
                           "audit-config.schema.json"), "r", encoding="utf-8") as fh:
        _rx_schema = json.load(fh)
    _rx_prop = ((((_rx_schema.get("properties") or {}).get("review") or {})
                 .get("properties") or {}).get("maxRounds") or {})
    check("rx5 the config schema types review.maxRounds an integer of at least "
          "1: %r" % (_rx_prop,),
          _rx_prop.get("type") == "integer" and _rx_prop.get("minimum") == 1)

    # --- executor.maxHours -------------------------------------------------------
    # The same shape as runsGate above, for the bound on CONTINUING an agent
    # across tasks: a positive number validates clean, and anything outside
    # that vocabulary is a FINDING rather than a silent read of the default.
    for _hrs in (1, 3, 0.5, 100):
        f, w = M.validate_config({"executor": {"maxHours": _hrs}})
        check("%r validates clean" % (_hrs,), not f and not w)
    for _bad in (0, -1, "3", True, [3]):
        f, w = M.validate_config({"executor": {"maxHours": _bad}})
        check("a value outside the vocabulary is a FINDING, not a silent "
              "read of the default: %r -> %r" % (_bad, f),
              any("executor.maxHours" in x for x in f))
    f, w = M.validate_config({"executor": {"maxHours": 3}})
    check("a recognised maxHours key never warns as unknown, the same "
          "regression runsGate's KNOWN_EXECUTOR entry already guards: %r"
          % (w,),
          not w)
    # --- the pre-gate is a PLAN key, not a config key ----------------------------
    # The project's fast must-pass check is `meta.buildCommands.preGate`; the
    # config's `executor` block has no such key, so the spelling a user most
    # likely guesses is still reported as unknown rather than accepted and
    # ignored - the silent no-op this validator exists to refuse. The twin
    # is a key the block does hold, which stays quiet.
    f, w = M.validate_config({"executor": {"preGate": "true"}})
    check("pgc1 `executor.preGate` is not a config key: it draws exactly one "
          "warning naming it as unknown, and no finding: f=%r w=%r" % (f, w),
          not f and len(w) == 1 and "preGate" in w[0] and "unknown" in w[0])
    f, w = M.validate_config({"executor": {"phaseGateOnly": ["x"]}})
    check("pgc2 THE ALLOW TWIN of pgc1: a key the executor block does hold "
          "draws neither warning nor finding: f=%r w=%r" % (f, w),
          not f and not w)
    # --- executor.waveWidth, worktreeSetup, worktreeRoot ------------------------
    # How many ready disjoint tasks the driver runs at once, and where their trees
    # live and how they are set up. An absent width is 1, today's drive; a width
    # of 0 would read as "run nothing, successfully", so it is refused by name.
    for _w in (1, 2, 16, "auto"):
        f, w = M.validate_config({"executor": {"waveWidth": _w}})
        check("ww1 executor.waveWidth %r validates clean and is a known key: %r"
              % (_w, (f, w)), not f and not w)
    for _bad in (0, -1, 1.5, "2", "AUTO", True, None, [2]):
        f, w = M.validate_config({"executor": {"waveWidth": _bad}})
        check("ww2 executor.waveWidth %r is a FINDING, not a silent width: %r"
              % (_bad, f), any("executor.waveWidth" in x for x in f))
    f, w = M.validate_config({"executor": {"worktreeSetup": "npm ci",
                                           "worktreeRoot": "../trees"}})
    check("ww3 executor.worktreeSetup and worktreeRoot as non-empty strings "
          "validate clean and are known keys: %r" % ((f, w),), not f and not w)
    for _key in ("worktreeSetup", "worktreeRoot"):
        for _bad in ("", "  ", 3, ["npm ci"]):
            f, w = M.validate_config({"executor": {_key: _bad}})
            check("ww4 executor.%s %r is a FINDING: %r" % (_key, _bad, f),
                  any("executor.%s" % (_key,) in x for x in f))
    # --- executor.writerModel, writerBudgetUsd ---------------------------------
    # The writer session's model and per-session budget. The session runner
    # refuses an alias at run time, so validation refuses it first, by name; a
    # model with no positive finite budget beside it is a finding too, since the
    # drive cannot start a session without one.
    f, w = M.validate_config({"executor": {"writerModel": "claude-sonnet-4-5",
                                           "writerBudgetUsd": 2.5}})
    check("wm1 executor.writerModel as a full model id with a positive budget "
          "validates clean and both are known keys: %r" % ((f, w),), not f and not w)
    for _bad in ("opus-4", "foo", "claude", "claude-sonnet", "", " claude-opus-5 ",
                 5, None):
        f, w = M.validate_config({"executor": {"writerModel": _bad,
                                               "writerBudgetUsd": 2}})
        check("wm2 executor.writerModel %r is a FINDING - neither an alias nor a "
              "full id: %r" % (_bad, f),
              any("executor.writerModel" in x for x in f))
    for _bad in (0, -1, "5", True, float("inf"), float("nan"), None, [2]):
        f, w = M.validate_config({"executor": {"writerModel": "claude-opus-5-5",
                                               "writerBudgetUsd": _bad}})
        check("wm3 executor.writerBudgetUsd %r beside a writer model is a FINDING: "
              "%r" % (_bad, f), any("executor.writerBudgetUsd" in x for x in f))
    f, w = M.validate_config({"executor": {"writerModel": "claude-opus-5-5"}})
    check("wm4 a writer model with no budget at all is a FINDING naming the "
          "missing key: %r" % (f,), any("executor.writerBudgetUsd" in x for x in f))
    runner = _loader.load_script("run-agent-session.py", modname="ras_for_wm6")
    setting = M.writer_session_setting(
        {"executor": {"writerModel": "claude-opus-5-5", "writerBudgetUsd": 3}})
    own = M.writer_session_setting({"executor": {"writerBudgetUsd": 3}})
    alias = M.writer_session_setting(
        {"executor": {"writerModel": "opus", "writerBudgetUsd": 3}})
    check("wm5 writer_session_setting reads the pair as the drive passes it; with "
          "no writer model it names no model, since each task's own is resolved "
          "(writer_model); an alias in writerModel is kept as written: %r"
          % ((setting, own, alias),),
          setting == ({"model": "claude-opus-5-5", "budget": "3"}, None)
          and own == ({"model": None, "budget": "3"}, None)
          and alias == ({"model": "opus", "budget": "3"}, None))
    # --- model aliases and the writer budget -----------------------------------
    # An alias is passed to claude as written and Claude Code resolves it; no
    # table of alias -> id ships, so a newer model needs no plugin release.
    check("mt1 no model table ships: the aliases are names only, each one the "
          "session runner accepts as an alias: %r" % (M.MODEL_ALIASES,),
          not hasattr(M, "MODEL_TABLE") and not hasattr(M, "MODEL_TABLE_DATE")
          and M.MODEL_ALIASES == runner.MODEL_ALIASES
          and all(runner.is_model_alias(a) for a in M.MODEL_ALIASES))
    resolve = M.resolve_model
    got = resolve("sonnet", "task.model")
    check("mt2 an alias resolves to itself, its basis naming the key, the alias "
          "and that Claude Code resolves it: %r" % (got,),
          got[0] == "sonnet" and got[2] is None
          and "task.model sonnet" in got[1] and M.ALIAS_BASIS in got[1]
          and "Claude Code resolves" in got[1])
    foo = resolve("foo", "task.model")
    check("mt3 a name that is neither alias nor full id is a refusal naming it and "
          "the key, never a model: %r" % (foo,),
          foo[0] is None and "'foo'" in (foo[2] or "")
          and "task.model" in (foo[2] or ""))
    full = resolve("claude-opus-4-8", "review.model")
    unset = resolve(None, "task.model")
    check("mt4 a full model id is taken as written; an unset key is a refusal "
          "naming it, never a default model: %r" % ((full, unset),),
          full[0] == "claude-opus-4-8" and full[2] is None
          and "review.model" in full[1] and M.ALIAS_BASIS not in full[1]
          and unset[0] is None and "task.model" in (unset[2] or ""))
    pinned = M.writer_model(setting[0], "foo")
    task_own = M.writer_model(own[0], "haiku")
    refused = M.writer_model(own[0], "foo")
    opus = M.writer_model(alias[0], "haiku")
    check("mt5 a set executor.writerModel applies to every task whatever its own "
          "model says; writerModel opus is the alias itself with a basis saying "
          "Claude Code resolves it; without it the task's model is taken, and an "
          "unknown one is refused by name: %r" % ((pinned, task_own, refused, opus),),
          pinned[:1] == ("claude-opus-5-5",)
          and "executor.writerModel" in pinned[1] and pinned[2] is None
          and opus[0] == "opus" and opus[2] is None
          and "executor.writerModel opus" in opus[1]
          and "Claude Code resolves" in opus[1]
          and task_own[0] == "haiku" and M.ALIAS_BASIS in task_own[1]
          and refused[0] is None and "'foo'" in (refused[2] or ""))
    for _cfg in ({}, {"executor": {"waveWidth": 2}}):
        nobudget = M.writer_session_setting(_cfg)
        check("mt6 with no executor.writerBudgetUsd the writer setting is a "
              "refusal naming the key, the recommended amount and the measured "
              "figures behind it - never a session on a default budget: %r"
              % ((_cfg, nobudget),),
              nobudget[0] is None
              and "executor.writerBudgetUsd" in (nobudget[1] or "")
              and M.WRITER_BUDGET_RECOMMENDED_USD in (nobudget[1] or "")
              and M.WRITER_BUDGET_MEASURED in (nobudget[1] or ""))
    def _set_lines(problem):
        return [ln for ln in (problem or "").splitlines() if "--set" in ln]
    _line = M.WRITER_BUDGET_SET_COMMAND % M.WRITER_BUDGET_RECOMMENDED_USD
    _refusals = [M.writer_session_setting(c)[1] for c in
                 ({}, {"executor": {"writerBudgetUsd": 0}},
                  {"executor": {"writerBudgetUsd": "lots"}})]
    check("mt6b an absent budget and an invalid one each end with exactly one "
          "copyable --set line carrying the constant's value: %r" % (_refusals,),
          all(_set_lines(r) == [_line] and r.endswith(_line) for r in _refusals)
          and _line.endswith("executor.writerBudgetUsd=%s"
                             % M.WRITER_BUDGET_RECOMMENDED_USD))
    _argv = shlex.split(_line)
    check("mt6e the printed budget command is runnable as typed: python3, then "
          "the absolute path of a validate-config.py that exists, then the "
          "config path and --set: %r" % (_argv,),
          _argv[:1] == ["python3"] and len(_argv) == 5
          and os.path.isabs(_argv[1]) and os.path.isfile(_argv[1])
          and os.path.basename(_argv[1]) == "validate-config.py"
          and _argv[2:4] == [".claude/audit.config.json", "--set"])
    _real = M.WRITER_BUDGET_RECOMMENDED_USD
    M.WRITER_BUDGET_RECOMMENDED_USD = "7.25"
    try:
        _moved = M.writer_session_setting({})[1]
    finally:
        M.WRITER_BUDGET_RECOMMENDED_USD = _real
    check("mt6c a changed recommendation moves the --set line with it, never "
          "leaving the old amount in the command: %r" % (_moved,),
          _set_lines(_moved) == [M.WRITER_BUDGET_SET_COMMAND % "7.25"]
          and "executor.writerBudgetUsd=%s" % _real not in _moved)
    _valid = M.writer_session_setting({"executor": {"writerBudgetUsd": 4}})
    check("mt6d a set budget is a setting with no problem, so no command is "
          "printed: %r" % (_valid,),
          _valid[1] is None and _valid[0] is not None)
    f, w = M.validate_config({"executor": {"writerBudgetUsd": 2.5}})
    check("mt7 a budget with no writer model is a whole writer config - each task "
          "runs on its own model - and validates clean: %r" % ((f, w),),
          not f and not w)
    f, w = M.validate_config({"executor": {"writerBudgetUsd": 0}})
    check("mt8 a budget that is no positive amount is a FINDING on its own too, "
          "not only beside a writer model: %r" % (f,),
          any("executor.writerBudgetUsd" in x for x in f))
    ids = ("claude-opus-5-5", "claude-sonnet-4-5-20250929", "opus", "claude-x",
           "claude-3", "Claude-opus-5")
    dated = M.resolve_model("claude-3-5-sonnet-20241022", "review.model")
    loose = M.resolve_model("opus-4", "review.model")
    check("mt9 a real dated id of the older version-first naming is refused as "
          "that, never called no model id; a name that is no id at all still "
          "is: %r" % ((dated, loose),),
          dated[0] is None and "version-first" in (dated[2] or "")
          and "no full model id" not in (dated[2] or "")
          and loose[0] is None and "no full model id" in (loose[2] or ""))
    with open(os.path.join(_output.REPO_ROOT, "COMPATIBILITY.md"), encoding="utf-8") as _fh:
        _compat = " ".join(_fh.read().split())
    check("mt10 COMPATIBILITY.md says the version-first example id is refused, "
          "never accepted: %r" % (dated,),
          dated[0] is None and dated[2]
          and "`claude-3-5-sonnet-20241022`, is refused" in _compat
          and "claude-3-5-sonnet-20241022` is accepted" not in _compat)
    check("wm6 the config's full-model-id rule and the session runner's agree on "
          "every probe, so a config that validates is one the runner runs: %r"
          % ([(i, M.is_full_model_id(i), runner.is_full_model_id(i)) for i in ids],),
          all(M.is_full_model_id(i) == runner.is_full_model_id(i) for i in ids)
          and M.is_full_model_id("claude-opus-5-5")
          and not M.is_full_model_id("opus"))
    # --- executor.writerEffort --------------------------------------------------
    # The effort every session the drive runs starts at. Absent is the documented
    # `high` with a basis that says so; a value outside the list is refused and
    # never coerced; the list is the session runner's own.
    for _eff in M.WRITER_EFFORTS:
        got = M.writer_effort({"executor": {"writerEffort": _eff}})
        check("we1 executor.writerEffort %s reads as itself, its basis naming the "
              "key and the value: %r" % (_eff, got),
              got == (_eff, "executor.writerEffort %s" % (_eff,), None))
    got = M.writer_effort({"executor": {}})
    check("we2 absent reads as the documented high with the unset basis: %r"
          % (got,), got == ("high", "executor.writerEffort unset: documented "
                            "default high", None)
          and M.writer_effort(None) == got)
    for _bad in ("extreme", "", "HIGH", 5, None, True, ["high"]):
        got = M.writer_effort({"executor": {"writerEffort": _bad}})
        check("we3 %r is refused with no effort and a problem naming the key, "
              "never read as high: %r" % (_bad, got),
              got[0] is None and got[1] is None
              and "executor.writerEffort" in got[2]
              and "xhigh" in got[2])
    f, w = M.validate_config({"executor": {"writerEffort": "extreme"}})
    check("we4 validate-config refuses a value outside the list: %r" % (f,),
          len(f) == 1 and "executor.writerEffort" in f[0] and "extreme" in f[0])
    f, w = M.validate_config({"executor": {"writerEffort": "xhigh"}})
    check("we5 ...and accepts one in it, the key being a known executor key: "
          "%r %r" % (f, w), not f and not w
          and "writerEffort" in M.KNOWN_EXECUTOR)
    _runner = _loader.load_script("run-agent-session.py", modname="ras_for_we6")
    check("we6 the mirror equals the session runner's EFFORTS, in order: %r vs %r"
          % (M.WRITER_EFFORTS, _runner.EFFORTS),
          tuple(M.WRITER_EFFORTS) == tuple(_runner.EFFORTS)
          and M.WRITER_EFFORT_DEFAULT in _runner.EFFORTS)
    # --- executor.phaseGateOnly -------------------------------------------------
    # The gate commands a writer session is told to leave to the phase gate. The
    # empty default is the point: a project that names none is told nothing, so a
    # gate it owns is run by the writer. A value the reader cannot use is refused
    # by name rather than read as the empty list, which would quietly turn the
    # sentence off.
    f, w = M.validate_config({"executor": {"phaseGateOnly": [
        "verify.sh", "playwright test"]}})
    check("pg1 executor.phaseGateOnly as a list of non-empty strings validates "
          "clean and is a known key: %r" % ((f, w),), not f and not w)
    f, w = M.validate_config({"executor": {"phaseGateOnly": []}})
    check("pg1b an empty list is the default spelled out, so it validates "
          "clean too: %r" % ((f, w),), not f and not w)
    for _bad in ("verify.sh", ["verify.sh", ""], ["  "], [3], [["verify.sh"]],
                 {"verify.sh": 1}, 3, None, True):
        f, w = M.validate_config({"executor": {"phaseGateOnly": _bad}})
        check("pg2 executor.phaseGateOnly %r is a FINDING naming the key: %r"
              % (_bad, f), any("executor.phaseGateOnly" in x for x in f))
    _pg_set = M.phase_gate_only_setting(
        {"executor": {"phaseGateOnly": ["verify.sh", " playwright test "]}})
    _pg_none = M.phase_gate_only_setting({"executor": {"waveWidth": 2}})
    _pg_bad = M.phase_gate_only_setting({"executor": {"phaseGateOnly": "verify.sh"}})
    check("pg3 phase_gate_only_setting reads the list as written (trimmed), is "
          "((), None) when the key is absent - never a name the project did not "
          "give - and refuses a non-list with a problem naming the key: %r"
          % ((_pg_set, _pg_none, _pg_bad),),
          _pg_set == (("verify.sh", "playwright test"), None)
          and _pg_none == ((), None) and _pg_bad[0] == ()
          and "executor.phaseGateOnly" in (_pg_bad[1] or ""))
    # THE ONE MATCHER, and the split every reader of the setting asks. The
    # writer's prompt, the recorded task gate and the drive's view of a task's
    # steps each call `phase_gate_only_split`, so the three cannot name
    # different entries as left to the phase gate. Read through `getattr` so a
    # module without them fails these cases rather than the whole block.
    _match = getattr(M, "left_to_phase_gate", lambda _c, _n: None)
    _split = getattr(M, "phase_gate_only_split", lambda *_a: {})
    _seen = [_match(c, n) for c, n in (
        ("sh ./tools/verify.sh --fast", ("verify.sh",)),
        ("npx playwright test e2e", ("playwright test",)),
        ("npx playwright show-report", ("playwright test",)),
        ("python3 tests/test_verify.sh.py", ("verify.sh",)),
        ("sh tools/verify.sh", ()))]
    check("pg4 left_to_phase_gate matches a name against the command's words "
          "by basename, several words in a row, and never inside a word: %r"
          % (_seen,), _seen == [True, True, False, False, False])
    _steps = [("sweep", "python3 sweep.py"), ("browser", "node browser.mjs"),
              ("e2e", "npx playwright test")]
    _held = _split(
        _steps, [("sweep", "python3 sweep.py"), ("browser", "node browser.mjs")],
        ("browser.mjs", "playwright test"))
    check("pg5 an entry the setting names is LEFT when the phase gate holds it "
          "and RUN, as `unheld`, when it does not; the rest are kept in declared "
          "order, and each left or unheld entry carries the name that matched "
          "it: %r" % (_held,),
          _held.get("kept") == [("sweep", "python3 sweep.py"),
                                ("e2e", "npx playwright test")]
          and _held.get("left") == [("browser", "node browser.mjs",
                                     "browser.mjs")]
          and _held.get("unheld") == [("e2e", "npx playwright test",
                                       "playwright test")])
    _by_command = _split(
        [("affected/phase-gate: browser", "node browser.mjs")],
        [("browser", "node browser.mjs")], ("browser.mjs",))
    check("pg6 the phase gate holds an entry by its resolved COMMAND as well as "
          "by its name, so a step another arm proposed under its own name is "
          "held by the phase entry that runs the same command: %r"
          % (_by_command,),
          _by_command.get("left") == [("affected/phase-gate: browser",
                                       "node browser.mjs", "browser.mjs")]
          and _by_command.get("kept") == [] and _by_command.get("unheld") == [])
    _none = _split(_steps, _steps, ())
    check("pg7 no names is no change: every step kept, in order, none left and "
          "none unheld - the allow case an always-firing split turns red: %r"
          % (_none,),
          _none == {"kept": list(_steps), "left": [], "unheld": []})

    f, w = M.validate_config({"journal": {"strictManifestState": "ask"}})
    check("journal.strictManifestState 'ask' is a legal, known key",
          not f and not w)
    f, w = M.validate_config({"journal": {"strictManifestState": "off"}})
    check("...and 'off' (the shipped default) is too", not f and not w)
    f, w = M.validate_config({"journal": {"strictManifestState": "deny"}})
    check("a strictManifestState outside off|ask is a finding - 'deny' is "
          "deliberately not in the enum (the orchestrator writes through the "
          "same tools the guard watches)",
          any("strictManifestState" in x for x in f))
    f, w = M.validate_config({"journal": {"strictManifestState": True}})
    check("a non-string strictManifestState is a finding",
          any("strictManifestState" in x for x in f))

    # --- policy ---------------------------------------------------------------
    # The rules themselves are exercised in _policy.py's own selftest; what is
    # checked here is that this validator DELEGATES to it — a copy of the rules in
    # this file could call legal what the guard hook refuses.
    f, w = M.validate_config({"policy": {"enabled": True, "onViolation": "ask",
                                         "agents": {"default": "deny",
                                                    "allow": ["code-*"]}}})
    check("a documented policy block validates clean", not f and not w)
    f, w = M.validate_config({})
    check("no policy block is still a clean config", not f and not w)
    check("policy is a known root key, so writing one produces no unknown-key "
          "warning", "policy" in M.KNOWN_ROOT)
    f, _ = M.validate_config({"policy": {"onViolation": "block"}})
    check("an onViolation outside the enum -> finding",
          any("onViolation" in x for x in f))
    f, _ = M.validate_config({"policy": {"skills": {"default": "denied"}}})
    check("a misspelled default -> finding (it would silently ALLOW)",
          any("policy.skills.default" in x for x in f))
    f, _ = M.validate_config({"policy": {"mcp": {"deny": "mcp__prod__*"}}})
    check("a bare string where a pattern list goes -> finding",
          any("policy.mcp.deny" in x for x in f))
    f, _ = M.validate_config({"policy": {"agents": {"deny": ["audit:*"]}}})
    check("denying audit's own components -> finding, so the panel refuses to save "
          "a policy whose line does not take effect",
          any("not deniable" in x for x in f))
    _, w = M.validate_config({"policy": {"skills": {"typo": []}}})
    check("an unknown policy key -> warning only", any("unknown" in x for x in w))

    f, w = M.validate_config([])
    check("non-object root -> finding", len(f) == 1 and not w)

    f, w = M.validate_config({"trivialLineThreshold": 0})
    check("zero threshold -> finding",
          any("trivialLineThreshold" in x for x in f))
    f, w = M.validate_config({"trivialLineThreshold": True})
    check("bool threshold rejected (not int)",
          any("trivialLineThreshold" in x for x in f))

    f, w = M.validate_config({"manifestPath": ""})
    check("empty manifestPath -> finding", any("manifestPath" in x for x in f))

    f, w = M.validate_config({"exemptGlobs": "nope"})
    check("string exemptGlobs -> finding", any("exemptGlobs" in x for x in f))

    f, w = M.validate_config({"secretPatterns": {"extra": ["("]}})
    check("bad regex in secretPatterns.extra -> finding",
          any("not a valid regex" in x for x in f))

    f, w = M.validate_config({"guardEdits": {"customRules": [{"pathPrefix": "src/"}]}})
    check("customRule missing bannedPattern -> finding",
          any("bannedPattern" in x for x in f))
    f, w = M.validate_config({"guardEdits": {"customRules": [{"pathPrefix": "s/", "bannedPattern": "["}]}})
    check("customRule bad regex -> finding", any("not a valid regex" in x for x in f))
    f, w = M.validate_config({"guardEdits": {"customRules": "nope"}})
    check("customRules non-array -> finding",
          any("customRules must be an array" in x for x in f))

    f, w = M.validate_config({"bashWriteCheck": {"enabled": "yes"}})
    check("non-bool bashWriteCheck.enabled -> finding",
          any("enabled" in x for x in f))

    f, w = M.validate_config({"tddReminder": {"inProgressPolicy": "bogus"}})
    check("bad inProgressPolicy -> finding",
          any("inProgressPolicy" in x for x in f))
    f, w = M.validate_config({"tddReminder": {"throttleMinutes": -1}})
    check("negative throttleMinutes -> finding",
          any("throttleMinutes" in x for x in f))

    f, w = M.validate_config({"whatIsThis": 1})
    check("unknown top-level key -> warning only", not f and len(w) == 1)
    f, w = M.validate_config({"guardEdits": {"typo": 1}})
    check("unknown nested key -> warning only", not f and len(w) == 1)

    # The two exit-code cases used to sit here. They are about
    # `validate-config.py`'s `main()`, not about a rule, and they went to
    # `test_validate_config.py` when the rules moved out from under it.
    _session_mcp_cases(check)


def _session_mcp_cases(check):
    """`executor.sessionMcp`: absent is no server, a list of project-relative
    files is those servers, the word `inherit` is every server the operator has.
    Each refusal is its own case, and the two that read the project (a path
    outside it, a file that is not there) are asserted against a real directory
    so the answer is the filesystem's, not the string's."""
    import tempfile
    import shutil
    root = os.path.realpath(tempfile.mkdtemp())
    try:
        project = os.path.join(root, "proj")
        os.makedirs(os.path.join(project, "mcp"))
        for name in ("a.json", "b.json"):
            with open(os.path.join(project, "mcp", name), "w") as fh:
                fh.write("{}")
        with open(os.path.join(root, "outside.json"), "w") as fh:
            fh.write("{}")
        one = os.path.join(project, "mcp", "a.json")
        two = os.path.join(project, "mcp", "b.json")

        def read(value, present=True):
            cfg = {"executor": {"sessionMcp": value}} if present else {}
            return M.session_mcp_setting(cfg, project)

        setting, problem = read(None, present=False)
        check("smc1 absent reads as no server and no file: %r" % ((setting, problem),),
              problem is None and setting == {"mode": "none", "files": []})
        setting, problem = M.session_mcp_setting(None, project)
        check("smc1b no config at all is absent too: %r" % ((setting, problem),),
              problem is None and setting == {"mode": "none", "files": []})
        setting, problem = read([])
        check("smc2 an empty list names no server, so it is no server: %r"
              % ((setting, problem),),
              problem is None and setting == {"mode": "none", "files": []})
        setting, problem = read(["mcp/b.json", "mcp/a.json"])
        check("smc3 a list reads as absolute paths, in the order written: %r"
              % ((setting, problem),),
              problem is None and setting == {"mode": "none", "files": [two, one]})
        setting, problem = read("inherit")
        check("smc4 the word inherit reads as inherit with no file: %r"
              % ((setting, problem),),
              problem is None and setting == {"mode": "inherit", "files": []})
        # Anything else is refused by the key's name, never read as absent.
        for bad in ("none", "INHERIT", "mcp/a.json", 3, True, None, {"a": 1},
                    [""], ["  "], [3], [["mcp/a.json"]], ["inherit"]):
            setting, problem = read(bad)
            check("smc5 sessionMcp %r is refused by name, not read as absent: %r"
                  % (bad, (setting, problem)),
                  setting is None and problem and "executor.sessionMcp" in problem)
        setting, problem = read(["mcp/missing.json"])
        check("smc6 a file that does not exist is refused, naming it: %r"
              % ((setting, problem),),
              setting is None and problem and "mcp/missing.json" in problem)
        setting, problem = read(["mcp"])
        check("smc6b a directory is no MCP config file: %r" % ((setting, problem),),
              setting is None and problem and "executor.sessionMcp" in problem)
        for outside in ("../outside.json", os.path.join(root, "outside.json"),
                        "mcp/../../outside.json"):
            setting, problem = read([outside])
            check("smc7 %r lies outside the project and is refused, though the "
                  "file exists: %r" % (outside, (setting, problem)),
                  setting is None and problem and "outside" in problem)
        # An existing file named twice is one server config named twice.
        setting, problem = read(["mcp/a.json", "mcp/a.json"])
        check("smc8 a file named twice is passed once: %r" % ((setting, problem),),
              problem is None and setting["files"] == [one])
        # The validator is shape only (it has no project): the same refusals that
        # need no filesystem, and `inherit` and a list are both clean.
        for good in ("inherit", [], ["mcp/a.json"]):
            f, w = M.validate_config({"executor": {"sessionMcp": good}})
            check("smc9 validate_config takes sessionMcp %r as a known key, "
                  "clean: %r" % (good, (f, w)), not f and not w)
        for bad in ("none", 3, [""], [3], "mcp/a.json", ["/abs/a.json"]):
            f, w = M.validate_config({"executor": {"sessionMcp": bad}})
            check("smc10 validate_config refuses sessionMcp %r as a finding: %r"
                  % (bad, (f, w)), any("executor.sessionMcp" in x for x in f))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _review_budget_cases(check):
    """`review.budgetUsd`: the per-task reviewer session's own `--budget-usd`,
    read in `reviewer_session_setting`, refused when it is no positive number."""
    driver = _loader.load_script("drive-phase.py", modname="dp_for_rb",
                                 cache=False)
    # The skills a session starts with are another reading and need a plan on
    # disk; the argv under test is the one the budget lands in.
    driver.session_skills = lambda ctx, task, phase_review=False: []
    ctx = {"project": "/p", "stateDir": "/p/state", "manifest": "plan.json",
           "gitRoot": "/p"}
    task = {"id": "T1"}
    session = {"model": "claude-opus-5-5", "budget": "2.5",
               "basis": "executor.writerModel", "effort": "high",
               "effortBasis": "executor.writerEffort unset: documented default high"}

    def budget_of(config, role):
        setting, problem = driver.reviewer_session_setting({}, session, config)
        if problem:
            return None, problem
        argv = driver.writer_argv(ctx, task, session if role == "writer"
                                  else setting, "prompt", "record", role=role)
        return argv[argv.index("--budget-usd") + 1], setting.get("budgetBasis")
    own = {"review": {"budgetUsd": 0.75}}
    got = (budget_of(own, "reviewer"), budget_of(own, "writer"))
    check("rb1 with review.budgetUsd set the reviewer's argv carries it and the "
          "writer's keeps its own: %r" % (got,),
          got[0] == ("0.75", "review.budgetUsd") and got[1][0] == "2.5")
    for _cfg in ({}, {"review": {"perTask": "always"}}):
        got = budget_of(_cfg, "reviewer")
        check("rb2 with review.budgetUsd absent (%r) the reviewer runs under the "
              "writer's budget and the basis says it was absent: %r" % (_cfg, got),
              got[0] == "2.5" and "executor.writerBudgetUsd" in got[1]
              and "review.budgetUsd absent" in got[1])
    for _bad in (0, -1, "2", "0.5", None, True, [1], float("inf"), float("nan")):
        cfg = {"review": {"budgetUsd": _bad}}
        got = budget_of(cfg, "reviewer")
        f, _w = M.validate_config(cfg)
        check("rb3 review.budgetUsd %r is refused by name - by the reading and "
              "by the validator - never read as the writer's budget: %r"
              % (_bad, (got, f)),
              got[0] is None and "review.budgetUsd" in (got[1] or "")
              and any("review.budgetUsd" in x for x in f))
    f, w = M.validate_config({"review": {"budgetUsd": 1}})
    check("rb4 a positive budget validates clean and is a known key: %r"
          % ((f, w),), not f and not w)
    # The phase reviewer and the validation session pass no config: they keep
    # the writer's budget and carry no basis for one.
    setting, _problem = driver.reviewer_session_setting({}, session)
    check("rb5 without a config the setting is the writer's budget, unchanged: "
          "%r" % (setting,),
          setting["budget"] == "2.5" and "budgetBasis" not in setting)
    # The note the dispatch prints is `writer_said`'s own addition, so a case
    # over the setting alone cannot see it dropped.
    wctx = {"phase": "P1", "only": None}

    def notes_of(config):
        said = driver.writer_said(
            wctx, "T1", driver.reviewer_session_setting({}, session, config)[0],
            "p.md", ["python3", "run-agent-session.py"], role="reviewer")
        return said["signal"]["notes"]
    own_notes = notes_of(own)
    absent_notes = notes_of({})
    # The second direction: a note that read "review.budgetUsd" whatever the
    # setting carried would pass the first check alone.
    check("rb6 a per-task reviewer dispatch with review.budgetUsd set prints "
          "that the --budget-usd is read from it, once, and with it absent "
          "names the writer's budget instead: %r"
          % ((own_notes, absent_notes),),
          own_notes.count("The --budget-usd is read from review.budgetUsd.") == 1
          and not any("review.budgetUsd." in n for n in absent_notes)
          and sum("is read from executor.writerBudgetUsd, review.budgetUsd absent"
                  in n for n in absent_notes) == 1)
    plain = driver.writer_said(wctx, "T1", session, "p.md",
                               ["python3", "run-agent-session.py"])
    check("rb7 a dispatch whose setting carries no budgetBasis prints no "
          "budget-source note: %r" % (plain["signal"]["notes"],),
          not any("is read from" in n for n in plain["signal"]["notes"]))


def _task_review_model_cases(check):
    """(trm) `review.taskReviewModel`: the per-task reviewer's model over the
    phase's `review.model`, `writer` meaning the task's own writer model; absent
    leaves the phase's `review.model` deciding; refused - by the reading and by
    the validator - when it names no model; and never read for the phase
    reviewer."""
    driver = _loader.load_script("drive-phase.py", modname="dp_for_trm",
                                 cache=False)
    session = {"model": "claude-opus-5-5", "budget": "2.5",
               "basis": "task P1.1 model opus", "effort": "high"}
    # Every phase this plugin adds names `review.model: sonnet`, so a key that
    # lost to it would never take effect; the fixture phase names it too.
    phase = {"id": "P1", "review": {"model": "sonnet"}}

    def model_of(config, on=None):
        setting, problem = driver.reviewer_session_setting(
            phase, on or session, config)
        return ((setting or {}).get("model"), (setting or {}).get("basis"), problem)
    got = dict((k, model_of(c)) for k, c in (
        ("absent", {}), ("other", {"review": {"perTask": "always"}}),
        ("writer", {"review": {"taskReviewModel": "writer"}}),
        ("alias", {"review": {"taskReviewModel": "opus"}}),
        ("full", {"review": {"taskReviewModel": "claude-fable-5-1"}})))
    check("trm1 absent, the per-task reviewer runs on the phase's review.model "
          "as before; set, it wins over it: writer is the task's own model "
          "with the task's basis kept beside the key, an alias and a full id "
          "are passed as written: %r" % (got,),
          got["absent"][0] == got["other"][0] == "sonnet"
          and "review.model" in got["absent"][1]
          and got["writer"][0] == "claude-opus-5-5"
          and "review.taskReviewModel writer" in got["writer"][1]
          and "task P1.1 model opus" in got["writer"][1]
          and got["alias"][0] == "opus"
          and "review.taskReviewModel" in got["alias"][1]
          and got["full"][0] == "claude-fable-5-1"
          and all(v[2] is None for v in got.values()))
    for _bad in ("", None, "opus-4", 3, ["opus"], "Writer",
                 "claude-3-5-sonnet-20241022"):
        cfg = {"review": {"taskReviewModel": _bad}}
        got = model_of(cfg)
        f, _w = M.validate_config(cfg)
        check("trm2 review.taskReviewModel %r is refused by name - by the "
              "reading and by the validator - never read as the phase's "
              "review.model: %r" % (_bad, (got, f)),
              got[0] is None and "review.taskReviewModel" in (got[2] or "")
              and any("review.taskReviewModel" in x for x in f))
    f, w = M.validate_config({"review": {"taskReviewModel": "writer"}})
    f2, w2 = M.validate_config({"review": {"taskReviewModel": "haiku"}})
    check("trm3 writer and an alias validate clean as a known key: %r"
          % ((f, w, f2, w2),), not f and not w and not f2 and not w2)
    # The phase reviewer and the validation session pass no config, so the key
    # cannot reach them: the phase's review.model still names their model.
    setting, problem = driver.reviewer_session_setting(phase, session)
    check("trm4 without a config the setting is the phase's review.model, "
          "whatever review.taskReviewModel would say: %r" % ((setting, problem),),
          problem is None and setting["model"] == "sonnet")
    writer = {"review": {"taskReviewModel": "writer"}}
    bare = model_of(writer, dict(session, model=None))
    check("trm5 writer with no resolved writer model is a refusal naming the "
          "key, not a fall back to the phase's model: %r" % (bare,),
          bare[0] is None and "review.taskReviewModel" in (bare[2] or ""))
    # The preflight reads the phase reviewer's setting as well, whose session
    # has no task model when executor.writerModel is unset: reading the key
    # there too would refuse every run that set `writer`.
    driver.task_writer = lambda ctx, task: (session, None)
    driver.load_phase = lambda ctx: ({}, phase)
    base = {"executor": {"writerBudgetUsd": 2.5}}
    said = dict((v, driver.preflight_problem(
        {"config": dict(base, review={"taskReviewModel": v})}, {"id": "P1.1"}))
        for v in ("writer", "opus", "opus-4"))
    check("trm6 the preflight takes writer and an alias with no "
          "executor.writerModel set, and still refuses a value naming no "
          "model: %r" % (said,),
          said["writer"] is None and said["opus"] is None
          and "review.taskReviewModel" in (said["opus-4"] or ""))


def _task_review_risk_cases(check):
    """(trk) `review.taskReviewRisk`: the task risks a per-task reviewer reads,
    shipped as med and high, read in `TASK_RISKS` order, refused - by the
    reading and by the validator - when it is no list of those words; and the
    skip it makes of a task's recorded risk (`task_review_skip`)."""
    _hcfg = _loader.load_hooks_config(modname="audit__config_trk")
    shipped = (_hcfg.DEFAULTS.get("review") or {}).get("taskReviewRisk")
    check("trk1 the hooks ship review.taskReviewRisk med and high, and the "
          "reading with no config is that shipped value: %r"
          % ((shipped, M.review_task_risk_setting({})),),
          shipped == ["med", "high"]
          and M.review_task_risk_setting({}) == (("med", "high"), None)
          and M.review_task_risk_setting(None) == (("med", "high"), None))
    every = M.review_task_risk_setting(
        {"review": {"taskReviewRisk": ["high", "low", "med"]}})
    none = M.review_task_risk_setting({"review": {"taskReviewRisk": []}})
    check("trk2 a set list is read as set, in TASK_RISKS order, and an empty "
          "list is read as no risk reviewed, not as the default: %r"
          % ((every, none),),
          every == (("low", "med", "high"), None) and none == ((), None))
    for _bad in ("med", ["medium"], ["low", "low"], [None], None, {"med": 1}):
        cfg = {"review": {"taskReviewRisk": _bad}}
        got = M.review_task_risk_setting(cfg)
        f, _w = M.validate_config(cfg)
        check("trk3 review.taskReviewRisk %r is refused by name - by the "
              "reading and by the validator - never read as the default: %r"
              % (_bad, (got, f)),
              got[0] is None and "review.taskReviewRisk" in (got[1] or "")
              and any("review.taskReviewRisk" in x for x in f))
    f, w = M.validate_config({"review": {"taskReviewRisk": ["low", "high"]}})
    check("trk4 a list of risk words validates clean and is a known key: %r"
          % ((f, w),), not f and not w)
    pair = ("med", "high")
    low = M.task_review_skip("low", pair)
    kept = [M.task_review_skip(r, pair) for r in ("med", "high")]
    unknown = [M.task_review_skip(r, pair) for r in (None, "", "medium")]
    every_kept = M.task_review_skip("low", ("low", "med", "high"))
    check("trk5 a risk the list leaves out is skipped with a reason naming the "
          "risk and the key; a listed risk is not, and neither is a task with "
          "no risk recorded - a missing risk is no basis for a skip - nor any "
          "risk once every one is listed: %r"
          % ((low, kept, unknown, every_kept),),
          low is not None and "risk low" in low
          and "review.taskReviewRisk [med, high]" in low
          and kept == [None, None] and unknown == [None, None, None]
          and every_kept is None
          and M.task_review_skip("high", ()) is not None)


def _task_gate_paths_cases(check):
    """(tgp) The two never-deferred suite keys: absent is the empty default,
    a list is read trimmed, and a value that is not a list of non-empty paths
    is a problem beside the empty tuple, never the empty default alone."""
    for name, read in (("taskGateAlways", M.task_gate_always_setting),
                       ("taskGateRequired", M.task_gate_required_setting)):
        absent = read({"executor": {}})
        given = read({"executor": {name: [" tests/test_a.py "]}})
        bad = read({"executor": {name: "tests/test_a.py"}})
        empty_entry = read({"executor": {name: ["tests/test_a.py", " "]}})
        check("tgp1-%s absent reads as ((), None), a list reads trimmed: "
              "absent=%r given=%r" % (name, absent, given),
              absent == ((), None) and given == (("tests/test_a.py",), None))
        check("tgp2-%s a string, or a list holding a blank entry, is a "
              "problem naming the key, never read as absent: bad=%r blank=%r"
              % (name, bad, empty_entry),
              bad[0] == () and empty_entry[0] == ()
              and ("executor.%s is" % (name,)) in (bad[1] or "")
              and ("executor.%s is" % (name,)) in (empty_entry[1] or ""))


def _gate_resources_cases(check):
    """(grs) `executor.gateResources`: absent or empty holds nothing, a map
    reads as entry name -> sorted resources, and any other shape is a problem
    the validator reports, never the empty map alone."""
    read = M.gate_resources_setting
    absent = read({"executor": {}})
    empty = read({"executor": {"gateResources": {}}})
    given = read({"executor": {"gateResources": {
        "emulator": ["e2e", "e2e-android"], "ports": ["e2e"]}}})
    bad_list = read({"executor": {"gateResources": ["e2e"]}})
    bad_names = read({"executor": {"gateResources": {"emulator": "e2e"}}})
    check("grs1 absent or empty reads as ({}, None); a map reads entry -> "
          "sorted resources: %r" % ((absent, empty, given),),
          absent == ({}, None) and empty == ({}, None)
          and given == ({"e2e": ("emulator", "ports"),
                         "e2e-android": ("emulator",)}, None))
    check("grs2 a list, or a resource naming a string rather than a list, is "
          "a problem naming the key beside the empty map: %r"
          % ((bad_list, bad_names),),
          bad_list[0] == {} and bad_names[0] == {}
          and "executor.gateResources is" in (bad_list[1] or "")
          and "executor.gateResources is" in (bad_names[1] or ""))
    found = M.validate_config({"executor": {"gateResources": ["e2e"]}})
    quiet = M.validate_config({"executor": {"gateResources": {
        "emulator": ["e2e"]}}})
    check("grs3 the validator reports the wrong shape and accepts the map "
          "without an unknown-key warning: %r" % ((found, quiet),),
          "executor.gateResources is" in json.dumps(found)
          and "gateResources" not in json.dumps(quiet))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__config_rules.py --selftest\n")
    raise SystemExit(2)
