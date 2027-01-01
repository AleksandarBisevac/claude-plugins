#!/usr/bin/env python3
"""
The cases for `_manifest_crossrefs.py` — how one part of the manifest refers to
another.

Every function here takes the INDEX `_manifest_phases._walk_phases` returns and
answers one question about a reference. That is why the cases below build the
index by hand rather than round-tripping a document: a check that can be called
with five keys and no manifest anywhere near it is a check whose contract is
visible, and the hand-built index is what proves the contract is real rather
than a description of how `validate()` happens to call it.

The questions, and the reason each is a finding rather than a warning: an
ambiguous id makes every reference to it resolve to whichever the lookup reached
first; an unresolved `blockedBy` can never be satisfied, and neither can one
inside a cycle; a fileIndex that disagrees with a task's `files` sends the next
executor to the wrong file; a one-sided bug link is two records that each look
fine and disagree about which fix belongs to which report.

Proposals are the one place the same array carries two classes of entry.
Payload-bearing proposals have their vocabulary ENFORCED; legacy free-form ones
are tolerated, so no pre-0.33 manifest goes red — and both directions have a
case, because a rule that fires on everything is as wrong as one that never
fires.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import copy
import json
import os
import shutil
import sys
import tempfile

import _harness                                   # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _output                                     # noqa: E402  (finding_code: the rule a line carries)
import _manifest_crossrefs as M                    # noqa: E402
import _manifest_vocab as _vocab                   # noqa: E402
import _manifest_rules as _rules                   # noqa: E402
import _manifest_io as _mio                        # noqa: E402  (loads a sharded plan whole)


# --- the bug item's types, as the SAMPLES the cases feed the checker ---------
# These helpers only pick values; the verdict on each value is the checker's.
# They read the schema file directly and share nothing with the checker's own
# reader, so an error in that reader cannot be copied into what judges it.
_BUG_SCHEMA_PATH = os.path.join(_output.PLUGIN_ROOT, "schema",
                                "audit-plan.schema.json")
_TYPE_SAMPLES = {"string": "s", "integer": 7, "number": 1.5, "boolean": True,
                 "null": None, "array": [], "object": {}}
# A patterned string needs a value that satisfies the pattern; a property that
# gains a pattern without a row here fails bt0 by name rather than being skipped.
_PATTERN_SAMPLES = {"id": "BUG-1"}


def _bt_resolve(node, doc):
    while isinstance(node, dict) and "$ref" in node:
        target = doc
        for part in node["$ref"][2:].split("/"):
            target = target[part]
        node = target
    return node


def _bt_arms(node, doc):
    node = _bt_resolve(node, doc)
    arms = node.get("oneOf") or node.get("anyOf")
    if arms:
        return [a for arm in arms for a in _bt_arms(arm, doc)]
    return [node]


def _bt_samples(prop, node, doc):
    """(admitted values, refused values) for one bug property."""
    ok, types = [], set()
    for arm in _bt_arms(node, doc):
        names = arm.get("type", [])
        names = [names] if isinstance(names, str) else list(names)
        types.update(names)
        ok.extend(arm.get("enum") or [])
        for name in names:
            if name == "string" and "pattern" in arm:
                ok.append(_PATTERN_SAMPLES.get(prop, "(no sample)"))
            elif name == "array" and "items" in arm:
                item_types = _bt_resolve(arm["items"], doc).get("type")
                item_types = ([item_types] if isinstance(item_types, str)
                              else list(item_types or []))
                ok.append([_TYPE_SAMPLES[item_types[0]]] if item_types else [])
                wrong_item = [v for t, v in sorted(_TYPE_SAMPLES.items())
                              if t not in item_types and t != "null"]
                types.add("array-item-refusal:%s" % json.dumps(wrong_item[:1]))
            else:
                ok.append(_TYPE_SAMPLES[name])
    bad = [v for t, v in (("integer", 7), ("string", "s"), ("object", {}),
                          ("array", []))
           if t not in types and not (t == "integer" and "number" in types)][:1]
    if "null" not in types and not any(v is None for v in ok):
        bad.append(None)
    if any("pattern" in arm for arm in _bt_arms(node, doc)):
        bad.append("not a match")
    bad += [json.loads(t.split(":", 1)[1]) for t in sorted(types)
            if t.startswith("array-item-refusal:")]
    return ok, bad


def _bt_names(line, prop):
    return (": %s " % prop in line or ": %s[" % prop in line
            or ": %s." % prop in line or "bugs[].%s:" % prop in line
            or "'%s'" % prop in line)


def _bt_report(prop, value, **kw):
    """(findings, warnings) `_check_bugs` gives naming `prop`, for a valid bug
    with `prop` set to `value`."""
    bug = {"id": "BUG-1", "title": "t", "status": "open"}
    bug[prop] = value
    f, w = M._check_bugs({"bugs": [bug]},
                         _index(bug_list=[bug], bug_ids=[str(bug["id"])],
                                bug_by_id={str(bug["id"]): bug}), **kw)
    return ([x for x in f if _bt_names(x, prop)],
            [x for x in w if _bt_names(x, prop)])


def _bt_check(prop, value, schema=None):
    """The schema check's lines naming `prop`, on either channel."""
    f, w = _bt_report(prop, value,
                      **({"schema": schema} if schema is not None else {}))
    return [x for x in f + w if (_output.finding_code(x) or "").startswith(
        "crossrefs.bugs.schema-")]


# The walk the build-time case makes: every key of every schema node the bug
# item reaches, through $ref and every subschema position. Keyword NAMES only;
# `enum` values and `properties` names are data, not keywords.
_BW_MAPS = ("properties", "$defs", "patternProperties", "dependentSchemas")
_BW_ONE = ("items", "additionalProperties", "not", "if", "then", "else",
           "contains", "propertyNames", "unevaluatedProperties",
           "unevaluatedItems", "additionalItems")
_BW_LISTS = ("oneOf", "anyOf", "allOf", "prefixItems")


def _bw_keywords(node, doc, seen=None):
    seen = set() if seen is None else seen
    out = set()
    if not isinstance(node, dict):
        return out
    ref = node.get("$ref")
    if isinstance(ref, str) and ref not in seen:
        seen.add(ref)
        out |= _bw_keywords(_bt_resolve({"$ref": ref}, doc), doc, seen)
    for key, val in node.items():
        out.add(key)
        if key in _BW_MAPS and isinstance(val, dict):
            for sub in val.values():
                out |= _bw_keywords(sub, doc, seen)
        elif key in _BW_ONE:
            out |= _bw_keywords(val, doc, seen)
        elif key in _BW_LISTS and isinstance(val, list):
            for sub in val:
                out |= _bw_keywords(sub, doc, seen)
    return out


def _bw_unread(doc):
    """Constraint keywords the bug item reaches that the checker cannot read."""
    item = doc["properties"]["bugs"]["items"]
    return sorted(k for k in _bw_keywords(item, doc)
                  if k not in M.SCHEMA_READ and k not in M.SCHEMA_ANNOTATIONS)


def _index(**kw):
    """An index with every key `_walk_phases` produces, empty by default."""
    idx = {"phase_ids": [], "task_ids": [], "task_by_id": {}, "task_files": {},
           "bug_links": [], "bug_list": [], "bug_ids": [], "bug_by_id": {}}
    idx.update(kw)
    return idx


# --- cases --------------------------------------------------------------------
def _cases(check):
    # --- the bugs half of the index ---
    idx = M._index_bugs({"bugs": [{"id": "BUG-1", "taskId": "P0.1"},
                                  "junk", {"no": "id"}]})
    check("mc1 `_index_bugs` indexes only the entries that ARE objects with "
          "an id, and reports nothing - an index is not a check",
          idx["bug_ids"] == ["BUG-1"] and list(idx["bug_by_id"]) == ["BUG-1"]
          and len(idx["bug_list"]) == 3, idx)
    idx = M._index_bugs({"bugs": "nope"})
    check("mc2 ...and a non-list `bugs` yields an empty index rather than "
          "raising: the wrong-type diagnostic is _check_bugs' to give",
          idx["bug_list"] == [] and idx["bug_ids"] == [], idx)

    check("mc3 `_live_ids` keeps DUPLICATES and document order - phases, then "
          "tasks, then bugs - because _check_unique_ids is the thing that "
          "finds them and this must not dedupe them away",
          M._live_ids(_index(phase_ids=["P0", "P0"], task_ids=["P0.1"],
                             bug_ids=["BUG-1"]))
          == ["P0", "P0", "P0.1", "BUG-1"])

    f, w = M._check_unique_ids(_index(phase_ids=["P0"], task_ids=["P0"]))
    check("mc4 a phase and a task wearing one id is a finding: blockedBy "
          "resolves against both namespaces together, so every reference to "
          "it would be ambiguous",
          len(f) == 1 and "duplicate id: P0" in f[0] and w == [], (f, w))
    f, w = M._check_unique_ids(_index(phase_ids=["P0"], task_ids=["P0.1"]))
    check("mc5 ...and distinct ids are silent, which is the case that fails "
          "if the `seen` set is populated before the test rather than after",
          f == [] and w == [], (f, w))

    # --- references and cycles ---
    f = M._ref_findings("P0.1", "task X", "blockedBy", {"P0.1"}, "a task")
    check("mc6 a non-array reference list is reported as a wrong type rather "
          "than iterated per-character",
          len(f) == 1 and "must be an array" in f[0], f)
    f = M._ref_findings([7], "task X", "blockedBy", {"P0.1"}, "a task")
    check("mc7 ...and a non-string entry is reported rather than crashing the "
          "set-membership test", len(f) == 1 and "must be a string id" in f[0],
          f)
    f = M._ref_findings(["P9"], "task X", "blockedBy", {"P0.1"}, "a task")
    check("mc8 ...and an id that resolves to nothing is named with what it "
          "was looked for in", len(f) == 1 and "does not resolve" in f[0], f)
    f = M._ref_findings(["P0.1"], "task X", "blockedBy", {"P0.1"}, "a task")
    check("mc9 ...and one that resolves is silent", f == [], f)

    phases = [{"id": "P0", "status": "pending", "tasks": [
        {"id": "P0.1", "status": "pending", "dependsOn": ["P0.2"]},
        {"id": "P0.2", "status": "pending", "dependsOn": ["P0.1"]}]}]
    f, w = M._check_refs_and_cycles(
        phases, _index(phase_ids=["P0"], task_ids=["P0.1", "P0.2"]))
    check("mc10 two tasks waiting on each other is a dependency cycle, "
          "reported once with the path spelled out",
          len([x for x in f if "dependency cycle" in x]) == 1, f)
    phases = [{"id": "P0", "status": "pending", "tasks": [
        {"id": "P0.1", "status": "pending", "blockedBy": ["P0"]}]}]
    f, w = M._check_refs_and_cycles(
        phases, _index(phase_ids=["P0"], task_ids=["P0.1"]))
    check("mc11 ...and a task blocked by its OWN phase is a cycle too, "
          "because a phase is done only after its tasks - the deadlock the "
          "phase->task edge exists to catch",
          any("dependency cycle" in x for x in f), f)
    phases = [{"id": "P0", "status": "pending", "tasks": [
        {"id": "P0.1", "status": "pending", "dependsOn": []},
        {"id": "P0.2", "status": "pending", "dependsOn": ["P0.1"]}]}]
    f, w = M._check_refs_and_cycles(
        phases, _index(phase_ids=["P0"], task_ids=["P0.1", "P0.2"]))
    check("mc12 ...and an acyclic plan is silent, which is the case that "
          "fails if the cycle walk starts reporting every visited edge",
          f == [] and w == [], (f, w))

    # --- a review finding's fixTask names a task ---
    phases = [{"id": "P0", "status": "in_progress",
               "tasks": [{"id": "P0.1", "status": "done"}],
               "review": {"findings": [
                   {"id": "P0-R1", "fixTask": "P0.9", "commit": "a" * 40},
                   {"id": "P0-R2"}],
                   "preExistingNotCharged": [{"id": "X1", "fixTask": "P7.3"}]}}]
    f, w = M._check_refs_and_cycles(phases, _index(phase_ids=["P0"],
                                                  task_ids=["P0.1"]))
    _fx = [x for x in w if "fixTask" in x]
    check("mc45 RED-FIRST: a finding whose fixTask names no task is a WARNING with "
          "a stable code, one per finding and in both of a review's lists - a "
          "finding pointing at a task nobody can find is one `reopen` can never "
          "reach: %r" % (_fx,),
          f == [] and len(_fx) == 2
          and all(_output.finding_code(x) == "crossrefs.fix_task.unresolved"
                  for x in _fx)
          and any("P0-R1" in x and "P0.9" in x for x in _fx)
          and any("X1" in x and "P7.3" in x for x in _fx))
    phases[0]["review"]["findings"][0]["fixTask"] = "P0.1"
    phases[0]["review"]["preExistingNotCharged"] = []
    f, w = M._check_refs_and_cycles(phases, _index(phase_ids=["P0"],
                                                  task_ids=["P0.1"]))
    check("mc46 ALLOW: a fixTask that names a task of the plan, and a finding with "
          "no fixTask at all, are silent: %r" % ((f, w),),
          f == [] and w == [])

    # --- fileIndex, both directions ---
    f, w = M._check_file_index({"fileIndex": {"src/a.ts": ["P0.9"]}},
                               _index(task_ids=["P0.1"]))
    check("mc13 forward: a fileIndex entry naming a task that does not exist "
          "is a finding", len(f) == 1 and "does not exist" in f[0], f)
    f, w = M._check_file_index({"fileIndex": {}},
                               _index(task_ids=["P0.1"],
                                      task_files={"P0.1": ["src/a.ts"]}))
    check("mc14 backward: a file a task claims but the index does not list is "
          "a finding - the direction a schema cannot express, and the one "
          "that catches the common drift",
          len(f) == 1 and "missing from fileIndex" in f[0], f)
    _remedy_f = M._check_file_index(
        {"fileIndex": {"src/a.ts": ["P0.9"]}},
        _index(task_ids=["P0.1"], task_files={"P0.1": ["src/b.ts"]}))[0]
    check("mc14b RED-FIRST: both fileIndex findings name the verb that repairs "
          "them - a hand-widened shard otherwise surfaces at sign-off with no "
          "door named - and the remedy is UNQUOTED, so the finding's subject "
          "(its locus and quoted ids, what an invariant baseline keys on) does "
          "not move: %r" % (_remedy_f,),
          len(_remedy_f) == 2
          and all(M.FILEINDEX_REMEDY in x for x in _remedy_f)
          and "audit-task.py reindex" in M.FILEINDEX_REMEDY
          and "'" not in M.FILEINDEX_REMEDY and "`" not in M.FILEINDEX_REMEDY)
    f, w = M._check_file_index(
        {"fileIndex": {"src/a.ts:12-40": ["P0.1"]}},
        _index(task_ids=["P0.1"], task_files={"P0.1": ["src/a.ts:99"]}))
    check("mc15 ...and both sides are compared with their line ranges "
          "stripped, so `a.ts:12-40` and `a.ts:99` are the same file",
          f == [], f)
    f, w = M._check_file_index({}, _index(task_ids=["P0.1"]))
    check("mc16 an absent fileIndex is silent: the key is optional",
          f == [] and w == [], (f, w))
    f, w = M._check_file_index(
        {"fileIndex": {"src/a.ts": [["P0.1"], {"id": "P0.1"}, "P0.1"]}},
        _index(task_ids=["P0.1"], task_files={"P0.1": ["src/a.ts"]}))
    check("mc16b a fileIndex ref that is a list or an object names no task - "
          "one finding each, the string ref beside them silent: %r" % (f,),
          len(f) == 2 and all("does not exist" in x for x in f)
          and "['P0.1']" in f[0] and "{'id': 'P0.1'}" in f[1])

    # --- bugs, and the reciprocal link ---
    task = {"id": "P0.1", "bugId": "BUG-2"}
    bug = {"id": "BUG-1", "title": "b", "status": "open", "taskId": "P0.1"}
    idx = _index(task_ids=["P0.1"], task_by_id={"P0.1": task},
                 bug_list=[bug], bug_ids=["BUG-1"], bug_by_id={"BUG-1": bug})
    f, w = M._check_bugs({"bugs": [bug]}, idx)
    check("mc17 a bug pointing at a task whose bugId names a DIFFERENT bug is "
          "a finding: two records that each look fine and disagree about "
          "which fix belongs to which report",
          any("link must be reciprocal" in x for x in f), f)
    bug2 = {"id": "BUG-1", "title": "b", "status": "open", "taskId": "P0.1"}
    task2 = {"id": "P0.1", "bugId": "BUG-1"}
    idx = _index(task_ids=["P0.1"], task_by_id={"P0.1": task2},
                 bug_list=[bug2], bug_ids=["BUG-1"], bug_by_id={"BUG-1": bug2},
                 bug_links=[("task P0.1", "P0.1", "BUG-1")])
    f, w = M._check_bugs({"bugs": [bug2]}, idx)
    check("mc18 ...and a link that IS reciprocal from both ends is silent - "
          "the case that fails if the comparison is inverted",
          f == [] and w == [], (f, w))
    # A cancelled task's bugId is history: the bug names its replacement. The
    # same shape on a pending task is still the reciprocity finding, which is
    # what keeps the exemption to cancelled.
    bug3 = {"id": "BUG-1", "title": "b", "status": "in_progress", "taskId": "P0.2"}
    _pair = {"P0.1": {"id": "P0.1", "bugId": "BUG-1"},
             "P0.2": {"id": "P0.2", "bugId": "BUG-1"}}
    got = []
    for old in ("cancelled", "pending"):
        by_id = {k: dict(v, status=(old if k == "P0.1" else "pending"))
                 for k, v in _pair.items()}
        idx = _index(task_ids=["P0.1", "P0.2"], task_by_id=by_id,
                     bug_list=[bug3], bug_ids=["BUG-1"], bug_by_id={"BUG-1": bug3},
                     bug_links=[("task P0.1", "P0.1", "BUG-1"),
                                ("task P0.2", "P0.2", "BUG-1")])
        f, w = M._check_bugs({"bugs": [bug3]}, idx)
        got.append([x for x in f if "link must be reciprocal" in x])
    check("mc18b a CANCELLED task naming a bug that names its replacement "
          "validates; a PENDING task in the same shape is still the "
          "reciprocity finding: %r" % (got,),
          got[0] == [] and len(got[1]) == 1 and "task P0.1" in got[1][0])
    bad = {"id": "BUG-x", "title": "b", "status": "open"}
    f, w = M._check_bugs({"bugs": [bad]},
                         _index(bug_list=[bad], bug_ids=["BUG-x"],
                                bug_by_id={"BUG-x": bad}))
    check("mc19 a bug id that is not BUG-<number> is a finding: the id is "
          "allocated by /audit:bug and read back by pattern",
          any("must match BUG-<number>" in x for x in f), f)
    side = {"id": "BUG-12-k7m", "title": "b", "status": "open"}
    f, w = M._check_bugs({"bugs": [side]},
                         _index(bug_list=[side], bug_ids=["BUG-12-k7m"],
                                bug_by_id={"BUG-12-k7m": side}))
    check("mc19b a bug id minted off the development branch (BUG-<n>-<suffix>) is "
          "legal - the widening is additive, so today's ids and these both validate",
          not any("must match" in x for x in f), f)
    check("mc19c ...and the finding for a malformed id names the suffixed shape too, "
          "so a reader is not told the one legal form is the only one",
          "BUG-<number>-<suffix>" in " ".join(
              M._check_bugs({"bugs": [bad]}, _index(bug_list=[bad], bug_ids=["BUG-x"],
                                                   bug_by_id={"BUG-x": bad}))[0]))

    # --- a bug value's TYPE, as the published schema declares it ---
    # Walked off the schema file, so a property the bug item gains later is
    # covered here with no edit to this case.
    with open(_BUG_SCHEMA_PATH, "r", encoding="utf-8") as fh:
        _bt_doc = json.load(fh)
    _bt_props = _bt_resolve(_bt_doc["properties"]["bugs"]["items"],
                            _bt_doc)["properties"]
    # A value the schema refuses VALIDATED in 3.0.1, so in this major line the
    # schema check says so as ONE WARNING, never as a finding - or says nothing
    # where a hand-written check already refuses that property (bt5 pins that
    # half). Lines from the other checks (a taskId that resolves to no task)
    # answer a different question and are not counted here.
    def _bt_schema_lines(lines):
        return [x for x in lines if (_output.finding_code(x) or "")
                .startswith("crossrefs.bugs.schema-")]
    _bt_faults = {}
    for _bt_prop in sorted(_bt_props):
        _bt_ok, _bt_bad = _bt_samples(_bt_prop, _bt_props[_bt_prop], _bt_doc)
        for _bt_val in _bt_ok:
            _bt_f, _bt_w = _bt_report(_bt_prop, _bt_val)
            if _bt_schema_lines(_bt_f + _bt_w):
                _bt_faults.setdefault(_bt_prop, []).append(
                    ("admitted value reported", _bt_val, (_bt_f, _bt_w)))
        for _bt_val in _bt_bad:
            _bt_f, _bt_w = _bt_report(_bt_prop, _bt_val)
            _bt_sw = _bt_schema_lines(_bt_w)
            _bt_hand = [x for x in _bt_f if x not in _bt_schema_lines(_bt_f)]
            if (_bt_schema_lines(_bt_f)
                    or not (len(_bt_sw) == 1 or (not _bt_sw and _bt_hand))):
                _bt_faults.setdefault(_bt_prop, []).append(
                    ("wrong-typed value not reported once as a warning, nor "
                     "by a hand-written finding", _bt_val, (_bt_f, _bt_w)))
        if not _bt_ok or not _bt_bad:
            _bt_faults.setdefault(_bt_prop, []).append(
                ("no sample derived", _bt_ok, _bt_bad))
    check("bt0 RED-FIRST: for EVERY property the schema declares under the bug "
          "item, a value of a type it refuses is reported exactly once, naming "
          "the field - a warning in this major line unless a hand-written check "
          "already refuses it - and one value of each type it admits is not "
          "reported at all: %r" % (_bt_faults,),
          _bt_faults == {}
          and set(["repro", "expected", "actual", "files", "severity",
                   "description", "status", "id"]) <= set(_bt_props), _bt_faults)
    _bt_f1, _bt_line = _bt_report("repro", 7)
    check("bt1 the warning says what the value IS, what the schema admits, and "
          "the release that refuses it, and no finding is raised: %r"
          % ((_bt_f1, _bt_line),),
          _bt_f1 == [] and len(_bt_line) == 1
          and _output.finding_code(_bt_line[0]) == "crossrefs.bugs.schema-arms"
          and "repro is integer" in _bt_line[0]
          and "string" in _bt_line[0] and "null" in _bt_line[0]
          and "the published schema refuses this value; validate-manifest "
          "will refuse it from 4.0.0 (a warning in 3.x)" in _bt_line[0],
          _bt_line)
    _bt_dup = dict((what, _bt_report(prop, val)) for what, prop, val in (
        ("id off its pattern", "id", "BUG-x"),
        ("status off its enum", "status", 7),
        ("ado.id not an integer", "ado", {"id": "x"})))
    check("bt5 ONE FAULT, ONE LINE: a value a hand-written check already refuses "
          "(the id pattern, the status vocabulary, the ado link) carries that "
          "finding alone, with no schema warning beside it: %r" % (_bt_dup,),
          all(len(f5) == 1 and w5 == []
              and not (_output.finding_code(f5[0]) or "").startswith(
                  "crossrefs.bugs.schema-")
              for f5, w5 in _bt_dup.values()), _bt_dup)
    # A constraint the reader does not interpret is REPORTED, not passed: the
    # doctored schema adds `contentEncoding` to `title`, a keyword the reader
    # has no word for. The allow half is bt3, where the real schema's annotations
    # (every property's `description`) produce no such finding.
    _bt_doctored = copy.deepcopy(_bt_doc)
    _bt_resolve(_bt_doctored["properties"]["bugs"]["items"],
                _bt_doctored)["properties"]["title"]["contentEncoding"] = "base64"
    _bt_uf, _bt_unread = _bt_report("title", "t", schema=_bt_doctored)
    check("bt2 at a user's site, a constraint keyword outside the reader's set "
          "is ONE WARNING naming the property and the keyword - the value is "
          "said to be unverified, never silently admitted, and never refused, "
          "since the fault is this plugin's: %r" % ((_bt_uf, _bt_unread),),
          _bt_uf == [] and len(_bt_unread) == 1
          and _output.finding_code(_bt_unread[0])
          == "crossrefs.bugs.schema-unchecked"
          and "title" in _bt_unread[0] and "contentEncoding" in _bt_unread[0],
          (_bt_uf, _bt_unread))
    # THE BUILD, NOT THE USER, CATCHES A READER BEHIND ITS SCHEMA. Every
    # keyword the bug item reaches - through $ref too - must be one the
    # checker reads; the doctored copies prove the walk sees a keyword on the
    # item's own property AND one reachable only through a $ref.
    _bw_ref = copy.deepcopy(_bt_doc)
    _bw_ref["$defs"]["adoLink"]["properties"]["url"]["maxItems"] = 9
    _bw = {"shipped schema": _bw_unread(_bt_doc),
           "keyword on a bug property": _bw_unread(_bt_doctored),
           "keyword behind a $ref": _bw_unread(_bw_ref)}
    check("bt2b BUILD-TIME: every constraint keyword the shipped schema's bug "
          "item reaches, through every $ref, is one the checker reads - and a "
          "keyword added on a property or behind a $ref is named here: %r"
          % (_bw,),
          _bw == {"shipped schema": [],
                  "keyword on a bug property": ["contentEncoding"],
                  "keyword behind a $ref": ["maxItems"]}
          and "ado" in _bt_props and "$ref" in _bt_props["ado"], _bw)
    # A schema the plugin cannot read is a broken INSTALL, not a refusable
    # plan: the entry point's load says so as a FINDING. Inside the rules it
    # is quieter by design - handed False (the entry point reported it) they
    # say nothing more, and with nothing handed their own fallback read says
    # so as a WARNING. The root is injected so both the missing file and the
    # unparsable one are reached.
    _bu_bug = {"id": "BUG-1", "title": "t", "status": "open"}

    def _bu_run(**kw):
        return M._check_bugs({"bugs": [_bu_bug]},
                             _index(bug_list=[_bu_bug], bug_ids=["BUG-1"],
                                    bug_by_id={"BUG-1": _bu_bug}), **kw)

    def _bu_state(root):
        loaded, found = M.load_validation_schema(root)
        return {"load": (loaded, found),
                "fallback": _bu_run(schema_root=root),
                "handed False": _bu_run(schema=False)}
    _bu_root = tempfile.mkdtemp(prefix="xref-schema-")
    try:
        _bu = {"missing": _bu_state(_bu_root)}
        os.makedirs(os.path.join(_bu_root, "schema"))
        with open(os.path.join(_bu_root, *M.PLAN_SCHEMA_REL), "w",
                  encoding="utf-8") as fh:
            fh.write("{ not json")
        _bu["unparsable"] = _bu_state(_bu_root)
    finally:
        shutil.rmtree(_bu_root, ignore_errors=True)

    def _bu_ok(state):
        loaded, found = state["load"]
        fb_f, fb_w = state["fallback"]
        return (loaded is False and len(found) == 1
                and _output.finding_code(found[0])
                == "crossrefs.bugs.schema-unreadable"
                and "install is broken" in found[0]
                and fb_f == [] and len(fb_w) == 1
                and _output.finding_code(fb_w[0])
                == "crossrefs.bugs.schema-unavailable"
                and state["handed False"] == ([], []))
    check("bt4 FAIL LOUD WHERE IT IS LOADED: a missing or unparsable schema is "
          "ONE FINDING from the entry point's load, saying the install is "
          "broken; the rules handed False say nothing twice, and their own "
          "fallback read says so as one warning: %r" % (_bu,),
          all(_bu_ok(state) for state in _bu.values()), _bu)
    # One fault at a path, one line - and a SIBLING path is another fault.
    _ba_ado = _bt_report("ado", {"id": 7, "url": 5, "origin": "x"})
    check("bt6 an ado whose origin a hand-written check refuses keeps that ONE "
          "finding, and its integer url - which no hand-written check reads - "
          "is still exactly one schema warning: %r" % (_ba_ado,),
          len(_ba_ado[0]) == 1 and "ado.origin" in _ba_ado[0][0]
          and len(_ba_ado[1]) == 1 and "ado.url is integer" in _ba_ado[1][0],
          _ba_ado)
    # The schema's patterns are read as ajv reads them: ASCII digits, and `$`
    # the end of the string. The hand-written id check keeps its 3.0.1 reading
    # (it backs a finding), so these ids are a warning naming 4.0.0, not refused.
    _bp = dict((repr(v), _bt_report("id", v)) for v in (
        "BUG-1\n", u"BUG-٣", "BUG-1", "BUG-12-abc"))
    check("bt7 an id ending in a newline or spelled with a non-ASCII digit is "
          "ONE schema-pattern warning and no finding; `BUG-1` and `BUG-12-abc` "
          "are not reported at all: %r" % (_bp,),
          all(f7 == [] and len(w7) == 1
              and _output.finding_code(w7[0]) == "crossrefs.bugs.schema-pattern"
              for f7, w7 in (_bp[repr("BUG-1\n")], _bp[repr(u"BUG-٣")]))
          and _bp[repr("BUG-1")] == ([], [])
          and _bp[repr("BUG-12-abc")] == ([], []), _bp)
    _be = dict((what, M.schema_check({"enum": [1]}, val, {}, "x")[0])
               for what, val in (("1.0", 1.0), ("True", True), ("1", 1)))
    check("bt8 an enum compares numbers by value and keeps booleans apart: 1.0 "
          "is in [1], True is not: %r" % (_be,),
          _be["1.0"] == [] and _be["1"] == [] and len(_be["True"]) == 1, _be)
    _bt_plans = {}
    for _bt_rel in ("docs/audit/audit-plan.json",
                    "plugins/audit/templates/audit-plan.starter.json",
                    "examples/acme-store/audit-plan.json"):
        _bt_m = _mio.load_manifest(os.path.join(_output.REPO_ROOT, _bt_rel))
        _bt_f, _bt_w = _rules.validate(_bt_m)
        _bt_plans[_bt_rel] = (len(_bt_m.get("bugs") or []),
                              [x for x in _bt_f + _bt_w
                               if (_output.finding_code(x) or "").startswith(
                                   "crossrefs.bugs.schema-")])
    check("bt3 ALLOW CASE: the dogfood plan, the starter and the shipped "
          "example raise no schema finding or warning, and the dogfood "
          "and example plans do hold bugs, so the check ran over real "
          "records: %r" % (_bt_plans,),
          all(not fl for _n, fl in _bt_plans.values())
          and _bt_plans["docs/audit/audit-plan.json"][0] > 0
          and _bt_plans["examples/acme-store/audit-plan.json"][0] > 0,
          _bt_plans)

    # --- a value that cannot be a dict key: named, never raised ---
    # A list id or an object taskId used to be hashed into the index, so the
    # whole validation died as "internal validator error" naming no field.
    _uh = {}
    for _uh_name, _uh_bug in (
            ("list id", {"id": ["BUG-1"], "title": "t", "status": "open"}),
            ("object taskId", {"id": "BUG-2", "title": "t", "status": "open",
                               "taskId": {"id": "P0.1"}})):
        _uh_plan = {"meta": {"version": 2},
                    "phases": [{"id": "P0", "title": "p", "status": "pending",
                                "tasks": [{"id": "P0.1", "title": "t",
                                           "status": "pending"}]}],
                    "bugs": [_uh_bug]}
        try:
            _uh[_uh_name] = _rules.validate(_uh_plan)
        except Exception as exc:                     # the defect under test
            _uh[_uh_name] = ("raised", repr(exc))
    check("mc47 RED-FIRST: a bug whose id is a list, or whose taskId is an "
          "object, is a finding NAMING the field - never a raise: %r" % (_uh,),
          all(isinstance(fw, tuple) and fw[0] != "raised" for fw in _uh.values())
          and any("id must" in x or ".id" in x for x in _uh["list id"][0])
          and any("taskId" in x for x in _uh["object taskId"][0]), _uh)
    _rx_doc = copy.deepcopy(_bt_doc)
    _bt_resolve(_rx_doc["properties"]["bugs"]["items"],
                _rx_doc)["properties"]["id"]["pattern"] = "^BUG-(\\d+$"
    try:
        _rx = _bt_report("id", "BUG-1", schema=_rx_doc)
    except Exception as exc:                         # the defect under test
        _rx = ("raised", repr(exc))
    check("mc48 RED-FIRST: a schema pattern that will not compile is ONE "
          "schema-unchecked warning naming the property and `pattern` - never "
          "a re.error escaping validate(), never a pass: %r" % (_rx,),
          _rx[0] != "raised" and _rx[0] == []
          and [_output.finding_code(x) for x in _rx[1]]
          == ["crossrefs.bugs.schema-unchecked"]
          and "pattern" in _rx[1][0], _rx)
    _bi_root = tempfile.mkdtemp(prefix="xref-item-")
    try:
        os.makedirs(os.path.join(_bi_root, "schema"))
        _bi = {}
        for _bi_name, _bi_body in (
                ("array document", [1]),
                ("bug item gone", dict((k, v) for k, v in _bt_doc.items()
                                       if k != "properties"))):
            with open(os.path.join(_bi_root, *M.PLAN_SCHEMA_REL), "w",
                      encoding="utf-8") as fh:
                json.dump(_bi_body, fh)
            _bi[_bi_name] = M.load_validation_schema(_bi_root)
    finally:
        shutil.rmtree(_bi_root, ignore_errors=True)
    check("mc49 RED-FIRST: a schema that parses but is no object, or whose bug "
          "item resolves to nothing, is UNREADABLE - the broken-install finding "
          "- never loaded as a schema that types nothing: %r" % (_bi,),
          all(loaded is False and len(found) == 1
              and _output.finding_code(found[0])
              == "crossrefs.bugs.schema-unreadable"
              for loaded, found in _bi.values()), _bi)

    # --- proposals ---
    prop = {"id": "PROP-1", "status": "proposed",
            "payload": {"phase": {"id": "P0", "title": "T", "tasks": []}}}
    f, w = M._check_proposals({"proposals": [prop]},
                              _index(phase_ids=["P0"], task_ids=[]))
    check("mc20 a parked payload reserving an id the LIVE plan already spends "
          "is a finding: materialize re-allocates, but a parked payload "
          "should never share an id with the live plan",
          any("collides with a live id" in x for x in f), f)
    f, w = M._check_proposals({"proposals": [{"note": "someday"}]}, _index())
    check("mc21 ...while a legacy free-form entry with no payload is "
          "tolerated - unknown-key warnings at most, so no pre-0.33 manifest "
          "goes red", f == [], (f, w))
    side_prop = {"id": "PROP-4-k7m", "status": "proposed",
                 "payload": {"phase": {"id": "P9", "title": "T", "tasks": []}}}
    f, w = M._check_proposals({"proposals": [side_prop]}, _index())
    check("mc21b a proposal parked on a side branch (PROP-<n>-<suffix>) is legal",
          not any("must match" in x for x in f), f)
    bad_prop = dict(side_prop, id="PROP-x")
    f, w = M._check_proposals({"proposals": [bad_prop]}, _index())
    check("mc21c ...and a malformed one is a finding naming both legal shapes",
          any("PROP-<number>-<suffix>" in x for x in f), f)
    prop = {"id": "PROP-1", "status": "proposed",
            "payload": {"phase": {"id": "PX", "title": "T", "tasks": [],
                                  "blockedBy": ["P9"]}}}
    f, w = M._check_proposals({"proposals": [prop]}, _index())
    check("mc22 ...and a staged reference naming nothing anywhere is only a "
          "WARNING: the payload is staged, not live, and materialize "
          "re-checks refs anyway",
          f == [] and any("materialize will ask about it" in x for x in w),
          (f, w))
    prop = {"id": "PROP-1", "status": "proposed", "materializedAs": "P0",
            "payload": {"phase": {"id": "PX", "title": "T", "tasks": []}}}
    f, w = M._check_proposals({"proposals": [prop]}, _index(phase_ids=["P0"]))
    check("mc23 ...and `materializedAs` set while status is still 'proposed' "
          "is a finding: /audit:propose writes both together",
          any("must be 'materialized'" in x for x in f), f)

    # The DROP pair. `propose.md` has always ASKED for the justification, but
    # prose cannot enforce it and the panel can drop too now — an archive whose
    # entries do not say why is a tombstone, and that command's own words are that
    # a later reader must find why the work was declined.
    _pay = {"phase": {"id": "PX", "title": "T", "tasks": []}}
    prop = {"id": "PROP-1", "status": "dropped", "payload": _pay}
    f, w = M._check_proposals({"proposals": [prop]}, _index())
    check("mc27 a dropped proposal with no `notes` is a finding — dropping is "
          "archiving, and an archive that does not say why cannot be read later",
          any("no `notes` justification" in x for x in f), f)
    prop = {"id": "PROP-1", "status": "dropped", "notes": "duplicate of PROP-4",
            "payload": _pay}
    f, w = M._check_proposals({"proposals": [prop]}, _index())
    check("mc28 ...and with one it is clean, so the rule is about the REASON and "
          "not about dropping", f == [], (f, w))
    prop = {"id": "PROP-1", "status": "proposed", "droppedAt": "2026-08-21T10:00:00Z",
            "payload": _pay}
    f, w = M._check_proposals({"proposals": [prop]}, _index())
    check("mc29 `droppedAt` set while status is not 'dropped' is a finding, the "
          "same way `materializedAs` is — the pair is written together",
          any("droppedAt is set but status" in x for x in f), f)

    # --- decisions: the fourth kind ------------------------------------------
    idx = M._index_decisions({"decisions": [{"id": "DEC-1"}, "junk",
                                            {"no": "id"}]})
    check("mc30 `_index_decisions` indexes only the entries that ARE objects "
          "with an id, and reports nothing - an index is not a check, and the "
          "ids are needed BEFORE the rules run because the duplicate sweep and "
          "the proposals' reserved-id rule both read them",
          idx["decision_ids"] == ["DEC-1"]
          and list(idx["decision_by_id"]) == ["DEC-1"]
          and len(idx["decision_list"]) == 3, idx)
    idx = M._index_decisions({"decisions": "nope"})
    check("mc31 ...and a non-list `decisions` yields an empty index rather "
          "than raising: the wrong-type diagnostic is _check_decisions' to give",
          idx["decision_list"] == [] and idx["decision_ids"] == [], idx)

    check("mc32 `_live_ids` spends decision ids out of the SAME namespace as "
          "phases, tasks and bugs, in document order and after them",
          M._live_ids(_index(phase_ids=["P0"], task_ids=["P0.1"],
                             bug_ids=["BUG-1"], decision_ids=["DEC-1"]))
          == ["P0", "P0.1", "BUG-1", "DEC-1"])
    check("mc33 ...and an index built WITHOUT the decisions key is still a "
          "legal argument: cases hand-build an index holding only what the "
          "check under test needs, and a KeyError here would be an unrelated "
          "check crashing",
          M._live_ids(_index(phase_ids=["P0"])) == ["P0"])
    f, w = M._check_unique_ids(_index(task_ids=["DEC-1"], decision_ids=["DEC-1"]))
    check("mc34 a decision and a task wearing one id is a finding, for the "
          "reason a phase and a task are: `blockedBy` resolves against all "
          "three together",
          len(f) == 1 and "duplicate id: DEC-1" in f[0], (f, w))

    _ph = [{"id": "P0", "title": "p", "status": "pending",
            "tasks": [{"id": "P0.1", "title": "t", "status": "pending",
                       "blockedBy": ["DEC-1"]}]}]
    f, w = M._check_refs_and_cycles(
        _ph, _index(phase_ids=["P0"], task_ids=["P0.1"],
                    decision_ids=["DEC-1"]))
    check("mc35 a task may WAIT on a decision: the rule for admitting a kind "
          "to the blocker universe is not that it has an id, it is that "
          "`status_index` can say whether it is settled",
          f == [], (f, w))
    bug_idx = _index(phase_ids=["P0"], task_ids=["P0.1"], bug_ids=["BUG-1"])
    f, w = M._check_refs_and_cycles(
        [{"id": "P0", "title": "p", "status": "pending",
          "tasks": [{"id": "P0.1", "title": "t", "status": "pending",
                     "blockedBy": ["BUG-1"]}]}], bug_idx)
    check("mc36 ...and a BUG may not, which is the asymmetry that keeps the "
          "new kind from weakening the rule: a bug id is reserved in the "
          "namespace and is in NO status map, so a wait on one would resolve "
          "and then never settle - a row that lies about what the plan is "
          "waiting for: %r" % (f,),
          any("BUG-1" in x for x in f))
    f, w = M._check_refs_and_cycles(
        [{"id": "P0", "title": "p", "status": "pending",
          "tasks": [{"id": "P0.1", "title": "t", "status": "pending",
                     "blockedBy": ["session:other-worktree"]}]}],
        _index(phase_ids=["P0"], task_ids=["P0.1"]))
    check("mc37 ...and a dependency on another SESSION - the fifth kind - has "
          "no row in this file at all, so it stays a finding rather than "
          "resolving to nothing. Deliberate and not an omission: it has no "
          "status anything here could settle: %r" % (f,),
          any("session:other-worktree" in x for x in f))

    _dec = {"id": "DEC-1", "title": "Ship over the open bug?",
            "status": "pending"}
    f, w = M._check_decisions({"decisions": [_dec]},
                              _index(decision_list=[_dec]))
    check("mc38 an UNANSWERED decision is clean - being unanswered is its "
          "whole purpose, and holding it to the settled-decision fields would "
          "make the row unwritable until the moment it stopped being needed",
          f == [], (f, w))
    _done = {"id": "DEC-1", "title": "Ship?", "status": "done"}
    f, w = M._check_decisions({"decisions": [_done]},
                              _index(decision_list=[_done]))
    check("mc39 ...but a `done` decision with no `answer` and nobody named is "
          "TWO findings: a refusal reads this row INSTEAD of stopping to ask a "
          "human, so a settled decision with a blank answer would discharge a "
          "gate on nothing and leave the reader nothing to hold it to: %r"
          % (f,),
          sum(1 for x in f if "answer" in x) == 1
          and sum(1 for x in f if "decidedBy" in x) == 1)
    _full = {"id": "DEC-1", "title": "Ship?", "status": "done",
             "answer": "Yes, with the bug documented.", "decidedBy": "the lead"}
    f, w = M._check_decisions({"decisions": [_full]},
                              _index(decision_list=[_full]))
    check("mc40 ...and with both filled it is clean, which is the case that "
          "fails if either test is inverted", f == [], (f, w))
    _blank = {"id": "DEC-1", "title": "Ship?", "status": "done",
              "answer": "   ", "decidedBy": ""}
    f, w = M._check_decisions({"decisions": [_blank]},
                              _index(decision_list=[_blank]))
    check("mc41 ...and whitespace is not an answer: a field filled to get past "
          "a check is the second-hand approval this row replaces, wearing a "
          "space: %r" % (f,), len(f) == 2)
    _bad = {"id": "DECISION-1", "title": "x", "status": "maybe"}
    f, w = M._check_decisions({"decisions": [_bad]},
                              _index(decision_list=[_bad]))
    check("mc42 an id that is not DEC-<number> and a status outside the "
          "PHASE/TASK vocabulary are both findings - the vocabulary is shared "
          "on purpose, because a private one would be a blocker nothing could "
          "clear: %r" % (f,),
          any("DEC-<number>" in x for x in f)
          and any("status" in x for x in f))
    f, w = M._check_decisions({"decisions": "nope"}, _index())
    check("mc43 ...and a non-array `decisions` is SAID - a note sitting where a "
          "record belongs records nothing - but as a WARNING, because "
          "COMPATIBILITY.md promises validation stays additive and a root key "
          "this plugin did not know was tolerated before it meant anything: %r"
          % ((f, w),),
          f == [] and any("not an array" in x for x in w))
    check("mc44 the status vocabulary a decision carries IS `_manifest_vocab`'s "
          "own object and not a copy - a second tuple here is the shape in "
          "which a kind grows a private vocabulary nobody notices",
          M.STATUS is _vocab.STATUS)

    # --- the aliases ---
    _names = ("_cycle_findings", "_index_bugs", "_index_decisions", "_live_ids",
              "_check_unique_ids", "_ref_findings", "_check_refs_and_cycles",
              "_check_file_index", "_check_bugs", "_check_decisions",
              "_check_proposals")
    _forked = [n for n in _names if getattr(_rules, n) is not getattr(M, n)]
    check("mc24 every name `_manifest_rules` re-exports from here IS this "
          "module's function: %r" % (_forked,), _forked == [])
    _shared = ("_unknown_keys", "_safe_list", "_require_fields", "_check_ado",
               "_strip_line_suffix", "BUG_ID_RE", "BUG_STATUS", "KNOWN_BUG",
               "DEC_ID_RE", "KNOWN_DECISION", "STATUS",
               "KNOWN_PROPOSAL", "PROPOSAL_STATUS", "PROP_ID_RE")
    _drift = [n for n in _shared if getattr(M, n) is not getattr(_vocab, n)]
    check("mc25 ...and every word and shape check it reads is "
          "`_manifest_vocab`'s object: %r" % (_drift,), _drift == [])

    # --- phase priority: a claim with nothing behind it ------------------------
    # EVERY ONE OF THESE IS A WARNING, AND THAT IS THE DECISION RATHER THAN AN
    # OVERSIGHT. A finding would make the manifest INVALID, which refuses the next
    # `/audit:task add`, reds `--gate` on the `invalid` condition, and would make
    # `set-priority.py --force` roll back the very write it was asked to force. A
    # disagreement about ORDER must not stop the pipeline; it must not be silent
    # either, which is what these say.
    def _pplan(phases):
        return {"meta": {"version": 2}, "phases": phases}

    def _pw(phases):
        f, w = M._check_priority(_pplan(phases), phases)
        return (f, w)

    _clean = [{"id": "P1", "title": "a", "status": "pending", "tasks": []},
              {"id": "P2", "title": "b", "status": "pending",
               "priority": 1, "tasks": []},
              {"id": "P3", "title": "c", "status": "pending",
               "priority": 3, "tasks": []}]
    check("pc0 SECOND-DIRECTION CASE: a clean plan - one holder of tier 1, a "
          "shared tier, an unpinned phase - produces NOT ONE priority line. "
          "This is the case that goes red if any of the four rules below "
          "becomes unconditional, and every one of them would then fire on "
          "nearly every manifest",
          _pw(_clean) == ([], []), repr(_pw(_clean)))
    _two = [{"id": "P1", "title": "a", "status": "pending",
             "priority": 1, "tasks": []},
            {"id": "P2", "title": "b", "status": "pending",
             "priority": 1, "tasks": []}]
    _f, _w = _pw(_two)
    check("pc1 two holders of tier 1: a WARNING, not a finding - the pipeline "
          "keeps running, which is the only way the tie-break below can ever be "
          "used",
          _f == [] and len(_w) == 1, repr((_f, _w)))
    check("pc2 ...and the warning NAMES the tie-break and its winner, because a "
          "silent tie-break is an order nobody can explain",
          "P1 wins because it comes first in the manifest" in _w[0], repr(_w))
    _blocked = [{"id": "P2", "title": "b", "status": "pending", "tasks": []},
                {"id": "P5", "title": "e", "status": "pending", "priority": 1,
                 "blockedBy": ["P2"], "tasks": []}]
    _f, _w = _pw(_blocked)
    check("pc3 a pinned phase waiting on unfinished work is reported: a "
          "priority whose own dependencies contradict it is a claim with no "
          "basis",
          _f == [] and len(_w) == 1 and "waits on P2" in _w[0], repr((_f, _w)))
    _done = [{"id": "P2", "title": "b", "status": "done", "tasks": []},
             {"id": "P5", "title": "e", "status": "pending", "priority": 1,
              "blockedBy": ["P2"], "tasks": []}]
    check("pc4 SECOND-DIRECTION CASE: the SAME pin with its blocker DONE draws "
          "nothing. The fixture differs from pc3 in one status, so a version "
          "that reported every prioritised phase with a blockedBy would fail "
          "here and pass there",
          _pw(_done) == ([], []), repr(_pw(_done)))
    _finished = [{"id": "P2", "title": "b", "status": "pending", "tasks": []},
                 {"id": "P5", "title": "e", "status": "cancelled",
                  "priority": 1, "blockedBy": ["P2"], "tasks": []}]
    _signed = [{"id": "P2", "title": "b", "status": "pending", "tasks": []},
               {"id": "P5", "title": "e", "status": "in_progress", "priority": 1,
                "blockedBy": ["P2"], "review": {"status": "passed"},
                "tasks": [{"id": "P5.1", "title": "t", "status": "done"}]}]
    check("pc5s a pinned phase that is DONE BY DERIVATION - every task finished and "
          "its sign-off recorded, stored status untouched - is history, not a wait",
          _pw(_signed) == ([], []), repr(_pw(_signed)))
    _signed[1]["review"] = {"status": "pending"}
    check("pc5u SECOND DIRECTION: with no verdict recorded it is not done, and the "
          "pin that waits on P2 is reported",
          len(_pw(_signed)[1]) == 1 and "waits on P2" in _pw(_signed)[1][0],
          repr(_pw(_signed)))
    check("pc5 ...and a phase that is itself finished is not reported either - "
          "a cancelled or done phase will not run again, so its pin is history "
          "rather than a wait",
          _pw(_finished) == ([], []), repr(_pw(_finished)))
    _junk = [{"id": "P1", "title": "a", "status": "pending",
              "priority": "1", "tasks": []},
             {"id": "P2", "title": "b", "status": "pending",
              "priority": 0, "tasks": []}]
    _f, _w = _pw(_junk)
    check("pc6 a priority that is not a positive integer is named, once per "
          "phase, with the value - it orders nothing, and a value with no "
          "effect that nobody mentions is the silent drop this refuses",
          _f == [] and len(_w) == 2 and "'1'" in _w[0] and "0" in _w[1],
          repr((_f, _w)))
    check("pc7 ...and the whole check runs through `validate()` too, so these "
          "reach every consumer of the rules rather than only a direct caller",
          any("both hold priority 1" in line
              for line in _rules.validate(_pplan(_two))[1]),
          repr(_rules.validate(_pplan(_two))[1]))
    check("pc8 ...and `validate()` still reports NO findings for them, which is "
          "what keeps a scheduling wish from locking the pipeline",
          _rules.validate(_pplan(_two))[0] == [],
          repr(_rules.validate(_pplan(_two))[0]))

    # --- where the work hangs on the board ------------------------------------
    # The SEVERITY SPLIT is the whole decision here, so both halves are counted
    # rather than asserted present: tier A is offline, always has a basis and
    # makes the manifest INVALID; tier B reads a cache with a `fetchedAt` and
    # can only ever warn, because refusing a manifest on month-old evidence
    # would red somebody's CI over a stale file.
    def _plan(ado, phases):
        return {"meta": {"version": 2, "ado": ado}, "phases": phases}

    _loop = _plan({"phaseWorkItems": False},
                  [{"id": "P1", "title": "P1", "status": "pending",
                    "ado": {"id": 501}, "adoParent": {"id": 500}, "tasks": []},
                   {"id": "P2", "title": "P2", "status": "pending",
                    "ado": {"id": 500}, "adoParent": {"id": 501}, "tasks": []}])
    _f, _w = M._check_ado_parents(_loop, _loop["phases"])
    check("ap30 a declared loop between two phases is a FINDING once per phase "
          "- offline, with no meta.ado.hierarchy in that manifest at all, "
          "because the structural tier stands on the manifest's own ids: %r"
          % (_f,), len(_f) == 2 and _w == [])
    _codes = sorted(str(getattr(x, "code", None)) for x in _f)
    check("ap30b ...and each carries the hierarchy rule's own code, so a baseline "
          "keys it on that rule and not on its sentence: %r" % (_codes,),
          len(_codes) == 2
          and all(c.startswith("crossrefs.ado_parents.A") for c in _codes))
    check("ap31 ...and it reaches every consumer through `validate()`, not "
          "only a direct caller: %r"
          % ([x for x in _rules.validate(_loop)[0]
              if "the other's work item" in x],),
          len([x for x in _rules.validate(_loop)[0]
               if "the other's work item" in x]) == 2)

    _inverted = _plan({"phaseWorkItems": False,
                       "types": {"pbi": "Product Backlog Item"},
                       "hierarchy": {"levels": {"Task": 1,
                                                "Product Backlog Item": 2},
                                     "fetchedAt": "2026-08-24T00:00:00Z",
                                     "basis": "captured for this case"}},
                      [{"id": "P1", "title": "P1", "status": "pending",
                        "ado": {"id": 800},
                        "adoParent": {"id": 41, "type": "Task"}, "tasks": []}])
    _f, _w = M._check_ado_parents(_inverted, _inverted["phases"])
    check("ap32 an INVERTED backlog rank is a WARNING and never a finding - the "
          "ranks are a cache with a fetchedAt, and 41 is not an id this "
          "manifest carries, so nothing structural can explain this: %r"
          % ((_f, _w),),
          _f == [] and len(_w) == 1 and "rank" in _w[0])
    check("ap33 ...so `validate()` still calls that manifest VALID, which is "
          "what keeps a month-old cache from reddening somebody's CI: %r"
          % (_rules.validate(_inverted)[0],),
          _rules.validate(_inverted)[0] == [])
    # The second direction. A check that fired unconditionally would light up
    # here too, and every case above would still pass.
    _fine = _plan({"phaseWorkItems": False, "parentWorkItem": 41,
                   "types": {"pbi": "Product Backlog Item"},
                   "hierarchy": {"levels": {"Task": 1,
                                            "Product Backlog Item": 2,
                                            "Feature": 3},
                                 "fetchedAt": "2026-08-24T00:00:00Z",
                                 "basis": "captured for this case"}},
                  [{"id": "P1", "title": "P1", "status": "pending",
                    "ado": {"id": 800},
                    "adoParent": {"id": 41, "type": "Feature"}, "tasks": []}])
    check("ap34 a legitimate parent produces no finding and no warning at all: "
          "%r" % (M._check_ado_parents(_fine, _fine["phases"]),),
          M._check_ado_parents(_fine, _fine["phases"]) == ([], []))
    check("ap35 ...and NOT VERIFIED is silent HERE and only here: validate() "
          "runs on every manifest write, so a line per link saying the ranks "
          "were never fetched would arrive hundreds of times and teach people "
          "to skip warnings. It is counted and printed where the decision is "
          "made instead: %r"
          % (M._check_ado_parents(_plan({"phaseWorkItems": False},
                                        _fine["phases"]),
                                  _fine["phases"]),),
          M._check_ado_parents(_plan({"phaseWorkItems": False},
                                     _fine["phases"]),
                               _fine["phases"]) == ([], []))
    check("ap36 a manifest with no meta.ado at all is not asked the question, "
          "because there is no board for anything to hang on",
          M._check_ado_parents({"meta": {}}, _fine["phases"]) == ([], []))

    # --- the compatibility split, both directions -----------------------------
    # THE SAME BROKEN BOARD, written two ways. A manifest that predates
    # `adoParent` can describe a loop through `meta.ado.parentWorkItem` alone,
    # and COMPATIBILITY.md promises a file that validates keeps validating - so
    # this one WARNS and stays valid, while the authored spelling is a finding.
    _inherited = _plan({"parentWorkItem": 31},
                       [{"id": "P1", "title": "P1", "status": "pending",
                         "ado": {"id": 30},
                         "tasks": [{"id": "P1.1", "title": "t",
                                    "status": "pending",
                                    "ado": {"id": 31}}]}])
    _f, _w = M._check_ado_parents(_inherited, _inherited["phases"])
    check("ap39 a loop inherited from meta.ado.parentWorkItem alone is WARNED "
          "about, once per member, and is NOT a finding - no adoParent is "
          "involved, so this file could have been written before the key "
          "existed: %r" % ((_f, _w),),
          _f == [] and len([x for x in _w if "loop" in x]) == 2)
    check("ap40 ...so `validate()` still calls that manifest VALID, which is "
          "the promise: a file that validates against a release keeps "
          "validating against every later one in the major line: %r"
          % (_rules.validate(_inherited)[0],),
          _rules.validate(_inherited)[0] == [])
    # The other direction, on the SAME shape: only the spelling of the parent
    # changes. A rule that always warned would pass ap39 and fail here.
    _authored = _plan({},
                      [{"id": "P1", "title": "P1", "status": "pending",
                        "ado": {"id": 30}, "adoParent": {"id": 31},
                        "tasks": [{"id": "P1.1", "title": "t",
                                   "status": "pending",
                                   "ado": {"id": 31}}]}])
    _f, _w = M._check_ado_parents(_authored, _authored["phases"])
    check("ap41 ...and the same loop written as an adoParent IS a finding, "
          "once per member - refusing a key no older manifest can carry is "
          "fully additive: %r" % (_f,),
          len(_f) == 2 and [x for x in _w if "loop" in x] == [])
    check("ap42 ...so `validate()` calls THAT manifest invalid, which is the "
          "case that fails if the split ever collapses to 'always warn': %r"
          % (len(_rules.validate(_authored)[0]),),
          len([x for x in _rules.validate(_authored)[0] if "loop" in x]) == 2)

    # --- requireParent, graded against the plan rather than a hunch -----------
    _homeless = _plan({"phaseWorkItems": False,
                       "conventions": {"requireParent": True}},
                      [{"id": "P1", "title": "P1", "status": "pending",
                        "adoParent": {"id": 41}, "tasks": []},
                       {"id": "P2", "title": "P2", "status": "pending",
                        "tasks": []}])
    _f, _w = M._check_ado_parents(_homeless, _homeless["phases"])
    check("ap37 requireParent names the item that really has nowhere to go and "
          "not the one that declared a parent - the manifest-aware half of the "
          "warning `_manifest_ado` gave up when an absent parentWorkItem "
          "stopped meaning anything: %r" % (_w,),
          _f == [] and len([x for x in _w if "requireParent" in x]) == 1
          and "P2" in _w[-1] and "P1" not in _w[-1])
    _covered = _plan({"phaseWorkItems": False,
                      "conventions": {"requireParent": True}},
                     [{"id": "P1", "title": "P1", "status": "pending",
                       "adoParent": {"id": 41}, "tasks": []},
                      {"id": "P2", "title": "P2", "status": "pending",
                       "adoParent": {"id": 42}, "tasks": []}])
    check("ap38 ...and a plan where every phase declares one is SILENT, with "
          "no meta.ado.parentWorkItem anywhere - the config the old blanket "
          "warning called broken: %r"
          % (M._check_ado_parents(_covered, _covered["phases"]),),
          M._check_ado_parents(_covered, _covered["phases"]) == ([], []))

    # --- the board demands what the connector cannot supply ---------------------
    # `_covered` is the fixture on purpose: every phase declares its own parent,
    # so `_require_parent_warnings` is silent over it and any warning below is
    # the BUG one and not that one leaking. Push creates a bug card with no
    # parent link at all, so on this board those creates were refused at push
    # time and the validator - whose inventory call deliberately omits bugs -
    # could not see it coming.
    def _withbugs(plan, bugs):
        out = dict(plan)
        out["bugs"] = bugs
        return out

    _bugged = _withbugs(_covered, [{"id": "BUG-1", "title": "x", "status": "open"},
                                   {"id": "BUG-2", "title": "y", "status": "open",
                                    "ado": {"id": 900}}])
    _f, _w = M._check_ado_parents(_bugged, _bugged["phases"])
    # Joined rather than indexed, here and below. A mutation that stops the
    # warning firing leaves this list EMPTY, and `_w[-1]` would raise inside the
    # case rather than failing it - taking every case after this one, and their
    # unprinted output, down with it. That happened while proving these red.
    _said = "".join(_w)
    check("ap43 requireParent draws a warning about the UNLINKED bug and names "
          "it, because a push would create that card outside the backlog this "
          "board requires everything to sit in: %r" % (_w,),
          _f == [] and len([x for x in _w if "requireParent" in x]) == 1
          and "BUG-1" in _said)
    check("ap44 ...and NOT about the linked one, which a push only ever "
          "UPDATES - the same reason its neighbour is a warning rather than a "
          "finding, applied to which items it counts: %r" % (_said[-90:],),
          "BUG-1" in _said and "BUG-2" not in _said)
    check("ap45 ...as a WARNING, so validate() still calls that manifest VALID "
          "- a board whose standard this connector cannot fully meet is a gap "
          "to report before the push, not a file to refuse: %r"
          % (_rules.validate(_bugged)[0],),
          _rules.validate(_bugged)[0] == []
          and len([x for x in _rules.validate(_bugged)[1]
                   if "not linked yet" in x]) == 1)
    # THE SECOND DIRECTION, twice. A check that fired unconditionally would
    # light up on both of these and every case above would still pass.
    _all_linked = _withbugs(_covered, [{"id": "BUG-1", "title": "x",
                                        "status": "open", "ado": {"id": 901}}])
    check("ap46 a plan whose bugs are ALL linked is silent, because nothing is "
          "about to be created without a parent on their account: %r"
          % (M._check_ado_parents(_all_linked, _all_linked["phases"]),),
          M._check_ado_parents(_all_linked, _all_linked["phases"]) == ([], []))
    _no_rule = _withbugs(
        _plan({"phaseWorkItems": False}, _covered["phases"]),
        [{"id": "BUG-1", "title": "x", "status": "open"}])
    check("ap47 ...and so is the SAME unlinked bug on a board that never asked "
          "for a parent - the warning is about the board's rule, not about a "
          "bug having no parent, which is normal: %r"
          % (M._check_ado_parents(_no_rule, _no_rule["phases"]),),
          M._check_ado_parents(_no_rule, _no_rule["phases"]) == ([], []))

    # --- stored against derived -----------------------------------------------
    # A phase signed off with nothing storing its status, and a bug whose fix task
    # is done while it still reads triaged: both are VALID plans, and both answer a
    # raw reader wrongly. So each is a WARNING - never a finding, which would turn
    # every plan written before the verbs stored these values red on upgrade - and
    # each names the one command that settles the plan.
    _stale = {"meta": {"version": 2},
              "phases": [{"id": "P1", "title": "One", "status": "in_progress",
                          "review": {"status": "passed"},
                          "tasks": [{"id": "P1.1", "title": "t", "status": "done",
                                     "commit": "abc1234", "bugId": "BUG-1"}]},
                         {"id": "P2", "title": "Two", "status": "in_progress",
                          "branch": "feature/p2", "review": {"status": "passed"},
                          "tasks": [{"id": "P2.1", "title": "t",
                                     "status": "done"}]}],
              "bugs": [{"id": "BUG-1", "title": "b", "status": "triaged",
                        "taskId": "P1.1", "fixedIn": None}],
              "fileIndex": {}}
    _sf, _sw = M._check_derived(_stale)
    check("sd1 a stored status the derivation answers differently is a WARNING, "
          "one per record in the `<kind> <id>: <body>` shape, naming the field, the "
          "stored value, what it derives, the basis and the settle command - and no "
          "finding: %r" % (_sw,),
          _sf == [] and len(_sw) == 3
          and _sw[0].startswith("phase P1: stored status is in_progress while "
                                "every task is terminal")
          and "so it derives done" in _sw[0]
          and _sw[1].startswith("bug BUG-1: stored status is triaged while its fix "
                                "task is done, so it derives fixed")
          and _sw[2].startswith("bug BUG-1: stored fixedIn is empty")
          and all(M.SETTLE_COMMAND in w for w in _sw))
    _cx = {"meta": {"version": 2}, "fileIndex": {}, "phases": [
        {"id": "P1", "title": "One", "status": "in_progress", "tasks": [
            {"id": "P1.1", "title": "t", "status": "cancelled",
             "bugId": "BUG-1"}]}],
           "bugs": [{"id": "BUG-1", "title": "b", "status": "in_progress",
                     "taskId": "P1.1", "fixedIn": None}]}
    _cf, _cw = M._check_derived(_cx)
    check("sd1b the derived-status warning for a bug linked to a CANCELLED task "
          "says its fix task is cancelled, derives triaged, and the basis "
          "line from `bug_basis` words it the same: %r" % (_cw,),
          _cf == [] and len(_cw) == 1
          and _cw[0].startswith("bug BUG-1: stored status is in_progress while "
                                "its fix task is cancelled, so it derives triaged")
          and "is done" not in _cw[0].split(", so it derives")[0]
          and _mio.derived_disagreements(_cx)[0]["basis"]
          == "fix task P1.1 is cancelled")
    check("sd2 ...and a signed-off phase whose branch has not merged is NOT named: "
          "its derivation still answers in_progress, and the case goes red when "
          "the check reads a verdict alone as done: %r" % (_sw,),
          not any(w.startswith("phase P2") for w in _sw))
    check("sd3 ...and validate() carries them as warnings, so the plan stays VALID",
          _rules.validate(_stale)[0] == []
          and len([w for w in _rules.validate(_stale)[1]
                   if M.SETTLE_COMMAND in w]) == 3)
    # THE SHAPE IS WHAT KEEPS A STALE PLAN'S OUTPUT SHORT: many records moving the
    # same way share one body, and the renderer every verb prints through collapses
    # them to one line with a count, the first ids and the --verbose pointer.
    import _warning_groups as _wg                  # noqa: E402
    _many = {"meta": {"version": 2}, "fileIndex": {}, "bugs": [],
             "phases": [{"id": "P%d" % n, "title": "t", "status": "in_progress",
                         "review": {"status": "passed"},
                         "tasks": [{"id": "P%d.1" % n, "title": "t",
                                    "status": "done"}]} for n in range(1, 11)]}
    _mw = M._check_derived(_many)[1]
    _mc = _wg.collapse(_mw, _many)
    check("sd5 a plan with many stale phases prints ONE collapsed line - a count, the "
          "first ids, the --verbose pointer - rather than a line or a list per "
          "record: %r" % (_mc,),
          len(_mw) == 10 and len(_mc) == 1 and "more" in _mc[0]
          and "--verbose" in _mc[0] and "P10" not in _mc[0])
    _settled = {"meta": {"version": 2},
                "phases": [dict(_stale["phases"][0], status="done"),
                           _stale["phases"][1]],
                "bugs": [dict(_stale["bugs"][0], status="fixed",
                              fixedIn="abc1234")],
                "fileIndex": {}}
    check("sd4 SECOND DIRECTION: the same plan with the derived values stored is "
          "silent - the case that goes red when the warning fires unconditionally: "
          "%r" % (M._check_derived(_settled),),
          M._check_derived(_settled) == ([], []))

    # --- a review finding's heldBy names a task ---
    _hp = [{"id": "P0", "status": "in_progress",
            "tasks": [{"id": "P0.1", "status": "pending"}],
            "review": {"findings": [{"id": "P0-R1", "heldBy": "P0.9"},
                                    {"id": "P0-R2", "heldBy": "P0.1"}]}}]
    f, w = M._check_refs_and_cycles(_hp, _index(phase_ids=["P0"],
                                               task_ids=["P0.1"]))
    _hx = [x for x in w if "heldBy" in x]
    check("mc-hb1 RED-FIRST: a finding whose heldBy names no task is a WARNING "
          "with a stable code, like a dangling fixTask; one naming a task of the "
          "plan is silent: %r" % ((f, w),),
          f == [] and len(_hx) == 1 and len(w) == 1
          and _output.finding_code(_hx[0]) == "crossrefs.held_by.unresolved"
          and "P0-R1" in _hx[0] and "P0.9" in _hx[0])


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__manifest_crossrefs.py --selftest\n")
    raise SystemExit(2)
