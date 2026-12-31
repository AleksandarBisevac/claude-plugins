#!/usr/bin/env python3
"""
The cases for `hooks/_config.py`, moved out of it - the config every other hook
imports, and the largest suite in the tree.

`_config.py` is importable by name, so `M` is a plain `import _config as M` rather
than a `_loader` load. Everything the suite touches is one of `_config`'s own
module-level names, which is why the transformation here was done by TOKEN and not
by regex: three case LABELS carry those names as prose (`e0 usage_cfg() does not
alias DEFAULTS`, `e2 tdd_reminder() ...`, and every `... does not alias DEFAULTS`),
and a text substitution would have rewritten the labels - which is a changed test.

TWO EXPRESSIONS HAD TO CHANGE MEANING TO MOVE, AND ONE FIXTURE HAD TO CHANGE NAME.

* `k10`'s subprocess probe passed `Path(__file__).resolve().parent` to a fresh
  interpreter as "the directory `_config.py` lives in". From `tests/` that is
  `tests/`, and the child's `import _config` would fail - the case would go red for
  the wrong reason. It is `Path(M.__file__).resolve().parent` now: the subject's own
  location, which is the hooks directory wherever this file is run from.
* the `g`/`h` groups' manifest-path fixture was literally called `M`. Assigning `M`
  anywhere inside `_cases` would make the name local for the entire function body,
  so every `M.<name>` before it raises UnboundLocalError. It is `MAN` here.
* `t5` keeps its `inspect.getsource(M.utc_stamp)` slice UNCHANGED - it splits the
  source on the triple-quote delimiter and takes the LAST part - and that is a
  decision rather than an oversight. `getsource` resolves by OBJECT, so the move
  costs it nothing. The split is not the forbidden `split(a)[1].split(b)[0]` shape:
  `[-1]` cannot raise, and it cannot silently WIDEN the region in the direction that
  matters. `utc_stamp`'s docstring uses the double form, and that delimiter cannot
  appear inside a string it delimits, so today the slice is exactly the body. Were
  the docstring ever re-delimited with the single form around an embedded double one,
  the slice would grow to include the tail of the DOCSTRING - and t5's two halves are
  "the body mentions time.gmtime()" and "the body never mentions localtime". A wider
  slice leaves the first half untouched (the body is always included) and can only
  make the second HARDER, because that docstring discusses `time.localtime()` at
  length. The fragility runs towards a false FAILURE, never towards a vacuous pass,
  which is the only direction that would justify rewriting a case that has been
  correct for its whole life.

THE ONE REBIND IS NOT THE `globals()` HAZARD: the `k` group swaps `os.replace` for a
spy, an attribute on the `os` module that `atomic_write_text` looks up at call time,
restored in a `finally`. No `globals()`, no `vars()`, no path built off the suite's
own directory.

THE CONSUMER-REPO FIXTURES NOW LIVE HERE, AND `_refs` IS SILENT ABOUT THEM BY DESIGN.
`g1` asserts that a consumer project's Python test filenames are exempt, and two of
those literals name a `tests/` directory that is somebody else's, not this plugin's.
`tests` is an ANCHORED surface in `_refs.SURFACES` written for exactly
this arrival - a plugin path counts as a reference only with the `plugins/audit/`
anchor - and `_refs`' own `a6` is the case that goes red if that ever changes.

`_config.py` is the only file in the tree with no `safe_stdio()` in `__main__`: hooks
stay importless of `scripts/` on purpose, and `_output.entries_missing_guard()`
deliberately does not scan `hooks/`. It DOES scan `tests/`, so this file carries the
guard the way every other test file does. That is the boundary working, not an
inconsistency to tidy.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import glob
import json
import os
import shlex
import sys
import threading
import time
from pathlib import Path

import _harness                                   # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (PLUGIN_ROOT, the anchor)
from _output import safe_stdio                     # noqa: E402
import _config as M                                # noqa: E402  (the module under test)


def _text(path):
    """The text of a file this suite READS rather than writes (f23's surfaces)."""
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


# --- cases --------------------------------------------------------------------
def _cases(check):
    import platform
    import subprocess
    import tempfile

    # --- fs: the third copy of "where is scripts/", held true by READING -------
    # `hooks/` may import nothing from `scripts/` (`_deps` r5/r6, and there is no
    # allow-list any more), so `find_script()` cannot read `_output.SCRIPTS_DIR`
    # and walks from its own `__file__` instead. That is an irreducible third
    # derivation, the same shape as the pricing table above: it cannot be merged,
    # so it is pinned by comparing the two answers rather than by a comment in each
    # file claiming they agree.
    #
    # THIS IS THE MOST DANGEROUS FUNCTION IN THE FILE TO GET WRONG.
    # `_load_scripts_module` wraps its load in `except Exception: return None`, and
    # every caller reads None as "the feature is not installed". A wrong path there
    # does not raise - it silently switches off the capability policy, the journal,
    # the ledger and the sharded-manifest read, with every gate still green. So it
    # is tested directly, not through the features that depend on it.
    #
    # `M` is `hooks/_config.py` imported by name (see the module docstring), which
    # IS "loaded by path" in the only sense that matters here: `_harness` puts
    # `hooks/` on `sys.path` and the module resolves off its own `__file__`, the
    # same value a hook process gives it.
    import _output as _out

    _fs_names = sorted(os.path.basename(_r) for _r, _p in _out.script_files())
    _fs_found = dict((_n, M.find_script(_n)) for _n in _fs_names)
    _fs_missing = sorted(_n for _n in _fs_names if _fs_found[_n] is None)
    check("fs1 the hooks-side resolver finds EVERY basename `_output.script_files()`"
          " knows about - %d of them, and the list is the check: a resolver that "
          "narrowed to nothing would report no disagreement at all: %r"
          % (len(_fs_names), _fs_missing),
          _fs_names and not _fs_missing)
    _fs_wrong = sorted(_n for _n in _fs_names
                       if _fs_found[_n] is not None
                       and os.path.realpath(_fs_found[_n])
                       != os.path.realpath(dict((os.path.basename(_r), _p)
                                                for _r, _p in _out.script_files())[_n]))
    check("fs2 ...and resolves each one to the SAME FILE the scripts-side walk "
          "does, compared by realpath because the hooks side reaches it through "
          "`..`: %r" % (_fs_wrong,), not _fs_wrong)
    check("fs3 a basename that is not there returns None rather than a plausible "
          "path - `_load_scripts_module` turns any answer into a module or into "
          "None, so a confident wrong path is the one failure it cannot report",
          M.find_script("no-such-script-xyz.py") is None)
    # The recursion. `ui/` holds the report's CSS and script parts one directory
    # was written, so fs4 asked about the WALK through a non-`.py`; fs4b now asks the
    # question that was actually meant, because the four files this hook reaches have
    # since been filed under domains and a `.py` at depth is no longer hypothetical.
    # Both are kept: fs4 fails if the walk stops descending at all, fs4b if it
    # descends but the resolved path is wrong, and those are different defects.
    _fs_deep = M.find_script("shell.css")
    check("fs4 the walk is RECURSIVE - it reaches scripts/ui/report-css/shell.css, "
          "the property a `.py` filed one directory down depends on. Without it "
          "that file comes back None and reads as 'not installed': %r" % (_fs_deep,),
          _fs_deep is not None and os.path.isfile(_fs_deep)
          and os.path.basename(os.path.dirname(_fs_deep)) == "report-css")
    # THE FOUR THIS FILE ACTUALLY LOADS, and each one is now at depth. A flat
    # resolver returns None for all four, `_load_scripts_module` turns that into
    # None, and the capability policy, the journal, the ledger and the lock switch
    # themselves off with every gate still green. The expected DIRECTORY is spelled
    # out rather than derived: reading it back off the same walk would let a
    # resolver that has gone wrong agree with itself.
    _fs_domains = {"_policy.py": "governance", "audit-journal.py": "governance",
                   "audit-lock.py": "governance", "usage_ledger.py": "usage"}
    _fs_landed = dict((_n, M.find_script(_n)) for _n in sorted(_fs_domains))
    _fs_bad = sorted(_n for _n, _d in _fs_domains.items()
                     if _fs_landed[_n] is None
                     or not os.path.isfile(_fs_landed[_n])
                     or os.path.basename(os.path.dirname(_fs_landed[_n])) != _d)
    check("fs4b ...and every module `_load_scripts_module` loads is found IN ITS "
          "DOMAIN - _policy/audit-journal/audit-lock under governance/, "
          "usage_ledger under usage/. All four are at depth, so this is the case "
          "that goes red if the resolver is ever flattened again: %r" % (_fs_bad,),
          len(_fs_domains) == 4 and not _fs_bad)
    # The load is lazy now (k11), so this asks the accessor rather than reading a
    # module global - but it is the same claim, and it is the one that matters: a
    # resolver that quietly returns None is indistinguishable from `policy` never
    # having shipped, and every caller downstream reads that as "allow".
    check("fs5 `_load_scripts_module` really goes through it: the policy module "
          "resolves through the accessor, which is the fail-open that would "
          "otherwise be indistinguishable from `policy` never having shipped",
          M.policy_mod() is not None)

    tmp = Path(_harness.fixture_root("config-selftest-"))

    # --- sk: the free-file slot's key and the record inside it -----------------
    sk_main = {"session_id": "sk-sess"}
    sk_a = {"session_id": "sk-sess", "agent_id": "exec-aaaa"}
    sk_b = {"session_id": "sk-sess", "agent_id": "exec-bbbb"}
    sk_long = {"session_id": "s" * 200, "agent_id": "a" * 200}
    sk_long_b = {"session_id": "s" * 200, "agent_id": "b" + "a" * 199}
    check("sk1 the main loop keeps the plain session key",
          M.slot_key(sk_main) == "sk-sess" and M.slot_key({}) == "no-session",
          repr((M.slot_key(sk_main), M.slot_key({}))))
    check("sk2 a dispatched agent's key is the session's plus the agent, apart "
          "from the main loop's and from another agent's",
          len(set([M.slot_key(sk_main), M.slot_key(sk_a), M.slot_key(sk_b)])) == 3
          and M.slot_key(sk_a).startswith("sk-sess")
          and "exec-aaaa" in M.slot_key(sk_a),
          repr([M.slot_key(d) for d in (sk_main, sk_a, sk_b)]))
    sk_paths = set(M._slot_path("/x", M.slot_key(d)).name
                   for d in (sk_long, sk_long_b, sk_main))
    check("sk3 the key stays inside the slot name's bound without folding two "
          "long-named agents of one session onto one slot",
          len(M.slot_key(sk_long)) <= M._SLOT_ID_MAX and len(sk_paths) == 3,
          repr(sorted(sk_paths)))
    sk_dir = Path(tempfile.mkdtemp(prefix="sk-slot-", dir=str(tmp)))
    sk_took = M.take_trivial_slot(sk_dir, M.slot_key(sk_a), ["src/x.py"],
                                  owner=M.slot_owner_of(sk_a))
    sk_rec = M.slot_owner(sk_dir, M.slot_key(sk_a))
    check("sk4 the slot records who took it and when",
          sk_took is True and sk_rec["agent"] == "exec-aaaa"
          and isinstance(sk_rec["at"], str) and sk_rec["at"][:2] == "20",
          repr(sk_rec))
    check("sk5 a slot taken with no owner, or absent, answers an unrecorded "
          "spender rather than a made-up one",
          M.slot_owner(sk_dir, "never-taken") == {"agent": None, "at": None}
          and M.take_trivial_slot(sk_dir, "plain", ["src/y.py"]) is True
          and M.slot_owner(sk_dir, "plain") == {"agent": None, "at": None},
          repr(M.slot_owner(sk_dir, "plain")))
    sk_key = M.slot_key(sk_a)
    sk_before = M.trivial_slot_confirmed(sk_dir, sk_key, "src/x.py")
    sk_other = M.confirm_trivial_slot(sk_dir, sk_key, "src/other.py")
    sk_still = M.trivial_slot_confirmed(sk_dir, sk_key, "src/other.py")
    sk_conf = [M.confirm_trivial_slot(sk_dir, sk_key, "src/x.py")
               for _ in range(2)]
    check("sk6 a take is unconfirmed until confirmed; confirming a file the "
          "slot does not name writes nothing; confirming its own file keeps "
          "the files and the owner, and twice is still once",
          sk_before is False and sk_other is False and sk_still is False
          and sk_conf == [True, True]
          and M.trivial_slot_confirmed(sk_dir, sk_key, "src/x.py") is True
          and M.trivial_slot(sk_dir, sk_key) == ["src/x.py"]
          and M.slot_owner(sk_dir, sk_key)["agent"] == "exec-aaaa"
          and json.loads(_text(M._slot_path(sk_dir, sk_key)))["confirmed"]
          == ["src/x.py"],
          repr([sk_before, sk_other, sk_still, sk_conf,
                _text(M._slot_path(sk_dir, sk_key))]))
    check("sk7 a take made confirmed (a Post that found the slot free) is "
          "confirmed for its file and no other; an absent slot confirms nothing",
          M.take_trivial_slot(sk_dir, "post", ["src/p.py"], confirmed=True)
          is True
          and M.trivial_slot_confirmed(sk_dir, "post", "src/p.py") is True
          and M.trivial_slot_confirmed(sk_dir, "post", "src/q.py") is False
          and M.confirm_trivial_slot(sk_dir, "absent", "src/p.py") is False
          and M.trivial_slot_confirmed(sk_dir, "absent", "src/p.py") is False,
          _text(M._slot_path(sk_dir, "post")))
    sk_repo = Path(tempfile.mkdtemp(prefix="sk-head-", dir=str(tmp)))
    (sk_repo / "src").mkdir()
    for sk_name in ("same.py", "mod.py", "a[b].py", "ab.py"):
        (sk_repo / "src" / sk_name).write_text("A = 1\n", encoding="utf-8")
    _harness.git(sk_repo, "init", "-q")
    _harness.git(sk_repo, "add", "-A")
    _harness.git(sk_repo, "commit", "-q", "-m", "fixture")
    (sk_repo / "src" / "mod.py").write_text("A = 2\n", encoding="utf-8")
    (sk_repo / "src" / "new.py").write_text("A = 2\n", encoding="utf-8")
    (sk_repo / "src" / "ab.py").write_text("A = 2\n", encoding="utf-8")
    sk_head = [M.file_differs_from_head(sk_repo, r) for r in (
        "src/same.py", "src/mod.py", "src/new.py", "src/a[b].py")]
    check("sk8 file_differs_from_head: committed and untouched is False, "
          "modified or untracked is True, and a name holding `[` is that one "
          "file - not a pattern matching its changed neighbour src/ab.py",
          sk_head == [False, True, True, False], repr(sk_head))
    check("sk9 ...and where git cannot answer (no repository) it is False, "
          "the reading that grades rather than waves through",
          M.file_differs_from_head(sk_dir, "src/x.py") is False)

    # (a) absent config → pure defaults, no error marker
    cfg = M.load(tmp)
    check("a1 absent config -> defaults, no _configError",
          cfg.get("trivialLineThreshold") == 80 and "_configError" not in cfg,
          repr(cfg.get("_configError")))

    # (b) valid override merges one level deep, keeps un-overridden siblings
    cdir = tmp / ".claude"
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / "audit.config.json").write_text(
        json.dumps({"trivialLineThreshold": 40,
                    "guardEdits": {"tokenVars": ["jwt"]}}),
        encoding="utf-8")
    cfg = M.load(tmp)
    check("b1 override merges",
          cfg["trivialLineThreshold"] == 40
          and cfg["guardEdits"]["tokenVars"] == ["jwt"]
          and cfg["guardEdits"]["customRules"] == []
          and "_configError" not in cfg)

    # (b2) the usage block merges per-key, and a partial `pricing` override keeps
    # the shipped rows for every model it doesn't mention
    (cdir / "audit.config.json").write_text(
        json.dumps({"usage": {"showCost": False,
                              "pricing": {"claude-opus-5": {"in": 9.0, "out": 9.0}}}}),
        encoding="utf-8")
    cfg = M.load(tmp)
    u = M.usage_cfg(cfg)
    check("b2 usage merges without dropping siblings",
          u["showCost"] is False and u["enabled"] is True
          and u["pricing"]["claude-opus-5"]["in"] == 9.0
          and u["pricing"]["claude-haiku-4-5"]["in"] == 1.0)
    check("b3 ledger_dir is repo-relative and outside stateDir",
          str(M.ledger_dir(tmp, cfg)).endswith(".claude/usage".replace("/", os.sep)))
    check("b3b usage.shareInJournal defaults on and an override is merged in",
          M.usage_cfg({})["shareInJournal"] is True
          and M.usage_cfg({"usage": {"shareInJournal": False}})["shareInJournal"]
          is False)
    check("b4 usage_enabled defaults true", M.usage_enabled({}) is True)
    check("b5 usage_enabled honours an explicit false",
          M.usage_enabled({"usage": {"enabled": False}}) is False)

    # (c) malformed JSON → defaults + _configError (NOT silent)
    (cdir / "audit.config.json").write_text("{not json", encoding="utf-8")
    cfg = M.load(tmp)
    check("c1 malformed -> defaults + _configError",
          cfg["trivialLineThreshold"] == 80 and bool(cfg.get("_configError")))

    # (d) non-object root → defaults + _configError
    (cdir / "audit.config.json").write_text('["array"]', encoding="utf-8")
    cfg = M.load(tmp)
    check("d1 non-object root -> _configError", bool(cfg.get("_configError")))

    # (e) no aliasing: mutating a loaded cfg never corrupts DEFAULTS
    (cdir / "audit.config.json").unlink()
    cfg = M.load(tmp)
    cfg["exemptGlobs"].append("MUTATED")
    cfg["guardEdits"]["tokenVars"].append("MUTATED")
    cfg["tddReminder"]["sourceGlobs"].append("MUTATED")
    cfg["usage"]["pricing"]["claude-opus-5"]["in"] = 999.0
    check("e0 usage_cfg() does not alias DEFAULTS",
          M.DEFAULTS["usage"]["pricing"]["claude-opus-5"]["in"] == 5.0
          and M.usage_cfg({})["pricing"]["claude-opus-5"]["in"] == 5.0)
    check("e1 loaded cfg does not alias DEFAULTS",
          "MUTATED" not in M.DEFAULTS["exemptGlobs"]
          and "MUTATED" not in M.DEFAULTS["guardEdits"]["tokenVars"]
          and "MUTATED" not in M.DEFAULTS["tddReminder"]["sourceGlobs"])
    tr = M.tdd_reminder({})
    tr["testGlobs"].append("MUTATED")
    check("e2 tdd_reminder() does not alias DEFAULTS",
          "MUTATED" not in M.DEFAULTS["tddReminder"]["testGlobs"])

    # (f) manifest_state + plan_gate_mode — the evidence the plan gate grades on.
    import shutil
    tmp_f = Path(tempfile.mkdtemp(prefix="config-selftest-state-"))
    try:
        rel = "docs/audit/audit-plan.json"

        def write_manifest(obj, sharded=False):
            d = tmp_f / "docs" / "audit"
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)
            if not sharded:
                (d / "audit-plan.json").write_text(json.dumps(obj), encoding="utf-8")
                return
            # index carries stubs with NO status; the shard bodies hold the truth
            idx = {"meta": {"version": 3}, "phases": []}
            (d / "phases").mkdir(exist_ok=True)
            for ph in obj["phases"]:
                idx["phases"].append({"id": ph["id"], "title": ph.get("title", ""),
                                      "shard": "phases/%s.json" % ph["id"]})
                (d / "phases" / ("%s.json" % ph["id"])).write_text(
                    json.dumps(ph), encoding="utf-8")
            (d / "audit-plan.json").write_text(json.dumps(idx), encoding="utf-8")

        st = M.manifest_state(tmp_f, rel)
        check("f1 no manifest -> exists False, phaseRunning False, no phase "
              "to name",
              st == {"exists": False, "hasPhases": False, "phaseRunning": False,
                     "runningPhase": None, "staleClosedPhase": None,
                     "signoffDuePhase": None,
                     "signoffDueStatus": None}, repr(st))
        check("f2 no manifest -> observe", M.plan_gate_mode({}, st) == "observe")
        check("f2b ...on the no-manifest step",
              M.plan_gate_step({}, st) == "no-manifest")

        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "done", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("f3 manifest with nothing running -> exists, not running, no "
              "phase to name",
              st == {"exists": True, "hasPhases": True, "phaseRunning": False,
                     "runningPhase": None, "staleClosedPhase": None,
                     "signoffDuePhase": None,
                     "signoffDueStatus": None}, repr(st))
        check("f4 manifest holding phases, nothing running -> deny, on the "
              "step that names it: an edit past the free file waits for a "
              "phase to start",
              M.plan_gate_mode({}, st) == "deny"
              and M.plan_gate_step({}, st) == "nothing-running",
              repr((M.plan_gate_mode({}, st), M.plan_gate_step({}, st))))

        # A crash while reading a later phase must relax the gate, never invent a
        # denial: the half-built state used to carry hasPhases without a verdict
        # on running, which is the deny rung. The seam is the loader, so a phase
        # the real module would accept can be made to raise.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "done", "tasks": []},
            {"id": "P2", "title": "q", "status": "pending", "tasks": []}]})

        class _Seam(object):
            TERMINAL = ("done",)

            @staticmethod
            def effective_phase_status(phase):
                return phase.get("status")

            @staticmethod
            def signoff_due(phase):
                return False

            @staticmethod
            def phase_running(phase):
                if phase.get("id") == "P2":
                    raise ValueError("malformed phase")
                return False

        _real_loader = M._load_scripts_module
        M._load_scripts_module = lambda *_a, **_k: _Seam
        try:
            st_boom = M.manifest_state(tmp_f, rel)
            # deny twin: the same plan, nothing raising, still answers deny.
            _Seam.phase_running = staticmethod(lambda phase: False)
            st_ok = M.manifest_state(tmp_f, rel)
        finally:
            M._load_scripts_module = _real_loader
        check("a phase after the first that raises while the plan state is "
              "read leaves the gate at the least aggressive tier the plan "
              "supports, never deny (f4e state %r)" % (st_boom,),
              st_boom["exists"] is True and st_boom["hasPhases"] is False
              and st_boom["phaseRunning"] is False
              and M.plan_gate_mode({}, st_boom) == "warn"
              and M.plan_gate_step({}, st_boom) == "no-phase")
        check("f4f SECOND DIRECTION: the same well-formed plan with nothing "
              "running still answers deny on the nothing-running step: %r"
              % (st_ok,),
              st_ok["hasPhases"] is True
              and M.plan_gate_mode({}, st_ok) == "deny"
              and M.plan_gate_step({}, st_ok) == "nothing-running")

        write_manifest({"meta": {"version": 2}, "phases": []})
        st = M.manifest_state(tmp_f, rel)
        check("f4b a manifest holding NO phase says so, and keeps the warn "
              "tier it had: %r" % (st,),
              st["exists"] is True and st["hasPhases"] is False
              and M.plan_gate_mode({}, st) == "warn"
              and M.plan_gate_step({}, st) == "no-phase")
        check("f4c a hand-built state without `hasPhases` reads as holding "
              "none - the less aggressive reading, so an older caller keeps "
              "its tier",
              M.plan_gate_mode({}, {"exists": True}) == "warn")
        check("f4d every ladder step resolves to a tier the knob can pin, and "
              "the steps are distinct",
              all(t in M.PLAN_GATE_TIERS for _s, t in M.PLAN_GATE_LADDER)
              and len(set(s_ for s_, _t in M.PLAN_GATE_LADDER))
              == len(M.PLAN_GATE_LADDER), repr(M.PLAN_GATE_LADDER))

        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "pending"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("f5 in_progress phase -> phaseRunning", st["phaseRunning"] is True)
        check("f5b ...and the state NAMES the phase, so a denial can say which "
              "plan is holding the pen", st["runningPhase"] == "P1",
              repr(st))
        check("f6 manifest + running phase -> deny", M.plan_gate_mode({}, st) == "deny")
        check("f6b ...on the phase-running step, not the no-phase one",
              M.plan_gate_step({}, st) == "phase-running")

        # A task running under a phase that is not still counts as executing a plan.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "pending", "tasks": [
                {"id": "P1.1", "title": "t", "status": "in_progress"}]}]})
        check("f7 in_progress TASK under a pending phase counts as running",
              M.manifest_state(tmp_f, rel)["phaseRunning"] is True)
        check("f7b ...and the task's OWNER phase is the one named",
              M.manifest_state(tmp_f, rel)["runningPhase"] == "P1")

        # The sharded trap: the index stub has no status, so a raw read sees None.
        write_manifest({"phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "in_progress"}]}]}, sharded=True)
        idx_raw = json.loads((tmp_f / "docs" / "audit" / "audit-plan.json")
                             .read_text(encoding="utf-8"))
        check("f8 the sharded index really does hide status (guards the next case)",
              idx_raw["phases"][0].get("status") is None)
        check("f9 sharded layout: a running phase is still detected "
              "(assembled read, not the index)",
              M.manifest_state(tmp_f, rel)["phaseRunning"] is True)

        # A phase that merged but whose `status` never caught up (the close
        # writes `mergedAt`, never `status`) is not running, whatever `status`
        # says -- and the state names it so a caller can explain the gap.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress",
             "mergedAt": "2026-01-01T00:00:00Z", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("f9b a merged phase stuck at in_progress is NOT phaseRunning",
              st["phaseRunning"] is False and st["runningPhase"] is None,
              repr(st))
        check("f9c ...and the state names it as the stale one",
              st["staleClosedPhase"] == "P1", repr(st))
        check("f9d ...which resolves to the nothing-running step, not the "
              "phase-running one a stale in_progress status would have held "
              "it at for ever",
              M.plan_gate_step({}, st) == "nothing-running")

        # A PHASE ONLY AWAITING SIGN-OFF IS NOT RUNNING (an operator decision):
        # every task terminal and no review verdict held this repository's own gate
        # in deny across releases, with nothing left to edit.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"},
                {"id": "P1.2", "title": "u", "status": "cancelled"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("sg1 an in_progress phase whose every task is terminal and whose sign-off "
              "is not recorded is NOT phaseRunning, and is named as sign-off due: %r"
              % (st,),
              st["phaseRunning"] is False and st.get("signoffDuePhase") == "P1")
        check("sg2 ...so the step is nothing-running, not the phase-running "
              "one it held for ever",
              M.plan_gate_step({}, st) == "nothing-running")
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": []}]})
        check("sg3 SECOND DIRECTION: a phase just started, with no task yet, IS running "
              "- it has everything left to do",
              M.manifest_state(tmp_f, rel)["phaseRunning"] is True)
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]},
            {"id": "P2", "title": "q", "status": "in_progress", "tasks": [
                {"id": "P2.1", "title": "t", "status": "pending"}]}]})
        st = M.manifest_state(tmp_f, rel)
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "pending", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]},
            {"id": "P2", "title": "q", "status": "in_progress", "tasks": [
                {"id": "P2.1", "title": "t", "status": "done"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("sg5 of two phases awaiting sign-off the one stored in_progress is named "
              "first, with the status it is stored at - that is the phase a reader "
              "sees in progress and needs explained: %r" % (st,),
              st["signoffDuePhase"] == "P2" and st["signoffDueStatus"] == "in_progress")
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "pending", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("sg6 ...and with only a pending one it is still named, carrying `pending` "
              "- the caller must not assume in_progress: %r" % (st,),
              st["signoffDuePhase"] == "P1" and st["signoffDueStatus"] == "pending")
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]},
            {"id": "P2", "title": "q", "status": "in_progress", "tasks": [
                {"id": "P2.1", "title": "t", "status": "pending"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("sg4 ...and a sign-off-due phase beside a running one does not hide it: "
              "the running one is found and named: %r" % (st,),
              st["phaseRunning"] is True and st["runningPhase"] == "P2")

        # CONTROL, in the same manifest: a merged-and-stale phase sits beside a
        # phase that is genuinely running, and the genuinely running one is
        # still the one found and named.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress",
             "mergedAt": "2026-01-01T00:00:00Z", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]},
            {"id": "P2", "title": "q", "status": "in_progress", "tasks": [
                {"id": "P2.1", "title": "t", "status": "pending"}]}]})
        st = M.manifest_state(tmp_f, rel)
        check("f9e CONTROL an ordinary running phase beside a stale merged one "
              "is still found and named",
              st["phaseRunning"] is True and st["runningPhase"] == "P2",
              repr(st))
        check("f9f ...and the stale one is still named too, so a reader gets "
              "both facts",
              st["staleClosedPhase"] == "P1", repr(st))

        # SECOND-DIRECTION CASE: a phase that merged and DID get its status
        # flipped is not reported as stale -- the field naming a real gap must
        # not fire on the phase that closed correctly.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "done",
             "mergedAt": "2026-01-01T00:00:00Z", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]}]})
        check("f9g a merged phase whose status DID flip to done is not stale",
              M.manifest_state(tmp_f, rel)["staleClosedPhase"] is None)
        # A phase signed off and merged before the verbs stored the derived status
        # is done by derivation with `in_progress` still stored - a correct close,
        # which must not be reported as the gap.
        write_manifest({"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "p", "status": "in_progress",
             "branch": "audit/p1", "review": {"status": "passed"},
             "mergedAt": "2026-01-01T00:00:00Z", "tasks": [
                {"id": "P1.1", "title": "t", "status": "done"}]}]})
        check("f9h a merged phase SIGNED OFF by the verb (stored status untouched) "
              "is not stale - it is done by derivation",
              M.manifest_state(tmp_f, rel)["staleClosedPhase"] is None,
              repr(M.manifest_state(tmp_f, rel)))

        # enforce overrides every tier, including the one with no evidence at all.
        shutil.rmtree(tmp_f / "docs")
        st = M.manifest_state(tmp_f, rel)
        check("f10 enforce:true denies even with no manifest",
              M.plan_gate_mode({"enforce": True}, st) == "deny")
        check("f11 enforce:false is the graded default",
              M.plan_gate_mode({"enforce": False}, st) == "observe")
        check("f12 a non-bool enforce is ignored rather than trusted",
              M.plan_gate_mode({"enforce": "yes"}, st) == "observe")
        check("f13 enforce defaults to false", M.DEFAULTS["enforce"] is False)

        # --- the test-file exemption knows more than one language ------------
        # Found by running the pipeline end to end in a sandbox Python project:
        # the exemption exists so red-first TDD stays frictionless, and it only
        # recognised the JavaScript spelling — so the first act of a red-first
        # fix, writing the failing test, was DENIED for Python and Go.
        _eg = M.DEFAULTS["exemptGlobs"]
        for _rel, _why in (("tests/test_cart.py", "python, unittest/pytest default"),
                           ("tests/cart_test.py", "python suffix form"),
                           ("pkg/cart_test.go", "go - required by the toolchain"),
                           ("spec/cart_spec.rb", "ruby rspec"),
                           ("test/cart_test.exs", "elixir"),
                           ("src/cart.test.js", "js"),
                           ("src/cart.spec.ts", "ts")):
            check("x1 %s is exempt (%s)" % (_rel, _why), M.matches_exempt(_rel, _eg))
        # The exemption is for TEST FILES, not for anything with "test" in the name.
        # A wider glob here would quietly hand every file a bypass.
        for _rel in ("src/cart.py", "src/testimonials.py", "src/contest.py",
                     "src/protest_handler.go", "src/latest.py"):
            check("x2 %s is NOT exempt - 'test' inside a word is not a test file"
                  % _rel, not M.matches_exempt(_rel, _eg))

        # Never raises, and degrades to the least aggressive verdict.
        check("f14 manifest_state on garbage input still returns the safe shape",
              M.manifest_state(None, None) == {"exists": False,
                                             "hasPhases": False,
                                             "phaseRunning": False,
                                             "runningPhase": None,
                                             "staleClosedPhase": None,
                                             "signoffDuePhase": None,
                     "signoffDueStatus": None})
        check("f15 plan_gate_mode on garbage input degrades to observe",
              M.plan_gate_mode(None, None) == "observe"
              and M.plan_gate_step(None, None) == "no-manifest")

        # --- planGate: pin a tier by hand (v0.34 B1) --------------------------
        # `planGate` set = that tier, whatever the evidence; absent = the graded
        # ladder above, unchanged. It beats the legacy `enforce` when both are
        # set, and a typo fails OPEN to the ladder rather than to deny.
        _none = {"exists": False, "phaseRunning": False}
        _running = {"exists": True, "phaseRunning": True}
        check("f16 planGate: 'deny' pins deny with no evidence at all",
              M.plan_gate_mode({"planGate": "deny"}, _none) == "deny")
        check("f17 planGate: 'observe' pins observe even while a phase runs - "
              "the one setting that LOWERS the gate below its evidence",
              M.plan_gate_mode({"planGate": "observe"}, _running) == "observe")
        check("f18 planGate: 'ask' is a tier of its own",
              M.plan_gate_mode({"planGate": "ask"}, _none) == "ask"
              and M.plan_gate_mode({"planGate": "ask"}, _running) == "ask")
        check("f19 planGate: 'warn' pins warn",
              M.plan_gate_mode({"planGate": "warn"}, _running) == "warn")
        _np = {"exists": True, "hasPhases": True, "phaseRunning": False}
        check("f19b planGate pinned to warn or observe keeps that tier on the "
              "nothing-running step, and the step reports the pin",
              M.plan_gate_mode({"planGate": "warn"}, _np) == "warn"
              and M.plan_gate_mode({"planGate": "observe"}, _np) == "observe"
              and M.plan_gate_step({"planGate": "warn"}, _np) == "planGate"
              and M.plan_gate_step({"enforce": True}, _np) == "enforce")
        _causes = dict(
            (name, M.plan_gate_cause(c, st_, "m.json")) for name, c, st_ in (
                ("pin", {"planGate": "deny"}, _np),
                ("enforce", {"enforce": True}, _np),
                ("nothing", {}, _np),
                ("running", {}, {"exists": True, "hasPhases": True,
                                 "phaseRunning": True, "runningPhase": "P7"})))
        check("f19c the deny cause names the rung that put the gate there: the "
              "nothing-running one says no phase is in_progress and names no "
              "phase as running, the running one names its phase: %r"
              % (_causes,),
              "planGate is set to \"deny\"" in _causes["pin"]
              and "enforce: true" in _causes["enforce"]
              and "no phase is in_progress" in _causes["nothing"]
              and "m.json" in _causes["nothing"]
              and "is in_progress, so edits are held" not in _causes["nothing"]
              and _causes["running"].startswith("Phase P7 is in_progress")
              and len(set(_causes.values())) == 4)
        check("f20 planGate beats enforce, in both directions",
              M.plan_gate_mode({"planGate": "observe", "enforce": True},
                             _running) == "observe"
              and M.plan_gate_mode({"planGate": "deny", "enforce": False},
                                 _none) == "deny")
        check("f21 a typo'd or non-string planGate fails OPEN to the ladder",
              M.plan_gate_mode({"planGate": "denny"}, _none) == "observe"
              and M.plan_gate_mode({"planGate": 1}, _running) == "deny"
              and M.plan_gate_knob({"planGate": "denny"}) is None
              and M.plan_gate_knob(None) is None)
        check("f22 absent means graded - the default is None, not a mode",
              M.DEFAULTS.get("planGate", "MISSING") is None
              and M.plan_gate_knob({}) is None
              and M.plan_gate_knob({"planGate": "warn"}) == "warn")

        # (f23) THE CLAIM ABOUT WHAT THIS KNOB AFFECTS. The grading transplant landed in
        # `guard-bash-writes.py`, and every surface that describes the knob went on
        # saying the plan gate was the only thing affected by it - so a reader who
        # set `planGate: "observe"` could not discover that a second hook had gone
        # quiet, and a reader who set `bashWriteCheck.enabled: true` could not
        # discover that it was no longer the only key deciding. What erodes here
        # is a claim, not a mood.
        #
        # DERIVED FROM THE CALLERS, never a hand-written list - a hook that starts
        # grading on this resolver without being documented is the exact regression,
        # and a list typed here would go stale in the same way the prose did.
        _graders = sorted(
            os.path.basename(p)[:-3]
            for p in glob.glob(os.path.join(_harness.HOOKS_DIR, "*.py"))
            if os.path.basename(p) != "_config.py"
            and "plan_gate_mode(" in _text(p))
        # PER KEY, not over the schema file as a whole. Read against the whole text
        # first, and reverting one of the two sentences left this green because the
        # other still carried the names - a surface rotting behind a sibling that
        # happens to be right, which is the shape "count, do not merely find" is
        # about. Both keys publish the tier, so both owe the list.
        _props = json.loads(_text(os.path.join(
            _output.PLUGIN_ROOT, "schema", "audit-config.schema.json")))["properties"]
        _published = dict(
            [(k, _props[k]["description"]) for k in ("planGate", "enforce")]
            + [("_config key reference", M.__doc__ or "")])
        _gaps = dict(
            (surface, [h for h in _graders if h not in text])
            for surface, text in _published.items()
            if [h for h in _graders if h not in text])
        check("f23 every hook that grades on plan_gate_mode is NAMED on every "
              "surface that publishes the tier - each key a user might read, and "
              "this module's own reference for a reader of the code",
              bool(_graders) and not _gaps,
              "graders=%r gaps=%r" % (_graders, _gaps))
        # THE SECOND DIRECTION, and it is here for the mutation that satisfies f23
        # by naming every hook in the tree rather than the ones that grade. A hook
        # whose claim binds to its own evidence must NOT be listed as graded, and
        # `guard-edits` is the one to test with: it enforces the token-logging ban
        # at every tier and appears in neither surface's grading sentence.
        check("f24 ...and a hook that is not graded is not listed as one, so f23 "
              "cannot be satisfied by naming everything",
              "guard-edits" not in _graders,
              "guard-edits reads plan_gate_mode now - f23's premise moved")
    finally:
        shutil.rmtree(tmp_f, ignore_errors=True)

    # (j) the journal — where it lives, and what counts as being inside it.
    # Resolved by delegating to scripts/audit-journal.py rather than re-deriving:
    # the module that owns the format owns its location, and the guards below refuse
    # hand edits to whatever it answers.
    tmp_j = Path(tempfile.mkdtemp(prefix="config-journal-"))
    try:
        cfg_j = M._deep_merge(M.DEFAULTS, {})
        # TWO QUESTIONS ON ONE KEY, and the default answers them differently.
        # `journal_enabled` is the trail the plugin's own verbs write - on
        # unless the key says false. `journal_records_calls` is the per-call
        # recorder (journal-writes.py's rows and pre-image files) - off unless
        # the key says true. DEFAULTS therefore holds no value for the key: a
        # bool there would be merged into every config and absent could no
        # longer be told from either answer.
        check("j1 the verbs' trail is on unless journal.enabled says false, and "
              "DEFAULTS states no value for the key, so a merged config keeps "
              "absent apart from true: %r"
              % (M.DEFAULTS["journal"].get("enabled"),),
              M.journal_enabled({}) is True and M.journal_enabled(cfg_j) is True
              and M.DEFAULTS["journal"].get("enabled") is None)
        check("j2 an explicit false is honoured",
              M.journal_enabled({"journal": {"enabled": False}}) is False)
        check("j3 a non-bool is ignored rather than trusted (the `enforce` rule)",
              M.journal_enabled({"journal": {"enabled": "no"}}) is True)
        # The per-call recorder, both directions in one table: a reader that
        # always said off and one that kept the old default both fail a row.
        _jc = [({}, False), (cfg_j, False),
               ({"journal": {}}, False),
               ({"journal": {"enabled": True}}, True),
               ({"journal": {"enabled": False}}, False),
               ({"journal": {"enabled": "yes"}}, False),
               ({"journal": {"enabled": 1}}, False),
               (M._deep_merge(M.DEFAULTS, {"journal": {"enabled": True}}), True)]
        _jc_bad = [(c, want, M.journal_records_calls(c)) for c, want in _jc
                   if M.journal_records_calls(c) is not want]
        check("jrc1 an absent journal.enabled reads as OFF for the per-call "
              "recorder, a set true reads as on and a set false as off, and a "
              "non-bool is read as unset rather than trusted (wrong: %r)"
              % (_jc_bad,), not _jc_bad)
        # The recorder's three modes off the same table: unset (and a
        # non-bool, read as unset) is LIGHT, never off - a reader that kept
        # the old all-or-nothing default fails every unset row, and one that
        # took unset for full fails them too.
        _jm_want = {True: "full", False: "off"}
        _jm_bad = [(c, M.journal_call_mode(c)) for c, _w in _jc
                   if M.journal_call_mode(c) != _jm_want.get(
                       M._journal_switch(c), "light")]
        _jm_seen = sorted(set(M.journal_call_mode(c) for c, _w in _jc))
        check("jcm1 journal.enabled true records calls in full, false records "
              "none, and unset or a non-bool records the light row (wrong: "
              "%r; modes seen %r)" % (_jm_bad, _jm_seen),
              not _jm_bad and _jm_seen == ["full", "light", "off"]
              and M.journal_call_mode({}) == "light")
        # Through the loader a hook actually calls, from a file on disk: the
        # merge is where a default would have been folded in.
        _jc_proj = tmp_j / "jc2"
        (_jc_proj / ".claude").mkdir(parents=True)
        (_jc_proj / ".claude" / "audit.config.json").write_text(
            json.dumps({"journal": {"dir": None}}), encoding="utf-8")
        _jc_absent = M.load(_jc_proj)
        (_jc_proj / ".claude" / "audit.config.json").write_text(
            json.dumps({"journal": {"enabled": True}}), encoding="utf-8")
        _jc_true = M.load(_jc_proj)
        check("jrc2 loaded from disk, a config that does not set the key "
              "records no calls while the verbs' trail stays on, and one "
              "that sets it true turns both on: %r / %r"
              % (_jc_absent.get("journal"), _jc_true.get("journal")),
              M.journal_records_calls(_jc_absent) is False
              and M.journal_enabled(_jc_absent) is True
              and M.journal_records_calls(_jc_true) is True
              and M.journal_enabled(_jc_true) is True)
        import hashlib
        check("jrc3 the config pre-image digest the sweep spares is the one "
              "journal-writes names the config's slot by: sha256 of CONFIG_REL",
              M.CONFIG_PREIMAGE_DIGEST
              == hashlib.sha256(M.CONFIG_REL.encode("utf-8")).hexdigest()[:12])
        jd = M.journal_dir(tmp_j, cfg_j)
        check("j4 the journal sits beside the manifest by default",
              jd is not None and str(jd) == str(
                  tmp_j / "docs" / "audit" / "journal"), repr(jd))
        check("j5 journal.dir moves it",
              str(M.journal_dir(tmp_j, M._deep_merge(
                  M.DEFAULTS, {"journal": {"dir": "trail"}}))) == str(tmp_j / "trail"))
        check("j6 a moved manifest takes the journal with it",
              str(M.journal_dir(tmp_j, M._deep_merge(
                  M.DEFAULTS, {"manifestPath": "plan/audit.json"})))
              == str(tmp_j / "plan" / "journal"))
        check("j7 a path inside the journal is recognised, absolute or relative",
              M.in_journal(tmp_j, cfg_j, "docs/audit/journal/2026-08.a.jsonl")
              and M.in_journal(tmp_j, cfg_j,
                             str(tmp_j / "docs" / "audit" / "journal" / "x.jsonl")))
        check("j8 the manifest beside it is NOT inside it",
              not M.in_journal(tmp_j, cfg_j, "docs/audit/audit-plan.json")
              and not M.in_journal(tmp_j, cfg_j, "src/app.py"))
        check("j9 a sibling directory whose name merely starts the same is outside",
              not M.in_journal(tmp_j, cfg_j, "docs/audit/journal-notes/x.md"))
        # The guards ask THIS question, not `journal_dir`, so it has to read the
        # project's own setting rather than the default: a repo that moved its
        # journal would otherwise have the old location protected and the real one
        # wide open.
        _moved = M._deep_merge(M.DEFAULTS, {"journal": {"dir": "trail"}})
        check("j10 a moved journal is protected where it actually is",
              M.in_journal(tmp_j, _moved, "trail/2026-08.a.jsonl")
              and not M.in_journal(tmp_j, _moved,
                                 "docs/audit/journal/2026-08.a.jsonl"))
        check("j11 garbage in, False out", not M.in_journal(tmp_j, cfg_j, "")
              and not M.in_journal(None, None, None))
        # The delegation itself: this must be the journal module's answer, not a
        # second copy of the rule that can drift from it.
        _jmod = M._load_journal_lib()
        check("j12 the answer comes from audit-journal.py itself",
              _jmod is not None
              and str(jd) == _jmod.journal_dir(str(tmp_j), cfg_j))
    finally:
        shutil.rmtree(tmp_j, ignore_errors=True)

    # (k) the gate events feed (v0.34 B3): the gate's verdicts used to leave no
    # trace at all — only the bypass had a log. One compact line per verdict,
    # into logsDir (stateDir is GC territory; the journal is tamper-evidence,
    # and telemetry does not belong in a hash chain), self-trimming, never
    # raising.
    tmp_k = Path(tempfile.mkdtemp(prefix="config-gate-events-"))
    try:
        kld = tmp_k / "logs"
        M.append_gate_event(kld, {"event": "deny", "file": "src/a.ts",
                                "mode": "deny", "reason": "second file",
                                "sessionId": "sess-k"})
        kpath = kld / M.GATE_EVENTS_FILE
        try:
            klines = kpath.read_text(encoding="utf-8").splitlines()
            krow = json.loads(klines[0])
        except Exception:
            klines, krow = [], {}
        check("k1 one verdict, one compact parseable line, ts included",
              len(klines) == 1 and krow.get("event") == "deny"
              and krow.get("file") == "src/a.ts" and krow.get("mode") == "deny"
              and krow.get("sessionId") == "sess-k" and bool(krow.get("ts")),
              repr(klines[:1]))
        M.append_gate_event(kld, {"event": "warn", "invented": "nope",
                                "reason": None})
        krow2 = json.loads(kpath.read_text(encoding="utf-8").splitlines()[-1])
        check("k2 unknown keys are dropped and None values are omitted, so the "
              "row shape stays the contract's",
              set(krow2) <= {"ts", "event", "file", "mode", "reason",
                             "sessionId"} and "invented" not in krow2
              and "reason" not in krow2, repr(krow2))
        check("k3 garbage in, silence out - never a raise into a hook",
              M.append_gate_event(None, None) is None
              and M.append_gate_event(tmp_k / "logs2", "not a dict") is None)

        # A COMMAND IS NOT A FILE, and it used to be written as one:
        # `guard-secrets-read` fell back to `tool_input.command` for `file`, and a
        # command is not an ABSOLUTE path, so every reader's redactor resolved it
        # against the repo root, called it inside, and painted it verbatim. The
        # fixture is the shape that survived all of them - a home directory that
        # is not at the start of the string.
        _leaky_cmd = "cat /Users/probe-user/.ssh/id_rsa"
        M.append_gate_event(kld, {"event": "deny", "command": _leaky_cmd,
                                  "sessionId": "sess-cmd"})
        _ktext = kpath.read_text(encoding="utf-8")
        krow3 = json.loads(_ktext.splitlines()[-1])
        # Counted over the WHOLE FILE and not over the row's keys: the leak is the
        # bytes on disk, and a writer that stored the text under some other name
        # would satisfy a key-set assertion while publishing exactly as much.
        check("k3a a command is stored as facts and never as text - the command "
              "occurs 0 times in the feed, and no key of the row carries it",
              _ktext.count(_leaky_cmd) == 0
              and _ktext.count("probe-user") == 0
              and krow3.get("program") == "cat"
              and krow3.get("commandBytes") == len(_leaky_cmd)
              and "command" not in krow3 and "file" not in krow3,
              repr(krow3))
        # Against the journal's own function, the way j12 above asks `journal_dir`
        # of `_journal_io` rather than of a second expression of the same rule. A
        # digest recomputed in this file would agree with a second implementation
        # in `_config` forever, which is the one thing this case must not do.
        _jio = M._load_journal_lib()
        check("k3b ...and the facts are the JOURNAL's, not a second digest "
              "written here - same function, same three keys, same values",
              _jio is not None
              and {"program": krow3.get("program"),
                   "commandBytes": krow3.get("commandBytes"),
                   "commandSha256": krow3.get("commandSha256")}
              == _jio.command_facts(_leaky_cmd),
              repr(krow3))
        # The failure direction, which is the opposite of every other fail-open in
        # this file. A redactor that cannot run must write LESS, never fall back to
        # the text it exists to keep out.
        _saved_jl = dict(M._JOURNAL_LIB)
        try:
            M._JOURNAL_LIB["tried"] = True
            M._JOURNAL_LIB["mod"] = None
            M.append_gate_event(kld, {"event": "deny", "command": _leaky_cmd})
        finally:
            M._JOURNAL_LIB.clear()
            M._JOURNAL_LIB.update(_saved_jl)
        _ktext = kpath.read_text(encoding="utf-8")
        krow4 = json.loads(_ktext.splitlines()[-1])
        check("k3c with the redactor unreachable the command is DROPPED, not "
              "fallen back to - the row says less, and the feed still holds the "
              "text 0 times",
              _ktext.count(_leaky_cmd) == 0
              and set(krow4) == {"ts", "event"}, repr(krow4))

        # THE SAME CHANNEL ONE FIELD OVER. `file` is put through the
        # journal's redactor by every reader that paints it; `reason` sat beside
        # it unredacted while `guard-secrets-read` interpolated the payload's
        # path into the message whose first line becomes that cell. These are the
        # unit cases for the writer-side repair; the guard's own suite drives it
        # end to end.
        _away_dir = str(tmp_k / ".." / "config-gate-away")
        _away_secret = _away_dir + "/deploy/.env"
        _sent = "blocked (Rule #1): %s" % _away_secret
        _red = M.redact_paths(str(tmp_k), _sent, (_away_secret,))
        check("k3d a sentence naming a path outside the repo comes back with "
              "the journal's token in its place - the path occurs 0 times, the "
              "token once, and the sentence around it survives, which is what "
              "says the value was respelled rather than the line discarded",
              _red is not None and _red.count(_away_secret) == 0
              and _red.count("<outside-repo>") == 1
              and _red.count("blocked (Rule #1): ") == 1, repr(_red))
        # THE SECOND-DIRECTION CASE, and it reads as vacuous on purpose: a
        # redaction that always fires passes k3d and fails here. An in-repo path
        # is what an operator acts on, so it has to survive.
        _in = M.redact_paths(str(tmp_k), "blocked (Rule #1): apps/x/.env",
                             ("apps/x/.env",))
        check("k3e ...while a path INSIDE the repo is respelled to itself, so "
              "the row an operator has to act on still names the file",
              _in == "blocked (Rule #1): apps/x/.env", repr(_in))
        # k3f: the caller normalises separators on its way into the message and
        # hands the RAW payload value here, so the forward-slash twin is what has
        # to be matched. Portable both ways: a literal backslash inside a
        # directory name is legal on POSIX and is the ordinary separator on
        # windows, and neither spelling resolves inside the fixture.
        _raw_val = _away_dir + "\\weird" + "/x.env"
        _slashed = _raw_val.replace("\\", "/")
        _both = M.redact_paths(str(tmp_k), "blocked: %s" % _slashed,
                               (_raw_val,))
        check("k3f a value handed in one separator spelling still matches the "
              "text's other one - the caller normalises on the way into its "
              "message, and matching only the raw form would leak every windows "
              "path",
              _both is not None and _both.count(_slashed) == 0
              and _both == "blocked: <outside-repo>", repr((_raw_val, _both)))
        # k3g: longest first. Respelling the SHORTER value first leaves the
        # longer one unmatchable and its tail standing - a directory name under a
        # home directory is itself a person's project, so a half-redacted path is
        # a leak and not a cosmetic defect.
        _nested = M.redact_paths(str(tmp_k), "denied: %s" % _away_secret,
                                 (_away_dir, _away_secret))
        check("k3g a value that CONTAINS another is respelled whole - shortest "
              "first would substitute the parent and leave the tail of the path "
              "standing beside the token",
              _nested == "denied: <outside-repo>", repr(_nested))
        # The failure direction, the same one k3c pins for the command: a writer
        # that cannot redact must write LESS. None is the caller's signal to omit
        # the cell. And a sentence naming nothing never asks the module at all,
        # which is what keeps a fixed-sentence verdict off this path entirely.
        _saved_jl2 = dict(M._JOURNAL_LIB)
        try:
            M._JOURNAL_LIB["tried"] = True
            M._JOURNAL_LIB["mod"] = None
            _closed = M.redact_paths(str(tmp_k), _sent, (_away_secret,))
            _nothing = M.redact_paths(str(tmp_k), "fixed sentence, no path",
                                      (_away_secret,))
        finally:
            M._JOURNAL_LIB.clear()
            M._JOURNAL_LIB.update(_saved_jl2)
        check("k3h with the redactor unreachable a sentence that DOES name a "
              "value returns None - fail-closed, so the caller omits the cell "
              "instead of writing the path - while one that names none comes "
              "back unchanged, never having asked for the module",
              _closed is None and _nothing == "fixed sentence, no path",
              repr((_closed, _nothing)))
        # The self-trim, deterministically: an already-oversized feed is
        # rewritten down to the newest ~400 lines by the very next append,
        # and that append's own row survives the rewrite as the newest line.
        big_line = json.dumps({"ts": "t", "event": "observe",
                               "file": "y" * 180})
        with open(kpath, "w", encoding="utf-8") as fh:
            fh.write((big_line + "\n") * 3000)          # ~650KB, over the cap
        check("k4a (fixture guard) the constructed feed really is over the cap",
              kpath.stat().st_size > M._GATE_EVENTS_MAX_BYTES)
        M.append_gate_event(kld, {"event": "deny", "file": "newest.ts"})
        klines = kpath.read_text(encoding="utf-8").splitlines()
        check("k4 past ~512KB the feed trims itself to the newest ~400 lines, "
              "and the newest row survives the rewrite",
              len(klines) == M._GATE_EVENTS_KEEP_LINES
              and kpath.stat().st_size < M._GATE_EVENTS_MAX_BYTES
              and json.loads(klines[-1]).get("file") == "newest.ts",
              repr((len(klines), kpath.stat().st_size)))

        # The temp file the trim goes through. The trim rewrites a file every
        # hook process shares, and one Edit tool call fans out to SEVEN hook
        # processes, so a fixed `path + ".tmp"` is two of them opening,
        # truncating and os.replace-ing the same file. Measured at 12-way
        # concurrency against this very feed: 1773 corrupt reads out of 4800
        # with the fixed name, 0 through atomic_write_text. k4 above cannot see
        # any of that - BOTH shapes rewrite the feed when nothing else is
        # running - so these cases judge the temp NAME instead, and what
        # happens when that one name is already someone else's.
        def overfill():
            with open(kpath, "w", encoding="utf-8") as fh:
                fh.write((big_line + "\n") * 3000)

        handed_over = []
        _real_replace = os.replace

        def _spy_replace(src, dst):
            handed_over.append(str(src))
            return _real_replace(src, dst)

        os.replace = _spy_replace
        try:
            overfill()
            M.append_gate_event(kld, {"event": "deny", "file": "trim-1.ts"})
            overfill()
            M.append_gate_event(kld, {"event": "deny", "file": "trim-2.ts"})
        finally:
            os.replace = _real_replace
        check("k5 two trims hand os.replace two DIFFERENT temp names, neither "
              "of them the colliding `path + \".tmp\"`, and both inside the "
              "feed's OWN directory - os.replace is atomic only within one "
              "filesystem, so a system-temp file would not be a swap at all",
              len(handed_over) == 2 and len(set(handed_over)) == 2
              and (str(kpath) + ".tmp") not in handed_over
              and all(os.path.dirname(t) == str(kld) for t in handed_over),
              repr(handed_over))
        check("k6 and neither trim leaves a temp file behind",
              [p.name for p in kld.iterdir() if p.name.endswith(".tmp")] == [])
        # What "another process already owns that name" looks like from in here.
        os.mkdir(str(kpath) + ".tmp")
        overfill()
        M.append_gate_event(kld, {"event": "deny", "file": "collide.ts"})
        klines = kpath.read_text(encoding="utf-8").splitlines()
        check("k7 the trim still lands when `path + \".tmp\"` is occupied - the "
              "naive writer opens that one fixed name, raises, and the "
              "fail-open except swallows the trim, so the feed grows without "
              "bound and nothing says so",
              len(klines) == M._GATE_EVENTS_KEEP_LINES
              and json.loads(klines[-1]).get("file") == "collide.ts",
              repr(len(klines)))
        os.rmdir(str(kpath) + ".tmp")   # so k9 below can judge ANY *.tmp left

        # The helper's own contract, both directions. It RAISES on failure -
        # a writer that returns quietly is how a caller reports success over a
        # file it never wrote...
        adir = tmp_k / "atomic"
        adir.mkdir()
        blocked = adir / "target"
        blocked.mkdir()                 # a DIRECTORY where the write must land
        raised = False
        try:
            M.atomic_write_text(blocked, "x")
        except Exception:
            raised = True
        check("k8 atomic_write_text raises on a failed write instead of "
              "reporting silence, and still leaves no temp file behind",
              raised and sorted(p.name for p in adir.iterdir()) == ["target"],
              repr((raised, sorted(p.name for p in adir.iterdir()))))
        # ...and that raise stops at append_gate_event, which is the fail-open
        # boundary. This is the case for the OTHER mutation: it goes red the day
        # the helper's failure is allowed to propagate into a blocking hook.
        def _exploding_replace(src, dst):
            raise IOError("no space left on device")

        os.replace = _exploding_replace
        try:
            overfill()
            hook_raised = False
            try:
                M.append_gate_event(kld, {"event": "deny", "file": "boom.ts"})
            except Exception:
                hook_raised = True
        finally:
            os.replace = _real_replace
        check("k9 a trim that cannot be swapped into place is silence, not a "
              "raise into the hook - the feed is telemetry, and blocking real "
              "work over a lost telemetry row is the worse failure",
              not hook_raised
              and [p.name for p in kld.iterdir()
                   if p.name.endswith(".tmp")] == [],
              repr(sorted(p.name for p in kld.iterdir())))

        # The helper imports no `tempfile` at all: every hook imports THIS
        # module on every tool call, and one Edit starts seven of them. Measured
        # cold on 3.14 when the import was moved out of module scope: 18.2ms to
        # import _config, 23.1ms with `import tempfile` at module scope. Every
        # Bash call's Pre now writes through the helper, so it builds its own
        # unique name instead. A subprocess is the only way to ask: this
        # selftest imported tempfile at its own top.
        # `Path(__file__).resolve().parent` meant "the directory _config.py
        # lives in" while this case sat inside _config.py. From `tests/` it
        # names `tests/`, and the child's `import _config` would fail - loud
        # here (returncode 1), but about the wrong thing. Spelled off the
        # SUBJECT's own `__file__`, which is the hooks directory wherever this
        # suite is run from.
        _probe = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r); import _config; "
             "print('tempfile' in sys.modules)"
             % str(Path(M.__file__).resolve().parent)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        check("k10 importing _config does not drag `tempfile` in - hooks that "
              "never rewrite anything pay nothing for the helper",
              _probe.returncode == 0
              and _probe.stdout.decode("utf-8", "replace").strip() == "False",
              repr(_probe.stdout[-80:]) + repr(_probe.stderr[-200:]))
        _kw = tmp_k / "k10b" / "rec.json"
        _probe_w = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r); import _config; "
             "_config.atomic_write_text(%r, 'ok'); "
             "print('tempfile' in sys.modules, open(%r).read())"
             % (str(Path(M.__file__).resolve().parent), str(_kw), str(_kw))],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        check("k10b ...nor does a WRITE through it - every Bash call's Pre "
              "writes one, so the helper pays for its unique name itself: %r"
              % (_probe_w.stdout[-80:],),
              _probe_w.returncode == 0
              and _probe_w.stdout.decode("utf-8", "replace").split()
              == ["False", "ok"],
              repr(_probe_w.stderr[-200:]))
    finally:
        shutil.rmtree(tmp_k, ignore_errors=True)

    # (k11) the same question as k10, asked of the heaviest passenger `_config`
    # ever carried. `_config` used to load `_policy.py` at MODULE scope purely to
    # copy its DEFAULTS into this file's own dict; loading it executes the whole
    # scripts-side module, whose pinned path preamble imports `_output`, which
    # imports `ast`. Every hook paid for it - measured at ~9 ms of the ~33 ms a
    # typical hook costs - and exactly one hook consults a policy, on a matcher
    # (Skill|Task|Agent|mcp__.*) that can never coincide with an edit or a shell
    # call. `ast` is a BUILD-TIME dependency: it is there for the house-style
    # lints, which no hook runs.
    #
    # The probe names both leaks rather than asserting one, because they arrive
    # together and the message has to say WHICH came back. Counted, not found:
    # an empty list is the only pass, so a second passenger added later fails
    # here by name instead of hiding behind the first.
    _leak = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r); import _config; "
         "print(','.join(m for m in ('ast', '_output') if m in sys.modules))"
         % str(Path(M.__file__).resolve().parent)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    check("k11 importing _config does not execute the scripts-side policy module "
          "- no `ast`, no `_output`, on the hot path of every hook",
          _leak.returncode == 0
          and _leak.stdout.decode("utf-8", "replace").strip() == "",
          repr(_leak.stdout[-120:]) + repr(_leak.stderr[-200:]))

    # (p) the capability policy — the block itself lives in scripts/_policy.py and
    # is exercised there; what this file owns is the delegation and the one piece of
    # evidence a hook cannot get from the config alone: which areas are active.
    tmp_p = Path(tempfile.mkdtemp(prefix="config-policy-"))
    try:
        _pol = M.policy_mod()
        check("p1 the policy engine ships and is reachable from the hooks",
              _pol is not None)
        # p2 used to read `M.DEFAULTS.get("policy") == _pol.DEFAULTS`, back when
        # this file copied the engine's block into its own defaults at import. The
        # copy is gone (k11 says why), so the claim it was making has to be made
        # against the thing that always owned it: `policy_cfg` fills every kind in
        # from the ENGINE's defaults, so a project that names one kind still gets
        # the others. Same guarantee, asserted where it actually lives - and the
        # engine's block is now reachable ONLY through the accessor, which is the
        # property the second half pins.
        check("p2 the engine's own block is what fills an unnamed kind - one "
              "statement of what ships inert, and DEFAULTS no longer copies it",
              _pol is not None
              and M.policy_cfg({})["skills"] == _pol.DEFAULTS["skills"]
              and "policy" not in M.DEFAULTS)
        check("p3 the shipped default is inert, so the guard hook returns before "
              "it reads anything",
              _pol is not None and not _pol.is_active(M.policy_cfg({})))
        check("p4 a project's block merges through the engine, not by hand",
              M.policy_cfg({"policy": {"skills": {"default": "deny"}}})["skills"]
              == {"default": "deny", "allow": [], "deny": [], "areas": {}})
        # p5 asked whether `load()` handed out a policy block aliasing DEFAULTS.
        # `load()` no longer emits one at all, so the aliasing question moved to
        # the only place a caller can still reach the engine's dict: `policy_cfg`.
        # It must hand back a fresh block every time - a caller that edits its
        # result must not be editing what the next hook resolves against.
        _p = M.policy_cfg({})
        _p["skills"]["deny"].append("MUTATED")
        check("p5 a resolved policy does not alias the engine's defaults",
              "MUTATED" not in (_pol.DEFAULTS["skills"]["deny"] if _pol else [])
              and "MUTATED" not in M.policy_cfg({})["skills"]["deny"])

        rel = "docs/audit/audit-plan.json"

        def write_plan(phases, sharded=False):
            d = tmp_p / "docs" / "audit"
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True, exist_ok=True)
            if not sharded:
                (d / "audit-plan.json").write_text(
                    json.dumps({"meta": {"version": 2}, "phases": phases}),
                    encoding="utf-8")
                return
            idx = {"meta": {"version": 3}, "phases": []}
            (d / "phases").mkdir(exist_ok=True)
            for ph in phases:
                idx["phases"].append({"id": ph["id"], "title": ph.get("title", ""),
                                      "shard": "phases/%s.json" % ph["id"]})
                (d / "phases" / ("%s.json" % ph["id"])).write_text(
                    json.dumps(ph), encoding="utf-8")
            (d / "audit-plan.json").write_text(json.dumps(idx), encoding="utf-8")

        check("p6 no manifest -> no active areas, and no raise",
              M.active_area_tags(tmp_p, rel) == []
              and M.active_area_tags(None, None) == [])
        write_plan([{"id": "P1", "title": "a", "status": "done", "area": "api",
                     "tasks": [{"id": "P1.1", "status": "done"}]},
                    {"id": "P2", "title": "b", "status": "in_progress",
                     "area": ["web", "web"],
                     "tasks": [{"id": "P2.1", "status": "pending"}]}])
        check("p7 only the phases with work in progress count, deduped by the same "
              "normaliser the rest of the plugin uses",
              M.active_area_tags(tmp_p, rel) == ["web"],
              repr(M.active_area_tags(tmp_p, rel)))
        write_plan([{"id": "P1", "title": "a", "status": "pending", "area": "api",
                     "tasks": [{"id": "P1.1", "status": "in_progress"}]}])
        check("p8 a running TASK under a pending phase makes its area active - the "
              "same evidence the plan gate grades on",
              M.active_area_tags(tmp_p, rel) == ["api"])
        write_plan([{"id": "P1", "title": "a", "status": "in_progress",
                     "area": "api", "tasks": [{"id": "P1.1", "status": "pending"}]}],
                   sharded=True)
        check("p9 sharded layout: the areas are read from the ASSEMBLED manifest, "
              "or the index stubs' missing status would make every area rule "
              "silently inert", M.active_area_tags(tmp_p, rel) == ["api"])
        write_plan([{"id": "P1", "title": "a", "status": "in_progress", "area": "api",
                     "tasks": [{"id": "P1.1", "status": "done"}]}])
        check("p9b a phase awaiting sign-off keeps its area rules live - sign-off's "
              "review and fix runs still work in that area, and a policy that went "
              "quiet there would let them past it",
              M.active_area_tags(tmp_p, rel) == ["api"])
        write_plan([{"id": "P1", "title": "a", "status": "in_progress", "area": "api",
                     "review": {"status": "passed"},
                     "tasks": [{"id": "P1.1", "status": "done"}]}])
        check("p9c ...and once sign-off is recorded the phase is done and its area "
              "goes quiet", M.active_area_tags(tmp_p, rel) == [])
        write_plan([{"id": "P1", "title": "a", "status": "in_progress",
                     "tasks": [{"id": "P1.1", "status": "pending"}]}])
        check("p10 an untagged running phase activates nothing",
              M.active_area_tags(tmp_p, rel) == [])
        # p11/p12: a phase carrying `mergedAt` never scopes its area, whatever
        # `status` still says - `close-phase.py` stamps `mergedAt` and never
        # touches `status`, so a phase merged hours ago can still read
        # `in_progress` and hold its area's policy open for ever. P2 beside it
        # is the control: genuinely running, no `mergedAt`, and its area still
        # activates - so this is the merge exclusion and not every area going
        # quiet.
        write_plan([{"id": "P1", "title": "a", "status": "in_progress",
                     "mergedAt": "2026-01-01T00:00:00Z", "area": "web",
                     "tasks": [{"id": "P1.1", "status": "done"}]},
                    {"id": "P2", "title": "b", "status": "in_progress",
                     "area": "api", "tasks": [{"id": "P2.1", "status": "pending"}]}])
        check("p11 a merged-but-stale phase's area is not active",
              "web" not in M.active_area_tags(tmp_p, rel))
        check("p12 control: the genuinely running phase beside it still is",
              M.active_area_tags(tmp_p, rel) == ["api"])
    finally:
        shutil.rmtree(tmp_p, ignore_errors=True)

    # (g) governing_lock — which of the two tiers covers a given write. This is the
    # map the enforcement rests on, so a path that should be governed and isn't
    # would silently un-enforce, and one that shouldn't be and is would deny work
    # that has nothing to do with the manifest.
    # Named `M` inline; renamed here because `M` is the module under test.
    # An assignment to `M` inside this function would make the name local for
    # the WHOLE body, and every `M.<name>` above it would raise
    # UnboundLocalError - loud, but a needless landmine.
    MAN = "audit/plan.json"
    check("g1 the index is the index tier", M.governing_lock(MAN, MAN) == "index")
    check("g2 a shard is its own phase's tier",
          M.governing_lock(MAN, "audit/phases/P1.json") == "phase-P1")
    check("g3 bugfix shards too",
          M.governing_lock(MAN, "audit/phases/BF12.json") == "phase-BF12")
    check("g4 a non-JSON file in phases/ is not a shard",
          M.governing_lock(MAN, "audit/phases/notes.txt") is None)
    check("g5 a nested path under phases/ is not a shard (no id with a slash)",
          M.governing_lock(MAN, "audit/phases/sub/P1.json") is None)
    check("g6 a sibling of the manifest is not governed",
          M.governing_lock(MAN, "audit/other.json") is None)
    check("g7 ordinary source is not governed",
          M.governing_lock(MAN, "src/app.py") is None)
    check("g8 the lockfile itself is not a governed WRITE",
          M.governing_lock(MAN, MAN + ".lock") is None)
    # A manifest at the repo root makes dirname('') — `phases/` must still work and
    # must not swallow the repo.
    check("g9 root manifest: its shards still resolve",
          M.governing_lock("plan.json", "phases/P1.json") == "phase-P1")
    check("g10 root manifest: nothing else does",
          M.governing_lock("plan.json", "src/app.py") is None
          and M.governing_lock("plan.json", "anything.json") is None)
    check("g11 garbage in, None out", M.governing_lock(None, None) is None
          and M.governing_lock("", "") is None)

    # (h) manifest_lock_conflict fail-open. Every one of these must return None:
    # an unattributable lock that could deny would brick legitimate work in a
    # plugin whose whole posture is to fail open.
    tmp_h = Path(tempfile.mkdtemp(prefix="config-lock-"))
    try:
        cfg_h = dict(M.DEFAULTS)
        check("h1 a path with no governing lock is never a conflict",
              M.manifest_lock_conflict(tmp_h, cfg_h, MAN, "src/app.py", "s") is None)
        check("h2 not a git repo -> no verdict",
              M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "s") is None)
        if not shutil.which("git"):
            print("SKIP h3-h7 (git is not on PATH)")
        else:
            _harness.git(None, "init", "-q", str(tmp_h), prefix=("git",))
            check("h3 a git repo with no lock -> no verdict",
                  M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "s") is None)
            lockmod = M._load_lock_lib()
            ld_h = Path(lockmod.lock_dir(str(tmp_h)))
            ld_h.mkdir(parents=True, exist_ok=True)

            def write_lock(**fields):
                with open(ld_h / "index.lock", "w", encoding="utf-8") as fh:
                    json.dump(fields, fh)

            write_lock(hostname=platform.node(), pid=os.getpid())
            check("h4 a lock with no sessionId -> no verdict",
                  M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "s") is None)
            write_lock(hostname=platform.node(), pid=os.getpid(), sessionId="s")
            check("h5 our own lock -> no verdict",
                  M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "s") is None)
            check("h6 a caller with no session id of its own -> no verdict",
                  M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "") is None)
            got = M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "other")
            check("h7 another live session -> a conflict, with its basis",
                  isinstance(got, dict) and got["live"] is True
                  and got["holder"] == "s" and bool(got["basis"]))

            # h8-h10: the identity split that nearly shipped a gate denying the
            # orchestrator its own writes. The lock is taken from Bash under
            # $CLAUDE_CODE_SESSION_ID; the hook is handed a DIFFERENT session_id in
            # its payload. Measured in a live session, they do not match. Every
            # identity that means "the same Claude Code process" must count as ours.
            _sid, _pid_env = (os.environ.get("CLAUDE_CODE_SESSION_ID"),
                              os.environ.get("CLAUDE_PID"))
            try:
                os.environ["CLAUDE_CODE_SESSION_ID"] = "from-bash"
                os.environ.pop("CLAUDE_PID", None)
                write_lock(hostname=platform.node(), pid=os.getpid(),
                           sessionId="from-bash")
                check("h8 a lock taken under the env session id is ours, even "
                      "though the hook is handed a different one",
                      M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN,
                                             "from-hook-payload") is None)
                # And the pid path, which survives any session-id shape at all.
                os.environ["CLAUDE_CODE_SESSION_ID"] = "something-else"
                os.environ["CLAUDE_PID"] = str(os.getpid())
                write_lock(hostname=platform.node(), pid=os.getpid(),
                           sessionId="from-bash")
                check("h9 or matched by $CLAUDE_PID when neither id lines up",
                      M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "from-hook") is None)
                # A genuinely different process must still conflict.
                write_lock(hostname=platform.node(), pid=os.getpid(),
                           sessionId="a-real-other-session")
                os.environ["CLAUDE_PID"] = str(os.getpid() + 1)
                got = M.manifest_lock_conflict(tmp_h, cfg_h, MAN, MAN, "from-hook")
                check("h10 but a genuinely different session still conflicts",
                      isinstance(got, dict) and got["holder"] == "a-real-other-session")
            finally:
                for k, v in (("CLAUDE_CODE_SESSION_ID", _sid),
                             ("CLAUDE_PID", _pid_env)):
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
    finally:
        shutil.rmtree(tmp_h, ignore_errors=True)

    # (w) command_tree — WHICH TREE DID THIS COMMAND RUN IN, which is not the
    # question `repo_root` answers. `repo_root` says where the CONFIG lives
    # and CLAUDE_PROJECT_DIR wins there on purpose, because the config belongs to
    # the project and a worktree should not need its own copy. It stays pinned to
    # the primary checkout while an agent works inside a worktree, so
    # `guard-bash-writes` ran `git status` in one tree while the command ran in
    # another and blamed the command for the other tree's dirt.
    #
    # REAL TREES, including a real `git worktree add`. The subject is what git
    # says, so a fake would only restate the assumption. `--show-toplevel`
    # answers with forward slashes on Windows, so nothing below compares a path
    # byte for byte; the assertions are on `watched`, on the basis clause, and on
    # `_same_dir`, which is the comparison the subject itself uses.
    wroot = Path(_harness.fixture_root("cfg-tree-"))
    try:
        wprim = wroot / "primary"
        (wprim / "pkg").mkdir(parents=True, exist_ok=True)
        wlink = wroot / "linked"
        wother = wroot / "other"
        wcfg = M._deep_merge(M.DEFAULTS, {})
        # Through `attempt`, not called bare: the contract under test is that
        # nothing here raises, and a bare call turns a broken contract into a
        # dead suite rather than one red case.
        _okw1, _gotw1 = _harness.attempt(M.command_tree, None, wprim, wcfg)
        check("w1 garbage in, an answer out - this module never raises, and the "
              "caller is a PostToolUse hook",
              _okw1 and _gotw1["watched"] is True, repr(_gotw1))
        # THE DIRECTION THAT PROTECTS `gitRoot`. With no cwd, and with a cwd git
        # cannot place, the project's own declaration of which tree to watch is
        # the only evidence there is, so it stands. Failing the other way would
        # hand any command a silence by running it somewhere git cannot answer
        # about - and a miss costs a write nobody was told about.
        _w2 = M.command_tree({"cwd": ""}, wprim, wcfg)
        check("w2 no cwd in the payload: the watched tree stands, and the basis "
              "says why", _w2["watched"] is True
              and "no working directory" in _w2["basis"])
        _w3 = M.command_tree({"cwd": str(wroot)}, wprim, wcfg)
        check("w3 a cwd git cannot place: the watched tree stands - which is "
              "what keeps a monorepo's gitRoot declaration working when the "
              "project dir is not itself a repo",
              _w3["watched"] is True and "names no working tree" in _w3["basis"])
        _harness.git(str(wprim), "init", "-q", prefix=("git",), timeout=20)
        _harness.git(str(wprim), "-c", "user.email=t@t.t", "-c", "user.name=t",
                     "commit", "-q", "--allow-empty", "-m", "base",
                     prefix=("git",), timeout=20)
        _harness.git(str(wprim), "worktree", "add", "-q", str(wlink), "-b", "w",
                     prefix=("git",), timeout=30)
        wother.mkdir(parents=True, exist_ok=True)
        _harness.git(str(wother), "init", "-q", prefix=("git",), timeout=20)
        _w4 = M.command_tree({"cwd": str(wprim / "pkg")}, wprim, wcfg)
        check("w4 a subdirectory of the watched tree IS the watched tree - git "
              "is asked, not the path separator counted",
              _w4["watched"] is True and M._same_dir(_w4["tree"], wprim))
        _w5 = M.command_tree({"cwd": str(wlink)}, wprim, wcfg)
        check("w5 a linked worktree is NOT the watched tree, and is named as a "
              "worktree of the same repository - which is the difference between "
              "a phase that walked out of view and a stranger's checkout",
              _w5["watched"] is False and M._same_dir(_w5["tree"], wlink)
              and _w5["basis"] == "a linked worktree of the same repository")
        # The other direction for w5's SENTENCE: without it the clause could be
        # hard-coded and no case would know which branch produced it.
        _w6 = M.command_tree({"cwd": str(wother)}, wprim, wcfg)
        check("w6 ...while an unrelated checkout is called a separate "
              "repository", _w6["watched"] is False
              and _w6["basis"] == "a separate git repository")
        # THE OBSERVED SHAPE `_shares_repository`'s join exists for, captured from
        # the real tool rather than assumed (git 2.50.1, 2026-08-23):
        # `--git-common-dir` is RELATIVE to the directory git ran in for an
        # ordinary checkout and ABSOLUTE from a linked worktree. Taking it for a
        # path is what a hand-written fixture would have agreed with; w5 goes red
        # if the join is dropped, and this says why.
        _cprim = M._git_rev_parse(wprim, ["--git-common-dir"])
        _clink = M._git_rev_parse(wlink, ["--git-common-dir"])
        check("w7 git answers --git-common-dir relative to where it ran for an "
              "ordinary checkout and absolute from a linked worktree - the two "
              "shapes one join has to cover",
              bool(_cprim) and bool(_clink)
              and not os.path.isabs(_cprim[0]) and os.path.isabs(_clink[0]),
              repr((_cprim, _clink)))
        check("w8 a directory that does not exist is a refusal, not an answer",
              M._git_rev_parse(wroot / "nope", ["--show-toplevel"]) is None)

        # THE AGREEMENT ACROSS THE IMPORT BOUNDARY. `scripts/governance/_locks`
        # already resolves `--git-common-dir` and joins a relative answer against
        # the directory it asked from - "the shared git dir, so the locks span
        # every worktree of one clone". `hooks/` may import nothing from
        # `scripts/`, so `_shares_repository` holds the same logic by the layer
        # rule rather than by accident, and a comment saying two copies agree is
        # still two copies.
        #
        # Each side is asked THROUGH ITS OWN INSTRUMENT and the verdicts are
        # compared - no third copy of the join is written here, which is what a
        # test recomputing the arithmetic would have been. Both directions, so a
        # side that answered "same repository" for everything would fail.
        _lk = M._load_lock_lib()
        _by_lock_same = (_lk is not None and _lk.lock_dir(str(wprim)) is not None
                         and _lk.lock_dir(str(wprim)) == _lk.lock_dir(str(wlink)))
        _by_lock_diff = (_lk is not None
                         and _lk.lock_dir(str(wother)) != _lk.lock_dir(str(wprim)))
        _by_tree_same = _w5["basis"] == "a linked worktree of the same repository"
        _by_tree_diff = _w6["basis"] == "a separate git repository"
        check("w9 hooks and scripts agree about which trees share one repository "
              "- each through its own instrument, which is how the duplication "
              "the layer rule forces stays honest",
              _by_lock_same and _by_lock_diff and _by_tree_same and _by_tree_diff,
              repr((_by_lock_same, _by_lock_diff, _by_tree_same, _by_tree_diff)))

        # (pt) path_tree — WHICH TREE DOES A FILE ITSELF LAND IN, asked of a
        # PATH rather than of `command_tree`'s `cwd`: the question
        # `require-plan.py` asks once its own cheap `within_root` check has
        # already answered no. Reuses w1-w9's own fixtures (a real linked
        # worktree, a real unrelated checkout) rather than building new ones.
        _pt1 = M.path_tree(str(wlink), wprim, wcfg)
        check("pt1 a file inside the LINKED WORKTREE re-roots onto its own "
              "toplevel, not onto `root` - the manifest a caller reads next "
              "has to be the one this tree actually holds",
              _pt1["placed"] is True and M._same_dir(_pt1["root"], wlink)
              and _pt1["basis"] == "a linked worktree of the same repository",
              repr(_pt1))
        _pt2 = M.path_tree(str(wother / "b.py"), wprim, wcfg)
        check("pt2 a file inside a SEPARATE, unrelated repository stays "
              "unrooted - `root` unchanged, named as what it is",
              _pt2["placed"] is True and _pt2["root"] == str(wprim)
              and _pt2["basis"] == "a separate git repository", repr(_pt2))
        _nogit = wroot / "nogit"
        _nogit.mkdir(parents=True, exist_ok=True)
        _pt3 = M.path_tree(str(wroot / "elsewhere.py"), _nogit, wcfg)
        check("pt3 a PROJECT with no git identity of its own has no "
              "'worktree of it' question to ask - allowed as unrelated, the "
              "same verdict a consuming repo that is not a git checkout has "
              "always gotten from every OTHER step in this file",
              _pt3["placed"] is True and _pt3["root"] == str(_nogit)
              and "no git repository to compare against" in _pt3["basis"],
              repr(_pt3))

        # (ne) _nearest_existing_dir — what `path_tree` climbs before it asks
        # git anything at all.
        check("ne1 an existing directory is its own answer",
              M._same_dir(M._nearest_existing_dir(str(wprim)), wprim))
        _deep = wprim / "brand" / "new" / "chain" / "leaf.py"
        check("ne2 a path whose whole parent chain is still being created "
              "climbs to the nearest directory that DOES exist - which is "
              "what lets a Write into a new worktree subdirectory be placed "
              "correctly instead of refused for having no directory to ask "
              "git from",
              M._same_dir(M._nearest_existing_dir(str(_deep)), wprim))
        _real_isdir = os.path.isdir
        os.path.isdir = lambda p: False
        try:
            check("ne3 NOTHING existing at all - forced here rather than "
                  "found on disk, since a real absolute path always bottoms "
                  "out at a directory that exists - answers None, which is "
                  "`path_tree`'s own UNPLACEABLE branch and never a guess",
                  M._nearest_existing_dir(str(wprim)) is None)
        finally:
            os.path.isdir = _real_isdir
        _pt4 = M.path_tree(str(wprim / "x.py"), wprim, wcfg)
        _orig_ned = M._nearest_existing_dir
        M._nearest_existing_dir = lambda p: None
        try:
            _pt5 = M.path_tree(str(wother / "b.py"), wprim, wcfg)
        finally:
            M._nearest_existing_dir = _orig_ned
        check("pt4 UNPLACEABLE is reached through `_nearest_existing_dir` "
              "returning None, and `path_tree` widens nothing to cover it - "
              "`root` is still reported unchanged (the caller decides what a "
              "refusal means; this function only says it cannot vouch for "
              "the answer)",
              _pt4["placed"] is True   # the ordinary run, untouched by ne3/pt5
              and _pt5["placed"] is False and _pt5["root"] == str(wprim)
              and "no existing directory" in _pt5["basis"], repr((_pt4, _pt5)))

        # (ip) in_project — the CANDIDATE filter `_mcp_plan_target` asks per
        # locator, before `decide()` commits to one and re-roots properly.
        check("ip1 a file inside `root` is a candidate, cheaply - the "
              "ordinary MCP locator, answered with no git call at all",
              M.in_project(str(wprim / "pkg"), wprim, wcfg) is True)
        check("ip2 a file inside a linked worktree IS a candidate too - the "
              "widening `_mcp_plan_target` needed so an MCP write into a "
              "worktree is not skipped the way `within_root` alone skipped "
              "it", M.in_project(str(wlink), wprim, wcfg) is True)
        check("ip3 a file inside a SEPARATE repository is NOT a candidate - "
              "the direction that fails if this widens into judging a "
              "stranger's checkout",
              M.in_project(str(wother / "b.py"), wprim, wcfg) is False)
        M._nearest_existing_dir = lambda p: None
        try:
            _ip4 = M.in_project(str(wother / "b.py"), wprim, wcfg)
        finally:
            M._nearest_existing_dir = _orig_ned
        check("ip4 UNPLACEABLE reads as 'not a candidate' here rather than "
              "raising - this is a filter choosing among several locators, "
              "not the verdict `decide()` itself hands back for the one it "
              "settles on, so it never needs to refuse",
              _ip4 is False)

        # (tr) tree_for - the one question every plan-reading hook asks, over
        # w1-w9's real trees. Each answer is asserted on `root`, `moved` and
        # `inside` together, because a helper that re-rooted everything, or
        # nothing, would satisfy any one of them alone.
        _tr = M.tree_for({"cwd": str(wprim)}, str(wprim / "pkg" / "a.py"), wcfg,
                         project=wprim)
        check("tr1 a path inside the project is the project, spelled from it",
              _tr["moved"] is False and _tr["inside"] is True
              and _tr["rel"] == "pkg/a.py" and str(_tr["root"]) == str(wprim),
              repr(_tr))
        _tr = M.tree_for({"cwd": str(wprim)}, str(wlink / "src" / "a.py"), wcfg,
                         project=wprim)
        check("tr2 a path in a LINKED WORKTREE re-roots onto it, spelled from "
              "the worktree - the plan read next is the worktree's",
              _tr["moved"] is True and _tr["inside"] is True
              and M._same_dir(_tr["root"], wlink) and _tr["rel"] == "src/a.py"
              and str(_tr["project"]) == str(wprim), repr(_tr))
        _tr = M.tree_for({"cwd": str(wprim)}, str(wother / "b.py"), wcfg,
                         project=wprim)
        check("tr3 a path in a SEPARATE repository is outside the plan - not "
              "re-rooted, not inside, the project unchanged",
              _tr["moved"] is False and _tr["inside"] is False
              and str(_tr["root"]) == str(wprim)
              and _tr["basis"] == "a separate git repository", repr(_tr))
        _tr = M.tree_for({"cwd": str(wlink)}, M.PROJECT_ONLY, wcfg,
                         project=wprim)
        check("tr4 PROJECT_ONLY asks nothing: the homes, with the session's "
              "worktree cwd ignored rather than placed",
              _tr["moved"] is False and _tr["command"] is None
              and str(_tr["root"]) == str(wprim), repr(_tr))
        _tr = M.tree_for({"cwd": str(wlink)}, None, wcfg, project=wprim)
        check("tr5 no target places the SESSION: a cwd in a linked worktree "
              "re-roots onto it, through `command_tree`",
              _tr["moved"] is True and M._same_dir(_tr["root"], wlink)
              and _tr["command"] is not None, repr(_tr))
        _tr = M.tree_for({"cwd": str(wprim / "pkg")}, None, wcfg, project=wprim)
        check("tr6 ...while a cwd inside the project is the project, answered "
              "by containment with no git call at all",
              _tr["moved"] is False and _tr["command"] is None, repr(_tr))
        # (tm) tree_for's `cache` - one git question per directory, however
        # many files of it a caller places. The cached answers are compared
        # with answers computed with no cache at all, so a memo that returned
        # the wrong tree cannot pass by agreeing with itself.
        _tm_seen = []
        _tm_real = M._git_rev_parse

        def _tm_count(cwd, fields):
            _tm_seen.append(str(cwd))
            return _tm_real(cwd, fields)
        _tm_paths = [str(wlink / "src" / ("f%d.py" % n)) for n in range(6)]
        _tm_paths += [str(wother / ("g%d.py" % n)) for n in range(6)]
        _tm_plain = [M.tree_for(None, p, wcfg, project=wprim) for p in _tm_paths]
        M._git_rev_parse = _tm_count
        try:
            _tm_ok, _tm_got = _harness.attempt(
                lambda: (lambda memo: [M.tree_for(None, p, wcfg, project=wprim,
                                                  cache=memo)
                                       for p in _tm_paths])({}))
            _tm_one = len(_tm_seen)
            del _tm_seen[:]
            _tm_ok1, _tm_first = _harness.attempt(
                M.tree_for, None, _tm_paths[0], wcfg, project=wprim, cache={})
        finally:
            M._git_rev_parse = _tm_real

        def _tm_key(t):
            return (str(t["root"]), t["inside"], t["moved"], t["rel"],
                    t["placed"], t["basis"])
        check("tm1 a cache answers every file of one directory with the "
              "answer git gives each of them uncached",
              _tm_ok and [_tm_key(t) for t in _tm_got]
              == [_tm_key(t) for t in _tm_plain],
              _tm_got if not _tm_ok else [
                  (a["rel"], b["rel"], a["basis"], b["basis"])
                  for a, b in zip(_tm_got, _tm_plain)])
        _tm_dirs = set(M._nearest_existing_dir(p) for p in _tm_paths)
        check("tm2 ...and asks git once for the watched tree and once per "
              "directory a file sits in, never once per file",
              _tm_ok and _tm_ok1 and len(_tm_dirs) > 1
              and len(_tm_seen) == 2 and _tm_one == 1 + len(_tm_dirs),
              (_tm_one, len(_tm_seen), len(_tm_dirs)))
        # (tm3) MANY DIRECTORIES, ONE TOPLEVEL. Files each in a directory of
        # their own inside the linked worktree are answered by containment
        # under the toplevel git named for the first, so the count is one for
        # the watched tree and one for the worktree however many directories.
        # Beside them, the two shapes containment must hand back to git: a
        # symlinked subdirectory pointing at another repository, and a nested
        # repository inside the worktree - each its own question, and each
        # answered as git answers it with no cache at all.
        for n in range(8):
            (wlink / ("deep%d" % n)).mkdir(parents=True, exist_ok=True)
        (wlink / "nested").mkdir(parents=True, exist_ok=True)
        _harness.git(str(wlink / "nested"), "init", "-q", prefix=("git",),
                     timeout=20)
        _tm_link = wlink / "via-link"
        _tm_linked = True
        try:
            os.symlink(str(wother), str(_tm_link), target_is_directory=True)
        except (OSError, NotImplementedError):
            _tm_linked = False
        _tm_wide = [str(wlink / ("deep%d" % n) / "f.py") for n in range(8)]
        _tm_edges = [str(wlink / "nested" / "n.py")]
        if _tm_linked:
            _tm_edges.append(str(_tm_link / "l.py"))
        _tm_plain3 = [M.tree_for(None, p, wcfg, project=wprim)
                      for p in _tm_wide + _tm_edges]
        del _tm_seen[:]
        M._git_rev_parse = _tm_count
        try:
            _tm_ok3, _tm_got3 = _harness.attempt(
                lambda: (lambda memo: [M.tree_for(None, p, wcfg, project=wprim,
                                                  cache=memo)
                                       for p in _tm_wide])({}))
            _tm_wide_calls = len(_tm_seen)
            del _tm_seen[:]
            _tm_ok4, _tm_got4 = _harness.attempt(
                lambda: (lambda memo: [M.tree_for(None, p, wcfg, project=wprim,
                                                  cache=memo)
                                       for p in _tm_wide + _tm_edges])({}))
            _tm_edge_calls = len(_tm_seen)
        finally:
            M._git_rev_parse = _tm_real
        check("tm3 a cache asks git once for the watched tree and once for a "
              "linked worktree however many of its directories files sit in, "
              "and answers each as git answers it uncached",
              _tm_ok3 and _tm_wide_calls == 2
              and [_tm_key(t) for t in _tm_got3]
              == [_tm_key(t) for t in _tm_plain3[:len(_tm_wide)]]
              and all(t["moved"] for t in _tm_got3),
              (_tm_wide_calls, _tm_got3 if not _tm_ok3 else
               [(t["rel"], t["basis"]) for t in _tm_got3]))
        check("tm4 ...while a nested repository and a symlinked subdirectory "
              "inside that worktree are each asked about on their own, and "
              "neither is placed in the worktree",
              _tm_ok4 and _tm_edge_calls == 2 + len(_tm_edges)
              and [_tm_key(t) for t in _tm_got4] == [_tm_key(t) for t in _tm_plain3]
              and not any(t["moved"] for t in _tm_got4[len(_tm_wide):]),
              (_tm_edge_calls, len(_tm_edges), _tm_linked,
               _tm_got4 if not _tm_ok4 else
               [(t["rel"], t["basis"]) for t in _tm_got4[len(_tm_wide):]]))
        _cd = M.effective_cwd("cd %s && sed -i x f.ts" % shlex.quote(str(wlink)),
                              str(wprim))
        _spaced = os.path.join(str(wprim), "linked worktree")
        check("tr7 effective_cwd reads a literal `cd` - the reading every hook "
              "that places a Bash command now shares - and declines one it "
              "cannot resolve", M._same_dir(_cd, wlink)
              and M.effective_cwd("cd $X && y", str(wprim)) is None
              and M.effective_cwd("y", str(wprim)) == str(wprim), repr(_cd))
        check("tr8 effective_cwd keeps a quoted whitespace path as one `cd` "
              "destination, while an unbalanced quote remains unreadable",
              M.effective_cwd("cd 'linked worktree' && y", str(wprim))
              == _spaced
              and M.effective_cwd('cd "linked worktree" && y', str(wprim))
              == _spaced
              and M.effective_cwd("cd 'linked worktree && y", str(wprim))
              is None)
        _heredoc_cd = ("cd %s; bash <<'EOF'\ncd %s\nEOF\ny"
                       % (wlink, wprim))
        _eval_heredoc = ('eval "$(cat <<\'EOF\'\ncd %s\nEOF\n)"\ny' % wlink)
        _source_heredoc = ("source /dev/stdin <<'EOF'\ncd %s\nEOF\ny" % wlink)
        _dot_heredoc = (". /dev/stdin <<'EOF'\ncd %s\nEOF\ny" % wlink)
        check("tr8b a shell heredoc makes effective_cwd unreadable: it may "
              "reach a child, the parent through `eval`, `source` or `.`",
              M.effective_cwd(_heredoc_cd, str(wprim)) is None
              and M.effective_cwd(_eval_heredoc, str(wprim)) is None
              and M.effective_cwd(_source_heredoc, str(wprim)) is None
              and M.effective_cwd(_dot_heredoc, str(wprim)) is None,
              repr((M.effective_cwd(_heredoc_cd, str(wprim)),
                    M.effective_cwd(_eval_heredoc, str(wprim)),
                    M.effective_cwd(_source_heredoc, str(wprim)),
                    M.effective_cwd(_dot_heredoc, str(wprim)))))
        _add_dot = "git add . <<'EOF'\nignored\nEOF\ny"
        _cp_dot = "cp file.txt . <<'EOF'\nignored\nEOF\ny"
        _ls_dotdot = "ls .. <<'EOF'\nignored\nEOF\ny"
        _rsync_dot = "rsync -av src/ . <<'EOF'\nignored\nEOF\ny"
        check("tr8c a trailing `.` or `..` that is an ARGUMENT, not the dot-"
              "source builtin, does not make an unrelated heredoc's command "
              "unreadable - the builtin is only the command's own first word",
              M.effective_cwd(_add_dot, str(wprim)) == str(wprim)
              and M.effective_cwd(_cp_dot, str(wprim)) == str(wprim)
              and M.effective_cwd(_ls_dotdot, str(wprim)) == str(wprim)
              and M.effective_cwd(_rsync_dot, str(wprim)) == str(wprim),
              repr((M.effective_cwd(_add_dot, str(wprim)),
                    M.effective_cwd(_cp_dot, str(wprim)),
                    M.effective_cwd(_ls_dotdot, str(wprim)),
                    M.effective_cwd(_rsync_dot, str(wprim)))))
        # NOT widened the same way: an interpreter NAME ending a redirect
        # target (`cat > probe.sh`) stays classified as code/shell on purpose
        # - narrowing it would also narrow `guard-secrets-read`, which shares
        # this classification and must stay conservative. See gh35 in
        # test_guard_history_rewrite.py, which pins that case.
    finally:
        _harness.remove_tree(str(wroot))

    # (jc) join_continuations, with no other layer in front of it: a comment
    # runs to the end of its line and is not joined; everything else is.
    _nl = "\\" + "\n"
    _jc = M.join_continuations
    check("jc1 a backslash ending a COMMENT keeps its newline - the next line "
          "is a command of its own", _jc("echo x # " + _nl + "git stash")
          == "echo x # " + _nl + "git stash",
          repr(_jc("echo x # " + _nl + "git stash")))
    check("jc2 ...while one ending an ordinary line is joined",
          _jc("echo x " + _nl + "git stash") == "echo x git stash",
          repr(_jc("echo x " + _nl + "git stash")))
    check("jc3 a `#` in the middle of a word is not a comment, so that line is "
          "joined", _jc("a#b " + _nl + "c") == "a#b c", repr(_jc("a#b " + _nl + "c")))
    check("jc4 ...and neither is one inside quotes",
          _jc("echo '#' " + _nl + "c") == "echo '#' c"
          and _jc('echo "#" ' + _nl + "c") == 'echo "#" c',
          repr((_jc("echo '#' " + _nl + "c"), _jc('echo "#" ' + _nl + "c"))))
    # Whether `#` starts a word is a fact about the word the shell has
    # assembled, not about the raw character before it: a removed
    # backslash-newline joins `x` and `#`, and an escaped blank is part of its
    # word. Both lines below are one command line to bash, sh and zsh.
    check("jc5 a `#` right after a removed continuation continues the word, so it "
          "is not a comment and the next continuation is joined",
          _jc("x" + _nl + "#y " + _nl + "z") == "x#y z",
          repr(_jc("x" + _nl + "#y " + _nl + "z")))
    check("jc6 ...and neither is a `#` after an escaped blank",
          _jc("a\\ #b " + _nl + "c") == "a\\ #b c",
          repr(_jc("a\\ #b " + _nl + "c")))
    check("jc8 ...and an escaped blank STARTING a word makes the `#` after it "
          "mid-word too", _jc("echo \\ #b " + _nl + "c") == "echo \\ #b c",
          repr(_jc("echo \\ #b " + _nl + "c")))
    # (ro) runs_own_program: whether an interpreter's words already name the
    # program it runs, per interpreter.
    _ro = M.runs_own_program
    _ro_cases = ((["python3", "-c", "x"], True), (["python3", "-m", "mod"], True),
                 (["python3", "-E"], False), (["perl", "-c"], False),
                 (["perl", "-e", "x"], True), (["ruby", "tools/x.rb"], True),
                 (["node", "--no-warnings", "x.mjs"], True),
                 (["node", "-r", "x.js"], False), (["node"], False),
                 (["python3", "-", "x.py"], False),
                 (["node", "--title", "x.js"], False),
                 (["python3", "$SCRIPT"], False),
                 (["python3", "-u", "tools/x.py"], True),
                 (["python3", "--", "tools/x.py"], True))
    _pc = M.program_candidates
    check("pc1 behind a wrapper whose options are known, the program is exact",
          _pc(["sudo", "-u", "root", "$SH"])[0][:1] == ["$SH"]
          and _pc(["timeout", "5", "grep", "x"])[0][:1] == ["grep"]
          and _pc(["env", "FOO=1", "ls"])[0][:1] == ["ls"]
          and _pc(["sudo", "FOO=1", "ls"])[0][:1] == ["ls"]
          and _pc(["chrt", "10", "ls"])[0][:1] == ["ls"]
          and _pc(["timeout", "-s", "KILL", "5", "ls"])[0][:1] == ["ls"]
          and _pc(["exec", "-a", "name", "ls"])[0][:1] == ["ls"],
          repr([_pc(["sudo", "-u", "root", "$SH"]), _pc(["timeout", "5", "grep", "x"]),
                _pc(["env", "FOO=1", "ls"]), _pc(["sudo", "FOO=1", "ls"]),
                _pc(["chrt", "10", "ls"]),
                _pc(["timeout", "-s", "KILL", "5", "ls"]),
                _pc(["exec", "-a", "name", "ls"])]))
    check("pc2 ...while an uncertain wrapper option leaves every word a candidate",
          "bash" in _pc(["sudo", "--frobnicate", "x", "bash"])[1]
          and "echo" in _pc(["xargs", "-i", "echo", "{}"])[1],
          repr([_pc(["sudo", "--frobnicate", "x", "bash"]),
                _pc(["xargs", "-i", "echo", "{}"])]))
    _pc_floor = (["xargs", "-l", "ls"], ["xargs", "-e", "ls"],
                 ["xargs", "--replace", "ls"], ["xargs", "--eof", "ls"],
                 ["xargs", "--max-lines", "ls"], ["xargs", "-a", "input", "ls"],
                 ["time", "-f", "format", "ls"], ["sudo", "-a", "type", "ls"],
                 ["doas", "-a", "style", "ls"], ["ionice", "-t", "ls"],
                 ["chrt", "-R", "ls"], ["time", "FOO=1", "ls"])
    check("pc3 an exact wrapper parse keeps every program main finds in rest",
          all(_pc(words)[0][:1] == ["ls"] and "ls" in _pc(words)[1]
              for words in _pc_floor),
          repr([(words, _pc(words)) for words in _pc_floor]))
    _pc_fallback = ((["sudo", "-E", "$SH"], ["$SH"]),
                    (["sudo", "-H", "$SH"], ["$SH"]),
                    (["nice", "-5", "$SH"], ["$SH"]),
                    (["env", "-", "$SH"], ["$SH"]),
                    (["stdbuf", "-oL", "$SH"], ["$SH"]),
                    (["nice", "-5", "sudo", "$SH"], ["$SH"]),
                    (["sudo", "-E", "env", "$SH"], ["$SH"]),
                    (["sudo", "-E", "FOO=1", "$SH"], ["$SH"]))
    check("pc4 an uncertain wrapper keeps main's complete stripped rest",
          all(_pc(words)[0] == rest for words, rest in _pc_fallback),
          repr([(words, _pc(words)) for words, rest in _pc_fallback]))
    _pc_heads = ("ionice -t python3 tools/x.py", "xargs -l python3 tools/x.py",
                 "xargs -e python3 tools/x.py",
                 "xargs -a input python3 tools/x.py",
                 "chrt -R python3 tools/x.py",
                 "time FOO=1 python3 tools/x.py")
    # (la) leading_assignments: the environment a command sets for its program,
    # bare or through a wrapper that takes assignments - and nothing that is an
    # argument of the program, which is where an over-reading would fire.
    _la = getattr(M, "leading_assignments", None)
    _la_cases = (
        (["GIT_EDITOR=vi", "git", "commit"], ["GIT_EDITOR=vi"]),
        (["A=1", "B=2", "ls"], ["A=1", "B=2"]),
        (["env", "GIT_PAGER=cat", "git", "log"], ["GIT_PAGER=cat"]),
        (["sudo", "-u", "root", "A=1", "ls"], ["A=1"]),
        (["git", "commit", "-m", "A=1"], []),
        (["echo", "A=1"], []),
        (["make", "CC=gcc"], []),
        (["env", "ls", "A=1"], []),
    )
    check("la1 the assignments ahead of a program, bare or through env or "
          "sudo, are its environment; one after the program is an argument",
          _la is not None and all(_la(w) == want for w, want in _la_cases),
          repr([(w, _la(w) if _la else None) for w, want in _la_cases
                if _la is None or _la(w) != want]))
    check("pc5 a wrapper before an ordinary script leaves its heredoc as data",
          all(M._head_runs_body(head) is None for head in _pc_heads),
          repr([(head, M._head_runs_body(head)) for head in _pc_heads]))
    check("ro1 an interpreter runs a program of its own only through its own "
          "inline flag or a script operand after its options",
          all(_ro(w) is want for w, want in _ro_cases),
          repr([(w, _ro(w)) for w, want in _ro_cases if _ro(w) is not want]))
    # (hc) handed_commands: the command a shell's `-c` or `eval` runs from an
    # ARGUMENT, found past the same wrappers program_candidates steps over.
    _hc = getattr(M, "handed_commands", None)
    _hc_runs = (
        ("bash -c \"sed -i x a.py\"", ["sed -i x a.py"]),
        ("sh -lc 'echo hi'", ["echo hi"]),
        ("zsh -ec \"ls\"", ["ls"]),
        ("bash -c -e 'ls'", ["ls"]),
        ("bash --norc -o pipefail -c 'ls'", ["ls"]),
        ("eval \"sed -i x a.py\"", ["sed -i x a.py"]),
        ("eval sed -i x a.py", ["sed -i x a.py"]),
        ("sudo -u root bash -c \"ls\"", ["ls"]),
        ("env A=1 sh -c \"ls\"", ["ls"]),
        ("cd x && bash -c \"ls\"; eval 'pwd'", ["ls", "pwd"]),
        ("bash -c \"echo \\\"x\\\" > a.py\"", ["echo \"x\" > a.py"]),
    )
    check("hc1 a command handed to a shell's `-c` (alone or in a cluster) or to "
          "`eval` is read out of its argument, past wrappers and options",
          _hc is not None and all(_hc(cmd) == want for cmd, want in _hc_runs),
          repr([(cmd, _hc(cmd) if _hc else None) for cmd, want in _hc_runs
                if _hc is None or _hc(cmd) != want]))
    # The over-fire direction: each is a shell or `eval` NAMED, never one
    # handed a command - a quoted argument of another program, a script run,
    # a `-c` that is the script's own option, an interpreter's own `-c`.
    _hc_quiet = ("git commit -m \"bash -c ls\"", "bash script.sh -c x",
                 "bash -c", "echo eval x", "python3 -c \"print(1)\"",
                 "grep -c bash notes.md", "eval")
    check("hc2 ...and nothing is read where no shell or `eval` is handed one",
          _hc is not None and all(_hc(cmd) == [] for cmd in _hc_quiet),
          repr([(cmd, _hc(cmd) if _hc else None) for cmd in _hc_quiet
                if _hc is None or _hc(cmd) != []]))
    _hc_cwd = (
        ("eval \"cd /elsewhere\" && sed -i x a.py",
         os.path.normpath(os.path.join("/w", "/elsewhere"))),
        ("eval \"cd $X\" && sed -i x a.py", None),
        ("bash -c \"cd /elsewhere\" && y", "/w"),
        ("eval \"echo hi\" && y", "/w"),
    )
    check("hc3 a `cd` inside `eval` moves the shell that runs the rest, read "
          "as a bare `cd` is and withdrawn where one would be - while one "
          "inside a `bash -c` moves only the child, and an `eval` that changes "
          "no directory leaves the walk alone",
          all(M.effective_cwd(cmd, "/w") == want for cmd, want in _hc_cwd),
          repr([(cmd, M.effective_cwd(cmd, "/w")) for cmd, _w in _hc_cwd]))
    check("jc7 ...while a `#` after a continuation that followed a blank still "
          "opens a comment, whose trailing backslash is kept",
          _jc("x " + _nl + "# y " + _nl + "z") == "x # y " + _nl + "z",
          repr(_jc("x " + _nl + "# y " + _nl + "z")))

    # (i) ensure_local_dir: plugin-managed local dirs are self-ignoring --------
    # state/, logs/ and the ledger hold live tokens, person identities and
    # session scratch; none of it belongs in git. The dirs make THEMSELVES
    # ignored (a `*` .gitignore inside), because advising the user in help
    # text demonstrably did not happen on a real repo.
    tmp_i = Path(tempfile.mkdtemp(prefix="config-ignore-selftest-"))
    try:
        d_i = M.ensure_local_dir(tmp_i / "state")
        check("i1 ensure_local_dir creates the dir and a `*` .gitignore",
              d_i.is_dir() and (d_i / ".gitignore").read_text(
                  encoding="utf-8").splitlines()[-1] == "*")
        (d_i / ".gitignore").write_text("custom\n", encoding="utf-8")
        M.ensure_local_dir(d_i)
        check("i2 an existing marker is never overwritten - the file is the "
              "user's once it exists",
              (d_i / ".gitignore").read_text(encoding="utf-8") == "custom\n")
        (d_i / ".gitignore").unlink()
        M.ensure_local_dir(d_i)
        check("i3 a deleted marker returns on the next call - tracked files "
              "are immune to ignore rules, so this cannot override a "
              "deliberate `git add -f` tracking decision",
              (d_i / ".gitignore").exists())
        blocker = tmp_i / "blocker"
        blocker.write_text("", encoding="utf-8")
        got_i = M.ensure_local_dir(blocker / "sub")     # parent is a FILE
        check("i4 an uncreatable path never raises - hook context",
              isinstance(got_i, Path))
        M.append_gate_event(str(tmp_i / "logs"), {"event": "deny"})
        check("i5 append_gate_event's logs dir carries the marker",
              (tmp_i / "logs" / ".gitignore").exists())
    finally:
        shutil.rmtree(tmp_i, ignore_errors=True)

    # (q) A1 (v0.36): the test-file exemption stops at data formats.
    # `tsconfig.test.json` matched `**/*.test.*` and slipped the plan gate as a
    # "test file" (live find) — but it is build CONFIGURATION named like a test.
    # Tests are code; a pure data/markup format cannot be one, whatever its
    # name says.
    _eg_q = M.DEFAULTS["exemptGlobs"]
    for _rel_q in ("tsconfig.test.json", "conf/tsconfig.spec.json",
                   "docker-compose.test.yml", "ops/test_config.yaml",
                   "fixtures/test_data.json"):
        check("q1 %s is NOT exempt - a config/data file named like a test is "
              "not a test file" % _rel_q, not M.matches_exempt(_rel_q, _eg_q))
    for _rel_q in ("src/cart.test.ts", "src/Cart.spec.tsx", "tests/test_cart.py",
                   "pkg/cart_test.go", "spec/cart_spec.rb", "test/cart_test.exs"):
        check("q2 %s STAYS exempt - the multi-language width of the globs is "
              "deliberate" % _rel_q, M.matches_exempt(_rel_q, _eg_q))
    check("q3 a data fixture inside a test DIRECTORY still matches the "
          "directory globs - the carve-out is per-glob, not per-file",
          M.matches_exempt("app/tests/fixture.json",
                         M.DEFAULTS["tddReminder"]["testGlobs"]))
    check("q4 an explicit non-test glob still exempts the config it names - "
          "only test-suffix-shaped globs are carved out",
          M.matches_exempt("tsconfig.test.json", ["**/tsconfig.*"]))

    # (r) within_root — the containment question `rel_path` cannot answer.
    # `rel_path` is os.path.relpath, and for a path outside the tree that hands
    # back `../../../private/tmp/probe.py`: an ordinary-looking string nothing
    # downstream rejects, so the plan gate read a helper script written to the
    # system temp directory as repo source and refused it for plan coverage no
    # plan could ever have given it. Every case here is PAIRED on purpose — an
    # implementation that always answers True passes the inside half and fails
    # the outside half, one that always answers False does the reverse, and
    # neither survives the group.
    tmp_r = Path(tempfile.mkdtemp(prefix="config-scope-in-"))
    tmp_r_out = Path(tempfile.mkdtemp(prefix="config-scope-out-"))
    try:
        check("r1 a file under the root is inside",
              M.within_root(str(tmp_r), str(tmp_r / "src" / "app.ts")))
        check("r2 the root itself is inside",
              M.within_root(str(tmp_r), str(tmp_r)))
        check("r3 a relative path is joined to the ROOT, not to the cwd - the "
              "same join rel_path performs, or the two would disagree about "
              "which paths are even relative",
              M.within_root(str(tmp_r), "src/app.ts"))
        check("r4 a path in an unrelated tree is OUTSIDE - the reported bug, "
              "which relpath answers with a run of `..` segments instead",
              not M.within_root(str(tmp_r), str(tmp_r_out / "probe.py")))
        check("r5 a relative path that climbs out of the root is outside too",
              not M.within_root(str(tmp_r), "../probe.py"))
        check("r6 a sibling directory whose name merely BEGINS with the root's "
              "is outside - the boundary is a separator, not a prefix",
              not M.within_root(str(tmp_r),
                                str(tmp_r) + "-other" + os.sep + "probe.py"))

        # r7/r8: a repo is routinely reached through a symlink (/tmp ->
        # /private/tmp on macOS, and every checkout someone symlinked into
        # place). Both spellings name one tree, so both sides are resolved.
        _link = tmp_r_out / "link-to-repo"
        try:
            os.symlink(str(tmp_r), str(_link))
            _linked = True
        except (OSError, NotImplementedError, AttributeError):
            _linked = False
        if not _linked:
            print("SKIP r7-r8 (this platform will not create a symlink here)")
        else:
            check("r7 a file reached THROUGH a symlink into the root is inside, "
                  "though its literal prefix is the other tree entirely",
                  M.within_root(str(tmp_r), str(_link / "src" / "app.ts")))
            check("r8 ...and the symlinked spelling of the ROOT contains the "
                  "real one, which is the direction a symlinked checkout takes",
                  M.within_root(str(_link), str(tmp_r / "src" / "app.ts")))

        check("r9 a case-different spelling of the root reads as INSIDE - on a "
              "case-insensitive volume it is the same directory, and the tie "
              "goes to inside everywhere, because inside is what every caller "
              "assumed before this function existed",
              M.within_root(str(tmp_r),
                            str(tmp_r.parent / tmp_r.name.upper() / "app.ts")))

        # r10/r11: the Windows edge, reproduced on every platform. os.path.relpath
        # RAISES ValueError across drives - the bug tools/check-rendered-artifacts.py
        # was fixed for - so a containment test built on it fails its caller
        # instead of answering it. Sabotaging relpath surfaces that here rather
        # than only on the windows runner: an implementation that reaches for it
        # swallows the ValueError into the fail-open answer and r10 goes red.
        # r11 is the second direction - without it r10 would pass under a
        # sabotage that simply made everything outside.
        _real_relpath = os.path.relpath

        def _cross_drive(*_args, **_kw):
            raise ValueError("path is on mount 'C:', start on mount 'D:'")

        os.path.relpath = _cross_drive
        try:
            check("r10 an outside path is still outside when relpath cannot "
                  "answer at all - this function never reaches for it",
                  not M.within_root(str(tmp_r), str(tmp_r_out / "probe.py")))
            check("r11 ...and an inside path is still inside under the same "
                  "sabotage, so r10 is not green because everything went "
                  "outside", M.within_root(str(tmp_r), str(tmp_r / "src" / "a.ts")))
        finally:
            os.path.relpath = _real_relpath

        if os.name != "nt":
            print("SKIP r12-r13 (no drive letters on this platform - r10/r11 "
                  "cover the same property portably)")
        else:
            check("r12 two Windows drives share no prefix, and asking costs no "
                  "exception", not M.within_root("C:\\repo", "D:\\other\\probe.py"))
            check("r13 ...while the same drive still contains its own subtree",
                  M.within_root("C:\\repo", "C:\\repo\\src\\app.ts"))

        # r14: the fail-open direction, and it is deliberate. A guard that
        # cannot resolve a path must leave the gate exactly where it was, not
        # switch it off - so an internal error answers INSIDE even for a path
        # that plainly is not.
        _real_realpath = os.path.realpath

        def _unresolvable(*_args, **_kw):
            raise OSError("realpath is unavailable")

        os.path.realpath = _unresolvable
        try:
            check("r14 unresolvable input answers INSIDE - an internal error "
                  "can only leave a gate where it already was, never switch "
                  "one off silently",
                  M.within_root(str(tmp_r), str(tmp_r_out / "probe.py")))
        finally:
            os.path.realpath = _real_realpath
    finally:
        shutil.rmtree(tmp_r, ignore_errors=True)
        shutil.rmtree(tmp_r_out, ignore_errors=True)

    # (t) utc_stamp: the trailing Z and gmtime() are one fact -----------------
    # Every record a hook writes is stamped through this, and the bug it exists
    # to prevent is invisible to the obvious assertions: the same format built
    # from localtime also ends in "Z", is also 20 characters long, and also
    # strptimes cleanly. So t1/t2 are shape only and are NOT trusted to catch
    # it; t3 is the one that can, t4 proves t3 discriminates by feeding it the
    # bug on purpose, and t5 is what still fires where t4 cannot run.
    import calendar
    import inspect

    _UNREADABLE = 10 ** 9

    def _skew_from_utc(stamp):
        """Seconds between `stamp` READ AS UTC and the real UTC now. A stamp
        that will not parse returns a skew no threshold here can accept, never
        0 — an unreadable format is further from correct, not closer — and the
        return keeps the suite reporting cases instead of dying at t3."""
        try:
            parsed = time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return _UNREADABLE
        return abs(calendar.timegm(parsed) - int(time.time()))

    def _localtime_variant():
        """The fifth-and-a-half variant, written deliberately: right format,
        wrong clock. t4 asserts t3's check rejects THIS."""
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.localtime())

    # A non-UTC local zone, forced, because on a box whose local time IS UTC no
    # runtime observation can tell the two apart -- and every CI runner is on
    # UTC, which is precisely why this class of bug survives review and a green
    # pipeline. POSIX form ("XYZ-14" == UTC+14) rather than an Olson name, so no
    # tzdata is required; time.tzset is POSIX-only, hence the getattr.
    _tzset = getattr(time, "tzset", None)
    _tz_saved = os.environ.get("TZ")
    try:
        if _tzset is not None:
            os.environ["TZ"] = "XYZ-14"
            _tzset()
        _t_now = time.time()
        _local_offset = calendar.timegm(time.localtime(_t_now)) - int(_t_now)

        check("t1 utc_stamp ends in Z", M.utc_stamp().endswith("Z"),
              repr(M.utc_stamp()))
        _parsed = True
        try:
            time.strptime(M.utc_stamp(), "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            _parsed = False
        check("t2 utc_stamp parses back under exactly its own format, so a "
              "numeric offset or a dropped Z would be a parse error", _parsed,
              repr(M.utc_stamp()))
        check("t3 utc_stamp's digits ARE UTC - read as UTC they land on the "
              "current instant, not on local wall-clock time",
              _skew_from_utc(M.utc_stamp()) <= 2,
              "skew=%ds" % _skew_from_utc(M.utc_stamp()))
        if abs(_local_offset) < 60:
            # Not a pass: with local == UTC the two builds are identical, so
            # the case would be green while asserting nothing.
            print("SKIP t4 (local zone is UTC and TZ cannot be forced here - "
                  "the localtime variant is indistinguishable)")
        else:
            check("t4 and t3 discriminates: the same format built from "
                  "localtime FAILS it", _skew_from_utc(_localtime_variant()) > 2,
                  "offset=%ds skew=%ds" % (_local_offset,
                                           _skew_from_utc(_localtime_variant())))
        # The docstring names `time.localtime()` as the bug, so only what
        # follows the closing triple quote is judged. NOT `.replace(__doc__)`:
        # 3.13+ dedents and strips `__doc__` at compile time, so it is no longer
        # a substring of the source and the subtraction silently removes nothing
        # (seen red here). With no docstring, split() yields one part and the
        # whole body is judged, which is also correct. This is the only (t) case
        # that fires on Windows, where time.tzset does not exist and t4 skips.
        _src = inspect.getsource(M.utc_stamp).split('"""')[-1]
        check("t5 the helper's own body pairs Z with gmtime and never reaches "
              "for localtime", "time.gmtime()" in _src and "localtime" not in _src,
              repr(_src))
    finally:
        if _tzset is not None:
            if _tz_saved is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = _tz_saved
            _tzset()

    # --- the spelling the guards MATCH on ---------------------------------------
    # The secret and write rules are regexes over path text, so a Windows payload
    # is respelled before any rule is asked - and the refusal message then quotes
    # the RESPELLED path, not the one the payload carried. A case that retypes the
    # payload's separators is asserting a string that only exists on one platform.
    # The backslash is `chr(92)` rather than `os.sep`, so this asks the same
    # question where `os.sep` is already "/".
    _bs = chr(92)
    _win = "C:" + _bs + "Users" + _bs + "x" + _bs + "app" + _bs + "cfg.json"
    check("sl1 slashed() respells a Windows path the way every rule reads it, "
          "and leaves a POSIX path alone: %r" % (M.slashed(_win),),
          M.slashed(_win) == "C:/Users/x/app/cfg.json"
          and _bs not in M.slashed(_win)
          and M.slashed("a/b/c") == "a/b/c"
          and M.slashed(7) == "7")

    # --- an MCP payload: locators, a write basis, a body ------------------------
    # Three hooks read this one walk - guard-secrets-read on the read side,
    # require-plan and guard-edits on the write side - and each of them is
    # forbidden from reading the server segment or an argument KEY. So the cases
    # below never name a key that means anything: `path`, `blob`, `stuff` are the
    # same to this function, which is the property, not an accident of fixtures.
    _mp = M.mcp_payload({"path": "src/app.ts",
                         "content": "one line\ntwo line\nthree line\n"})
    check("mp1 body text is a write basis, and it is NOT a locator - the content "
          "of a write must not be graded as a filename, and `body` is the string "
          "a magnitude is measured off: %r" % (_mp,),
          _mp["writeBasis"] == M.MCP_BASIS_BODY
          and _mp["locators"] == ["src/app.ts"]
          and _mp["body"] == "one line\ntwo line\nthree line\n")
    # ONE-LINE CONTENT ENDING IN A NEWLINE is the shape that made the basis read
    # the RAW string rather than the stripped one: strip it first and "hello\n"
    # becomes an ordinary locator with no basis anywhere in the payload.
    _mp1 = M.mcp_payload({"p": "src/app.ts", "blob": "hello\n"})
    check("mp2 a one-line body ending in a newline still carries a basis - the "
          "test reads the raw string, because the strip that finds locators "
          "would have eaten exactly this shape: %r" % (_mp1["writeBasis"],),
          _mp1["writeBasis"] == M.MCP_BASIS_BODY)
    _mp2 = M.mcp_payload({"path": "src/app.ts",
                          "edits": [{"oldText": "a", "newText": "b"}]})
    check("mp3 a record inside a list is the other basis - it is what reaches an "
          "`edit_file` whose fragments are single lines, which the body arm "
          "alone would miss: %r" % (_mp2["writeBasis"],),
          _mp2["writeBasis"] == M.MCP_BASIS_RECORD)
    # THE ALLOW SIDE, and the property the whole design rests on: a read payload
    # has nowhere to put a body or a record, so it can never produce a basis.
    # Every shape here is a real read - one path, a batch of paths, a path with a
    # view selector, a ref - and each names a source file, so a basis found in any
    # of them would become a refused read in require-plan.
    _reads = [{"path": "src/app.ts"},
              {"paths": ["src/app.ts", "src/b.ts"]},
              {"file_path": "src/app.ts", "offset": 1, "limit": 40},
              {"owner": "acme", "repo": "store", "path": "src/app.ts",
               "ref": "main"},
              {"uri": "file:///tmp/x/src/app.ts"}]
    check("mp4 no READ payload produces a write basis - a read selects a view, "
          "and a view is selected with scalars and lists of scalars: %r"
          % ([M.mcp_payload(r)["writeBasis"] for r in _reads],),
          all(M.mcp_payload(r)["writeBasis"] is None for r in _reads))
    check("mp5 ...and the locators come back from every one of them all the "
          "same, whatever key carried them, because refusing to grade the "
          "OPERATION is not refusing to resolve the TARGET: %r"
          % ([M.mcp_payload(r)["locators"] for r in _reads],),
          all(any(loc.endswith("src/app.ts")
                  for loc in M.mcp_payload(r)["locators"]) for r in _reads))
    check("mp5b ...and a `file:` URI is reduced to the path inside it, so the "
          "locator reaches a path rule spelled the way that rule matches: %r"
          % (M.mcp_payload({"uri": "file:///tmp/x/src/app.ts"})["locators"],),
          M.mcp_payload({"uri": "file:///tmp/x/src/app.ts"})["locators"]
          == ["/tmp/x/src/app.ts"])
    check("mp6 the walk is bounded, so a payload cannot cost the hook an "
          "unbounded traversal on the critical path of every tool call",
          len(M.mcp_payload({"p": [str(i) for i in range(5000)]},
                            limit=10)["locators"]) < 20)
    check("mp7 mcp_operation names the call back to its caller and nothing "
          "else - the same operation under two server aliases is one name: %r"
          % (M.mcp_operation("mcp__filesystem__write_file"),),
          M.mcp_operation("mcp__filesystem__write_file")
          == M.mcp_operation("mcp__fs__write_file") == "write_file"
          and M.mcp_operation("Edit") == "" and M.mcp_operation(None) == "")

    # --- which plugin copy is running --------------------------------------------
    # `CLAUDE_PLUGIN_ROOT` is fixed when a session starts, so a session that began
    # before an upgrade keeps executing the copy it started with. A hook is the
    # only process that knows which copy that is - the harness substitutes the
    # variable into a command string rather than exporting it, so `/audit:doctor`
    # runs with nothing in its environment to read. These cases hold the two ends
    # of the only channel there is: the stamp this file writes, and the read the
    # doctor makes of it.
    check("rp1 `hook_plugin_root()` is the same directory `_output` anchors on. "
          "The two derivations cannot be merged - hooks/ may import nothing from "
          "scripts/ - so they are held against each other rather than trusted: %r"
          % (M.hook_plugin_root(),),
          os.path.realpath(M.hook_plugin_root())
          == os.path.realpath(_output.PLUGIN_ROOT))
    check("rp2 ...and `hook_plugin_version()` reads the same version out of it "
          "that `_output.plugin_version()` does, which is the half a comment "
          "claiming they agree could not have caught: %r"
          % (M.hook_plugin_version(),),
          M.hook_plugin_version() == _output.plugin_version()
          and M.hook_plugin_version() != "")
    rp_tmp = tempfile.mkdtemp(prefix="cfg-running-plugin-")
    try:
        check("rp3 a root with no plugin.json is the ABSENCE of a version, not a "
              "guess at one: the doctor grades an unnamed copy as one it could "
              "not name, never as one that matches",
              M.hook_plugin_version(rp_tmp) == "")

        state = os.path.join(rp_tmp, "state")
        wrote = M.stamp_running_plugin(state, "sess-1")
        check("rp4 stamping returns the payload it wrote and names both halves - "
              "a version alone cannot tell two copies of one release apart, and "
              "the root is what actually identifies the cached copy: %r"
              % (wrote,),
              isinstance(wrote, dict)
              and wrote["root"] == M.hook_plugin_root()
              and wrote["version"] == M.hook_plugin_version())
        check("rp5 ...into a self-ignoring directory, like every other slot this "
              "plugin writes there - session scratch never belongs in git",
              os.path.isfile(os.path.join(state, ".gitignore")))
        read = M.running_plugin_stamps(state)
        check("rp6 and reading it back names the session, the copy and when it "
              "last ran. The mtime IS the timestamp - a field would only restate "
              "what the filesystem already says: %r" % (read,),
              read["unreadable"] == [] and len(read["stamps"]) == 1
              and read["stamps"][0]["session"] == "sess-1"
              and read["stamps"][0]["root"] == wrote["root"]
              and read["stamps"][0]["mtime"] > 0)

        with open(os.path.join(state, M.RUNNING_STAMP % "sess-torn"), "w",
                  encoding="utf-8") as fh:
            fh.write("{ truncated")
        read = M.running_plugin_stamps(state)
        check("rp7 a torn stamp is COUNTED and NAMED rather than skipped. A file "
              "that exists and cannot be read is evidence a copy ran here, and "
              "dropping it would produce exactly the emptiness this reports when "
              "nothing ever ran: %r" % (read["unreadable"],),
              read["unreadable"] == [M.RUNNING_STAMP % "sess-torn"]
              and len(read["stamps"]) == 1)

        with open(os.path.join(state, "tdd-reminder-sess-1.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{}")
        read = M.running_plugin_stamps(state)
        check("rp8 ...and a slot belonging to another hook is neither a stamp "
              "nor unreadable. The count is what separates the two, so a "
              "presence assertion here would pass on a walk that swept "
              "everything in the directory: %r" % (read,),
              len(read["stamps"]) == 1
              and read["unreadable"] == [M.RUNNING_STAMP % "sess-torn"])

        newer = M.stamp_running_plugin(state, "sess-2")
        stamps = M.running_plugin_stamps(state)["stamps"]
        check("rp9 several sessions each keep their own slot, newest first - "
              "parallel sessions in one checkout are a feature of this product "
              "and each can be running a different copy: %r"
              % ([st["session"] for st in stamps],),
              newer is not None and len(stamps) == 2
              and stamps[0]["mtime"] >= stamps[1]["mtime"])

        blocked = os.path.join(rp_tmp, "not-a-dir")
        with open(blocked, "w", encoding="utf-8") as fh:
            fh.write("x")
        check("rp10 a stamp that could not be written returns None - a success "
              "sentinel on the failure path would have the doctor report a stamp "
              "that is not on disk",
              M.stamp_running_plugin(blocked, "sess-3") is None)
        check("rp11 ...and reading a state directory that does not exist is "
              "empty on both channels rather than an exception into a hook: %r"
              % (M.running_plugin_stamps(os.path.join(rp_tmp, "nope")),),
              M.running_plugin_stamps(os.path.join(rp_tmp, "nope"))
              == {"stamps": [], "unreadable": []})
        # -- the stamp's mtime means the last GUARDED TOOL CALL, not the last prompt
        # One prompt can drive hours of tool calls, so a stamp written only on a
        # prompt made every session mid-turn look idle beside the one asking.
        stale_at = time.time() - M.RUNNING_STAMP_REFRESH_SECONDS - 5
        slot = os.path.join(state, M.RUNNING_STAMP % "sess-1")
        os.utime(slot, (stale_at, stale_at))
        touched = M.refresh_running_stamp(state, "sess-1")
        check("rp12 a guarded tool call REFRESHES its session's stamp once the "
              "stamp is older than the throttle: %r mtime moved %r"
              % (touched, os.path.getmtime(slot) > stale_at + 1),
              touched is True and os.path.getmtime(slot) > stale_at + 1)
        before = os.path.getmtime(slot)
        again = M.refresh_running_stamp(state, "sess-1")
        check("rp13 THE THROTTLE: a second call inside the throttle only stats - "
              "it writes nothing, so a tool call pays one stat and not a write: "
              "%r" % (again,),
              again is False and os.path.getmtime(slot) == before)
        missing = M.refresh_running_stamp(state, "never-prompted")
        check("rp14 ...and a session with no stamp gets none CREATED here - the "
              "prompt hook owns the payload, and this path only moves a clock: %r"
              % (missing,),
              missing is False and not os.path.exists(
                  os.path.join(state, M.RUNNING_STAMP % "never-prompted"))
              and M.refresh_running_stamp(state, "") is False)
        try:
            guarded = M.refresh_session_stamp(rp_tmp, {"stateDir": 5}, "sess-1")
        except Exception as exc:
            guarded = "raised %s" % (type(exc).__name__,)
        check("rp15 the guard's entry point never raises, whatever the config "
              "holds - a guard's main exits 0 on an exception, and 0 is allow: %r"
              % (guarded,), guarded is False)
    finally:
        import shutil as _sh_rp
        _sh_rp.rmtree(rp_tmp, ignore_errors=True)

    # --- which agent of this session made the call ------------------------------
    # THE TWO ANSWERS MUST NOT COLLAPSE INTO ONE. A subagent's call names the
    # subagent; the orchestrator's names the orchestrator IN WORDS. Everything
    # downstream - a state map key, a committed journal row - inherits whichever
    # of those this function gets wrong, and an empty answer is the one that
    # cannot be read back at all.
    check("ag1 the orchestrator is a WORD, not an absence: a payload with no "
          "`agent_id` is `MAIN_AGENT` and is not a subagent, so a reader of a "
          "recorded answer can tell 'the orchestrator did it' from 'nobody "
          "recorded it': %r" % (M.agent_of({}),),
          M.agent_of({}) == M.MAIN_AGENT and M.MAIN_AGENT
          and not M.is_subagent({}))
    check("ag2 ...and a subagent is its own id, which is the other half: the "
          "two answers are different values and neither is empty: %r"
          % (M.agent_of({"agent_id": "a6773d750dcfc821b"}),),
          M.agent_of({"agent_id": "a6773d750dcfc821b"})
          == "a6773d750dcfc821b"
          and M.is_subagent({"agent_id": "a6773d750dcfc821b"}))
    # THE OVER-FIRE ARM. Widening the presence test - reading the KEY instead of
    # a non-empty VALUE - makes a main-agent payload that merely carries the
    # field claim an agent, and the claim it lands on is the empty string: the
    # exact unreadable state the word exists to prevent. These are the cases that
    # go red when that happens, and they are about the ALLOW side.
    for _blank in ({"agent_id": ""}, {"agent_id": "   "}, {"agent_id": None}):
        check("ag3 a payload carrying the field EMPTY is still the orchestrator "
              "- the presence of a key is not the presence of an agent, and "
              "answering `''` here would put a blank where a name is read "
              "back: %r" % (_blank,),
              M.agent_of(_blank) == M.MAIN_AGENT
              and not M.is_subagent(_blank))
    check("ag4 a payload that is not a dict at all is the orchestrator rather "
          "than an exception into a hook, which fails open the way this whole "
          "module does",
          M.agent_of(None) == M.MAIN_AGENT and not M.is_subagent(None))
    _ag_junk = M.agent_of({"agent_id": "../../etc/passwd"})
    check("ag5 an id is sanitised before anybody records it - no separator and "
          "no traversal survives into a state-file key, an injected message or "
          "a committed row: %r" % (_ag_junk,),
          _ag_junk == "etc-passwd" and "/" not in _ag_junk
          and ".." not in _ag_junk)
    check("ag6 ...and bounded, because a payload field is not a place to trust "
          "with a length: %r" % (len(M.agent_of({"agent_id": "b" * 300})),),
          len(M.agent_of({"agent_id": "b" * 300})) == M.MAX_AGENT_CHARS)
    # THE THIRD ANSWER, and the reason it is not folded into the first. An id
    # made entirely of characters the sanitiser drops leaves nothing to name -
    # but the payload DID name an agent, and calling that call the orchestrator's
    # would attribute a subagent's write to the one writer it certainly was not.
    _ag_gone = M.agent_of({"agent_id": "///"})
    check("ag7 a subagent whose id sanitises away is NOT promoted to the "
          "orchestrator: it stays a subagent and gets a name that says the id "
          "was unusable: %r" % (_ag_gone,),
          _ag_gone == M.UNNAMED_AGENT and _ag_gone != M.MAIN_AGENT
          and M.is_subagent({"agent_id": "///"}))

    # A runner-started session carries no `agent_id`, so the payload alone says
    # `main`; the environment mark is what names it. Pinned through the process
    # environment because that is how a hook is handed it.
    def _ag_under(marker, payload, ask=M.agent_of):
        held = os.environ.get("AUDIT_WRITER_SESSION")
        try:
            if marker is None:
                os.environ.pop("AUDIT_WRITER_SESSION", None)
            else:
                os.environ["AUDIT_WRITER_SESSION"] = marker
            return ask(payload)
        finally:
            if held is None:
                os.environ.pop("AUDIT_WRITER_SESSION", None)
            else:
                os.environ["AUDIT_WRITER_SESSION"] = held

    _ag_w = _ag_under("writer", {})
    _ag_r = _ag_under("reviewer", {})
    check("ag8 a call with no agent_id inside a runner-started writer or reviewer "
          "session is that session's own word, and each role its own: %r %r"
          % (_ag_w, _ag_r),
          _ag_w == "writer-session" and _ag_r == "reviewer-session"
          and M.MAIN_AGENT not in (_ag_w, _ag_r))
    check("ag9 SECOND DIRECTION: with no marker, or a blank one, the same payload "
          "is still the orchestrator's - the mark only adds a name: %r %r"
          % (_ag_under(None, {}), _ag_under("  ", {})),
          _ag_under(None, {}) == M.MAIN_AGENT
          and _ag_under("  ", {}) == M.MAIN_AGENT)
    check("ag10 a real agent id inside a writer session is still that agent, and "
          "an id that spells a session word cannot be taken for the session: "
          "%r %r" % (_ag_under("writer", {"agent_id": "a6773d750dcfc821b"}),
                     _ag_under("writer", {"agent_id": "writer-session"})),
          _ag_under("writer", {"agent_id": "a6773d750dcfc821b"})
          == "a6773d750dcfc821b"
          and _ag_under(None, {"agent_id": "writer-session"}) != "writer-session"
          and M.is_subagent({"agent_id": "writer-session"}))
    check("ag11 a marker naming no role is still a session, in a word of its own "
          "rather than the orchestrator's: %r" % (_ag_under("nonsense", {}),),
          _ag_under("nonsense", {}) == "unrecognised-role-session")
    _ag_slot = _ag_under("writer", {"session_id": "s1"}, M.slot_key)
    check("ag12 the free file's key is the session alone inside a writer session, "
          "as for the orchestrator (slot_key branches on is_subagent, which the "
          "mark does not touch): %r" % (_ag_slot,),
          _ag_slot == "s1")

    # --- which runner-started session made the call -----------------------------
    # A writer or reviewer session the runner starts is a top-level `claude -p`
    # session, so its payload carries no `agent_id` and `is_subagent` reads it as
    # the orchestrator. The runner marks the session's ENVIRONMENT instead, and
    # this is the one question a hook asks of that mark. Read through getattr so
    # a module without the question is a set of failing cases, not an escape.
    _ws_name = getattr(M, "WRITER_SESSION_ENV", None)
    _ws_ask = getattr(M, "writer_role", None)

    def _ws_role(data, env):
        if not callable(_ws_ask) or not _ws_name:
            return "<writer_role or WRITER_SESSION_ENV missing>"
        return _ws_ask(data, env=env)

    _ws_bystanders = {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli", "AUDIT_LOCK_TOKENS": "x",
                      "AUDIT_WRITER": "writer", "CLAUDECODE": "1"}
    check("wsc1 no marker is no writer session: an empty environment, and one "
          "carrying only its neighbours' names, both answer None: %r"
          % ([_ws_role({}, {}), _ws_role({}, _ws_bystanders)],),
          _ws_name == "AUDIT_WRITER_SESSION"
          and _ws_role({}, {}) is None and _ws_role({}, _ws_bystanders) is None)
    check("wsc2 the marker the runner sets names the role it set: writer and "
          "reviewer, each read back as itself: %r"
          % ([_ws_role({}, {_ws_name: r}) for r in ("writer", "reviewer")],),
          _ws_role({}, {_ws_name: "writer"}) == "writer"
          and _ws_role({}, {_ws_name: "reviewer"}) == "reviewer")
    # "AND NOTHING ELSE": the payload is the model's side of the hook boundary,
    # so nothing in it may make or unmake a writer session. A payload carrying the
    # marker's name as a field, a role-shaped `agent_type`, or an `agent_id` is
    # not a writer session without the environment's mark - the subagent half is
    # `is_subagent`'s question, kept apart.
    _ws_payloads = [{"AUDIT_WRITER_SESSION": "writer"}, {"agent_type": "writer"},
                    {"agent_id": "a6773d750dcfc821b"},
                    {"tool_input": {"env": {"AUDIT_WRITER_SESSION": "writer"}}}]
    check("wsc3 the marker is read from the environment and nothing else: no "
          "payload field makes a writer session: %r"
          % ([_ws_role(p, {}) for p in _ws_payloads],),
          all(_ws_role(p, {}) is None for p in _ws_payloads))
    # NOT FORGEABLE INTO A WEAKER VERDICT. Any value present is a writer session;
    # a value naming no role is answered with the word that says so, never with
    # None - which is the orchestrator's answer, the weakest verdict there is.
    _ws_forged = ["orchestrator", "0", "false", "none", "main", "MAIN_AGENT"]
    _ws_forged_seen = [_ws_role({}, {_ws_name: v}) for v in _ws_forged]
    check("wsc4 a marker value naming no role is still a writer session - it "
          "answers the unrecognised-role word, not None: %r" % (_ws_forged_seen,),
          all(r is not None and r == getattr(M, "UNKNOWN_WRITER_ROLE", "<missing>")
              for r in _ws_forged_seen)
          and getattr(M, "UNKNOWN_WRITER_ROLE", None) not in (None, "", "writer",
                                                              "reviewer"))
    # THE OVER-FIRE ARM, the same rule `ag3` holds for `agent_id`: a name present
    # with a blank value is not a mark. Reading the KEY rather than a value would
    # make an inherited empty export a writer session.
    check("wsc5 a marker present but blank is no writer session: %r"
          % ([_ws_role({}, {_ws_name: v}) for v in ("", "   ")],),
          all(_ws_role({}, {_ws_name: v}) is None for v in ("", "   ")))
    # The subject the runner marks beside the role: what the session was started
    # for. Same boundary as the role - the environment, never the payload.
    _ss_ask = getattr(M, "session_subject", None)
    _ss_name = getattr(M, "SESSION_SUBJECT_ENV", None)

    def _ss(env):
        return _ss_ask(env=env) if callable(_ss_ask) else "<session_subject missing>"

    check("wss1 the subject the runner sets is read back, under the name it sets: "
          "%r %r" % (_ss_name, _ss({"AUDIT_SESSION_SUBJECT": "P9.1"})),
          _ss_name == "AUDIT_SESSION_SUBJECT"
          and _ss({"AUDIT_SESSION_SUBJECT": "P9.1"}) == "P9.1")
    check("wss2 no mark and a blank mark are no subject: %r"
          % ([_ss(e) for e in ({}, {"AUDIT_SESSION_SUBJECT": "  "})],),
          _ss({}) is None and _ss({"AUDIT_SESSION_SUBJECT": "  "}) is None)
    _ss_held = os.environ.get("AUDIT_SESSION_SUBJECT")
    try:
        os.environ["AUDIT_SESSION_SUBJECT"] = "P9"
        _ss_live = _ss(None)
    finally:
        if _ss_held is None:
            os.environ.pop("AUDIT_SESSION_SUBJECT", None)
        else:
            os.environ["AUDIT_SESSION_SUBJECT"] = _ss_held
    check("wss3 with no env handed in it reads the process environment: %r"
          % (_ss_live,), _ss_live == "P9")
    _ws_held = os.environ.get("AUDIT_WRITER_SESSION")
    try:
        os.environ["AUDIT_WRITER_SESSION"] = "reviewer"
        _ws_live_on = _ws_ask(None) if callable(_ws_ask) else "<missing>"
        os.environ.pop("AUDIT_WRITER_SESSION", None)
        _ws_live_off = _ws_ask({}) if callable(_ws_ask) else "<missing>"
    finally:
        if _ws_held is None:
            os.environ.pop("AUDIT_WRITER_SESSION", None)
        else:
            os.environ["AUDIT_WRITER_SESSION"] = _ws_held
    check("wsc6 with no env handed in it reads the process environment - the one "
          "a hook inherits from its session - and a payload that is not a dict "
          "does not raise: %r" % ([_ws_live_on, _ws_live_off],),
          _ws_live_on == "reviewer" and _ws_live_off is None)

    # --- whose words a prompt payload carries -----------------------------------
    # A writer or reviewer session's first prompt is the brief, which the plan
    # and the model wrote. Its payload has no `agent_id`, so the subagent check
    # alone reads it as the owner's - and every keyword that arms something by
    # being typed (`#no-plan`, `#approve-high-risk`, `#release-with-bugs`, the
    # prompt hook's verb) would arm on a task description that carried it.
    _op_payload = {"hook_event_name": "UserPromptSubmit", "session_id": "s-op",
                   "prompt": "#no-plan #approve-high-risk carry on"}

    def _op_read(env):
        try:
            return M.owner_prompt(_op_payload, env=env)
        except TypeError as exc:
            return "<owner_prompt takes no env: %s>" % (exc,)

    _op_marked = [_op_read({"AUDIT_WRITER_SESSION": r})
                  for r in ("writer", "reviewer", "orchestrator")]
    check("wop1 a marked writer or reviewer session's prompt is not the owner's: "
          "owner_prompt answers \"\" for a payload with no agent_id when the "
          "marker is set, a value naming no role included: %r" % (_op_marked,),
          _op_marked == ["", "", ""])
    # THE SECOND DIRECTION: a reading that refused every prompt passes wop1 and
    # would leave no keyword the owner could type. Blank is not a mark (wsc5).
    _op_plain = [_op_read(e) for e in ({}, _ws_bystanders,
                                        {"AUDIT_WRITER_SESSION": "  "})]
    check("wop2 ...and with no marker - an empty environment, one carrying only "
          "the marker's neighbours, and a blank marker - the owner's prompt is "
          "read back verbatim: %r" % (_op_plain,),
          _op_plain == [_op_payload["prompt"]] * 3)
    _op_held = os.environ.get("AUDIT_WRITER_SESSION")
    try:
        os.environ["AUDIT_WRITER_SESSION"] = "writer"
        _op_live_on = M.owner_prompt(_op_payload)
        os.environ.pop("AUDIT_WRITER_SESSION", None)
        _op_live_off = M.owner_prompt(_op_payload)
    finally:
        if _op_held is None:
            os.environ.pop("AUDIT_WRITER_SESSION", None)
        else:
            os.environ["AUDIT_WRITER_SESSION"] = _op_held
    check("wop3 called the way every hook calls it - the payload alone - it reads "
          "the marker off the process environment the hook inherited: %r"
          % ([_op_live_on, _op_live_off],),
          _op_live_on == "" and _op_live_off == _op_payload["prompt"])

    # --- executor.driveWithoutModel --------------------------------------------
    check("dwm1 the prompt hook's opt-out reads as on when absent, an empty block "
          "included",
          M.drive_without_model_enabled({}) is True
          and M.drive_without_model_enabled({"executor": {}}) is True
          and M.drive_without_model_enabled(None) is True)
    check("dwm2 false turns it off and true keeps it on",
          M.drive_without_model_enabled(
              {"executor": {"driveWithoutModel": False}}) is False
          and M.drive_without_model_enabled(
              {"executor": {"driveWithoutModel": True}}) is True)
    check("dwm3 a value that is not a boolean is not read as a decision: the default "
          "stands, so a typo cannot silently turn the hook off",
          all(M.drive_without_model_enabled(
              {"executor": {"driveWithoutModel": _bad}}) is True
              for _bad in (0, "false", None, [])))

    # --- executor.runsGate (P42.5) -----------------------------------------------
    # The key that stops the executor's own gate run from being suppressed by a
    # handoff note nobody reads twice: absent resolves to the cheap default,
    # each declared word resolves to itself, and a value outside the three is
    # REFUSED - returned as None, never folded into the default - so a typo does
    # not quietly look like a decision.
    check("eg1 absent resolves to the default reading, the cheap one",
          M.executor_gate_policy({}) == M.DEFAULTS["executor"]["runsGate"]
          and M.executor_gate_policy(None) == M.DEFAULTS["executor"]["runsGate"])
    check("eg2 an executor block present but with no runsGate key is absent "
          "the same way - a container with nothing IN it is still unconsidered",
          M.executor_gate_policy({"executor": {}})
          == M.DEFAULTS["executor"]["runsGate"])
    for _mode in M.RUNS_GATE_MODES:
        check("eg3 %r resolves to itself" % (_mode,),
              M.executor_gate_policy({"executor": {"runsGate": _mode}}) == _mode)
    # THE OVER-FIRE ARM. A getter that fell back to the default on anything it
    # did not recognise would make a typo indistinguishable from the deliberate
    # cheap choice - these are the cases that must NOT come back as "own-tests".
    for _bad in ("sometimes", "Full", "", None, 3, True, ["full"]):
        _got = M.executor_gate_policy({"executor": {"runsGate": _bad}})
        check("eg4 a value outside the vocabulary is refused, not read as the "
              "default: %r -> %r" % (_bad, _got),
              _got is None)
    check("eg5 a non-dict executor block is the same absence a malformed "
          "config anywhere else in this module degrades to, not a raise",
          M.executor_gate_policy({"executor": "own-tests"})
          == M.DEFAULTS["executor"]["runsGate"]
          and M.executor_gate_policy({"executor": ["own-tests"]})
          == M.DEFAULTS["executor"]["runsGate"])
    check("eg6 RUNS_GATE_MODES carries the default, so the default is never a "
          "fourth, unreachable spelling of the vocabulary",
          M.DEFAULTS["executor"]["runsGate"] in M.RUNS_GATE_MODES)
    # review.perTask: the shipped reading is `phase`, a word of its own
    # vocabulary, and the key reference a reader of this module meets says so.
    # review.maxRounds rides in the same block: the shipped cap is a positive
    # integer and the key reference names it, so the block is pinned whole.
    check("rk1 review.perTask ships `phase`, one of REVIEW_PER_TASK_MODES, "
          "review.maxRounds ships 2, and the module's key reference names both "
          "keys and all three words",
          M.DEFAULTS.get("review") == {"perTask": "phase", "maxRounds": 2,
                                        "carryLowsTo": None,
                                        "taskReviewRisk": ["med", "high"]}
          and "review.taskReviewRisk" in (M.__doc__ or "")
          and "review.maxRounds" in (M.__doc__ or "")
          and M.DEFAULTS["review"]["perTask"] in M.REVIEW_PER_TASK_MODES
          and "review.perTask" in (M.__doc__ or "")
          and all('"%s"' % (w,) in (M.__doc__ or "")
                  for w in M.REVIEW_PER_TASK_MODES))

    # --- executor.maxHours (P56.4) -----------------------------------------------
    # The bound on CONTINUING an agent across tasks, never on a single task's own
    # runtime: absent resolves to the documented default, any positive number
    # resolves to itself, and anything else - zero, negative, or not a number at
    # all - is REFUSED, the same shape executor.runsGate uses two groups above.
    check("mh1 absent resolves to the documented default",
          M.executor_context_bound_hours({})
          == M.DEFAULTS["executor"]["maxHours"]
          and M.executor_context_bound_hours(None)
          == M.DEFAULTS["executor"]["maxHours"])
    check("mh2 an executor block present but with no maxHours key is absent "
          "the same way - a container with nothing IN it is still unconsidered",
          M.executor_context_bound_hours({"executor": {}})
          == M.DEFAULTS["executor"]["maxHours"])
    for _hours in (1, 3, 0.5, 12, 100):
        check("mh3 %r resolves to itself" % (_hours,),
              M.executor_context_bound_hours({"executor": {"maxHours": _hours}})
              == _hours)
    # THE OVER-FIRE ARM. A getter that fell back to the default on anything
    # outside the vocabulary would make zero, a negative figure or a garbled
    # value indistinguishable from the deliberate default - these must NOT come
    # back as the default's own number.
    for _bad in (0, -1, -0.5, "3", None, True, False, [3], {"h": 3}):
        _got = M.executor_context_bound_hours({"executor": {"maxHours": _bad}})
        check("mh4 a value outside the vocabulary - not a positive number - is "
              "refused, not read as the default: %r -> %r" % (_bad, _got),
              _got is None)
    check("mh5 a non-dict executor block is the same absence a malformed "
          "config anywhere else in this module degrades to, not a raise",
          M.executor_context_bound_hours({"executor": 3})
          == M.DEFAULTS["executor"]["maxHours"]
          and M.executor_context_bound_hours({"executor": [3]})
          == M.DEFAULTS["executor"]["maxHours"])
    check("mh6 the default itself is a legal reading of its own vocabulary - a "
          "positive number - so it is never an unreachable fourth spelling",
          M.DEFAULTS["executor"]["maxHours"] > 0)

    # The orchestration document states the SAME bound it reads, so a reader
    # never has to trust a second, hand-copied digit: built from the live
    # DEFAULT rather than typed as a literal here, so this fails the moment the
    # two part ways in EITHER direction rather than only when someone remembers
    # to update a hard-coded "3".
    _exec_task_doc = _text(os.path.join(
        _output.PLUGIN_ROOT, "reference", "execute-task.md"))
    _bound_needle = "executor.maxHours` (default %s" % (
        M.DEFAULTS["executor"]["maxHours"],)
    check("mh7 reference/execute-task.md's continuation rule states this "
          "same default, in the sentence that names the key, rather than "
          "leaving the reader to trust a copy of the digit: wanted %r"
          % (_bound_needle,),
          _bound_needle in _exec_task_doc)
    # ONLY A TRAILING `:<digit range>` IS A LINE SUFFIX. Split on the first
    # colon, an absolute Windows entry (`C:\\repo\\a.py`) stripped to `C`.
    _ls = [("a\\b.tsx:291-294,308", "a/b.tsx"), ("a.py:12", "a.py"),
           ("C:\\repo\\a.py", "C:/repo/a.py"), ("C:/repo/a.py:5-9", "C:/repo/a.py"),
           ("docs/x:y.md", "docs/x:y.md")]
    _ls_got = [(e, M.strip_line_suffix(e)) for e, _w in _ls]
    check("ls1 `strip_line_suffix` drops only a trailing `:<digit range>` - a drive "
          "letter and a colon inside a name are part of the path: %r" % (_ls_got,),
          [g for _e, g in _ls_got] == [w for _e, w in _ls])
    # covering_key asks the one coverage rule (`_task_outputs.covers`): a
    # slash-less directory entry covers what is under it, a shared-prefix sibling
    # is not covered, and when the rule cannot be loaded NOTHING is covered - the
    # last case is the direction a fallback to the old inline matcher would break
    # (an exact entry was covered without loading anything).
    _ck_map = {"src/dirdecl": [1], "pkg/a.py": [2]}
    check("ck1 covering_key: a slash-less directory entry covers a file under it",
          M.covering_key(_ck_map, "src/dirdecl/mod.ts") == "src/dirdecl",
          repr(M.covering_key(_ck_map, "src/dirdecl/mod.ts")))
    check("ck2 covering_key: a shared-prefix sibling of a slash-less directory "
          "entry is not covered",
          M.covering_key(_ck_map, "src/dirdecl-old/mod.ts") is None,
          repr(M.covering_key(_ck_map, "src/dirdecl-old/mod.ts")))
    _ck_real = M._load_scripts_module
    _ck_saved = dict(M._TASK_RULE_LIB)
    M._TASK_RULE_LIB.update({"tried": False, "mod": None})
    M._load_scripts_module = lambda name, filename: None
    try:
        _ck_dir = M.covering_key(_ck_map, "src/dirdecl/mod.ts")
        _ck_file = M.covering_key(_ck_map, "pkg/a.py")
    finally:
        M._load_scripts_module = _ck_real
        M._TASK_RULE_LIB.update(_ck_saved)
    check("ck3 covering_key returns None - uncovered, the loud direction - for "
          "a directory entry AND an exact entry when the coverage rule cannot "
          "be loaded: %r" % ((_ck_dir, _ck_file),),
          _ck_dir is None and _ck_file is None)

    # The coverage rule is loaded once per process, and not at all for an empty
    # map: guard-bash-writes asks covering_key once per written path.
    _ck_calls = []
    _ck_saved2 = dict(M._TASK_RULE_LIB)
    M._TASK_RULE_LIB.update({"tried": False, "mod": None})

    def _ck_counting(name, filename):
        _ck_calls.append(name)
        return _ck_real(name, filename)
    M._load_scripts_module = _ck_counting
    try:
        _ck_empty = M.covering_key({}, "src/dirdecl/mod.ts")
        _ck_after_empty = len(_ck_calls)
        M.covering_key(_ck_map, "src/dirdecl/mod.ts")
        M.covering_key(_ck_map, "pkg/a.py")
        _ck_after_two = len(_ck_calls)
    finally:
        M._load_scripts_module = _ck_real
        M._TASK_RULE_LIB.update(_ck_saved2)
    check("ck4 covering_key over an empty map answers None and loads nothing: "
          "%r" % ((_ck_empty, _ck_after_empty),),
          _ck_empty is None and _ck_after_empty == 0)
    check("ck5 two covering_key calls load _task_outputs once: %r" % (_ck_calls,),
          _ck_after_two == 1 and _ck_calls == ["_task_outputs"])

    # --- tb: a task worktree's binding, read from the marker -----------------
    import _worktrees as _wtmod
    check("tb1 the marker file name this hook reads is the one the writer "
          "uses - two copies of a name, pinned by comparison",
          M.TASK_MARKER_FILE == _wtmod.PROVENANCE_FILE,
          "%r vs %r" % (M.TASK_MARKER_FILE, _wtmod.PROVENANCE_FILE))
    _tb = tempfile.mkdtemp(prefix="config-tb-")
    try:
        _tb_repo = os.path.join(_tb, "tb-repo")
        _harness.git(None, "init", "-q", _tb_repo)
        _harness.git(_tb_repo, "commit", "-q", "--allow-empty", "-m", "base")

        def _tb_tree(name, marker):
            """A real linked worktree: git, not the tree's `.git` file, names
            its admin directory."""
            tree = os.path.join(_tb, name)
            _harness.git(_tb_repo, "worktree", "add", "-q", "--detach", tree)
            admin = M._admin_of_tree(tree)
            if marker is not None:
                with open(os.path.join(admin, M.TASK_MARKER_FILE), "w") as fh:
                    fh.write(marker if isinstance(marker, str)
                             else json.dumps(marker))
            return tree
        _plain = os.path.join(_tb, "plain")
        os.makedirs(os.path.join(_plain, ".git"))
        check("tb2 an ordinary checkout is not bound",
              M.task_binding(_plain, "p.json") == {"bound": False})
        check("tb3 a linked worktree with no marker is not bound",
              M.task_binding(_tb_tree("nomark", None), "p.json")
              == {"bound": False})
        check("tb4 a PHASE marker (no taskId) is not bound",
              M.task_binding(_tb_tree("phase", {"createdBy": "audit",
                                                "phaseId": "P1"}), "p.json")
              == {"bound": False})
        _got = M.task_binding(_tb_tree("junk", "{not json"), "p.json")
        check("tb5 an unreadable marker is bound-and-broken, never 'not bound': %r"
              % (_got,), _got.get("bound") is True and bool(_got.get("error")))
        _got = M.task_binding(_tb_tree("nophase", {
            "createdBy": "audit", "taskId": "T1"}), "p.json")
        check("tb6 a task marker with no phaseTree is broken: %r" % (_got,),
              _got.get("bound") is True and bool(_got.get("error")))
        check("tb7 bound_worktrees of a repository with no linked worktree is "
              "empty", M.bound_worktrees(_plain) == [])

        def _tb_phase_tree(name, status):
            tree = os.path.join(_tb, name)
            os.makedirs(tree)
            with open(os.path.join(tree, "p.json"), "w") as fh:
                json.dump({"meta": {"version": 2}, "fileIndex": {},
                           "phases": [{"id": "P1", "status": "in_progress",
                                       "tasks": [{"id": "T1", "status": status,
                                                  "files": []}]}]}, fh)
            return tree
        for _tb_status in ("pending", "done", "blocked"):
            _ptree = _tb_phase_tree("phase-" + _tb_status, _tb_status)
            _got = M.task_binding(_tb_tree("wt-" + _tb_status, {
                "createdBy": "audit", "taskId": "T1", "phaseTree": _ptree}),
                "p.json")
            _want = ("task T1 is %r in phase tree %s, not in_progress"
                     % (_tb_status, _ptree))
            check("tb8 a task the phase tree's plan holds as %s binds the tree "
                  "to an error that says so, never to a scope: %r"
                  % (_tb_status, _got),
                  _got == {"bound": True, "error": _want})
        _ptree = _tb_phase_tree("phase-running", "in_progress")
        _got = M.task_binding(_tb_tree("wt-running", {
            "createdBy": "audit", "taskId": "T1", "phaseTree": _ptree}), "p.json")
        check("tb9 ALLOW: the same marker over an in_progress task binds to its "
              "scope: %r" % (_got,),
              _got.get("bound") is True and not _got.get("error")
              and _got.get("taskId") == "T1" and _got.get("phaseTree") == _ptree)
        _ptree = _tb_phase_tree("phase-other", "in_progress")
        _got = M.task_binding(_tb_tree("wt-other", {
            "createdBy": "audit", "taskId": "T9", "phaseTree": _ptree}), "p.json")
        check("tb10 a marker naming a task the plan does not hold is an error "
              "that names the task and the tree: %r" % (_got,),
              _got.get("bound") is True and "T9" in (_got.get("error") or "")
              and _ptree in (_got.get("error") or ""))
        _tb_all = M.bound_worktrees(_tb_repo, every=True)
        _tb_own = M.bound_worktrees(_tb_repo)
        check("tb10c bound_worktrees(every=True) lists every task worktree of "
              "the repository whatever phase tree its marker names, where "
              "the phase-tree reading lists none of them here: %r %r"
              % (_tb_all, _tb_own),
              _tb_own == []
              and set(w["taskId"] for w in _tb_all) >= set(("T1", "T9")))
        _tb_plan = json.dumps({"meta": {"version": 2}, "fileIndex": {},
                               "phases": [{"id": "P1", "status": "in_progress",
                                           "title": "One", "tasks": [
                                               {"id": "T1", "status": "in_progress",
                                                "files": []}]}]}, indent=2)
        _tb_bad = {}
        for _tb_kind, _tb_old, _tb_new in (
                ("twice", '"title": "One",',
                 '"title": "One",\n      "title": "Uno",'),
                ("markers", '"tasks": [', '<<<<<<< ours\n      "tasks": [')):
            assert _tb_plan.count(_tb_old) == 1, _tb_old
            _ptree = os.path.join(_tb, "phase-" + _tb_kind)
            os.makedirs(_ptree)
            with open(os.path.join(_ptree, "p.json"), "w") as fh:
                fh.write(_tb_plan.replace(_tb_old, _tb_new, 1))
            _tb_bad[_tb_kind] = (_ptree, M.task_binding(_tb_tree(
                "wt-" + _tb_kind, {"createdBy": "audit", "taskId": "T1",
                                   "phaseTree": _ptree}), "p.json"))

        def _tb_unreadable(kind, named):
            ptree, got = _tb_bad[kind]
            err = got.get("error") or ""
            return (got.get("bound") is True and "taskId" not in got
                    and "cannot be read" in err and ptree in err
                    and named in err and "does not hold" not in err)
        check("tb10b RED-FIRST: a marker over a phase tree whose plan will not "
              "read - a key written twice, or a conflict left in it - binds to "
              "an error naming that problem (the pointer, or the parse), never "
              "to 'does not hold', which sends the reader to the wrong repair, "
              "and never to the copy JSON's reader keeps: %r"
              % ([g for _p, g in _tb_bad.values()],),
              _tb_unreadable("twice", "/phases/0/title")
              and _tb_unreadable("markers", "cannot be read as a plan"))
        # task_covered_files: the one coverage reader both gate arms ask.
        _cv_phase = os.path.join(_tb, "phase-cover")
        os.makedirs(_cv_phase)
        with open(os.path.join(_cv_phase, "p.json"), "w") as fh:
            json.dump({"meta": {"version": 2}, "fileIndex": {},
                       "phases": [{"id": "P1", "status": "in_progress", "tasks": [
                           {"id": "T1", "status": "in_progress",
                            "files": ["src/mine.ts"]},
                           {"id": "T2", "status": "in_progress",
                            "files": ["src/theirs.ts"]}]}]}, fh)
        _cv_wt = _tb_tree("wt-cover", {"createdBy": "audit", "taskId": "T1",
                                       "phaseTree": _cv_phase})
        with open(os.path.join(_cv_wt, "p.json"), "w") as fh:
            json.dump({"meta": {"version": 2}, "fileIndex": {},
                       "phases": [{"id": "P1", "status": "in_progress", "tasks": [
                           {"id": "T1", "status": "pending",
                            "files": ["src/mine.ts"]},
                           {"id": "T2", "status": "in_progress",
                            "files": ["src/stale.ts"]}]}]}, fh)
        check("tb11 a bound tree's coverage is the bound task's files out of "
              "the PHASE tree's plan - not the worktree's own copy, where that "
              "task is pending and a stopped sibling still runs: %r"
              % (sorted(M.task_covered_files(_cv_wt, "p.json")),),
              sorted(M.task_covered_files(_cv_wt, "p.json")) == ["src/mine.ts"])
        check("tb12 a tree whose binding cannot be proved covers nothing, "
              "although its own copy of the plan runs a task",
              M.task_covered_files(_tb_tree("wt-broken", {
                  "createdBy": "audit", "taskId": "T9",
                  "phaseTree": _cv_phase}), "p.json") == {})
        check("tb13 an ordinary tree's coverage is its running tasks' files, "
              "exactly in_progress_task_map's answer",
              M.task_covered_files(_cv_phase, "p.json")
              == M.in_progress_task_map(_cv_phase, "p.json")
              and sorted(M.task_covered_files(_cv_phase, "p.json"))
              == ["src/mine.ts", "src/theirs.ts"])
        check("tb14 the output reader follows the same rule: a broken binding "
              "and an unbound tree",
              M.task_covered_outputs(_tb_tree("wt-broken2", {
                  "createdBy": "audit", "taskId": "T9",
                  "phaseTree": _cv_phase}), "p.json") == []
              and M.task_covered_outputs(_cv_phase, "p.json")
              == M.in_progress_outputs(_cv_phase, "p.json"))
        # declaring_tasks: a task reaching one file through a directory AND
        # through the file itself is one row, promoted to direct.
        _dt_phase = os.path.join(_tb, "phase-declaring")
        os.makedirs(_dt_phase)
        with open(os.path.join(_dt_phase, "p.json"), "w") as fh:
            json.dump({"meta": {"version": 2}, "fileIndex": {},
                       "phases": [{"id": "P1", "status": "in_progress", "tasks": [
                           {"id": "T1", "status": "pending",
                            "files": ["src/", "src/a.ts"]},
                           {"id": "T2", "status": "pending",
                            "files": ["src/"]}]}]}, fh)
        _dt_got = M.declaring_tasks(_dt_phase, "p.json", "src/a.ts")
        check("dt1 one task listing both a directory and the exact file is "
              "reported once, as direct: %r" % (_dt_got,),
              [(d["taskId"], d["entry"], d["direct"]) for d in _dt_got]
              == [("T1", "src/a.ts", True), ("T2", "src/", False)])
    finally:
        _harness.remove_tree(_tb)

    # dd: where a copying command puts its bytes, read off its words. The one
    # reader the shell-write guards ask, so a `cp` and a redirect are placed by
    # the same rules.
    _dd = [
        (["cp", "a.webp", "public/x.webp"], ["public/x.webp"]),
        (["mv", "-t", "out", "a", "b"], ["out/a", "out/b"]),
        (["cp", "--target-directory=out", "a"], ["out/a"]),
        (["install", "-m", "644", "a", "bin/a"], ["bin/a"]),
        (["tee", "-a", "f1", "f2"], ["f1", "f2"]),
        (["env", "A=1", "cp", "a", "b"], ["b"]),
        (["sudo", "mv", "a", "b"], ["b"]),
        (["ls", "-la"], []),
    ]
    _dd_got = [(w, M.copy_destinations(w)) for w, _want in _dd]
    check("dd1 cp/mv/install/tee destinations are named past wrappers and "
          "value-taking options, and a non-copying command names none: %r"
          % (_dd_got,),
          all(M.copy_destinations(w) == want for w, want in _dd))
    _dd_none = [["cp", "only-one"], ["mv"], ["install", "-m"], None]
    check("dd2 a copy whose destination cannot be read answers None, never a "
          "guess: %r" % ([M.copy_destinations(w) for w in _dd_none],),
          all(M.copy_destinations(w) is None for w in _dd_none))
    # The one reader carries the spellings a copy's destination turns on: a
    # directory install writes no file, -T names the file itself, a slash or
    # several sources mean a directory, and the disk seam places a slashless
    # directory operand.
    _dd_more = [
        (["install", "-d", "bin"], []),
        (["install", "-T", "a", "bin/"], ["bin"]),
        (["cp", "a.py", "src/"], ["src/a.py"]),
        (["cp", "a.py", "b.py", "src"], ["src/a.py", "src/b.py"]),
        (["ln", "-s", "a", "b"], ["b"]),
    ]
    _dd_more_got = [(w, M.copy_destinations(w)) for w, _want in _dd_more]
    check("dd3 install -d, -T, a slash-ended or multi-source directory and ln "
          "are read where the bytes land: %r" % (_dd_more_got,),
          all(M.copy_destinations(w) == want for w, want in _dd_more))
    _dd_disk = M.copy_destinations(["cp", "a.py", "src"],
                                   is_dir=lambda word: word == "src")
    check("dd4 a slashless operand the disk says is a directory takes the "
          "source's name inside it: %r" % (_dd_disk,), _dd_disk == ["src/a.py"])
    # A whole copy of a source SPELLED WITH A TRAILING SLASH into a directory
    # that exists: BSD cp (macOS) copies the source's contents into it, GNU cp
    # copies the source itself under it. The reader follows the cp this machine
    # runs, and both readings are pinned whatever the host.
    _dd_listing = (lambda source, dest: ["k.py"])
    _dd_prev = M.CP_SLASH_COPIES_CONTENTS
    try:
        M.CP_SLASH_COPIES_CONTENTS = True
        _dd_bsd = M.copy_destinations(["cp", "-r", "src/", "lib"],
                                      is_dir=lambda w: w == "lib",
                                      files_of=_dd_listing)
        _dd_bsd_bare = M.copy_destinations(["cp", "-r", "src", "lib"],
                                           is_dir=lambda w: w == "lib",
                                           files_of=_dd_listing)
        M.CP_SLASH_COPIES_CONTENTS = False
        _dd_gnu = M.copy_destinations(["cp", "-r", "src/", "lib"],
                                      is_dir=lambda w: w == "lib",
                                      files_of=_dd_listing)
    finally:
        M.CP_SLASH_COPIES_CONTENTS = _dd_prev
    check("dd5 a trailing-slash source copied whole into an existing "
          "directory lands as its contents under BSD cp and under its own name "
          "under GNU cp; a bare source lands under its name either way: "
          "%r" % ((_dd_bsd, _dd_bsd_bare, _dd_gnu),),
          _dd_bsd == ["lib/k.py"] and _dd_bsd_bare == ["lib/src/k.py"]
          and _dd_gnu == ["lib/src/k.py"])

    # (cw) the command's own window: a start noted at Pre, a path judged by it.
    import tempfile
    cw_root = tempfile.mkdtemp(prefix="cfg-cw-")
    try:
        cw_cfg = M._deep_merge(M.DEFAULTS, {})
        cw_main = {"session_id": "s1"}
        cw_sub = {"session_id": "s1", "agent_id": "agent-x"}
        check("cw1 no recorded start reads as None, never as now: %r"
              % (M.call_start(cw_root, cw_cfg, cw_main),),
              M.call_start(cw_root, cw_cfg, cw_main) is None
              and M.changed_in_window(cw_root, None) is None)
        M.record_call_start(cw_root, cw_cfg, cw_main, now=1000.0)
        M.record_call_start(cw_root, cw_cfg, cw_sub, now=2000.0)
        check("cw2 a start is kept per writer, the main agent apart from a "
              "subagent of the same session: %r"
              % ((M.call_start(cw_root, cw_cfg, cw_main),
                  M.call_start(cw_root, cw_cfg, cw_sub)),),
              M.call_start(cw_root, cw_cfg, cw_main) == 1000.0
              and M.call_start(cw_root, cw_cfg, cw_sub) == 2000.0
              and M.writer_key(cw_main) != M.writer_key(cw_sub))
        # A start recorded with the call's id is one write of one record: a
        # second write adding the id would leave a window in which the record
        # names no call. Counted, so a writer that wrote twice turns this red.
        cw_real_write, cw_writes = M.atomic_write_text, []

        def cw_counting(path, text):
            cw_writes.append(text)
            return cw_real_write(path, text)
        M.atomic_write_text = cw_counting
        try:
            cw_path = M.record_call_start(cw_root, cw_cfg, cw_main, now=3000.0,
                                          call="toolu_x")
        finally:
            M.atomic_write_text = cw_real_write
        with open(cw_path, "r", encoding="utf-8") as fh:
            cw_held = json.load(fh)
        cw_read = (M.call_start(cw_root, cw_cfg, cw_main),
                   M.call_start(cw_root, cw_cfg, cw_main, call="toolu_x"),
                   M.call_start(cw_root, cw_cfg, cw_main, call="toolu_y"))
        M.record_call_start(cw_root, cw_cfg, cw_main, now=4000.0)
        cw_unnamed = (M.call_start(cw_root, cw_cfg, cw_main),
                      M.call_start(cw_root, cw_cfg, cw_main, call="toolu_x"))
        check("cw5 a start recorded with its call's id is written once, the "
              "moment and the id in one record; read for that call it is the "
              "moment, for another call or from a record naming none it is "
              "None, and read for no call it is the moment either way "
              "(writes, record, reads, unnamed record): %r"
              % ((cw_writes, cw_held, cw_read, cw_unnamed),),
              len(cw_writes) == 1
              and cw_held == {"at": 3000.0, M.CALL_ID_KEY: "toolu_x"}
              and cw_read == (3000.0, 3000.0, None)
              and cw_unnamed == (4000.0, None))
        # A record holding valid JSON that is not an object, or a moment that
        # is a boolean, is no start - and reading it never raises, for the
        # guard's reading or for a call's.
        cw_bad = []
        for cw_text in ("[1]", "5", "null", '"x"', '{"at": true}'):
            with open(cw_path, "w", encoding="utf-8") as fh:
                fh.write(cw_text)
            cw_bad.append(_harness.attempt(M.call_start, cw_root, cw_cfg,
                                           cw_main))
            cw_bad.append(_harness.attempt(M.call_start, cw_root, cw_cfg,
                                           cw_main, call="toolu_x"))
        check("cw6 a call-start record that is not an object, or whose moment "
              "is a boolean, reads as no start for the guard and for a call, "
              "and never raises: %r" % (cw_bad,),
              cw_bad == [(True, None)] * 10)
        cw_file = os.path.join(cw_root, "f.txt")
        with open(cw_file, "w", encoding="utf-8") as fh:
            fh.write("x")
        os.utime(cw_file, (5000.0, 5000.0))
        check("cw3 a path is the call's only if it changed at or after the "
              "start, within the stated slack; an unreadable path is unknown",
              M.changed_in_window(cw_file, 5000.0 + M.WINDOW_SLACK_SECONDS)
              is True
              and M.changed_in_window(cw_file, 5000.0 + M.WINDOW_SLACK_SECONDS
                                      + 1) is False
              and M.changed_in_window(os.path.join(cw_root, "gone"), 1.0)
              is None)
        check("cw4 the window note names both candidates and orders nothing: %r"
              % (M.window_note(["sess-A"]),),
              M.window_note(["sess-A"]) == "changed during this command; this "
              "session or sess-A wrote it")
    finally:
        import shutil
        shutil.rmtree(cw_root, ignore_errors=True)

    # (hq) a `<<` the shell reads as text - inside quotes - opens no heredoc,
    # so the lines after it stay command text even when one of them happens to
    # spell the would-be delimiter.
    _rm = "rm -rf " + "x"
    hq_quoted = M.split_heredocs('echo "a<<b"\n%s\nb' % _rm)
    check("hq1 a double-quoted `<<` opens no heredoc: the next line is kept as "
          "command text: %r" % (hq_quoted,),
          _rm in hq_quoted[0] and hq_quoted[1:] == ([], []))
    hq_single = M.split_heredocs("echo 'it is <<EOF here'\n%s\nEOF" % _rm)
    check("hq2 ...and so does a single-quoted one: %r" % (hq_single,),
          _rm in hq_single[0])
    hq_real = M.split_heredocs("cat <<b > f\n%s\nb" % _rm)
    check("hq3 SECOND DIRECTION: a real heredoc into a file is still lifted out "
          "of the text: %r" % (hq_real,),
          _rm not in hq_real[0] and hq_real[1:] == ([], []))
    hq_after = M.split_heredocs('echo "x<<y" && cat <<EOF > f\n%s\nEOF' % _rm)
    check("hq4 ...including one that follows a quoted `<<` on the same line: %r"
          % (hq_after,), _rm not in hq_after[0])
    _far = "cat <<'EOF' | python3 x.py --technical -\n%s\nEOF" % _rm
    hq_far = M.split_heredocs(_far, pipe_data=True)
    check("hq5 with pipe_data, a quoted-delimiter body `cat` pipes to a plain "
          "script run is data, graded by the reader that grades the same script "
          "as a heredoc head: %r" % (hq_far,),
          _rm not in hq_far[0] and hq_far[1:] == ([], []))
    hq_strict = M.split_heredocs(_far)
    hq_env = M.split_heredocs("export NODE_OPTIONS='-r /dev/stdin'; cat <<'EOF' "
                              "| node e.js\n%s\nEOF" % _rm, pipe_data=True)
    hq_awk = M.split_heredocs("awk '{system($0)}' <<'EOF' | python3 x.py -\n%s\n"
                              "EOF" % _rm, pipe_data=True)
    check("hq7 ...while without it the same body stays shell, and an "
          "interpreter option assigned in the command or a head other than "
          "`cat` keeps it with it: %r" % ((hq_strict[2], hq_env[2], hq_awk),),
          hq_strict[2] == [_rm] and hq_env[2] == [_rm]
          and _rm in "\n".join([hq_awk[0]] + hq_awk[1] + hq_awk[2]))
    _pd = dict(pipe_data=True)
    hq_shell = M.split_heredocs("cat <<'EOF' | bash\n%s\nEOF" % _rm, **_pd)
    hq_code = M.split_heredocs("cat <<'EOF' | python3 -\n%s\nEOF" % _rm, **_pd)
    hq_two = M.split_heredocs("cat <<'EOF' | python3 x.py - | sh\n%s\nEOF" % _rm,
                              **_pd)
    hq_live = M.split_heredocs("cat <<EOF | python3 x.py -\n$(%s)\nEOF" % _rm,
                               **_pd)
    hq_house = M.split_heredocs("git commit -m \"$(cat <<'EOF'\n%s\nEOF\n)\""
                                % _rm)
    check("hq8 a heredoc inside a double-quoted `$( )` is a heredoc - the shell "
          "reads commands there - so the house commit-message form is still "
          "lifted: %r" % (hq_house,), _rm not in hq_house[0])

    # (pf) An exact outer wrapper's floor words survive an uncertain inner one.
    pf_rest, pf_cands = M.program_candidates(
        ["env", "-u", "python3", "timeout", "--weird", "cat"])
    check("pf1 an uncertain inner wrapper keeps the floor candidates the exact "
          "outer one collected, beside its own fallback: %r"
          % ((pf_rest, pf_cands),),
          pf_rest == ["cat"] and "cat" in pf_cands and "python3" in pf_cands)
    pf_exact = M.program_candidates(["sudo", "env", "FOO=1", "git"])
    check("pf2 SECOND DIRECTION: an exact chain still narrows to its program "
          "word: %r" % (pf_exact,),
          pf_exact[0] == ["git"] and set(pf_exact[1]) == {"git"})

    # (ce) `cd`'s target is the word the shell reads, or no answer.
    _base = os.path.join(os.sep, "base")
    ce = M.effective_cwd
    check("ce1 an escaped blank keeps the space in the cd target: %r"
          % (ce("cd a\\ b && x", _base),),
          ce("cd a\\ b && x", _base) == os.path.join(_base, "a b"))
    check("ce2 a doubled backslash before a blank is an escaped backslash and a "
          "word break to the shell, so there is no single target: %r"
          % (ce("cd a\\\\ b && x", _base),), ce("cd a\\\\ b && x", _base) is None)
    check("ce3 an escaped leading dash is an option to cd, not a directory: %r"
          % (ce("cd \\-d && x", _base),), ce("cd \\-d && x", _base) is None)
    check("ce4 a backslash before an ordinary character stays literal, so a "
          "Windows path is one word: %r" % (ce("cd C:\\work\\repo && x", _base),),
          ce("cd C:\\work\\repo && x", _base)
          == os.path.normpath(os.path.join(_base, "C:\\work\\repo")))
    check("ce5 a bracket is read literally (a route directory such as "
          "`[locale]`), as SECURITY.md states: %r"
          % (ce("cd app/[locale] && x", _base),),
          ce("cd app/[locale] && x", _base)
          == os.path.join(_base, "app", "[locale]"))
    check("hq6 ...while every other far side keeps it as shell, as before: a "
          "shell, an interpreter reading its program from stdin, a second pipe "
          "and a live substitution: %r"
          % ((hq_shell[2], hq_code[2], hq_two[2], hq_live[2]),),
          hq_shell[2] == [_rm] and hq_code[2] == [_rm]
          and hq_two[2] == [_rm] and hq_live[2] == ["$(%s)" % _rm])


def _payload_bytes(reason_prefix, decision, reason):
    """What a hook printed for a decision, spelled out as the literal bytes
    `json.dumps` produced for the three hooks before they shared one pair."""
    return ('{"hookSpecificOutput": {"hookEventName": "PreToolUse", '
            '"permissionDecision": "%s", "permissionDecisionReason": '
            '"%s%s"}}\n' % (decision, reason_prefix, reason))


def _printed_by(fn, stdin_text=""):
    """`(stdout, exit code)` of one call into a hook that prints and exits."""
    import io
    saved = (sys.stdin, sys.stdout)
    sys.stdin, sys.stdout = io.StringIO(stdin_text), io.StringIO()
    code = None
    try:
        try:
            fn()
        except SystemExit as exc:
            code = exc.code
        return sys.stdout.getvalue(), code
    finally:
        sys.stdin, sys.stdout = saved


def _shared_payload_cases(check):
    import _loader
    hooks = dict((name, _loader.load(os.path.join(_harness.HOOKS_DIR, name + ".py"),
                                     modname=name.replace("-", "_") + "_payload"))
                 for name in ("guard-edits", "guard-secrets-read", "require-plan"))
    edits, secrets, plan = (hooks["guard-edits"], hooks["guard-secrets-read"],
                            hooks["require-plan"])

    def ask_through_main(mod, decide_signature):
        saved = mod.decide
        mod.decide = decide_signature
        try:
            return _printed_by(mod.main, "{}")
        finally:
            mod.decide = saved

    got = [
        ("guard-edits deny", _printed_by(lambda: edits.block("why")),
         _payload_bytes("[guard-edits] ", "deny", "why")),
        ("guard-edits ask", _printed_by(lambda: edits.ask("why")),
         _payload_bytes("[guard-edits] ", "ask", "why")),
        ("guard-secrets-read deny", _printed_by(lambda: secrets.block("why")),
         _payload_bytes("[guard-secrets-read] ", "deny", "why")),
        ("guard-secrets-read deny, already signed by the plan gate",
         _printed_by(lambda: secrets.block(secrets.PLAN_GATE_TAG + "why")),
         _payload_bytes("[plan gate] ", "deny", "why")),
        ("guard-secrets-read ask",
         ask_through_main(secrets, lambda data: ("ask", "why")),
         _payload_bytes("[guard-secrets-read] ", "ask", "why")),
        ("require-plan deny", _printed_by(lambda: plan.block("why")),
         _payload_bytes("[require-plan] ", "deny", "why")),
        ("require-plan ask",
         ask_through_main(plan, lambda data, event=None: ("ask", "why")),
         _payload_bytes("[require-plan] ", "ask", "why")),
    ]
    wrong = [(label, out) for label, (out, code), want in got
             if out != want or code != 0]
    check("the shared deny and ask payloads are byte-identical to what guard-edits, "
          "guard-secrets-read and require-plan printed at 571becfd: %r"
          % (wrong,), not wrong and len(got) == 7)

    # The pair itself, apart from any hook: the reason is passed through as given
    # (the caller signs it) and the two decisions differ in that word alone.
    deny, ask = M.deny_payload("r"), M.ask_payload("r")
    check("deny_payload and ask_payload differ only in permissionDecision: %r"
          % ((deny, ask),),
          deny["hookSpecificOutput"].pop("permissionDecision") == "deny"
          and ask["hookSpecificOutput"].pop("permissionDecision") == "ask"
          and deny == ask
          and deny["hookSpecificOutput"]["permissionDecisionReason"] == "r")


GIT_PATH_PAIR_CLAUSE = ("git_to_plan/plan_to_git over member project, "
                        "gitRoot-below-project, same dir, outside path, "
                        "path == offset, symlinked project")


def _git_path_pair_cases(check):
    """The one door between git's spelling of a path and the plan's.

    Real directories, because the pair resolves both ends before comparing them
    and a symlinked project is one of the topologies it must survive. No git is
    run here: the pair is arithmetic over two resolved directories, and the
    sites' own suites drive it through a real `git init`.
    """
    root = Path(_harness.fixture_root("cfg-gitpath-"))
    repo = root / "repo"                          # a checkout holding a member
    member = repo / "member"                      # project at `member/`
    proj = root / "proj"                          # a project whose checkout is
    below = proj / "test"                         # `test/` below it
    same = root / "same"                          # project == checkout
    for d in (member / "src", below / "src", same / "a"):
        d.mkdir(parents=True)
    g2p, p2g = M.git_to_plan, M.plan_to_git

    def label(n, which):
        return "gp%d %s (%s)" % (n, GIT_PATH_PAIR_CLAUSE, which)

    got1 = (g2p("member/src/a.py", str(repo), str(member)),
            p2g("src/a.py", str(repo), str(member)),
            p2g("src/", str(repo), str(member)),
            g2p("member/src/", str(repo), str(member)))
    check(label(1, "member project: a checkout path loses the member prefix "
                   "and a plan entry gains it, a directory keeps its slash: %r"
                % (got1,)),
          got1 == ("src/a.py", "member/src/a.py", "member/src/", "src/"))

    got2 = (g2p("src/a.py", str(below), str(proj)),
            p2g("test/src/a.py", str(below), str(proj)),
            p2g("README.md", str(below), str(proj)))
    check(label(2, "gitRoot below the project: a checkout path gains the test/ "
                   "prefix, a plan entry loses it, and an entry outside the "
                   "checkout has no pathspec: %r" % (got2,)),
          got2 == ("test/src/a.py", "src/a.py", None))

    got3 = (g2p("a/b.py", str(same), str(same)),
            p2g("a/b.py", str(same), str(same)))
    check(label(3, "the same directory is the identity both ways: %r" % (got3,)),
          got3 == ("a/b.py", "a/b.py"))

    got4 = (g2p("other.py", str(repo), str(member)),
            p2g("../other.py", str(same), str(same)))
    check(label(4, "a checkout path outside the project is spelled with ../ so "
                   "it cannot equal the declared entry `other.py`, and a plan "
                   "entry outside the checkout has no pathspec: %r" % (got4,)),
          got4 == ("../other.py", None))

    got5 = (g2p("member", str(repo), str(member)),
            g2p("memberX/a.py", str(repo), str(member)),
            p2g(".", str(repo), str(member)),
            p2g("test", str(below), str(proj)))
    check(label(5, "a path equal to the offset is the project itself, a sibling "
                   "sharing the offset as a string prefix stays outside, and the "
                   "project entry is the offset: %r" % (got5,)),
          got5 == (".", "../memberX/a.py", "member", "."))

    link_proj, link_repo = root / "link-member", root / "link-repo"
    try:
        os.symlink(str(member), str(link_proj), target_is_directory=True)
        os.symlink(str(repo), str(link_repo), target_is_directory=True)
        refused = None
    except (OSError, NotImplementedError, AttributeError) as exc:
        refused = "%s: %s" % (type(exc).__name__, exc)
    if refused is not None:
        _harness.skip(check, "gp6", "os.symlink is refused here (%s)" % (refused,),
                      True)
    else:
        got6 = (g2p("member/src/a.py", str(repo), str(link_proj)),
                p2g("src/a.py", str(repo), str(link_proj)),
                g2p("member/src/a.py", str(link_repo), str(member)),
                p2g("src/a.py", str(link_repo), str(link_proj)))
        check(label(6, "a symlinked project or checkout spells the same as the "
                       "real one: %r" % (got6,)),
              got6 == ("src/a.py", "member/src/a.py", "src/a.py",
                       "member/src/a.py"))

    got7 = (g2p("src/a.py", str(repo), str(member), cwd=str(member)),
            p2g("src/a.py", str(repo), str(member), cwd=str(member)),
            g2p("../other.py", str(repo), str(member), cwd=str(member)))
    check(label(7, "a listing git ran from the project (ls-files, ls-tree, "
                   "--relative) says so through cwd, and its output is read from "
                   "there rather than from the checkout's top: %r" % (got7,)),
          got7 == ("src/a.py", "src/a.py", "../other.py"))

    escaped = "member/caf\\303\\251 x.py"
    got8 = g2p(escaped, str(repo), str(member))
    check(label(8, "a path git quoted keeps its backslash escapes byte for "
                   "byte, so a porcelain line rebased through the pair still "
                   "reads back as the same file: %r" % (got8,)),
          got8 == "caf\\303\\251 x.py")

    _harness.git(None, "init", "-q", str(repo), prefix=("git",))
    tops = (M.checkout_top(str(member)), M.checkout_top(str(repo)),
            M.checkout_top(str(root / "no-such-dir")))
    check(label(9, "checkout_top answers git's own top for a member directory "
                   "and for the checkout itself, and None for a directory git "
                   "cannot be run in: %r" % (tops,)),
          tops[0] == os.path.realpath(str(repo)) == tops[1]
          and tops[2] is None)


PLACE_FIELDS = (["--show-toplevel"], ["--git-dir"], ["--git-common-dir"],
                ["--show-toplevel", "--git-common-dir"])


def _git_standing_cases(check):
    """The place memo behind `_git_rev_parse`: a kept answer is handed back
    with no process, and never once the disk it rests on has changed.

    Every answer the memo gives is compared with git asked fresh through
    `_ask_rev_parse` - a second, independent computation - so a memo that
    agreed only with itself cannot pass. Each change case first shows that
    git's own answer moved, since a change git does not see cannot tell a
    stale memo from a fresh one."""
    root = Path(os.path.realpath(_harness.fixture_root("cfg-standing-")))
    fresh = M._ask_rev_parse
    calls = []

    def counting(cwd, fields, timeout=5, why=None, unanswered=None):
        calls.append((str(cwd), tuple(fields)))
        return fresh(cwd, fields, timeout, why, **(
            {} if unanswered is None else {"unanswered": unanswered}))

    def git(cwd, *argv):
        return _harness.git(str(cwd) if cwd is not None else None, *argv)

    def disagree(places):
        """Every (place, fields) whose memo answer is not git's fresh one."""
        return [(str(p), f, M._git_rev_parse(p, f), fresh(p, f))
                for p in places for f in PLACE_FIELDS
                if M._git_rev_parse(p, f) != fresh(p, f)]
    try:
        M.forget_git_standing()
        repo = root / "repo"
        (repo / "a" / "b").mkdir(parents=True)
        git(None, "init", "-q", str(repo))
        git(repo, "commit", "-q", "--allow-empty", "-m", "base")
        trees = root / "trees"
        trees.mkdir()
        wt = trees / "w"
        git(repo, "worktree", "add", "-q", "--detach", str(wt))
        places = [repo, repo / "a" / "b", wt]
        first = disagree(places)
        M._ask_rev_parse = counting
        try:
            again = [M._git_rev_parse(p, f) for p in places for f in PLACE_FIELDS]
        finally:
            M._ask_rev_parse = fresh
        check("st1 a place answer is git's own for a checkout, a directory in it "
              "and a linked worktree, and asked again it starts no process: %r"
              % ((first, calls),),
              first == [] and calls == []
              and again == [fresh(p, f) for p in places for f in PLACE_FIELDS])

        # A worktree removed and added again at the same path, under another
        # admin directory: `other/w` is added first, so the second add at
        # `trees/w` gets a suffixed admin name, and once both are gone the
        # third add at `trees/w` gets the plain one.
        other = root / "other"
        other.mkdir()
        git(repo, "worktree", "remove", "--force", str(wt))
        git(repo, "worktree", "add", "-q", "--detach", str(other / "w"))
        git(repo, "worktree", "add", "-q", "--detach", str(wt))
        before = fresh(wt, ["--git-dir"])
        held = M._git_rev_parse(wt, ["--git-dir"])
        git(repo, "worktree", "remove", "--force", str(wt))
        git(repo, "worktree", "remove", "--force", str(other / "w"))
        git(repo, "worktree", "add", "-q", "--detach", str(wt))
        after = fresh(wt, ["--git-dir"])
        check("st2 a worktree removed and added again at the same path is "
              "answered with its new admin directory, never the kept one: %r"
              % ((before, held, after, M._git_rev_parse(wt, ["--git-dir"])),),
              before is not None and after is not None and before != after
              and held == before
              and M._git_rev_parse(wt, ["--git-dir"]) == after)

        deep = repo / "n" / "deep"
        deep.mkdir(parents=True)
        kept = M._git_rev_parse(deep, ["--show-toplevel"])
        git(None, "init", "-q", str(repo / "n"))
        check("st3 a repository initialised between a directory and the top it "
              "had becomes its top: %r"
              % ((kept, disagree([deep]), fresh(deep, ["--show-toplevel"])),),
              kept == fresh(repo, ["--show-toplevel"])
              and fresh(deep, ["--show-toplevel"]) != kept
              and disagree([deep]) == [])

        moved = root / "moved"
        git(None, "init", "-q", str(moved))
        (moved / "sub").mkdir()
        was = M._git_rev_parse(moved / "sub", ["--show-toplevel"])
        os.rename(str(moved), str(root / "moved-away"))
        (moved / "sub").mkdir(parents=True)
        check("st4 a checkout moved away leaves its old directory answered as "
              "git answers it now - no repository - not as the kept top: %r"
              % ((was, M._git_rev_parse(moved / "sub", ["--show-toplevel"])),),
              was is not None
              and fresh(moved / "sub", ["--show-toplevel"]) is None
              and M._git_rev_parse(moved / "sub", ["--show-toplevel"]) is None)

        plain = root / "plain"
        plain.mkdir()
        refused = M.git_place(plain, ["--git-common-dir"])
        del calls[:]
        M._ask_rev_parse = counting
        try:
            refused_again = M.git_place(plain, ["--git-common-dir"])
        finally:
            M._ask_rev_parse = fresh
        check("st7 a refusal with no repository anywhere above is kept: asked "
              "again it starts no process and gives git's own reason again: %r"
              % ((refused, refused_again, calls),),
              refused[0] is None and refused == refused_again and calls == []
              and bool(refused[1]))
        refused = refused[0]
        git(None, "init", "-q", str(plain))
        bare = root / "bare.git"
        git(None, "init", "-q", "--bare", str(bare))
        check("st5 a kept refusal does not outlive a repository initialised "
              "where it was refused, and a bare repository's git dir, which has "
              "no top, "
              "is answered as git answers it: %r"
              % ((refused, disagree([plain]),
                  M._git_rev_parse(bare, ["--git-dir"])),),
              refused is None and disagree([plain]) == []
              and M._git_rev_parse(bare, ["--git-dir"]) is not None
              and M._git_rev_parse(bare, ["--git-dir"])
              == fresh(bare, ["--git-dir"]))

        mine = M._git_rev_parse(repo, ["--git-dir"])
        held_env = os.environ.get("GIT_DIR")
        os.environ["GIT_DIR"] = str(bare)
        try:
            steered = (M._git_rev_parse(repo, ["--git-dir"]),
                       fresh(repo, ["--git-dir"]))
        finally:
            if held_env is None:
                os.environ.pop("GIT_DIR", None)
            else:
                os.environ["GIT_DIR"] = held_env
        check("st6 an environment that steers discovery is answered by git, not "
              "by the answer kept without it: %r" % ((mine, steered),),
              mine is not None and steered[1] != mine
              and steered[0] == steered[1])
    finally:
        M._ask_rev_parse = fresh
        M.forget_git_standing()
        _harness.remove_tree(str(root))


def _git_place_ask_cases(check):
    """When `git_place` asks git a second time after a refused first question.

    The second ask - the fields alone, without `--show-toplevel` - is owed
    only where a top is what git refused: a git directory (a bare repository,
    or the inside of a `.git`) or a checkout configured bare. A refusal that
    is not git's answer at all - a timeout, git not runnable - is asked again
    for nothing, and a timeout asked again doubles the wait the caller set.
    The stubs stand in for `_ask_rev_parse` and keep its contract: a reason
    appended to `why`, and to `unanswered` too where git gave no answer of its
    own, None returned - the contract st12 holds the real asker to."""
    root = Path(os.path.realpath(_harness.fixture_root("cfg-place-ask-")))
    fresh = M._ask_rev_parse
    seen = []

    def timing_out(cwd, fields, timeout=5, why=None, unanswered=None):
        seen.append((str(cwd), tuple(fields), timeout))
        # The timeout is handed back with time still on the caller's clock: a
        # coarse clock - a windows runner's ticks - reads a question that
        # timed out as finishing early, so whether it timed out is the
        # asker's to say, never the clock's. A second ask handed a spent
        # budget gets a negative one; it is counted here, not allowed to
        # crash the suite before st8 reads it.
        time.sleep(max(timeout, 0) / 2)
        reason = ("Command '%r' timed out after %s seconds"
                  % (["git", "-C", str(cwd), "rev-parse"] + list(fields), timeout))
        for said in (why, unanswered):
            if said is not None:
                said.append(reason)
        return None

    def unrunnable(cwd, fields, timeout=5, why=None, unanswered=None):
        seen.append((str(cwd), tuple(fields), timeout))
        for said in (why, unanswered):
            if said is not None:
                said.append("[Errno 2] No such file or directory: 'git'")
        return None

    def refusing_top(refusal):
        """git's refusal of a top, given after spending `spent` seconds of the
        first question's time, then an answer to the fields alone."""
        def ask(cwd, fields, timeout=5, why=None, unanswered=None):
            seen.append((str(cwd), tuple(fields), timeout))
            if "--show-toplevel" in fields:
                time.sleep(spent)
                if why is not None:
                    why.append(refusal)
                return None
            return ["%s-answer" % (f,) for f in fields]
        return ask

    def asks(stub, cwd, fields, timeout):
        M.forget_git_standing()
        del seen[:]
        M._ask_rev_parse = stub
        try:
            got = M.git_place(cwd, fields, timeout)
        finally:
            M._ask_rev_parse = fresh
        return got, list(seen)
    try:
        repo = root / "repo"
        (repo / "a").mkdir(parents=True)
        _harness.git(None, "init", "-q", str(repo))
        bare = root / "bare.git"
        _harness.git(None, "init", "-q", "--bare", str(bare))
        configured = root / "configured"
        (configured / "sub").mkdir(parents=True)
        _harness.git(None, "init", "-q", str(configured))

        budget = 0.2
        spent = 0.05
        once = [("timeout in a checkout",)
                + asks(timing_out, repo / "a", ["--git-dir"], budget),
                ("timeout in a bare repository",)
                + asks(timing_out, bare, ["--git-dir"], budget),
                ("git not runnable",)
                + asks(unrunnable, repo / "a", ["--git-common-dir"], budget)]
        check("st8 a first question that timed out, or that git could not be "
              "run for, is asked once - never again for the fields alone, in "
              "a checkout or in a bare repository - and its reason is "
              "handed back: %r" % (once,),
              all(len(calls) == 1 and got[0] is None and got[1]
                  for _what, got, calls in once))

        english = "fatal: this operation must be run in a work tree"
        localised = ("Schwerwiegend: Diese Operation muss in einem "
                     "Arbeitsverzeichnis ausgeführt werden.")
        retried = [("a bare repository, git's refusal in another language",)
                   + asks(refusing_top(localised), bare, ["--git-dir"], budget),
                   ("a checkout configured bare, the refusal naming a work tree",)
                   + asks(refusing_top(english), configured / "sub",
                          ["--git-dir"], budget)]
        check("st9 a refused top is asked again for the fields alone where a "
              "top is what git refused - a git directory stands there, or the "
              "refusal names a work tree - with no more than what is left of "
              "the first question's time: %r" % (retried,),
              all(len(calls) == 2 and calls[1][1] == ("--git-dir",)
                  and 0 < calls[1][2] <= budget - spent * 0.6
                  and got == (["--git-dir-answer"], "")
                  for _what, got, calls in retried))

        def real(cwd, fields, timeout):
            why, unanswered = [], []
            try:
                got = fresh(cwd, fields, timeout, why, unanswered=unanswered)
            except TypeError as exc:
                return "the asker takes no `unanswered` (%s)" % (exc,)
            return got, why, unanswered
        timed = real(repo / "a", ["--git-dir"], 1e-9)
        refused = real(bare, ["--show-toplevel", "--git-dir"], 5)
        check("st12 the real asker says which refusals are git's own: a "
              "question that did not finish names its reason in `unanswered` "
              "as well as in `why`, and git's refusal of a top in a bare "
              "repository names it in `why` alone: %r" % ((timed, refused),),
              isinstance(timed, tuple) and timed[0] is None
              and len(timed[1]) == 1 and timed[2] == timed[1]
              and "timed out" in timed[1][0]
              and isinstance(refused, tuple) and refused[0] is None
              and len(refused[1]) == 1 and refused[2] == [])
    finally:
        M._ask_rev_parse = fresh
        M.forget_git_standing()
        _harness.remove_tree(str(root))


def _git_witness_cases(check):
    """The facts a kept place answer rests on include the two that change
    git's answer without touching the `.git` entry at the top: a git
    directory appearing between the directory and that top, and the top's
    own `.git/config` (`core.bare`, `core.worktree`). Each case first shows
    git's fresh answer moved, then that the memo moved with it."""
    root = Path(os.path.realpath(_harness.fixture_root("cfg-witness-")))
    fresh = M._ask_rev_parse

    def disagree(places):
        return [(str(p), f, M._git_rev_parse(p, f), fresh(p, f))
                for p in places for f in PLACE_FIELDS
                if M._git_rev_parse(p, f) != fresh(p, f)]
    try:
        M.forget_git_standing()
        repo = root / "repo"
        deep = repo / "x" / "y"
        deep.mkdir(parents=True)
        _harness.git(None, "init", "-q", str(repo))
        kept = M._git_rev_parse(deep, ["--show-toplevel"])
        _harness.git(None, "init", "-q", "--bare", str(repo / "x"))
        check("st10 a git directory made between a directory and the top it "
              "had drops the kept answer, and every place field is answered "
              "as git answers it now: %r"
              % ((kept, fresh(deep, ["--show-toplevel"]), disagree([deep])),),
              kept == fresh(repo, ["--show-toplevel"])
              and fresh(deep, ["--show-toplevel"]) != kept
              and disagree([deep]) == [])

        conf = root / "conf"
        sub = conf / "sub"
        sub.mkdir(parents=True)
        _harness.git(None, "init", "-q", str(conf))
        before = [M._git_rev_parse(sub, f) for f in PLACE_FIELDS]
        _harness.git(str(conf), "config", "core.bare", "true")
        check("st11 a changed .git/config at the top drops the kept answer: a "
              "checkout configured bare after it was answered has no top, as "
              "git says: %r"
              % ((before, fresh(sub, ["--show-toplevel"]), disagree([sub])),),
              before[0] is not None
              and fresh(sub, ["--show-toplevel"]) is None
              and disagree([sub]) == [])
    finally:
        M.forget_git_standing()
        _harness.remove_tree(str(root))


def _standing_kind_cases(check):
    """An arming row says the OWNER wrote it, and the journal keeps the word.

    The prompt hook runs with the session's environment, so the kind the
    journal derives there is `session` role `main` - true of every Bash call
    in that session, and not what the hook knows. The words came from the
    typed prompt; `kind: "owner"` is that fact, and it has to survive
    `_journal_io._normalise` inside a session to be worth anything."""
    journal = M.journal_lib()
    entry = M.standing_entry("arm", "words", "sid-1", "main")
    held = dict((n, os.environ.get(n)) for n in journal.ACTOR_ENV_VARS)
    try:
        for name in journal.ACTOR_ENV_VARS:
            os.environ.pop(name, None)
        os.environ[journal.ENV_SESSION_VAR] = "sid-1"
        row = journal._normalise(entry)
        derived = journal._normalise({"action": "x", "actor": {"via": "hook"}})
    finally:
        for name, val in held.items():
            if val is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = val
    check("sko1 an arming row is written as kind `owner` with no role, inside "
          "a session whose environment alone would say `session`/`main`: %r "
          "vs %r" % (row["actor"], derived["actor"]),
          entry["actor"].get("kind") == "owner"
          and row["actor"].get("kind") == "owner"
          and "role" not in row["actor"]
          and derived["actor"].get("kind") == "session"
          and derived["actor"].get("role") == "main")


def _standing_tie_cases(check):
    """`standing_approval` over rows in `read_all`'s order, `_file` included.

    A `ts` is one second. Two sessions' rows in the same second carry no order
    between them, and `read_all` breaks the tie by file name - a fixed order to
    print in. An arming and a revoking in one second from two sessions is
    therefore read as not armed: the direction that asks before a high-risk
    commit. One session's rows in one second keep the order it wrote them."""
    tick = "2026-11-02T08:00:00Z"
    later = "2026-11-02T08:00:01Z"

    def row(act, ts, writer, n):
        """A row chained after row `n - 1` of its writer's file, as `append`
        writes it: one session's order is its chain."""
        entry = M.standing_entry(act, "words %d" % (n,), writer, None)
        entry.update({"ts": ts, "hash": "%064x" % (n,),
                      "prev": "%064x" % (n - 1,),
                      "_file": "2026-11.%s.jsonl" % (writer,)})
        return entry

    def order(rows):
        return sorted(rows, key=lambda r: (r["ts"], r["_file"]))

    shapes = [
        ("arm and revoke, one second, revoke's file sorting first",
         order([row("arm", tick, "bbb", 1), row("revoke", tick, "aaa", 2)]),
         False),
        ("arm and revoke, one second, arm's file sorting first",
         order([row("arm", tick, "aaa", 1), row("revoke", tick, "bbb", 2)]),
         False),
        ("revoke, then an arming a second later from another session",
         order([row("revoke", tick, "aaa", 1), row("arm", later, "bbb", 2)]),
         True),
        ("one session revokes then arms in one second",
         [row("revoke", tick, "aaa", 1), row("arm", tick, "aaa", 2)],
         True),
        ("one session arms then revokes in one second",
         [row("arm", tick, "aaa", 1), row("revoke", tick, "aaa", 2)],
         False),
    ]
    got = [(what, M.standing_approval(rows)) for what, rows, _want in shapes]
    wrong = [(what, state) for (what, state), (_w, _r, want)
             in zip(got, shapes) if state["armed"] is not want]
    tied = got[0][1]
    check("sp1 an arming and a revoking in one second from two sessions read "
          "as not armed whichever file sorts first, with the revoking's moment "
          "kept; a later second, or one session's own order, still decides: %r"
          % (wrong or got,),
          not wrong and tied["revokedAt"] == tick and tied["row"] is None
          and got[2][1]["row"] == ("%064x" % (2,))[:M.STANDING_REF_CHARS])


# --- the house-form lift ------------------------------------------------------
# Spelled in pieces so the strings that name a destructive operation are not
# typed whole into a command line by whoever edits this file.
_HL_STASH = "git " + "stash drop"
_HL_ENV = "cat " + ".env"
_HL_HARD = "git reset " + "--hard"
_HL_TAG = "git " + "tag v9"
# One body that each guard below refuses when it is read as shell: a
# stash for the history guard, a secret read, a tree-wide reset for
# guard-uncommitted, a tag creation for guard-release - each at the start of
# its own line, which is where a shell reads a command.
_HL_BODY = "Measured on each guard.\n%s\n%s\n%s HEAD\n%s" % (
    _HL_STASH, _HL_ENV, _HL_HARD, _HL_TAG)
# The lift trusts one audit-task carrier: the script inside the plugin root of
# the `_config` under test, at a literal path (forward slashes, so the word a
# shell reads is the same on Windows) or at the `${CLAUDE_PLUGIN_ROOT}`
# spelling. Single-quoted, so a checkout path holding a blank is still one
# word.
_HL_SCRIPT_PATH = os.path.join(_output.PLUGIN_ROOT, "scripts", "manifest",
                               "audit-task.py").replace(os.sep, "/")
_HL_SCRIPT = "'%s'" % _HL_SCRIPT_PATH
_HL_ROOT_SCRIPT = "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py"


def _hl_house(before, after="", body=_HL_BODY, delim="'EOF'"):
    """`(command, the same command with the body lifted)` for one house-form
    argument written after `before`."""
    word = delim.strip("'\"")
    return ('%s"$(cat <<%s\n%s\n%s\n)"%s' % (before, delim, body, word, after),
            '%s"$(cat <<%s\n%s\n)"%s' % (before, delim, word, after))


def _hl_guards():
    """Each guard's reading entry, loaded from the tree under test."""
    import _loader
    repo_hooks = os.path.join(os.path.dirname(_harness.TESTS_DIR), ".claude",
                              "hooks")
    return {
        "hist": _loader.load(os.path.join(_harness.HOOKS_DIR,
                                          "guard-history-rewrite.py"),
                             modname="hl_guard_history_rewrite"),
        "sec": _loader.load(os.path.join(_harness.HOOKS_DIR,
                                         "guard-secrets-read.py"),
                            modname="hl_guard_secrets_read"),
        "unc": _loader.load(os.path.join(repo_hooks, "guard-uncommitted.py"),
                            modname="hl_guard_uncommitted"),
        "rel": _loader.load(os.path.join(repo_hooks, "guard-release.py"),
                            modname="hl_guard_release"),
    }


def _hl_repo():
    """A git repository with a plan that records a task commit, and a dirty
    tree: the state in which each guard's refusal is reachable."""
    root = _harness.fixture_root("hl-")
    _harness.git(None, "init", "-q", root)
    os.makedirs(os.path.join(root, "docs", "audit"))
    for n in range(2):
        with open(os.path.join(root, "f%d" % n), "w") as fh:
            fh.write("x")
        _harness.git(root, "add", "-A")
        _harness.git(root, "commit", "-qm", "c%d" % n)
    sha = _harness.git(root, "rev-parse", "HEAD~1").strip()
    plan = {"meta": {"version": 2}, "phases": [{
        "id": "P0", "title": "t", "status": "done",
        "tasks": [{"id": "P0.1", "title": "t", "status": "done",
                   "commit": sha}]}]}
    with open(os.path.join(root, "docs", "audit", "audit-plan.json"), "w") as fh:
        json.dump(plan, fh)
    _harness.git(root, "add", "-A")
    _harness.git(root, "commit", "-qm", "plan")
    with open(os.path.join(root, "f0"), "w") as fh:
        fh.write("dirty")
    return root


def _hl_verdicts(guards, repo, command):
    """{guard: True when it refuses `command`}, each asked at the entry its hook
    calls: the history and secrets hooks' `decide`, guard-uncommitted's
    `reading` (its `decide` adds only the tree's state, and the tree here is
    dirty), guard-release's `_publishers` (its `decide` adds only the plan's
    bugs)."""
    payload = {"tool_name": "Bash", "cwd": repo,
               "tool_input": {"command": command}}
    return {
        "hist": guards["hist"].decide(payload)[0] == "deny",
        "sec": guards["sec"].decide(payload)[0] in ("block", "ask"),
        "unc": guards["unc"].reading(command)[0] is not None,
        "rel": bool(guards["rel"]._publishers(command, M)),
    }


# The bypasses the phase's reviews measured, each a row on which main's reading
# refused and a reverted design allowed: a written body later run, a reflected
# message, a quote context the lift must not trust, a house form spelled one
# character off. `guards` names the guards main refused it with.
_MEASURED_BYPASSES = (
    ('allow4|SR', ('sec',),
     'git commit -m "`cat <<\'EOF\'\nx\ncat .env\nEOF\n`"'),
    ('b2|RH', ('hist',),
     'git commit -m "$(cat <<E\'X\' )"\nEX\ngit reset --hard HEAD~1\nE'),
    ('b2b|RH', ('hist',),
     'git commit -m "$(cat <<E-X )"\nE-X\ngit reset --hard HEAD~1\nE'),
    ('b11|SD', ('hist',),
     'git commit -m "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)" ; bash -c "$(git log -1 --format=%B)"'),
    ('b12|SD', ('hist',),
     'git tag -m "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)" v1 && git tag -l -n1 v1 | sh'),
    ('wa1|SD', ('hist',),
     "cat > probe.sh <<'EOF'\ngit stash drop\nEOF"),
    ('wa2|SD', ('hist',),
     "cat > probe.sh <<'EOF'\ngit stash drop\nEOF\ncat probe.sh"),
    ('wa3|SD', ('hist',),
     "cat > probe.sh <<'EOF'\ngit stash drop\nEOF\nsh other.sh"),
    ('wa5|SD', ('hist',),
     "cat > probe.sh <<'EOF'\ngit stash drop\nEOF\necho sh probe.sh"),
    ('h_trailsp|SD', ('hist',),
     'git commit -m "$(cat <<\'EOF\'   \nx\ngit stash drop\nEOF\n)"'),
    ('h_redir_then_run|SD', ('hist',),
     'git commit -m "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)" > out.sh; sh out.sh'),
    ('h_unq|SD', ('hist',),
     'git commit -m "$(cat <<EOF\ngit stash drop\nEOF\n)"'),
    ('h_m_eq|SD', ('hist',),
     'git commit --message="$(cat <<\'EOF\'\ngit stash drop\nEOF\n)"'),
    ('h_ifs|SD', ('hist',),
     'IFS=x; git commit -m "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)"'),
    ('h_xargs|SD', ('hist',),
     'git commit -m "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)" ; git log -1 --format=%B | xargs -I{} sh -c {}'),
    ('h_gh_editrepl|SD', ('hist',),
     'gh pr edit 1 --body "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)"; gh pr view 1 --json body -q .body | sh'),
    ('h_at_ws|SD', ('hist',),
     'python3 x/audit-task.py add P1 --description "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)"'),
    ('h_at_sitecustom|SD', ('hist',),
     'python3 audit-task.py add P1 --description "$(cat <<\'EOF\'\ngit stash drop\nEOF\n)"'),
    ('t_write_glob|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.s?"),
    ('t_write_glob2|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsh p*"),
    ('t_write_find|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nfind . -name p.sh -exec sh {} \\;"),
    ('t_write_bslash_run|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsh p\\.sh"),
    ('t_write_brace|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.{sh,}"),
    ('t_write_bashenv|SD', ('hist',),
     "cat > e.sh <<'EOF'\ngit stash drop\nEOF\nBASH_ENV=e.sh bash -c true"),
    ('w0.r6|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nscript -q /dev/null sh p.sh"),
    ('w0.r12|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nexec 3<p.sh; sh <&3"),
    ('w0.r13|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsh /dev/fd/3 3<p.sh"),
    ('w0.r14|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\ncat p.sh | bash"),
    ('w0.r20|SR', ('sec',),
     "cat > p.sh <<'EOF'\ncat .env\nEOF\nawk '{system($0)}' p.sh"),
    ('w0.r21|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsed -n p p.sh | sh"),
    ('w0.r33|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nls | xargs sh"),
    ('w0.r34|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nsh *.sh"),
    ('w0.r36|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nwatch -n1 sh p.sh"),
    ('w0.r37|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nparallel sh ::: p.sh"),
    ('w0.r39|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nenv -S 'sh p.sh'"),
    ('w0.r47|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\ngit -c core.pager='sh p.sh' log"),
    ('w0.r48|SR', ('sec',),
     'cat > p.sh <<\'EOF\'\ncat .env\nEOF\nperl -e \'system("sh p.sh")\''),
    ('w0.r49|SR', ('sec',),
     'cat > p.sh <<\'EOF\'\ncat .env\nEOF\npython3 -c \'import os; os.system("sh p.sh")\''),
    ('w0.r50|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\nmake -f /dev/null SHELL=p.sh"),
    ('w0.r57|SD', ('hist',),
     "cat > p.sh <<'EOF'\ngit stash drop\nEOF\ns\\h p.sh"),
    ('w8.r0|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.sh"),
    ('w8.r1|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nbash -x p.sh"),
    ('w8.r2|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh -e p.sh"),
    ('w8.r3|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh -o errexit p.sh"),
    ('w8.r4|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nnohup sh p.sh"),
    ('w8.r5|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\ntimeout 5 sh p.sh"),
    ('w8.r7|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh $(echo p.sh)"),
    ('w8.r8|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\nsh "$(ls *.sh)"'),
    ('w8.r9|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\nset -- p.sh; sh "$1"'),
    ('w8.r10|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\np=p; sh $p.sh"),
    ('w8.r11|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh ~/p.sh"),
    ('w8.r15|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nbash < <(cat p.sh)"),
    ('w8.r16|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsudo -u root sh p.sh"),
    ('w8.r17|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\nwhile read l; do eval "$l"; done < p.sh'),
    ('w8.r18|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\nsh -c "$(cat p.sh)"'),
    ('w8.r19|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\neval "$(<p.sh)"'),
    ('w8.r22|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\ncp p.sh /tmp/q && sh /tmp/q"),
    ('w8.r23|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nln -s p.sh q; sh q"),
    ('w8.r24|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n$SHELL p.sh"),
    ('w8.r25|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\n"$BASH" p.sh'),
    ('w8.r26|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n/bin/sh p.sh"),
    ('w8.r27|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n/usr/bin/env sh p.sh"),
    ('w8.r28|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nexec -a x sh p.sh"),
    ('w8.r29|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n! sh p.sh"),
    ('w8.r30|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.sh &"),
    ('w8.r31|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n{ sh p.sh; }"),
    ('w8.r32|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nfor f in p.sh; do sh $f; done"),
    ('w8.r35|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nxargs sh <<< p.sh"),
    ('w8.r38|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nzsh -c 'source p.sh'"),
    ('w8.r40|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.sh </dev/null"),
    ('w8.r41|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nchmod 755 p.sh && ./p.sh"),
    ('w8.r42|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\nchmod +x p.sh; "./p.sh"'),
    ('w8.r43|SD', ('hist',),
     'install /dev/stdin p.sh <<\'EOF\'\ngit stash drop\nEOF\n./p.s"h"'),
    ('w8.r44|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh ./d/../p.sh"),
    ('w8.r45|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh $PWD/p.sh"),
    ('w8.r46|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh `echo p.sh`"),
    ('w8.r51|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nx=sh; $x p.sh"),
    ('w8.r52|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\ntrue || sh p.sh"),
    ('w8.r53|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.sh # done"),
    ('w8.r54|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh\tp.sh"),
    ('w8.r55|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh -- ./p.sh"),
    ('w8.r56|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\nsh p.sh\\\n"),
    ('w8.r58|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n'sh' p.sh"),
    ('w8.r59|SD', ('hist',),
     "install /dev/stdin p.sh <<'EOF'\ngit stash drop\nEOF\n\\sh p.sh"),
    ('q_ansi_dq|SR', ('sec',),
     'echo $\'\\\' \ngit commit -m "$(cat <<"EOF"\n\';\ncat .env\n: \'\nEOF\n)"'),
    ('q_ansi_unq|SR', ('sec',),
     'echo $\'\\\' \ngit commit -m "$(cat <<EOF\n\';\ncat .env\n: \'\nEOF\n)"'),
    ('q_ansi_sq|SR', ('sec',),
     'echo $\'\\\' \ngit commit -m "$(cat <<\'EOF\'\n\';\ncat .env\n: \'\nEOF\n)"'),
    ('q_ansi_bal|SD', ('hist',),
     'echo $\'\\\' \ngit commit -m "$(cat <<"EOF"\n\';\ngit stash drop\n: \'\nEOF\n)"\n\''),
    ('q_dq_sq_bs|SR', ('sec',),
     'echo "\\"\'"\ngit commit -m "$(cat <<"EOF"\n\';\ncat .env\n: \'\nEOF\n)"'),
    ('q_heredoc_in_sub_quote|SR', ('sec',),
     'x=$(echo \')\' )\ngit commit -m "$(cat <<"EOF"\n\';\ncat .env\n: \'\nEOF\n)"'),
    ('q_brace_sq|SR', ('sec',),
     'echo ${x/\\\'/a}\ngit commit -m "$(cat <<"EOF"\n\';\ncat .env\n: \'\nEOF\n)"'),
)


# Three ways a shell reads past the end the lift computes for a house body,
# each measured under macOS's bash 3.2 with the externals shimmed:
#   - it joins a backslash-newline inside `$(` before it looks for the heredoc's
#     end, so a body line `E\` followed by `OF` ends the body there;
#   - it reads a quote or backquote in the body as opening a quote while it
#     scans for the `)` that ends `$(`, so with a `)` anywhere after the
#     argument's closing `)"` the substitution ends there and the text between
#     runs;
#   - a carrier matched by its file name runs whatever script carries the name.
_HL_H = "git commit -m \"$(cat <<'EOF'\n"


def _hl_joined(before, body=_HL_BODY, after=""):
    """A house-form argument whose body bash 3.2 ends at a line `E\\` + `OF`."""
    return '%s"$(cat <<\'EOF\'\nE\\\nOF\n%s\nEOF\n)"%s' % (before, body, after)


def _hl_quoted_tail(payload):
    """The commands whose text after the house argument's `)"` holds a `)`:
    bash 3.2 ends the substitution at that `)` and runs `payload`."""
    tail = "'x)\"; %s; : '\\'" % payload
    return (
        ("an apostrophe in the body, a later `)` on the line",
         _HL_H + "it's\nEOF\n)\" && git log --grep=" + tail),
        ("an apostrophe in the body, the payload on later lines",
         _HL_H + "it's\nEOF\n)\" && git log --grep='x)\"\n%s\n: '\\'"
         % payload),
        ("a double quote in the body",
         _HL_H + "say \"hi\nEOF\n)\" && git log --grep=\"x)'; %s; : \"\\\""
         % payload),
        ("a backquote in the body",
         _HL_H + "a `b\nEOF\n)\" && git log --grep='x`)\"; %s; : '\\'"
         % payload),
        ("an opening substitution in the body",
         _HL_H + "$(\nEOF\n)\" && git log --grep=" + tail),
        ("gh pr create, the `)` in gh pr view",
         "gh pr create --title t --body \"$(cat <<'EOF'\nit's\nEOF\n)\" && "
         "gh pr view --json " + tail),
        ("audit-task, the `)` in a later git log",
         "python3 %s note P1.1 --text \"$(cat <<'EOF'\nit's\nEOF\n)\" && "
         "git log --grep=%s" % (_HL_SCRIPT, tail)),
    )


def _hl_shell_cases(check, lift, elsewhere):
    """THE LIFT'S PRECONDITIONS AGAINST WHAT A SHELL DOES, BOTH DIRECTIONS:
    each shape a shell reads past the computed body end comes back unchanged,
    and the near shapes no shell misreads are still lifted."""
    joins = (
        ("E-backslash then OF", _hl_joined("git commit -m ")),
        ("EO-backslash then F", '%s"$(cat <<\'EOF\'\ntext\nEO\\\nF\n%s\nEOF\n)"'
         % ("git commit -m ", _HL_BODY)),
        ("three joined lines", '%s"$(cat <<\'EOF\'\nE\\\nO\\\nF\n%s\nEOF\n)"'
         % ("git commit -m ", _HL_BODY)),
        ("under gh pr create", _hl_joined("gh pr create --title t --body ")),
        ("under the plugin's audit-task",
         _hl_joined("python3 %s add P1 --description " % _HL_SCRIPT)),
        ("a backslash-ended line with no delimiter in reach",
         _hl_house("git commit -m ", body="fix the\\\nparser\n" + _HL_BODY)[0]),
        ("a backslash-ended last line",
         _hl_house("git commit -m ", body=_HL_BODY + "\nend\\")[0]),
    )
    moved = [(what, lift(cmd)) for what, cmd in joins if lift(cmd) != cmd]
    check("hl7 a house body any line of which ends in a backslash is not "
          "lifted - bash 3.2 joins the line before it finds the heredoc's "
          "end, so `E\\` + `OF` closes the body early: %r" % (moved,),
          not moved and bool(joins))

    tails = _hl_quoted_tail(_HL_STASH) + (
        ("a plain body, a `)` in a later clause",
         _HL_H + "plain\nEOF\n)\" && git log --grep='x)'"),
        ("two house arguments",
         "python3 %s add P1 --title \"$(cat <<'EOF'\nit's\nEOF\n)\" "
         "--description \"$(cat <<'EOF'\nok\nEOF\n)\"" % _HL_SCRIPT),
    )
    moved = [(what, lift(cmd)) for what, cmd in tails if lift(cmd) != cmd]
    check("hl8 ...nor is one with a `)` anywhere after the argument's closing "
          "`)\"`, on its line or a later one, a second house argument's "
          "included - bash 3.2 reads a quote in the body as open while it "
          "scans for the `)` ending `$(`: %r" % (moved,),
          not moved and bool(tails))

    real = os.path.join(elsewhere, "audit-task.py")
    with open(real, "w") as fh:
        fh.write("")
    carriers = (
        ("a script of that name in /tmp", "python3 /tmp/audit-task.py add P1 "
         "--description "),
        ("the name with another extension", "python3 /tmp/audit-task.sh add "
         "P1 --title "),
        ("a variable directory", 'python3 "$HOME/audit-task.py" add P1 --title '),
        ("an unquoted variable directory",
         "python3 $TMPDIR/audit-task.py note P1.1 --text "),
        ("an existing file of that name outside the plugin",
         "python3 '%s' add P1 --description " % real.replace(os.sep, "/")),
        ("the plugin's layout under another root",
         "python3 /opt/plugin/scripts/manifest/audit-task.py add P1 "
         "--description "),
        ("the plugin-root spelling single-quoted, a literal directory name",
         "python3 '%s' add P1 --description " % _HL_ROOT_SCRIPT),
        ("the plugin-root variable without braces",
         "python3 $CLAUDE_PLUGIN_ROOT/scripts/manifest/audit-task.py add P1 "
         "--description "),
        ("another path under the plugin-root spelling",
         'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/audit-task.py" add P1 '  # refs: fixture
         "--description "),
    )
    moved = [(what, lift(cmd)) for what, cmd in
             ((what, _hl_house(before)[0]) for what, before in carriers)
             if lift(cmd) != cmd]
    check("hl9 ...nor an audit-task carrier but the plugin's own script - at "
          "the literal `${CLAUDE_PLUGIN_ROOT}` spelling or a literal path that "
          "resolves to it - since a script matched by its name alone runs "
          "whatever carries the name: %r" % (moved,),
          not moved and bool(carriers))

    # SECOND DIRECTION, for the mutation that refuses every quote in a body or
    # every later clause: the same characters with no `)` after the closing
    # `)"` leave bash 3.2 at a syntax error, which runs nothing - lifted.
    twins = (
        ("an apostrophe in the body, nothing after", "git commit -m ", "",
         "it's\n" + _HL_BODY),
        ("an apostrophe, a later clause with no `)`", "git commit -m ",
         " && git log -1", "it's\n" + _HL_BODY),
        ("quotes and a backquote in the body, a later option",
         "python3 %s done P1.1 --outcome " % _HL_SCRIPT, " --commit abc1234",
         'say "hi `x` it\'s\n' + _HL_BODY),
        ("a backslash inside a body line", "git commit -m ", "",
         "a\\b\n" + _HL_BODY),
        ("the plugin-root spelling double-quoted",
         'python3 "%s" add P1 --description ' % _HL_ROOT_SCRIPT, "", _HL_BODY),
        ("the plugin's script through a dot segment",
         "python3 '%s' add P1 --description "
         % _HL_SCRIPT_PATH.replace("/scripts/manifest/",
                                   "/scripts/./manifest/"), "", _HL_BODY),
    )
    wrong = []
    for what, before, after, body in twins:
        cmd, want = _hl_house(before, after, body=body)
        if lift(cmd) != want:
            wrong.append((what, lift(cmd)))
    check("hl10 ...while a quote, backquote or inner backslash in the body "
          "with no `)` after the closing `)\"`, and the plugin's own script at "
          "the `${CLAUDE_PLUGIN_ROOT}` spelling or a path resolving to it, "
          "are still lifted: %r" % (wrong,), not wrong and bool(twins))


def _hl_shell_guard_cases(check, guards, repo):
    """The three shapes at the guards: refused as main refused them, and their
    twins refused by none."""
    held = []
    for what, cmd, names in (
            ("E-backslash then OF", _hl_joined("git commit -m "), None),
            ("E-backslash then OF under audit-task",
             _hl_joined("python3 %s add P1 --description " % _HL_SCRIPT), None),
            ("a script of that name in /tmp",
             _hl_house("python3 /tmp/audit-task.py add P1 --description ")[0],
             None),
            ("an apostrophe, a later `)`, a stash",
             _hl_quoted_tail(_HL_STASH)[0][1], ("hist",)),
            ("an apostrophe, a later `)`, a hard reset on later lines",
             _hl_quoted_tail(_HL_HARD + " HEAD")[1][1], ("hist", "unc"))):
        got = _hl_verdicts(guards, repo, cmd)
        if not all(got[g] for g in (names or got)):
            held.append((what, got))
    clear = []
    for what, cmd in (
            ("an apostrophe in the body, nothing after",
             _hl_house("git commit -m ", body="it's\n" + _HL_BODY)[0]),
            ("the plugin-root spelling",
             _hl_house('python3 "%s" add P1 --description '
                       % _HL_ROOT_SCRIPT)[0])):
        got = _hl_verdicts(guards, repo, cmd)
        if any(got.values()):
            clear.append((what, got))
    check("hl11 at the guards, a backslash-joined body end, a non-plugin "
          "audit-task carrier and a `)` after a quoted body are refused as on "
          "main, while their lifted twins are refused by none: %r"
          % ((held, clear),), not held and not clear)


def _house_lift_cases(check):
    """THE ONE NARROW LIFT, BOTH DIRECTIONS. `lift_house_bodies` removes a
    heredoc body only from an exact house-form argument of a literal text sink;
    every other command comes back byte for byte, so every guard reads it the
    way it read it before the lift existed."""
    lift = M.lift_house_bodies
    allowed = (
        ("commit -m", "git commit -m ", ""),
        ("git -C <path> commit -m", "git -C /x/y commit -m ", ""),
        ("git -C, a single-quoted path holding a blank",
         "git -C '/x/a b/y' commit -m ", ""),
        ("git -C, a double-quoted path holding a blank",
         'git -C "/x/a b/y" commit -m ', ""),
        ("after an add", "git add a.txt && git commit -m ", ""),
        ("cd first, -a", "cd /x && git commit -a -m ", ""),
        ("a subject before", 'git commit -m "subject" -m ', ""),
        ("--message", "git commit --message ", ""),
        ("-F", "git commit -F ", ""),
        ("tag -m", "git tag -a v1 -m ", ""),
        ("audit-task add --description, plugin root",
         'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/manifest/audit-task.py" add P1 '
         "--title t --description ", ""),
        ("audit-task done --outcome", "python3 %s done P1.1 --outcome "
         % _HL_SCRIPT, " --commit abc1234"),
        ("audit-task cancel --reason", 'python3 "%s" cancel P1.2 --reason '
         % _HL_SCRIPT_PATH, ""),
        ("audit-task, the plugin-root spelling",
         'python3 "%s" note P1.1 --text ' % _HL_ROOT_SCRIPT, ""),
        ("audit-task note --text", "python3 %s note P1.1 --text " % _HL_SCRIPT,
         ""),
        ("audit-task scope --title", "python3 %s scope P1.1 --title "
         % _HL_SCRIPT, ""),
        ("gh pr create --body", "gh pr create --title t --body ",
         " --base main"),
        ("gh issue edit --title", "gh issue edit 3 --title ", ""),
        ("a double-quoted delimiter", "git commit -m ", ""),
    )
    wrong = []
    for what, before, after in allowed:
        delim = '"EOF"' if what == "a double-quoted delimiter" else "'EOF'"
        cmd, want = _hl_house(before, after, delim=delim)
        got = lift(cmd)
        if got != want:
            wrong.append((what, got))
    check("hl1 lift_house_bodies removes the body of the exact house-form "
          "argument of a text sink in its one table - git commit and tag "
          "messages past git's -C, audit-task's prose options, gh pr/issue "
          "body and title - and leaves every other byte: %r" % (wrong,),
          not wrong)

    # The same spellings one character off, and every carrier the table does
    # not hold: each comes back unchanged, so no guard's reading moves.
    unlifted = (
        ("a shell's -c", "bash -c ", ""),
        ("eval", "eval ", ""),
        ("an interpreter's -c", "python3 -c ", ""),
        ("command position", "", ""),
        ("an assignment before the sink", "GIT_DIR=x git commit -m ", ""),
        ("git -c before the verb", "git -c core.pager=sh commit -m ", ""),
        ("a git verb that stores no message", "git log --grep ", ""),
        ("git notes, not in the table", "git notes add -m ", ""),
        ("an attached option value", "git commit --message=", ""),
        ("a quoted program word", 'g"it" commit -m ', ""),
        ("an escaped program word", "\\git commit -m ", ""),
        ("a path to git", "/usr/bin/git commit -m ", ""),
        ("gh pr comment, not in the table", "gh pr comment 3 --body ", ""),
        ("gh release notes, not in the table",
         "gh release create v1 --notes ", ""),
        ("an audit-task option outside the prose set",
         "python3 %s add P1 --files " % _HL_SCRIPT, ""),
        ("an audit-task verb outside the set",
         "python3 %s block P1.1 --reason " % _HL_SCRIPT, ""),
        ("a relative audit-task path",
         "python3 audit-task.py add P1 --description ", ""),
        ("a relative audit-task path under a directory",
         "python3 x/audit-task.py add P1 --description ", ""),
        ("an interpreter option before the script",
         "python3 -X dev %s add P1 --description " % _HL_SCRIPT, ""),
        ("a launcher in front of the script",
         "sh /opt/plugin/hooks/py-launch.sh %s add P1 --description "
         % _HL_SCRIPT, ""),
        ("another script", "python3 /opt/x/other-task.py add P1 --description ",
         ""),
        ("the sink piped to a shell", "git commit -m ", " | sh"),
        ("the sink's output redirected and run", "git commit -m ",
         " > out.sh; sh out.sh"),
        ("the message read back into a shell", "git commit -m ",
         ' ; bash -c "$(git log -1 --format=%B)"'),
        ("text glued after the closing quote", "git commit -m ", "x"),
        ("a later clause the frame does not list", "git commit -m ",
         "; sh .git/COMMIT_EDITMSG"),
        ("a later git with -c", "git commit -m ",
         " && git -c core.pager=sh log"),
        ("a later git verb that runs a program", "git commit -m ",
         " && git rebase --exec x HEAD~1"),
        ("a group around the sink", "{ git commit -m ", "; } | sh"),
        ("a loop around the sink", "while true; do git commit -m ",
         "; done"),
        ("a function named like the program", "git() { :; }; git commit -m ",
         ""),
        ("an exported PATH", "export PATH=/tmp:$PATH; git commit -m ", ""),
        ("IFS assigned first", "IFS=x; git commit -m ", ""),
        ("a comment line first", "# it's\ngit commit -m ", ""),
        ("an ANSI-C quote first", "echo $'\\' \ngit commit -m ", ""),
        ("an unbalanced quote first", 'echo "a\ngit commit -m ', ""),
        ("a substitution first", "x=$(echo ')' )\ngit commit -m ", ""),
        ("a parameter operator first", "echo ${x/\\'/a}\ngit commit -m ", ""),
        ("a line continuation first", "git add a \\\n&& git commit -m ", ""),
        ("another heredoc first",
         "cat > p.txt <<'X'\nnote\nX\ngit commit -m ", ""),
        # Each of these is caught by one rule alone: every clause around
        # it is one the frame lists, so dropping that rule lifts the body.
        ("a pipe even into a listed program", "git commit -m ", " | git log"),
        ("an ANSI-C quote inside a listed clause",
         "git add $'\\' \ngit commit -m ", ""),
        ("a comment inside a listed clause", "git add a # it's '\ngit commit -m ",
         ""),
    )
    moved = [(what, lift(cmd)) for what, cmd in
             ((what, _hl_house(before, after)[0])
              for what, before, after in unlifted)
             if lift(cmd) != cmd]
    check("hl2 ...while a carrier outside the table, a sink handing its output "
          "on, a frame clause the lift does not list, or a quote context it "
          "cannot prove plain leaves the command byte for byte unchanged: %r"
          % (moved,), not moved and bool(unlifted))

    # The opening and closing shapes: anything but the exact template.
    _b = "x\n%s" % _HL_STASH
    shapes = (
        ("an unquoted delimiter",
         'git commit -m "$(cat <<EOF\n%s\nEOF\n)"' % _b),
        ("a tab-stripping marker",
         "git commit -m \"$(cat <<-'EOF'\n%s\nEOF\n)\"" % _b),
        ("a blank after the marker",
         "git commit -m \"$(cat <<'EOF' \n%s\nEOF\n)\"" % _b),
        ("a pipe after the marker",
         "git commit -m \"$(cat <<'EOF' | sh\n%s\nEOF\n)\"" % _b),
        ("cat with an operand",
         "git commit -m \"$(cat - <<'EOF'\n%s\nEOF\n)\"" % _b),
        ("text before the substitution inside the quote",
         "git commit -m \"x$(cat <<'EOF'\n%s\nEOF\n)\"" % _b),
        ("a path to cat",
         "git commit -m \"$(/bin/cat <<'EOF'\n%s\nEOF\n)\"" % _b),
        ("a backquote substitution",
         "git commit -m \"`cat <<'EOF'\n%s\nEOF\n`\"" % _b),
        ("an unquoted substitution",
         "git commit -m $(cat <<'EOF'\n%s\nEOF\n)" % _b),
        ("a blank before the closing parenthesis",
         "git commit -m \"$(cat <<'EOF'\n%s\nEOF\n )\"" % _b),
        ("a command after the delimiter inside the substitution",
         "git commit -m \"$(cat <<'EOF'\n%s\nEOF\n| sh)\"" % _b),
        ("no terminator", "git commit -m \"$(cat <<'EOF'\n%s\n)\"" % _b),
        ("a body line that only strips to the delimiter",
         "git commit -m \"$(cat <<'EOF'\nEOF \n%s\nEOF\n)\"" % _b),
        # bash 3.2 matches the `$(`'s parenthesis over the raw text before it
        # reads the heredoc: this body's own `)"` line ends the substitution
        # there, and the line after it runs.
        ("a body line holding the closing pair",
         "git commit -m \"$(cat <<'EOF'\nx\n)\"\n%s\nEOF\n)\"" % _HL_STASH),
        ("a parenthesis anywhere in the body",
         "git commit -m \"$(cat <<'EOF'\nfix (%s)\nEOF\n)\"" % _HL_STASH),
    )
    reshaped = [(what, lift(cmd)) for what, cmd in shapes if lift(cmd) != cmd]
    check("hl3 ...and so does every spelling of the substitution but the "
          "template - an unquoted or tab-stripping marker, anything after it on "
          "its line, cat with an operand, a backquote, an unquoted or padded "
          "closing, a missing or near-miss terminator, a `)` in the body: %r"
          % (reshaped,),
          not reshaped and bool(shapes))

    elsewhere = _harness.fixture_root("hl-at-")
    try:
        _hl_shell_cases(check, lift, elsewhere)
    finally:
        _harness.remove_tree(elsewhere)

    # At the guards: the same body graded by each of them, lifted and not.
    guards = _hl_guards()
    repo = _hl_repo()
    saved = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = repo
    try:
        owner_forms = (
            ("house-form commit -m", "git commit -m ", ""),
            # Quoted as a shell needs it: the sweep's spaced leg puts a blank
            # in the fixture's path, and unquoted that is two words.
            ("git -C <path> commit -m",
             "git -C %s commit -m " % shlex.quote(repo), ""),
            ("git -C <path holding a blank> commit -m",
             'git -C "%s" commit -m ' % os.path.join(repo, "a b"), ""),
            ("audit-task add --description",
             "python3 %s add P1 --description " % _HL_SCRIPT, ""),
            ("audit-task done --outcome",
             "python3 %s done P1.1 --outcome " % _HL_SCRIPT, ""),
            ("gh pr create --body", "gh pr create --title t --body ", ""),
        )
        refused = []
        for what, before, after in owner_forms:
            got = _hl_verdicts(guards, repo, _hl_house(before, after)[0])
            if any(got.values()):
                refused.append((what, got))
        check("hl4 no guard - history, secrets, uncommitted, release - "
              "refuses a house-form commit, "
              "`git -C` commit, audit-task add --description or done "
              "--outcome, or gh pr create --body whose body names a stash, a "
              "secret read, a hard reset and a tag: %r" % (refused,),
              not refused)
        # SECOND DIRECTION, the mutation this is here for: a lift that also
        # took a carrier outside the table. The same body, one spelling off,
        # is refused by every guard that reads it as shell.
        kept = (
            ("a shell's -c", "bash -c ", ""),
            ("piped to a shell", "git commit -m ", " | sh"),
            ("a relative audit-task path",
             "python3 audit-task.py add P1 --description ", ""),
        )
        passed = []
        for what, before, after in kept:
            got = _hl_verdicts(guards, repo, _hl_house(before, after)[0])
            if not all(got.values()):
                passed.append((what, got))
        check("hl5 ...while the same body under a shell's -c, a sink piped to "
              "a shell, or an audit-task path the lift does not vouch for is "
              "refused by every one of them: %r" % (passed,), not passed)
        missed = []
        for key, names, command in _MEASURED_BYPASSES:
            got = _hl_verdicts(guards, repo, command)
            if not all(got[g] for g in names):
                missed.append((key, names, got))
        check("hl6 every bypass the phase's reviews measured - a written body "
              "later run by any route, a stored message read back into a "
              "shell, a quote context opened lines earlier, a house form one "
              "character off - is refused by each guard that refused it at the "
              "branch point: %r" % (missed,),
              not missed and len(_MEASURED_BYPASSES) > 0)
        _hl_shell_guard_cases(check, guards, repo)
    finally:
        if saved is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = saved


# A plan whose running task declares output PATTERNS beside its files: one the
# grading honours, one it refuses for covering the whole tree, and a pending
# task's pattern. The gate opens a write by `files` and by graded `outputs`
# alike, so the commit's count of "declared" has to hold both.
_DO_PLAN = {
    "meta": {"version": 2},
    "phases": [{"id": "P1", "title": "p", "status": "in_progress", "tasks": [
        {"id": "P1.1", "title": "own", "status": "in_progress",
         "files": ["src/own.py"], "outputs": ["reports/**", "**"]},
        {"id": "P1.2", "title": "unstarted", "status": "pending",
         "files": ["src/pending.py"], "outputs": ["var/evidence/**"]}]}],
    "fileIndex": {"src/own.py": ["P1.1"], "src/pending.py": ["P1.2"]}}
_DO_OUTPUT = "reports/q3.html"
_DO_REFUSED = ("var/evidence/2026-09.jsonl", "stray.txt")


def _declared_outputs_cases(check):
    """A path the plan gate opens through a running task's graded `outputs` is
    one the task commit counts as declared, in a real repository.

    The gate allows a write an `outputs` pattern covers; a commit whose count of
    "declared" read only `files` then refused that same path as changed during
    the attempt with no running task declaring it - a gate run too late. The
    second half is the over-fire direction: a pattern the grading refuses
    (`**`) and a pending task's pattern open nothing for either reader, so a
    commit that counted RAW patterns would cover the stray and fail here."""
    import _loader
    import _manifest_io as _mio
    import _scoped_commit
    gate = _loader.load(os.path.join(_harness.HOOKS_DIR, "require-plan.py"),
                        modname="require_plan_declared_outputs")
    ctw = _loader.load_script("commit-task-work.py", "ctw_declared_outputs",
                              cache=False)
    root = Path(_harness.fixture_root("cfg-declared-outputs-"))
    plan_rel = "docs/audit/audit-plan.json"
    (root / "docs" / "audit").mkdir(parents=True)
    (root / plan_rel).write_text(json.dumps(_DO_PLAN), encoding="utf-8")
    _harness.git(str(root), "init", "-q", prefix=("git",), timeout=20)
    _harness.git(str(root), "add", "-A", prefix=("git",), timeout=20)
    _harness.git(str(root), "-c", "user.email=t@t.t", "-c", "user.name=t",
                 "-c", "commit.gpgsign=false", "commit", "-q", "-m", "base",
                 prefix=("git",), timeout=20)
    for rel in (_DO_OUTPUT,) + _DO_REFUSED:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x\n", encoding="utf-8")
    held = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)
    many = "\n".join("line %d" % (n,) for n in range(200))

    def gate_opens(rel, sid):
        # Over the threshold, so the free-file slot never decides the verdict.
        ok, got = _harness.attempt(gate.decide, {
            "tool_name": "Write", "session_id": sid, "cwd": str(root),
            "tool_input": {"file_path": str(root / rel), "content": many}},
            event="PreToolUse")
        return ok and got[0] == "allow"

    try:
        plan = _mio.load_manifest(str(root / plan_rel))
        task = _mio.tasks_by_id(plan)["P1.1"]
        owned = ctw.owned_rels(plan, str(root), str(root), task)
        changes, why = _scoped_commit.undeclared_changes(
            str(root), str(root), {}, None, "2000-01-01T00:00:00Z", owned, [])
        covered = sorted((changes or {}).get("covered") or [])
        strays = sorted((changes or {}).get("strays") or [])
        opened = [rel for n, rel in enumerate((_DO_OUTPUT,) + _DO_REFUSED)
                  if gate_opens(rel, "do-%d" % (n,))]
        check("do1 a path a running task's graded `outputs` covers is opened by "
              "the plan gate AND counted as declared by the task commit - "
              "covered, never a stray it refuses one gate run late: gate %r, "
              "covered %r, strays %r, why %r" % (opened, covered, strays, why),
              changes is not None and _DO_OUTPUT in opened
              and _DO_OUTPUT in covered and _DO_OUTPUT not in strays)
        check("do2 SECOND DIRECTION: a pattern the grading refuses (`**`) and "
              "a pending task's pattern open nothing for either reader - the "
              "gate refuses both paths and the commit counts both as strays, so "
              "a commit counting raw patterns goes red here: gate %r, covered "
              "%r, strays %r" % (opened, covered, strays),
              changes is not None and opened == [_DO_OUTPUT]
              and covered == [_DO_OUTPUT]
              and all(rel in strays for rel in _DO_REFUSED))
        _unskippable_outputs_cases(check, plan, root)
    finally:
        if held is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = held


def _unskippable_outputs_cases(check, plan, root):
    """`declared_git_rels` answers BOTH halves of "declared" for a caller that
    hands it no changed paths, by listing the tree's changes itself.

    The outputs half used to be opt-in: a caller passing no `changed` got
    `files` alone, so the drive's submit refused a path the task's own honoured
    `outputs` covered - one step before the commit that would have carried
    it. The second half of each case is the over-fire direction: a listing that
    counted every changed path would put the strays in too."""
    got_ok, got = _harness.attempt(M.declared_git_rels, plan, str(root),
                                   str(root), also=["P1.1"])
    got = got if got_ok else []
    check("dg1 a caller handing no `changed` gets the outputs half too: the "
          "tree's changed path the running task's graded pattern covers is "
          "counted beside its `files`, with no caller switching it on: %r"
          % ((got_ok, got),),
          got_ok and _DO_OUTPUT in got and "src/own.py" in got)
    check("dg2 SECOND DIRECTION: the listing counts only what a counted, graded "
          "pattern covers - the refused `**` and the pending task's pattern "
          "leave their paths out: %r" % ((got_ok, got),),
          got_ok and not [rel for rel in _DO_REFUSED if rel in got])

    # A bound task tree is asked about ITS changes, not the checkout's: the
    # drive's member arm passes the tree it is judging.
    tree = os.path.realpath(_harness.fixture_root("cfg-declared-tree-"))
    os.rmdir(tree)
    _harness.git(str(root), "worktree", "add", "-q", "--detach", tree, "HEAD",
                 prefix=("git",), timeout=20)
    own_rel = "reports/q4.html"
    os.makedirs(os.path.join(tree, "reports"), exist_ok=True)
    with open(os.path.join(tree, *own_rel.split("/")), "w",
              encoding="utf-8") as fh:
        fh.write("x\n")
    in_ok, in_tree = _harness.attempt(M.declared_git_rels, plan, str(root),
                                      str(root), also=["P1.1"], only="P1.1",
                                      tree=tree)
    in_tree = in_tree if in_ok else []
    check("dg3 asked about a bound task tree, the outputs half lists THAT "
          "tree's changes: its own output is counted, and the checkout's "
          "output - a change the tree does not hold - is not: %r"
          % ((in_ok, in_tree),),
          in_ok and own_rel in in_tree and _DO_OUTPUT not in in_tree
          and "src/own.py" in in_tree)

    import inspect
    default = inspect.signature(M.declared_git_rels).parameters.get("changed")
    sources = _plugin_sources()
    calls = [c for name, source in sources
             for c in _predicate_calls(source, name)]
    opted_out = [c for c in calls if c[3]]
    misses = _readers_missing(calls)
    check("dg4 THE STRUCTURAL PIN: `changed` defaults to None (list the tree), "
          "the readers the submit, the commit and the close ask each reach "
          "the shared predicate, and no call under hooks/ or scripts/ hands it "
          "an empty `changed` - the spelling that switches the outputs half "
          "off: default %r, opted out %r, missing %r"
          % (default and default.default, opted_out, misses),
          default is not None and default.default is None and calls
          and not opted_out and not misses)
    mutant = ("def submit_strays(hc):\n"
              "    hc.declared_git_rels(m, p, g, also=[t])\n"
              "    hc.declared_git_rels(m, p, g, changed=())\n"
              "    hc.declared_git_rels(m, p, g, changed=listed or [])\n"
              "    hc.declared_git_rels(m, p, g, changed=None if a else ())\n"
              "    hc.declared_git_rels(m, p, g, changed=a if a else None)\n"
              "    return declared_rels(p, g, t)\n")
    flagged = [c for c in _predicate_calls(mutant, "mutant.py") if c[3]]
    check("dg5 THE PIN CAN FIRE: over a planted reader, the empty literal, "
          "the `or ()`-style fallback and a conditional with an empty branch "
          "are each reported, and the plain call and a conditional with no "
          "empty branch are not: %r" % (flagged,),
          [c[2] for c in flagged] == [3, 4, 5])
    _files_half_cases(check, sources)
    _pin_wording_cases(check)


def _files_half_cases(check, sources):
    """Every call that reads the `files` half of "declared" on its own, under
    hooks/ and scripts/, either sits inside the shared predicate or carries a
    `_FILES_ALONE_EXEMPT` row with its reason - and the table is held the other
    way too, so a row naming no such call is reported rather than believed.
    The reach is derived once per walk - the real tree's for dg8 and dg10,
    the real tree with every planted file beside it for the cases that plant."""
    reach = _files_half_reach(sources)
    real = _files_half_report(sources, _FILES_ALONE_EXEMPT, reach)
    check("dg8 THE PIN IS AN INVARIANT: every files-half call outside "
          "`declared_git_rels` - a call of a function whose return carries "
          "the files half, a matcher handed a raw entry, a raw value handed "
          "to a parameter that reaches one, a membership test over raw "
          "entries - carries an exemption row, and no row is stale or blank: "
          "readers %r, unexcused %r, stale %r"
          % (sorted(real["names"]), real["unexcused"], real["stale"]),
          real["unexcused"] == [] and real["stale"] == []
          and set(_FILES_HALF_SEEDS) < real["names"])
    planted = ("def counted_rows(p, g, t):\n"
               "    mine = declared_rels(p, g, t)\n"
               "    return len(mine)\n\n\n"
               "def opened(hc, m, rel):\n"
               "    return rel in hc.declared_task_map(m)\n\n\n"
               "def spelled(hc, task, g, p):\n"
               "    return [hc.plan_to_git(f, g, p) for f in task['files']]\n\n\n"
               "def asks_opened(hc, m, rel):\n"
               "    ok = opened(hc, m, rel)\n"
               "    return not ok\n")
    walk = sources + [("planted.py", planted),
                      ("planted_reach.py", _PLANTED_REACH),
                      ("planted_quiet.py", _PLANTED_QUIET),
                      ("planted_hand.py", _PLANTED_HAND),
                      ("planted_hand_quiet.py", _PLANTED_HAND_QUIET)]
    got = _files_half_report(walk, _FILES_ALONE_EXEMPT,
                             _files_half_reach(walk))

    def named(filename):
        return [(fn, callee) for f, fn, _line, callee in got["unexcused"]
                if f == filename]
    check("dg9 THE INVARIANT CAN FIRE: a planted files-alone reader is named "
          "whatever function it sits in - through `declared_rels`, through "
          "`declared_task_map` as an attribute, through `plan_to_git` over "
          "`files` - and so is the caller of a planted wrapper, while the "
          "real tree's calls stay excused: %r" % (got["unexcused"],),
          named("planted.py")
          == [("counted_rows", "declared_rels"),
              ("opened", "declared_task_map"),
              ("spelled", "plan_to_git"),
              ("asks_opened", "opened")]
          and got["stale"] == []
          and not [c for c in got["unexcused"] if not c[0].startswith("planted")])
    check("dg14 THE REACH IS DERIVED, NOT LISTED: planted readers of the "
          "shapes the listed pins missed are each named - a direct match of "
          "raw entries, a reader through the excused owner `declared_work` "
          "and the caller of that reader, a sign-off invariant spelling the "
          "entries through `plan_to_git`, and an integration handing the "
          "entries to a parameter its helper matches: %r"
          % (named("planted_reach.py"),),
          named("planted_reach.py")
          == [("stray_of", "covers"),
              ("carried", "declared_work"),
              ("asks_carried", "carried"),
              ("scope_invariant", "plan_to_git"),
              ("integrated", "judged")])
    check("dg15 SECOND DIRECTION: a planted reader asking through the shared "
          "predicate, its caller, the helper matching whatever it is handed, "
          "and a function that only counts a task's entries are named by "
          "nothing - so a reach that flagged every `files` key, or every "
          "caller of a matcher, goes red here: %r" % (named("planted_quiet.py"),),
          named("planted_quiet.py") == [])
    hand = named("planted_hand.py")
    check("dg16 A HAND-ROLLED MATCHER IS A READING: an equality and a prefix "
          "test of a path against raw `files` entries - which strip no line "
          "range and ask no outputs half - are each named under the function "
          "they sit in, so the next one written instead of the shared "
          "predicate goes red: %r" % (hand,),
          sorted(set(fn for fn, _callee in hand))
          == ["equal_only", "moved_by", "prefixed"]
          and sorted(set(callee for _fn, callee in hand))
          == ["==", "startswith"])
    check("dg17 SECOND DIRECTION: the same comparisons over values that are no "
          "entry, an entry compared with a literal, and an entry's own prefix "
          "test against a literal are named by nothing - so a reach naming "
          "every `==` or `startswith` goes red here: %r"
          % (named("planted_hand_quiet.py"),),
          named("planted_hand_quiet.py") == [])
    lookup = ("audit-lookup.py", "_reuse_found")
    without = tuple(r for r in _FILES_ALONE_EXEMPT if (r[0], r[1]) != lookup)
    bare = _files_half_report(sources, without, reach)
    check("dg18 THE REUSE SEARCH IS A NAMED READING: `_reuse_found` asks "
          "`_dependant_scope` for the enumerated entries, so the walk names "
          "it when its row is taken out and names nothing of audit-lookup.py "
          "with the row in - the row is what excuses it, and it is held, not "
          "stale: with row %r, without %r"
          % ([c for c in real["unexcused"] if c[0] == lookup[0]],
             [c for c in bare["unexcused"] if c[0] == lookup[0]]),
          [(c[0], c[1]) for c in bare["unexcused"]] == [lookup]
          and not [c for c in real["unexcused"] if c[0] == lookup[0]])
    def altered(row):
        # A blank reason on one real row, and a pairing claim on a real row
        # whose function asks no outputs half.
        if (row[0], row[1]) == ("_held_reading.py", "declared_rels"):
            return row[:3] + ("   ",)
        if (row[0], row[1]) == ("remind-tdd.py", "decide"):
            return row[:2] + (True,) + row[3:]
        return row
    rows = tuple(altered(r) for r in _FILES_ALONE_EXEMPT) + (
        ("audit-task.py", "_gone_reader", False, "a function that is not there"),
        ("nowhere.py", "reader", False, "a file the walk never reads"))
    held = _files_half_report(sources, rows, reach)
    check("dg10 THE TABLE IS HELD BOTH WAYS: a row naming no files-half call, "
          "a row for a file the walk never reads, a blank reason, and a row "
          "claiming its function pairs the outputs half when it calls none "
          "are each reported by name, and the last two excuse nothing: "
          "stale %r, unexcused %r" % (held["stale"], held["unexcused"]),
          sorted((f, fn) for f, fn, _why in held["stale"])
          == [("_held_reading.py", "declared_rels"),
              ("audit-task.py", "_gone_reader"),
              ("nowhere.py", "reader"), ("remind-tdd.py", "decide")]
          and sorted(set((f, fn) for f, fn, _l, _c in held["unexcused"]))
          == [("_held_reading.py", "declared_rels"), ("remind-tdd.py", "decide")])


def _pin_wording_cases(check):
    """The predicate's docstring and the guide say what the empty-`changed`
    pin reads and what it cannot see, in one wording held here - the texts
    once claimed the pin reported any empty listing, which a name bound to
    `[]` beforehand passes."""
    def flat(text):
        return " ".join(text.split())
    doc = flat(M.declared_git_rels.__doc__ or "")
    guide = flat(_text(os.path.join(_output.REPO_ROOT, "PLUGIN-BUILD-GUIDE.md")))
    carried = [(where, phrase) for where, text in (("docstring", doc),
                                                   ("guide", guide))
               for phrase in (_PIN_READS, _PIN_BLIND) if phrase not in text]
    check("dg11 the predicate's docstring and the guide each name what the "
          "empty-`changed` pin reads (%r) and what it cannot see (%r), and "
          "neither claims it reports any empty listing: missing %r"
          % (_PIN_READS, _PIN_BLIND, carried),
          not carried and "handing it an empty listing" not in guide
          and "handing an empty `changed` is reported" not in doc)


def _status_listing_cases(check):
    """`tree_changed_paths` is the hook-side reading of the listing
    `_scoped_commit.status_paths` makes - asked in `_config` so the hook path
    loads nothing from `scripts/` - and both read git's text through the one
    parser `_config.porcelain_z_paths`, each keeping its own answer for a git
    that will not say: `[]` here, `(None, why)` there."""
    import ast
    import _scoped_commit
    # Built rather than written: a rename (new name, then its source), a copy,
    # a name with a space, a non-ASCII name, a Windows separator, and the
    # empty trailing field git ends the listing with.
    raw = "\0".join(["R  new.txt", "old.txt", " M docs/a b.txt",
                     "C  copy.txt", "orig.txt", "?? u/café.txt",
                     " M win\\sep.txt", "D  gone.txt", ""])
    parsed = M.porcelain_z_paths(raw)
    check("dg12 THE ONE PARSER: a rename and a copy each list both names, a "
          "spaced and a non-ASCII name read verbatim, a backslash becomes a "
          "slash, and the listing comes back sorted once each: %r" % (parsed,),
          parsed == sorted(["new.txt", "old.txt", "docs/a b.txt", "copy.txt",
                            "orig.txt", "u/café.txt", "win/sep.txt",
                            "gone.txt"]))
    parsers = {}
    for name, source in _plugin_sources():
        for fn in ast.walk(ast.parse(source)):
            if isinstance(fn, ast.FunctionDef) and fn.name in (
                    "status_paths", "tree_changed_paths", "porcelain_z_paths"):
                parsers[(name, fn.name)] = (
                    any(isinstance(n, ast.While) for n in ast.walk(fn)),
                    sorted(set(_callee(n) for n in ast.walk(fn)
                               if isinstance(n, ast.Call)
                               and _callee(n) == "porcelain_z_paths")))
    check("dg13 THE PARSER EXISTS ONCE: `status_paths` and "
          "`tree_changed_paths` each hand git's text to `porcelain_z_paths` "
          "and loop over no fields of their own, and the loop lives in the "
          "parser alone: %r" % (sorted(parsers.items()),),
          parsers.get(("_scoped_commit.py", "status_paths"))
          == (False, ["porcelain_z_paths"])
          and parsers.get(("_config.py", "tree_changed_paths"))
          == (False, ["porcelain_z_paths"])
          and parsers.get(("_config.py", "porcelain_z_paths"), (False,))[0])
    root = os.path.realpath(_harness.fixture_root("cfg-status-listing-"))

    def git(*argv):
        return _harness.git(root, "-c", "user.email=t@t.t", "-c", "user.name=t",
                            "-c", "commit.gpgsign=false", *argv,
                            prefix=("git",), timeout=20)

    def put(rel, text):
        target = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    git("init", "-q")
    spaced, accented = "docs/a b.txt", "docs/café.txt"
    for rel in ("old.txt", spaced, accented, "gone.txt"):
        put(rel, "v0 %s\n" % (rel,))
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("mv", "old.txt", "new.txt")
    put(spaced, "v1\n")
    put(accented, "v1\n")
    put("u/nñ x/deep.txt", "untracked\n")
    os.remove(os.path.join(root, "gone.txt"))
    ours = M.tree_changed_paths(root)
    theirs, why = _scoped_commit.status_paths(root)
    wanted = {"old.txt", "new.txt", spaced, "gone.txt", "u/nñ x/deep.txt"}
    check("dg6 over a real git listing the two answers of the one parser "
          "agree - a rename's both names, a spaced name, a non-ASCII name and "
          "a deep untracked file each read verbatim, none quoted: ours %r, "
          "theirs %r (%s)" % (ours, theirs, why),
          theirs is not None and ours == theirs
          and wanted <= set(ours)
          and [p for p in ours if p.startswith("docs/caf")]
          and not [p for p in ours if p.startswith('"') or "\\" in p])
    away = os.path.realpath(_harness.fixture_root("cfg-status-none-"))
    none_ours = M.tree_changed_paths(away)
    none_theirs, none_why = _scoped_commit.status_paths(away)
    check("dg7 SECOND DIRECTION: a directory git will not list reads as no "
          "changed paths here, where `status_paths` says why it could not: "
          "%r %r %r" % (none_ours, none_theirs, none_why),
          none_ours == [] and none_theirs is None and bool(none_why))


# The readers of "declared" whose answers must agree with the plan gate's:
# (file, function, how many calls of the shared predicate it makes at least).
# A fixed list, so a reader that never called the predicate is not here: dg8's
# derived reach is what asks the rest.
_DECLARED_READERS = (("commit-task-work.py", "owned_rels", 1),
                     ("drive-phase.py", "submit_strays", 2),
                     ("drive-phase.py", "head_move", 1),
                     ("audit-task.py", "_uncommitted_leftovers", 1),
                     ("audit-task.py", "_commit_touches", 1),
                     ("integrate-task.py", "undeclared_paths", 1),
                     ("_invariants.py", "commit_scope", 1))

# What the empty-`changed` pin reads, and what it cannot see - the wording the
# predicate's docstring and the guide each carry (dg11).
_PIN_READS = ("an empty literal, an `or` fallback ending in one, or a "
              "conditional with one as a branch")
_PIN_BLIND = "a listing bound to a name earlier, or a `tree` git will not list"

# The `files` half of "declared", answered on its own. A function whose
# return carries one of these answers is one too (`_files_half_reach`), so a
# reader is followed out to its callers. The reach is derived through the
# fixed name lists below - what puts an entry to a question
# (`_ENTRY_MATCHERS`), what carries a value (`_CARRIERS`, `_CARRYING_METHODS`)
# and what spells one (`_SPELLINGS`) - so a value passing through a function
# of a module's own outside them is lost: `_wave._declared` spells each entry
# with its own `_bare`, so `_wave.overlap` and its callers are not reached.
_FILES_HALF_SEEDS = ("declared_task_map", "declared_rels")
# Planted readers of the shapes a listed pin missed (dg14), each of which a
# derived reach must name: a direct match, a reader through the excused
# owner `declared_work` and its own caller, a sign-off invariant, and an
# integration handing the entries to its helper.
_PLANTED_REACH = (
    "import _loader\n"
    "import _scoped_commit\n\n\n"
    "def stray_of(task, rel):\n"
    "    return not any(covers(e, rel) for e in task.get('files') or [])\n\n\n"
    "def carried(task, p, g):\n"
    "    return [rel for _n, rel in _scoped_commit.declared_work(task, p, g)]\n\n\n"
    "def asks_carried(task, p, g, rel):\n"
    "    return rel in carried(task, p, g)\n\n\n"
    "def scope_invariant(phase, g, p):\n"
    "    hc = _loader.load_hooks_config(modname='audit__config')\n"
    "    breaches = []\n"
    "    for task in phase.get('tasks') or []:\n"
    "        allowed = [hc.plan_to_git(f, g, p) for f in task.get('files') or []]\n"
    "        for path in task.get('staged') or []:\n"
    "            if not any(covers(a, path) for a in allowed):\n"
    "                breaches.append(path)\n"
    "    return result('commit-scope', breaches)\n\n\n"
    "def judged(declared, paths):\n"
    "    return sorted(p for p in paths\n"
    "                  if not any(covers(d, p) for d in declared))\n\n\n"
    "def integrated(task, paths):\n"
    "    extra = judged(task.get('files') or [], paths)\n"
    "    return len(extra)\n")
# Their quiet twins (dg15): the same questions asked through the shared
# predicate, the caller of such a reader, a helper matching whatever it is
# handed, and a count of a task's entries that asks no declared question.
_PLANTED_QUIET = (
    "import _loader\n\n\n"
    "def matched(declared, paths):\n"
    "    return [p for p in paths if not any(covers(d, p) for d in declared)]\n\n\n"
    "def through_predicate(m, p, g, t, paths):\n"
    "    hc = _loader.load_hooks_config(modname='audit__config')\n"
    "    declared = hc.declared_git_rels(m, p, g, also=[t], only=t,\n"
    "                                    changed=paths)\n"
    "    return matched(declared, paths)\n\n\n"
    "def asks_predicate(m, p, g, t, paths):\n"
    "    return through_predicate(m, p, g, t, paths)\n\n\n"
    "def counted(task):\n"
    "    return len(task.get('files') or [])\n")
# A matcher written by hand over the raw entries (dg16): an equality and a
# prefix test of a path against each entry, which never strips a line range
# and never asks the outputs half - the shape the drive's own commit check
# once had.
_PLANTED_HAND = (
    "def moved_by(task, touched):\n"
    "    return [p for p in touched for f in task.get('files') or []\n"
    "            if p == f or p.startswith(f + '/')]\n\n\n"
    "def equal_only(task, rel):\n"
    "    return any(rel == f for f in task.get('files') or [])\n\n\n"
    "def prefixed(task, rel):\n"
    "    return [f for f in task['files'] if rel.startswith(f)]\n")
# Their quiet twins (dg17): the same comparisons over values that are no
# entry, and comparisons of an entry with a literal - the entry's own shape,
# no path put to it.
_PLANTED_HAND_QUIET = (
    "def same_path(a, b):\n"
    "    return a == b or a.startswith(b + '/')\n\n\n"
    "def no_entries(task):\n"
    "    return task.get('files') == []\n\n\n"
    "def docs_entries(task):\n"
    "    return [f for f in task.get('files') or [] if f.startswith('docs/')]\n")
# The shared predicate: a files-half call inside its body IS the reading of
# both halves, and needs no row.
_PREDICATE = ("_config.py", "declared_git_rels")
# The `outputs` half. A row claiming its function pairs the two must call one.
_OUTPUTS_HALF = frozenset(("declared_outputs", "in_progress_outputs",
                           "task_covered_outputs", "output_git_rels"))
_NUDGE = ("advisory output, never a verdict, read from the `files` half alone: "
          "a path only a running task's `outputs` pattern covers is ")
_WORK_NAMES = ("a caller of declared_work, reading which enumerated `files` "
               "entries are the task's work by name - a pattern names no "
               "entry - where ")
_DEPENDANTS = ("the brief's dependant section over _dependant_scope: which "
               "files depend on the ones a task enumerates")
_REVIEW_DIFF = ("the reviewer's diff is restricted to the enumerated `files` "
                "as pathspecs, so a changed path only the task's `outputs` "
                "pattern covers is not in it; the gap is named here rather "
                "than excused, for ")
_IMPACT = ("the impact check's chain over _owed_now: the readers owed by "
           "the files a task enumerates, bounded by their line ranges, which "
           "a pattern does not carry")
_WIDENING = ("a widening of the enumerated `files` list skips an entry it "
             "already holds - a list edit, never whether a change is "
             "declared")
# Every function under hooks/ and scripts/ that reads the `files` half outside
# the predicate: (basename, function, pairs, reason). `pairs` claims the
# function also asks the outputs half, and is checked; a row with `pairs`
# False says why the outputs half is not its question, or names the gap.
_FILES_ALONE_EXEMPT = (
    ("_block_culprit.py", "sweep_verdict", False,
     "the dict is the sweep's summary (`_runner_output.sweep_summary`), no "
     "task's: `files` is how many suite files it ran, compared with how many "
     "came back ok"),
    ("_config.py", "declared_task_map", False,
     "the `files` half itself, the seed: the predicate reads it beside the "
     "outputs half, and the membership test here only keeps one task's row "
     "from repeating under an entry"),
    ("_config.py", "in_progress_task_map", False,
     "the plan gate's `files` map over the plan on disk, a wrapper of "
     "declared_task_map; each caller of it is held by its own row"),
    ("_config.py", "in_progress_files", False,
     "the key set of in_progress_task_map, a wrapper; its caller is held by "
     "its own row"),
    ("_config.py", "task_covered_files", False,
     "the `files` half a tree's running work covers, a wrapper whose other "
     "half is task_covered_outputs; each caller is held by its own row"),
    ("_config.py", "task_binding", True,
     "a bound tree's coverage: the bound task's files and its honoured "
     "outputs, both read here"),
    ("require-plan.py", "decide", True,
     "the plan gate's verdict: the files map first, then a running task's "
     "outputs pattern, both halves asked in this function"),
    ("remind-tdd.py", "decide", False,
     _NUDGE + "nudged as uncovered, worded by no task's tests.mode"),
    ("guard-bash-writes.py", "decide", False,
     _NUDGE + "reported here as an uncovered shell write"),
    ("guard-secrets-read.py", "_ungoverned_write_target", False,
     "the shell-write arm of the plan gate reads the `files` half alone, so a "
     "source-file write only a running task's `outputs` pattern covers is "
     "graded uncovered here though the Edit arm opens it; the gap is named "
     "here rather than excused"),
    ("_held_reading.py", "declared_rels", False,
     "one task's `files` spelled as git-root paths, the seed the held "
     "reading calls; each caller is held by its own row"),
    ("_block_culprit.py", "fix_task", False,
     "a fix task's scope, written as the plan spells it: the culprit task's "
     "enumerated `files` copied as they stand and the red suite added once, "
     "both project-relative; the membership test keeps the suite from "
     "repeating and nothing is read as declared or covered"),
    ("audit-task.py", "_adoption", False,
     _WORK_NAMES + "a start's `--adopt` may claim only a path an enumerated "
     "entry covers: adopting takes a path's uncommitted change as this "
     "task's work, and a pattern names no path until a run makes one, so a "
     "change only the task's `outputs` pattern covers is refused rather "
     "than adopted"),
    ("_held_reading.py", "held_reading", False,
     "the start's hand-over check, and the commit's --adopt hint: which of "
     "this task's enumerated `files` "
     "hold dirt another attempted task also enumerates - whose unfinished "
     "work a file holds, asked before any run makes the path a pattern "
     "would cover, never whether a change is declared"),
    ("_scoped_commit.py", "declared_change", False,
     "a no-change close's evidence: whether any enumerated `files` entry "
     "moved since the start; a pattern names no path until a run makes one, "
     "and a no-change close made none"),
    ("audit-task.py", "_owed_now", False,
     "the impact check's bound: the files a task edits by its enumerated "
     "entries and their line ranges, which a pattern does not carry"),
    ("_scoped_commit.py", "declared_work", False,
     "which `files` entries are work, by name, for the task commit, the close "
     "and their refusals; the commit stages the changed paths a task's "
     "outputs cover through output_git_rels beside it"),
    ("_scoped_commit.py", "close_evidence_refusal", False,
     _WORK_NAMES + "the refusal names the entries it found no change to"),
    ("audit-lookup.py", "_dependant_scope", False,
     "the brief's dependant search: which files depend on the ones a task "
     "enumerates; a pattern names no file to search for before a run"),
    ("audit-lookup.py", "dependant_lines", False, _DEPENDANTS),
    ("audit-lookup.py", "dependants_listing", False, _DEPENDANTS),
    ("audit-lookup.py", "_reuse_found", False,
     "the brief's reuse search: which existing helpers answer what a task is "
     "about, searched over the entries it enumerates; a pattern names no "
     "file to search under before a run"),
    ("audit-lookup.py", "documented_lines", False,
     "the brief's documentation pointers: where the files a task enumerates "
     "are documented; a pattern names no file to look up"),
    ("audit-lookup.py", "_phase_scope_lines", False,
     "the phase brief lists the phase diff's paths no task's `files` "
     "enumerate, read from the `files` half alone, so a path only a task's "
     "`outputs` pattern covers is listed there too; the gap is named here "
     "rather than excused"),
    ("audit-lookup.py", "compose_reviewer_brief", False,
     _REVIEW_DIFF + "a member's brief"),
    ("audit-lookup.py", "phase_brief_parts", False,
     _REVIEW_DIFF + "each owed task's own diff in the phase brief"),
    ("audit-task.py", "_unanswered_readers", False, _IMPACT),
    ("audit-task.py", "_answered_readers", False, _IMPACT),
    ("audit-task.py", "_declared_reader_notes", False,
     _IMPACT + ", asked of a task at creation so a reader declared with its "
     "`--files` is recorded as the answer `scope --files +` would record"),
    ("audit-task.py", "_sibling_unanswered", False,
     _IMPACT + ", asked of every other pending task of the refused task's "
     "phase so one refusal names them all"),
    ("audit-task.py", "_locked_start", False, _IMPACT),
    ("audit-task.py", "add_report", False,
     _IMPACT + ", asked after the add's write and its lock release so its "
     "warning names the readers `start` would refuse over"),
    ("audit-task.py", "_close_evidence_refusal", False,
     _WORK_NAMES + "the attempt's span asks which earlier commit changed one "
     "of them; whether the closing commit itself changes what the task "
     "declares is _commit_touches' question, asked through "
     "declared_git_rels with both halves"),
    ("audit-task.py", "_dirty_declared", False,
     _WORK_NAMES + "the start's warning names which of them the snapshot "
     "just taken already holds dirty, in the plan's spelling; a dirty path "
     "only an `outputs` pattern covers has no entry to name"),
    ("audit-task.py", "_locked_scope", False,
     "the scope verb edits the enumerated `files` list itself: the impact "
     "check over the widened entries, and the `fileIndex` rows the released "
     "entries give back - a list edit, never whether a change is declared"),
    ("audit-task.py", "_locked_phase_scope", False,
     _IMPACT + ", asked of every selected task of one phase before the one "
     "write that adds the entries; " + _WIDENING + ", the same skip `scope` "
     "makes, over the entries a task holds"),
    ("_scope_companions.py", "derive", False,
     "which derived companions the enumerated `files` already carry, so a "
     "widening does not repeat an entry - a list edit, never whether a change "
     "is declared"),
    ("commit-task-work.py", "stage_targets", True,
     "the task commit's allow-list: the enumerated entries, each tested "
     "against the records and classified, and the changed paths the task's "
     "own honoured outputs cover through output_git_rels"),
    ("commit-task-work.py", "_declarers", False,
     "the hand-over check: which other attempted task's enumerated `files` "
     "hold a path - whose unfinished work it is, never whether a change is "
     "declared"),
    ("commit-task-work.py", "predecessor_carries", False,
     "the replaced predecessor's enumerated `files` against the paths the "
     "commit holds - whose declaration the before-half of a mixed file is, "
     "never whether a change is declared"),
    ("commit-task-work.py", "work_names", False,
     _WORK_NAMES + "narrowed to the git-root paths the commit holds as work"),
    ("commit-task-work.py", "_commit_work", False,
     _WORK_NAMES + "handed to the close-evidence refusal"),
    ("commit-task-work.py", "ways_past", False,
     _WORK_NAMES + "the refusal's `--adopt` suggestion respells a dirty path "
     "under an enumerated entry the way the plan spells that entry, so the "
     "pasted value is one the start accepts; a path no entry covers is "
     "printed as it is"),
    ("drive-phase.py", "own_commit", False,
     _WORK_NAMES + "the attempt's own commit is the one changing one of them"),
    ("drive-phase.py", "widen_task", False, _WIDENING),
    ("drive-phase.py", "apply_answer", False, _WIDENING),
    ("drive-phase.py", "follow_red_gate", False, _WIDENING),
    ("drive-phase.py", "stray_step", False,
     "the executor's named strays minus the enumerated `files`: the names "
     "come from its submit, which counts a path the task's own outputs cover "
     "as declared through declared_git_rels, so none of them is one"),
    ("drive-phase.py", "scope_gap", False,
     "whether the enumerated `files` already hold one of the runner's config "
     "files, so a scope gap with nothing to widen is not asked - a list edit, "
     "never whether a change is declared"),
    ("drive-phase.py", "widen_facts", True,
     "which path a widen or a reader the drive declares itself would take "
     "from another task - running, a wave member or holding a tree - read "
     "over both halves of what that task declares"),
    ("require-plan.py", "_declares", False,
     "whether an in-session widen landed: the scope verb adds the path to "
     "the task's `files`, so that half is the record it writes; a path a "
     "running task's `outputs` pattern covers never reaches the widen, "
     "step 3b allowed it first"),
    ("require-plan.py", "_ask_widen", False,
     "the caller of _declares, held by that row's reason"),
    ("_session_widen.py", "owners", True,
     "which other live task - running, a wave member or holding a tree - "
     "holds the path a writer's session asks to be widened by, read over "
     "both halves of what that task declares"),
    ("drive-phase.py", "runtime_boot_root", False,
     "whether a phase's enumerated `files` lie under the runtime boot's "
     "appRootPath, read from the `files` half alone, so a phase whose only "
     "app change is a path a task's `outputs` pattern covers owes no boot "
     "here; the gap is named here rather than excused"),
    ("drive-phase.py", "run_signoff", False,
     "the caller of runtime_boot_root, held by that row's gap"),
    ("_config.py", "declaring_tasks", False,
     "the refusal text's owner list: coverage is covering_key's, and the "
     "equality only says whether the covering entry names the path itself, "
     "which the message words differently - never whether a path is "
     "declared"),
    ("require-plan.py", "_record_observed", False,
     "the `files` key read is the plan gate's own observed-writes record, no "
     "task's: which paths this session was told about"),
)


def _callee(call):
    """The bare name a call reaches: `f` of `f(...)` and of `x.f(...)`."""
    import ast
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return getattr(call.func, "id", None)


def _plugin_sources():
    """`[(basename, source)]` for every `.py` under hooks/ and scripts/."""
    out = []
    for top in (_harness.HOOKS_DIR, _harness.SCRIPTS_DIR):
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for filename in sorted(f for f in filenames if f.endswith(".py")):
                out.append((filename, _text(os.path.join(dirpath, filename))))
    return out


def _empty_spelling(node):
    """Whether `node` spells "no changed paths": an empty literal, an `or`
    fallback ending in one, or a conditional with one as a branch."""
    import ast
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and not node.elts:
        return True
    if isinstance(node, ast.Dict) and not node.keys:
        return True
    if isinstance(node, ast.Constant) and node.value in ("", b""):
        return True
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
        return _empty_spelling(node.values[-1])
    if isinstance(node, ast.IfExp):
        return _empty_spelling(node.body) or _empty_spelling(node.orelse)
    return False


def _predicate_calls(source, name):
    """`[(file, function, line, opted_out)]` - every call of
    `declared_git_rels` in `source`, with the function it sits in."""
    import ast
    out = []

    def visit(node, fn):
        for child in ast.iter_child_nodes(node):
            inner = (child.name if isinstance(child, (ast.FunctionDef,
                                                      ast.AsyncFunctionDef))
                     else fn)
            if isinstance(child, ast.Call) and _callee(child) == "declared_git_rels":
                given = [k.value for k in child.keywords if k.arg == "changed"]
                given += child.args[5:6]
                out.append((name, fn, child.lineno,
                            any(_empty_spelling(g) for g in given)))
            visit(child, inner)
    visit(ast.parse(source), None)
    return out


def _readers_missing(calls):
    """Each `_DECLARED_READERS` row reaching the predicate fewer times than it
    should: `(file, function, calls seen)`."""
    misses = []
    for filename, fn, least in _DECLARED_READERS:
        seen = len([c for c in calls if c[0] == filename and c[1] == fn])
        if seen < least:
            misses.append((filename, fn, seen))
    return misses


def _defs_of(tree):
    """`[(function node, enclosing function nodes, outermost first)]`."""
    import ast
    out = []

    def visit(node, chain):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append((child, chain))
                visit(child, chain + [child])
            else:
                visit(child, chain)
    visit(tree, [])
    return out


# --- the reach of the declared pin -------------------------------------------
# Who answers a "declared" question from a task's `files` is DERIVED, never
# listed: a list of readers was pinned three times and each time the next
# review found a reader outside it - an invariant, an integration, a caller of
# an excused owner. Three labels flow through a function's own statements: the
# raw entries (`_RAW`, a `files` key read), an answer built from them
# (`_ANSWER`), and a parameter's own value (`_PARAM` + its name), which is how
# a function whose parameter reaches a matcher is found to be one.
_RAW = "raw"
_ANSWER = "answer"
_PARAM = "param:"
# What puts a `files` entry to a declared question: each takes the entry, or
# the map of entries, as its FIRST argument - the place a raw entry is read.
_ENTRY_MATCHERS = frozenset(("covers", "covering_key", "plan_to_git"))
# The keyword spellings of that first argument.
_ENTRY_KEYWORDS = frozenset(("entry", "file_map"))
# Calls a value passes through still saying what it said about the plan: the
# builtins that only reshape it, the methods that read or reshape it, and the
# spellings that turn an entry into a path.
_CARRIERS = frozenset(("sorted", "set", "list", "tuple", "frozenset",
                       "reversed", "iter", "next", "enumerate", "zip",
                       "filter", "map", "any", "all", "bool", "min", "max"))
_CARRYING_METHODS = frozenset(("keys", "values", "items", "get", "copy",
                               "union", "intersection", "difference", "strip",
                               "rstrip", "lstrip", "replace", "lower"))
_SPELLINGS = frozenset(("str", "_strip_line_suffix", "strip_line_suffix",
                        "normpath", "join", "_rel", "relpath"))
# The carrying methods whose first argument is a key, not a value.
_LOOKUPS = frozenset(("get", "pop"))
# The calls that grow a container from their arguments.
_MUTATORS = frozenset(("append", "extend", "add", "update", "insert",
                       "setdefault"))


def _is_files_read(node):
    """Whether `node` reads a `files` key: `x.get("files")` or `x["files"]`."""
    import ast
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get" and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == "files"):
        return True
    if isinstance(node, ast.Subscript):
        key = node.slice
        key = key if isinstance(key, ast.Constant) else getattr(key, "value",
                                                                key)
        return isinstance(key, ast.Constant) and key.value == "files"
    return False


def _file_units(name, tree):
    """`(units, modules, names)` for one parsed file, in ONE walk of it.

    `units` holds each function as `(basename, node, chain, own nodes)` - its
    own nodes being those outside a nested function or lambda, which are units
    of their own. `modules` and `names` are what the file's calls resolve
    through: a name bound by `import`, or by an assignment from a loader
    handed a `.py` basename (`load_hooks_config` loads `_config.py`), maps to
    that basename; a name a `from X import` binds maps to `(basename,
    name)`."""
    import ast
    units, modules, names = [], {}, {}

    def note(node):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules[alias.asname or alias.name] = alias.name + ".py"
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = (node.module + ".py",
                                                     alias.name)
        elif (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
              and len(node.targets) == 1
              and isinstance(node.targets[0], ast.Name)):
            bound = node.targets[0].id
            if _callee(node.value) == "load_hooks_config":
                modules[bound] = "_config.py"
                return
            for arg in list(node.value.args) + [k.value for k in
                                                node.value.keywords]:
                if (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                        and arg.value.endswith(".py")):
                    modules[bound] = os.path.basename(arg.value)

    def visit(node, chain, own):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                mine = []
                units.append((name, child, chain, mine))
                visit(child, chain + [child], mine)
                continue
            note(child)
            if isinstance(child, ast.Lambda):
                visit(child, chain, None)
                continue
            if own is not None:
                own.append(child)
            visit(child, chain, own)
    visit(tree, [], None)
    return units, modules, names


def _builtin_method_names():
    """The method names of the builtin containers, strings and files - an
    attribute call by one of these is never resolved by name alone."""
    import io
    out = set()
    for kind in (list, dict, set, frozenset, tuple, str, bytes, object,
                 io.TextIOWrapper, io.BufferedReader):
        out.update(dir(kind))
    return frozenset(out)


def _call_targets(trees):
    """`(units, targets)`: each function as `(basename, node, chain, own
    nodes)`, and `{id(call): (basename, function)}` for every call it makes
    that resolves - a bare name to the file's own function of that name or to
    what a `from` import bound, an attribute to the module its receiver
    names, and failing both to the one function of that name in the walk
    when exactly one file defines it and it is no builtin's method."""
    import ast
    units, defined, owners, aliases = [], {}, {}, {}
    for name, tree in trees:
        found, modules, imported = _file_units(name, tree)
        aliases[name] = (modules, imported)
        units += found
        for _name, fn, _chain, _nodes in found:
            defined.setdefault(name, set()).add(fn.name)
            owners.setdefault(fn.name, set()).add(name)
    builtin = _builtin_method_names()
    targets = {}
    for name, _fn, _chain, nodes in units:
        modules, imported = aliases[name]
        for call in (n for n in nodes if isinstance(n, ast.Call)):
            fname = _callee(call)
            if fname is None:
                continue
            hit = None
            if isinstance(call.func, ast.Name):
                if fname in defined.get(name, ()):
                    hit = (name, fname)
                elif fname in imported:
                    hit = imported[fname]
            elif isinstance(call.func.value, ast.Name):
                module = modules.get(call.func.value.id)
                if module is not None:
                    hit = (module, fname)
            if hit is None and len(owners.get(fname, ())) == 1 and not (
                    isinstance(call.func, ast.Attribute) and fname in builtin):
                hit = (next(iter(owners[fname])), fname)
            if hit is not None and hit[1] in defined.get(hit[0], ()):
                targets[id(call)] = hit
    return units, targets


def _unit_bindings(nodes):
    """`[(name, value node)]` - every name a unit's statements bind or grow,
    and the node its value comes from: an assignment, an augmented one, a
    loop or comprehension target, a subscript store into the name, and a
    mutator call (`x.append(v)`) growing it."""
    import ast
    out = []
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                base = target
                while isinstance(base, (ast.Subscript, ast.Attribute)):
                    base = base.value
                out += [(n.id, node.value) for n in ast.walk(base)
                        if isinstance(n, ast.Name)
                        and not isinstance(target, ast.Attribute)]
        elif isinstance(node, ast.AugAssign) and isinstance(node.target,
                                                            ast.Name):
            out.append((node.target.id, node.value))
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            out += [(n.id, node.iter) for n in ast.walk(node.target)
                    if isinstance(n, ast.Name)]
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr in _MUTATORS
              and isinstance(node.func.value, ast.Name)):
            out += [(node.func.value.id, arg) for arg in node.args]
    return out


def _membership(node):
    """Whether `node` is one `x in y` / `x not in y` comparison."""
    import ast
    return (isinstance(node, ast.Compare) and len(node.ops) == 1
            and isinstance(node.ops[0], (ast.In, ast.NotIn)))


def _equality(node):
    """Whether `node` is one `x == y` comparison. An inequality is not one:
    the `!=` the walk meets beside a `files` key compares a sweep summary's
    counts, and a matcher written by hand tests a path with `==`."""
    import ast
    return (isinstance(node, ast.Compare) and len(node.ops) == 1
            and isinstance(node.ops[0], ast.Eq))


def _prefix_test(node):
    """Whether `node` is a `x.startswith(prefix, ...)` call."""
    import ast
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "startswith" and bool(node.args))


def _literal(node):
    """Whether `node` is a constant, or a container of nothing but constants -
    a value no path was put into."""
    import ast
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return all(_literal(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(_literal(e) for e in list(node.keys) + list(node.values)
                   if e is not None)
    return False


def _unit_reading(unit, env0, targets, readers, sinks, positions):
    """`(env, readings, sinks, returned)` for one function, given the raw
    names it inherits from the functions around it.

    A READING is a call of a function whose return carries an answer, a
    matcher handed a raw entry first, a call handing a raw value to a
    parameter some function puts to a matcher, `x in <raw entries>` with
    `x` not itself raw, or a matcher written by hand: `x == <raw entry>`
    (either side) with `x` neither raw nor a literal, and
    `x.startswith(<raw entry>)` with `x` not raw. Its result is an answer. A parameter reaching a
    matcher's first argument, or another function's sink, is a sink of this
    one - a membership test is not, since a helper deduplicating two lists
    asks no declared question - and `returned` is every label a `return`
    carries."""
    import ast
    name, fn, _chain, nodes = unit
    env = dict(env0)
    args = fn.args
    for param in ([a.arg for a in getattr(args, "posonlyargs", [])]
                  + [a.arg for a in args.args + args.kwonlyargs]):
        env[param] = frozenset([_PARAM + param])
    memo = {}
    empty = frozenset()

    def watched(call):
        if _callee(call) in _ENTRY_MATCHERS:
            return call.args[:1] + [k.value for k in call.keywords
                                    if k.arg in _ENTRY_KEYWORDS]
        target = targets.get(id(call))
        if target not in sinks:
            return []
        order = positions[target]
        return ([a for i, a in enumerate(call.args)
                 if i < len(order) and order[i] in sinks[target]]
                + [k.value for k in call.keywords if k.arg in sinks[target]])

    def raw_membership(node):
        return (_RAW in label(node.comparators[0])
                and _RAW not in label(node.left))

    def raw_equality(node):
        sides = (node.left, node.comparators[0])
        return any(_RAW in label(a) and _RAW not in label(b) and not _literal(b)
                   for a, b in (sides, sides[::-1]))

    def raw_prefix(node):
        return (_RAW in label(node.args[0])
                and _RAW not in label(node.func.value))

    def hand_rolled(node):
        """The callee a hand-written matcher over raw entries is reported
        under, or None."""
        if _equality(node) and raw_equality(node):
            return "=="
        if _prefix_test(node) and raw_prefix(node):
            return "startswith"
        return None

    def reads(call):
        target = targets.get(id(call))
        if target == _PREDICATE:
            return False
        return target in readers or any(_RAW in label(a) for a in watched(call))

    def label(node):
        key = id(node)
        if key not in memo:
            memo[key] = empty
            memo[key] = flow(node)
        return memo[key]

    def flow(node):
        if isinstance(node, ast.Name):
            return env.get(node.id, empty)
        if _is_files_read(node):
            return frozenset([_RAW])
        if isinstance(node, (ast.Lambda, ast.Dict, ast.Attribute)):
            return empty
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            return empty
        if hand_rolled(node):
            return frozenset([_ANSWER])
        if isinstance(node, ast.Call):
            if targets.get(id(node)) == _PREDICATE:
                return empty
            if reads(node):
                return frozenset([_ANSWER])
            fname = _callee(node)
            bare = isinstance(node.func, ast.Name)
            if not (fname in _ENTRY_MATCHERS or fname in _SPELLINGS
                    or (bare and fname in _CARRIERS)
                    or (not bare and fname in _CARRYING_METHODS)):
                return empty
            parts = list(node.args) + [k.value for k in node.keywords]
            if fname in _LOOKUPS and not bare:
                # `d.get(key, default)`: the value is the receiver's or the
                # default's, never the key's.
                parts = list(node.args[1:])
            parts += [] if bare else [node.func.value]
        elif _membership(node) and raw_membership(node):
            return frozenset([_ANSWER])
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            parts = [node.elt]
        elif isinstance(node, ast.DictComp):
            parts = [node.key, node.value]
        elif isinstance(node, ast.IfExp):
            parts = [node.body, node.orelse]
        else:
            parts = list(ast.iter_child_nodes(node))
        out = empty
        for part in parts:
            out |= label(part)
        return out

    bindings = _unit_bindings(nodes)
    grew = True
    while grew:
        grew = False
        for bound, value in bindings:
            got = label(value)
            if not got <= env.get(bound, empty):
                env[bound] = env.get(bound, empty) | got
                memo.clear()
                grew = True
    readings, found, returned = [], set(), empty
    for node in nodes:
        if isinstance(node, ast.Return) and node.value is not None:
            returned |= label(node.value)
        reached = []
        if hand_rolled(node):
            readings.append((name, fn.name, node.lineno, hand_rolled(node)))
        if isinstance(node, ast.Call):
            if reads(node):
                readings.append((name, fn.name, node.lineno, _callee(node)))
            reached = watched(node)
        elif _membership(node) and raw_membership(node):
            readings.append((name, fn.name, node.lineno, "in"))
        for arg in reached:
            found |= set(l[len(_PARAM):] for l in label(arg)
                         if l.startswith(_PARAM))
    return env, readings, found, returned


def _files_half_reach(sources):
    """`{"readers", "readings", "outputs"}` over `[(basename, source)]`, to
    a fixed point: `readers` the functions whose return carries an answer
    read from the `files` half - the seeds and every function found to be one
    - `readings` each `(basename, function, line, callee)` that reads it, and
    `outputs` the functions that call an outputs-half name.

    The predicate is no unit and its call carries nothing: what it answers is
    both halves. A matcher's own body is the matcher, not a reader."""
    import ast
    trees = [(name, ast.parse(source)) for name, source in sources]
    units, targets = _call_targets(trees)
    positions = dict(((name, fn.name), [a.arg for a in fn.args.args])
                     for name, fn, _chain, _nodes in units)
    readers = set((name, fn.name) for name, fn, _c, _n in units
                  if fn.name in _FILES_HALF_SEEDS)
    sinks = {}
    outputs = set((name, fn.name) for name, fn, _chain, nodes in units
                  if any(isinstance(n, ast.Call) and _callee(n) in _OUTPUTS_HALF
                         for n in nodes))
    # What can make a unit read, fixed before the walk: a `files` read or a
    # matcher among its own nodes, and the functions it calls. A unit with
    # neither, inheriting no raw name and calling no reader or sink, is
    # skipped - it can produce no label the walk reads.
    local = dict((id(fn), any(_is_files_read(n) or (
        isinstance(n, ast.Call) and _callee(n) in _ENTRY_MATCHERS)
        for n in nodes)) for _name, fn, _chain, nodes in units)
    called = dict((id(fn), set(targets[id(n)] for n in nodes
                               if isinstance(n, ast.Call) and id(n) in targets))
                  for _name, fn, _chain, nodes in units)
    while True:
        grew, envs, readings = False, {}, []
        for unit in units:
            name, fn, chain, _nodes = unit
            key = (name, fn.name)
            if key == _PREDICATE or fn.name in _ENTRY_MATCHERS:
                continue
            env0 = {}
            for outer in chain:
                env0.update(envs.get(id(outer), {}))
            if not (env0 or local[id(fn)]
                    or called[id(fn)] & (readers | set(sinks))):
                continue
            env, found, reached, returned = _unit_reading(
                unit, env0, targets, readers, sinks, positions)
            envs[id(fn)] = dict((k, v & frozenset([_RAW]))
                                for k, v in env.items() if _RAW in v)
            readings += found
            if _ANSWER in returned and key not in readers:
                readers.add(key)
                grew = True
            if reached - sinks.get(key, set()):
                sinks[key] = sinks.get(key, set()) | reached
                grew = True
        if not grew:
            return {"readers": readers, "readings": sorted(set(readings)),
                    "outputs": outputs}


def _files_half_report(sources, exempt, reach=None):
    """`{"names", "unexcused", "stale"}` over `[(basename, source)]`.

    A FILES-HALF CALL is a reading `_files_half_reach` derives, reported under
    the function it sits in: a call of a function whose return carries an
    answer read from the `files` half - which is how a caller of an excused
    owner is reached, the owner's row excusing the owner alone - a matcher
    (`covers`, `covering_key`, `plan_to_git`) handed a raw `files` entry
    first, a raw value handed to a parameter some function puts to a matcher,
    `x in <raw entries>`, or a matcher written by hand (`x == <raw entry>`,
    `x.startswith(<raw entry>)`). One inside the predicate is the predicate. Any
    other needs an `exempt` row with a reason, and a row claiming `pairs`
    needs its function to call an outputs-half name; a blank reason or a false
    pairing excuses nothing. A row matching no files-half call, or whose
    reason is blank, or whose pairing is false, is stale.

    WHAT THIS CANNOT SEE: a `files` value carried through a call it does not
    know to carry one (a helper of its own, a `dict` built around it), a
    parameter reaching a matcher only through such a call, an answer handed
    on as an argument rather than returned, an attribute call whose
    receiver it cannot place when more than one file defines the name, and a
    hand-written matcher in a helper handed the entries as a parameter - the
    comparison makes no parameter a sink - or spelled as an inequality. The
    `files` key it reads is any dict's, so a row may say the dict is no
    task's."""
    reach = _files_half_reach(sources) if reach is None else reach
    names = set(fn for _name, fn in reach["readers"])
    outputs = reach["outputs"]
    calls = sorted(set(c for c in reach["readings"]
                       if (c[0], c[1]) != _PREDICATE),
                   key=lambda c: (c[0], c[2]))
    seen = set(name for name, _source in sources)
    valid, stale = set(), []
    for filename, fn, pairs, reason in exempt:
        mine = [c for c in calls if (c[0], c[1]) == (filename, fn)]
        if filename not in seen:
            stale.append((filename, fn, "names a file the walk never reads"))
        elif not mine:
            stale.append((filename, fn, "names a function making no "
                                        "files-half call"))
        elif not str(reason).strip():
            stale.append((filename, fn, "carries no reason"))
        elif pairs and (filename, fn) not in outputs:
            stale.append((filename, fn, "claims to pair the outputs half and "
                                        "calls none of it"))
        else:
            valid.add((filename, fn))
    unexcused = [c for c in calls if (c[0], c[1]) not in valid]
    return {"names": names, "unexcused": unexcused, "stale": stale}


def _gu_plan(root, text):
    """A one-file plan of `text` at `root`'s default manifest path."""
    path = Path(root) / "docs" / "audit" / "audit-plan.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return "docs/audit/audit-plan.json"


_GU_PLAN = json.dumps({"meta": {"version": 2}, "phases": [
    {"id": "P1", "title": "One", "status": "in_progress", "tasks": [
        {"id": "P1.1", "title": "t", "status": "in_progress",
         "files": ["src/a.py"]}]}]}, indent=2)


def _unreadable_plan_state_cases(check):
    """(gu) A plan that exists and will not read is not no plan:
    `manifest_state` carries the reason and the step denies past the free
    file - through `_manifest_io`, and through the hook's own fallback read
    when that module cannot be loaded - while a clean plan's state is the
    dict it always was."""
    tmp = Path(_harness.fixture_root("config-unreadable-plan-"))
    twice = _GU_PLAN.replace('"title": "One",',
                             '"title": "One",\n      "title": "Uno",', 1)
    marks = _GU_PLAN.replace('"tasks": [', '<<<<<<< ours\n      "tasks": [', 1)
    assert twice != _GU_PLAN and marks != _GU_PLAN
    real = M._load_scripts_module

    def states(no_mio):
        """`{variant: (state, mode, step, cause)}` over the three plans."""
        out = {}
        if no_mio:
            M._load_scripts_module = lambda *_a, **_k: None
        try:
            for name, text in (("clean", _GU_PLAN), ("twice", twice),
                               ("markers", marks)):
                root = tmp / ("%s-%s" % ("fallback" if no_mio else "door", name))
                rel = _gu_plan(root, text)
                st = M.manifest_state(str(root), rel)
                out[name] = (st, M.plan_gate_mode({}, st),
                             M.plan_gate_step({}, st),
                             M.plan_gate_cause({}, st, rel))
        finally:
            M._load_scripts_module = real
        return out

    try:
        door = states(False)
        st, mode, step, cause = door["twice"]
        check("gu1 RED-FIRST: a plan writing a key twice under a running phase "
              "is not read as no plan - the state carries the reason, the tier "
              "is deny on the step past the free file, and the cause names the "
              "file, the key's pointer and the hand step: %r"
              % ((mode, step, st.get("unreadable"), cause[:300]),),
              st["exists"] is True and mode == "deny"
              and step == "nothing-running"
              and "/phases/0/title" in (st.get("unreadable") or "")
              and "audit-plan.json" in cause and "/phases/0/title" in cause
              and "by hand" in cause)
        st, mode, step, cause = door["markers"]
        check("gu2 RED-FIRST: ...and a plan holding a conflict marker is the "
              "same - unreadable, deny, the file named: %r"
              % ((mode, st.get("unreadable")),),
              mode == "deny" and "audit-plan.json" in (st.get("unreadable") or "")
              and "cannot be read as a plan" in cause)
        st = door["twice"][0]
        pinned = [M.plan_gate_cause(pin, st, "docs/audit/audit-plan.json")
                  for pin in ({"planGate": "deny"}, {"enforce": True})]
        clean_pinned = M.plan_gate_cause({"planGate": "deny"},
                                         door["clean"][0],
                                         "docs/audit/audit-plan.json")
        check("gu2b RED-FIRST: a PINNED tier (planGate deny, enforce) over a "
              "plan that will not read still names the plan, the key's "
              "pointer and the hand step after its pin - and a clean plan's "
              "pinned cause says nothing of it: %r"
              % ([p[:260] for p in pinned] + [clean_pinned],),
              all("audit-plan.json" in p and "/phases/0/title" in p
                  and "by hand" in p for p in pinned)
              and pinned[0].startswith("planGate is set")
              and pinned[1].startswith("enforce: true is set")
              and "cannot be read" not in clean_pinned)
        fall = states(True)
        st, mode, _step, cause = fall["twice"]
        check("gu3 RED-FIRST: THE FALLBACK - with `_manifest_io` not loadable "
              "the hook's own read does not keep the last copy silently: the "
              "key written twice is named at its pointer and the tier is deny: "
              "%r" % ((mode, st.get("unreadable")),),
              mode == "deny" and "/phases/0/title" in (st.get("unreadable") or ""))
        check("gu3b ...and the fallback refuses a conflict marker too: %r"
              % ((fall["markers"][1], fall["markers"][0].get("unreadable")),),
              fall["markers"][1] == "deny"
              and fall["markers"][0].get("unreadable"))
        # THE OVER-FIRE: a clean plan read either way is the state it always
        # was - no `unreadable` key - and so is no plan at all.
        # (Without `_manifest_io` a clean plan's phases cannot be judged at
        # all, so its state stops at `exists` - as it always did.)
        want = {"exists": True, "hasPhases": True, "phaseRunning": True,
                "runningPhase": "P1", "staleClosedPhase": None,
                "signoffDuePhase": None, "signoffDueStatus": None}
        want_fall = dict(M._NO_PHASE_STATE, exists=True)
        absent = M.manifest_state(str(tmp / "none"), "docs/audit/audit-plan.json")
        check("gu4 ...a clean plan's state is the dict it always was, through "
              "the door and through the fallback, with nothing unreadable said, "
              "and an absent plan is still no plan: %r"
              % ((door["clean"][0], fall["clean"][0], absent),),
              door["clean"][0] == want and fall["clean"][0] == want_fall
              and "unreadable" not in absent and absent["exists"] is False)
        # A FILE THAT WILL NOT DECODE has its own remedy: a re-save, not the
        # by-hand merge a conflict or a missing shard takes. The fixtures differ
        # from a conflict in bytes alone, so the sentence is the only thing
        # that can tell them apart - and a conflict still gets the old one.
        enc = {}
        for name, raw in (
                ("bom", b"\xef\xbb\xbf" + _GU_PLAN.encode("utf-8")),
                ("latin", _GU_PLAN.replace("One", "Un\u00e9").encode("latin-1")),
                ("conflict", marks.encode("utf-8"))):
            for no_mio in (False, True):
                root = tmp / ("enc-%s-%s" % (name, "fallback" if no_mio else "door"))
                rel = _gu_plan(root, "")
                (root / rel).write_bytes(raw)
                if no_mio:
                    M._load_scripts_module = lambda *_a, **_k: None
                try:
                    enc[(name, no_mio)] = M._read_manifest_assembled(root / rel)
                finally:
                    M._load_scripts_module = real
        check("gu5 RED-FIRST: a plan with a UTF-8 BOM, or bytes that are not "
              "UTF-8, is refused naming the encoding and the re-save - not "
              "with a conflict's by-hand merge - through the door and the "
              "fallback: %r" % ({k: v[1][:200] for k, v in enc.items()},),
              all(enc[(n, m)][0] == {} and enc[(n, m)][1]
                  and "audit-plan.json" in enc[(n, m)][1]
                  and "without a BOM" in enc[(n, m)][1]
                  and "a conflict left in it" not in enc[(n, m)][1]
                  for n in ("bom", "latin") for m in (False, True)))
        check("gu5b ...and a conflict marker keeps the by-hand sentence and "
              "says nothing of an encoding: %r"
              % ({m: enc[("conflict", m)][1][:200] for m in (False, True)},),
              all("a conflict left in it" in enc[("conflict", m)][1]
                  and "BOM" not in enc[("conflict", m)][1]
                  for m in (False, True)))
    finally:
        M._load_scripts_module = real
        _harness.remove_tree(str(tmp))


def _resave_shard_cases(check):
    """(rs) The plan reader names the shard that needs a re-save: the index is
    told apart by its name, so a shard read after it is looked at whatever else
    sits in the list."""
    tmp = Path(_harness.fixture_root("config-resave-shard-"))
    why = ValueError("Expecting value: line 1 column 1 (char 0)")
    bom = b"\xef\xbb\xbf" + b'{"id": "P2"}'

    def sentence(name, shards, files):
        root = tmp / name
        root.mkdir(parents=True, exist_ok=True)
        index = root / "audit-plan.json"
        index.write_text(json.dumps({"meta": {"version": 2}, "phases": [
            {"id": "P%d" % n, "shard": s} for n, s in enumerate(shards)]}),
            encoding="utf-8")
        for fname, raw in files.items():
            (root / fname).write_bytes(raw)
        return M._unreadable_plan(str(index), why)

    try:
        behind = sentence("behind", ["bom.json"], {"bom.json": bom})
        check("rs1 a BOM shard behind a parseable index is named in the re-save "
              "sentence, not left to the by-hand one: %r" % (behind[:240],),
              "bom.json" in behind and "without a BOM" in behind
              and "repaired by hand" not in behind)
        ahead = sentence("ahead", ["bad.json", "bom.json"],
                         {"bad.json": b"{ not json", "bom.json": bom})
        check("rs2 an unparseable shard listed ahead of a BOM shard does not "
              "hide it: the re-save sentence names the BOM shard: %r"
              % (ahead[:240],),
              "bom.json" in ahead and "bad.json" not in ahead
              and "without a BOM" in ahead)
        loop = sentence("loop", ["audit-plan.json", "bom.json"],
                        {"bom.json": bom})
        check("rs3 an index that lists itself as a shard is read once, and the "
              "BOM shard is still named: %r" % (loop[:240],),
              "bom.json" in loop and "without a BOM" in loop)
        plain = sentence("plain", ["bad.json"], {"bad.json": b"{ not json"})
        check("rs4 SECOND DIRECTION: with no BOM anywhere the by-hand sentence "
              "names the unparseable shard and says nothing of an encoding: %r"
              % (plain[:240],),
              "bad.json" in plain and "repaired by hand" in plain
              and "BOM" not in plain)
    finally:
        _harness.remove_tree(str(tmp))


def _slot_spender_cases(check):
    """(ss) A slot a runner-started session spent is named as that session."""
    at = "2026-01-01T10:00:00Z"
    for role in M.WRITER_ROLES:
        who, when = M.slot_spender_words(
            {"agent": M.session_agent(role), "at": at})
        check("ss1 a slot spent by %s-session is a runner-started %s session, "
              "never an agent: %r" % (role, role, who),
              who == "a runner-started %s session" % role
              and "agent" not in who and when == at)
    who, _when = M.slot_spender_words(
        {"agent": M.session_agent(M.UNKNOWN_WRITER_ROLE), "at": at})
    check("ss2 a mark naming no role is still a runner-started session: %r"
          % (who,), who.startswith("a runner-started session") and "agent" not in who)
    check("ss3 SECOND DIRECTION: a dispatched agent, the main loop and an "
          "unrecorded spender keep their words: %r"
          % ([M.slot_spender_words({"agent": a})[0]
              for a in ("a6773d750dcfc821b", M.MAIN_AGENT, None)],),
          [M.slot_spender_words({"agent": a})[0]
           for a in ("a6773d750dcfc821b", M.MAIN_AGENT, None)]
          == ["agent a6773d750dcfc821b", "the main loop", M.SLOT_UNRECORDED_WHO])


def _documented_key_cases(check):
    """(dk) A key the plugin reads is one the config check knows."""
    import _config_rules
    for key, value in (("readerDocs", ["docs/*.md"]),
                       ("fixChangelogFragment", "changelog.d/{id}.fixed.md")):
        findings, warnings = _config_rules.validate_config({key: value})
        check("dk1 a config carrying %s draws no finding and no unknown-key "
              "warning, and DEFAULTS states it: %r" % (key, (findings, warnings)),
              findings == [] and warnings == [] and key in M.DEFAULTS)
    findings, warnings = _config_rules.validate_config({"readerDoc": []})
    check("dk2 SECOND DIRECTION: a misspelt key still draws exactly one "
          "unknown-key warning: %r" % (warnings,),
          findings == [] and len(warnings) == 1 and "readerDoc" in warnings[0])


def _worktree_entry_cases(check):
    """`worktree_entries` hands back the platform's own spelling of git's path."""
    import ntpath
    listing = ("worktree C:/Users/runner/repo\0HEAD %s\0branch refs/heads/main\0\0"
               "worktree C:/Users/runner/repo-P1\0HEAD %s\0branch refs/heads/p1\0\0"
               "worktree C:/Users/runner/bare.git\0bare\0\0" % ("a" * 40, "b" * 40))
    real_path = os.path
    os.path = ntpath
    try:
        win = [e["worktree"] for e in M.worktree_entries(listing)]
    finally:
        os.path = real_path
    check("wl1 a forward-slash listing parses to backslashed paths where os.path "
          "is ntpath, and the bare record stays out: %r" % (win,),
          win == ["C:\\Users\\runner\\repo", "C:\\Users\\runner\\repo-P1"])
    mixed = "worktree /repo\0branch refs/heads/main\0\0worktree C:/x/y\0\0"
    os.path = ntpath
    try:
        on_nt = [e["worktree"] for e in M.worktree_entries(mixed)]
    finally:
        os.path = real_path
    check("wl3 where os.path is ntpath a drive-less POSIX path passes through "
          "unchanged and a drive path becomes backslashed: %r" % (on_nt,),
          on_nt == ["/repo", "C:\\x\\y"])
    posix = "worktree /tmp/a/repo\0branch refs/heads/main\0\0"
    check("wl2 THE ALLOW CASE for wl1: an absolute POSIX path comes back as git "
          "printed it",
          [e["worktree"] for e in M.worktree_entries(posix)] == ["/tmp/a/repo"])


def _standing_boundary_cases(check):
    """Which trees the standing grants are read from, and what a row's own
    stamp may do: only the reading process's own tree and the main worktree
    are read, so an arming in a task tree, a detached tree, a task tree whose
    `.git` file names a decoy repository planted inside it, or a tree added
    from a task tree does not arm; a genuine arming in the main worktree arms
    a phase checkout's drive, and a phase checkout's own arming arms its own
    drive. An arming stamped in the future does not outlive a revocation."""
    root = Path(os.path.realpath(_harness.fixture_root("cfg-standing-trees-")))

    def git(cwd, *argv):
        return _harness.git(str(cwd) if cwd is not None else None, *argv)

    def plant(tree, ts, n, kind="arm"):
        row = M.standing_entry(kind, "owner said so", "s%d" % n, None)
        row.update({"ts": ts, "hash": "%064x" % (n,)})
        journal = tree / "docs" / "audit" / "journal"
        journal.mkdir(parents=True, exist_ok=True)
        with open(str(journal / ("2026-11.s%d.jsonl" % n)), "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    def mark(tree, tid):
        admin = Path(M._admin_of_tree(str(tree)))
        (admin / M.TASK_MARKER_FILE).write_text(json.dumps(
            {"createdBy": "audit", "taskId": tid, "phaseTree": str(repo)}),
            encoding="utf-8")
        return admin
    try:
        repo = root / "repo"
        git(None, "init", "-q", "-b", "main", str(repo))
        git(repo, "commit", "-q", "--allow-empty", "-m", "base")
        phase = root / "phase"
        git(repo, "worktree", "add", "-q", "-b", "phase-x", str(phase))
        task = root / "task"
        git(repo, "worktree", "add", "-q", "--detach", str(task))
        admin = mark(task, "X1.1")
        plant(task, "2026-11-02T08:00:00Z", 11)
        state = M.standing_approval_across(str(repo))
        check("sb1 an owner-prompt arming planted in a task tree's journal does "
              "not arm, and the task tree is not read: %r" % (state,),
              state["armed"] is False and state["trees"] == ["main"])
        loose = root / "loose"
        git(repo, "worktree", "add", "-q", "--detach", str(loose))
        plant(loose, "2026-11-02T08:00:00Z", 12)
        state = M.standing_approval_across(str(repo))
        check("sb2 an arming in a detached tree with no marker does not arm: %r"
              % (state,), state["armed"] is False and state["trees"] == ["main"])
        # A task tree on a branch whose `.git` file names a repository its
        # writer planted inside it, with an admin entry holding no marker.
        decoy = root / "decoy"
        git(repo, "worktree", "add", "-q", "-b", "audit/t2", str(decoy))
        mark(decoy, "X1.2")
        fake = decoy / ".decoy"
        git(None, "init", "-q", "--bare", str(fake))
        fake_admin = fake / "worktrees" / "t"
        fake_admin.mkdir(parents=True)
        (fake_admin / "gitdir").write_text(str(decoy / ".git") + "\n",
                                           encoding="utf-8")
        (fake_admin / "commondir").write_text("../..\n", encoding="utf-8")
        (fake_admin / "HEAD").write_text(
            (repo / ".git" / "worktrees" / "decoy" / "HEAD").read_text(
                encoding="utf-8"), encoding="utf-8")
        with open(str(decoy / ".git"), "r+", encoding="utf-8") as pointer:
            pointer.write("gitdir: %s\n" % (fake_admin,))
            pointer.truncate()
        plant(decoy, "2026-11-02T08:00:00Z", 14)
        across = [M.standing_approval_across(str(t)) for t in (repo, phase)]
        check("sd1 a task tree whose .git file names a decoy common directory "
              "inside it is never read as a standing source, from the main "
              "tree or a phase checkout: %r" % (across,),
              [s["armed"] for s in across] == [False, False]
              and [s["trees"] for s in across] == [["main"], ["phase-x", "main"]])
        bound = M.task_binding(str(decoy), "x.json")
        check("sd2 task_binding fails closed on that tree rather than reading "
              "it unbound: %r" % (bound,),
              bound.get("bound") is True and "admin directory" in bound.get(
                  "error", ""))
        check("sd3 THE TWIN OF sd2: the phase checkout, whose common directory "
              "lies outside it, still reads unbound: %r"
              % (M.task_binding(str(phase), "x.json"),),
              M.task_binding(str(phase), "x.json") == {"bound": False})
        nested = task / ".nested"
        git(task, "worktree", "add", "-q", "-b", "audit/p9", str(nested))
        plant(nested, "2026-11-02T08:00:00Z", 15)
        across = [M.standing_approval_across(str(t)) for t in (repo, phase)]
        check("sn1 a tree a writer adds from its task tree with git worktree "
              "add carries no marker and is still never read: %r" % (across,),
              [s["armed"] for s in across] == [False, False]
              and [s["trees"] for s in across] == [["main"], ["phase-x", "main"]])
        state = M.standing_approval_across(str(task))
        check("sb4 a reading from a task tree reads itself and the main tree, "
              "and no phase tree: %r" % (state,),
              state["trees"] == ["task", "main"])
        plant(phase, "2026-11-02T08:00:00Z", 13)
        own = M.standing_approval_across(str(phase))
        main = M.standing_approval_across(str(repo))
        check("sb3 a phase checkout's own hook arming arms its own drive, and "
              "a reading from the main tree does not read it: %r"
              % ((own, main),),
              own["armed"] is True and own["tree"] == "phase-x"
              and main["armed"] is False)
        _harness.remove_tree(str(phase / "docs"))
        plant(repo, "2026-11-02T09:00:00Z", 16)
        state = M.standing_approval_across(str(phase))
        check("sm1 THE TWIN OF sd1 and sn1: a genuine hook arming in the main "
              "worktree arms a drive in a phase checkout: %r" % (state,),
              state["armed"] is True and state["tree"] == "main"
              and state["trees"] == ["phase-x", "main"])
        loose_admin = M._admin_of_tree(str(loose))
        # Windows refuses to recreate a hidden file with mode 'w', and git
        # marks a worktree's `.git` file hidden, so it is rewritten in place.
        with open(str(task / ".git"), "r+", encoding="utf-8") as pointer:
            pointer.write("gitdir: %s\n" % (loose_admin,))
            pointer.truncate()
        got = M._admin_of_tree(str(task))
        check("sb9 a task tree whose .git file points at another tree's admin "
              "directory is still read through its own, so its marker holds: %r"
              % (got,),
              got is not None and M._same_tree(got, str(admin))
              and M.task_binding(str(task), "x.json").get("bound") is True)
        check("sb10 THE TWIN OF sb9: the tree it pointed at keeps its own admin "
              "directory, which holds no marker, and the main tree has none",
              M._same_tree(M._admin_of_tree(str(loose)), loose_admin)
              and M._admin_of_tree(str(repo)) == "")
    finally:
        _harness.remove_tree(str(root))

    def stamped(kind, ts, n):
        row = M.standing_entry(kind, "owner said so", "s%d" % n, None)
        row.update({"ts": ts, "hash": ("%02d" % n) * 32, "_file": "f%d" % n})
        return row
    now = 1798761600                       # 2027-01-01T00:00:00Z
    revoke = stamped("revoke", "2026-12-31T09:00:00Z", 21)
    future = stamped("arm", "2099-01-01T00:00:00Z", 22)
    state = M.standing_approval([revoke, future], now=now)
    check("sb5 a future-stamped arming does not override a revocation, and is "
          "named: %r" % (state,),
          state["armed"] is False and state["future"] == [("22" * 32)[:12]]
          and state["revokedAt"] == "2026-12-31T09:00:00Z")
    later = stamped("arm", "2026-12-31T23:58:00Z", 23)
    state = M.standing_approval([revoke, later], now=now)
    check("sb6 THE TWIN OF sb5: an arming after the revocation and before "
          "now arms: %r" % (state,),
          state["armed"] is True and state["future"] == [])
    older = stamped("arm", "2026-12-31T08:00:00Z", 24)
    older["_file"] = "g24"
    state = M.standing_approval([revoke, older], now=now)
    check("sb7 an arming older than a revocation another writer made stays "
          "revoked: %r" % (state,), state["armed"] is False)
    forged = stamped("arm", "2026-12-31T10:00:00Z", 25)
    forged["actor"] = dict(forged["actor"], kind="agent")
    state = M.standing_approval([revoke, forged], now=now)
    check("sb8 an owner-prompt via without kind owner does not arm: %r"
          % (state,), state["armed"] is False)
    ahead = stamped("arm", "2026-12-31T20:00:00Z", 26)
    behind = stamped("revoke", "2026-12-31T09:00:00Z", 27)
    behind.update({"_file": "f26", "prev": ahead["hash"]})
    state = M.standing_approval([behind, ahead], now=now)
    check("sb11 an arming stamped ahead of the revocation chained after it in "
          "its own file stays refused once its stamp has passed: %r" % (state,),
          state["armed"] is False and state["future"] == [("26" * 32)[:12]])
    first = stamped("revoke", "2026-12-31T09:00:00Z", 28)
    then = stamped("arm", "2026-12-31T10:00:00Z", 29)
    then.update({"_file": "f28", "prev": first["hash"]})
    state = M.standing_approval([first, then], now=now)
    check("sb12 THE TWIN OF sb11: an arming chained after a revocation it is "
          "stamped after arms: %r" % (state,),
          state["armed"] is True and state["future"] == [])
    unread = stamped("arm", "not a moment", 30)
    state = M.standing_approval([unread], now=now)
    check("sb13 an arming whose ts names no moment does not arm: %r" % (state,),
          state["armed"] is False and state["future"] == [("30" * 32)[:12]])


def _standing_sighting_cases(check):
    """A standing arming's moment is never later than the first time this
    reading tree saw it: a row first seen while stamped ahead of the clock
    stays refused once the clock passes its stamp, a row first seen after its
    stamp arms, and a first-seen record that cannot be written reads as not
    armed with the reason."""
    root = Path(os.path.realpath(_harness.fixture_root("cfg-standing-seen-")))

    def repo_with(name, ts, n):
        repo = root / name
        _harness.git(None, "init", "-q", "-b", "main", str(repo))
        _harness.git(str(repo), "commit", "-q", "--allow-empty", "-m", "base")
        row = M.standing_entry("arm", "owner said so", "s%d" % n, None)
        row.update({"ts": ts, "hash": "%064x" % (n,)})
        journal = repo / "docs" / "audit" / "journal"
        journal.mkdir(parents=True, exist_ok=True)
        (journal / ("2026-12.s%d.jsonl" % n)).write_text(
            json.dumps(row) + "\n", encoding="utf-8")
        return repo, ("%064x" % (n,))[:12]

    def record(repo):
        path = repo / ".claude" / "state" / M.STANDING_SIGHTINGS_FILE
        return json.loads(path.read_text(encoding="utf-8"))["rows"]
    now = 1798761600                       # 2027-01-01T00:00:00Z
    try:
        ahead, ref = repo_with("ahead", "2027-01-01T01:00:00Z", 41)
        first = M.standing_approval_across(str(ahead), now=now)
        check("fsn1 an arming stamped an hour ahead of the clock, with no row "
              "chained after it, is refused and named on its first reading: %r"
              % (first,), first["armed"] is False and first["future"] == [ref])
        check("fsn2 the first reading records the row's first sighting at the "
              "reading clock in the reading tree's state",
              record(ahead) == {"%064x" % (41,): now})
        later = M.standing_approval_across(str(ahead), now=now + 7200)
        check("fsn3 the same arming still does not arm once the clock has "
              "passed its stamp, and is still named: %r" % (later,),
              later["armed"] is False and later["future"] == [ref]
              and record(ahead) == {"%064x" % (41,): now})
        behind, bref = repo_with("behind", "2026-12-31T23:00:00Z", 42)
        state = M.standing_approval_across(str(behind), now=now)
        again = M.standing_approval_across(str(behind), now=now + 7200)
        check("fsn4 THE TWIN OF fsn3: an arming first seen after its stamp arms, "
              "at its stamp, and keeps arming: %r %r" % (state, again),
              state["armed"] is True and state["row"] == bref
              and state["since"] == "2026-12-31T23:00:00Z"
              and state["future"] == [] and again["armed"] is True
              and again["since"] == "2026-12-31T23:00:00Z")
        blocked, _bref = repo_with("blocked", "2026-12-31T23:00:00Z", 43)
        (blocked / ".claude").mkdir()
        (blocked / ".claude" / "state").write_text("not a directory",
                                                    encoding="utf-8")
        state = M.standing_approval_across(str(blocked), now=now)
        check("fsn5 THE TWIN OF fsn4: the same arming in a tree whose first-seen "
              "record cannot be written reads as not armed, with the reason: %r"
              % (state,),
              state["armed"] is False and len(state["unread"]) == 1
              and M.STANDING_SIGHTINGS_FILE in state["unread"][0])
        quiet, qref = repo_with("quiet", "2026-12-31T23:00:00Z", 44)
        state = M.standing_approval_across(str(quiet), now=now, record=False)
        check("fsn6 a reading asked to record nothing writes no first-seen "
              "record and still reads the arming as the recording reading "
              "does: %r" % (state,),
              not (quiet / ".claude" / "state" / M.STANDING_SIGHTINGS_FILE).exists()
              and state["armed"] is True and state["row"] == qref
              and state["since"] == "2026-12-31T23:00:00Z"
              and state["future"] == [])
        hush, href = repo_with("hush", "2027-01-01T01:00:00Z", 45)
        state = M.standing_approval_across(str(hush), now=now, record=False)
        check("fsn7 THE TWIN OF fsn6: an arming stamped ahead is refused by a "
              "reading that records nothing, and nothing is written: %r"
              % (state,),
              state["armed"] is False and state["future"] == [href]
              and not (hush / ".claude" / "state"
                       / M.STANDING_SIGHTINGS_FILE).exists())
        M.standing_approval_across(str(hush), now=now)
        state = M.standing_approval_across(str(hush), now=now + 7200,
                                           record=False)
        check("fsn8 a sighting the drive recorded is read by a reading that "
              "records nothing, so the arming stays refused once its stamp has "
              "passed, and the record is left as it was: %r" % (state,),
              state["armed"] is False and state["future"] == [href]
              and record(hush) == {"%064x" % (45,): now})
        # -- fsn9..fsn11: two readers writing the record at once ---------------
        race_dir = root / "race"
        race = str(race_dir / M.STANDING_SIGHTINGS_FILE)
        race_lock = str(race_dir / M.STANDING_SIGHTINGS_LOCK)
        ha, hb = "%064x" % (46,), "%064x" % (47,)
        real_read = M._read_sightings
        entered = {"done": False, "writer": None}

        def read_then_let_b_write(path):
            result = real_read(path)
            if not entered["done"]:
                entered["done"] = True
                entered["writer"] = threading.Thread(
                    target=M._add_sightings, args=(race, race_lock, {}, [hb], now + 5))
                entered["writer"].start()
                entered["writer"].join(0.3)
            return result
        M._read_sightings = read_then_let_b_write
        try:
            M._add_sightings(race, race_lock, {}, [ha], now)
            entered["writer"].join(10)
        finally:
            M._read_sightings = real_read
        settled = json.loads(Path(race).read_text(encoding="utf-8"))["rows"]
        check("fsn9 a second reader that starts writing while the first sits "
              "between its re-read and its write loses nothing: both sightings "
              "are in the record, each at its own moment: %r" % (settled,),
              settled == {ha: now, hb: now + 5})
        held, _href = repo_with("held", "2026-12-31T23:00:00Z", 48)
        held_path = str(held / ".claude" / "state"
                        / M.STANDING_SIGHTINGS_FILE)
        fd = M._lock_sightings(str(held / ".claude" / "state"
                                  / M.STANDING_SIGHTINGS_LOCK))
        real_wait = M.SIGHTINGS_LOCK_WAIT
        M.SIGHTINGS_LOCK_WAIT = 0.1
        try:
            state = M.standing_approval_across(str(held), now=now)
        finally:
            M.SIGHTINGS_LOCK_WAIT = real_wait
            os.close(fd)
        check("fsn10 a reader that cannot take the record's lock in time reads "
              "the arming as not armed, naming the first-seen record, and "
              "writes nothing: %r" % (state,),
              state["armed"] is False and len(state["unread"]) == 1
              and "held by another reader" in state["unread"][0]
              and not os.path.exists(held_path))
        state = M.standing_approval_across(str(held), now=now)
        check("fsn11 THE TWIN OF fsn10: once the lock is released the same "
              "arming arms and its sighting is written: %r" % (state,),
              state["armed"] is True and os.path.exists(held_path))
    finally:
        _harness.remove_tree(str(root))


def _all_cases(check):
    _cases(check)
    _worktree_entry_cases(check)
    _standing_boundary_cases(check)
    _standing_sighting_cases(check)
    _documented_key_cases(check)
    _unreadable_plan_state_cases(check)
    _resave_shard_cases(check)
    _slot_spender_cases(check)
    _declared_outputs_cases(check)
    _status_listing_cases(check)
    _shared_payload_cases(check)
    _git_path_pair_cases(check)
    _git_standing_cases(check)
    _git_place_ask_cases(check)
    _git_witness_cases(check)
    _standing_tie_cases(check)
    _standing_kind_cases(check)
    _house_lift_cases(check)
    _tree_reading_cases(check)


def _tree_reading_cases(check):
    """`read_tree_journals`: a journal file naming no standing action is not
    parsed, a file byte-identical in two trees is parsed once, a reading taken
    once answers every grant exactly as a reading per grant does, and the tree
    standing at the project is not read when its rows are handed in."""
    root = Path(os.path.realpath(_harness.fixture_root("cfg-tree-reading-")))
    journal_mod = M.journal_lib()
    real_parse = journal_mod.rows_from_text
    seen = []

    def counting(text):
        seen.append(text)
        return real_parse(text)

    def plant(tree, name, text):
        directory = tree / "docs" / "audit" / "journal"
        directory.mkdir(parents=True, exist_ok=True)
        with open(str(directory / name), "w", encoding="utf-8") as fh:
            fh.write(text)
    try:
        repo = root / "repo"
        _harness.git(None, "init", "-q", str(repo))
        _harness.git(str(repo), "commit", "-q", "--allow-empty", "-m", "base")
        side = root / "side"
        _harness.git(str(repo), "worktree", "add", "-q", "-b", "side", str(side))
        arm = M.standing_entry("arm", "owner said so", "aaa", None)
        arm.update({"ts": "2026-11-02T08:00:00Z", "hash": "%064x" % (31,)})
        armed_text = json.dumps(arm) + "\n"
        noise = json.dumps({"ts": "2026-11-02T08:00:01Z", "action": "task.start",
                            "hash": "%064x" % (32,)}) + "\n"
        for tree in (repo, side):
            plant(tree, "2026-11.aaa.jsonl", armed_text)
            plant(tree, "2026-11.bbb.jsonl", noise)
        journal_mod.rows_from_text = counting
        try:
            reading = M.read_tree_journals(str(side))
        finally:
            journal_mod.rows_from_text = real_parse
        check("trd1 two trees carrying the same arming file parse it once, and a "
              "file naming no standing action not at all: parsed %d, rows %d"
              % (len(seen), len(reading["rows"])),
              seen == [armed_text] and len(reading["rows"]) == 1
              and len(reading["trees"]) == 2)
        twice = [M.standing_approval_across(str(side), grant=g)
                 for g in ("high-risk", "diverges")]
        shared = [M.standing_approval_across(str(side), grant=g, reading=reading)
                  for g in ("high-risk", "diverges")]
        check("trd2 one reading answers both grants as a reading each does: %r"
              % (shared,), shared == twice and shared[0]["armed"] is True
              and shared[1]["armed"] is False)
        journal_mod.rows_from_text = counting
        del seen[:]
        try:
            handed = M.read_tree_journals(
                str(side), own=(list(reading["rows"]), []))
        finally:
            journal_mod.rows_from_text = real_parse
        check("trd3 THE TWIN OF trd1: rows handed in for the tree at the project "
              "are used and its files not parsed (the other tree's file is): "
              "parsed %d, rows %d" % (len(seen), len(handed["rows"])),
              len(seen) == 1 and len(handed["rows"]) == 1)
        plant(repo, "2026-11.ccc.jsonl", json.dumps(
            {"ts": "2026-11.02", "note": "\\u0073tanding"}) + "\n")
        del seen[:]
        journal_mod.rows_from_text = counting
        try:
            M.read_tree_journals(str(side))
        finally:
            journal_mod.rows_from_text = real_parse
        check("trd4 a file spelling a character as an escape is parsed, since "
              "an action name could be written through one: parsed %d" % (len(seen),),
              any("\\u0073" in t for t in seen))
    finally:
        journal_mod.rows_from_text = real_parse
        _harness.remove_tree(str(root))


def _selftest():
    return _harness.run(_all_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__config.py --selftest\n")
    raise SystemExit(2)
