#!/usr/bin/env python3
"""
The cases for `_manifest_vocab.py` — the manifest's words, and the four shape
checks every level of it shares.

Two kinds of case, and the second is the reason a table of literals earns a test
file at all.

THE RULES. `_unknown_keys`, `_require_fields`, `_safe_list`, `_strip_line_suffix`
and `_check_ado` are asked of a phase, a task and a bug alike, and each has one
behaviour that is easy to lose in a move: the did-you-mean hint fires only on a
case-insensitive collision, `_safe_list` refuses to iterate a bare string
per-character, and `_check_ado` is silent on an absent key and on an explicit null.

THE AGREEMENT. Four modules at layer 2 read this vocabulary and
`_manifest_rules` re-exports every name in it. Nothing compares those spellings
at runtime, so the risk this file guards is not that a tuple is wrong — it is
that a second copy appears. Every re-export is pinned with `is`, which fails on
a pasted-back literal and passes on an alias.

`TERMINAL` is asserted ABSENT here, and that is a layer case rather than a
naming one: it belongs to `_manifest_io`, so defining it in this module would
give this module an import, put it at layer 2, and push `_manifest_rules` past
the layer its own consumers leave free.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import datetime
import json
import os
import re
import sys
import time
import types

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (SCRIPTS_DIR + py_files, for the inline scan)
import _help_lints  # noqa: E402  (the lint half, development code)
from _output import safe_stdio                     # noqa: E402
import _deps                                       # noqa: E402  (the one import graph, for the hook-path premise)
import _manifest_vocab as M                        # noqa: E402
import _manifest_io as _mio                        # noqa: E402
import _manifest_rules as _rules                   # noqa: E402
import _manifest_ado as _ado                       # noqa: E402
import _manifest_typos as _typos                   # noqa: E402
import _manifest_crossrefs as _cross               # noqa: E402
import _manifest_phases as _phases                 # noqa: E402
import _help                                       # noqa: E402  (owns the schema walk these sets are checked against)
import _loader                                     # noqa: E402  (loads gen-demo-manifest.py, the OTHER schema walk)


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the shared shape checks ---
    w = []
    M._unknown_keys({"reviewskill": 1}, {"reviewSkill"}, "meta", w)
    check("mv1 an unknown key that differs only in CASE draws a did-you-mean "
          "naming the intended key - the hint is a case-fold lookup, not an "
          "edit distance, so it never guesses",
          len(w) == 1 and "did you mean 'reviewSkill'" in w[0], w)
    w = []
    M._unknown_keys({"zzz": 1}, {"reviewSkill"}, "meta", w)
    check("mv2 ...and one with no near neighbour still gets named, rather "
          "than passing in silence",
          len(w) == 1 and "did you mean" not in w[0] and "'zzz'" in w[0], w)
    # The three prefixes are an escape hatch a hand-edited manifest relies on.
    w = []
    M._unknown_keys({"_note": 1, "$schema": 2, "//c": 3}, {"a"}, "meta", w)
    check("mv3 `_`, `$` and `//` prefixes are reserved and draw nothing - the "
          "case that fails if the escape hatch is narrowed to one of them",
          w == [], w)
    # The mutation this catches is `_unknown_keys` becoming unconditional: it
    # reads vacuous, and it is the only case that fails when the filter is
    # dropped and every key is reported.
    w = []
    M._unknown_keys({"reviewSkill": 1}, {"reviewSkill"}, "meta", w)
    check("mv4 ...and a KNOWN key draws nothing at all", w == [], w)

    check("mv5 `_safe_list` refuses a bare string rather than iterating it "
          "per-character, which is how a `blockedBy: \"P1\"` became two "
          "unresolvable one-letter references",
          M._safe_list("P1") == [] and M._safe_list(["P1"]) == ["P1"], "")
    check("mv6 `_strip_line_suffix` drops a line range and normalises "
          "backslashes, so a fileIndex key and a task's `files` entry compare",
          M._strip_line_suffix("a\\b.tsx:291-294,308") == "a/b.tsx",
          M._strip_line_suffix("a\\b.tsx:291-294,308"))
    import _config as _hookcfg
    _ls = ["a\\b.tsx:291-294,308", "a.py:12", "C:\\repo\\a.py",
           "C:/repo/a.py:5-9", "docs/x:y.md"]
    _ls_got = [M._strip_line_suffix(e) for e in _ls]
    check("mv6b only a trailing `:<digit range>` is a line suffix - a drive letter "
          "is not - and the hooks' copy answers the same for every entry: %r"
          % (_ls_got,),
          _ls_got == ["a/b.tsx", "a.py", "C:/repo/a.py", "C:/repo/a.py",
                      "docs/x:y.md"]
          and _ls_got == [_hookcfg.strip_line_suffix(e) for e in _ls])

    f = []
    ok = M._require_fields({"id": "P1", "title": "", "status": "pending"},
                           "phase P1", f)
    check("mv7 `_require_fields` reports each missing/empty field by name and "
          "answers False - an empty title is missing, not present",
          ok is False and len(f) == 1 and "'title'" in f[0], f)

    f = []
    M._check_ado({}, "task T", f)
    check("mv8 `_check_ado` is silent when there is no `ado` key at all",
          f == [], f)
    f = []
    M._check_ado({"ado": None}, "task T", f)
    check("mv9 ...and silent on an explicit null, which is how /audit:sync "
          "spells 'unlinked'", f == [], f)
    f = []
    M._check_ado({"ado": {"id": "41"}}, "task T", f)
    check("mv10 ...but a STRING id is a finding: /audit:sync writes an int, "
          "and a quoted id compares unequal to every link the connector wrote",
          len(f) == 1 and "ado.id" in f[0], f)
    f = []
    M._check_ado({"ado": {"id": 41}}, "task T", f)
    check("mv11 ...and a real work-item id passes - the case that fails if "
          "the integer test is inverted", f == [], f)
    f = []
    M._check_ado({"ado": {"id": 7.0}}, "task T", f)
    f2 = []
    M._check_ado({"ado": {"id": 7.5}}, "task T", f2)
    check("mv11b an INTEGRAL FLOAT id (7.0) stays refused though draft 2020-12 "
          "admits it, and the finding SAYS SO - naming the schema's reading, "
          "why it is refused and the int to write; a fractional one carries "
          "no such clause: %r" % ((f, f2),),
          len(f) == 1 and "the JSON Schema admits" in f[0]
          and "write 7" in f[0]
          and len(f2) == 1 and "JSON Schema" not in f2[0], (f, f2))
    f = []
    ok = M._require_fields({"id": ["P1"], "title": "t", "status": "pending"},
                           "phase X", f)
    f2 = []
    ok2 = M._require_fields({"id": 7, "title": "t", "status": "pending"},
                            "phase X", f2)
    check("mv11c a LIST id is a finding naming 'id' - one used to raise out of "
          "validate() naming no field - while a NUMBER id, which validated "
          "before, is left to the schema's warning: %r" % ((ok, f, ok2, f2),),
          ok is False and len(f) == 1 and "'id' must be a string" in f[0]
          and ok2 is True and f2 == [], (f, f2))
    # PRE-EXISTING AND RECORDED RATHER THAN FIXED: `bool` is an `int` subclass,
    # so `"id": true` passes the integer test here, unlike `meta.version` in
    # `_check_meta`, which excludes bool by name. This case asserts the CURRENT
    # behaviour so the split cannot be blamed for it and a later fix has to
    # change a case on purpose rather than discover one.
    f = []
    M._check_ado({"ado": {"id": True}}, "task T", f)
    check("mv12 a boolean id is a finding: `bool` is an `int` subclass, so a "
          "check that only asks isinstance(x, int) accepts `true` as a work-item "
          "id - which `meta.version` already excluded by name, so the tree "
          "disagreed with itself about one question",
          any("integer work-item id" in x for x in f), f)
    # Both directions, because excluding bool is one line and over-excluding is
    # the same line: a real id must still pass, and `False` must fail like `True`.
    f_ok, f_false = [], []
    M._check_ado({"ado": {"id": 103205}}, "task T", f_ok)
    M._check_ado({"ado": {"id": False}}, "task T", f_false)
    check("mv12b ...while an actual integer id still passes, and `false` fails "
          "for the same reason `true` does",
          f_ok == [] and any("integer work-item id" in x for x in f_false),
          (f_ok, f_false))

    # `ado.origin` (v0.44): where the card came from. THREE states, and the third
    # one is the reason this is a finding rather than a warning.
    _origin_findings = {}
    for _label, _link in (("created", {"id": 1, "origin": "created"}),
                          ("imported", {"id": 1, "origin": "imported"}),
                          ("absent", {"id": 1}),
                          ("explicit null", {"id": 1, "origin": None}),
                          ("typo", {"id": 1, "origin": "Created"}),
                          ("wrong type", {"id": 1, "origin": 1})):
        _f = []
        M._check_ado({"ado": _link}, "task T", _f)
        _origin_findings[_label] = _f
    check("mv12c a MISSPELLED `ado.origin` is a finding, because downstream it "
          "reads exactly like the honest absence - 'unrecorded' - so the one "
          "wrong value here would be invisible unless the validator refuses it: "
          "%r" % (_origin_findings["typo"],),
          len(_origin_findings["typo"]) == 1
          and "ado.origin" in _origin_findings["typo"][0]
          and "'created'" in _origin_findings["typo"][0])
    check("mv12d ...a non-string is refused the same way, so a number cannot "
          "slip through the membership test",
          len(_origin_findings["wrong type"]) == 1)
    check("mv12e ...and BOTH real values plus absent plus explicit null pass - "
          "the allow half, without which this check could be 'fixed' by refusing "
          "everything: %r"
          % ({k: _origin_findings[k] for k in ("created", "imported", "absent",
                                               "explicit null")},),
          _origin_findings["created"] == [] and _origin_findings["imported"] == []
          and _origin_findings["absent"] == []
          and _origin_findings["explicit null"] == [])
    check("mv12f the vocabulary is a tuple of exactly the two values a code path "
          "writes, and `null`/absent is NOT in it - absence is a state, not a "
          "member: %r" % (M.ADO_ORIGIN,),
          M.ADO_ORIGIN == ("created", "imported")
          and None not in M.ADO_ORIGIN)

    # --- the vocabulary, and the agreement about it ---
    check("mv13 STATUS carries both terminal words: `cancelled` is an answer, "
          "not a synonym for done",
          "done" in M.STATUS and "cancelled" in M.STATUS, M.STATUS)
    check("mv14 `TERMINAL` is NOT defined here - it is `_manifest_io`'s, and "
          "holding it would give this module an import, put it at layer 2 and "
          "push `_manifest_rules` past the layer its consumers leave free",
          not hasattr(M, "TERMINAL") and _rules.TERMINAL is _mio.TERMINAL, "")

    check("mv73 STATUS carries `held`, and it is neither terminal nor a segment "
          "of its own: it files with the work still to come, beside `pending`, "
          "because a held task is unfinished and a phase holding one is not "
          "archived - STATUS %r, segment %r"
          % (M.STATUS, M.segment_of("held")),
          "held" in M.STATUS and "held" not in _mio.TERMINAL
          and M.segment_of("held") == "pending")
    check("mv74 SECOND DIRECTION OF mv73: the five words that were there are "
          "still there and in their order, so `held` was added and nothing "
          "renamed - a plan written before it keeps validating: %r"
          % (M.STATUS[:5],),
          M.STATUS[:5] == ("pending", "in_progress", "blocked", "done", "cancelled"))

    _shared = ("STATUS", "TESTS_MODE", "RISK", "BUG_STATUS", "BUG_ID_RE",
               "PROPOSAL_STATUS", "PROP_ID_RE", "KNOWN_ROOT", "KNOWN_META",
               "KNOWN_ADO", "KNOWN_PHASE", "CLAIM_KEYS", "KNOWN_TASK",
               "KNOWN_BUG", "KNOWN_PROPOSAL", "_strip_line_suffix",
               "_safe_list", "_require_fields", "_check_ado", "_unknown_keys")
    _forked = [n for n in _shared if getattr(_rules, n) is not getattr(M, n)]
    check("mv15 every name `_manifest_rules` re-exports from here IS this "
          "object - `is`, so a literal pasted back into the front door fails "
          "here instead of drifting from the table it was copied from: %r"
          % (_forked,), _forked == [])
    # The second direction, and it is not vacuous: mv15 also passes if a name
    # disappeared from BOTH files. This is the case that fails on that.
    _absent = [n for n in _shared if not hasattr(M, n)]
    check("mv16 ...and all %d of them still exist here - mv15 would pass over "
          "a name deleted from both sides: %r" % (len(_shared), _absent),
          _absent == [])

    # The four consumers, each pinned on the names it actually reads. A module
    # growing its own copy of `_unknown_keys` is the drift this catches.
    _cons = [("_manifest_ado", _ado, ("_unknown_keys", "STATUS", "BUG_STATUS",
                                      "KNOWN_ADO")),
             ("_manifest_typos", _typos, ("_safe_list",)),
             ("_manifest_crossrefs", _cross, ("_unknown_keys", "_safe_list",
                                              "_require_fields", "_check_ado",
                                              "_strip_line_suffix")),
             ("_manifest_phases", _phases, ("_unknown_keys", "_safe_list",
                                            "_require_fields", "_check_ado"))]
    _drift = [(mod, n) for mod, m, names in _cons for n in names
              if getattr(m, n) is not getattr(M, n)]
    check("mv17 all four layer-2 pieces read this module's objects rather "
          "than their own: %r" % (_drift,), _drift == [])

    # --- the agreement with the schema ---
    # The sets restate vocabulary `schema/audit-plan.schema.json` owns, and until
    # v0.40 nothing compared them: the schema could gain a property and the set
    # beside it stayed behind in silence, so the typo-catcher warned about a real
    # key. `_help.schema_vocab_drift()` is that comparison, and it lives there
    # because the walk that can SEE these keys does. It is not the tree's only
    # schema walk - mv34 to mv36 below are why the other one cannot answer this
    # question, and why that is counted rather than stated. See this module's
    # SCHEMA_ANCHORS comment.
    _levels = _help_lints.schema_level_keys()
    _compared = sum(len(v) for v in _levels.values())
    check("mv18 every KNOWN_* set still agrees with audit-plan.schema.json - a "
          "field added to the schema and not here arrives BY NAME: %r"
          % (_help_lints.schema_vocab_drift(),),
          _help_lints.schema_vocab_drift() == [])
    # mv18 compares set differences, and a difference against an empty set is
    # empty. Without this the whole check would pass over a renamed $def.
    check("mv19 ...over %d schema properties at %d anchors, none of them zero - "
          "the count is the case, because 'no drift' over nothing compared reads "
          "exactly like agreement"
          % (_compared, len(_levels)),
          _compared >= 100 and len(_levels) == len(M.SCHEMA_ANCHORS)
          and not [n for n, keys in _levels.items() if not keys],
          repr(sorted((n, len(k)) for n, k in _levels.items())))
    check("mv20 every KNOWN_* set on this module is anchored, so one added later "
          "cannot opt out of mv18 by being forgotten",
          set(_help_lints.vocab_sets(M)) == {n for n, _ in M.SCHEMA_ANCHORS},
          repr(sorted(set(_help_lints.vocab_sets(M)) ^
                      {n for n, _ in M.SCHEMA_ANCHORS})))
    _exempt = [(name, key) for name, keys in M.OFF_SCHEMA.items()
               for key in keys
               if not str(keys[key]).strip()
               or key not in set(getattr(M, name, ()))
               or key in _levels.get(name, set())]
    check("mv21 all %d OFF_SCHEMA entries are LIVE - each names a key its set "
          "still holds, the schema still does not declare, and each carries a "
          "reason. An exemption list without live reasons is where a lint goes "
          "to die: %r" % (sum(len(v) for v in M.OFF_SCHEMA.values()), _exempt),
          _exempt == [])
    # Red-first against the REAL anchors rather than a fixture: the cases in
    # test__help.py prove the comparison, this one proves it is pointed at this
    # schema. Dropping a key from a COPY leaves the shipped set untouched.
    _cut = dict(_help_lints.vocab_sets(M))
    _cut["KNOWN_ADO"] = set(M.KNOWN_ADO) - {"stateMap"}
    _cut_drift = _help_lints.vocab_drift(_levels, _cut, M.SCHEMA_ANCHORS, M.OFF_SCHEMA)
    check("mv22 ...and dropping a real key from a copy of KNOWN_ADO names "
          "`meta.ado.stateMap` - the mutation that would otherwise be silent",
          [p for _, p in _cut_drift if "meta.ado.stateMap is in the schema" in p]
          and "stateMap" in M.KNOWN_ADO, repr(_cut_drift))

    # Whether anything still READS the tuple is asked by driving the warning for
    # real, one key at a time: deleting the loop in `_check_claim` would leave a set
    # nobody consults.
    _full = {"sessionId": "s-1", "branch": "b-1", "at": "2026-01-01"}
    _unnamed = []
    for _k in M.CLAIM_KEYS:
        _claim = dict((k, v) for k, v in _full.items() if k != _k)
        _f, _w = [], []
        _phases._check_claim({"status": "in_progress", "claim": _claim}, "P1", _f, _w)
        if _f or len(_w) != 1 or _k not in _w[0]:
            _unnamed.append((_k, _f, _w))
    _f0, _w0 = [], []
    _phases._check_claim({"status": "in_progress", "claim": dict(_full)}, "P1",
                         _f0, _w0)
    check("mv28 ...and every key CLAIM_KEYS names is really asked of a claim: "
          "dropping each one in turn draws exactly one warning naming it at "
          "`_manifest_phases._check_claim`, and a complete claim draws none: %r"
          % (_unnamed,), _unnamed == [] and (_f0, _w0) == ([], []))

    # Whether a literal is ever REACHED is asked by driving the real front door, one
    # level at a time: delete the branch around one and a level goes unvalidated.
    _ado_ok = {"onComplete": {"remainingWork": 0},
               "comments": {"onBlocked": True, "onComplete": False},
               "sprint": {"team": "Core", "mode": "current"},
               "pull": {"areaPath": "A", "tags": ["t"]},
               "hierarchy": {"levels": {"Task": 1},
                             "fetchedAt": "2026-08-24T00:00:00Z",
                             "basis": "captured for this case"},
               "parentCandidates": {"items": [{"id": 41}],
                                    "fetchedAt": "2026-08-24T00:00:00Z",
                                    "basis": "captured for this case"},
               # `stateMapNeeded` is FALSE here on purpose: a true one draws the
               # contradiction warning against the absent `stateMap`, and this
               # case counts warnings. That warning has its own case in
               # test__manifest_ado.py rather than being smuggled in as a
               # fixture side effect nobody named.
               "connection": {"process": "Agile", "pbiType": "User Story",
                              "stateMapNeeded": False, "authPath": "signin",
                              "fetchedAt": "2026-08-24T00:00:00Z",
                              "basis": "captured for this case"}}
    _unreached = []
    # The levels are `_ado_ok`'s own keys, each required to be a key the module this
    # file guards knows for `meta.ado`, so a level renamed there goes red here
    # instead of being probed under a name nothing reads.
    for _name in sorted(_ado_ok):
        _lvl = "meta.ado." + _name
        _cfg = dict((k, dict(v)) for k, v in _ado_ok.items())
        _cfg[_name]["zzzProbe"] = 1
        _af, _aw = _ado.check_ado_meta(_cfg)
        if (_name not in M.KNOWN_ADO or _af or len(_aw) != 1
                or "zzzProbe" not in _aw[0] or _lvl not in _aw[0]):
            _unreached.append((_lvl, _af, _aw))
    _a0, _w1 = _ado.check_ado_meta(dict((k, dict(v))
                                        for k, v in _ado_ok.items()))
    check("mv33 reads its keys from the module it guards, with no anchor table of "
          "its own: each key of the fixture is one `KNOWN_ADO` holds, an unknown "
          "key at that level draws exactly one warning naming it through "
          "`_manifest_ado.check_ado_meta`, and a clean config draws none, the "
          "same property mv28 covers for CLAIM_KEYS: %r" % (_unreached,),
          _unreached == [] and (_a0, _w1) == ([], []) and len(_ado_ok) > 0)

    # --- the OTHER schema walk, and why it cannot answer this ---------------------
    # "Reuse gen-demo-manifest's walk" is the obvious suggestion, it has been made
    # here, and acting on it drops the whole `meta.ado` level in silence - so the
    # reason is a case rather than a sentence. `schema_fields()` keys
    # `<owner>.<field>` with the owner a $def NAME, and `meta.ado` is an INLINE
    # object, so that walk has no owner to hang a sub-key on. The day it gains a
    # $def the other walk COULD answer this question, and these go red instead of
    # the SCHEMA_ANCHORS comment going quietly stale - which is the fault they were
    # written for: that comment claimed there was only one walk in this tree, three
    # times, while the conclusion it supported was still right.
    _gdm = _loader.load_script("gen-demo-manifest.py", root=_harness.DEMO_DIR, modname="gdm_vocab_walk")
    _schema = _gdm.load_schema()
    _defined = _gdm.schema_fields(_schema)
    _owners = set(f.split(".", 1)[0] for f in _defined)
    # Two-component by construction, so a DOCUMENT PATH is not expressible at all.
    # Computed as a list rather than a `max()`: an empty walk would raise there, and
    # an escape takes mv35 and mv36 out of the run instead of failing this one.
    _deep = sorted(f for f in _defined if f.count(".") != 1)
    _ado_lvl = set(_levels.get("KNOWN_ADO") or ())
    _ado_node = ((((_schema.get("$defs") or {}).get("meta") or {})
                  .get("properties") or {}).get("ado") or {})
    # Asked through the other walk's OWN deref, so this is its answer about the node
    # and not a second opinion about it: None means "no name to own a field".
    _ado_def = _gdm._deref(_schema, _ado_node)[0]
    check("mv34 the OTHER schema walk cannot answer this question: "
          "`gen-demo-manifest.schema_fields()` reports %d fields over %d owners, "
          "not one of them `ado` and not one of them owning an `ado.*` field, and "
          "its keys are two-component - so every one of the %d keys KNOWN_ADO "
          "guards is outside its reach and it sees `meta.ado` as one leaf of `meta` "
          "and stops. Reusing it here would drop that level silently; this goes red "
          "the day it COULD answer the question, which is the day `meta.ado` stops "
          "being inline: %r"
          % (len(_defined), len(_owners), len(_ado_lvl), _ado_def),
          _defined and _deep == [] and _ado_lvl
          and "ado" not in _owners
          and [f for f in _defined if f.startswith("ado.")] == []
          and "meta" in _owners and "meta.ado" in _defined
          and _ado_def is None,
          repr((sorted(_owners), _deep)))
    _link = set(f.split(".", 1)[1] for f in _defined if f.startswith("adoLink."))
    _uncovered = sorted(_ado_lvl - _link)
    _shared = sorted(_ado_lvl & _link)
    _suffixes = set(f.split(".", 1)[1] for f in _defined if "." in f)
    _defs = _schema.get("$defs") or {}
    check("mv35 ...and `adoLink` is a DIFFERENT $def - the link /audit:sync writes "
          "ONTO a work item, not the connector config - so its %d fields are not "
          "that level's coverage wearing another name: %d of the %d keys KNOWN_ADO "
          "guards are absent from it, the names the two share are %r, and "
          "`conventions` and `parentWorkItem` - the pair that reached KNOWN_ADO by "
          "hand and prompted this - are owned by NOTHING in that walk, under any "
          "owner at all"
          % (len(_link), len(_uncovered), len(_ado_lvl), _shared),
          "adoLink" in _defs and "ado" not in _defs
          and _link and _uncovered
          and not ({"conventions", "parentWorkItem"} & _suffixes),
          repr((sorted(_link), _uncovered, sorted(_defs))))
    # The claim mv34 and mv35 rest on is "this is not the tree's only schema walk",
    # and its opposite is what three comments said while nothing counted. So count.
    # A `$defs` read under `scripts/`, `tools/lints/` or `tools/demo/` (where `_deps`,
    # `_refs` and the demo generators went: a walk is a walk wherever the file sits) is one of the two walks or a
    # comment naming them; a file this table does not know is a third walk or a fourth account of
    # these two, and either way the SCHEMA_ANCHORS comment has to be re-read rather
    # than trusted.
    _isrc = {}
    for _dir in (_output.SCRIPTS_DIR, _output.LINTS_DIR, _harness.DEMO_DIR):
        for _rel, _path in _output.py_files(_dir):
            with open(_path, "r", encoding="utf-8") as _fh:
                _isrc[_rel] = _fh.read()
    _walk_files = {"config/_help.py": "the walk this comparison uses, by path",
                   "gen-demo-manifest.py": "the other walk, by $def name",
                   # A THIRD WALK, ADDED WITH ITS ROW. `_deps.config_vocabulary()`
                   # reads the meta $def for the key names its configuration-read
                   # rule compares two modules over - a VOCABULARY, not a field
                   # map, so it answers neither of the questions above and neither
                   # of them answers it. Named here rather than spelled around:
                   # dodging this count by building the keyword, or by resolving
                   # the `$ref` as a generic pointer, would have made a real
                   # reader invisible to the case that exists to find them - the
                   # "made invisible rather than absent" repair `_deps`' own
                   # KNOWN_LAYER_DEBT comment refuses one file over.
                   "_deps.py": "a third walk - the meta vocabulary, by property "
                               "name, for the two-modules-one-key rule",
                   # NO WALK: one $def read by `$ref`, so a run record is
                   # read against the published `lastRun` through the schema
                   # reader validate-manifest uses.
                   "governance/_evidence_io.py": "no walk - one $def read by "
                                                 "$ref, a run record checked "
                                                 "against `lastRun`",
                   "manifest/_manifest_vocab.py": "no walk - prose that names the "
                                                  "keyword: the SCHEMA_ANCHORS "
                                                  "comment, and the pointer at "
                                                  "STATUS",
                   # NO WALK EITHER, AND NAMED HERE RATHER THAN SPELLED AROUND.
                   # `_refs._red_first_schema_gaps` reads ONE $def by name to ask
                   # whether the word its documents point at is declared - it
                   # enumerates nothing and answers neither question above. A
                   # substring search over the schema text would have kept it out
                   # of this count while doing the same reading, which is the
                   # "invisible rather than absent" repair this table refuses.
                   "_refs.py": "no walk - one $def read by name, to ask whether "
                               "the red-first vocabulary the documents point at "
                               "is declared",
                   # A FOURTH WALK, ADDED WITH ITS ROW: the validator. It walks
                   # the schema against a plan's VALUES and, for the build, the
                   # keyword names the schema uses - neither a field map nor a
                   # vocabulary, so it answers neither question above.
                   "manifest/_json_schema.py": "a fourth walk - the plan's "
                                               "values checked against the "
                                               "schema, as ajv checks them"}
    _defs_readers = sorted(rel for rel, text in _isrc.items() if "$defs" in text)
    check("mv36 ...and the claim both of those rest on - that this is NOT the "
          "tree's only schema walk - is COUNTED rather than written down: every one "
          "of the %d files under scripts/, tools/lints/ and tools/demo/ that reads `$defs` is one this comment "
          "accounts for. The opposite claim used to sit in three comments with "
          "nothing counting it, so the symmetric difference is the case: %r"
          % (len(_walk_files), sorted(set(_defs_readers) ^ set(_walk_files))),
          set(_defs_readers) == set(_walk_files) and len(_walk_files) > 1,
          repr(_defs_readers))

    # --- the premise point 3 of that comment rests on ----------------------------
    # Point 3 declines to derive the vocabulary partly because the cost cannot land
    # on the per-tool-call hook path. `hooks/` may not import `scripts/` at all and
    # `_deps.layer_violations()` already says so, so the live half of the premise is
    # what the hooks RUNTIME-load by basename through `_config.find_script()` and
    # what THOSE import in turn. All but one of those roots is at layer 1 beside
    # `_manifest_vocab`, where the layer rule refuses the edge as not strictly
    # downward; `usage_ledger` is at layer 3 and `_config._ledger_lib()` loads it
    # for `require-plan.py` and `journal-writes.py`, both registered on tool events,
    # so the one edge that would falsify the premise is legal, downward, and
    # invisible to every other gate here. Hence a case rather than a sentence.
    #
    # WHICH FILES ARE ON THAT PATH IS READ OFF hooks.json, the file the host reads.
    # A hook file leaves the walk only when hooks.json registers it AND every event
    # it is registered on is one of `_hook_not_per_tool`. Each other way of being
    # misread keeps a file IN: an event absent from that table counts as per-tool-call,
    # and a shared module no event registers (`_config.py`, which is what names
    # `usage_ledger` for the hooks above) is walked. A hook on such an event may
    # start a heavy script for one typed verb, and no edit pays for that.
    # WHAT THIS CANNOT SEE: a tool-event hook loading a hook that was left out.
    #
    # THE WHOLE GRAPH, not a grep and not a walk written here: `import_graph()`
    # unions static imports with `_loader` runtime loads, and a second reachability
    # walk over `scripts/` would be a second answer to what this tree imports.
    _hook_not_per_tool = frozenset(
        ("UserPromptSubmit", "SessionStart", "Stop", "SubagentStop", "SessionEnd"))
    with open(os.path.join(_output.HOOKS_DIR, "hooks.json"), "r",
              encoding="utf-8") as _hfh:
        _hook_table = json.load(_hfh)["hooks"]
    _hook_events = {}
    _hook_unread = []
    for _hevent, _hgroups in _hook_table.items():
        for _hgroup in _hgroups:
            for _hentry in _hgroup.get("hooks") or []:
                _hcommand = _hentry.get("command", "")
                _hfiles = [p for p in _hcommand.split() if p.endswith(".py")]
                if not _hfiles:
                    # A command this cannot name is not a command that runs nothing.
                    _hook_unread.append((_hevent, _hcommand))
                for _hfile in _hfiles:
                    _hook_events.setdefault(_hfile, set()).add(_hevent)
    _hook_left_out = sorted(h for h, ev in _hook_events.items()
                            if ev <= _hook_not_per_tool)
    _hook_on_path = sorted(set(_hook_events) - set(_hook_left_out))
    _hook_roots = set()
    _hook_unparsed = []
    _script_names = set(_deps._module_files(_output.SCRIPTS_DIR)[0])
    for _hrel, _hpath in _output.py_files(_output.HOOKS_DIR):
        if _hrel in _hook_left_out:
            continue
        with open(_hpath, "r", encoding="utf-8") as _hfh:
            _htext = _hfh.read()
        try:
            _htree = ast.parse(_htext)
        except SyntaxError:
            # A hook that will not parse is not a hook that loads nothing.
            _hook_unparsed.append(_hrel)
            continue
        for _hname in _deps._py_literal_basenames(_htree):
            if _hname in _script_names:
                _hook_roots.add(_hname)
    _hedges, _hbroken = _deps.import_graph()
    _hout = {}
    for _a, _b in _hedges:
        _hout.setdefault(_a, []).append(_b)

    def _hclosure(start):
        """Every module reachable from `start` over that graph, `start` included."""
        seen, todo = set(), [start]
        while todo:
            node = todo.pop()
            if node in seen:
                continue
            seen.add(node)
            todo.extend(_hout.get(node, ()))
        return seen

    # A ROOT A HOOK RUNS AS A PROCESS ON ONE RARE EDIT is off the per-edit path
    # by what it is run for, which no walk of names can read, so it is named
    # here with that reason - and held both ways: a row whose root the walk no
    # longer finds is stale.
    _hook_rare_roots = {
        "audit-task": "run by require-plan as a process only at a writer "
                      "session's edit its task does not cover, for the "
                      "in-session widen; no other edit starts it"}
    _hook_rare_stale = sorted(r for r in _hook_rare_roots if r not in _hook_roots)
    _hreach = set()
    for _hroot in sorted(_hook_roots):
        _hreach |= _hclosure(_hroot)
    # Per root as well as unioned, so a failure names the hook-path module that
    # grew the edge rather than only saying that one did.
    _hculprits = sorted(r for r in _hook_roots if "_manifest_vocab" in _hclosure(r)
                        and r not in _hook_rare_roots)
    check("mv37 ...and the premise point 3 of that comment rests on - that nothing "
          "on the per-tool-call hook path reaches this module, so deriving the "
          "vocabulary would cost the validator and the panel rather than every edit "
          "- is WALKED rather than believed: of the hook files, hooks.json has %d on "
          "a per-tool-call event and leaves out %s, registered on no such event; the "
          "%d scripts/ modules the walked files runtime-load by basename reach %d "
          "modules between them, `_output` among them so the walk is known to have "
          "followed an edge, and %s reaches this one. `usage_ledger` sits at layer "
          "3, so an import from there would be legal and strictly downward - no "
          "layer rule can close that hole, which is why this case exists"
          % (len(_hook_on_path), _hook_left_out, len(_hook_roots), len(_hreach),
             _hculprits or "none of them"),
          bool(_hook_roots) and bool(_hook_on_path) and not _hook_unread
          and not _hook_unparsed and not _hbroken
          and "_output" in _hreach and not _hculprits and not _hook_rare_stale,
          repr((sorted(_hook_roots), _hook_rare_stale, _hook_on_path,
                _hook_left_out, _hook_unread,
                _hook_unparsed, _hbroken, sorted(_hreach))))

    # --- testEvidence, the pointer both levels may carry --------------------------
    # A CACHE and not a source of truth: the run itself lives in the append-only
    # evidence ledger beside the manifest, so this block is disposable and an ABSENT
    # one means "no evidence recorded" rather than "failed". Nothing in this tree
    # writes one yet, which is precisely why the declaration is worth a case - a key
    # added to the schema and not to the set, or the other way round, is silent
    # until somebody reads a warning about a real key.
    _te_schema = _help.load_schema("manifest")
    _te_def = (_te_schema.get("$defs") or {}).get("testEvidence") or {}
    _te_props = _te_def.get("properties") or {}
    _te_phase_lv = set(_levels.get("KNOWN_PHASE") or ())
    _te_task_lv = set(_levels.get("KNOWN_TASK") or ())
    check("mv38 `testEvidence` is declared by audit-plan.schema.json at the phase "
          "level AND at the task level, and held by KNOWN_PHASE AND KNOWN_TASK - "
          "asserted positively, because mv18's silence is what BOTH sides missing "
          "the key looks like, and because a key excused by OFF_SCHEMA would read "
          "the same from there: %r" % (sorted(_te_props),),
          "testEvidence" in _te_phase_lv and "testEvidence" in _te_task_lv
          and "testEvidence" in M.KNOWN_PHASE and "testEvidence" in M.KNOWN_TASK
          and "testEvidence" not in (M.OFF_SCHEMA.get("KNOWN_PHASE") or {})
          and "testEvidence" not in (M.OFF_SCHEMA.get("KNOWN_TASK") or {}),
          repr((sorted(_te_phase_lv), sorted(_te_task_lv))))
    # Red-first in BOTH directions, on COPIES - the shipped sets and the shipped
    # schema are untouched, so the tree is never one exception away from carrying
    # the mutation. This is the case that fails if mv18 has stopped reaching this
    # key rather than agreeing about it.
    _te_sets = dict(_help_lints.vocab_sets(M))
    _te_sets["KNOWN_TASK"] = set(M.KNOWN_TASK) - {"testEvidence"}
    _te_dropped = _help_lints.vocab_drift(_levels, _te_sets, M.SCHEMA_ANCHORS,
                                    M.OFF_SCHEMA)
    _te_lv = dict(_levels)
    _te_lv["KNOWN_PHASE"] = _te_phase_lv - {"testEvidence"}
    _te_undeclared = _help_lints.vocab_drift(_te_lv, _help_lints.vocab_sets(M),
                                       M.SCHEMA_ANCHORS, M.OFF_SCHEMA)
    check("mv39 ...and both directions of that agreement really land: dropping the "
          "key from a copy of KNOWN_TASK names `phases[].tasks[].testEvidence`, and "
          "a copy of the schema levels that stops declaring it at `phases[]` names "
          "the set still holding it. Whole problem lists rather than 'at least "
          "one', so a mutation that also broke something else cannot pass for this",
          [p for _n, p in _te_dropped] ==
          ["phases[].tasks[].testEvidence is in the schema and not in the set - "
           "add it, or the typo-catcher warns about a real key"]
          and [p for _n, p in _te_undeclared] ==
          ["'testEvidence' is in the set and not in the schema - add it to the "
           "schema, or to OFF_SCHEMA with the reason it is accepted anyway"],
          repr((_te_dropped, _te_undeclared)))
    # The `status` vocabulary is the SCHEMA's alone. There is no tuple for it on
    # this module and no `_unknown_keys()` call that could read one, which is this
    # module's own KNOWN_CLAIM argument one nesting level over: a set here would be
    # anchored, drift-checked and green while a wrong word stayed exactly as
    # accepted. So ajv over this document is what refuses `status: "green"`, and
    # this case is what keeps the list it refuses against honest.
    _te_enum = list(((_te_props.get("status") or {}).get("enum")) or [])
    _te_near = [v for v in ("green", "red", "fail", "failure", "error", "skipped",
                            "no_checks", "empty gate", "Passed", "timedout")
                if v in _te_enum]
    check("mv40 the `status` enum is exactly the words a run may report, and no "
          "near-miss spelling is among them - %r, with %r of the near-misses "
          "accepted. The enum is the ONLY thing that refuses a wrong word here "
          "(nothing under scripts/ reads a vocabulary at this level), so an unknown "
          "status is reported by ajv over audit-plan.schema.json and by nothing "
          "else; COMPATIBILITY.md leaves the list open, so a consumer switching on "
          "it still owes a default arm" % (_te_enum, _te_near),
          sorted(_te_enum) == sorted(("passed", "failed", "gate-mutated",
                                      "no-checks", "timed-out", "cancelled",
                                      "could-not-run", "empty-gate"))
          and _te_near == []
          # ...and the description SAYS what each word means, which is the only
          # thing standing between this enum and a consumer who guesses. The gap
          # between a word the runner could produce and a word the schema
          # declared is exactly how that happens, so a member with no sentence
          # about it is half an addition.
          and all(("'%s'" % w) in str((_te_props.get("status") or {})
                                      .get("description") or "")
                  for w in _te_enum))
    check("mv41 the block is PERMISSIVE inside and whole-or-absent outside - "
          "additionalProperties %r is this document's stated policy at every object "
          "level, so an unrecognised key INSIDE a block is accepted rather than "
          "refused: the schema ships with the plugin and an older copy of it must "
          "keep accepting a manifest a newer one wrote. `required` %r is the other "
          "half - a block pointing at no run, caching no verdict or carrying no "
          "date is worse than the absence, and the absence is always available "
          "because deleting the block is safe. `type` is %r and not nullable, "
          "because two spellings of 'no evidence recorded' would be two answers"
          % (_te_def.get("additionalProperties"), _te_def.get("required"),
             _te_def.get("type")),
          _te_def.get("additionalProperties") is True
          and sorted(_te_def.get("required") or ()) == ["at", "runId", "status"]
          and _te_def.get("type") == "object")
    # The descriptions are the only thing standing between a cache and a reader who
    # trusts it, so the load-bearing half of each is pinned rather than left to a
    # tidy-up. Not the wording - the claims.
    _te_body = str(_te_def.get("description") or "").lower()
    _te_runid = str((_te_props.get("runId") or {}).get("description") or "").lower()
    _te_says = [w for w in ("ledger", "deleting it is always safe",
                            "absent means 'no evidence recorded'", "attempt",
                            "count")
                if w not in _te_body]
    _te_blank = sorted(k for k, v in _te_props.items()
                       if not str((v or {}).get("description") or "").strip())
    check("mv42 ...and the schema SAYS all of that where a consumer will read it: "
          "the block's own description names the ledger it caches, that deleting it "
          "is always safe, that an absent one is 'no evidence recorded' rather than "
          "a failure, and that `attempt` and a run count were cut on purpose - "
          "while `runId` says it is opaque, which is what stops somebody parsing a "
          "date out of it. Missing claims: %r; undescribed properties: %r"
          % (_te_says, _te_blank),
          _te_says == [] and _te_blank == [] and "opaque" in _te_runid)


    # --- evidenceSince, the boundary the plan states about itself -----------------
    # WHEN THIS PLAN COULD FIRST HAVE RECORDED A RUN AT ALL. It is one of TWO
    # independent sources - the other is the earliest row in the evidence ledger -
    # and the boundary is the EARLIER of them, because excused work is BEFORE the
    # boundary and a later one widens the excuse. Declared here for mv38's reason:
    # a key added to the schema and not to the set (or the reverse) is silent until
    # somebody reads a did-you-mean about a real key.
    _es_props = ((_te_schema.get("$defs") or {}).get("meta")
                 or {}).get("properties") or {}
    _es_def = _es_props.get("evidenceSince") or {}
    _es_meta_lv = set(_levels.get("KNOWN_META") or ())
    check("mv43 `evidenceSince` is declared by audit-plan.schema.json at `meta` "
          "AND held by KNOWN_META, asserted positively - mv18's silence is what "
          "BOTH sides missing the key looks like, and a key excused by OFF_SCHEMA "
          "would read the same from there: %r" % (sorted(_es_def.get("properties") or {}),),
          "evidenceSince" in _es_meta_lv and "evidenceSince" in M.KNOWN_META
          and "evidenceSince" not in (M.OFF_SCHEMA.get("KNOWN_META") or {}),
          repr(sorted(_es_meta_lv)))
    # Red-first in BOTH directions, on COPIES - the shipped set and the shipped
    # schema are untouched, so the tree is never one exception away from carrying
    # the mutation.
    _es_sets = dict(_help_lints.vocab_sets(M))
    _es_sets["KNOWN_META"] = set(M.KNOWN_META) - {"evidenceSince"}
    _es_dropped = _help_lints.vocab_drift(_levels, _es_sets, M.SCHEMA_ANCHORS,
                                    M.OFF_SCHEMA)
    _es_lv = dict(_levels)
    _es_lv["KNOWN_META"] = _es_meta_lv - {"evidenceSince"}
    _es_undeclared = _help_lints.vocab_drift(_es_lv, _help_lints.vocab_sets(M),
                                       M.SCHEMA_ANCHORS, M.OFF_SCHEMA)
    check("mv44 ...and both directions of that agreement really land: dropping "
          "the key from a copy of KNOWN_META names `meta.evidenceSince`, and a "
          "copy of the schema levels that stops declaring it names the set still "
          "holding it. Whole problem lists rather than 'at least one', so a "
          "mutation that also broke something else cannot pass for this",
          [p for _n, p in _es_dropped] ==
          ["meta.evidenceSince is in the schema and not in the set - "
           "add it, or the typo-catcher warns about a real key"]
          and [p for _n, p in _es_undeclared] ==
          ["'evidenceSince' is in the set and not in the schema - add it to the "
           "schema, or to OFF_SCHEMA with the reason it is accepted anyway"],
          repr((_es_dropped, _es_undeclared)))
    # The claims, not the wording. Each of these is a way a reader could go wrong
    # about a block whose whole job is to EXCUSE finished work from a gate.
    _es_body = str(_es_def.get("description") or "").lower()
    _es_says = [w for w in ("ledger", "earlier", "written once",
                            "absent means", "recorder")
                if w not in _es_body]
    _es_blank = sorted(k for k, v in (_es_def.get("properties") or {}).items()
                       if not str((v or {}).get("description") or "").strip())
    _es_runid = str(((_es_def.get("properties") or {}).get("runId")
                     or {}).get("description") or "").lower()
    check("mv45 the schema SAYS what a consumer has to know: that this block is "
          "one of two sources and the EARLIER wins, that absent means 'nothing "
          "here says when recording began' rather than the epoch, that the "
          "recorder writes it once - and that `runId` is opaque, which is what "
          "stops somebody parsing a date out of it instead of reading `at`. "
          "`required` is %r: `at` because a block dating nothing excuses "
          "nothing, `basis` because a claim that excuses finished work with no "
          "basis is the shape this document exists to refuse - and `runId` is "
          "NOT required, because a ledger row naming no run still dates a "
          "boundary. Missing claims: %r; undescribed properties: %r"
          % (_es_def.get("required"), _es_says, _es_blank),
          _es_says == [] and _es_blank == [] and "opaque" in _es_runid
          and sorted(_es_def.get("required") or ()) == ["at", "basis"]
          and _es_def.get("additionalProperties") is True
          and _es_def.get("type") == "object")

    # --- segments: the fold over STATUS ------------------------------------
    # Asked of STATUS itself rather than of a written-out list, so a word added
    # to the vocabulary cannot land in a segment nobody chose for it: an
    # unclassified member would leave `_unfiled` non-empty and fail here on the
    # day it is added, which is the only day the choice is cheap.
    _seg_map = dict((s, M.segment_of(s)) for s in M.STATUS)
    _unfiled = sorted(s for s, seg in _seg_map.items() if seg not in M.SEGMENTS)
    check("mv46 `segment_of` folds EVERY member of STATUS into a segment, the "
          "two terminal words into `archived` and the two live ones into "
          "`active` - and an unknown word into `pending` rather than into a "
          "segment of its own, because a status this build does not recognise "
          "is work the validator is about to flag and hiding it is the one "
          "outcome that helps nobody. STATUS -> segment: %r; unfiled: %r"
          % (_seg_map, _unfiled),
          _unfiled == []
          and _seg_map["done"] == "archived" and _seg_map["cancelled"] == "archived"
          and _seg_map["in_progress"] == "active" and _seg_map["blocked"] == "active"
          and _seg_map["pending"] == "pending"
          and M.segment_of("weird") == "pending" and M.segment_of(None) == "pending")

    # VIEW_SEGS is the reader-facing half, and the case that matters is the one
    # that bit the report first: `active` is active AND pending, because both are
    # work nobody has finished, and a view that meant only `active` would open on
    # an empty table for every plan whose work has not been started yet.
    _view_union = set()
    for _segs in M.VIEW_SEGS.values():
        _view_union |= set(_segs)
    check("mv47 `VIEW_SEGS` reaches every segment - a segment no view names is "
          "a segment no reader can ask for - and `active` means active AND "
          "pending. VIEW_SEGS=%r, union=%r vs SEGMENTS=%r"
          % (M.VIEW_SEGS, sorted(_view_union), M.SEGMENTS),
          _view_union == set(M.SEGMENTS)
          and M.VIEW_SEGS["active"] == ("active", "pending")
          and M.VIEW_SEGS["archived"] == ("archived",)
          and M.VIEW_SEGS["all"] == M.SEGMENTS)

    # --- the phase-gate default and 'runs no suite' words --------------------
    check("mv48 `gate-only-no-suite` and `failing-from-run` are in GATE_BASIS - "
          "a word `phase_gate_suite_gap` and a future ledger-backed derivation "
          "write that the validator's vocabulary does not know is a basis "
          "nothing can grade: %r" % (sorted(M.GATE_BASIS),),
          "gate-only-no-suite" in M.GATE_BASIS
          and "failing-from-run" in M.GATE_BASIS)
    check("mv49 ...and `gate-only-no-suite` is an ANSWER rather than an "
          "unnarrowed default, the same standing `phase-no-spelling` has: a "
          "phase gate that runs no suite has nothing path-scoped to narrow "
          "FROM, so carrying it verbatim is not the thing the wide-gate "
          "warning exists to catch: %r" % (sorted(M.GATE_BASIS_ANSWERED),),
          "gate-only-no-suite" in M.GATE_BASIS_ANSWERED
          # `failing-from-run` is NOT an answer - it is written
          # `failing-from-run:<runId>` and a reader compares the word before
          # the colon, so the bare word never appears as a task's own
          # `gateBasis` value and has no business in the ANSWERED set.
          and "failing-from-run" not in M.GATE_BASIS_ANSWERED)

    check("mv49b `files-no-suite` is a GATE_BASIS word and an ANSWER: a fix task "
          "whose files hold no suite carries the phase's gate because there is "
          "no suite to point a runner at, so narrowing to its files is exactly "
          "what the wide-gate warning must not advise; the neighbour `phase-no-"
          "paths` (no file named) is neither silenced nor dropped: %r"
          % (sorted(M.GATE_BASIS_ANSWERED),),
          "files-no-suite" in M.GATE_BASIS
          and "files-no-suite" in M.GATE_BASIS_ANSWERED
          and "phase-no-paths" in M.GATE_BASIS
          and "phase-no-paths" not in M.GATE_BASIS_ANSWERED)

    # --- P79.1: the derived sign-off gate's vocabulary -----------------------
    check("mv50 `coupling` is a KNOWN_META key and `testGateBasis` and "
          "`testGateDerived` are KNOWN_PHASE keys - the typo-catcher's whole "
          "involvement with the three new fields: %r"
          % ({"coupling in KNOWN_META": "coupling" in M.KNOWN_META,
              "testGateBasis in KNOWN_PHASE": "testGateBasis" in M.KNOWN_PHASE,
              "testGateDerived in KNOWN_PHASE":
                  "testGateDerived" in M.KNOWN_PHASE},),
          "coupling" in M.KNOWN_META
          and "testGateBasis" in M.KNOWN_PHASE
          and "testGateDerived" in M.KNOWN_PHASE)
    check("mv51 `derived` and `derived-empty` are `PHASE_GATE_BASIS` words - "
          "the phase-level twin of `GATE_BASIS`, kept SEPARATE so a task can "
          "never claim a derivation only a phase goes through: %r"
          % (sorted(getattr(M, "PHASE_GATE_BASIS", ())),),
          "derived" in getattr(M, "PHASE_GATE_BASIS", ())
          and "derived-empty" in getattr(M, "PHASE_GATE_BASIS", ())
          and "wide: importers resolved to the full suite"
              in getattr(M, "PHASE_GATE_BASIS", ()))
    check("mv52 ...and neither phase-only word leaked into the TASK vocabulary "
          "- `GATE_BASIS` is what `audit-task.py` writes to a task's own "
          "`tests.gateBasis`, and a phase word appearing there would let a "
          "task claim a derivation no task ever runs through",
          "derived" not in M.GATE_BASIS and "derived-empty" not in M.GATE_BASIS)

    # --- the third place: VERIFIED and the full-gate status words ------------
    # THE REPRO: before this word existed, status/report/panel had no shared
    # answer for what "tests passed" means AT EACH of the three places a gate
    # can mean that - a task's own gate, a phase's sign-off gate, a full run.
    check("mv53 `VERIFIED` is exactly ('task', 'sign-off', 'whole'), in that "
          "order - the three places a change passes through, and the word a "
          "surface renders for each one rather than the un-placed 'all tests "
          "passed': %r" % (getattr(M, "VERIFIED", None),),
          getattr(M, "VERIFIED", None) == ("task", "sign-off", "whole"))
    check("mv54 the full-status vocabulary is the four named constants - "
          "WHOLE, PROVISIONAL, UNKNOWN, NOT_DECLARED - and `FULL_STATUS` "
          "holds all four in one tuple so a reader iterating the vocabulary "
          "and one comparing a single value cannot disagree: %r"
          % (getattr(M, "FULL_STATUS", None),),
          getattr(M, "FULL_STATUS_WHOLE", None) == "whole"
          and getattr(M, "FULL_STATUS_PROVISIONAL", None) == "provisional"
          and getattr(M, "FULL_STATUS_UNKNOWN", None) == "unknown"
          and getattr(M, "FULL_STATUS_NOT_DECLARED", None) == "not_declared"
          and getattr(M, "FULL_STATUS", None) ==
          ("whole", "provisional", "unknown", "not_declared"))
    check("mv55 `fullGate` is a KNOWN_META key and `mergedHead` is a "
          "KNOWN_PHASE key - the typo-catcher's whole involvement with the "
          "two new fields: %r"
          % ({"fullGate in KNOWN_META": "fullGate" in M.KNOWN_META,
              "mergedHead in KNOWN_PHASE": "mergedHead" in M.KNOWN_PHASE},),
          "fullGate" in M.KNOWN_META and "mergedHead" in M.KNOWN_PHASE)

    # `fullGate`/`mergedHead` are declared by the schema at `meta`/`phases[]`
    # AND held by KNOWN_META/KNOWN_PHASE - asserted positively for mv18's
    # reason: a key excused by OFF_SCHEMA would read the same as one nobody
    # added, from that check alone.
    _fg_schema = _help.load_schema("manifest")
    _fg_meta_props = ((_fg_schema.get("$defs") or {}).get("meta")
                      or {}).get("properties") or {}
    _fg_phase_props = ((_fg_schema.get("$defs") or {}).get("phase")
                       or {}).get("properties") or {}
    check("mv56 both fields are declared by the schema at the anchors "
          "KNOWN_META/KNOWN_PHASE answer to, and neither is in OFF_SCHEMA: %r"
          % ({"fullGate in schema meta": "fullGate" in _fg_meta_props,
              "mergedHead in schema phase": "mergedHead" in _fg_phase_props},),
          "fullGate" in _fg_meta_props and "mergedHead" in _fg_phase_props
          and "fullGate" not in (M.OFF_SCHEMA.get("KNOWN_META") or {})
          and "mergedHead" not in (M.OFF_SCHEMA.get("KNOWN_PHASE") or {}))
    # Red-first in BOTH directions, on COPIES - the shipped sets and the
    # shipped schema are untouched, so the tree is never one exception away
    # from carrying the mutation.
    _fg_sets = dict(_help_lints.vocab_sets(M))
    _fg_sets["KNOWN_META"] = set(M.KNOWN_META) - {"fullGate"}
    _fg_sets["KNOWN_PHASE"] = set(M.KNOWN_PHASE) - {"mergedHead"}
    _fg_dropped = _help_lints.vocab_drift(_levels, _fg_sets, M.SCHEMA_ANCHORS,
                                    M.OFF_SCHEMA)
    check("mv57 ...and dropping either key from a copy of its set names "
          "exactly that field - `meta.fullGate` and `phases[].mergedHead` - "
          "and nothing else: %r" % (_fg_dropped,),
          sorted(p for _n, p in _fg_dropped) ==
          sorted(["meta.fullGate is in the schema and not in the set - "
                  "add it, or the typo-catcher warns about a real key",
                  "phases[].mergedHead is in the schema and not in the set - "
                  "add it, or the typo-catcher warns about a real key"]))

    # A phase key the schema declares is in KNOWN_PHASE, and the twin without
    # the declaration is quiet: a key the schema does not declare stays out.
    _st_declared = "stageTiming" in _fg_phase_props
    check("mv75 `stageTiming` is declared on the schema's phase and is a "
          "KNOWN_PHASE key, so the typo-catcher does not warn about it: %r"
          % ({"in schema phase": _st_declared,
              "in KNOWN_PHASE": "stageTiming" in M.KNOWN_PHASE},),
          _st_declared and "stageTiming" in M.KNOWN_PHASE)
    check("mv76 ...and a key the schema does not declare on a phase stays "
          "out of KNOWN_PHASE: %r" % ("stageTimings" in _fg_phase_props,),
          "stageTimings" not in _fg_phase_props
          and "stageTimings" not in M.KNOWN_PHASE)

    # --- meta.muted: the key, and the one reading of its `until` ---------------
    _mu_meta = ((_fg_schema.get("$defs") or {}).get("meta")
                or {}).get("properties") or {}
    _mu_coupling = ((((_mu_meta.get("coupling") or {}).get("items") or {})
                     .get("properties")) or {})
    check("mv58 `muted` is a KNOWN_META key the schema declares at `meta` and "
          "OFF_SCHEMA does not excuse, and `coupling[].lastCaught` is declared "
          "beside `learnedAt`: %r"
          % ({"muted in KNOWN_META": "muted" in M.KNOWN_META,
              "muted in schema meta": "muted" in _mu_meta,
              "lastCaught in coupling items": "lastCaught" in _mu_coupling},),
          "muted" in M.KNOWN_META and "muted" in _mu_meta
          and "muted" not in (M.OFF_SCHEMA.get("KNOWN_META") or {})
          and "lastCaught" in _mu_coupling)
    _mu_day = datetime.date(2026, 9, 27)
    _mu_reads = [(v, M.mute_until(v)) for v in
                 ("2026-09-27", "2026-02-30", "27.09.2026", "2026-9-27",
                  "2026-09-27T00:00:00Z", 20260927, None, "")]
    check("mv59 `mute_until` reads exactly a real YYYY-MM-DD day and answers "
          "None for an impossible day, another spelling, a timestamp, a "
          "non-string and an empty value - never a guessed date: %r"
          % (_mu_reads,),
          _mu_reads[0][1] == _mu_day
          and all(d is None for _v, d in _mu_reads[1:]))
    _mu_grades = [M.mute_expired(_mu_day + datetime.timedelta(days=k), _mu_day)
                  for k in (-1, 0, 1)]
    check("mv60 `until` is INCLUSIVE: a mute until yesterday is expired, one "
          "until today or tomorrow still holds - the boundary the validator "
          "and the runner must share: %r" % (_mu_grades,),
          _mu_grades == [True, False, False])

    # `mute_today()` is UTC, told apart from a local-clock read by running it
    # under two zones a day apart: at any hour at least one of them has a local
    # date that differs from the UTC date, so a local read fails one of them.
    # The process zone can only be moved where `time.tzset` exists - windows
    # CPython has none, and there the zone loop below would run nothing and the
    # check read an empty result as a failure. So it is a graded skip there, and
    # mv61b carries the same proof on every platform through a fake clock.
    _mu_zones = {}
    if hasattr(time, "tzset"):
        _saved_tz = os.environ.get("TZ")
        try:
            for _zone in ("Etc/GMT-14", "Etc/GMT+12"):
                os.environ["TZ"] = _zone
                time.tzset()
                _before = datetime.datetime.now(datetime.timezone.utc).date()
                _got = M.mute_today()
                _after = datetime.datetime.now(datetime.timezone.utc).date()
                _mu_zones[_zone] = (_got in (_before, _after),
                                    str(_got), str(datetime.date.today()))
        finally:
            if _saved_tz is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = _saved_tz
            time.tzset()
        check("mv61 `mute_today()` answers the UTC day under a zone fourteen "
              "hours ahead and one twelve hours behind - the clock the ledger "
              "stamps, not the local one: %r" % (_mu_zones,),
              len(_mu_zones) == 2 and all(v[0] for v in _mu_zones.values()))
    else:
        _harness.skip(check, "mv61 `mute_today()` under two real process zones",
                      "time.tzset is absent, so the process zone cannot be "
                      "moved", not hasattr(time, "tzset"))
    # A FAKE CLOCK standing in for the module's `datetime`: the UTC moment is
    # early on one day while every local read - `now()` with no zone,
    # `date.today()` - answers the day before, so a local read and a UTC read
    # name different days whatever the machine's zone and whatever the hour.
    _mu_utc = datetime.datetime(2026, 3, 2, 1, 30, tzinfo=datetime.timezone.utc)
    _mu_local = datetime.datetime(2026, 3, 1, 20, 30)

    def _mu_now(tz=None):
        return _mu_local if tz is None else _mu_utc.astimezone(tz)

    _mu_fake = types.SimpleNamespace(
        datetime=types.SimpleNamespace(
            now=_mu_now, utcnow=lambda: _mu_utc.replace(tzinfo=None)),
        date=types.SimpleNamespace(today=lambda: _mu_local.date()),
        timezone=datetime.timezone, timedelta=datetime.timedelta)
    _mu_real_dt = M.datetime
    try:
        M.datetime = _mu_fake
        _mu_faked = M.mute_today()
    except Exception as exc:
        _mu_faked = "raised: %r" % (exc,)
    finally:
        M.datetime = _mu_real_dt
    check("mv61b `mute_today()` answers the UTC day when the clock's local day "
          "is the day before - a fake clock, so this runs on every platform: "
          "%r" % (_mu_faked,), _mu_faked == datetime.date(2026, 3, 2))
    # ...and `_check_muted` asks it when no day is pinned, rather than reading a
    # clock of its own. Proved by answering for it: with `mute_today` standing in
    # for a day far past a far-future `until`, only a fallback that CALLS it can
    # see the mute as expired.
    _mu_saved = M.mute_today
    try:
        M.mute_today = lambda: datetime.date(3000, 1, 1)
        _mu_fb = _rules._check_muted(
            {"meta": {"muted": [{"test": "e2e/a.spec.ts", "reason": "r",
                                 "owner": "o", "until": "2999-12-31",
                                 "bugId": "BUG-1"}]},
             "bugs": [{"id": "BUG-1"}]},
            {"bug_ids": ["BUG-1"]})
    finally:
        M.mute_today = _mu_saved
    check("mv62 `_check_muted` with no `today` takes the day from "
          "`mute_today()` - the one clock the runner imports too: %r"
          % ([_output.finding_code(x) for x in _mu_fb[1]],),
          _mu_fb[0] == [] and [_output.finding_code(x) for x in _mu_fb[1]]
          == ["rules.muted.expired"])

    # --- the review-only rule lives here, at the floor, ONCE -----------------
    # `_evidence_io` reads it to strip review-only entries from the full gate
    # and is a layer-mate of `_manifest_phases`, so the rule has to sit below
    # both - and `_manifest_phases` keeps its names as the SAME objects, never
    # as a second copy that could learn a different key.
    # (name here, name in `_manifest_phases`) - the catalog tuple is not a
    # `*_KEYS` here, since that suffix on this module means a schema subset.
    names = (("REVIEW_ONLY_PREFIX", "REVIEW_ONLY_PREFIX"),
             ("REVIEW_ONLY_GATES", "REVIEW_ONLY_KEYS"),
             ("is_review_only", "is_review_only"),
             ("review_only_keys", "review_only_keys"),
             ("review_only_entry", "review_only_entry"))
    here = [n for n, _p in names if hasattr(M, n)]
    same = [n for n, p in names
            if hasattr(M, n) and getattr(_phases, p, None) is getattr(M, n)]
    check("mv63 RED-FIRST: the review-only rule is defined here and "
          "_manifest_phases re-exports the same objects: here=%r same=%r"
          % (here, same),
          here == [n for n, _p in names] and same == [n for n, _p in names])
    ro_keys = getattr(M, "review_only_keys", lambda b: "missing")
    check("mv64 `review_only_keys` names the catalog key whatever its value "
          "and any key whose value declares itself review-only, in "
          "buildCommands order: %r"
          % (ro_keys({"a": "true", "claimsMatchCode": "echo x",
                      "b": " Review-Only: read"}),),
          ro_keys({"a": "true", "claimsMatchCode": "echo x",
                   "b": " Review-Only: read"}) == ["claimsMatchCode", "b"])

    # --- a sign-off step is the second category of key that is no gate command --
    # Held beside the review-only one, so the question "which `buildCommands`
    # keys are never gate steps" has one home and the readers of it cannot
    # learn different answers.
    so_names = (("LINT_PROBE_KEY", "LINT_PROBE_KEY"),
                ("SIGNOFF_ONLY_GATES", "SIGNOFF_ONLY_KEYS"),
                ("signoff_only_keys", "signoff_only_keys"),
                ("signoff_only_entry", "signoff_only_entry"))
    so_here = [n for n, _p in so_names if hasattr(M, n)]
    so_same = [n for n, p in so_names
               if hasattr(M, n) and getattr(_phases, p, None) is getattr(M, n)]
    check("mv65 RED-FIRST: the sign-off-only rule is defined here, the lint "
          "probe key is its first member, and _manifest_phases re-exports the "
          "same objects: here=%r same=%r" % (so_here, so_same),
          so_here == [n for n, _p in so_names]
          and so_same == [n for n, _p in so_names]
          and M.LINT_PROBE_KEY == "lintProbe"
          and M.LINT_PROBE_KEY in M.SIGNOFF_ONLY_GATES)
    so_keys = getattr(M, "signoff_only_keys", lambda b: "missing")
    so_entry = getattr(M, "signoff_only_entry", lambda e: "missing")
    check("mv66 `signoff_only_keys` names the catalog key in buildCommands "
          "order whatever its value says and nothing else - not an ordinary "
          "key, not a review-only one; a non-object reads as none; and the "
          "two catalogs share no key, so a key is never both: %r"
          % (so_keys({"a": "true", "lintProbe": "x", "b": "review-only: r"}),),
          so_keys({"a": "true", "lintProbe": "x", "b": "review-only: r"})
          == ["lintProbe"]
          and so_keys(None) == [] and so_keys(["lintProbe"]) == []
          and so_entry("lintProbe") is True and so_entry("lint") is False
          and so_entry(None) is False and so_entry("") is False
          and not (set(getattr(M, "SIGNOFF_ONLY_GATES", ("?",)))
                   & set(M.REVIEW_ONLY_GATES)))

    # `files-no-suite` is any task's word since the `files` arm stopped being
    # a fix task's alone: every task with no `tests.add` points its gate only
    # at the paths its spelling takes. Each place that defines the word is
    # read sentence by sentence, and a sentence naming the word may not scope
    # it to a fix task. The comment here is read as prose, `#` stripped.
    def _prose(path, comment=False):
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        if comment:
            lines = [ln.strip().lstrip("#") for ln in lines]
        return " ".join(ln.strip() for ln in lines)

    with open(os.path.join(_output.PLUGIN_ROOT, "schema",
                           "audit-plan.schema.json"), encoding="utf-8") as fh:
        _schema_basis = json.load(fh)["$defs"]["tests"]["properties"][
            "gateBasis"]["description"]
    _basis_texts = {
        "_manifest_vocab.py": _prose(M.__file__, comment=True),
        "schema gateBasis": _schema_basis,
        "commands/init.md": _prose(os.path.join(_output.PLUGIN_ROOT,
                                                "commands", "init.md")),
        "reference/verbs-in-full.md": _prose(os.path.join(
            _output.PLUGIN_ROOT, "reference", "verbs-in-full.md")),
    }
    _scoped = dict(
        (name, [s for s in re.split(r"(?<=[.!?])\s+", text)
                if "files-no-suite" in s and "fix task" in s.lower()])
        for name, text in _basis_texts.items())
    _naming = dict((name, sum(1 for s in re.split(r"(?<=[.!?])\s+", text)
                              if "files-no-suite" in s))
                   for name, text in _basis_texts.items())
    check("mv67 no place defining `files-no-suite` calls it a fix task's word "
          "- the files arm narrows every task the same way - and each still "
          "names it: %r" % ((_scoped, _naming),),
          all(not hits for hits in _scoped.values())
          and all(_naming.values()))

    # THROUGH THE VALIDATOR, not the set: what the recorder writes onto a plan
    # must read as a real key where a user meets the warning. The misspelt twin
    # is the second direction - the walk reached the unknown-key check at both
    # levels, so a quiet first half is the set answering and not a skipped walk.
    def _lr_plan(key):
        record = {"runId": "r1", "status": "passed", "at": "2026-01-01T00:00:00Z",
                  "steps": [{"name": "test", "exit": 0, "ran": 1,
                             "outcome": "passed"}]}
        pointer = {"runId": "r1", "status": "passed", "at": "2026-01-01T00:00:00Z"}
        task = {"id": "P1.1", "title": "t", "status": "pending",
                "files": ["src/a.ts"], "testEvidence": pointer, key: record}
        phase = {"id": "P1", "title": "p", "status": "pending",
                 "testGate": ["test"], "tasks": [task],
                 "testEvidence": pointer, key: record}
        return {"meta": {"version": 2, "buildCommands": {"test": "true"}},
                "phases": [phase], "fileIndex": {"src/a.ts": ["P1.1"]},
                "bugs": []}
    _lr_f, _lr_w = _rules.validate(_lr_plan("lastRun"))
    _lr_tf, _lr_tw = _rules.validate(_lr_plan("lastRuns"))
    _lr_said = [x for x in _lr_w + _lr_f if "lastRun" in x]
    _lr_typo = [x for x in _lr_tw if "unknown key 'lastRuns'" in x]
    check("mv68 a plan carrying the recorder's `lastRun` on a task and on its "
          "phase validates with no finding and no warning naming the key, while "
          "the same plan with the key misspelt is warned about at both levels: "
          "said=%r typo=%r findings=%r" % (_lr_said, _lr_typo, _lr_f),
          _lr_f == [] and _lr_said == [] and len(_lr_typo) == 2
          and any("phase P1" in x for x in _lr_typo)
          and any("task P1.1" in x for x in _lr_typo))

    # --- the pre-gate key: a name a plan chooses under buildCommands ---
    # `meta.buildCommands.preGate` is the project's fast must-pass check. It
    # lives in the one free-form map a plan already has, so the plan schema
    # (strings only) and `/audit:task build-command` already carry it; what
    # this module adds is the one reader every later consumer asks.
    pg_cmd = getattr(M, "pre_gate_command", lambda b: ("missing", "missing"))
    check("mv69 the pre-gate key is spelled `preGate`, and a buildCommands "
          "holding a command under it answers that command with no problem: %r"
          % (pg_cmd({"preGate": "python3 -m pytest -x tests/fast"}),),
          getattr(M, "PRE_GATE_KEY", None) == "preGate"
          and pg_cmd({"preGate": "python3 -m pytest -x tests/fast"})
          == ("python3 -m pytest -x tests/fast", None))
    # THE ALLOW TWIN of mv71: every shape that declares no pre-gate answers
    # `(None, None)` - an absent key is not a malformed one, and a near-miss
    # spelling is an ordinary key, not the pre-gate under a typo. Over-fire
    # mutation: matching the key case-insensitively, or on any `pre*` name,
    # reads `pregate` below as the project's must-pass check.
    pg_none = [pg_cmd(b) for b in (
        {}, {"test": "true"}, {"pregate": "true"}, {"pre-gate": "true"},
        {"PreGate": "true"}, {"preGateLater": "true"}, None, "preGate", ["preGate"])]
    check("mv70 a plan declaring no `preGate` - absent, a near-miss spelling, "
          "or a buildCommands that is not an object - answers (None, None), "
          "never a command and never a problem: %r" % (pg_none,),
          pg_none == [(None, None)] * 9)
    pg_bad = [pg_cmd({"preGate": v}) for v in (
        "", "   ", 5, None, ["a"], {"a": "b"}, "review-only: read the diff",
        "  Review-Only: x")]
    check("mv71 a `preGate` that is not a command to run - blank, not a string, "
          "or a `review-only:` read - answers no command and a problem naming "
          "the key, so the brief says it is unusable instead of listing "
          "nothing as if none were declared: %r" % (pg_bad,),
          all(c is None and isinstance(p, str) and "preGate" in p
              for c, p in pg_bad) and len(pg_bad) == 8
          and len(set(p for _c, p in pg_bad)) >= 3)
    pg_plan = {"meta": {"version": 2, "buildCommands": {"test": "true",
                                                         "preGate": "true"}},
               "phases": [], "fileIndex": {}, "bugs": []}
    pg_plan_bad = {"meta": {"version": 2, "buildCommands": {"test": "true",
                                                             "preGate": 5}},
                   "phases": [], "fileIndex": {}, "bugs": []}
    _pf, _pw = _rules.validate(pg_plan)
    _bf, _bw = _rules.validate(pg_plan_bad)
    check("mv72 through the real validator: a plan with a string `preGate` "
          "draws no finding and no warning naming it, and the same plan with a "
          "number there is refused with a finding naming the key - the schema's "
          "string rule is what keeps the reader's value a string: "
          "ok=%r bad=%r" % ((_pf, _pw), (_bf, _bw)),
          not [x for x in _pf + _pw if "preGate" in x]
          and [x for x in _bf + _bw if "preGate" in x])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__manifest_vocab.py --selftest\n")
    raise SystemExit(2)
