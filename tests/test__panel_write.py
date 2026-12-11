#!/usr/bin/env python3
"""
The cases for `_panel_write.py`, moved out of it - an importable helper.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

TWENTY OF THESE LABELS BEGIN `"...and "`. Each is a sentence fragment that only
means anything beside the case above it ("a valid theme is written" / "...and the
panel now serves it, compiled"). They moved as PAIRS, adjacent and in order - the
whole block moved verbatim, so ordering was preserved by construction rather than
by care, and the migration proof compares the label list as an ORDERED sequence and
not only as a multiset.

THREE EXPRESSIONS COULD NOT MOVE LITERALLY.

  * `_src_of_this_file()` - the third copy of an `open(__file__)` helper (the others
    were in `panel-server.py` and `_panel_state.py`), every call site inside a
    `--selftest` and none in the product. All three copies are gone; this reads
    `_harness.module_source(M)`, which takes the module, so the "never imports
    panel-server" case parses the SUBJECT and not this file - which imports
    panel-server's own siblings and would have answered about the wrong module.
  * `os.path.join(_HERE, "panel-server.py")` - `_HERE` was `scripts/`; from `tests/`
    that path does not exist, so the read would have raised. It is
    `_loader.script_path("panel-server.py")` now - a joined `SCRIPTS_DIR` would keep
    working right up until `panel-server.py` moved into a subdirectory, and would
    then fail as a missing file rather than as the resolvable name it is. The 17
    exact alias lines it looks for keep their
    literal `"\n%s = _panel_write.%s\n"` form: that exact text is what catches a
    rename, and a fuzzier match would accept the very drift it exists to find.
  * `[n for n in _moved if n in globals()]` - INTROSPECTION about the subject
    ("is every name it took actually defined here"). This file defines none of the
    17, so the literal form fails loudly rather than silently; it is still asking
    the wrong module, and it is `hasattr(M, n)`.

`_manifest_io`, `_panel_state`, `_policy` and `_ui_theme` are imported here the way
`_panel_write.py` imports them, because these cases compare against those modules'
own objects - the shared journal memo case is an `is` comparison, so a second module
object would make it meaningless.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import os
import re as _regex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (posix_rel: the one path spelling)
import _ado_parent as _adop                        # noqa: E402  (the no-declaration marker)
import _ado_tracked as _adot                       # noqa: E402  (the shape check the applier asks)
import _loader                                     # noqa: E402  (script_path: resolve a sibling by basename)
import _journal_io                                 # noqa: E402  (ACTOR_KINDS: the closed list)
import _manifest_io as _mio                        # noqa: E402  (as _panel_write imports it)
import _panel_state                                # noqa: E402  (as _panel_write imports it)
import _policy                                     # noqa: E402  (as _panel_write imports it)
import _ui_theme as _theme                         # noqa: E402  (as _panel_write imports it)
import _panel_write as M                           # noqa: E402


def _listing(path):
    """What a directory holds, or that there is none -- and it never raises.

    EVIDENCE IS BUILT EXACTLY WHEN THE SUBJECT IS MISBEHAVING. Python evaluates
    the `%` that formats a case label BEFORE `check()` is ever called, so a
    listing of a directory the code under test was supposed to create raises
    inside the failure it was about to report: the case never fails by name, the
    body dies, and every case after it is skipped while a reader sees one crash
    where a column of verdicts should be. An expression that only works when the
    subject is correct is not evidence.

    The absent case is not noise here either - it is the loudest fact available.
    A shared lock directory that is not there is what a panel guarding some
    other file leaves behind.
    """
    try:
        return sorted(os.listdir(path))
    except OSError as exc:
        return "no such directory (%s)" % (exc.__class__.__name__,)


class _AcquireRaises(object):
    """The lock library with ONE call replaced by a raise, everything else
    delegated.

    The seam is the call rather than a hand-built module on purpose: the failure
    being driven is a call that cannot be made, and a stand-in that reimplemented
    the rest of the library would let the case pass over an object the product
    never meets. `available` and the exit codes come from the real module, so the
    only difference between this and the library is the thing under test.
    """

    def __init__(self, real, exc):
        self._real = real
        self._exc = exc

    def __getattr__(self, name):
        return getattr(self._real, name)

    def acquire(self, *_args, **_kwargs):
        raise self._exc


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- every POST endpoint refuses a body that is not an object --------------
    # A CLASS-LEVEL case, and derived from the SERVER'S OWN ROUTE TABLE rather than
    # from a list written here: a hand-list covers the endpoints somebody remembered
    # and the next one added is silently out of scope. That is not hypothetical -
    # `proposal_action` was the one endpoint of the seven that checked the type with
    # `body or {}` instead of `isinstance`, so a POST of `"x"` (valid JSON, wrong
    # type, truthy) reached `.get` and raised. `panel-server` wraps only the JSON
    # PARSE in a try/except, so the AttributeError took the request handler down
    # rather than being answered.
    import re
    import shutil as _sh0
    import tempfile as _tf0
    # Its OWN fixture, cleaned in its own `finally`. The suite builds a project
    # further down, and borrowing it would make this block depend on running after
    # it - the ordering trap a stray fixture already sprang once today.
    _pb_tmp = _tf0.mkdtemp(prefix="panel-write-body-")
    _pb_proj = os.path.join(_pb_tmp, "proj")
    os.makedirs(os.path.join(_pb_proj, ".claude"), exist_ok=True)
    _srv = os.path.join(_harness.SCRIPTS_DIR, "panel", "panel-server.py")
    with open(_srv, "r", encoding="utf-8") as _fh:
        _server_src = _fh.read()
    # THE FUNCTION NAMES ONLY, and deliberately not a path -> name map. Two things
    # were learned writing this:
    #
    #   * the optional `_panel_write.` prefix is not cosmetic. Six routes call the
    #     aliased name and ONE calls it through the module - and that was the
    #     endpoint with the defect. A pattern requiring a bare name found six and
    #     read as complete; a derived list is only as derived as its pattern, and
    #     the missing one is never the one you would have guessed.
    #   * pairing each name with the path above it needs a gap that cannot cross
    #     another route, and the lazy version silently paired `/api/state` with
    #     `write_config`. The paths add nothing to what is asserted here, so the
    #     honest fix is to stop capturing what cannot be paired correctly rather
    #     than to print a map that is wrong.
    _routes = re.findall(
        r'self\._json\(200,\s*(?:_panel_write\.)?([A-Za-z_]\w*)'
        r'\(project,\s*body\)\)', _server_src)
    check("pb0 the route table was READ, not assumed - %d POST endpoint(s) take a "
          "body. An empty list here would make every case below vacuous, which is "
          "the shape a regex that stopped matching produces" % (len(_routes),),
          len(_routes) >= 6, repr(_routes))
    _unresolved = [n for n in _routes if not callable(getattr(M, n, None))]
    check("pb1 ...and every one of them resolves in this module, so nothing the "
          "server routes is quietly skipped: %r" % (_unresolved,),
          _unresolved == [])
    _broken = []
    try:
        for _name in _routes:
            _fn = getattr(M, _name, None)
            if not callable(_fn):
                continue
            for _bad in ("a string", 42, True):
                try:
                    _got = _fn(_pb_proj, _bad)
                except Exception as _exc:
                    _broken.append((_name, _bad, type(_exc).__name__))
                    break
                if not (isinstance(_got, dict) and _got.get("ok") is False
                        and _got.get("findings")):
                    _broken.append((_name, _bad, repr(_got)[:40]))
                    break
    finally:
        _sh0.rmtree(_pb_tmp, ignore_errors=True)
    check("pb2 a TRUTHY non-object body is refused by every one of them with the "
          "same {ok:false, findings:[...]} shape the front end reads - a string, a "
          "number and a bool, because `body or {}` catches only the falsy ones and "
          "those three are exactly what it lets through: %r" % (_broken,),
          _broken == [])

    import shutil as _shutil
    import tempfile

    # The read side this write path shares state with, reached the way panel-server
    # reaches it, so a case about the shared journal memo is about the real thing.
    areas_state = _panel_state.areas_state
    journal_state = _panel_state.journal_state
    policy_state = _panel_state.policy_state

    tmp = tempfile.mkdtemp(prefix="panel-write-selftest-")
    proj = os.path.join(tmp, "proj")

    # --- th: the Appearance tab's two calls ---------------------------------
    _thp = tempfile.mkdtemp(prefix="audit-theme-write-")
    os.makedirs(os.path.join(_thp, ".claude"), exist_ok=True)
    _st = M.theme_state(_thp)
    check("th-w1 an unthemed project reports the default, and ships the "
          "vocabulary AND the default values the editor measures against",
          _st["source"] == "default" and _st["theme"] == {}
          and _st["default"] == _theme.DEFAULT_THEME
          and [g["key"] for g in _st["groups"]][:2] == ["brand", "status"]
          and "charts" in _st["locked"])
    _good = {"--accent": {"$value": "#7c3aed", "$dark": "#a78bfa"},
             "--radius": {"$value": "2px"}}
    _res = M.write_theme(_thp, {"theme": _good, "name": "midnight"})
    check("th-w2 a valid theme is written, and the change rows name the token "
          "AND the mode - the same dotted vocabulary every other save answers in",
          _res.get("ok")
          and any(r["field"].startswith("--accent") and "light" in r["field"]
                  for r in _res["applied"])
          and any(r["field"] == "--radius" for r in _res["applied"]))
    check("th-w3 ...and the panel now serves it, compiled",
          "--accent:#7c3aed" in _theme.token_css_for(_thp, M.read_config(_thp))[0]
          and M.theme_state(_thp)["source"] == "project")
    _bad = M.write_theme(_thp, {"theme": {"--accent": {"$value": "red;}body{x:y}",
                                                     "$dark": "#fff"}}})
    check("th-w4 a value that is not a value is refused BEFORE the write, and "
          "the file on disk is untouched", not _bad.get("ok")
          and _bad["findings"]
          and "--accent:#7c3aed" in _theme.token_css_for(_thp, M.read_config(_thp))[0])
    _dim = M.write_theme(_thp, {"theme": dict(
        _good, **{"--text": {"$value": "#dddddd", "$dark": "#222222"}})})
    check("th-w5 an unreadable CONTRAST is a warning and is written anyway - "
          "the reader's own panel is the reader's call",
          _dim.get("ok") and any("below" in w for w in _dim.get("warnings") or []))
    _rst = M.write_theme(_thp, {"reset": True})
    check("th-w6 reset REMOVES the file rather than writing a theme that "
          "happens to equal the default - the next reader sees 'no project "
          "theme', not 'a theme that says nothing'",
          _rst.get("ok")
          and not os.path.isfile(os.path.join(_thp, ".claude",
                                              _theme.THEME_FILENAME))
          and M.theme_state(_thp)["source"] == "default")
    _hist = M.write_theme(_thp, {"theme": _good,
                               "history": [{"t": i} for i in range(150)]})
    with open(os.path.join(_thp, ".claude", _theme.THEME_FILENAME),
              encoding="utf-8") as _fh:
        _raw = json.loads(_fh.read())
    check("th-w7 the undo trail rides the file so Undo survives a reload, and "
          "it is capped where it is WRITTEN - an unbounded trail in a file "
          "somebody commits grows without anyone deciding to keep it",
          _hist.get("ok") and len(_raw["history"]) == 100
          and _raw["history"][-1] == {"t": 149}
          and _raw["tokens"]["--accent"]["$value"] == "#7c3aed")
    # --- th: layout, Save as, switching (second increment) ------------------
    _lres = M.write_theme(_thp, {"theme": {}, "layout": {"density": "compact"}})
    check("th-w8 the density is saved with the theme and reaches the compiled "
          "sheet - one decision over eight spacing steps",
          _lres.get("ok")
          and any(r["field"] == "layout · density" and r["to"] == "compact"
                  for r in _lres["applied"])
          and "--sp-3:.8rem" in _theme.token_css_for(_thp, M.read_config(_thp))[0])
    # A CHANGE ROW MUST DESCRIBE A CHANGE. `_layout_changes` compared the raw
    # values while the row printed both through `or "comfortable"`, so saving a
    # theme with no density from a panel that sends the default explicitly emitted
    # `layout · density: comfortable -> comfortable`. Found by the differential
    # test that holds this function equal to the panel's `tLayChanges`, which
    # normalises both sides - so the dialog showed nothing and the save reported a
    # row, the exact mismatch `appliedDiff` exists to notice.
    check("th-w8b absent and 'comfortable' are the same density, so no row is "
          "emitted for the pair - a row whose from equals its to is a save "
          "reporting a change nobody made: %r"
          % (M._layout_changes({}, {"density": "comfortable", "order": {}}),),
          M._layout_changes({}, {"density": "comfortable", "order": {}}) == []
          and M._layout_changes({"density": "comfortable"}, {}) == [])
    check("th-w8c ...while a real density change is still one row, with both "
          "ends named",
          M._layout_changes({}, {"density": "spacious"})
          == [{"target": "theme", "field": "layout · density",
               "from": "comfortable", "to": "spacious"}])
    # And the row can never be a no-op by construction, over every pair the
    # densities allow. The check on the check: a fix that returned [] always would
    # pass th-w8b and fail this.
    _dens = [None, "comfortable", "compact", "spacious"]
    _pairs = [(b, a) for b in _dens for a in _dens]
    _noop = [(b, a) for b, a in _pairs
             for r in M._layout_changes({} if b is None else {"density": b},
                                        {} if a is None else {"density": a})
             if r["from"] == r["to"]]
    _rows = sum(len(M._layout_changes({} if b is None else {"density": b},
                                      {} if a is None else {"density": a}))
                for b, a in _pairs)
    check("th-w8d no density pair produces a row whose from equals its to, over "
          "all %d pairs, and %d real rows were produced (noop: %r)"
          % (len(_pairs), _rows, _noop),
          not _noop and _rows >= 6)

    check("th-w9 ...and it comes back in the state the editor reads",
          M.theme_state(_thp)["layout"].get("density") == "compact"
          and M.theme_state(_thp)["densities"] == ["comfortable", "compact",
                                                 "spacious"])
    _ores = M.write_theme(_thp, {"theme": {},
                               "layout": {"density": "compact",
                                          "order": {"over": ["ready", "phases"]}}})
    check("th-w10 a card order is a decision, and reads as one in the change "
          "rows rather than as JSON",
          _ores.get("ok")
          and any(r["field"] == "layout · order · over" and "ready" in str(r["to"])
                  for r in _ores["applied"]))
    check("th-w11 an invalid density is refused with the theme it came in with",
          not M.write_theme(_thp, {"theme": {},
                                 "layout": {"density": "roomy"}}).get("ok"))
    _sa = M.write_theme(_thp, {"theme": {"--accent": {"$value": "#111111",
                                                    "$dark": "#eeeeee"}},
                             "saveAs": "Midnight Blue"})
    check("th-w12 Save as writes a NAMED copy and points the config at it - "
          "'keep this one and wear it' is two writes, and half of it would be a "
          "half-done state",
          _sa.get("ok") and _sa.get("savedAs") == "Midnight Blue"
          and os.path.isfile(os.path.join(_thp, ".claude", "themes",
                                          "midnight-blue.json"))
          and (M.read_config(_thp).get("ui") or {}).get("theme")
          == ".claude/themes/midnight-blue.json"
          and M.theme_state(_thp)["theme"]["--accent"]["$value"] == "#111111")
    check("th-w13 the saved themes are listed beside the built-in, from disk",
          [t["name"] for t in M.theme_state(_thp)["saved"]][0] == "slate-teal"
          and any(t["name"] == "midnight-blue"
                  for t in M.theme_state(_thp)["saved"]))
    _use = M.write_theme(_thp, {"use": "slate-teal"})
    check("th-w14 switching to the built-in is a one-key config edit, and the "
          "saved file is left where it is",
          _use.get("ok")
          and not (M.read_config(_thp).get("ui") or {}).get("theme")
          and os.path.isfile(os.path.join(_thp, ".claude", "themes",
                                          "midnight-blue.json")))
    _shutil.rmtree(_thp, ignore_errors=True)

    # config write: valid then invalid
    res = M.write_config(proj, {"trivialLineThreshold": 40})
    check("write valid config ok", res["ok"] and os.path.isfile(M._config_path(proj)))
    check("config on disk matches", M.read_config(proj).get("trivialLineThreshold") == 40)
    res = M.write_config(proj, {"trivialLineThreshold": 0})
    check("write invalid config rejected (not written)",
          not res["ok"] and M.read_config(proj).get("trivialLineThreshold") == 40)

    # --- cp: Settings saves a PATCH, never the document it was drawn from -------
    # The form's copy of the config passed through JSON in a browser, which keeps
    # no float/int distinction and knows nothing written after the page loaded, so
    # a save that sends that copy back rewrites keys nobody touched. Each case
    # seeds the file as TEXT so the bytes a reader would diff are the evidence.
    _cp_tmp = tempfile.mkdtemp(prefix="panel-config-patch-")
    _real_lock = M._acquire_write_lock
    try:
        _cp = os.path.join(_cp_tmp, "proj")
        os.makedirs(os.path.join(_cp, ".claude"))
        _cp_path = M._config_path(_cp)

        def _cp_seed(text):
            with open(_cp_path, "w", encoding="utf-8") as fh:
                fh.write(text)

        def _cp_raw():
            with open(_cp_path, "r", encoding="utf-8") as fh:
                return fh.read()

        _cp_seed('{"trivialLineThreshold": 40, "bypassKeyword": "#skip",\n'
                 ' "usage": {"bands": {"highUSD": 5.0}}}\n')
        _r = M.write_config_patch(_cp, {"patch": [
            {"path": ["trivialLineThreshold"], "value": 41}]})
        _disk = json.loads(_cp_raw())
        check("cp1 a patch changing one key writes that key and leaves every other "
              "key as read from disk, the float 5.0 still spelled 5.0: %r"
              % ((_r.get("applied"), _cp_raw()),),
              _r.get("ok") is True
              and [a["field"] for a in _r.get("applied") or []]
              == ["trivialLineThreshold"]
              and _disk == {"trivialLineThreshold": 41, "bypassKeyword": "#skip",
                            "usage": {"bands": {"highUSD": 5.0}}}
              and '"highUSD": 5.0' in _cp_raw())

        # Another writer lands its change AFTER the form loaded and after this
        # request arrived, but before the lock is held: the only read that can see
        # it is the one taken under the lock.
        _cp_seed('{"trivialLineThreshold": 40, "bypassKeyword": "#skip"}\n')

        def _other_writer(*args, **kwargs):
            _cp_seed('{"trivialLineThreshold": 40, "bypassKeyword": "#theirs"}\n')
            return _real_lock(*args, **kwargs)

        M._acquire_write_lock = _other_writer
        try:
            _r = M.write_config_patch(_cp, {"patch": [
                {"path": ["trivialLineThreshold"], "value": 42}]})
        finally:
            M._acquire_write_lock = _real_lock
        check("cp2 the patch lands on the config read UNDER the write lock, so a "
              "different key another writer changed after the form loaded "
              "survives: %r" % (_cp_raw(),),
              _r.get("ok") is True
              and json.loads(_cp_raw()) == {"trivialLineThreshold": 42,
                                            "bypassKeyword": "#theirs"})

        _cp_seed('{"usage": {"pricing": {"claude-x": {"in": 1}}}}\n')
        _r = M.write_config_patch(_cp, {"patch": [
            {"path": ["usage", "pricing", "claude-3.5"], "value": {"in": 2.5}}]})
        _pr = (json.loads(_cp_raw()).get("usage") or {}).get("pricing") or {}
        check("cp3 a patch addresses keys by SEGMENT, so a pricing key holding a "
              "dot is written as one key and not as a nested pair: %r" % (_pr,),
              _r.get("ok") is True
              and sorted(_pr) == ["claude-3.5", "claude-x"]
              and _pr["claude-3.5"] == {"in": 2.5})
        # The refusal twin of cp3: a dotted STRING is the addressing this replaces,
        # and accepting it would bring the ambiguity back.
        _before = _cp_raw()
        _r = M.write_config_patch(_cp, {"patch": [
            {"path": "usage.pricing.claude-4", "value": {"in": 3}}]})
        check("cp4 ...and a path given as a dotted string is refused with nothing "
              "written: %r" % (_r,),
              _r.get("ok") is False and _r.get("findings")
              and _cp_raw() == _before)

        _cp_seed('{"trivialLineThreshold": 40, "usage": {"bands": {"highUSD": 5}}}\n')
        _r = M.write_config_patch(_cp, {"patch": [
            {"path": ["usage", "bands", "highUSD"], "remove": True}]})
        check("cp5 a removal deletes the key and the container it emptied, which is "
              "how the form writes 'use the default': %r" % (_cp_raw(),),
              _r.get("ok") is True
              and json.loads(_cp_raw()) == {"trivialLineThreshold": 40})

        # The Policy tab's Save is a patch too, and the reason is this case: the
        # reader's draft knew only `skills`, and another writer added an `agents`
        # rule after the draft was taken. The patch names `policy.skills.deny`
        # alone, so the block the server read under its lock keeps the other rule.
        _cp_seed('{"policy": {"skills": {"deny": ["old-*"]}}}\n')

        def _policy_writer(*args, **kwargs):
            _cp_seed('{"policy": {"skills": {"deny": ["old-*"]},'
                     ' "agents": {"deny": ["doc-writer"]}}}\n')
            return _real_lock(*args, **kwargs)

        M._acquire_write_lock = _policy_writer
        try:
            _r = M.write_config_patch(_cp, {"patch": [
                {"path": ["policy", "skills", "deny"], "value": ["shell-runner"]}]})
        finally:
            M._acquire_write_lock = _real_lock
        check("cp6 a policy patch keeps a key it does not name: another writer's "
              "agents rule, landed after the draft, survives the reader's skills "
              "edit: %r" % (_cp_raw(),),
              _r.get("ok") is True
              and json.loads(_cp_raw()) == {"policy": {
                  "skills": {"deny": ["shell-runner"]},
                  "agents": {"deny": ["doc-writer"]}}})
        # The refusal twin: the patch door judges the policy with the same rules
        # the old wholesale door did, so moving the Save here cannot widen what a
        # policy may say.
        _before = _cp_raw()
        _r = M.write_config_patch(_cp, {"patch": [
            {"path": ["policy", "skills", "default"], "value": "denied"}]})
        check("cp7 ...and a malformed policy value sent as a patch is refused, "
              "naming the policy key, with nothing written: %r" % (_r,),
              _r.get("ok") is False
              and any("policy.skills.default" in f for f in _r.get("findings") or [])
              and _cp_raw() == _before)

        # A cleared block reaches the server as one removal per leaf it held, and
        # the pruning leaves the key ABSENT, not `{}`. Pinned because the two are
        # not the same everywhere: the hooks' config merge lets a literal `{}`
        # replace a shipped table, while absence keeps it.
        _cp_seed('{"trivialLineThreshold": 40,'
                 ' "policy": {"skills": {"deny": ["shell-runner"]}}}\n')
        _r = M.write_config_patch(_cp, {"patch": [
            {"path": ["policy", "skills", "deny"], "remove": True}]})
        check("cp8 a policy block cleared by removals lands ABSENT on disk, not as "
              "an empty block: %r" % (_cp_raw(),),
              _r.get("ok") is True
              and json.loads(_cp_raw()) == {"trivialLineThreshold": 40})
    finally:
        M._acquire_write_lock = _real_lock
        _shutil.rmtree(_cp_tmp, ignore_errors=True)

    # manifest + composition patch
    mpath = M._manifest_path(proj, M.read_config(proj))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    manifest = {"meta": {"version": 2, "reviewSkill": None},
                "phases": [{"id": "P1", "title": "P", "status": "pending",
                            "review": {"model": "sonnet"},
                            "tasks": [{"id": "P1.1", "title": "T",
                                       "status": "pending"}]}]}
    M._atomic_write_json(mpath, manifest)

    res = M.apply_composition(proj, {"meta": {"reviewSkill": "user-skill"},
                                   "tasks": {"P1.1": {"skills": ["user-skill"], "model": "opus"}}})
    check("composition patch applied", res["ok"])
    saved = M._read_json(mpath)
    check("reviewSkill written", saved["meta"]["reviewSkill"] == "user-skill")
    check("task skills written", saved["phases"][0]["tasks"][0]["skills"] == ["user-skill"])
    check("task model written", saved["phases"][0]["tasks"][0]["model"] == "opus")
    check("non-composition data preserved",
          saved["phases"][0]["title"] == "P" and saved["meta"]["version"] == 2)

    # THE SCHEMA IS BOUND HERE, NOT FALLEN BACK TO. A save validated with no
    # schema handed in read the plugin's own copy, and when that read failed
    # it said so as a warning and wrote anyway; bound, an unreadable schema is
    # the broken-install finding and the save is refused before any write.
    import _manifest_rules as _sb_rules
    _sb_real = _sb_rules.load_validation_schema
    with open(mpath, "rb") as fh:
        _sb_before = fh.read()
    _sb_rules.load_validation_schema = lambda root=None: (False, [
        _output.finding("crossrefs.bugs.schema-unreadable",
                        "bugs: the plugin's manifest schema could not be read "
                        "- the install is broken: planted")])
    try:
        _sb = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "haiku"}}})
    finally:
        _sb_rules.load_validation_schema = _sb_real
    with open(mpath, "rb") as fh:
        _sb_after = fh.read()
    check("sb1 RED-FIRST: a settings save validates with the schema LOADED AND "
          "BOUND, so an unreadable schema refuses it as a broken install and "
          "the plan is untouched - never a fallback warning and a write: %r"
          % (_sb,),
          _sb.get("ok") is False and _sb_after == _sb_before
          and any("install is broken" in x for x in _sb.get("findings") or []))
    # The fixture the cases below read, put back whatever the save did, so a
    # red here stays one red rather than every later case's.
    with open(mpath, "wb") as fh:
        fh.write(_sb_before)

    # A BUILD COMMAND IS EXECUTED AS WRITTEN: a machine path in one is refused
    # at the save, with a remedy a command can take, never stored for the
    # writer's scrub to rewrite into a command that no longer runs.
    with open(mpath, "rb") as fh:
        _bc_before = fh.read()
    _bc_home = "/".join(("", "Users", "someone", ".venv", "bin", "python3"))
    _bc = M.apply_composition(proj, {"meta": {"buildCommands": {
        "test": _bc_home + " -m pytest"}}})
    with open(mpath, "rb") as fh:
        _bc_after = fh.read()
    _bc_said = " ".join(_bc.get("findings") or [])
    check("bc1 a settings save putting a home-directory interpreter into "
          "meta.buildCommands is REFUSED naming the field and a remedy a "
          "command can take (repo-relative or PATH-resolved, never a "
          "placeholder), the value never echoed and the plan untouched: %r"
          % (_bc,),
          _bc.get("ok") is False and "meta.buildCommands" in _bc_said
          and "PATH" in _bc_said and "<home>" not in _bc_said
          and "someone" not in _bc_said and _bc_after == _bc_before)
    _bc_ok = M.apply_composition(proj, {"meta": {"buildCommands": {
        "test": "python3 -m pytest tests"}}})
    _ws_before = M.read_config(proj)

    def _ws_set(value):
        def mutate(cfg):
            out = dict(cfg)
            out["executor"] = dict(out.get("executor") or {},
                                   worktreeSetup=value)
            return out
        return mutate
    _ws = M.write_config(proj, mutate=_ws_set("sh " + _bc_home))
    _ws_said = " ".join(_ws.get("findings") or [])
    check("bc3 the config's executor.worktreeSetup - a command each task tree "
          "runs - meets the same door: refused naming the field with a "
          "remedy a command can take, the config unchanged: %r" % (_ws,),
          _ws.get("ok") is False and "executor.worktreeSetup" in _ws_said
          and "PATH" in _ws_said and "someone" not in _ws_said
          and M.read_config(proj) == _ws_before)
    check("bc2 ALLOW twin: a PATH-resolved build command is written byte for "
          "byte - a door refusing every command would pass bc1: %r" % (_bc_ok,),
          _bc_ok.get("ok") is True
          and M._read_json(mpath)["meta"]["buildCommands"]
          == {"test": "python3 -m pytest tests"})

    # structural edits refused
    res = M.apply_composition(proj, {"phases": {"P1": {"title": "HACKED"}}})
    check("structural phase edit refused", not res["ok"] and
          M._read_json(mpath)["phases"][0]["title"] == "P")
    res = M.apply_composition(proj, {"bugs": []})
    check("unknown patch section refused", not res["ok"])
    res = M.apply_composition(proj, {"tasks": {"P9.9": {"model": "x"}}})
    check("unknown task id refused", not res["ok"])

    # a patch that would make the manifest invalid is rejected + not written
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"skills": "notalist"}}})
    check("bad skills type refused", not res["ok"])

    # --- rs: the panel is where a name that will not travel gets chosen -------
    # Prevention at the point of choice. The doctor reports this afterwards and
    # the gate can fail a build over it; refusing the write is the only one of
    # the three that keeps the defect out of the manifest entirely.
    _rs_plug = os.path.join(proj, "plugins", "local-pack", "skills", "stranded-one")
    os.makedirs(_rs_plug, exist_ok=True)
    with open(os.path.join(_rs_plug, "SKILL.md"), "w", encoding="utf-8") as _fh:
        _fh.write("---\nname: stranded-one\ndescription: An undeclared plugin.\n---\n")
    _rs_vend = os.path.join(proj, ".claude", "skills", "vendored-one")
    os.makedirs(_rs_vend, exist_ok=True)
    with open(os.path.join(_rs_vend, "SKILL.md"), "w", encoding="utf-8") as _fh:
        _fh.write("---\nname: vendored-one\ndescription: Committed here.\n---\n")
    M.write_config(proj, {"trivialLineThreshold": 40, "portability": "strict"})
    _rs_before = M._read_json(mpath)["phases"][0]["tasks"][0].get("skills")
    _rs = M.apply_composition(proj, {"tasks": {"P1.1": {"skills": ["stranded-one"]}}})
    check("rs1 under strict, a skill from a plugin the committed settings do not "
          "declare is REFUSED, the message names the skill and the repair, and "
          "the manifest on disk is untouched: %r" % (_rs.get("findings"),),
          not _rs["ok"]
          and "stranded-one" in " ".join(_rs["findings"])
          and "settings.json" in " ".join(_rs["findings"])
          and M._read_json(mpath)["phases"][0]["tasks"][0].get("skills")
          == _rs_before)
    M.write_config(proj, {"trivialLineThreshold": 40, "portability": "warn"})
    _rs_warn = M.apply_composition(proj,
                                   {"tasks": {"P1.1": {"skills": ["stranded-one"]}}})
    # THE SECOND-DIRECTION CASE: the IDENTICAL patch, one tier down. A refusal
    # that ignored the tier passes rs1 and fails here, and that is the mutation
    # this exists for - it would make the switch the user was promised inert.
    check("rs2 ...and the very same patch is ACCEPTED under 'warn', because the "
          "tier is the user's decision and a panel that overrode it would be "
          "worse than one that never offered the switch",
          _rs_warn["ok"]
          and M._read_json(mpath)["phases"][0]["tasks"][0]["skills"]
          == ["stranded-one"])
    M.write_config(proj, {"trivialLineThreshold": 40, "portability": "strict"})
    _rs_ok = M.apply_composition(proj,
                                 {"tasks": {"P1.1": {"skills": ["vendored-one"]}}})
    check("rs3 a skill vendored under .claude/skills/ is accepted under strict - "
          "strict refuses what will not travel, not everything",
          _rs_ok["ok"]
          and M._read_json(mpath)["phases"][0]["tasks"][0]["skills"]
          == ["vendored-one"])
    _rs_rev = M.apply_composition(proj, {"meta": {"reviewSkill": "stranded-one"}})
    check("rs4 the reviewer is refused on the same grounds as a task's skills - "
          "sign-off with no reviewer is the failure this started from",
          not _rs_rev["ok"]
          and "stranded-one" in " ".join(_rs_rev["findings"])
          and M._read_json(mpath)["meta"]["reviewSkill"] != "stranded-one")
    _rs_unknown = M.apply_composition(
        proj, {"tasks": {"P1.1": {"skills": ["not-anywhere-at-all"]}}})
    # A DELIBERATE BOUNDARY, stated as a case so it cannot be tightened by
    # accident: discovery is an INVENTORY, not a whitelist. Refusing a name it
    # has never seen is a different feature with different consequences, and the
    # validator already warns when a task resolves nothing.
    check("rs5 a name discovery has never seen is still accepted under strict - "
          "an unknown name has no verdict, and a refusal needs a basis",
          _rs_unknown["ok"])

    # --- the verdict is about the copy a SESSION loads -------------------------
    # The scan keeps one copy per name and reads the default home; the launcher
    # reads CLAUDE_CONFIG_DIR. So a name can resolve to a personal copy the scan
    # never graded, while the scan's verdict describes another file - or none.
    # Each fixture below is one the old reading accepted on the mismatch alone.
    _rs_cfg = os.path.join(tmp, "rs-config-home")
    _rs_far = os.path.join(_rs_cfg, "skills", "far-personal", "SKILL.md")
    os.makedirs(os.path.dirname(_rs_far), exist_ok=True)
    with open(_rs_far, "w", encoding="utf-8") as _fh:
        _fh.write("---\nname: far-personal\ndescription: Personal.\n---\n")
    _rs_default = os.path.join(tmp, "rs-default-home", ".claude", "skills",
                               "far-personal", "SKILL.md")

    def _rs_refusal(name, entries):
        """`_reject_stranded` over a fixed scan, with the launcher's home pinned
        to `_rs_cfg` - a machine holding the name in its real home must not
        change the answer."""
        saved = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = _rs_cfg
        try:
            return M._reject_stranded(proj, {"portability": "strict"},
                                      {"tasks": {"P1.1": {"skills": [name]}}},
                                      _discover=lambda _p: {"skills": entries})
        finally:
            if saved is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = saved

    def _rs_entry(name, travels, path):
        return {"name": name, "travels": travels, "path": path,
                "travelsBasis": "scan basis for %s" % (path,)}
    _rs_other_home = _rs_refusal("far-personal", [_rs_entry(
        "far-personal", False, _rs_default)])
    check("rs6 a personal copy found through CLAUDE_CONFIG_DIR while the scan "
          "graded the default home's copy is REFUSED under strict, and the "
          "basis is the loaded copy's - not accepted because "
          "the two paths differ: %r" % (_rs_other_home,),
          _rs_other_home is not None
          and "'far-personal'" in _rs_other_home
          and "a session loads the personal copy at" in _rs_other_home)
    _rs_renamed = _rs_refusal("far-personal", [_rs_entry(
        "far-personal", True, os.path.join(proj, ".claude", "skills",
                                           "other-dir", "SKILL.md"))])
    _rs_unlisted = _rs_refusal("far-personal", [])
    check("rs7 ...and so is a loaded personal copy whose scan verdict said "
          "'travels' about another file (a front-matter name under another "
          "directory), or that the scan does not list at all: %r"
          % ((_rs_renamed, _rs_unlisted),),
          _rs_renamed is not None
          and "a session loads the personal copy at" in _rs_renamed
          and _rs_unlisted is not None
          and "a session loads the personal copy at" in _rs_unlisted)
    # THE OTHER DIRECTION, and it passes on the old code by construction: a
    # mismatch whose LOADED copy travels is accepted. A grading that refused on
    # any mismatch - the overcorrection - fails here and nowhere else.
    _rs_loaded_travels = _rs_refusal("vendored-one", [_rs_entry(
        "vendored-one", False, _rs_default)])
    check("rs8 a stranding verdict about another copy, while the session loads "
          "the project's vendored copy, refuses nothing - the loaded file is "
          "the one graded, in both directions: %r" % (_rs_loaded_travels,),
          _rs_loaded_travels is None)
    # Put the fixture back where the cases after this one expect it: they read
    # the `from` half of a change row, which is the value on disk.
    M.write_config(proj, {"trivialLineThreshold": 40})
    M.apply_composition(proj, {"meta": {"reviewSkill": "user-skill"},
                               "tasks": {"P1.1": {"skills": ["user-skill"]}}})

    # v0.37 B1: null is a WRITABLE value — the chips UI's "none applies" — and
    # it must land in the FILE as null (the opt-out that stops the area
    # fallback), not be refused as a bad type or flattened to [].
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"skills": None}}})
    _t_null = M._read_json(mpath)["phases"][0]["tasks"][0]
    check("skills null written - the opt-out lands in the file as null",
          res["ok"] and "skills" in _t_null and _t_null["skills"] is None)
    check("...and its change row reads list -> null through the view's own "
          "three-state normaliser",
          any(r.get("field") == "skills" and r.get("from") == ["user-skill"]
              and r.get("to") is None for r in res.get("applied") or []))
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"skills": None}}})
    check("null on an already-opted-out task is unchanged, not a change - "
          "null and [] are two values, not one",
          res["ok"] and res.get("unchanged") is True)
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"skills": []}}})
    _t_back = M._read_json(mpath)["phases"][0]["tasks"][0]
    check("clearing the opt-out back to [] round-trips, with the row null -> []",
          res["ok"] and _t_back["skills"] == []
          and any(r.get("field") == "skills" and r.get("from") is None
                  and r.get("to") == [] for r in res.get("applied") or []))
    # Put the fixture back the way the cases below expect it.
    M.apply_composition(proj, {"tasks": {"P1.1": {"skills": ["user-skill"]}}})

    # lock respected
    open(mpath + ".lock", "w").close()
    res = M.apply_composition(proj, {"meta": {"reviewSkill": "x"}})
    check("write refused while locked", not res["ok"] and res.get("locked"))
    os.remove(mpath + ".lock")

    # --- the SHARDED layout ---------------------------------------------------
    # Everything above ran on a single-file manifest, and that is exactly why this
    # was broken in the field for so long: this repo's own manifest and the shipped
    # example are both sharded, and there the writer read the raw INDEX. Its phases
    # are stubs with no tasks in them, so every task edit was refused as "unknown
    # task" for a task the panel had just listed, phase edits went into a stub the
    # next load discards, and a meta-only save died on validator findings about
    # stubs missing fields stubs are not supposed to have.
    _sproj = tempfile.mkdtemp(prefix="panel-sharded-")
    try:
        M._atomic_write_json(M._config_path(_sproj),
                           {"manifestPath": "docs/audit/audit-plan.json"})
        _sm = M._manifest_path(_sproj, M.read_config(_sproj))
        os.makedirs(os.path.dirname(_sm), exist_ok=True)
        _full = {"meta": {"version": 3, "reviewSkill": None},
                 "phases": [
                     {"id": "P1", "title": "One", "status": "pending",
                      "review": {"model": "sonnet"},
                      "tasks": [{"id": "P1.1", "title": "T1", "status": "pending"}]},
                     {"id": "P2", "title": "Two", "status": "pending",
                      "tasks": [{"id": "P2.1", "title": "T2", "status": "pending"}]}]}
        _mio.save_sharded(_sm, _full)
        _idx = M._read_json(_sm)
        check("sharded fixture really is sharded", _mio.is_sharded(_idx))
        _p2shard = os.path.join(os.path.dirname(_sm), _idx["phases"][1]["shard"])
        _p2_before = open(_p2shard, "rb").read()

        res = M.apply_composition(_sproj, {
            "meta": {"reviewSkill": "sk"},
            "phases": {"P1": {"reviewModel": "opus"}},
            "tasks": {"P1.1": {"model": "haiku", "skills": ["a"]}}})
        check("sharded: a task the panel listed can actually be edited", res["ok"])
        check("sharded: the response names the layout it wrote",
              res.get("layout") == "sharded")
        _re = _mio.load_manifest(_sm)
        _p1 = [p for p in _re["phases"] if p["id"] == "P1"][0]
        check("sharded: task model + skills survive a reload",
              _p1["tasks"][0].get("model") == "haiku"
              and _p1["tasks"][0].get("skills") == ["a"])
        check("sharded: per-phase review model lands in the shard, not the stub "
              "that _merge_phase throws away",
              _p1.get("review", {}).get("model") == "opus")
        check("sharded: meta lands on the index", _re["meta"]["reviewSkill"] == "sk")
        # The whole point of shards is that two phase branches never touch the same
        # file. A writer that rewrites every shard would renormalize files nobody
        # edited and manufacture exactly the conflicts the layout exists to avoid.
        check("sharded: an untouched phase's shard is not rewritten at all",
              open(_p2shard, "rb").read() == _p2_before)
        check("sharded: only the touched files are reported written",
              sorted(res.get("written") or []) == sorted(
                  [_output.posix_rel(os.path.join(os.path.dirname(_sm),
                                               _idx["phases"][0]["shard"]), _sproj),
                   _output.posix_rel(_sm, _sproj)]))
        # A meta-only save used to fail with ~22 findings about phase stubs.
        res = M.apply_composition(_sproj, {"meta": {"reviewSkill": "sk2"}})
        check("sharded: a meta-only save is not blocked by findings about stubs",
              res["ok"] and not res.get("findings"))
        check("sharded: unknown task still refused", not M.apply_composition(
            _sproj, {"tasks": {"P9.9": {"model": "x"}}})["ok"])
    finally:
        _shutil.rmtree(_sproj, ignore_errors=True)

    # --- v0.28: the areas registry over HTTP ------------------------------------
    # The GET cases (registry as stored, tags a phase uses, the typo case) moved to
    # _panel_state.py; the WRITE path is what is exercised here.
    # `meta` lives on the INDEX in a sharded manifest, so a registry save must
    # touch the index and nothing else. That is the whole reason this goes through
    # apply_composition rather than writing the file itself: a second writer here
    # would be a second implementation of the targeted write-back, and the way it
    # would fail is by rewriting shards on a branch nobody is on.
    _aproj = tempfile.mkdtemp(prefix="panel-areas-")
    try:
        M._atomic_write_json(M._config_path(_aproj),
                           {"manifestPath": "docs/audit/audit-plan.json"})
        _am = M._manifest_path(_aproj, M.read_config(_aproj))
        os.makedirs(os.path.dirname(_am), exist_ok=True)
        os.makedirs(os.path.join(_aproj, "services", "api"), exist_ok=True)
        _mio.save_sharded(_am, {
            "meta": {"version": 3,
                     "areas": {"api": {"root": "services/api", "description": "d",
                                       "reviewSkill": "backend-review"},
                               "unused": {"root": "services/api"}}},
            "phases": [
                {"id": "P1", "title": "One", "status": "pending", "area": "api",
                 "tasks": [{"id": "P1.1", "title": "T1", "status": "pending"}]},
                {"id": "P2", "title": "Two", "status": "pending", "area": "apu",
                 "tasks": [{"id": "P2.1", "title": "T2", "status": "pending"}]}]})
        _aidx = M._read_json(_am)
        _ashard = os.path.join(os.path.dirname(_am), _aidx["phases"][0]["shard"])
        _ashard_before = open(_ashard, "rb").read()

        _bad = M.write_areas(_aproj, {"areas": {"api": "services/api"}})
        check("areas PUT refuses a malformed registry, naming the entry",
              not _bad["ok"] and any("must be an object" in f
                                     for f in _bad["findings"]))
        check("...and a refused areas PUT wrote nothing",
              M._read_json(_am)["meta"]["areas"].get("api") == {
                  "root": "services/api", "description": "d",
                  "reviewSkill": "backend-review"})
        # The shape is checked BEFORE the manifest is opened, and this is the case
        # that proves it rather than merely restating the validator: with a
        # manifest that cannot be parsed at all, the writer can only report the
        # parse error — so a caller who sent a bad body would be told nothing about
        # it, fix the manifest, and hit the same wall a second time.
        _saved = open(_am, "rb").read()
        with open(_am, "wb") as _fh:
            _fh.write(b"{ this is not json")
        _both = M.write_areas(_aproj, {"areas": {"api": "services/api"}})
        check("a malformed registry is named even when the manifest itself cannot "
              "be read - one round trip, both problems",
              not _both["ok"] and any("must be an object" in f
                                      for f in _both["findings"]))
        check("...while a WELL-formed registry over an unreadable manifest reports "
              "the manifest, so the two failures are never confused",
              any("cannot parse manifest" in f for f in
                  M.write_areas(_aproj, {"areas": {"api": {"root": "x"}}})["findings"]))
        with open(_am, "wb") as _fh:
            _fh.write(_saved)

        _res = M.write_areas(_aproj, {"areas": {"api": {"root": "services/api"},
                                              "web": {"root": "services/api"}}})
        check("areas PUT writes through the one composition writer", _res["ok"])
        check("areas PUT echoes the change as a row the confirm flow can print",
              [r["field"] for r in _res.get("applied") or []] == ["areas"])
        check("areas PUT touches the INDEX only - meta lives there, and rewriting "
              "a phase shard would manufacture a conflict on a branch nobody is on",
              _res.get("written") == [_output.posix_rel(_am, _aproj)]
              and open(_ashard, "rb").read() == _ashard_before)
        _after = M._read_json(_am)["meta"]["areas"]
        check("areas PUT replaces the registry wholesale, so dropping an area is "
              "an ordinary edit rather than something the API cannot express",
              set(_after) == {"api", "web"})
        check("...and the dropped area's phase tag now reads unregistered",
              {t["tag"]: t["registered"] for t in areas_state(_aproj)["tags"]}
              == {"api": True, "apu": False, "web": True})
        check("areas PUT accepts the bare registry as well as {areas: ...} - both "
              "readings of 'PUT the areas' are reasonable",
              M.write_areas(_aproj, {"api": {"root": "services/api"}})["ok"])
        _res = M.write_areas(_aproj, {"areas": {}})
        check("areas PUT can empty the registry", _res["ok"]
              and M._read_json(_am)["meta"]["areas"] == {})
        check("a save that changes nothing still writes nothing",
              M.write_areas(_aproj, {"areas": {}}).get("unchanged") is True)
        _st2 = areas_state(_aproj)
        check("with no registry the tags list is still the truth about the phases",
              [t["tag"] for t in _st2["tags"]] == ["api", "apu"]
              and not any(t["registered"] for t in _st2["tags"]))
        _res = M.write_areas(_aproj, {"areas": {"api": {"root": "services/gone"}}})
        check("a root that is not on disk is written and WARNED about, not "
              "refused - the doctor reports it; the panel does not veto it",
              _res["ok"] and not areas_state(_aproj)["tags"][0]["rootExists"])
    finally:
        _shutil.rmtree(_aproj, ignore_errors=True)

    # --- connector v2: meta.ado over HTTP ---------------------------------------
    # The `areas` pattern applied to the second API-only meta key: validated by
    # the SAME check_ado_meta the CLI validator runs (one front door — the panel
    # and the CLI cannot disagree), written through the one composition writer,
    # index-only on a sharded manifest, DOTTED presence-aware change rows so the
    # card's confirm list and the server's echo are two readings of one edit.
    _oproj = tempfile.mkdtemp(prefix="panel-ado-")
    try:
        M._atomic_write_json(M._config_path(_oproj),
                           {"manifestPath": "docs/audit/audit-plan.json"})
        _om = M._manifest_path(_oproj, M.read_config(_oproj))
        os.makedirs(os.path.dirname(_om), exist_ok=True)
        _mio.save_sharded(_om, {
            "meta": {"version": 3},
            "phases": [{"id": "P1", "title": "One", "status": "pending",
                        "tasks": [{"id": "P1.1", "title": "T1",
                                   "status": "pending"}]}]})
        _oidx = M._read_json(_om)
        _oshard = os.path.join(os.path.dirname(_om),
                               _oidx["phases"][0]["shard"])
        _oshard_before = open(_oshard, "rb").read()

        _bad = M.write_ado(_oproj, {"ado": {"organization": "o", "project": "p",
                                          "sprint": {"mode": "current"}}})
        check("ado PUT refuses through the validator's own front door "
              "(check_ado_meta), naming the defect",
              not _bad["ok"] and any("sprint: requires a non-empty 'team'" in f
                                     for f in _bad["findings"]))
        check("...and a refused ado PUT wrote nothing",
              "ado" not in M._read_json(_om)["meta"])
        _res = M.write_ado(_oproj, {"ado": {"organization": "o", "project": "p",
                                          "enabled": False}})
        check("ado PUT writes through the one composition writer, INDEX only",
              _res["ok"]
              and _res.get("written") == [_output.posix_rel(_om, _oproj)]
              and open(_oshard, "rb").read() == _oshard_before
              and M._read_json(_om)["meta"]["ado"]["enabled"] is False)
        check("ado PUT echoes DOTTED rows, one per leaf that moved",
              sorted(r["field"] for r in _res.get("applied") or [])
              == ["ado.enabled", "ado.organization", "ado.project"])
        _res2 = M.write_ado(_oproj, {"ado": {"organization": "o",
                                           "project": "p"}})
        check("dropping a key is presence-aware - enabled deleted draws its "
              "own row (deleting the key is how 'use the default' is written)",
              _res2["ok"]
              and [r["field"] for r in _res2.get("applied") or []]
              == ["ado.enabled"]
              and "enabled" not in M._read_json(_om)["meta"]["ado"])
        check("an ado save that changes nothing writes nothing",
              M.write_ado(_oproj, {"ado": {"organization": "o", "project": "p"}}
                        ).get("unchanged") is True)
        check("ado PUT accepts the bare object as well as {ado: ...}",
              M.write_ado(_oproj, {"organization": "o2", "project": "p"})["ok"]
              and M._read_json(_om)["meta"]["ado"]["organization"] == "o2")
        _res3 = M.write_ado(_oproj, {"ado": None})
        check("ado: null is a legal PUT - the connector reads off; item links "
              "are sync's records, not this config's, and stay",
              _res3["ok"] and M._read_json(_om)["meta"]["ado"] is None)
        # `meta.ado.fields` has no CONTROL on the connector card yet, and this is
        # the pair of cases that says the SERVER half is nonetheless finished:
        # the endpoint writes the key and refuses a bad one through the same
        # front door the CLI uses. Without them "the panel supports it" would
        # rest on `write_ado` replacing the object wholesale, which is a reading
        # of the code rather than a fact about the endpoint.
        _tpl = {"Task": {"Microsoft.VSTS.Common.Activity": "Development"}}
        _resf = M.write_ado(_oproj, {"ado": {"organization": "o", "project": "p",
                                             "fields": _tpl}})
        # .get, not indexing: the mutation this case is for DROPS the key, and
        # a KeyError would take the suite's unprinted output with it instead of
        # naming the one thing that broke.
        _stored = (M._read_json(_om)["meta"].get("ado") or {}).get("fields")
        check("ado PUT writes meta.ado.fields, which no control on the card "
              "edits - the endpoint is the whole server side of that key: %r"
              % (_stored,),
              _resf["ok"] and _stored == _tpl)
        _badf = M.write_ado(_oproj, {"ado": {"organization": "o", "project": "p",
                                             "fields": {"Task": {
                                                 "System.Parent": 7}}}})
        check("...and a template naming a readOnly field is refused there too, "
              "through check_ado_meta rather than a second opinion: %r"
              % (_badf.get("findings"),),
              not _badf["ok"]
              and len([f for f in _badf.get("findings") or [] if "readOnly" in f]) == 1
              and (M._read_json(_om)["meta"].get("ado") or {}).get("fields")
              == _tpl)
        # THE DOTTED ROW IS THE RIGHT ROW, and this case is what makes that a
        # decision rather than an accident. An ADO reference name carries dots,
        # so one template leaf flattens to `ado.fields.<type>.<reference name>`
        # - a path with more segments than the object has levels. It is left
        # exactly so: the row's `field` is a PATH into the file and nothing ever
        # splits it back, while shortening it to the last segment would print a
        # `Custom.Severity` and a `Microsoft.VSTS.Common.Severity` identically -
        # two manifest keys, one row, which is the collision `_ado_fields._norm`
        # exists to refuse. The hazard dots really do carry is in `setPath` /
        # `delPath`, which DO split, and the answer there is not to use them.
        _resd = M.write_ado(_oproj, {"ado": {
            "organization": "o", "project": "p",
            "fields": {"Task": {"Microsoft.VSTS.Common.Activity": "Deployment",
                                "Microsoft.VSTS.Scheduling.OriginalEstimate": 4}}}})
        check("adf1 a template key carrying dots flattens to ONE row per LEAF, "
              "keeping the reference name whole - a row per dotted segment "
              "would describe a document that does not exist: %r"
              % (sorted(r["field"] for r in _resd.get("applied") or []),),
              _resd["ok"]
              and sorted(r["field"] for r in _resd.get("applied") or [])
              == ["ado.fields.Task.Microsoft.VSTS.Common.Activity",
                  "ado.fields.Task.Microsoft.VSTS.Scheduling.OriginalEstimate"])
        check("adf2 ...and the key round-trips unshredded, with its value's "
              "TYPE intact: an estimate that came back as the string \"4\" "
              "would be refused by a board that requires a number",
              (M._read_json(_om)["meta"].get("ado") or {}).get("fields")
              == {"Task": {"Microsoft.VSTS.Common.Activity": "Deployment",
                           "Microsoft.VSTS.Scheduling.OriginalEstimate": 4}})
    finally:
        _shutil.rmtree(_oproj, ignore_errors=True)

    # --- v0.30: the capability policy ------------------------------------------
    # The rule-listing cases that are a pure function of the block, and the
    # enforcement-marker cases, moved to _panel_state.py.
    # The resolution lives in _policy and is exercised there. What is checked here
    # is that this endpoint SHOWS what the guard hook will DO — same function, same
    # active areas — and that the one writer refuses what the validator refuses.
    # The GET half stays beside the PUT half rather than following the rest of the
    # read side: every one of these rows is read back AFTER a write_policy call,
    # off the fixture that write built, and splitting them would mean two copies of
    # that fixture asserting two halves of one round trip.
    _pproj = tempfile.mkdtemp(prefix="panel-policy-")
    try:
        os.makedirs(os.path.join(_pproj, ".claude"), exist_ok=True)
        # The capabilities this fixture resolves verdicts for are CREATED here,
        # project-local, rather than whatever `discover` happens to find on the
        # machine. A check that names `code-reviewer` because this laptop has one
        # installed is a check about the laptop: green here, absent on CI, and
        # silently vacuous either way.
        os.makedirs(os.path.join(_pproj, ".claude", "agents"), exist_ok=True)
        for _name in ("code-reviewer", "random-agent", "audit-reviewer"):
            with open(os.path.join(_pproj, ".claude", "agents", _name + ".md"),
                      "w", encoding="utf-8") as _fh:
                _fh.write("---\nname: %s\ndescription: fixture\n---\n" % _name)
        M._atomic_write_json(os.path.join(_pproj, ".mcp.json"),
                           {"mcpServers": {"prod-db": {"command": "x"}}})
        M._atomic_write_json(M._config_path(_pproj),
                           {"manifestPath": "docs/audit/audit-plan.json"})
        _pm = M._manifest_path(_pproj, M.read_config(_pproj))
        os.makedirs(os.path.dirname(_pm), exist_ok=True)
        M._atomic_write_json(_pm, {
            "meta": {"version": 2, "areas": {"api": {"root": "."}}},
            "phases": [
                {"id": "P1", "title": "One", "status": "in_progress", "area": "api",
                 "tasks": [{"id": "P1.1", "title": "T1", "status": "pending"}]},
                {"id": "P2", "title": "Two", "status": "pending", "area": "web",
                 "tasks": [{"id": "P2.1", "title": "T2", "status": "pending"}]}]})

        _ps = policy_state(_pproj)
        check("policy GET reports the shipped block as inert, so a repo that never "
              "opted in is not shown a governance surface that governs nothing",
              _ps["active"] is False and _ps["stored"] is None
              and _ps["policy"]["skills"]["default"] == "allow")
        check("policy GET resolves a verdict for every kind, even inert",
              set(_ps["resolved"]) == set(_policy.KINDS))
        check("policy GET reports the ACTIVE areas, which is what scopes an area "
              "rule - and only the phases with work in progress count",
              _ps["activeAreas"] == ["api"] and "web" in _ps["areas"])

        _bad = M.write_policy(_pproj, {"skills": {"default": "denied"}})
        check("policy PUT refuses a misspelled default in the policy's own words",
              not _bad["ok"] and any("policy.skills.default" in f
                                     for f in _bad["findings"]))
        check("...and a refused policy PUT wrote nothing",
              M.read_config(_pproj).get("policy") is None)
        # The policy is checked BEFORE the config is assembled, and this is the case
        # that proves it rather than restating the validator: with an unrelated
        # finding already in the file, a writer that only validated the assembled
        # config would answer with both — and the caller, who sent a policy, would
        # be told about a threshold they did not touch.
        M._atomic_write_json(M._config_path(_pproj),
                           {"manifestPath": "docs/audit/audit-plan.json",
                            "trivialLineThreshold": 0})
        _only = M.write_policy(_pproj, {"skills": {"default": "denied"}})
        check("a bad policy is reported ALONE, even when the config it would join "
              "already has a finding of its own",
              not _only["ok"]
              and all(f.startswith("policy.") for f in _only["findings"]),
              )
        M._atomic_write_json(M._config_path(_pproj),
                           {"manifestPath": "docs/audit/audit-plan.json"})
        _req = M.write_policy(_pproj, {"agents": {"deny": ["audit:*"]}})
        check("policy PUT refuses a policy denying audit's own components - the "
              "line would not take effect, so saving it would leave a file that "
              "says something untrue",
              not _req["ok"] and any("not deniable" in f for f in _req["findings"]))
        check("...and that refusal is the VALIDATOR's, so the panel and the CLI "
              "cannot disagree about what is saveable",
              any("not deniable" in f for f in
                  M._cores()[1].validate_config({"policy": {"agents": {
                      "deny": ["audit:*"]}}})[0]))

        _res = M.write_policy(_pproj, {"skills": {"default": "deny",
                                                "allow": ["dataviz"]}})
        check("policy PUT writes through the one config writer", _res["ok"])
        check("...which echoes the change as rows the confirm flow can print",
              any(r["field"].startswith("policy.")
                  for r in _res.get("applied") or []),
              )
        check("...and reports the journal outcome like every other save",
              "journaled" in _res)
        check("the block landed in the config file itself",
              M.read_config(_pproj)["policy"]["skills"]["default"] == "deny")
        check("a save that changes nothing writes nothing",
              M.write_policy(_pproj, {"skills": {"default": "deny",
                                               "allow": ["dataviz"]}}
                           ).get("unchanged") is True)
        check("policy PUT accepts {policy: ...} as well as the bare block",
              M.write_policy(_pproj, {"policy": {"skills": {"default": "allow"}}})["ok"])
        check("policy PUT can empty the block back to inert",
              M.write_policy(_pproj, {})["ok"]
              and policy_state(_pproj)["active"] is False)

        # The preview IS the guard's answer. Asserted against _policy.resolve rather
        # than against a second expectation written here: a check whose oracle is a
        # copy of the thing under test proves only that two copies agree.
        # `deny: ["*"]` would be refused by the writer — it matches audit's own
        # names — so the deny-everything shape is written the way the validator
        # accepts it: a default of deny, which `resolve` reaches only after the
        # required check has already let audit's own through.
        M.write_policy(_pproj, {"skills": {"default": "deny", "allow": ["dataviz"]},
                              "agents": {"default": "deny",
                                         "areas": {"api": {"allow": ["code-*"]},
                                                   "web": {"allow": ["never-*"]}}}})
        _ps = policy_state(_pproj)
        _pol = _policy.policy_cfg(M.read_config(_pproj))
        _rows = _ps["resolved"]["agents"]
        # `.get`, not `[...]`: a row that is missing is exactly what a broken
        # endpoint returns, and a KeyError exits 1 without naming which check
        # noticed — indistinguishable from a suite that crashed for another reason.
        _by_pre = lambda rows: {r["name"]: r for r in rows}       # noqa: E731
        check("every resolved row is exactly what the guard hook would decide, "
              "including the basis it would print",
              bool(_rows) and all(
                  r["verdict"] == _policy.resolve(
                      _pol, "agents", r["name"], active_tags=["api"])["verdict"]
                  and r["basis"] == _policy.resolve(
                      _pol, "agents", r["name"], active_tags=["api"])["basis"]
                  for r in _rows))
        check("audit's own agent is marked required and allowed through a policy "
              "that denies everything - and it is the FIXTURE's copy, not one this "
              "machine happens to have installed",
              (_by_pre(_rows).get("audit-reviewer") or {}).get("required") is True
              and (_by_pre(_rows).get("audit-reviewer") or {}).get("verdict")
              == "allow")
        check("somebody else's agent under the same policy resolves to a violation",
              (_by_pre(_rows).get("random-agent") or {}).get("verdict")
              == "violation")
        # The preview must apply the ACTIVE areas, not merely the project-wide
        # rules: `api` has a phase in progress and `web` does not, so one area's
        # allow list is in force and the other's is not. Resolved with no active
        # areas at all, every one of these rows would read "violation".
        _by = _by_pre(_rows)
        check("an area's allow list is applied because that area has work in "
              "progress, and the row says which area answered",
              (_by.get("code-reviewer") or {}).get("verdict") == "allow"
              and (_by.get("code-reviewer") or {}).get("area") == "api",
              )
        check("...while an area with nothing running grants nothing",
              all(r["area"] != "web" for r in _rows))
        check("an MCP row is a STAND-IN for the whole server and says so, since "
              "what is discoverable is a server name and a policy matches tool "
              "names - and there IS a row, so this is not vacuously true",
              "mcp__prod-db__*" in [r["name"] for r in _ps["resolved"]["mcp"]]
              and all(r["standIn"] and r["name"].startswith("mcp__")
                      and r["name"].endswith("__*")
                      for r in _ps["resolved"]["mcp"]))

        # --- panel c7: what the switchboard needs beyond the verdicts ----------
        # The switches on that form can only write EXACT names. Everything else a
        # policy may legally contain — a glob, a rule for something nobody has
        # installed, a rule for a dormant area — is invisible to them, and the PUT
        # replaces the block WHOLESALE. A rule the form cannot show is therefore a
        # rule it would silently destroy, which is why the raw block travels too.
        _rules = _ps["rules"]["agents"]
        check("every pattern in the block is reported, in the order resolve reads "
              "them: deny before allow, project before area",
              [(r["scope"], r["list"], r["pattern"]) for r in _rules]
              == [("api", "allow", "code-*"), ("web", "allow", "never-*")])
        # Counted against `_policy.matches` over the rows this endpoint served, not
        # against a number written here: the machine running this has its own agents
        # installed, and "code-* matches exactly one" would be a claim about the
        # laptop — true here, false on CI, and vacuous either way.
        _codes = [r["name"] for r in _rows if _policy.matches(r["name"], ["code-*"])]
        check("...and each says what it matches TODAY, through the same matcher the "
              "guard matches with",
              "code-reviewer" in _codes
              and [r["n"] for r in _rules if r["pattern"] == "code-*"]
              == [len(_codes)])
        # A rule that matches nothing is the one a table of capabilities cannot
        # show at all, and the one most likely to be a typo. Dropping it here would
        # be the form quietly deleting it on the next save.
        check("a pattern matching nothing installed is still listed, and says it "
              "matches nothing rather than being left out",
              [r["n"] for r in _rules if r["pattern"] == "never-*"] == [0])

        # Every area a rule can be aimed at, and whether it decides anything today.
        _ainfo = {a["tag"]: a for a in _ps["areaInfo"]}
        check("the area columns cover every tag a rule could name, and mark which "
              "are live - an area rule is inert until that area has work in "
              "progress, and a column that does not say so is a trap",
              sorted(_ainfo) == _ps["areas"]
              and _ainfo["api"]["active"] is True
              and _ainfo["web"]["active"] is False)
        check("...and say which of them the registry actually knows, since a rule "
              "may legitimately be written for a free-text tag",
              _ainfo["api"]["registered"] is True
              and _ainfo["web"]["registered"] is False)

    finally:
        _shutil.rmtree(_pproj, ignore_errors=True)

    check("meta.areas is on the composition allow-list, so it goes through the "
          "writer that locks, validates and journals", "areas" in M._META_KEYS
          and M._reject_unknown({"meta": {"areas": {}}}) is None)
    check("...and nothing else was let in with it",
          M._reject_unknown({"meta": {"phases": {}}}) is not None)

    # --- c6: what a save would change, who is making it, and the record of it ---
    # The rows the confirm dialog lists ARE the rows the server echoes as
    # `applied`; the client compares the two. Everything below is about those two
    # lists being computable from the same pair of values. (The dialog's own half —
    # the JS that builds them — is pinned in panel-server, beside UI_HTML.)
    check("a leaf path per row, not a block per row",
          M._flat_paths({"usage": {"bands": {"highUSD": 1}}, "enforce": True})
          == {"usage.bands.highUSD": 1, "enforce": True})
    check("an empty object is a leaf, so emptying a block is still a change",
          M._flat_paths({"usage": {}}) == {"usage": {}})
    check("a list is a leaf: a changed list is one row, not one row per element",
          M._flat_paths({"secretPatterns": {"extra": ["a", "b"]}})
          == {"secretPatterns.extra": ["a", "b"]})
    # The WHOLE path, not the leaf's own name: `highUSD` alone would not say which
    # of the settings called that had moved.
    check("config diff names the dotted path and both sides",
          M._config_changes({"usage": {"bands": {"highUSD": 1}}},
                          {"usage": {"bands": {"highUSD": 2}}})
          == [{"target": "config", "field": "usage.bands.highUSD",
               "from": 1, "to": 2}])
    check("config diff: an untouched key is not a change",
          M._config_changes({"a": 1, "b": 2}, {"a": 1, "b": 3})
          == [{"target": "config", "field": "b", "from": 2, "to": 3}])
    # Deleting a key is how "use the default" is written, and a key whose value was
    # already null would vanish from a diff that only compared .get() results.
    check("config diff: removing a null key is still a change",
          [r["field"] for r in M._config_changes({"x": None}, {})] == ["x"])

    _cm = _mio.load_manifest(mpath)
    check("composition diff reads `from` off the manifest, not off the patch",
          M._composition_changes(_cm, {"tasks": {"P1.1": {"model": "haiku"}}})
          == [{"target": "P1.1", "field": "model",
               "from": "opus", "to": "haiku"}])
    check("composition diff drops a field set back to what it already held",
          M._composition_changes(_cm, {"tasks": {"P1.1": {"model": "opus"}}}) == [])
    check("composition diff covers meta and the per-phase review model",
          [(r["target"], r["field"]) for r in M._composition_changes(_cm, {
              "meta": {"reviewSkill": "other"},
              "phases": {"P1": {"reviewModel": "haiku"}}})]
          == [("meta", "reviewSkill"), ("P1", "review model")])
    check("composition diff skips an unknown id (the patch refuses it a line later)",
          M._composition_changes(_cm, {"tasks": {"P9.9": {"model": "x"}}}) == [])

    # --- a phase can be put IN an area, not only at creation ---------------------
    # `meta.areas` has had an editor since areas existed and `audit-task
    # add-phase --area` writes a tag at CREATION; nothing wrote it afterwards. A
    # registry you can curate while nothing can be assigned to it is half a
    # feature, and the missing half is what every per-area total reads.
    #
    # Asserted through the PATCH rather than the endpoint, because the shape it
    # stores is the claim: `audit-task` writes one tag as a STRING and several as a
    # list, and a panel that stored a list of one would put two spellings of one
    # fact in the same manifest.
    def _one_phase():
        return {"meta": {"areas": {"api": {"root": "services/api"}}},
                "phases": [{"id": "PA", "title": "t", "status": "pending",
                            "blockedBy": [], "testGate": [], "tasks": []}]}
    _am1 = _one_phase()
    _e1 = M.apply_composition_patch(_am1, {"phases": {"PA": {"area": "api"}}})
    check("ar1 one area is stored as a STRING, the shape `audit-task` writes - "
          "not a list of one, which would be a second spelling of one fact: %r"
          % (_am1["phases"][0].get("area"),),
          _e1 is None and _am1["phases"][0].get("area") == "api")
    _am2 = _one_phase()
    _e2 = M.apply_composition_patch(
        _am2, {"phases": {"PA": {"area": ["api", " api ", "web"]}}})
    check("ar2 ...several are a list, deduped and trimmed through the SAME "
          "`_areas.areas_of` every other surface uses - a second normalisation "
          "here is how one phase came to count twice in a per-area total: %r"
          % (_am2["phases"][0].get("area"),),
          _e2 is None and _am2["phases"][0].get("area") == ["api", "web"])
    _am3 = _one_phase()
    _am3["phases"][0]["area"] = "api"
    _e3 = M.apply_composition_patch(_am3, {"phases": {"PA": {"area": ""}}})
    check("ar3 ...and an emptied box REMOVES the key rather than writing an empty "
          "one - `[]` validates and reads as 'tagged with nothing', which is a "
          "different claim from untagged and the one the area fallback treats as "
          "considered: %r" % (_am3["phases"][0].get("area", "<gone>"),),
          _e3 is None and "area" not in _am3["phases"][0])
    check("ar4 ...and the diff names it, so the confirm dialog shows the change "
          "instead of writing it silently: %r"
          % (M._composition_changes(_one_phase(),
                                    {"phases": {"PA": {"area": "api"}}}),),
          [(r["target"], r["field"]) for r in M._composition_changes(
              _one_phase(), {"phases": {"PA": {"area": "api"}}})]
          == [("PA", "area")])
    # The `from` side has to be the value the FORM shows. _composition_view turns a
    # missing skills key into [], so reading the raw None here would make adding a
    # skill read as `null -> [a]` on the server and `[] -> [a]` in the browser, and
    # the panel would warn about a disagreement that is only a normalisation.
    _nos = {"meta": {}, "phases": [{"id": "PX", "tasks": [{"id": "PX.1"}]}]}
    check("composition diff normalises skills exactly as the view does",
          M._composition_changes(_nos, {"tasks": {"PX.1": {"skills": ["a"]}}})
          == [{"target": "PX.1", "field": "skills", "from": [], "to": ["a"]}]
          and _panel_state._composition_view(_nos)["tasks"][0]["skills"] == [])
    check("composition diff: an empty skills list set to empty is not a change",
          M._composition_changes(_nos, {"tasks": {"PX.1": {"skills": []}}}) == [])

    # The response the client compares against.
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "sonnet"}}})
    check("a composition save echoes exactly what it applied",
          res["ok"] and res["applied"] == [{"target": "P1.1", "field": "model",
                                            "from": "opus", "to": "sonnet"}])
    _mtime = os.path.getmtime(mpath)
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "sonnet"}}})
    check("a save that changes nothing writes nothing and says so",
          res["ok"] and res.get("unchanged") is True and res["applied"] == []
          and res.get("written") == [] and os.path.getmtime(mpath) == _mtime)
    # A value the panel's user typed is caller free text: a machine path in it
    # is refused BEFORE the write, so neither the manifest nor the journal
    # takes it. Neutral, and built so this file never spells one whole.
    _mp_home = "/" + "/".join(("Users", "someone", "models", "local"))
    with open(mpath, "rb") as _fh:
        _mp_before = _fh.read()
    _mp_res = M.apply_composition(proj, {"tasks": {"P1.1": {"model": _mp_home}}})
    with open(mpath, "rb") as _fh:
        _mp_after = _fh.read()
    _mp_said = " ".join(_mp_res.get("findings") or [])
    check("a panel save whose value holds a home path is refused before "
          "writing - the manifest keeps its bytes, and the finding names the "
          "field and the shape without echoing the path: %r" % (_mp_said,),
          _mp_res.get("ok") is False and _mp_after == _mp_before
          and "P1.1 model" in _mp_said and "posix-home" in _mp_said
          and "someone" not in _mp_said)
    _mp_ok = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "haiku"}}})
    check("ALLOW twin: the same field saved with a plain value still writes - "
          "the mutation this catches is a check refusing every panel save",
          _mp_ok.get("ok") is True and _mp_ok.get("applied") == [
              {"target": "P1.1", "field": "model", "from": "sonnet",
               "to": "haiku"}])
    M.apply_composition(proj, {"tasks": {"P1.1": {"model": "sonnet"}}})
    _cfg_now = M.read_config(proj)
    res = M.write_config(proj, dict(_cfg_now))
    check("the same rule for the config: nothing changed, nothing written",
          res["ok"] and res.get("unchanged") is True and res["applied"] == [])
    res = M.write_config(proj, dict(_cfg_now, trivialLineThreshold=41))
    check("a config save echoes the dotted path it changed",
          res["ok"] and res["applied"] == [
              {"target": "config", "field": "trivialLineThreshold",
               "from": 40, "to": 41}])

    # --- the journal call site ---------------------------------------------------
    # This call site shipped in v0.28, one release BEFORE audit-journal.py, and was
    # exercised against the stubs below so it would not be untested code in the
    # meantime. The module is here now, so the last case in this block is the real
    # thing end to end — but the stubs stay: they are the only way to reach the two
    # fail-soft branches, and "the journal is absent" is still what an older
    # install looks like.
    _saved_j0 = dict(M._JOURNAL)
    try:
        M._JOURNAL.update({"tried": True, "mod": None})
        check("no journal on this install -> journaled false, and it says WHY",
              M._journal(proj, M.read_config(proj), "config.write", "x", [])
              == {"journaled": False, "journaledWhy": "unavailable"})
    finally:
        M._JOURNAL.clear()
        M._JOURNAL.update(_saved_j0)
    check("...and on THIS install there is one, so the load resolves to the "
          "module rather than to None (the case above is a simulation now)",
          M._journalmod() is not None and hasattr(M._journalmod(), "append"))

    class _JStub(object):
        rows = []

        @staticmethod
        def append(project, entry):
            _JStub.rows.append((project, entry))
            return True

    class _JBroken(object):
        @staticmethod
        def append(project, entry):
            raise RuntimeError("disk on fire")

    # Two stubs. `append` returns a PATH here, which is what the real
    # module does and what the claim has to be built from; the fixture path is
    # deliberately unrelated to anything this fixture would produce, so a version
    # that re-derived the name instead of forwarding the one it was given cannot
    # pass.
    class _JClaim(object):
        calls = []

        @staticmethod
        def append(project, entry):
            return "/j/2026-08.deadbeefdeadbeef.jsonl"

        @staticmethod
        def record_plugin_write(project, config, writer, path):
            _JClaim.calls.append((project, writer, path))
            return "slot"

    class _JClaimBroken(object):
        @staticmethod
        def append(project, entry):
            return "/j/2026-08.deadbeefdeadbeef.jsonl"

        @staticmethod
        def record_plugin_write(project, config, writer, path):
            raise RuntimeError("state dir is read-only")

    # "Nothing to claim" arrives by TWO routes and each stub isolates exactly one
    # of them, because a stub that hit both would pass with either guard removed -
    # which is how the first draft of these cases came to assert neither.
    class _JOldBool(object):
        """`append` reports success WITHOUT naming a file (an older shape),
        on an install that does have the recorder."""

        calls = []

        @staticmethod
        def append(project, entry):
            return True

        @staticmethod
        def record_plugin_write(project, config, writer, path):
            _JOldBool.calls.append(path)
            return "slot"

    class _JOldNoRecorder(object):
        """...and the mirror: it names the file, but predates the claim, so
        there is no `record_plugin_write` to ask for."""

        @staticmethod
        def append(project, entry):
            return "/j/2026-08.deadbeefdeadbeef.jsonl"

    _saved_j = dict(M._JOURNAL)
    try:
        M._JOURNAL.update({"tried": True, "mod": _JStub})
        _rows = [{"target": "P1.1", "field": "model",
                  "from": "opus", "to": "sonnet"}]
        out = M._journal(proj, M.read_config(proj), "composition.write", "m.json", _rows)
        _ent = _JStub.rows[-1][1] if _JStub.rows else {}
        check("with a journal present the row is appended and reported",
              out == {"journaled": True} and len(_JStub.rows) == 1)
        check("the journal row carries the contract's fields, not this file's",
              _ent.get("action") == "composition.write"
              and _ent.get("target") == "m.json"
              and set(_ent) == {"action", "target", "summary", "actor"})
        check("the actor is the viewer, tagged with how the write arrived - and "
              "carrying NO session id. The panel's only session identity "
              "is its lock's pid, and `_journal_io.writer_id()` takes a session "
              "id as the writer id, so passing it put `panel-<pid>` into the "
              "COMMITTED file name - the one field `genesis_prev()` makes "
              "uncorrectable. `via` is what records that the panel wrote the row: "
              "%r" % (sorted(_ent.get("actor") or {}),),
              (_ent.get("actor") or {}).get("via") == "panel"
              and "sessionId" not in (_ent.get("actor") or {}))
        check("the actor NAMES its kind `panel`: the server was started from "
              "some session's Bash, so the journal's own derivation would read "
              "the environment and say `session` - and a word off the closed "
              "list would be replaced, so it is checked against it: %r"
              % ((_ent.get("actor") or {}).get("kind"),),
              (_ent.get("actor") or {}).get("kind") == "panel"
              and "panel" in _journal_io.ACTOR_KINDS)
        check("the changes travel in the summary the row does have room for",
              "P1.1 model: opus -> sonnet" in (_ent.get("summary") or "")
              and (_ent.get("summary") or "").startswith("1 change(s)"))
        # The stub is swapped into a memo the READ side owns, and this is the case
        # that says the two are one object rather than two: `journal_state` has to
        # see the same install this writer sees, or each side would be testing a
        # journal the other does not have.
        check("the stub the writer swapped in is the module the READ side resolves "
              "to - one memo, reached by identity, not a copy per module",
              M._JOURNAL is _panel_state._JOURNAL
              and _panel_state._journalmod() is _JStub)
        M._JOURNAL.update({"tried": True, "mod": _JBroken})
        # Caught HERE as well: "fail-soft" means the exception does not leave
        # _journal, so a version that let it through would take this suite down
        # with a traceback instead of failing the one case that is about it.
        try:
            _fs = M._journal(proj, M.read_config(proj), "x", "y", [])
        except Exception as exc:                                # pragma: no cover
            _fs = "it raised: %s" % exc
        check("a journal that throws never breaks the write it is recording - "
              "and the block says why, beside the code word the toast reads: "
              "%r" % (_fs,),
              _fs == {"journaled": False, "journaledWhy": "failed",
                      "journaledReason": "RuntimeError: disk on fire"})

        # The panel server is a detached process this plugin launched, so
        # the per-session sidecar guard-bash-writes reads can never name what the
        # panel appended - the operator's session did not append it. It leaves its
        # own claim, keyed by a constant because a panel is one per project.
        M._JOURNAL.update({"tried": True, "mod": _JClaim})
        _JClaim.calls = []
        _cl = M._journal(proj, M.read_config(proj), "config.write", "x", [])
        check("the panel declares its own append to guard-bash-writes, under the "
              "panel's key and with the path `append` REPORTED - a re-derived "
              "name would be a claim about a file that does not exist, which is "
              "silence dressed as evidence: %r" % (_JClaim.calls,),
              _cl == {"journaled": True}
              and _JClaim.calls == [(proj, M.PANEL_JOURNAL_WRITER,
                                     "/j/2026-08.deadbeefdeadbeef.jsonl")])

        # LOOKS VACUOUS, IS NOT: it is the second-direction mutation. A claim that
        # could not be left is not a save that failed, and a version that reported
        # the save on the recorder's outcome would turn a read-only state
        # directory into "your change was not logged" about a row that is on disk.
        M._JOURNAL.update({"tried": True, "mod": _JClaimBroken})
        try:
            _clb = M._journal(proj, M.read_config(proj), "config.write", "x", [])
        except Exception as exc:                                # pragma: no cover
            _clb = "it raised: %s" % exc
        check("a claim that cannot be left leaves the save REPORTED AS LOGGED - "
              "the row was written; only the guard's hint was lost",
              _clb == {"journaled": True})

        # An install whose journal module predates the claim reaches the same
        # answer by two DIFFERENT routes, and each gets the stub that reaches
        # only it. The first draft of this used `_JStub`, whose `append` returns
        # True AND which has no recorder: it stopped at the first guard, so
        # deleting the second changed nothing and the case said so about neither.
        M._JOURNAL.update({"tried": True, "mod": _JOldBool})
        _JOldBool.calls = []
        _cob = M._journal(proj, M.read_config(proj), "config.write", "x", [])
        check("an `append` that reports success without NAMING a file leaves no "
              "claim at all - a claim built from `True` would name a file that "
              "does not exist, and the guard would subtract it from nothing: %r"
              % (_JOldBool.calls,),
              _cob == {"journaled": True} and _JOldBool.calls == [])

        M._JOURNAL.update({"tried": True, "mod": _JOldNoRecorder})
        try:
            _cnr = M._journal(proj, M.read_config(proj), "config.write", "x", [])
        except Exception as exc:                                # pragma: no cover
            _cnr = "it raised: %s" % exc
        check("...and a module that names the file but has no recorder to call "
              "is the same answer - the panel ASKS for the function rather than "
              "assuming it, so an older install logs the row instead of raising "
              "through the save: %r" % (_cnr,),
              not hasattr(_JOldNoRecorder, "record_plugin_write")
              and _cnr == {"journaled": True})

        M._JOURNAL.update({"tried": True, "mod": _JStub})
        _JStub.rows = []
        res = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "opus"}}})
        check("a real save appends one row and reports journaled",
              res["ok"] and res.get("journaled") is True and len(_JStub.rows) == 1)

        # Both `by_tid` indexes are `_mio.tasks_by_id` now, which excludes a task
        # whose id is falsy: an index is a lookup BY IDENTITY, and an entry with
        # no identity is a validator finding rather than a key. What changes is
        # only WHICH refusal comes back -- a manifest holding such a task is
        # refused end to end either way (the validator names the missing id a few
        # lines later in `apply_composition`) -- so this pins the more precise of
        # the two, and pins that the task NEXT to it still patches, which is the
        # direction that would go wrong if the filter were too wide.
        def _nid_fixture():
            return {"meta": {}, "phases": [
                {"id": "P1", "status": "in_progress", "tasks": [
                    {"id": "", "status": "pending", "model": "sonnet"},
                    {"id": "P1.1", "status": "pending", "model": "sonnet"}]}]}

        check("an empty-id task is not addressable by a composition patch - "
              "refused by name rather than written to",
              M.apply_composition_patch(_nid_fixture(),
                                      {"tasks": {"": {"model": "opus"}}})
              == "unknown task ''")
        _nid = _nid_fixture()
        check("...while the task beside it, which HAS an id, still patches",
              M.apply_composition_patch(_nid, {"tasks": {"P1.1": {"model": "opus"}}})
              is None
              and _nid["phases"][0]["tasks"][1]["model"] == "opus"
              and _nid["phases"][0]["tasks"][0]["model"] == "sonnet")

        # `_heal_phase_status` walks (phase, task) PAIRS now, so a phase with
        # more than one running task is visited more than once. Two running
        # tasks is the fixture that separates "one row per phase" from "one row
        # per running task" -- with a single task both versions agree, and the
        # rows go to the confirm dialog and the journal, where a duplicate would
        # read as two edits nobody made. The `pending` phase behind them is the
        # second direction: it must produce NO row, or the walk is healing
        # everything it touches.
        _hp = {"phases": [
            {"id": "P1", "status": "pending", "tasks": [
                {"id": "P1.1", "status": "in_progress"},
                {"id": "P1.2", "status": "in_progress"}]},
            {"id": "P2", "status": "pending", "tasks": [
                {"id": "P2.1", "status": "pending"}]},
        ]}
        _HNOW = "2026-01-02T03:04:05Z"
        _hrows = M._heal_phase_status(_hp, _HNOW)
        check("heal: a phase with TWO running tasks heals exactly once, and a "
              "phase with none is left alone: %r" % (_hrows,),
              _hrows == [{"target": "P1", "field": "status",
                          "from": "pending", "to": "in_progress"},
                         {"target": "P1", "field": "startedAt",
                          "from": None, "to": _HNOW}]
              and _hp["phases"][0]["status"] == "in_progress"
              and _hp["phases"][1]["status"] == "pending")
        check("heal: ...and the promotion STAMPS the phase from the instant it "
              "was handed, which is the whole of what a command-line run was "
              "losing: the only site that promoted a phase was this one, so a "
              "plan driven from the terminal recorded the moment its work "
              "began nowhere at all: %r" % (_hp["phases"][0].get("startedAt"),),
              _hp["phases"][0]["startedAt"] == _HNOW
              and "startedAt" not in _hp["phases"][1])
        # SECOND DIRECTION. A phase whose status somebody hand-edited back to
        # `pending` may already carry the moment it really started, and moving
        # that stamp to the moment the heal noticed would overwrite a recorded
        # measurement with a later one.
        _hkeep = {"phases": [
            {"id": "P3", "status": "pending", "startedAt": "2025-12-01T00:00:00Z",
             "tasks": [{"id": "P3.1", "status": "in_progress"}]}]}
        _hkrows = M._heal_phase_status(_hkeep, _HNOW)
        check("heal: a phase that ALREADY carries a start keeps it - only the "
              "status is behind, and one row says so rather than two: %r"
              % (_hkrows,),
              _hkrows == [{"target": "P3", "field": "status",
                           "from": "pending", "to": "in_progress"}]
              and _hkeep["phases"][0]["startedAt"] == "2025-12-01T00:00:00Z")
        # The instant is an ARGUMENT so two writers can share one; a caller with
        # none still gets the spelling every other writer here uses, rather than
        # a stamp in a shape no reader parses.
        _hdef = {"phases": [{"id": "P4", "status": "pending", "tasks": [
            {"id": "P4.1", "status": "in_progress"}]}]}
        M._heal_phase_status(_hdef)
        check("heal: a caller that hands no instant still gets the ISO spelling "
              "every writer here uses, not an unparseable stamp: %r"
              % (_hdef["phases"][0].get("startedAt"),),
              bool(_regex.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$",
                                str(_hdef["phases"][0].get("startedAt")))))

        # --- the write heals "task in_progress, phase pending" (v0.37 A4) ----
        # The validator's warning stays as the backstop for hand edits; at the
        # plugin's own write site the class dies: a manifest a save persists
        # never leaves a phase 'pending' around a task that is already
        # running, and the journal row for that write says so.
        _hproj = tempfile.mkdtemp(prefix="panel-heal-")
        try:
            M._atomic_write_json(M._config_path(_hproj),
                               {"manifestPath": "docs/audit/audit-plan.json"})
            _hm = M._manifest_path(_hproj, M.read_config(_hproj))
            os.makedirs(os.path.dirname(_hm), exist_ok=True)
            M._atomic_write_json(_hm, {
                "meta": {"version": 2},
                "phases": [
                    {"id": "P1", "title": "One", "status": "pending",
                     "tasks": [{"id": "P1.1", "title": "T1",
                                "status": "in_progress"}]},
                    {"id": "P2", "title": "Two", "status": "in_progress",
                     "tasks": [{"id": "P2.1", "title": "T2",
                                "status": "in_progress"}]}]})
            _JStub.rows = []
            _hres = M.apply_composition(_hproj,
                                      {"tasks": {"P1.1": {"model": "opus"}}})
            _hdoc = M._read_json(_hm)
            check("heal: a save that persists an in_progress task under a "
                  "pending phase flips the phase in the SAME write",
                  _hres.get("ok") is True
                  and _hdoc["phases"][0]["status"] == "in_progress")
            check("heal: the healed row is reported apart from `applied`, so "
                  "the confirm-echo comparison keeps meaning what it says: %r"
                  % (_hres.get("healed"),),
                  [(r["target"], r["field"], r["from"])
                   for r in _hres.get("healed") or []]
                  == [("P1", "status", "pending"), ("P1", "startedAt", None)]
                  and all(r.get("field") != "status"
                          for r in _hres.get("applied") or []))
            check("heal: ...and the save STAMPED the phase on disk, not only "
                  "in the response - a start reported and not written is the "
                  "record this repair exists to stop losing: %r"
                  % (_hdoc["phases"][0].get("startedAt"),),
                  bool(_hdoc["phases"][0].get("startedAt")))
            _hsum = (_JStub.rows[-1][1].get("summary")
                     if _JStub.rows else "") or ""
            check("heal: the journal row for that write says so",
                  "P1 status: pending -> in_progress" in _hsum)
            check("heal: a phase already in_progress is untouched",
                  _hdoc["phases"][1]["status"] == "in_progress"
                  and all(r.get("target") != "P2"
                          for r in _hres.get("healed") or []))
        finally:
            _shutil.rmtree(_hproj, ignore_errors=True)

        # Sharded: a phase's status lives in its own shard, so the heal must
        # write a shard the patch never touched -- or it would claim a heal
        # the next load cannot see.
        _hs = tempfile.mkdtemp(prefix="panel-heal-sharded-")
        try:
            M._atomic_write_json(M._config_path(_hs),
                               {"manifestPath": "docs/audit/audit-plan.json"})
            _hsm = M._manifest_path(_hs, M.read_config(_hs))
            os.makedirs(os.path.dirname(_hsm), exist_ok=True)
            _mio.save_sharded(_hsm, {
                "meta": {"version": 3},
                "phases": [
                    {"id": "P1", "title": "One", "status": "pending",
                     "tasks": [{"id": "P1.1", "title": "T1",
                                "status": "pending"}]},
                    {"id": "P2", "title": "Two", "status": "pending",
                     "tasks": [{"id": "P2.1", "title": "T2",
                                "status": "in_progress"}]}]})
            _hres2 = M.apply_composition(_hs,
                                       {"tasks": {"P1.1": {"model": "opus"}}})
            _hp2 = [p for p in _mio.load_manifest(_hsm)["phases"]
                    if p["id"] == "P2"][0]
            check("heal: sharded - the healed phase's shard is written even "
                  "when the patch never touched that phase",
                  _hres2.get("ok") is True
                  and _hp2["status"] == "in_progress"
                  and any("P2" in w for w in _hres2.get("written") or []))
        finally:
            _shutil.rmtree(_hs, ignore_errors=True)
    finally:
        M._JOURNAL.clear()
        M._JOURNAL.update(_saved_j)

    # --- ...and the same path with the REAL module behind it (v0.29) ------------
    # The stubs above prove the call site. They cannot prove that a save produces a
    # row anyone can verify, which is the only claim this feature actually makes —
    # so this drives the panel's own writer, then asks audit-journal.py, not the
    # panel, whether the chain holds.
    _jmod = M._journalmod()
    _before = len(_jmod.read_all(proj, M.read_config(proj)))
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "haiku"}}})
    _after = _jmod.read_all(proj, M.read_config(proj))
    check("a real composition save appends a real row and says it was logged",
          res.get("journaled") is True and len(_after) == _before + 1)
    _row = _after[-1] if _after else {}
    check("the row names the change in the same words the dialog showed",
          "P1.1 model:" in (_row.get("summary") or "")
          and "haiku" in (_row.get("summary") or ""))
    check("...and it names the panel as the writer, with the viewer as the author",
          (_row.get("actor") or {}).get("via") == "panel"
          and (_row.get("actor") or {}).get("author")
          == M._viewer(proj, M.read_config(proj)).get("author"))
    check("the row records the manifest as it stood after the write - which is "
          "what makes a later change with no row to explain it visible",
          bool(_row.get("stateHash")))
    _jv = _jmod.verify(proj, M.read_config(proj))
    check("the chain the panel wrote verifies",
          _jv["ok"] and not _jv["findings"])

    # --- what the panel names the file it COMMITS ------------------------------
    # `tools/check-committed-pii.py` refuses a journal file whose writer id is
    # none of the shapes this plugin mints, because the name is the one field
    # with no repair path - `genesis_prev()` seeds the chain from those bytes. The
    # panel minted a fourth shape: its own lock identity, `panel-<pid>`, which
    # also changed on every launch, so one month of panel edits scattered into a
    # file per panel process.
    #
    # The patterns are COPIED from that tool's `_WRITER_SHAPES`, named here rather
    # than imported: the plugin ships without the repo's `tools/`, so a suite that
    # reached for it would stop running for a consumer. The arm below is what
    # stops the copy from rotting into something that accepts anything.
    _WRITER_SHAPES = (r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}$",
                      r"^[0-9a-f]{16}$",
                      r"^writer-\d+$")
    _jname = str(_row.get("_file") or "")
    _jstem = _jname[:-len(".jsonl")] if _jname.endswith(".jsonl") else _jname
    _jwid = _jstem.partition(".")[2]
    check("the file the panel's own save landed in is named by one of the writer "
          "id shapes this plugin's PII gate accepts - a committed name cannot be "
          "corrected afterwards, so the panel does not get to invent one: %r"
          % (_jname,),
          bool(_jwid) and any(re.match(s, _jwid) for s in _WRITER_SHAPES))
    check("...and the value the panel used to pass is REFUSED by that same "
          "table, so the case above cannot be passing against patterns that "
          "match anything: %r" % (M._panel_session(),),
          not any(re.match(s, M._panel_session()) for s in _WRITER_SHAPES))

    # --- and it declares the append to guard-bash-writes ------------------------
    # Without this the guard read the panel's row as a shell write into the audit
    # trail: the chain verified clean, so nothing was corrupted, but the
    # attribution was wrong and only a manual check could say so.
    _slot = _jmod.plugin_write_sidecar(proj, M.read_config(proj),
                                       M.PANEL_JOURNAL_WRITER)
    _claim = {}
    if _slot and os.path.isfile(_slot):
        with open(_slot, "r", encoding="utf-8") as fh:
            _claim = json.load(fh)
    _jrel = _output.posix_rel(
        os.path.join(_jmod.journal_dir(proj, M.read_config(proj)), _jname), proj)
    check("a real save leaves the claim the guard reads, naming EXACTLY the file "
          "it appended to and nothing else - a claim listing more than the panel "
          "wrote would excuse a shell write into the journal: %r" % (_claim,),
          _claim.get("pluginWrote") == [_jrel])
    _jst = journal_state(proj)
    check("GET /api/journal reports the rows newest first, with the verdict beside "
          "them - a list with no verdict invites trust, a verdict with no list is "
          "a claim about something you cannot see",
          _jst["available"] and _jst["verify"]["ok"]
          and _jst["rows"] and _jst["rows"][0].get("hash") == _row.get("hash"))
    check("...and the verdict counts the rows the reader actually sees - a "
          "hardcoded `ok` beside a list nobody checked is the failure this "
          "endpoint exists to avoid",
          _jst["verify"]["rows"] == len(_after) and _jst["verify"]["exists"])
    check("...and it says where the journal is, relative to the project",
          isinstance(_jst["dir"], str) and not os.path.isabs(_jst["dir"]))
    _saved_j2 = dict(M._JOURNAL)
    try:
        M._JOURNAL.update({"tried": True, "mod": None})
        _jst0 = journal_state(proj)
        check("an install with no journal module answers `not available` rather "
              "than 404 - there being no journal here is an answer",
              _jst0["available"] is False and _jst0["rows"] == []
              and _jst0["verify"] is None)
    finally:
        M._JOURNAL.clear()
        M._JOURNAL.update(_saved_j2)
    # A config save is journalled too, under its own action.
    _cfg_j = M.read_config(proj)
    M.write_config(proj, dict(_cfg_j, trivialLineThreshold=43))
    _acts = [r.get("action") for r in _jmod.read_all(proj, M.read_config(proj))]
    check("a config save is recorded under its own action - the rules changing is "
          "not the same event as the plan changing",
          "config.write" in _acts and "composition.write" in _acts)
    # Off means off, on both surfaces.
    M.write_config(proj, dict(M.read_config(proj), journal={"enabled": False}))
    _n_off = len(_jmod.read_all(proj, M.read_config(proj)))
    res = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "sonnet"}}})
    check("with journal.enabled false a save still succeeds, writes no row, and "
          "does NOT claim to have been logged",
          res["ok"] and res.get("journaled") is False
          and len(_jmod.read_all(proj, M.read_config(proj))) == _n_off)
    M.write_config(proj, dict(M.read_config(proj), journal={"enabled": True}))

    check("a change renders the same way for the journal as for the dialog",
          M._fmt_change({"target": "P1.2", "field": "model",
                       "from": None, "to": "opus"}) == "P1.2 model: (unset) -> opus"
          and M._fmt_change({"target": "P1.2", "field": "skills",
                           "from": [], "to": ["a"]}) == 'P1.2 skills: [] -> ["a"]')
    check("on a skills row, null is the OPT-OUT, not '(unset)' - the journal "
          "must record the one deliberate answer as an answer",
          M._fmt_change({"target": "P1.2", "field": "skills",
                       "from": [], "to": None})
          == "P1.2 skills: [] -> null (opted out)"
          and M._fmt_change({"target": "P1.2", "field": "model",
                           "from": None, "to": "opus"})
          == "P1.2 model: (unset) -> opus")
    check("...including a boolean, which the browser spells `true` and str() "
          "spells `True` - a value nobody can type into the JSON file they are "
          "being told about",
          M._fmt_change({"target": "config", "field": "enforce",
                       "from": False, "to": True})
          == "config enforce: false -> true")
    check("a number is not quoted and a string is not JSON-escaped - the line is "
          "prose about a JSON file, not JSON",
          M._fmt_change({"target": "config", "field": "trivialLineThreshold",
                       "from": 40, "to": 41})
          == "config trivialLineThreshold: 40 -> 41"
          and "\"opus\"" not in M._fmt_change({"target": "t", "field": "model",
                                             "from": "a", "to": "opus"}))

    # --- the Plan gate card's prune (POST /api/gate-events/prune) --------------
    # ONE RULE, TWO DOORS. What is proven here is that the panel adds no rule of
    # its own: the same `_gate_feed.prune` the command runs, over the project's
    # OWN config, with the endpoint's contract on top (an object body, a threshold
    # that can be read). The classification itself has its cases in
    # `test__gate_feed.py` and is deliberately not restated here.
    import shutil as _sh1
    import tempfile as _tf1
    _gf_tmp = _tf1.mkdtemp(prefix="panel-write-gatefeed-")
    _gf_out = _tf1.mkdtemp(prefix="panel-write-outside-")
    try:
        import _gate_feed as _gf
        _gf_proj = os.path.join(_gf_tmp, "proj")
        _gf_logs = os.path.join(_gf_proj, ".claude", "logs")
        os.makedirs(_gf_logs, exist_ok=True)
        _gf_in = json.dumps({"ts": "2026-08-20T10:00:00Z", "event": "deny",
                             "file": "src/app.ts"}, sort_keys=True,
                            separators=(",", ":"))
        _gf_bad = json.dumps({"ts": "2026-08-20T10:00:01Z", "event": "deny",
                              "file": os.path.join(_gf_out, "probe.py")},
                             sort_keys=True, separators=(",", ":"))
        _gf_feed = os.path.join(_gf_logs, "plan-gate-events.jsonl")
        # The feed holds JSON, so the out-of-repository path is in it in the
        # ENCODER's spelling. `_gf_out` is that spelling on POSIX and is not on
        # windows, where every separator arrives doubled - gp1's `== 1` half went
        # red there and gp2's `== 0` half went green over a needle no encoder can
        # emit, which is the worse of the two.
        _gf_out_json = _harness.in_json(_gf_out)

        def _seed_feed():
            with open(_gf_feed, "w", encoding="utf-8") as _fh1:
                _fh1.write(_gf_in + "\n" + _gf_bad + "\n")

        _seed_feed()
        _gf_dry = M.prune_gate_events(_gf_proj, {"dryRun": True})
        with open(_gf_feed, "r", encoding="utf-8") as _fh1:
            _gf_after_dry = _fh1.read()
        check("gp1 a dryRun POST returns the counts the confirm dialog needs and "
              "writes nothing - the out-of-repository row is still in the file "
              "once afterwards: %r" % (_gf_dry,),
              _gf_dry["ok"] is True and _gf_dry["removed"] == 1
              and _gf_dry["kept"] == 1 and _gf_dry["wrote"] is False
              and _gf_after_dry.count(_gf_out_json) == 1)

        _gf_real = M.prune_gate_events(_gf_proj, {})
        with open(_gf_feed, "r", encoding="utf-8") as _fh1:
            _gf_after = _fh1.read()
        check("gp2 ...and the real POST removes exactly that row, leaving the "
              "in-repository one - counted on both sides, so a prune that "
              "emptied the feed would fail here rather than look clean: %r"
              % (_gf_real,),
              _gf_real["wrote"] is True and _gf_real["removed"] == 1
              and _gf_after.count(_gf_out_json) == 0
              and _gf_after == _gf_in + "\n")

        _gf_bad_days = M.prune_gate_events(_gf_proj, {"olderThanDays": 0})
        _gf_bad_type = M.prune_gate_events(_gf_proj, {"olderThanDays": "30"})
        _gf_bool = M.prune_gate_events(_gf_proj, {"olderThanDays": True})
        check("gp3 a threshold that cannot be read is REFUSED rather than "
              "coerced or ignored - it is the one input here that decides how "
              "much history goes, and `True` is refused too because bool is an "
              "int in Python and would silently mean one day: %r"
              % ([_gf_bad_days, _gf_bad_type, _gf_bool],),
              [r["ok"] for r in (_gf_bad_days, _gf_bad_type, _gf_bool)]
              == [False, False, False]
              and all(len(r["findings"]) == 1
                      for r in (_gf_bad_days, _gf_bad_type, _gf_bool)))
        _gf_ok_days = M.prune_gate_events(_gf_proj, {"olderThanDays": 1})
        check("gp4 ...while a whole number of days at least 1 is accepted, which "
              "is what says gp3 refuses the VALUE and not the key: %r"
              % (_gf_ok_days,),
              _gf_ok_days["ok"] is True and _gf_ok_days["olderThanDays"] == 1)

        _seed_feed()
        _gf_direct = _gf.prune(_gf_proj, M.read_config(_gf_proj), dry_run=True)
        _seed_feed()
        _gf_endpoint = M.prune_gate_events(_gf_proj, {"dryRun": True})
        # `path` IS THE ONE FIELD THE PANEL IS ALLOWED TO DIFFER ON, and the
        # comparison is written as "every other key, whole" rather than as a
        # short list of keys: a rule the panel invented about `removed` or
        # `classes` would otherwise have to be added to this case to be caught,
        # which is the wrong direction for the assertion to fail in.
        _gf_keys = sorted(set(_gf_direct) | set(_gf_endpoint))
        _gf_diff = [k for k in _gf_keys
                    if _gf_direct.get(k) != _gf_endpoint.get(k)]
        check("gp5 the endpoint IS the rule: the same project through "
              "`_gate_feed.prune` directly answers identically on every field "
              "but the one the panel redacts, so the panel holds no second "
              "opinion about what a prune removes: %r"
              % ((_gf_diff, _gf_direct, _gf_endpoint),),
              _gf_diff == ["path"] and len(_gf_keys) > 1
              and sorted(_gf_endpoint) == sorted(_gf_direct))
        # THE LEAK, AND BOTH DIRECTIONS OF IT. The direct answer names the feed
        # with the operator's home in it; the endpoint's answer must name the
        # same file and contain that spelling NOWHERE - counted over every
        # string the payload carries, not just the key that used to hold it,
        # because a redactor scoped to one key is how the next field leaks.
        _gf_raw = _gf_direct["path"]

        def _strings(obj):
            if isinstance(obj, str):
                return [obj]
            if isinstance(obj, dict):
                return [x for v in obj.values() for x in _strings(v)]
            if isinstance(obj, list):
                return [x for v in obj for x in _strings(v)]
            return []

        _gf_leaks = [t for t in _strings(_gf_endpoint) if _gf_proj in t]
        _gf_direct_leaks = [t for t in _strings(_gf_direct) if _gf_proj in t]
        check("gp6 the endpoint answers with the feed as a repo-relative path "
              "and the project root appears in NO string it returns, while the "
              "direct call still carries it once - the second half is what says "
              "the fixture can tell the two versions apart: %r"
              % ((_gf_endpoint["path"], _gf_leaks, len(_gf_direct_leaks)),),
              _gf_endpoint["path"] == ".claude/logs/plan-gate-events.jsonl"
              and _gf_leaks == [] and len(_gf_direct_leaks) == 1
              and os.path.isabs(_gf_raw))
        # A FINDING CARRIES THE SAME BYTES TWICE - `could not read %s: %s`
        # interpolates the path and the OSError spells the filename again - so
        # this is asserted on the redactor directly rather than by arranging an
        # unreadable file, which needs a permission trick that means something
        # different on each of the two CI platforms.
        _gf_err = {"ok": False, "path": _gf_raw, "exists": True,
                   "findings": ["could not read %s: [Errno 13] Permission "
                                "denied: '%s'" % (_gf_raw, _gf_raw)],
                   "kept": 0, "removed": 0}
        _gf_safe = M._redacted_feed_answer(_gf_proj, _gf_err)
        _gf_rel = ".claude/logs/plan-gate-events.jsonl"
        check("gp7 ...so the findings are redacted with the path, not merely "
              "beside it: BOTH occurrences in the sentence are rewritten and "
              "none is left - counted, because rewriting one of two reads "
              "exactly like rewriting both to `in`: %r" % (_gf_safe,),
              _gf_safe["findings"][0].count(_gf_raw) == 0
              and _gf_safe["findings"][0].count(_gf_rel) == 2
              and _gf_err["findings"][0].count(_gf_raw) == 2)
        # The failure direction `repo_relative_or_token` documents: a feed
        # `logsDir` puts outside the repository becomes the TOKEN and never a
        # `../..` walk back to it, which would spell the home directory again.
        _gf_outside = M._redacted_feed_answer(
            _gf_proj, {"ok": True, "path": os.path.join(_gf_out, "feed.jsonl"),
                       "findings": []})
        check("gp8 a feed OUTSIDE the repository lands on the token rather than "
              "on a relative walk back to it, which is the direction "
              "`repo_relative_or_token` exists to fail in: %r"
              % (_gf_outside["path"],),
              _gf_outside["path"] == M._journal_io.OUTSIDE_TOKEN)
        # THE SECOND DIRECTION, and it reads vacuous on purpose: it is the only
        # case that fails if the redactor becomes unconditional and stamps the
        # token onto a refusal that never named a file at all.
        _gf_refusal = {"ok": False, "path": None, "exists": False,
                       "findings": ["plan-gate-events.jsonl in logsDir "
                                    "resolves outside that directory"]}
        check("gp9 a refusal that never named a path is returned unchanged - "
              "stamping a token onto `path: None` would claim a file the "
              "answer did not name: %r"
              % (M._redacted_feed_answer(_gf_proj, _gf_refusal),),
              M._redacted_feed_answer(_gf_proj, _gf_refusal) == _gf_refusal)
    finally:
        _sh1.rmtree(_gf_tmp, ignore_errors=True)
        _sh1.rmtree(_gf_out, ignore_errors=True)

    # --- isolation cases: the moved boundary stays real -------------------------
    _src = _harness.module_source(M)
    _imports = [l for l in _src.split("\n")
                if l.startswith("import ") or l.startswith("from ")]
    check("this module never imports panel-server - the write path sits BELOW the "
          "server and ABOVE the read side, so nothing here can form a cycle",
          not any("panel_server" in l or "panel-server" in l for l in _imports))
    _panel_src = open(_loader.script_path("panel-server.py"),
                      encoding="utf-8").read()
    _moved = ["_atomic_write_json", "write_policy", "write_areas", "_panel_session",
              "_acquire_write_lock", "_release_write_lock", "_flat_paths",
              "_config_changes", "_composition_changes", "_fmt_change", "_journal",
              "write_config", "_reject_unknown", "apply_composition_patch",
              "_touched_phase_ids", "_write_back", "apply_composition"]
    _unaliased = [n for n in _moved
                  if "\n%s = _panel_write.%s\n" % (n, n) not in _panel_src]
    check("every name this module took is aliased back in panel-server, so a route "
          "or a selftest that still spells it there resolves to THIS one: %r"
          % (_unaliased,), not _unaliased)
    check("...and every one of them is actually defined here rather than merely "
          "expected: %r" % ([n for n in _moved if not hasattr(M, n)],),
          len([n for n in _moved if hasattr(M, n)]) == len(_moved))
    # The journal memo, pinned from this side too: panel-server aliases _panel_STATE's
    # dict, this module reaches the same one, and all three are one object. Two
    # memos would be two answers to "is there a journal on this install".
    check("the journal memo is the read side's, shared by identity with "
          "panel-server rather than copied into a third dict",
          M._JOURNAL is _panel_state._JOURNAL
          and "\n_JOURNAL = _panel_state._JOURNAL\n" in _panel_src)

    # --- phase priority: one rule, two writers --------------------------------
    # The panel writes priority as COMPOSITION (the class of the per-task model
    # and skills it already writes), so the panel's boundary does not move. What
    # is legal is NOT decided here: both writers ask `_priority.tier_one_holder`,
    # which is the Policy tab's arrangement applied to a second feature.
    import shutil as _sh2
    import tempfile as _tf2
    import _priority as _prio
    _pp_tmp = _tf2.mkdtemp(prefix="panel-write-priority-")
    try:
        _pp_proj = os.path.join(_pp_tmp, "proj")
        os.makedirs(os.path.join(_pp_proj, ".claude"))
        os.makedirs(os.path.join(_pp_proj, "docs", "audit"))
        _pp_mpath = os.path.join(_pp_proj, "docs", "audit", "audit-plan.json")
        with open(os.path.join(_pp_proj, ".claude", "audit.config.json"),
                  "w", encoding="utf-8") as _fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, _fh)
        _pp_manifest = {"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "One", "status": "pending",
             "tasks": [{"id": "P1.1", "title": "a", "status": "pending"}]},
            {"id": "P2", "title": "Two", "status": "pending",
             "tasks": [{"id": "P2.1", "title": "b", "status": "pending"}]}]}
        _mio.save_sharded(_pp_mpath, _pp_manifest)
        _pp_shard = os.path.join(_pp_proj, "docs", "audit", "phases", "P2.json")
        _pp_before = open(_pp_shard, "rb").read()

        res = M.apply_composition(_pp_proj, {"phases": {"P2": {"priority": 1}}})
        check("pp1 the panel writes a phase priority, and echoes it as an "
              "ordinary composition row",
              res["ok"] and res["applied"] == [{"target": "P2",
                                                "field": "priority",
                                                "from": None, "to": 1}],
              repr(res))
        with open(_pp_mpath, encoding="utf-8") as _fh:
            _pp_idx = json.load(_fh)
        check("pp2 ...onto the INDEX STUB, which is what makes the order "
              "computable without opening a shard",
              _pp_idx["phases"][1].get("priority") == 1,
              repr(_pp_idx["phases"][1]))
        check("pp3 ...and the SHARD is byte-identical: a priority-only save "
              "must not renormalise a file nobody edited, which is how the "
              "sharded layout manufactures a merge conflict",
              open(_pp_shard, "rb").read() == _pp_before)
        check("pp4 ...and only the index is reported as written",
              [w for w in res["written"] if w.endswith("P2.json")] == [],
              repr(res["written"]))

        res = M.apply_composition(_pp_proj, {"phases": {"P1": {"priority": 1}}})
        check("pp5 a second holder of tier 1 is REFUSED by the panel too, and "
              "the refusal names the holder - a UI that promised a write the "
              "CLI refuses is the drift this shares a function to prevent",
              not res["ok"] and any("P2 already holds it" in f
                                    for f in res["findings"]), repr(res))
        with open(_pp_mpath, encoding="utf-8") as _fh:
            check("pp6 ...and nothing was written",
                  json.load(_fh)["phases"][0].get("priority") is None)

        # PARITY, on the same input. Both writers are handed a manifest where P2
        # holds tier 1 and both are asked to give it to P1; the answers must be
        # the same KIND of answer, and they are because they come from the same
        # function.
        _sp = _loader.load_script("set-priority.py", modname="set_priority_parity")
        _cli_lines = []
        _cli_code = _sp.main([_pp_mpath, "P1", "1"], out=_cli_lines.append)
        check("pp7 PARITY: the CLI refuses the same write, names the same "
              "holder, and both verdicts come from `_priority.tier_one_holder` "
              "- pinned by identity, so a second implementation on either side "
              "fails here rather than being discovered by a user",
              _cli_code == 2
              and any("P2 already holds priority 1" in ln for ln in _cli_lines)
              and M._priority.tier_one_holder is _prio.tier_one_holder
              and _sp._priority.tier_one_holder is _prio.tier_one_holder,
              repr(_cli_lines))
        check("pp8 SECOND-DIRECTION CASE: with tier 1 free BOTH writers accept "
              "it. This is what goes red if either side starts refusing every "
              "pin - the refusal above would then be reading nothing",
              M.apply_composition(_pp_proj,
                                  {"phases": {"P1": {"priority": 2}}})["ok"]
              and _sp.main([_pp_mpath, "P1", "--clear"],
                           out=lambda *_a: None) == 0)

        for bad in ("1", 0, -2, True, 1.5):
            res = M.apply_composition(_pp_proj, {"phases": {"P1": {"priority": bad}}})
            check("pp9 %r is refused with a reason, never written as a tier"
                  % (bad,),
                  not res["ok"] and any("positive integer" in f
                                        for f in res["findings"]), repr(res))
        M.apply_composition(_pp_proj, {"phases": {"P1": {"priority": 3}}})
        res = M.apply_composition(_pp_proj, {"phases": {"P1": {"priority": None}}})
        check("pp10 null is the CLEAR - the same spelling the task skills "
              "opt-out uses, and what a select can send for 'no pin'",
              res["ok"], repr(res))
        with open(_pp_mpath, encoding="utf-8") as _fh:
            check("pp11 ...and the KEY is removed rather than set to null, "
                  "because an absent priority is how a phase says unprioritised",
                  "priority" not in json.load(_fh)["phases"][0])
        check("pp12 `priority` is in the phase write allow-list, so this whole "
              "block is exercising a field a patch may legally name",
              "priority" in M._PHASE_KEYS, repr(M._PHASE_KEYS))

        # --- the asymmetry, asserted in ONE place --------------------------
        # `priority: null` PRUNES the key and `adoParent: null` STORES it, and
        # the two sit in one case on purpose: they are the same spelling in the
        # same patch section meaning opposite things, and a reader who met them
        # a hundred lines apart would reasonably assume the second was a bug.
        # The reason is that null is a VALUE for adoParent - "hangs under
        # nothing, even when the fallback is set" - so pruning it would silently
        # restore the fallback, which is the exact override the field exists to
        # undo. Priority has no such meaning: an absent priority IS
        # unprioritised, so there is nothing for a stored null to say.
        _ap_res = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoParent": None, "priority": 4}}})
        _ap_res2 = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"priority": None}}})
        with open(_pp_mpath, encoding="utf-8") as _fh:
            _ap_idx = json.load(_fh)
        _ap_shard = os.path.join(_pp_proj, "docs", "audit", "phases", "P1.json")
        with open(_ap_shard, encoding="utf-8") as _fh:
            _ap_body = json.load(_fh)
        check("pp13 THE ASYMMETRY: `adoParent: null` is STORED (null is the "
              "answer 'hangs under nothing') while `priority: null` still "
              "PRUNES (an absent priority is how a phase says unprioritised) - "
              "one case, because the difference is deliberate: %r"
              % (_ap_body.get("adoParent", "<<missing>>"),),
              _ap_res["ok"] and _ap_res2["ok"]
              and "adoParent" in _ap_body and _ap_body["adoParent"] is None
              and "priority" not in _ap_idx["phases"][0])
        _ap_res3 = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoParent": {"id": 41,
                                                       "type": "Feature",
                                                       "source": "declared"}}}})
        check("pp14 ...and the row for that store is not a no-op: an ABSENT "
              "declaration reads as the use-fallback marker on the `from` side, "
              "so 'use the fallback -> nowhere' is a change the dialog shows "
              "rather than a null that looks like it was already there: %r"
              % (_ap_res["applied"],),
              {"target": "P1", "field": "adoParent",
               "from": _adop.use_fallback(), "to": None} in _ap_res["applied"])
        with open(_ap_shard, encoding="utf-8") as _fh:
            _ap_body3 = json.load(_fh)
        check("pp15 a declaration is stored whole - the BASIS travels with the "
              "id, because a stored bare number is the plugin's guess about a "
              "board it never looked at: %r" % (_ap_body3.get("adoParent"),),
              _ap_res3["ok"]
              and _ap_body3["adoParent"] == {"id": 41, "type": "Feature",
                                             "source": "declared"})
        _ap_clear = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoParent": _adop.use_fallback()}}})
        with open(_ap_shard, encoding="utf-8") as _fh:
            _ap_body4 = json.load(_fh)
        check("pp16 the use-fallback marker DELETES the key, which is the one "
              "of the three states JSON cannot spell in a patch any other way",
              _ap_clear["ok"] and "adoParent" not in _ap_body4,
              repr(_ap_body4.get("adoParent", "<<absent>>")))
        for _apbad, _apwhy in (({"id": "41"}, "a string id"),
                               ({"id": 0}, "a zero id"),
                               ({"type": "Feature"}, "no id at all"),
                               (7, "a bare number")):
            _apr = M.apply_composition(
                _pp_proj, {"phases": {"P1": {"adoParent": _apbad}}})
            check("pp17 %s is refused with the SHAPE CHECK'S own words rather "
                  "than written and left for the validator to find later: %r"
                  % (_apwhy, _apr.get("findings")),
                  not _apr["ok"]
                  # `refused: ` is the prefix `apply_composition` puts on an
                  # APPLIER's refusal, and the manifest validator's own findings
                  # do not carry it. Without this clause the case passed with
                  # the shape check deleted, because the validator refuses these
                  # too - a case that could not tell "named at the door" from
                  # "found in the wall of findings afterwards", which is the
                  # whole difference the applier exists to make.
                  and _apr["findings"][0].startswith("refused: ")
                  and any("adoParent" in f for f in _apr["findings"]))
        with open(_ap_shard, encoding="utf-8") as _fh:
            check("pp18 ...and none of those four refusals wrote anything: the "
                  "phase still holds the declaration pp16 cleared",
                  "adoParent" not in json.load(_fh))
        check("pp19 `adoParent` is in the phase write allow-list, so this whole "
              "block is exercising a field a patch may legally name",
              "adoParent" in M._PHASE_KEYS, repr(M._PHASE_KEYS))

        # --- u-board: `adoTracked`, whose null is the OPPOSITE of pp13's ---
        # THE THIRD SPELLING OF NULL IN ONE PATCH SECTION, and this one is back
        # on priority's side rather than adoParent's. The reason is the schema
        # and not a convention: `adoTracked` is typed boolean, so null is not a
        # value it can hold and the key's absence is the only thing it can mean.
        _at_shard = os.path.join(_pp_proj, "docs", "audit", "phases", "P1.json")
        _at_off = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoTracked": False}}})
        with open(_at_shard, encoding="utf-8") as _fh:
            _at_body = json.load(_fh)
        check("pp20 `adoTracked: false` is STORED as false - the one direction "
              "that keeps work off somebody's shared board, so a write that "
              "quietly dropped it would put the phase back on: %r"
              % (_at_body.get(_adot.FIELD, "<<missing>>"),),
              _at_off["ok"] and _at_body.get(_adot.FIELD) is False)
        check("pp21 ...and the row for it is not a no-op: an ABSENT declaration "
              "reads as None on the `from` side, which is the same value the "
              "payload carries and the same one a save sends to clear it - so "
              "the dialog's list and the echo are two readings of one pair: %r"
              % (_at_off["applied"],),
              {"target": "P1", "field": _adot.FIELD,
               "from": None, "to": False} in _at_off["applied"])
        _at_clear = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoTracked": None}}})
        with open(_at_shard, encoding="utf-8") as _fh:
            _at_body2 = json.load(_fh)
        check("pp22 THE THIRD MEANING OF NULL: `adoTracked: null` PRUNES the "
              "key, where `adoParent: null` stores it. Both are right and the "
              "difference is the schema - adoParent's null is the answer 'hangs "
              "under nothing', and adoTracked is typed boolean, so its null can "
              "only be the absence of a declaration. Clearing it puts the phase "
              "back on the default, which is TRACKED",
              _at_clear["ok"] and _adot.FIELD not in _at_body2,
              repr(_at_body2.get(_adot.FIELD, "<<absent>>")))
        _at_on = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoTracked": True}}})
        with open(_at_shard, encoding="utf-8") as _fh:
            _at_body3 = json.load(_fh)
        check("pp23 `true` is STORED rather than pruned as 'the same as the "
              "default': the two resolve alike and they are not the same thing "
              "- one is a decision somebody wrote down and the other is nobody "
              "having looked, and the panel's own line under the control says "
              "which: %r" % (_at_body3.get(_adot.FIELD, "<<missing>>"),),
              _at_on["ok"] and _at_body3.get(_adot.FIELD) is True)
        # THE OTHER DIRECTION, and it needed its own case: pp21 says a real
        # change gets a row, and nothing said an unchanged field does NOT. A row
        # emitted for a no-op is not cosmetic - `appliedDiff` compares the
        # dialog's list with this echo, so an over-firing row makes every clean
        # save report itself as drift against a manifest nobody moved. Paired
        # with a real change so the save still happens and `applied` is a list
        # rather than an `unchanged` short-circuit.
        _at_same = M.apply_composition(
            _pp_proj, {"phases": {"P1": {"adoTracked": True, "priority": 3}}})
        check("pp23b re-sending the value a phase ALREADY holds produces no "
              "row: the field did not move, and a row saying it did would put "
              "this save one ahead of the dialog that listed it: %r"
              % (_at_same["applied"],),
              _at_same["ok"]
              and [r for r in _at_same["applied"]
                   if r.get("field") == _adot.FIELD] == []
              and [r.get("field") for r in _at_same["applied"]] == ["priority"],
              repr(_at_same["applied"]))
        # A save touching a body field AND priority writes the shard, from the
        # assembled phase that now carries the new priority: the shard body
        # must still come out without it, and the stub must hold it.
        with open(_at_shard, encoding="utf-8") as _fh:
            _io_body = json.load(_fh)
        with open(_pp_mpath, encoding="utf-8") as _fh:
            _io_stub = json.load(_fh)["phases"][0]
        check("pp23c a panel write-back to a sharded phase leaves priority out "
              "of the shard and on the stub, where the index-only rule keeps "
              "it: %r" % ((sorted(_io_body), _io_stub.get("priority"),
                           _at_same.get("written")),),
              _at_same["ok"]
              and any(w.endswith("P1.json") for w in _at_same["written"])
              and "priority" not in _io_body
              and _io_body.get(_adot.FIELD) is True
              and _io_stub.get("priority") == 3
              and _mio.index_only_in_bodies(_pp_mpath) == [])
        for _atbad, _atwhy in ((1, "an integer 1, which is not a boolean"),
                               ("false", "the STRING 'false'"),
                               ({"tracked": False}, "an object")):
            _atr = M.apply_composition(
                _pp_proj, {"phases": {"P1": {"adoTracked": _atbad}}})
            check("pp24 %s is refused with `_ado_tracked.declared`'s own words "
                  "rather than written and left for the validator: assuming "
                  "the default on an unreadable value is what puts a phase on "
                  "the board its author was trying to keep off: %r"
                  % (_atwhy, _atr.get("findings")),
                  not _atr["ok"]
                  # `refused: ` is the prefix an APPLIER's refusal carries and
                  # the validator's own findings do not - pp17's clause, for
                  # pp17's reason: without it the case passes with the shape
                  # check deleted, because the schema refuses these too.
                  and (_atr["findings"][:1] or [""])[0].startswith("refused: ")
                  and any(_adot.FIELD in f for f in _atr["findings"]))
        with open(_at_shard, encoding="utf-8") as _fh:
            check("pp25 ...and none of those three refusals wrote anything: the "
                  "phase still holds the `true` pp23 stored",
                  json.load(_fh).get(_adot.FIELD) is True)
        check("pp26 `adoTracked` is in the phase write allow-list, so this "
              "whole block is exercising a field a patch may legally name - "
              "and without the row the control would be refused wholesale, "
              "taking every unrelated edit in the same save with it",
              _adot.FIELD in M._PHASE_KEYS, repr(M._PHASE_KEYS))
    finally:
        _sh2.rmtree(_pp_tmp, ignore_errors=True)

    # --- a lock this session already holds is not a conflict --------------------
    # `set-priority.py` refused with exit 3 naming a pid that was the operator,
    # mid take-lock / write / write / release - the flow the lock exists for. The
    # dangerous half of the repair is the RELEASE: proceeding is useless if the
    # write then hands somebody else's lock back.
    import platform as _pf
    import subprocess as _sp
    _lk_proj = tempfile.mkdtemp(prefix="borrowed-lock-")
    try:
        _harness.git(None, "init", "-q", _lk_proj, prefix=("git",))
        _ld = M._locks.lock_dir(_lk_proj)
        os.makedirs(_ld, exist_ok=True)
        with open(os.path.join(_ld, "index.lock"), "w",
                  encoding="utf-8") as _fh:
            _fh.write(json.dumps({"sessionId": "mine-1", "pid": 4242,
                                  "hostname": "h", "note": "hand-held"}))
        _prev = os.environ.get("CLAUDE_CODE_SESSION_ID")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "mine-1"
        try:
            _said = []
            _h = M.acquire_index_lock(_lk_proj, {}, os.path.join(_lk_proj, "m.json"),
                                      False, _said.append, "[probe]", "write")
            check("bl1 a lock this session already holds is BORROWED, not "
                  "refused - the caller proceeds instead of exiting 3 at itself",
                  isinstance(_h, dict) and _h.get("borrowed") is True,
                  repr((_h, _said)))
            check("bl2 ...and it says so, naming which identity matched rather "
                  "than asserting ownership bare",
                  any("already yours" in s for s in _said), repr(_said))
            M.release_index_lock(_h)
            check("bl3 ...and releasing a BORROWED handle leaves the lock where "
                  "it was. This is the half that matters: giving back a lock we "
                  "never took drops it out from under whatever still holds it, "
                  "which is worse than the refusal this replaced",
                  os.path.isfile(os.path.join(_ld, "index.lock")),
                  repr(_listing(_ld)))
        finally:
            if _prev is None:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            else:
                os.environ["CLAUDE_CODE_SESSION_ID"] = _prev
    finally:
        _shutil.rmtree(_lk_proj, ignore_errors=True)

    # THE SECOND WRITER OF THE INDEX LOCK, held to the same rules: the claim is
    # the SHARED one, a lock this run already holds is BORROWED, a release the
    # lock declines is a value somebody reads, and a call that could not be made
    # is not a lock that refused.
    #
    # DRIVEN THROUGH THE REAL LIBRARY, which is the whole of wl0. This path used
    # to ask its handle for a command entry point, and the handle it carried was
    # the read-side accessor answering with the LIBRARY - which deliberately has
    # no such name. So every save raised into a bare handler and landed on the
    # working-tree fallback, and the only case that touched these branches
    # substituted the command module to reach them: a seam that made the defect
    # unreachable by the suite that owned it. Nothing was corrupted, because both
    # are real locks - what was lost is that a panel write and a command-line
    # write could each hold one and each believe it was the index.
    _wl_proj = tempfile.mkdtemp(prefix="write-lock-")
    try:
        _harness.git(None, "init", "-q", _wl_proj, prefix=("git",))
        _wl_ld = M._locks.lock_dir(_wl_proj)
        _wl_lock = os.path.join(_wl_ld, "index.lock")
        _wl_legacy = M._manifest_path(_wl_proj, {}) + ".lock"
        # THE WORKING-TREE LOCKFILE MUST HAVE SOMEWHERE TO LAND, or the clause
        # below that says it is absent is being satisfied by the filesystem
        # rather than by the code. A bare `git init` has no manifest directory,
        # so the fallback could not write there even if this path took it - and
        # a panel that had dropped to the fallback would then come back
        # unguarded instead of guarded-in-the-wrong-place, which is a different
        # defect with a different sentence. With the directory here, the two
        # branches are told apart by which file exists rather than by whether
        # either could.
        os.makedirs(os.path.dirname(_wl_legacy), exist_ok=True)

        _wl_free = M._acquire_write_lock(_wl_proj, {}, None)
        check("wl0 a panel write takes the SAME claim the command line takes - "
              "`index` in the shared git dir - and writes no working-tree "
              "lockfile beside the manifest. Two mechanisms that cannot see "
              "each other are two runs each holding something: %r"
              % (_listing(_wl_ld),),
              _wl_free.get("blocked") is False and _wl_free.get("held") is True
              and os.path.isfile(_wl_lock)
              and _wl_free.get("legacy") is None
              and not os.path.exists(_wl_legacy))
        check("wl0b ...and the claim names THIS panel process, so a crashed "
              "panel's lock is judged dead rather than waited out: %r"
              % (M._locks.read_lock(_wl_lock),),
              M._locks.read_lock(_wl_lock).get("sessionId") == M._panel_session()
              and M._locks.read_lock(_wl_lock).get("pid") == os.getpid())
        check("wl0c ...and the release gives it back. A claim left behind by "
              "every save is a panel that locks the command line out of its own "
              "manifest",
              M._release_write_lock(_wl_free) is None
              and not os.path.exists(_wl_lock))

        # AND THE FIXTURES BELOW DO NOT INHERIT THE SUBJECT'S WORK. `_write_lock`
        # builds its sibling temp inside the lock directory, so a case that
        # plants a claim would raise - taking every case after it down - in any
        # run where the code above failed to create that directory. The cases
        # here are about what `_acquire_write_lock` does with a claim that is
        # already there, and each of them has to be able to fail on its own.
        os.makedirs(_wl_ld, exist_ok=True)
        M._locks._write_lock(_wl_lock, {"sessionId": M._panel_session(),
                                        "pid": os.getppid(), "hostname": "h",
                                        "note": "the outer hold"})
        _wl = M._acquire_write_lock(_wl_proj, {}, None)
        check("wl1 a lock this panel run already holds lets the write "
              "proceed and is marked BORROWED - the endpoint may write "
              "under it, and the claim is not this call's to hand back",
              _wl.get("blocked") is False and _wl.get("borrowed") is True,
              repr(_wl))
        _wl_said = M._release_write_lock(_wl)
        check("wl2 ...so releasing that handle says nothing and takes "
              "nothing. Giving back a lock we never took drops it out from "
              "under whatever still holds it, which is worse than the "
              "refusal it replaced",
              _wl_said is None and os.path.isfile(_wl_lock),
              repr((_wl_said, _listing(_wl_ld))))
        M._locks._write_lock(_wl_lock, {"sessionId": "somebody-else",
                                        "pid": os.getppid(), "hostname": "h",
                                        "note": "took it over"})
        _wl_no = M._release_write_lock({"held": True, "mod": M._locks,
                                        "project": _wl_proj})
        check("wl3 ...while a release the lock DECLINES comes back as a "
              "sentence instead of dying in a printer. It is the only "
              "notice a displaced run gets that another session has been "
              "writing beside it, and the caller puts it in `warnings`",
              "NOT released" in (_wl_no or "")
              and "took it over" in (_wl_no or ""), repr(_wl_no))

        _wl_live = M._acquire_write_lock(_wl_proj, {}, None)
        _wl_live_said = " ".join((_wl_live.get("response") or {})
                                 .get("findings") or [])
        check("wl3b a claim held by another live run blocks the write, and the "
              "sentence is the one built for a PAYLOAD: no host, no absolute "
              "path. The terminal lines name the machine, and this response is "
              "painted in a browser: %r" % (_wl_live_said,),
              _wl_live.get("blocked") is True
              and (_wl_live["response"] or {}).get("locked") is True
              and "is held by a live run" in _wl_live_said
              and _pf.node() not in _wl_live_said
              and _wl_proj not in _wl_live_said)
        os.unlink(_wl_lock)

        # THE BARE HANDLER, AND THE HALF IT USED TO SWALLOW. A call that could
        # not be MADE established nothing about a holder: it must not be painted
        # as contention, and it must not drop to the working-tree file, which is
        # what let the two surfaces guard different things unnoticed.
        _wl_real = M._locks
        M._locks = _AcquireRaises(_wl_real, AttributeError(
            "module '_locks' has no attribute 'main'"))
        try:
            _wl_boom = M._acquire_write_lock(_wl_proj, {}, None)
            _wl_boom_said = " ".join((_wl_boom.get("response") or {})
                                     .get("findings") or [])
            _wl_boom_cmd = []
            _wl_boom_code = M.acquire_index_lock(_wl_proj, {}, _wl_legacy[:-5],
                                                 False, _wl_boom_cmd.append,
                                                 "[t]", "a write")
        finally:
            M._locks = _wl_real
        check("wl4 a lock call that RAISES is reported as itself and never as a "
              "lock that could not be taken: nothing was read and nobody was "
              "probed, so an operator sent to wait would be waiting for a run "
              "that was never there: %r" % (_wl_boom_said,),
              _wl_boom.get("blocked") is True
              and (_wl_boom["response"] or {}).get("locked") is False
              and "could not be asked for at all" in _wl_boom_said
              and "running /audit command" not in _wl_boom_said)
        check("wl5 ...and it does NOT fall through to the working-tree "
              "lockfile. That fallback is the answer to a project with no lock "
              "scheme, and using it here is how a panel came to guard one clone "
              "while the command line guarded the git dir: %r"
              % (os.path.exists(_wl_legacy),),
              not os.path.exists(_wl_legacy))
        check("wl6 ...and the command-side writer answers the same way, with "
              "the lock's own error code rather than a handle: one rule about "
              "when the fallback is used, or the two writers disagree about "
              "what a panel and a command are coordinating through: %r / %r"
              % (_wl_boom_code, _wl_boom_cmd),
              _wl_boom_code == M._locks.E_ERR
              and any("could not be asked for at all" in line
                      for line in _wl_boom_cmd)
              and not os.path.exists(_wl_legacy))

        # TWO WRITES AT ONCE IN ONE SERVER. The panel serves requests on
        # threads of one process, so a claim re-entered by process or by an
        # inherited token let the second request write beside the first while
        # both reported success. Real threads, real claim.
        import threading as _th
        import time as _tm
        _tw = {}
        _tw_held = _th.Event()

        def _tw_first():
            _tw["a"] = M._acquire_write_lock(_wl_proj, {}, None)
            _tw_held.set()
            _tm.sleep(0.6)
            _tw["a_release"] = M._release_write_lock(_tw["a"])

        def _tw_second():
            _tw_held.wait(5)
            started = _tm.monotonic()
            _tw["b"] = M._acquire_write_lock(_wl_proj, {}, None)
            _tw["b_waited"] = _tm.monotonic() - started
            _tw["b_release"] = M._release_write_lock(_tw["b"])

        _tw_threads = [_th.Thread(target=_tw_first), _th.Thread(target=_tw_second)]
        for _t in _tw_threads:
            _t.start()
        for _t in _tw_threads:
            _t.join(15)
        check("wl9 RED-FIRST: a second panel write made WHILE the first holds the "
              "lock waits for it and then takes its own claim - never borrowed, "
              "which is what writing beside it looked like: %r"
              % (dict((k, v) for k, v in _tw.items() if k != "a"),),
              (_tw.get("a") or {}).get("held") is True
              and (_tw.get("b") or {}).get("held") is True
              and not (_tw.get("b") or {}).get("borrowed")
              and _tw.get("b_waited", 0) >= 0.4
              and _tw.get("a_release") is None and _tw.get("b_release") is None
              and not os.path.exists(_wl_lock))
        _tw_one = M._acquire_write_lock(_wl_proj, {}, None)
        check("wl9b ALLOW: a single write with nothing else running still takes the "
              "lock at once and gives it back: %r" % (_tw_one,),
              _tw_one.get("held") is True and not _tw_one.get("borrowed")
              and M._release_write_lock(_tw_one) is None
              and not os.path.exists(_wl_lock))
    finally:
        _shutil.rmtree(_wl_proj, ignore_errors=True)

    # THE DOCUMENTED THIRD ANSWER, and the over-fire direction for wl5: the
    # fallback is not gone, it is bound to the one case it answers. A project
    # with no repository has no shared lock dir and the command line is not
    # coordinating through one either, so the working-tree file guards this
    # clone rather than the write going unguarded.
    _ng_proj = tempfile.mkdtemp(prefix="write-lock-nogit-")
    try:
        _ng_legacy = M._manifest_path(_ng_proj, {}) + ".lock"
        os.makedirs(os.path.dirname(_ng_legacy), exist_ok=True)
        _ng = M._acquire_write_lock(_ng_proj, {}, None)
        check("wl7 a project with no lock scheme still gets a guard - the "
              "working-tree lockfile, which coordinates within one clone: %r"
              % (_ng,),
              _ng.get("blocked") is False and _ng.get("held") is True
              and _ng.get("legacy") == _ng_legacy
              and os.path.isfile(_ng_legacy))
        _ng_second = M._acquire_write_lock(_ng_proj, {}, None)
        check("wl8 ...and a second write there is refused while it is held, "
              "then proceeds once the first gives it back: %r"
              % (_ng_second.get("response"),),
              _ng_second.get("blocked") is True
              and (_ng_second["response"] or {}).get("locked") is True
              and M._release_write_lock(_ng) is None
              and not os.path.exists(_ng_legacy))
    finally:
        _shutil.rmtree(_ng_proj, ignore_errors=True)

    # --- the sweep names a phase's branch the way the CLI does -----------------
    # The panel built its allow-list from RECORDED branches only, so a worktree
    # `/audit:worktree add` cut for an unstarted phase under an {initials} template
    # was a stranger to the panel's sweep and a row to the CLI's.
    _sm_meta = {"developmentBranch": "dev",
                "branch": {"template": "{type}/{initials}-{phase}-{slug}"}}
    _sm_plan = {"meta": _sm_meta,
                "phases": [{"id": "P5", "title": "Five", "tasks": []},
                           {"id": "P6", "title": "Six", "branch": "feature/p6",
                            "tasks": []}]}
    import _branch as _br                                       # noqa: E402
    _sm_want = _br.branch_of(_sm_meta, _sm_plan["phases"][0], "Ann Bee")["name"]
    _sm = M.sweep_maps(_sm_plan, "Ann Bee")
    check("sw0 the panel sweep's allow-list and parents come from the SAME answer "
          "the CLI uses - an unstarted phase's composed name, initials included, "
          "and a started one's recorded name: %r" % (_sm,),
          _sm["wanted"] == {_sm_want: "P5", "feature/p6": "P6"}
          and _sm["parents"] == {_sm_want: "dev", "feature/p6": "dev"}
          and sorted(_sm["phases"]) == ["feature/p6"])

    # --- the sweep's rows: one shape, three consumers ----------------------------
    # `POST /api/worktrees/sweep` had no case anywhere, and the defect it hid was a
    # list of pre-joined STRINGS where every other panel write emits change rows.
    # `_fmt_change` dereferences `row.get("target")`, so each of these went through
    # `_journal`'s blanket `except` and came back as "the journal refused the row" -
    # on the one route that deletes directories.
    _sw_plan = {"actions": [
        {"path": "/Users/somebody/Desktop/work/myrepo-P2",
         "branch": "audit/p2-two",
         "steps": [{"action": "worktree-remove",
                    "argv": ["worktree", "remove", "/x"]},
                   {"action": "branch-delete",
                    "argv": ["branch", "-d", "audit/p2-two"]}]},
        {"path": None, "branch": None,
         "steps": [{"action": "worktree-prune", "argv": ["worktree", "prune"]}]}]}
    _sw_rows = M.sweep_rows(proj, _sw_plan)
    check("sw1 every planned step becomes a change row carrying the four fields "
          "the journal, the confirm dialog and appliedDiff all dereference - a "
          "string row raises inside _journal's blanket except and is reported as "
          "the journal REFUSING it, which is a different and worse claim",
          len(_sw_rows) == 3
          and all(set(r) == {"target", "field", "from", "to"} for r in _sw_rows),
          repr(_sw_rows))
    check("sw2 ...and each row renders through the SAME formatter every other "
          "panel write uses, rather than raising in it",
          [M._fmt_change(r) for r in _sw_rows]
          == ["worktree myrepo-P2: present -> removed",
              "branch audit/p2-two: present -> deleted",
              "worktree records (records git reports prunable): stale -> pruned"],
          repr([M._fmt_change(r) for r in _sw_rows]))
    check("sw3 the worktree is named by its BASENAME and never by the path git "
          "printed. A worktree lives at ../<repo>-<phaseId>, outside the repo, so "
          "the journal is committed and a raw path would write somebody's home "
          "directory into a tracked file - which check-committed-pii fails on",
          all("Users" not in r["field"] and "/" not in r["field"]
              for r in _sw_rows if r["target"] == "worktree"),
          repr([r["field"] for r in _sw_rows]))
    check("sw4 ...and the branch row names the BRANCH rather than the path, "
          "because 'which directory' and 'which ref' are the two different things "
          "an operator reads this row to tell apart",
          [r["field"] for r in _sw_rows if r["target"] == "branch"]
          == ["audit/p2-two"],
          repr(_sw_rows[1]))
    check("sw5 rows keep the PLANNER's order, so the record reads in the order "
          "the deletions happened - worktree before branch, which is the order "
          "git enforces and the one a reader reconstructs the run from",
          [r["target"] for r in _sw_rows]
          == ["worktree", "branch", "worktree records"],
          repr([r["target"] for r in _sw_rows]))
    check("sw6 a plan with no actions produces no rows, so an apply that "
          "executed nothing does not journal a change it did not make",
          M.sweep_rows(proj, {"actions": []}) == [], "empty plan, empty rows")

    _shutil.rmtree(tmp, ignore_errors=True)
    _harness.stage(check, "lu-block", _lost_update_cases)

# --- two saves at once: both changes land -------------------------------------
# The server answers requests on threads of one process. A save that read the
# document BEFORE it took the lock wrote a copy predating the save it waited
# for, so the first save's change was lost while both answered ok. Each case
# makes the FIRST save's write slow, starts the second while that write is under
# way, and asserts that BOTH changes are on disk afterwards.
def _slow(fn, started, delay=0.5):
    """`fn`, marking `started` and pausing on the way in - the window a second
    request lands in."""
    def slowed(*args, **kwargs):
        started.set()
        time.sleep(delay)
        return fn(*args, **kwargs)
    return slowed


def _race(first, second, started):
    """Run `first` and, once its slow write has begun, `second`; their answers."""
    got = {}

    def one():
        got["first"] = first()

    def two():
        started.wait(5)
        got["second"] = second()

    threads = [threading.Thread(target=one), threading.Thread(target=two)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    return got


def _lost_update_cases(check):
    tmp = tempfile.mkdtemp(prefix="panel-lost-update-")
    proj = os.path.join(tmp, "proj")
    os.makedirs(os.path.join(proj, ".claude"), exist_ok=True)
    real_write, real_save = M._atomic_write_json, M._proposals._save
    try:
        _harness.git(None, "init", "-q", proj, prefix=("git",))
        mpath = M._manifest_path(proj, M.read_config(proj))
        os.makedirs(os.path.dirname(mpath), exist_ok=True)

        def parked(prop_id, pid):
            return {"id": prop_id, "name": pid, "status": "proposed",
                    "branch": None, "materializedAs": None, "materializedAt": None,
                    "payload": {"phase": {"id": pid, "title": pid,
                                          "status": "pending", "tasks": []}}}
        real_write(mpath, {"meta": {"version": 2},
                           "phases": [{"id": "P1", "title": "P", "status": "pending",
                                       "tasks": [{"id": "P1.1", "title": "a",
                                                  "status": "pending"},
                                                 {"id": "P1.2", "title": "b",
                                                  "status": "pending"}]}],
                           "fileIndex": {}, "bugs": [],
                           "proposals": [parked("PROP-1", "P7"),
                                         parked("PROP-2", "P8")]})

        started = threading.Event()
        M._atomic_write_json = _slow(real_write, started)
        try:
            got = _race(lambda: M.apply_composition(
                            proj, {"tasks": {"P1.1": {"model": "opus"}}}),
                        lambda: M.apply_composition(
                            proj, {"tasks": {"P1.2": {"model": "haiku"}}}),
                        started)
        finally:
            M._atomic_write_json = real_write
        tasks = dict((t["id"], t.get("model"))
                     for t in M._read_json(mpath)["phases"][0]["tasks"])
        check("lu1 RED-FIRST: two composition saves at once on different tasks BOTH "
              "land - the second reads the manifest inside the lock, after the "
              "first wrote it: %r" % ((tasks, [(k, (v or {}).get("ok"))
                                               for k, v in sorted(got.items())]),),
              tasks == {"P1.1": "opus", "P1.2": "haiku"}
              and all((v or {}).get("ok") for v in got.values()) and len(got) == 2)

        started = threading.Event()
        M._atomic_write_json = _slow(real_write, started)
        try:
            got = _race(lambda: M.write_policy(
                            proj, {"policy": {"skills": {"default": "allow"}}}),
                        lambda: M.write_theme(proj, {"use": "midnight"}),
                        started)
        finally:
            M._atomic_write_json = real_write
        cfg = M.read_config(proj)
        check("lu2 RED-FIRST: a policy save and a theme switch at once BOTH land in "
              "the config - each is a change applied to the config read under the "
              "lock, never a whole document read before it: %r"
              % ((cfg, [(k, (v or {}).get("ok")) for k, v in sorted(got.items())]),),
              (cfg.get("policy") or {}).get("skills", {}).get("default") == "allow"
              and (cfg.get("ui") or {}).get("theme") == "midnight"
              and all((v or {}).get("ok") for v in got.values()) and len(got) == 2)

        started = threading.Event()
        M._proposals._save = _slow(real_save, started)
        try:
            got = _race(lambda: M.proposal_action(
                            proj, {"action": "drop", "id": "PROP-1", "reason": "r1"}),
                        lambda: M.proposal_action(
                            proj, {"action": "drop", "id": "PROP-2", "reason": "r2"}),
                        started)
        finally:
            M._proposals._save = real_save
        props = dict((p["id"], p.get("status"))
                     for p in M._read_json(mpath).get("proposals") or [])
        check("lu3 RED-FIRST: two proposal drops at once BOTH land - the door holds "
              "the panel's per-call lock around the run, taken before the manifest "
              "is read: %r" % ((props, [(k, (v or {}).get("ok"))
                                        for k, v in sorted(got.items())]),),
              props == {"PROP-1": "dropped", "PROP-2": "dropped"}
              and all((v or {}).get("ok") for v in got.values()) and len(got) == 2)
        check("lu4 ...and no lock and no token outlive the saves - the proposal run "
              "took no claim of its own to export: %r"
              % (os.environ.get(M._locks.TOKEN_ENV),),
              not os.path.exists(os.path.join(M._locks.lock_dir(proj), "index.lock"))
              and not (os.environ.get(M._locks.TOKEN_ENV) or "").strip())
        single = M.apply_composition(proj, {"tasks": {"P1.1": {"model": "sonnet"}}})
        check("lu5 ALLOW: a single save with nothing else running still lands at "
              "once: %r" % (single.get("ok"),),
              single.get("ok") is True
              and M._read_json(mpath)["phases"][0]["tasks"][0].get("model") == "sonnet")

        # THE CRASHED PANEL'S RECOVERY LINE, followed as printed.
        import platform
        lock = os.path.join(M._locks.lock_dir(proj), "index.lock")
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        M._locks._write_lock(lock, {"sessionId": "panel-%d" % dead.pid,
                                    "pid": dead.pid, "hostname": platform.node(),
                                    "note": "panel write", "token": "t-crashed",
                                    "handedOff": False, "perCall": True,
                                    "startedAt": time.strftime(
                                        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        stale = M._acquire_write_lock(proj, M.read_config(proj), None)
        said = " ".join((stale.get("response") or {}).get("findings") or [])
        line = [f for f in (stale.get("response") or {}).get("findings") or []
                if f.startswith("Release it with: ")]
        argv = line[0][len("Release it with: "):].split() if line else []
        env = dict(os.environ, CLAUDE_CODE_SESSION_ID="the-operator")
        env.pop("CLAUDE_PID", None)
        ran = subprocess.run(
            [sys.executable, os.path.join(_harness.SCRIPTS_DIR, "governance",
                                          argv[0])] + argv[1:] if argv else
            [sys.executable, "-c", "raise SystemExit(9)"],
            cwd=proj, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        check("lu6 RED-FIRST: the line the panel prints for a CRASHED panel's claim, "
              "run as printed, releases it - a dead holder's claim takes nothing "
              "from anybody: %r" % ((said, ran.returncode,
                                      ran.stdout.decode("utf-8", "replace")[-200:]),),
              (stale.get("response") or {}).get("lockStale") is True
              and argv[:2] == ["audit-lock.py", "release"]
              and ran.returncode == 0 and not os.path.exists(lock))
        M._locks._write_lock(lock, {"sessionId": "panel-live", "pid": os.getppid(),
                                    "hostname": platform.node(), "note": "panel write",
                                    "token": "t-live", "handedOff": False,
                                    "perCall": True,
                                    "startedAt": time.strftime(
                                        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        live = subprocess.run(
            [sys.executable, os.path.join(_harness.SCRIPTS_DIR, "governance",
                                          "audit-lock.py"), "release", "index",
             "--project", "."],
            cwd=proj, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        check("lu7 ALLOW: the same release against a LIVE holder's claim is still "
              "refused, and the claim stays: %r" % (live.returncode,),
              live.returncode == M._locks.E_LIVE and os.path.exists(lock))
        os.unlink(lock)

        # THE PLAN MOVED BETWEEN THE TWO PASSES. The first pass decided which
        # phase locks the save could meet; if the manifest changes before the
        # second, the save may now reach a phase whose lock was never asked about.
        proj2 = os.path.join(tmp, "sharded")
        os.makedirs(os.path.join(proj2, ".claude"), exist_ok=True)
        _harness.git(None, "init", "-q", proj2, prefix=("git",))
        mp2 = M._manifest_path(proj2, M.read_config(proj2))
        os.makedirs(os.path.dirname(mp2), exist_ok=True)
        M._mio.save_sharded(mp2, {"meta": {"version": 2},
                                  "phases": [
                                      {"id": "P1", "title": "one", "status": "pending",
                                       "tasks": [{"id": "P1.1", "title": "a",
                                                  "status": "pending"}]},
                                      {"id": "P2", "title": "two", "status": "pending",
                                       "tasks": [{"id": "P2.1", "title": "b",
                                                  "status": "pending"}]}],
                                  "fileIndex": {}, "bugs": []})
        real_acquire = M._acquire_write_lock
        moved = []

        def moving(*args, **kwargs):
            if not moved:
                plan = M._mio.load_manifest(mp2)
                plan["phases"][1]["tasks"][0]["status"] = "in_progress"
                M._mio.save_sharded(mp2, plan)
                moved.append(True)
            return real_acquire(*args, **kwargs)
        M._acquire_write_lock = moving
        try:
            waited = M.apply_composition(proj2, {"tasks": {"P1.1": {"model": "opus"}}})
        finally:
            M._acquire_write_lock = real_acquire
        again = M.apply_composition(proj2, {"tasks": {"P1.1": {"model": "opus"}}})
        after = M._mio.load_manifest(mp2)
        check("lu8 a save whose plan moved between its two passes, so that it now "
              "reaches a phase whose lock it never asked about, is refused naming "
              "that phase and leaves no lock; saving again lands: %r"
              % ((waited, again.get("ok")),),
              moved == [True] and waited.get("ok") is False
              and any("P2" in f and "save again" in f
                      for f in waited.get("findings") or [])
              and not os.path.exists(os.path.join(M._locks.lock_dir(proj2),
                                                  "index.lock"))
              and again.get("ok") is True
              and after["phases"][0]["tasks"][0].get("model") == "opus"
              and after["phases"][1].get("status") == "in_progress")
    finally:
        M._atomic_write_json, M._proposals._save = real_write, real_save
        shutil.rmtree(tmp, ignore_errors=True)


def _redaction_cases(check):
    """A plan write that scrubs a machine path says so in one journal row,
    naming where and never what; a clean write says nothing."""
    tmp = tempfile.mkdtemp(prefix="audit-pw-redact-")

    class _JRedact(object):
        rows = []

        @staticmethod
        def append(project, entry):
            return _JRedact.append_from_cli_why(project, entry)[0]

        @staticmethod
        def append_from_cli_why(project, entry):
            _JRedact.rows.append((project, entry))
            return "/j/2026-10.redact.jsonl", None

    saved = dict(M._JOURNAL)
    try:
        os.makedirs(os.path.join(tmp, ".git"))
        mpath = os.path.join(tmp, "docs", "audit", "audit-plan.json")
        home = "/".join(("", "Users", "someone", "work", "x.py"))
        M._JOURNAL.update({"tried": True, "mod": _JRedact})
        pointers = M._atomic_write_json(mpath, {
            "phases": [{"id": "P1", "notes": "read %s at the time" % (home,),
                        "title": "plain words, docs/a.md"}]})
        with open(mpath, encoding="utf-8") as fh:
            text = fh.read()
        rows = list(_JRedact.rows)
        summary = (rows[0][1].get("summary") or "") if rows else ""
        check("rd1 a plan write whose value names a home directory stores it "
              "without one, returns the pointer it rewrote, and journals ONE "
              "`plan.redact` row naming that pointer and not the value: %r"
              % ((pointers, rows),),
              "someone" not in text and "plain words, docs/a.md" in text
              and pointers == ["/phases/0/notes"] and len(rows) == 1
              and rows[0][0] == tmp
              and rows[0][1].get("action") == "plan.redact"
              and "/phases/0/notes" in summary and "someone" not in summary)
        _JRedact.rows[:] = []
        clean = {"phases": [{"id": "P1", "notes": "nothing machine here"}]}
        pointers2 = M._atomic_write_json(mpath, clean)
        with open(mpath, encoding="utf-8") as fh:
            text2 = fh.read()
        check("rd2 ALLOW: a clean write journals nothing, returns no pointer and "
              "is the plugin's one byte shape for the document - a writer that "
              "journaled every save would fail here: %r" % ((pointers2,
                                                              _JRedact.rows),),
              pointers2 == [] and _JRedact.rows == []
              and text2 == _mio.json_document(clean, 2))
    finally:
        M._JOURNAL.clear()
        M._JOURNAL.update(saved)
        shutil.rmtree(tmp, ignore_errors=True)


def _resolver_identity_cases(check):
    """`project_of_manifest` here is the anchor's own function, not a copy."""
    check("pw-po1 the manifest-writing commands' project walk IS "
          "`_output.project_of_manifest` - one function, so the commands, the "
          "gate's record and the report cannot answer two different roots",
          M.project_of_manifest is _output.project_of_manifest)


def _selftest():
    return _harness.run(lambda check: (_cases(check), _redaction_cases(check),
                                       _resolver_identity_cases(check)))


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__panel_write.py --selftest\n")
    raise SystemExit(2)
