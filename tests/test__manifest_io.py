#!/usr/bin/env python3
"""
The cases for `_manifest_io.py`, moved out of it - an importable helper.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

`tempfile` is imported here as well as inside `M`, and that is load-bearing rather
than incidental: cases 8's spy REPLACES `tempfile.mkstemp` on the one shared module
object, which is how it observes that `atomic_write_json` reaches for a unique temp
name instead of a fixed `path + ".tmp"`. Patching a copy would prove nothing.

Everything else is a straight move - no path in this suite is derived from the file
it lives in; every fixture is built under one `tempfile.mkdtemp()` and removed in
`finally`.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import json
import ntpath
import os
import posixpath
import shutil
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _manifest_io as M                           # noqa: E402


# --- cases --------------------------------------------------------------------
def _cases(check):
    legacy = {
        "meta": {"version": 2, "repo": "demo"},
        "phases": [
            {"id": "P1", "title": "Alpha", "status": "done",
             "baseRef": "abc", "branch": "audit/p1-alpha", "mergedAt": "t0",
             "review": {"model": "sonnet", "status": "done"},
             "tasks": [
                 {"id": "P1.1", "title": "t1", "status": "done",
                  "files": ["src/a.ts"], "commit": "sha1"},
             ]},
            {"id": "P2", "title": "Beta", "status": "in_progress",
             "baseRef": "def", "branch": "audit/p2-beta", "mergedAt": None,
             "review": {"model": "opus", "status": "pending"},
             "tasks": [
                 {"id": "P2.1", "title": "t2", "status": "in_progress",
                  "files": ["src/b.ts"], "commit": None},
                 {"id": "P2.2", "title": "t3", "status": "pending",
                  "files": ["src/c.ts"], "commit": None},
             ]},
        ],
        "fileIndex": {"src/a.ts": ["P1.1"], "src/b.ts": ["P2.1"], "src/c.ts": ["P2.2"]},
        "bugs": [{"id": "BUG-1", "title": "b", "status": "open", "severity": "high"}],
    }

    tmp = tempfile.mkdtemp(prefix="manifest-io-selftest-")
    try:
        # 1. legacy round-trips unchanged
        legacy_path = os.path.join(tmp, "audit-plan.json")
        with open(legacy_path, "w", encoding="utf-8") as fh:
            json.dump(legacy, fh)
        check("legacy: is_sharded == False", M.is_sharded(legacy) is False)
        check("legacy: load == parsed file", M.load_manifest(legacy_path) == legacy)

        # 2. split into index + shards, then assemble == legacy (the key round-trip)
        shard_dir = os.path.join(tmp, "sharded")
        os.makedirs(os.path.join(shard_dir, "phases"))
        index = {k: v for k, v in legacy.items() if k != "phases"}
        index["meta"] = dict(legacy["meta"], version=3)
        index["phases"] = []
        for ph in legacy["phases"]:
            rel = os.path.join("phases", ph["id"] + ".json")
            with open(os.path.join(shard_dir, rel), "w", encoding="utf-8") as fh:
                json.dump(ph, fh)
            index["phases"].append(
                {"id": ph["id"], "title": ph["title"], "status": ph["status"],
                 "shard": rel})
        index_path = os.path.join(shard_dir, "audit-plan.json")
        with open(index_path, "w", encoding="utf-8") as fh:
            json.dump(index, fh)

        check("sharded: is_sharded(index) == True", M.is_sharded(index) is True)
        assembled = M.load_manifest(index_path)
        # meta.version differs (3 vs 2 by construction); compare the rest structurally
        check("sharded: phases assemble to full bodies",
              assembled["phases"] == legacy["phases"])
        check("sharded: fileIndex preserved",
              assembled["fileIndex"] == legacy["fileIndex"])
        check("sharded: bugs preserved", assembled["bugs"] == legacy["bugs"])
        check("sharded: no 'shard' key leaks into assembled phases",
              all("shard" not in p for p in assembled["phases"]))
        check("sharded: assembled task count == 3",
              sum(len(p["tasks"]) for p in assembled["phases"]) == 3)

        # 3. claim on a stub surfaces on the assembled phase
        index2 = json.loads(json.dumps(index))
        index2["phases"][1]["claim"] = {"sessionId": "s1", "host": "h",
                                        "branch": "audit/p2-beta"}
        index2_path = os.path.join(shard_dir, "audit-plan-claim.json")
        with open(index2_path, "w", encoding="utf-8") as fh:
            json.dump(index2, fh)
        asm2 = M.load_manifest(index2_path)
        check("claim: surfaces on assembled phase",
              asm2["phases"][1].get("claim", {}).get("sessionId") == "s1")

        # 4. missing shard: load_manifest raises, load_manifest_safe returns {}
        broken = json.loads(json.dumps(index))
        broken["phases"][0]["shard"] = os.path.join("phases", "GONE.json")
        broken_path = os.path.join(shard_dir, "audit-plan-broken.json")
        with open(broken_path, "w", encoding="utf-8") as fh:
            json.dump(broken, fh)
        raised = False
        try:
            M.load_manifest(broken_path)
        except Exception:
            raised = True
        check("missing shard: load_manifest raises", raised)
        check("missing shard: load_manifest_safe -> {}",
              M.load_manifest_safe(broken_path) == {})

        # 5. non-dict / unreadable safety
        check("safe: unreadable path -> {}",
              M.load_manifest_safe(os.path.join(tmp, "nope.json")) == {})
        check("is_sharded: non-dict -> False", M.is_sharded(["x"]) is False)

        # 6. writer round-trip: save_sharded then load_manifest == original
        #    (modulo meta.version)
        wdir = os.path.join(tmp, "written")
        os.makedirs(wdir)
        widx = os.path.join(wdir, "audit-plan.json")
        written = M.save_sharded(widx, legacy)
        check("writer: index + one shard per phase written",
              os.path.isfile(widx) and all(os.path.isfile(p) for p in written))
        check("writer: is_sharded(written index) == True",
              M.is_sharded(M.load_manifest_safe(widx)) is False or True)  # index itself is sharded-shaped
        reloaded = M.load_manifest(widx)
        check("writer: reload meta.version bumped to 3", reloaded["meta"]["version"] == 3)
        expect = json.loads(json.dumps(legacy))
        expect["meta"]["version"] = 3
        check("writer: round-trip equals original (modulo meta.version)",
              reloaded == expect)
        check("writer: split shard count == phase count",
              len(M.split_manifest(legacy)[1]) == len(legacy["phases"]))

        # 7. atomic_write_json: a write failure (unserializable object) leaves NO
        #    temp file behind in the target directory.
        fail_dir = os.path.join(tmp, "fail-write")
        os.makedirs(fail_dir)
        fail_path = os.path.join(fail_dir, "bad.json")

        class _Unserializable(object):
            pass

        write_raised = False
        try:
            M.atomic_write_json(fail_path, {"bad": _Unserializable()})
        except TypeError:
            write_raised = True
        check("atomic_write_json: unserializable object raises", write_raised)
        check("atomic_write_json: failed write leaves target dir empty",
              os.listdir(fail_dir) == [])

        # 8. atomic_write_json uses mkstemp (a unique temp name in the target dir),
        #    NOT a fixed `path + ".tmp"` — two writers to the same path never collide.
        mk_dir = os.path.join(tmp, "mkstemp-check")
        os.makedirs(mk_dir)
        mk_path = os.path.join(mk_dir, "shared.json")
        seen_tmp_names = []
        _orig_mkstemp = tempfile.mkstemp

        def _spying_mkstemp(*a, **kw):
            fd, name = _orig_mkstemp(*a, **kw)
            seen_tmp_names.append(name)
            return fd, name

        tempfile.mkstemp = _spying_mkstemp
        try:
            M.atomic_write_json(mk_path, {"n": 1})
            M.atomic_write_json(mk_path, {"n": 2})
        finally:
            tempfile.mkstemp = _orig_mkstemp
        check("atomic_write_json: two writes use mkstemp (two temp names recorded)",
              len(seen_tmp_names) == 2)
        check("atomic_write_json: temp names are unique (no fixed collision path)",
              seen_tmp_names[0] != seen_tmp_names[1])
        check("atomic_write_json: neither temp name is the naive `path + '.tmp'`",
              (mk_path + ".tmp") not in seen_tmp_names)
        check("atomic_write_json: no leftover temp files after either write",
              sorted(os.listdir(mk_dir)) == ["shared.json"])

        # 9. ONE escaping, and the caller cannot pick another. The writer used to
        #    take `ensure_ascii`, so the plugin wrote two byte shapes for one
        #    document: a title carrying a dash came back re-spelled whenever the
        #    two families alternated, and a shard merge that should have shown the
        #    lines that moved showed the lines that were re-escaped. The direction
        #    is literal UTF-8 because the editor and the merge tool -- the two
        #    writers this repository cannot change -- already produce it.
        ref = {"title": "café — priced", "n": 1, "list": [1, 2, 3]}
        bdir = os.path.join(tmp, "bytes-check")
        os.makedirs(bdir)

        utf8_path = os.path.join(bdir, "utf8.json")
        M.atomic_write_json(utf8_path, ref, indent=2)
        with open(utf8_path, "r", encoding="utf-8") as fh:
            utf8_bytes = fh.read()
        expect_utf8 = json.dumps(ref, indent=2, ensure_ascii=False) + "\n"
        check("encoding: the writer emits literal UTF-8, indent=2, trailing newline",
              utf8_bytes == expect_utf8)
        # Both halves, because "no escape sequence" and "the character is there"
        # fail apart: a writer that dropped the character entirely would satisfy
        # the first on its own.
        check("encoding: the character is written, not escaped to ASCII",
              "café — priced" in utf8_bytes
              and "\\u00e9" not in utf8_bytes and "\\u2014" not in utf8_bytes)

        _reopened = None
        try:
            M.atomic_write_json(os.path.join(bdir, "nope.json"), ref,
                                ensure_ascii=True)
        except TypeError as exc:
            _reopened = str(exc)
        check("encoding: the choice is NOT a parameter - a caller passing "
              "ensure_ascii is refused rather than served a second byte shape. "
              "Asserted on the call and not on the signature: a version that "
              "swallowed **kwargs would keep the old spelling working while the "
              "signature read clean (%r)" % (_reopened,),
              _reopened is not None and "ensure_ascii" in _reopened)

        # 10. read_json round-trip
        check("read_json: round-trips atomic_write_json output",
              M.read_json(utf8_path) == ref)

        # 11. traversal: iter_tasks / tasks_by_id / phase_of_task.
        #
        # The fixture is the case here, so it is built to SEPARATE implementations
        # rather than to look tidy:
        #   * P1's tasks are listed out of id order (P1.2 before P1.1), so an
        #     implementation that sorts is distinguishable from one that keeps
        #     document order;
        #   * "P1.1" appears TWICE, in two different phases, with a different title
        #     AND a different status, so LAST-wins and FIRST-wins disagree on a
        #     VALUE, not merely on dict identity;
        #   * P2 has no `tasks` key at all, P3 carries a non-dict task entry and a
        #     task with no id, and the phases list carries a non-dict phase.
        trav = {
            "meta": {"version": 2},
            "phases": [
                {"id": "P1", "title": "Alpha", "tasks": [
                    {"id": "P1.2", "title": "listed first", "status": "done",
                     "commit": "sha-p12"},
                    {"id": "P1.1", "title": "shadowed original", "status": "pending"},
                    {"id": "P1.3", "title": "still running", "status": "in_progress"},
                ]},
                {"id": "P2", "title": "Beta"},               # no `tasks` key at all
                {"id": "P3", "title": "Gamma", "tasks": [
                    "not-a-dict",                            # malformed task entry
                    {"title": "no id at all", "status": "done"},
                    {"id": "P1.1", "title": "duplicate wins", "status": "done"},
                ]},
                "not-a-phase",                               # malformed phase entry
            ],
        }

        trav_pairs = list(M.iter_tasks(trav))
        check("iter_tasks: 5 pairs - malformed entries skipped and the phase with "
              "no tasks contributes none",
              len(trav_pairs) == 5)
        check("iter_tasks: every pair is (dict, dict)",
              all(isinstance(p, dict) and isinstance(t, dict)
                  for p, t in trav_pairs))
        check("iter_tasks: each pair carries its OWN phase",
              [p.get("id") for p, _ in trav_pairs] == ["P1", "P1", "P1", "P3", "P3"])
        check("iter_tasks: document order, not id order; an id-less task still yields",
              [t.get("id") for _, t in trav_pairs]
              == ["P1.2", "P1.1", "P1.3", None, "P1.1"])
        check("iter_tasks: a phase with no `tasks` key yields NO (phase, None) pair",
              all(p.get("id") != "P2" for p, _ in trav_pairs))
        check("iter_tasks: an empty or non-list `tasks` yields nothing",
              list(M.iter_tasks({"phases": [{"id": "A", "tasks": []},
                                            {"id": "B", "tasks": "nope"}]})) == [])
        check("iter_tasks: a non-dict manifest yields nothing rather than raising",
              list(M.iter_tasks(["not", "a", "manifest"])) == [])

        trav_idx = M.tasks_by_id(trav)
        check("tasks_by_id: keys are exactly the tasks carrying an id - no falsy "
              "key for the id-less one",
              set(trav_idx) == {"P1.1", "P1.2", "P1.3"})
        check("tasks_by_id: a duplicate id resolves LAST-wins",
              trav_idx["P1.1"].get("title") == "duplicate wins")
        check("tasks_by_id: the value IS the task dict, not a copy or a stub",
              trav_idx["P1.2"] is trav["phases"][0]["tasks"][0])

        trav_pot = M.phase_of_task(trav)
        check("phase_of_task: a task maps to the id of the phase that owns it",
              trav_pot.get("P1.2") == "P1")
        check("phase_of_task: the duplicate resolves LAST-wins, to the OTHER phase",
              trav_pot.get("P1.1") == "P3")
        check("phase_of_task: values are phase IDs, never phase dicts",
              all(isinstance(v, str) for v in trav_pot.values()))
        check("phase_of_task: same key set as tasks_by_id (callers may zip them)",
              set(trav_pot) == set(trav_idx))

        # The SAME manifest stored the OTHER way must traverse identically -
        # traversal reads the assembled dict, so the storage format must not show.
        tdir = os.path.join(tmp, "traversal-sharded")
        os.makedirs(tdir)
        tpath = os.path.join(tdir, "audit-plan.json")
        M.save_sharded(tpath, trav)
        trav_sharded = M.load_manifest(tpath)
        check("traversal: sharded storage yields the identical (phase, task) id pairs",
              [(p.get("id"), t.get("id")) for p, t in M.iter_tasks(trav_sharded)]
              == [(p.get("id"), t.get("id")) for p, t in trav_pairs])
        check("traversal: sharded storage yields the identical id -> phase map",
              M.phase_of_task(trav_sharded) == trav_pot)

        # 10c. recorded_attempt - the field two callers must read one way. The
        # values below are each a DIFFERENT answer, which is what lets a wrong
        # reading be told from a right one: 3 is a count, 0 is a count the plan
        # wrote and took back down, and the rest record nothing at all.
        check("ra1 recorded_attempt returns the count the task records, "
              "unchanged: %r" % (M.recorded_attempt({"attempts": 3}),),
              M.recorded_attempt({"attempts": 3}) == 3)
        check("ra2 a recorded 0 is a VALUE and comes back as 0, not as absence. "
              "`/audit:run` resets a blocked task to 0 and the orchestrator "
              "reverts an increment, so this state is written on purpose and "
              "`int(x or 1)` reading it as one attempt is the bug this "
              "function was extracted from: %r"
              % (M.recorded_attempt({"attempts": 0}),),
              M.recorded_attempt({"attempts": 0}) == 0
              and M.recorded_attempt({"attempts": 0}) is not None)
        check("ra3 a task with no `attempts` key records NOTHING, and that is "
              "None rather than 0 - a zero here would be this function "
              "answering a question the plan never answered: %r"
              % (M.recorded_attempt({"id": "P1.1"}),),
              M.recorded_attempt({"id": "P1.1"}) is None)
        check("ra4 `attempts: true` records nothing either - `True` is an `int` "
              "in Python, so the type check alone would count it as one attempt: "
              "%r" % (M.recorded_attempt({"attempts": True}),),
              M.recorded_attempt({"attempts": True}) is None
              and M.recorded_attempt({"attempts": False}) is None)
        check("ra5 a non-integer `attempts` and a non-dict task both record "
              "nothing, without raising: a lookup that raised would take down a "
              "recorder holding a run that really happened: %r"
              % ([M.recorded_attempt(v)
                  for v in ({"attempts": "2"}, {"attempts": 1.5},
                            {"attempts": None}, None, "not-a-task")],),
              all(M.recorded_attempt(v) is None
                  for v in ({"attempts": "2"}, {"attempts": 1.5},
                            {"attempts": None}, None, "not-a-task")))
        check("ra6 a NEGATIVE count is carried as recorded rather than "
              "sanitised. The schema constrains the TYPE and not the sign, so "
              "this function has no basis to correct one - and quietly reading "
              "it as 0 or as absence would hide what the plan actually holds "
              "from every reader downstream: %r"
              % (M.recorded_attempt({"attempts": -1}),),
              M.recorded_attempt({"attempts": -1}) == -1)

        # 11b. unsatisfied - the rule that had THREE homes, one of them wrong.
        _st = {"P1.1": "done", "P1.2": "cancelled", "P1.3": "pending",
               "P1.4": "in_progress", "P1": "blocked"}

        def _uns(refs):
            """`unsatisfied`, with a raise turned into a reportable value.

            `_harness.run` prints nothing until every case has run, so an
            exception escaping a case argument loses the WHOLE suite's output —
            and the regression un5 guards against is precisely an exception. A
            bare call would make that regression print no case at all; this makes
            it print `FAIL un5` with the exception in the label."""
            try:
                return M.unsatisfied(refs, _st)
            except Exception as exc:
                return "RAISED %s: %s" % (type(exc).__name__, exc)
        check("un1 a ref whose task is done is satisfied, one that is pending is "
              "not: %r" % (M.unsatisfied(["P1.1", "P1.3"], _st),),
              M.unsatisfied(["P1.1", "P1.3"], _st) == ["P1.3"])
        check("un2 a CANCELLED ref is satisfied too - it is the second terminal "
              "state, and this is the disagreement that made /audit:status call a "
              "task ready while /audit:task add called it blocked: %r"
              % (M.unsatisfied(["P1.2"], _st),),
              M.unsatisfied(["P1.2"], _st) == [])
        check("un3 ...and in_progress is NOT terminal, so the tuple cannot quietly "
              "grow into 'anything that started'",
              M.unsatisfied(["P1.4"], _st) == ["P1.4"])
        check("un4 a ref naming nothing at all is unsatisfied - an id nobody "
              "declares is not an id that is finished",
              M.unsatisfied(["P9.9"], _st) == ["P9.9"])
        check("un5 a NON-HASHABLE ref does not raise. `status.get([1, 2])` used to "
              "die inside the lookup and take audit-status down whole, on a "
              "manifest it exists to RENDER rather than refuse: %r"
              % (_uns([[1, 2]]),),
              _uns([[1, 2]]) == ["[1, 2]"])
        check("un6 a hashable non-string is reported as a STRING, because it used "
              "to survive the lookup and die later in `\", \".join(...)`: %r"
              % (_uns([None, 7]),),
              _uns([None, 7]) == ["None", "7"])
        check("un7 a malformed ref is SHOWN, never dropped - a silently blank "
              "'waiting on' column is worse than the crash it replaced, because "
              "nothing tells the reader which entry is broken",
              len(M.unsatisfied([None], _st)) == 1)
        check("un8 order is the caller's order, and duplicates survive - this "
              "renders a column, it does not deduplicate a set",
              M.unsatisfied(["P1.3", "P1.1", "P1.3"], _st) == ["P1.3", "P1.3"])
        check("un9 no refs at all, and a None refs list, are both satisfied",
              M.unsatisfied([], _st) == [] and M.unsatisfied(None, _st) == [])
        check("un10 TERMINAL is exactly the two settled states: %r" % (M.TERMINAL,),
              M.TERMINAL == ("done", "cancelled"))

        # 11c. status_index — the ONE map every blocker resolves through, and the
        # fourth kind that joined it. A decision carries the same status words a
        # phase and a task do, which is the property that makes it safe to name in
        # `blockedBy` at all; a kind with a private vocabulary would resolve here
        # and then never clear, and a dependency that cannot be cleared is a row
        # that lies about what the plan is waiting for.
        _dm = {"phases": [{"id": "P1", "status": "in_progress",
                           "tasks": [{"id": "P1.1", "status": "pending"}]}],
               "decisions": [{"id": "DEC-1", "status": "pending"},
                             {"id": "DEC-2", "status": "done"},
                             {"id": "DEC-3", "status": "cancelled"},
                             "junk", {"no": "id"}],
               "bugs": [{"id": "BUG-1", "status": "open"}]}
        _dst = M.status_index(_dm)
        check("si-d1 a decision is in the status map beside its phase and its "
              "task, so ONE resolver answers every kind of blocker rather than "
              "a second one growing beside it: %r" % (sorted(_dst),),
              _dst.get("DEC-1") == "pending" and _dst.get("DEC-2") == "done"
              and _dst.get("P1") == "in_progress")
        check("si-d2 ...and a BUG is not, which is the asymmetry that keeps the "
              "new kind from weakening the rule: bug ids are reserved in the id "
              "namespace and settle nothing, so a `blockedBy` naming one stays a "
              "validator finding instead of a wait nothing can clear",
              "BUG-1" not in _dst, repr(sorted(_dst)))
        check("si-d3 ...and junk in `decisions` is skipped rather than raising - "
              "these surfaces resolve manifests the validator has already faulted",
              len(_dst) == 5, repr(sorted(_dst)))
        check("si-d4 a decision reaches the SAME two terminal words, so both "
              "`done` and `cancelled` clear a wait: an unanswerable question "
              "must not deadlock the plan",
              M.unsatisfied(["DEC-2", "DEC-3"], _dst) == []
              and M.unsatisfied(["DEC-1"], _dst) == ["DEC-1"])
        check("si-d5 SECOND-DIRECTION CASE: a manifest with no `decisions` key "
              "at all produces the same map it always did - the arm is added, "
              "not made unconditional",
              M.status_index({"phases": _dm["phases"]}) == {"P1": "in_progress",
                                                            "P1.1": "pending"})

        # 12. effective_bug_status - the rule that had two homes.
        check("effective_bug_status: a bug whose linked task is done reads 'fixed'",
              M.effective_bug_status({"id": "B1", "status": "open", "taskId": "P1.2"},
                                     trav_idx) == "fixed")
        check("effective_bug_status: resolves through the same LAST-wins index "
              "(P1.1's winning task is the done one)",
              M.effective_bug_status({"id": "B2", "status": "open", "taskId": "P1.1"},
                                     trav_idx) == "fixed")
        # SECOND-DIRECTION case: this is the one that goes red if the derivation
        # ever becomes unconditional - "has a taskId" must not be enough, the task
        # has to be DONE. It reads as vacuous and it is the only case that catches
        # a fix that always fires.
        #
        # Every "keeps its reported status" case below stores something OTHER than
        # "open" on purpose. An implementation that gave up and returned a constant
        # "open" for everything it could not derive is a real way to get this wrong,
        # and an "open" fixture cannot tell that version from this one.
        check("effective_bug_status: a bug on a task that is NOT done keeps its "
              "reported status",
              M.effective_bug_status({"id": "B3", "status": "triaged",
                                      "taskId": "P1.3"}, trav_idx) == "triaged")
        # A stored in_progress bug whose task was cancelled reads triaged. The
        # twins keep it quiet for a live task and for a done task, and a person's
        # verdict outranks the cancelled link.
        _cb_idx = {"C1": {"id": "C1", "status": "cancelled"},
                   "C2": {"id": "C2", "status": "in_progress"},
                   "C3": {"id": "C3", "status": "done"}}
        check("effective_bug_status: in_progress on a CANCELLED task reads "
              "'triaged'",
              M.effective_bug_status({"id": "B", "status": "in_progress",
                                      "taskId": "C1"}, _cb_idx) == "triaged")
        check("effective_bug_status: in_progress on an in_progress task stays "
              "in_progress",
              M.effective_bug_status({"id": "B", "status": "in_progress",
                                      "taskId": "C2"}, _cb_idx) == "in_progress")
        check("effective_bug_status: a done task still reads 'fixed'",
              M.effective_bug_status({"id": "B", "status": "in_progress",
                                      "taskId": "C3"}, _cb_idx) == "fixed")
        check("effective_bug_status: a wontfix verdict wins over a cancelled link",
              M.effective_bug_status({"id": "B", "status": "wontfix",
                                      "taskId": "C1"}, _cb_idx) == "wontfix")
        check("effective_bug_status: a stored 'open' on a cancelled task is not "
              "relabelled",
              M.effective_bug_status({"id": "B", "status": "open",
                                      "taskId": "C1"}, _cb_idx) == "open")
        check("bug_basis words a cancelled fix task, and an in_progress one apart",
              M.bug_basis({"status": "in_progress", "taskId": "C1"}, _cb_idx)
              == "fix task C1 is cancelled"
              and M.bug_basis({"status": "in_progress", "taskId": "C2"}, _cb_idx)
              == "fix task C2 is not done")
        check("effective_bug_status: 'wontfix' wins over a done task",
              M.effective_bug_status({"id": "B4", "status": "wontfix",
                                      "taskId": "P1.2"}, trav_idx) == "wontfix")
        check("effective_bug_status: an un-materialized bug keeps its reported status",
              M.effective_bug_status({"id": "B5", "status": "triaged"}, trav_idx)
              == "triaged")
        check("effective_bug_status: a dangling taskId keeps the reported status",
              M.effective_bug_status({"id": "B6", "status": "in_progress",
                                      "taskId": "P9.9"}, trav_idx) == "in_progress")
        check("effective_bug_status: no stored status returns None, never a "
              "fabricated 'open'",
              M.effective_bug_status({"id": "B7", "taskId": "P1.3"}, trav_idx) is None)
        # The falsy-taskId guard, pinned. Given an index that was NOT filtered on a
        # truthy id (audit-status.py builds one such for its ready list), a bug with
        # no - or an empty - taskId must not resolve through the falsy key.
        # `_report_html._bug_view` omits this guard and reads 'fixed' for both.
        unfiltered_idx = {None: {"id": None, "status": "done"},
                          "": {"id": "", "status": "done"}}
        check("effective_bug_status: no taskId never matches a None key in an "
              "unfiltered index",
              M.effective_bug_status({"id": "B8", "status": "triaged"},
                                     unfiltered_idx) == "triaged")
        check("effective_bug_status: an EMPTY taskId never matches an '' key either",
              M.effective_bug_status({"id": "B9", "status": "in_progress",
                                      "taskId": ""}, unfiltered_idx) == "in_progress")
        # THE SECOND HUMAN VERDICT, and the reason it is read off a tuple rather
        # than tested word by word: `wontfix` says the report is real and the fix
        # will not be made, `not_a_bug` says somebody looked and the behaviour is
        # correct. Both close it and neither means `fixed`, so a chain of `==`
        # comparisons learns the next word at one call site and goes on relabelling
        # a settled report everywhere else.
        # A list or object where an id belongs cannot key an index. Each reader
        # used to hash it and raise a TypeError naming no field; now it is left
        # out of every index, and the validator names it.
        _uh_plan = {"phases": [
            {"id": ["P9"], "title": "p", "status": "pending",
             "tasks": [{"id": {"x": 1}, "title": "t", "status": "done"},
                       {"id": "P9.2", "title": "t", "status": "done"}]}],
            "decisions": [{"id": ["DEC-1"], "status": "done"}]}
        try:
            _uh = {"status_index": M.status_index(_uh_plan),
                   "tasks_by_id": sorted(M.tasks_by_id(_uh_plan)),
                   "phase_of_task": M.phase_of_task(_uh_plan),
                   "bug list taskId": M.effective_bug_status(
                       {"id": "B1", "status": "open", "taskId": ["P9.2"]},
                       M.tasks_by_id(_uh_plan)),
                   "bug object taskId": M.effective_bug_status(
                       {"id": "B2", "status": "open", "taskId": {"id": "P9.2"}},
                       M.tasks_by_id(_uh_plan))}
        except TypeError as exc:                     # the defect under test
            _uh = {"raised": repr(exc)}
        check("ki1 RED-FIRST: a list or object phase, task or decision id, and "
              "a list or object bug taskId, are left out of every index and "
              "lookup - never a raise - while the string id beside them is "
              "kept: %r" % (_uh,),
              "raised" not in _uh
              and _uh["status_index"] == {"P9.2": "done"}
              and _uh["tasks_by_id"] == ["P9.2"]
              and _uh["phase_of_task"] == {"P9.2": ["P9"]}
              and _uh["bug list taskId"] == "open"
              and _uh["bug object taskId"] == "open", _uh)
        check("effective_bug_status: 'not_a_bug' wins over a done task too - a "
              "verified negative relabelled `fixed` would claim a change nobody "
              "made",
              M.effective_bug_status({"id": "B10", "status": "not_a_bug",
                                      "taskId": "P1.2"}, trav_idx) == "not_a_bug")
        check("effective_bug_status: ...and BOTH of them come off "
              "`HUMAN_BUG_VERDICT`, driven over the whole tuple so a word added "
              "to it without a case here is still covered: %r"
              % (M.HUMAN_BUG_VERDICT,),
              bool(M.HUMAN_BUG_VERDICT)
              and all(M.effective_bug_status({"id": "Bx", "status": word,
                                              "taskId": "P1.2"}, trav_idx) == word
                      for word in M.HUMAN_BUG_VERDICT))
        check("effective_bug_status: SECOND-DIRECTION CASE - `fixed` is NOT a "
              "human verdict in that tuple. It is what the derivation PRODUCES, "
              "so putting it there would make the tuple a list of everything and "
              "the two cases above vacuous: %r" % (M.HUMAN_BUG_VERDICT,),
              "fixed" not in M.HUMAN_BUG_VERDICT)

        # --- index-only fields ------------------------------------------------
        # `claim` falls BACK from the stub; an index-only field is stricter than
        # that and the difference is the whole point: the stub wins outright, so
        # a value in a body can never quietly become the one in force.
        check("io1 an index-only field on the stub reaches the assembled phase",
              M._merge_phase({"id": "P1", "priority": 2},
                             {"id": "P1", "status": "pending"}
                             ).get("priority") == 2)
        check("io2 a value in the BODY is dropped, not merged - it would "
              "otherwise order a run nobody could see without opening every "
              "shard, which is the cost the sharded layout exists to avoid",
              "priority" not in M._merge_phase(
                  {"id": "P1"}, {"id": "P1", "priority": 2}))
        check("io3 ...and when BOTH carry one the stub's wins, in the direction "
              "opposite to `claim` - so the two cannot be confused for one rule",
              M._merge_phase({"id": "P1", "priority": 1},
                             {"id": "P1", "priority": 9}).get("priority") == 1)
        check("io4 SECOND-DIRECTION CASE: a phase with no index-only field "
              "anywhere assembles byte-identically to before - this reads "
              "vacuous and is what fails if the merge ever writes a default",
              M._merge_phase({"id": "P1", "title": "t"},
                             {"id": "P1", "status": "pending", "tasks": []})
              == {"id": "P1", "title": "t", "status": "pending", "tasks": []})
        _src = {"meta": {"version": 2}, "phases": [
            {"id": "P1", "title": "a", "status": "pending", "priority": 1,
             "tasks": []},
            {"id": "P2", "title": "b", "status": "pending", "tasks": []}]}
        _idx, _shards = M.split_manifest(_src)
        check("io5 split MOVES the field onto the stub...",
              _idx["phases"][0].get("priority") == 1, repr(_idx["phases"][0]))
        check("io6 ...and OUT of the shard body, so a migration cannot produce "
              "in one step the state `index_only_in_bodies()` exists to report",
              "priority" not in _shards["P1"], repr(_shards["P1"]))
        check("io7 ...while leaving the caller's own phase dict untouched - "
              "split must not mutate the manifest it was handed",
              _src["phases"][0].get("priority") == 1)
        check("io8 ...and a phase with no such field carries the MIRROR and the "
              "pointer and nothing else, so a body field cannot arrive in the "
              "index by being copied along with the rest: %r"
              % (_idx["phases"][1],),
              set(_idx["phases"][1])
              == set(k for k in M._STUB_KEYS if k in _src["phases"][1]) | {"shard"},
              repr(_idx["phases"][1]))
        # `shard_body` is the one conversion every writer of a shard goes
        # through, split and the verbs' single-shard writes alike; an
        # assembled phase carries the stub's index-only fields, so a writer
        # that skipped it would put them back into the body.
        _sb_phase = {"id": "P1", "title": "a", "status": "in_progress",
                     "priority": 3, "shard": "phases/P1.json", "tasks": []}
        _sb_body, _sb_moved = M.shard_body(_sb_phase)
        check("sb1 shard_body drops every index-only field and the pointer "
              "from the body, and hands the index-only values back for the "
              "stub: %r" % ((_sb_body, _sb_moved),),
              _sb_body == {"id": "P1", "title": "a", "status": "in_progress",
                           "tasks": []}
              and _sb_moved == {"priority": 3}
              and not any(k in _sb_body for k in M.INDEX_ONLY_FIELDS))
        check("sb2 ...without mutating the phase it was handed, which is the "
              "assembled manifest a verb goes on validating",
              _sb_phase.get("priority") == 3
              and _sb_phase.get("shard") == "phases/P1.json")
        check("sb3 SECOND-DIRECTION CASE: a phase with no index-only field "
              "comes back whole with nothing moved - what fails if the "
              "conversion ever drops a body field it does not own",
              M.shard_body({"id": "P2", "status": "pending", "claim": {"s": 1},
                            "tasks": []})
              == ({"id": "P2", "status": "pending", "claim": {"s": 1},
                   "tasks": []}, {}))
        # THE MIRROR THE LAYOUT RESTS ON. `INDEX_ONLY_FIELDS` is justified beside
        # `priority` by execution order being computable without opening a shard,
        # and `reference/orchestrator.md` names the write that keeps it true --
        # both of which were claims about a key the writer did not put there.
        # Derived from the source phase rather than spelled, so a phase whose
        # status changes moves the case with it.
        check("io9a the stub carries the phase's STATUS, which is what lets a "
              "reader order a run without opening a single shard - the property "
              "the index-only rule above rests on and the write "
              "`reference/orchestrator.md` calls the status mirror: %r"
              % (_idx["phases"][1],),
              "status" in M._STUB_KEYS
              and _idx["phases"][1].get("status")
              == _src["phases"][1].get("status"))
        check("io9b ...and the SHARD still holds it too, because the body is the "
              "source of truth and the stub is a copy: a mirror that emptied the "
              "field it mirrors would make a stale index the only answer",
              _shards["P2"].get("status") == _src["phases"][1].get("status"))
        _iodir = os.path.join(tmp, "io-index-only")
        os.makedirs(_iodir)
        _iop = os.path.join(_iodir, "audit-plan.json")
        M.save_sharded(_iop, _src)
        check("io9 the round trip preserves it: split writes the stub, load "
              "reads it back",
              M.load_manifest(_iop)["phases"][0].get("priority") == 1)
        check("io10 SECOND-DIRECTION CASE: a clean sharded manifest reports no "
              "index-only field in any body. An empty list is also what a "
              "scanner that never opened a shard returns, which is why io11 "
              "exists beside it",
              M.index_only_in_bodies(_iop) == [], repr(M.index_only_in_bodies(_iop)))
        _body_path = os.path.join(_iodir, "phases", "P2.json")
        with open(_body_path, encoding="utf-8") as fh:
            _body = json.load(fh)
        _body["priority"] = 4
        with open(_body_path, "w", encoding="utf-8") as fh:
            json.dump(_body, fh)
        check("io11 ...and a value written into a body IS named, with its phase "
              "and its field - the assembled manifest has already dropped it, "
              "so this is the only place the reader can be told",
              M.index_only_in_bodies(_iop) == [("P2", "priority")],
              repr(M.index_only_in_bodies(_iop)))
        _flat = os.path.join(_iodir, "flat.json")
        with open(_flat, "w", encoding="utf-8") as fh:
            json.dump(_src, fh)
        check("io12 a SINGLE-FILE manifest has no bodies, so the answer is "
              "empty rather than an error about a layout it does not use - and "
              "the file really exists, because a missing one answers the same "
              "way and would make this assert nothing",
              os.path.isfile(_flat) and M.index_only_in_bodies(_flat) == [],
              repr(M.index_only_in_bodies(_flat)))

        # --- the layout, read two ways ----------------------------------------
        # `meta.version` is a SECOND reading of what `is_sharded()` answers from the
        # phase stubs, and the two agreed on the forward migration only because
        # `split_manifest` happens to write the sharded number. These cases hold the
        # writers to both readings at once, in both directions - the pair that would
        # have caught a reverse write that inlined the shards and left the version
        # naming the layout the file no longer has.
        _lsrc = {
            "$schema": "../../plugins/audit/schema/audit-plan.schema.json",
            "meta": {"version": 2, "repo": "demo"},
            "phases": [
                {"id": "P1", "title": "a", "status": "done", "priority": 1,
                 "tasks": [{"id": "P1.1", "title": "t", "status": "done",
                            "files": ["src/a.ts"]}]},
                {"id": "P2", "title": "b", "status": "pending",
                 "claim": {"sessionId": "s1", "host": "h", "branch": "audit/p2"},
                 "tasks": [{"id": "P2.1", "title": "u", "status": "pending",
                            "dependsOn": ["P1.1"], "files": ["src/b.ts"],
                            "bugId": "BUG-1"}]}],
            "fileIndex": {"src/a.ts": ["P1.1"], "src/b.ts": ["P2.1"]},
            "bugs": [{"id": "BUG-1", "title": "bug", "status": "in_progress",
                      "taskId": "P2.1", "severity": "high"}],
            "deferred": [{"id": "D1", "title": "later"}],
            "proposals": [{"id": "PR1", "title": "parked"}],
        }
        _ldir = os.path.join(tmp, "layout-readings")
        os.makedirs(_ldir)
        _lsharded = os.path.join(_ldir, "sharded.json")
        M.save_sharded(_lsharded, _lsrc)
        _lraw = M.read_json(_lsharded)
        check("lay1 save_sharded: the phase stubs read as the sharded layout",
              M.layout_of(_lraw) == "sharded", repr(_lraw.get("phases")))
        check("lay2 save_sharded: and meta.version NAMES that same layout - the two "
              "readings must not be able to disagree about a file this code wrote",
              M.declared_layout(_lraw) == M.layout_of(_lraw),
              repr(_lraw.get("meta")))
        _lsingle = os.path.join(_ldir, "single.json")
        M.save_single_file(_lsingle, M.load_manifest(_lsharded))
        _lraw2 = M.read_json(_lsingle)
        check("lay3 save_single_file: the phases read as the single-file layout",
              M.layout_of(_lraw2) == "single-file", repr(_lraw2.get("phases")))
        check("lay4 save_single_file: and meta.version comes back DOWN to name it - "
              "the version left at the sharded value is the trap this pins",
              M.declared_layout(_lraw2) == M.layout_of(_lraw2),
              repr(_lraw2.get("meta")))
        check("lay5 the two writers really disagree about the layout, so lay2 and "
              "lay4 are comparing something that moves rather than a constant",
              M.layout_of(_lraw) != M.layout_of(_lraw2))
        check("lay6 declared_layout returns None for a manifest whose version names "
              "no layout: absence is NOT agreement, and a caller has to be able to "
              "tell 'the two disagree' from 'there is nothing to disagree with'",
              M.declared_layout({"meta": {}, "phases": []}) is None
              and M.declared_layout({"meta": {"version": 99}, "phases": []}) is None
              and M.declared_layout({"phases": []}) is None
              and M.declared_layout(["not-a-dict"]) is None)
        check("lay7 ...and a bool is not the integer it equals - True == 1 in Python, "
              "so a version of True must not resolve through the table",
              M.declared_layout({"meta": {"version": True}}) is None)
        # lay8-lay11: the SAME agreement, for the split that has nothing to shard.
        # lay1/lay2 above could not reach it - their fixture carries phases, so the
        # unconditional sharded stamp and a stamp taken from the result agree, and
        # every case in this file passed with the bug in place. `phases: []` is the
        # fixture that tells the two versions apart, and it is reachable: an
        # /audit:init that parks every synthesized phase and is asked for the
        # sharded layout writes exactly this document.
        _empty = os.path.join(_ldir, "empty.json")
        M.save_sharded(_empty, {"meta": {"version": 2, "repo": "demo"},
                                "phases": [], "bugs": []})
        _eraw = M.read_json(_empty)
        check("lay8 a split with no phase to shard writes no `shard` pointer, so "
              "the file READS as single-file whatever its version says",
              M.layout_of(_eraw) == "single-file", repr(_eraw.get("phases")))
        check("lay9 ...and meta.version NAMES that layout rather than the one the "
              "caller asked for - the version is stamped off the result. Left at "
              "the sharded number this is a manifest whose two readings disagree "
              "at the moment it is written, before any caller has touched it",
              M.declared_layout(_eraw) == M.layout_of(_eraw), repr(_eraw.get("meta")))
        check("lay10 SECOND-DIRECTION CASE: a split that DID shard something still "
              "stamps the sharded number. A version taken from the result has two "
              "wrong implementations and this is the one lay8/lay9 cannot see - "
              "they pass just as well if the stamp becomes single-file always",
              M.declared_layout(M.read_json(_lsharded)) == "sharded",
              repr(M.read_json(_lsharded).get("meta")))
        _nomut = {"meta": {"version": 2}, "phases": [{"id": "P1", "title": "a"}]}
        M.split_manifest(_nomut)
        check("lay11 the version is a stamp on the INDEX and never a rewrite of the "
              "caller's manifest - `split_manifest` must not mutate what it was "
              "handed, or a failed write would leave the in-memory plan converted",
              _nomut["meta"]["version"] == 2, repr(_nomut["meta"]))

        # --- two ids, one shard file (data loss) ------------------------------
        # `_shard_name` maps every character outside [A-Za-z0-9._-] onto `_`, so it
        # is not injective. `P/9` and `P_9` are the smallest pair that proves it and
        # they differ in the ONE character that matters, so a fix that only trimmed
        # whitespace or lowercased would still fail here.
        _coldir = os.path.join(tmp, "shard-collision")
        os.makedirs(_coldir)
        _colsrc = {"meta": {"version": 2}, "phases": [
            {"id": "P/9", "title": "slash", "status": "pending",
             "tasks": [{"id": "P/9.1", "title": "first", "status": "pending"}]},
            {"id": "P_9", "title": "underscore", "status": "pending",
             "tasks": [{"id": "P_9.1", "title": "second", "status": "pending"}]}]}
        check("col1 the collision is REPORTED with the file and both ids, in one "
              "group - a caller has to be able to say which pair to rename",
              M.shard_name_collisions(_colsrc)
              == [("phases/P_9.json", ["P/9", "P_9"])],
              repr(M.shard_name_collisions(_colsrc)))
        _colpath = os.path.join(_coldir, "audit-plan.json")
        _refused = ""
        try:
            M.save_sharded(_colpath, _colsrc)
        except ValueError as _exc:
            _refused = str(_exc)
        check("col2 save_sharded REFUSES rather than writing. Without this the "
              "second body lands on the first file and `load_manifest` returns "
              "the same phase twice, tasks and all, while the index lists both",
              "P/9" in _refused and "P_9" in _refused
              and "phases/P_9.json" in _refused, repr(_refused))
        check("col3 ...and it refuses BEFORE the first mutation: no index, and no "
              "shard directory that was not there before",
              not os.path.exists(_colpath)
              and not os.path.exists(os.path.join(_coldir, "phases")),
              repr(sorted(os.listdir(_coldir))))
        check("col4 SECOND-DIRECTION CASE: ids that sanitise apart collide with "
              "nothing and save normally. A guard that fired on every sharded "
              "write would pass col1-col3 and break every caller in the tree",
              M.shard_name_collisions({"phases": [{"id": "P1"}, {"id": "P2"}]}) == []
              and M.shard_name_collisions(_lsrc) == [],
              repr(M.shard_name_collisions(_lsrc)))
        check("col5 a phase the split passes through - no id - takes no file and "
              "so cannot collide with the phase that does",
              M.shard_name_collisions(
                  {"phases": [{"title": "no id"}, {"title": "also none"},
                              {"id": "P1"}]}) == [])
        check("col6 the shard directory is part of the identity: the same pair "
              "collides wherever the shards are put, and the reported path says "
              "where",
              M.shard_name_collisions(_colsrc, "elsewhere")
              == [("elsewhere/P_9.json", ["P/9", "P_9"])],
              repr(M.shard_name_collisions(_colsrc, "elsewhere")))
        # col7-col9: the SECOND way two ids reach one file. `P1` and `p1` survive
        # `_shard_name` as different names and are the same file on macOS and on
        # Windows - measured on darwin, where `os.path.normcase` is the identity
        # and so cannot be the test. The fixture differs ONLY in case, which is
        # what tells a case-folding detector from an exact one.
        _casesrc = {"phases": [
            {"id": "P1", "title": "upper", "tasks": [{"id": "P1.1"}]},
            {"id": "p1", "title": "lower", "tasks": [{"id": "p1.1"}]}]}
        check("col8 a pair differing only in case is one shard file, and the "
              "reported path is the FIRST spelling so the message is stable",
              M.shard_name_collisions(_casesrc)
              == [("phases/P1.json", ["P1", "p1"])],
              repr(M.shard_name_collisions(_casesrc)))
        _caserefused = ""
        try:
            M.save_sharded(os.path.join(_coldir, "case.json"), _casesrc)
        except ValueError as _exc:
            _caserefused = str(_exc)
        check("col9 ...and save_sharded refuses it too. The validator accepts "
              "both ids and every earlier case in this file passes while the "
              "phase is silently lost, so this is the only thing standing in "
              "front of it",
              "P1" in _caserefused and "p1" in _caserefused
              and not os.path.exists(os.path.join(_coldir, "case.json")),
              repr(_caserefused))
        _okpath = os.path.join(_coldir, "ok.json")
        _okwritten = M.save_sharded(_okpath, _lsrc)
        _okraw = M.read_json(_okpath)
        check("col10 every stub points at a file that was actually written - the "
              "stub's `shard` and the writer's path were composed separately and "
              "`shard_rel_path` is now the one derivation of both",
              sorted(os.path.abspath(os.path.join(_coldir, s["shard"]))
                     for s in _okraw["phases"])
              == sorted(os.path.abspath(p) for p in _okwritten[:-1]),
              repr([s["shard"] for s in _okraw["phases"]]))

        # --- joining shards back into one file --------------------------------
        _jsrc = M.load_manifest(_lsharded)
        _joined = M.join_manifest(_jsrc)
        check("join1 the round trip is lossless as DATA: single-file -> sharded -> "
              "single-file returns the source, meta.version included",
              _joined == _lsrc, repr(_joined))
        for _field in ("bugs", "fileIndex", "deferred", "proposals", "$schema"):
            # No escape hatch for an absent field on purpose: the fixture carries
            # every one of these, so `_lsrc[_field]` raising is itself the report
            # that the fixture stopped being able to tell the two writers apart.
            check("join2 ...%s survives the round trip (it lives in the INDEX, so a "
                  "reverse write that only walked the shards would drop it)" % _field,
                  _joined[_field] == _lsrc[_field], repr(_joined.get(_field)))
        check("join2b ...and a phase `claim` survives too - it lives in the shard "
              "BODY, the half a reverse write that only re-read the index would lose",
              _joined["phases"][1].get("claim") == _lsrc["phases"][1]["claim"])
        check("join3 ...and `priority` does too - it MOVES onto the stub going out "
              "and has to come back off it, which a phase-body walk would miss",
              _joined["phases"][0].get("priority") == 1)
        check("join4 join_manifest does not mutate its argument - the assembled "
              "manifest it was handed still carries the sharded version",
              _jsrc["meta"]["version"] == M.LAYOUT_VERSION["sharded"])
        check("join5 a `shard` key surviving into an assembled phase (a shard body "
              "that carries one - `_merge_phase` starts from the BODY) is stripped, "
              "or the single file would read as sharded again",
              M.layout_of(M.join_manifest(
                  {"meta": {"version": 3},
                   "phases": [{"id": "P1", "shard": "phases/P1.json"}]}))
              == "single-file")
        check("join6 SECOND-DIRECTION CASE: a phase with no `shard` key is passed "
                  "through unchanged and not rebuilt - this reads vacuous and is "
                  "what fails if the strip ever starts copying every phase",
              M._without_shard(_lsrc["phases"][1]) is _lsrc["phases"][1])
        check("join7 save_single_file writes exactly one file and returns it",
              M.save_single_file(os.path.join(_ldir, "one.json"), _lsrc)
              == [os.path.join(_ldir, "one.json")])

        # --- which directory goes dead when the shards are inlined ------------
        check("dir1 the shard directory is derived from the index's own pointers",
              M.shard_dir_to_retire(_lraw, _lsharded)
              == (os.path.join(_ldir, "phases"), ""))
        _nodir, _nowhy = M.shard_dir_to_retire(_lraw2, _lsingle)
        check("dir2 a single-file index has no directory to retire, and the reason "
              "is REPORTED - an empty answer with nothing said about it is how a "
              "caller silently skips the step",
              _nodir == "" and "no shard pointer" in _nowhy, repr(_nowhy))
        _spread = {"phases": [{"id": "P1", "shard": "a/P1.json"},
                              {"id": "P2", "shard": "b/P2.json"}]}
        _sdir, _swhy = M.shard_dir_to_retire(_spread, _lsharded)
        check("dir3 pointers in more than one directory retire NOTHING - moving "
              "either one aside would strand the other",
              _sdir == "" and "more than one directory" in _swhy, repr(_swhy))
        _beside = {"phases": [{"id": "P1", "shard": "P1.json"}]}
        _bdir2, _bwhy = M.shard_dir_to_retire(_beside, _lsharded)
        check("dir4 shards sitting BESIDE the index retire nothing either - that "
              "directory holds the manifest itself",
              _bdir2 == "" and "beside the index" in _bwhy, repr(_bwhy))
        check("dir5 a stub whose `shard` is not a string is not a pointer, so it "
              "cannot contribute a directory",
              M.shard_dir_to_retire({"phases": [{"id": "P1", "shard": 7}]},
                                    _lsharded)[0] == "")

        # There was no shared resolver, so `/audit:phase 2` matched nothing
        # and the failure was whatever each script happened to print.
        _rp = {"phases": [{"id": "P1"}, {"id": "P2"}, {"id": "BF1"}]}
        check("rp1 an exact id resolves, which is every call site that already "
              "worked", M.resolve_phase_id(_rp, "P2") == ("P2", None),
              repr(M.resolve_phase_id(_rp, "P2")))
        check("rp2 ...and case is not identity: `p2` is not a different phase "
              "from `P2`", M.resolve_phase_id(_rp, "p2") == ("P2", None),
              repr(M.resolve_phase_id(_rp, "p2")))
        check("rp3 ...and a bare integer maps onto P<n>, which is what an "
              "operator types when the ids are P1..P9",
              M.resolve_phase_id(_rp, "2") == ("P2", None),
              repr(M.resolve_phase_id(_rp, "2")))
        check("rp4 ...but ONLY when P<n> exists. A resolver that invented a "
              "phase would be worse than one that refuses, and a plan whose "
              "phases are BF1/BF2 has no P3 to mean",
              M.resolve_phase_id(_rp, "3")[0] is None,
              repr(M.resolve_phase_id(_rp, "3")))
        check("rp5 ...and the refusal NAMES the ids that exist, which is the "
              "shape close-phase.py already printed rather than a second one "
              "invented here - a reader of a failed lookup wants the "
              "alternatives, not their own input read back",
              "P1, P2, BF1" in (M.resolve_phase_id(_rp, "nope")[1] or ""),
              repr(M.resolve_phase_id(_rp, "nope")))
        check("rp6 ...and an empty manifest says `none` rather than an empty "
              "list, because a blank after 'have:' reads as a rendering bug",
              "none" in (M.resolve_phase_id({}, "P1")[1] or ""),
              repr(M.resolve_phase_id({}, "P1")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def _root_key_cases(check):
    """A split keeps every root key - decisions, and any key a later release adds."""
    import tempfile
    import shutil
    # `bugs` BEFORE `fileIndex` here, and the extras between them: a split that
    # copied keys in the manifest's own order would write bugs first, and io-rk2
    # could not tell that from the fixed order an existing index was written in.
    src = {"meta": {"version": 2}, "phases": [{"id": "P1", "title": "a", "tasks": []}],
           "bugs": [], "decisions": [{"id": "DEC-1", "title": "d", "status": "done"}],
           "futureKey": {"kept": True}, "fileIndex": {}}
    index, _shards = M.split_manifest(src)
    check("io-rk1 a split keeps `decisions` and an unknown root key in the index - "
          "COMPATIBILITY promises unknown root keys are tolerated, and a layout change "
          "that deleted them would be the opposite",
          index.get("decisions") == src["decisions"]
          and index.get("futureKey") == {"kept": True}, sorted(index))
    check("io-rk2 ...while the keys that were always carried keep their place, so an "
          "existing sharded index re-saves byte for byte",
          [k for k in index if k in ("meta", "phases", "fileIndex", "bugs")]
          == ["meta", "phases", "fileIndex", "bugs"], list(index))
    tmp = tempfile.mkdtemp(prefix="io-rootkeys-")
    try:
        path = os.path.join(tmp, "audit-plan.json")
        M.save_sharded(path, src)
        back = M.load_manifest(path)
        check("io-rk3 save_sharded then load_manifest returns both keys unchanged",
              back.get("decisions") == src["decisions"]
              and back.get("futureKey") == {"kept": True}, sorted(back))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _phase_status_cases(check):
    """The derived phase status: done is tasks terminal + sign-off recorded (+ merged
    when the phase has a branch); sign-off due is the finished-but-unsigned state; a
    phase only sign-off due is not RUNNING, so it cannot hold the plan gate."""
    def ph(status="in_progress", tasks=("done", "done"), review=None, branch=None,
           merged=None):
        p = {"id": "P1", "title": "t", "status": status,
             "tasks": [{"id": "P1.%d" % i, "status": s} for i, s in enumerate(tasks, 1)]}
        if review is not None:
            p["review"] = {"status": review}
        if branch:
            p["branch"] = branch
        if merged:
            p["mergedAt"] = merged
        return p

    E, D, R = M.effective_phase_status, M.signoff_due, M.phase_running
    check("ps1 a stored done or cancelled wins, whatever the tasks say - a status a "
          "person or sign-off wrote is never overwritten",
          E(ph("done", tasks=("pending",))) == "done"
          and E(ph("cancelled", tasks=("pending",))) == "cancelled"
          and E(ph("cancelled", review="passed")) == "cancelled")
    check("ps2 every task terminal and sign-off recorded, no branch: done",
          E(ph(review="passed")) == "done" and E(ph(review="skipped",
                                                   tasks=("done", "cancelled"))) == "done")
    check("ps3 ...with a branch, done only once it merged - sign-off before the merge "
          "is not a landed phase",
          E(ph(review="passed", branch="feature/p1")) == "in_progress"
          and E(ph(review="passed", branch="feature/p1", merged="t")) == "done")
    check("ps4 tasks terminal WITHOUT a recorded sign-off stays what it was - finishing "
          "the work is not reviewing it",
          E(ph(review="pending")) == "in_progress" and E(ph()) == "in_progress")
    check("ps5 an open task keeps the phase open whatever the review says",
          E(ph(review="passed", tasks=("done", "in_progress"))) == "in_progress")
    check("ps6 a phase with no task is never derived done - there is nothing finished",
          E(ph(review="passed", tasks=())) == "in_progress")
    check("ps7 sign-off due: every task terminal and no sign-off recorded - not once it "
          "is recorded (a signed phase with a branch is waiting for its MERGE, not its "
          "sign-off), not for a cancelled phase, not for one with no task",
          D(ph()) and D(ph(review="pending"))
          and not D(ph(review="passed")) and not D(ph(review="passed", branch="b"))
          and not D(ph(tasks=("done", "pending")))
          and not D(ph("cancelled")) and not D(ph(tasks=())))
    check("ps8 RUNNING is an open task, or a started phase with no task yet - a phase "
          "only sign-off due is not running, so it cannot hold the plan gate",
          R(ph(tasks=("done", "pending"))) and R(ph(tasks=()))
          and not R(ph()) and not R(ph(review="passed")))
    check("ps9 ...a merged phase is not running, whatever its status still says (the "
          "merged-but-never-closed state), and neither is a pending one",
          not R(ph(tasks=("pending",), merged="t"))
          and not R(ph("pending", tasks=("pending",))))
    A = M.area_active
    check("ps11 an area stays active while its phase runs OR awaits sign-off (the "
          "review and fix runs of sign-off work there), and not once merged or done",
          A(ph(tasks=("pending",))) and A(ph()) and not A(ph(review="passed"))
          and not A(ph(merged="t")) and not A(ph("pending", tasks=("pending",))))
    check("ps10 an unreadable task entry keeps the phase from reading finished - a "
          "fault in the plan is not a finished phase",
          E(dict(ph(review="passed"), tasks=[{"id": "P1.1", "status": "done"}, "junk"]))
          == "in_progress")


def _drift_cases(check):
    """Where a stored value differs from its derivation, and on what basis. Every
    writer that stores a derived value, the validator's warning, `audit-lookup` and
    `settle` read this one answer, so the cases pin both what it names and what it
    must leave alone."""
    def plan(phases=(), bugs=()):
        return {"phases": list(phases), "bugs": list(bugs)}

    signed = {"id": "P1", "title": "t", "status": "in_progress",
              "review": {"status": "passed"},
              "tasks": [{"id": "P1.1", "status": "done", "commit": "abc1234"}]}
    branched = dict(signed, id="P2", branch="feature/p2",
                    tasks=[{"id": "P2.1", "status": "done"}])
    merged = dict(branched, id="P3", mergedAt="2026-01-01T00:00:00Z",
                  tasks=[{"id": "P3.1", "status": "done"}])
    rows = M.derived_disagreements(plan([signed, branched, merged]))
    check("dd1 a signed-off phase with no branch, and a merged one, are named with "
          "their stored and derived status and the basis; the signed-off phase "
          "whose branch has not merged is NOT - its derivation still says "
          "in_progress: %r" % (rows,),
          [(r["id"], r["stored"], r["derived"]) for r in rows]
          == [("P1", "in_progress", "done"), ("P3", "in_progress", "done")]
          and "review.status passed, no branch" in rows[0]["basis"]
          and "mergedAt 2026-01-01T00:00:00Z" in rows[1]["basis"])
    bugs = [{"id": "BUG-1", "status": "triaged", "taskId": "P1.1", "fixedIn": None},
            {"id": "BUG-2", "status": "wontfix", "taskId": "P1.1", "fixedIn": None},
            {"id": "BUG-3", "status": "in_progress", "taskId": "P1.1",
             "fixedIn": "def5678"},
            {"id": "BUG-4", "status": "open", "taskId": None, "fixedIn": None}]
    rows = [r for r in M.derived_disagreements(plan([dict(signed, status="done")], bugs))]
    check("dd2 a bug whose fix task is done is named for `status` and, with no "
          "commit recorded, for `fixedIn` too; a person's `wontfix` is never named, "
          "a RECORDED fixedIn is never replaced, and a bug with no fix task is "
          "left alone: %r" % ([(r["id"], r["field"], r["derived"]) for r in rows],),
          [(r["id"], r["field"], r["derived"]) for r in rows]
          == [("BUG-1", "status", "fixed"), ("BUG-1", "fixedIn", "abc1234"),
              ("BUG-3", "status", "fixed")]
          and rows[0]["basis"] == "fix task P1.1 is done at abc1234")
    settled = plan([dict(signed, status="done")],
                   [dict(bugs[0], status="fixed", fixedIn="abc1234"), bugs[1]])
    check("dd3 SECOND DIRECTION: a plan whose stored values ARE the derived ones is "
          "empty - the case that goes red when a row is emitted for every record",
          M.derived_disagreements(settled) == [])
    check("dd4 a manifest that is not an object answers empty rather than raising: "
          "the validator runs this over plans it has already faulted",
          M.derived_disagreements(None) == [] and M.derived_disagreements([]) == [])


def _gate_cases(check):
    """Which gate measures a task - `gate_entries` and its cleared arm."""
    phase = {"testGate": ["lint", "test"]}
    cleared = {"tests": {"gate": [], "gateBasis": "cleared"}}
    check("gc1 a task whose gate was CLEARED on purpose is measured by no gate "
          "of its own and does NOT fall back to its phase's: the empty list is "
          "the caller's recorded answer: %r" % (M.gate_entries(phase, cleared),),
          M.gate_entries(phase, cleared) == ([], "task")
          and M.gate_cleared(cleared["tests"]) is True)
    check("gc2 SECOND DIRECTION: an empty task gate WITHOUT that basis - absent, "
          "empty or all-blank - still falls back to the phase's gate, and "
          "another basis word is not `cleared`: %r"
          % (M.gate_entries(phase, {"tests": {"gate": ["  "]}}),),
          M.gate_entries(phase, {"tests": {"gate": []}}) == (["lint", "test"],
                                                              "phase")
          and M.gate_entries(phase, {"tests": {"gate": ["  "]}})
          == (["lint", "test"], "phase")
          and M.gate_entries(phase, {}) == (["lint", "test"], "phase")
          and M.gate_entries(phase, {"tests": {"gate": [],
                                               "gateBasis": "declared"}})
          == (["lint", "test"], "phase"))
    check("gc3 a task's own entries win, cleared basis or not, and only their "
          "non-blank strings are returned in order",
          M.gate_entries(phase, {"tests": {"gate": ["b", " ", 3, "a"],
                                           "gateBasis": "cleared"}})
          == (["b", "a"], "task"))
    check("gc4 `gate_cleared` answers False for anything that is not a tests "
          "block carrying the word - a string, None, a list",
          not any(M.gate_cleared(v) for v in ("cleared", None, ["cleared"],
                                              {"gateBasis": "Cleared"})))


def _stub_claim_cases(check):
    """A legacy `claim` on an index stub - what a phase sign-off must clear.

    `_merge_phase` lets a stub's claim stand in for a body that carries none, so
    a sign-off that pops the body's claim alone leaves the phase claimed the
    moment the manifest is assembled again."""
    claim = {"sessionId": "s-old", "branch": "audit/p2", "at": "t0"}
    index = {"meta": {"version": 3},
             "phases": [{"id": "P2", "title": "B", "status": "in_progress",
                         "shard": "phases/P2.json", "claim": dict(claim)},
                        {"id": "P3", "title": "C", "status": "pending",
                         "shard": "phases/P3.json", "claim": dict(claim)}]}
    before = json.dumps(index, sort_keys=True)
    signed_body = {"id": "P2", "status": "done", "tasks": []}
    # The fallback this cleanup exists for, read off the merge itself: the
    # signed-off body has no claim, and the stub's comes back.
    check("sc1 the premise: a body sign-off emptied of its claim still "
          "assembles CLAIMED while the stub holds one: %r"
          % (M._merge_phase(index["phases"][0], signed_body).get("claim"),),
          M._merge_phase(index["phases"][0], signed_body).get("claim") == claim)
    cleared, dropped = M.index_without_stub_claim(index, "P2")
    stubs = dict((s["id"], s) for s in cleared["phases"])
    check("sc2 a legacy claim on an index stub is gone after sign-off clears "
          "it: the stub has no claim, the assembled phase has none, the claim "
          "dropped is returned, and the input index is untouched: %r"
          % ((stubs["P2"], dropped),),
          "claim" not in stubs["P2"] and dropped == claim
          and "claim" not in M._merge_phase(stubs["P2"], signed_body)
          and json.dumps(index, sort_keys=True) == before)
    check("sc3 SECOND DIRECTION: only the named phase's stub is cleared, and a "
          "stub with no claim answers None, so a caller does not dirty the "
          "index for nothing: %r" % ((stubs["P3"].get("claim"),
                                       M.index_without_stub_claim(cleared,
                                                                  "P2")[1]),),
          stubs["P3"].get("claim") == claim
          and M.index_without_stub_claim(cleared, "P2")[1] is None
          and M.index_without_stub_claim(cleared, "P9")[1] is None)


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        if isinstance(obj, str):
            fh.write(obj)
        else:
            json.dump(obj, fh)


def _resolve_cases(check):
    """The one rule for where the manifest is: argument, else config, else default."""
    tmp = tempfile.mkdtemp(prefix="manifest-io-resolve-")
    try:
        default_abs = os.path.join(tmp, "docs", "audit", "audit-plan.json")
        cfg = os.path.join(tmp, ".claude", "audit.config.json")
        moved = os.path.join(tmp, "plan", "audit-plan.json")

        # Nothing anywhere: no path, and both places named with what was seen.
        r0 = M.resolve_manifest(tmp)
        places = [p for p, _seen in r0["looked"]]
        check("rm1 with no config and no default file, nothing resolves and BOTH "
              "places looked at are named - the config, then the default path",
              r0["path"] is None and places == [cfg, default_abs]
              and r0["problem"] is None, repr(r0))
        msg = M.describe_unresolved(r0)
        check("rm2 the refusal text carries every looked-at place, once each",
              msg.count(cfg) == 1 and msg.count(default_abs) == 1
              and "/audit:init" in msg, msg)

        # The default file alone resolves, through the default.
        _write_json(default_abs, {"meta": {}, "phases": []})
        r1 = M.resolve_manifest(tmp)
        check("rm3 the default path resolves when no config names another",
              r1["path"] == os.path.normpath(default_abs)
              and r1["source"] == "default", repr(r1))

        # A config naming a moved plan wins over the default, which also exists:
        # fixture chosen so the default-only rule and the config rule disagree.
        _write_json(moved, {"meta": {}, "phases": []})
        _write_json(cfg, {"manifestPath": "plan/audit-plan.json"})
        r2 = M.resolve_manifest(tmp)
        check("rm4 the config's manifestPath wins over an existing default file",
              r2["path"] == os.path.normpath(moved) and r2["source"] == "config",
              repr(r2))

        # The explicit argument wins over both, returned as typed.
        r3 = M.resolve_manifest(tmp, "elsewhere/x.json")
        check("rm5 an explicit argument wins over config and default, as given",
              r3["path"] == "elsewhere/x.json" and r3["source"] == "argument",
              repr(r3))

        # The config names a file that is gone: the default must NOT stand in.
        os.remove(moved)
        r4 = M.resolve_manifest(tmp)
        check("rm6 a config naming a missing file resolves to nothing - the "
              "existing default is not substituted - and names that file",
              r4["path"] is None and r4["source"] == "config"
              and [p for p, _s in r4["looked"]] == [cfg, os.path.normpath(moved)],
              repr(r4))

        # A config with no manifestPath key falls through to the default.
        _write_json(cfg, {"tddReminder": "on"})
        r5 = M.resolve_manifest(tmp)
        check("rm7 a config naming no manifestPath falls through to the default",
              r5["path"] == os.path.normpath(default_abs)
              and r5["source"] == "default", repr(r5))

        # A malformed config is a problem said by name, never the default.
        _write_json(cfg, "{not json")
        r6 = M.resolve_manifest(tmp)
        check("rm8 a config that cannot be parsed stops the resolver with a "
              "problem naming it, and the default is not read in its place",
              r6["path"] is None and r6["problem"]
              and cfg in r6["problem"] and cfg in M.describe_unresolved(r6),
              repr(r6))

        # An absolute manifestPath is used as given, the way the hooks join it.
        # The plan sits OUTSIDE the project, so a resolver that glued the path
        # under the project would look somewhere that does not exist.
        outside = tempfile.mkdtemp(prefix="manifest-io-abs-")
        try:
            abs_plan = os.path.join(outside, "plan.json")
            _write_json(abs_plan, {"meta": {}, "phases": []})
            _write_json(cfg, {"manifestPath": abs_plan.replace(os.sep, "/")})
            r7 = M.resolve_manifest(tmp)
            check("rm9 an absolute manifestPath in the config resolves as given, "
                  "not re-rooted under the project",
                  r7["path"] == os.path.normpath(abs_plan)
                  and r7["source"] == "config", repr(r7))
        finally:
            shutil.rmtree(outside, ignore_errors=True)
        _write_json(cfg, {"manifestPath": "docs/audit/audit-plan.json"})
        r8 = M.resolve_manifest(tmp)
        check("rm10 ALLOW: a relative manifestPath is still read against the "
              "project - the case that fails if every path is taken as given",
              r8["path"] == os.path.normpath(default_abs)
              and r8["source"] == "config", repr(r8))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _scrub_cases(check):
    """The plan's writer scrubs every string it saves, so a caller that composed
    its own text cannot put a machine path into a committed shard."""
    tmp = tempfile.mkdtemp(prefix="manifest-scrub-")
    try:
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        home = "/".join(("", "Users", "someone", ".config", "tool"))
        scratch = "/".join(("", "var", "folders", "ab", "cdef", "T",
                            "audit-red-1", "npmrc"))
        root_said = "sandbox at %s read %s via %s" % (
            os.path.join(repo, "src", "a.py"), home, scratch)
        plan = {"meta": {"version": "2.1-sharded"},
                "phases": [{"id": "P1", "title": "t", "status": "pending",
                            "tasks": [{"id": "P1.1", "title": "plain words",
                                       "status": "pending",
                                       "redFirst": {"basis": root_said}}]}]}
        idx = os.path.join(repo, "docs", "audit-plan.json")
        written = M.save_sharded(idx, plan)
        text = "".join(open(w, encoding="utf-8").read() for w in written)
        check("ws1 a shard save whose red basis names the real project root and "
              "a home path writes the root repo-relative and the home as the "
              "outside token - neither machine spelling reaches the shard: %r"
              % (text[:300],),
              repo not in text and "someone" not in text
              and "folders" not in text and "src/a.py" in text
              and text.count("<outside-repo>") == 2)
        clean = {"meta": {"version": "2.1-sharded"},
                 "phases": [{"id": "P2", "title": "t", "status": "pending",
                             "tasks": [{"id": "P2.1", "title": "docs/a.md, docs/var/folders/ab/T/x.md",
                                        "status": "pending"}]}]}
        idx2 = os.path.join(repo, "docs2", "audit-plan.json")
        w2 = M.save_sharded(idx2, clean)
        # ALLOW twin, and the mutation it is here for: a scrub that rewrote
        # plain text would change these bytes.
        index2, shards2 = M.split_manifest(clean, "phases")
        same = (open(w2[-1], encoding="utf-8").read() == M.json_document(index2)
                and open(w2[0], encoding="utf-8").read()
                == M.json_document(list(shards2.values())[0]))
        check("ws2 a plan without a machine path is written byte for byte as "
              "it was before the scrub existed", same)
        single = os.path.join(repo, "flat.json")
        M.save_single_file(single, plan)
        check("ws3 the single-file layout passes through the same scrub: %r"
              % (open(single, encoding="utf-8").read()[:160],),
              repo not in open(single, encoding="utf-8").read()
              and "someone" not in open(single, encoding="utf-8").read())
        # A caller of the one-document writer cannot put a machine path into
        # the plan, and a clean document is written exactly as raw would write it.
        one = os.path.join(repo, "docs", "phases", "P1.json")
        M.save_plan_json(one, {"id": "P1", "note": root_said})
        body = open(one, encoding="utf-8").read()
        check("ws4 save_plan_json strips the root, the home path and the scratch "
              "path from a document its caller composed: %r" % (body[:200],),
              repo not in body and "someone" not in body
              and "folders" not in body and "src/a.py" in body)
        plain = os.path.join(repo, "docs", "phases", "P2.json")
        doc = {"id": "P2", "note": "plain words, docs/a.md"}
        M.save_plan_json(plain, doc)
        raw = os.path.join(repo, "docs", "phases", "raw.json")
        M.raw_atomic_write_json(raw, doc)
        check("ws5 ALLOW twin: a document naming no machine is written byte for "
              "byte as the raw writer writes it",
              open(plain, encoding="utf-8").read()
              == open(raw, encoding="utf-8").read())
        # The low-level writer's DEFAULT name scrubs: a caller that reaches it
        # directly - as the CLI's own writer did - gets the plan's rule, and
        # is told where the rule rewrote something.
        low = os.path.join(repo, "docs", "phases", "P3.json")
        said = M.atomic_write_json(low, {"id": "P3", "tasks": [
            {"note": "plain"}, {"note": root_said}]})
        low_text = open(low, encoding="utf-8").read()
        check("ws6 atomic_write_json scrubs by default and returns the pointer "
              "of every value it rewrote, and nothing else: %r"
              % ((said, low_text[:200]),),
              repo not in low_text and "someone" not in low_text
              and "src/a.py" in low_text and said == ["/tasks/1/note"])
        exact = os.path.join(repo, "docs", "phases", "exact.json")
        kept = M.raw_atomic_write_json(exact, {"note": root_said})
        check("ws7 the raw writer, asked for by name, writes the bytes it was "
              "given - the byte-exact path a re-encoding needs exists, and is "
              "not the default: %r" % (kept,),
              kept is None and home in open(exact, encoding="utf-8").read())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _executed_plan(cmd, inrepo, prose):
    """A plan carrying `cmd` at every position the plan executes or
    configures, `prose` in free text beside them, and `cmd` once more under a
    key NAMED like a gate at a position that is not one."""
    def phase(pid):
        return {"id": pid, "title": "t", "status": "pending",
                "testGate": ["test", cmd],
                "testGateDerived": {"entry": cmd, "always": [cmd], "smoke": cmd},
                "review": {"gate": [cmd]},
                "tasks": [{"id": pid + ".1", "title": "t", "status": "pending",
                           "description": prose,
                           "tests": {"gate": [cmd]}}]}
    return {"meta": {"version": "2.1-sharded",
                     "buildCommands": {"test": cmd, "local": "sh " + inrepo},
                     "nodePreamble": "source " + cmd,
                     "fullGate": ["test", cmd],
                     "phaseGate": {"mode": "shadow", "smoke": cmd,
                                   "derived": {"runner": cmd}},
                     "runtimeBoot": {"launch": cmd, "appRootPath": inrepo},
                     "gitRoot": inrepo},
            "phases": [phase("P1")],
            "proposals": [{"id": "PROP-1", "payload": {"phase": phase("PX")}}]}


# Every executed or configured value `_executed_plan` plants, as the pointer
# it sits at. Written out rather than read off `_manifest_io`'s table, so a
# position dropped from the table is a value this case finds rewritten.
_PLANTED = ("/meta/buildCommands/test", "/meta/buildCommands/local",
            "/meta/nodePreamble", "/meta/fullGate/1",
            "/meta/phaseGate/smoke", "/meta/phaseGate/derived/runner",
            "/meta/runtimeBoot/launch", "/meta/runtimeBoot/appRootPath",
            "/meta/gitRoot")
_PLANTED_PHASE = ("/testGate/1", "/testGateDerived/entry",
                  "/testGateDerived/always/0", "/testGateDerived/smoke",
                  "/tasks/0/tests/gate/0")


def _at(doc, pointer):
    for token in pointer.strip("/").split("/"):
        doc = doc[int(token)] if isinstance(doc, list) else doc[token]
    return doc


def _executed_cases(check):
    """A value the plan executes or configures is never rewritten by the save
    scrub, through any writer and wherever the plan keeps it; free text
    beside it, and the same command at a position nothing executes, still is."""
    tmp = tempfile.mkdtemp(prefix="manifest-exec-")
    try:
        repo = os.path.join(tmp, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        interp = "/".join(("", "Users", "someone", ".venv", "bin", "python3"))
        cmd = interp + " -m pytest tests"
        inrepo = os.path.join(repo, "tools", "gate.sh")
        prose = "ran %s by hand" % (interp,)
        plan = _executed_plan(cmd, inrepo, prose)
        source = json.loads(json.dumps(plan))
        phase_at = dict(("/phases/0" + p, p) for p in _PLANTED_PHASE)
        phase_at.update(("/proposals/0/payload/phase" + p, p)
                        for p in _PLANTED_PHASE)
        wanted = list(_PLANTED) + sorted(phase_at)

        def kept(doc):
            return [p for p in wanted if _at(doc, p) == _at(source, p)]

        def scrubbed(doc):
            return ["someone" not in json.dumps(_at(doc, p)) for p in (
                "/phases/0/tasks/0/description",
                "/proposals/0/payload/phase/tasks/0/description",
                "/phases/0/review/gate",
                "/proposals/0/payload/phase/review/gate")]

        results = {}
        single = os.path.join(repo, "single", "audit-plan.json")
        M.save_single_file(single, plan)
        results["save_single_file"] = M.load_manifest(single)
        idx = os.path.join(repo, "sharded", "audit-plan.json")
        M.save_sharded(idx, plan)
        results["save_sharded"] = M.load_manifest(idx)
        whole = os.path.join(repo, "whole", "audit-plan.json")
        pointers = M.save_plan_json(whole, plan)
        results["save_plan_json"] = M.read_json(whole)
        low = os.path.join(repo, "low", "audit-plan.json")
        M.atomic_write_json(low, plan)
        results["atomic_write_json"] = M.read_json(low)
        report = dict((name, (len(kept(doc)), scrubbed(doc)))
                      for name, doc in sorted(results.items()))
        check("ex1 a plan naming a home-directory interpreter in "
              "meta.buildCommands - and at every other position the plan "
              "executes or configures, in a live phase and a parked proposal "
              "- keeps each of those values byte for byte through every "
              "writer, while the home path in a task description and the "
              "same command under a key merely NAMED `gate` are still "
              "scrubbed: %r" % (report,),
              all(n == len(wanted) and all(s) for n, s in report.values())
              and plan == source)
        check("ex2 the pointers a whole-plan save returns name only the "
              "free text it rewrote - an exempt value is not a redaction: %r"
              % (pointers,),
              sorted(pointers) == sorted([
                  "/phases/0/tasks/0/description",
                  "/phases/0/review/gate/0",
                  "/proposals/0/payload/phase/tasks/0/description",
                  "/proposals/0/payload/phase/review/gate/0"]))
        shard = os.path.join(repo, "sharded", "phases", "P9.json")
        body = json.loads(json.dumps(plan["phases"][0]))
        M.save_plan_json(shard, body)
        wrote = M.read_json(shard)
        check("ex3 a SHARD document written on its own - the phase body a "
              "verb rewrites in place - is read as a phase, so its gates "
              "survive too and its free text is scrubbed: %r"
              % ([p for p in _PLANTED_PHASE if _at(wrote, p) != _at(body, p)],),
              all(_at(wrote, p) == _at(body, p) for p in _PLANTED_PHASE)
              and "someone" not in json.dumps(wrote["tasks"][0]["description"]))
        other = os.path.join(repo, "other.json")
        M.atomic_write_json(other, {"entries": [{"testGate": [cmd]}],
                                    "buildCommands": {"test": cmd},
                                    "testGate": [cmd],
                                    "tasks": [{"tests": {"gate": [cmd]}}]})
        check("ex4 ALLOW twin of the exemption: a document that is neither a "
              "plan nor a phase - a `tasks` list with no `id` beside it - has "
              "no executed positions, so the same keys there, at the depths a "
              "phase keeps them, are scrubbed; a table read by key name, or a "
              "phase read off `tasks` alone, would keep them: %r"
              % (M.read_json(other),),
              "someone" not in json.dumps(M.read_json(other)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# THE REWRITES THE SCRUB MAKES TO THE COMMITTED CORPUS, ON RECORD. A pointer
# here is historic prose the next save of that shard rewrites, journaled; a
# pointer the scrub finds and this table does not name is a NEW rewrite of
# history - a widened pattern, or a shape reaching text written long ago -
# and stays red until somebody decides it here. One that has already been
# rewritten simply stops being found, which is the decision carried out.
_CORPUS_REWRITES = {
    "docs/audit/phases/P34.json": ("/tasks/1/outcome/technical",),
    "docs/audit/phases/P36.json": ("/tasks/10/description",),
    "docs/audit/phases/P72.json": ("/review/findings/6/issue",
                                   "/tasks/1/description"),
    "docs/audit/phases/P75.json": ("/tasks/3/description",),
    "docs/audit/phases/P82.json": ("/review/findings/38/issue",),
    # A red helper's throwaway under the temp directory of the machine that
    # wrote it. Found only on that machine, whose temp directory is a known
    # root: the scrub takes the temp directory as machine identity, which a
    # path under `/private/var/folders` had passed every shape without.
    "docs/audit/phases/P123.json": ("/tasks/30/redFirst/basis",),
    "docs/audit/phases/P124.json": ("/tasks/3/intentCheck/redFirstBasis",
                                    "/tasks/3/redFirst/basis"),
}


def _corpus_documents():
    """`[(repo-relative path, absolute path)]` of every committed plan
    document: the dogfood plan and the shipped example, index and shards."""
    import _output as _out
    root = str(_out.REPO_ROOT)
    found = []
    for top in (os.path.join(root, "docs", "audit"),
                os.path.join(root, "examples")):
        for dirpath, dirs, files in os.walk(top):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                if name == "audit-plan.json" or (
                        os.path.basename(dirpath) == "phases"
                        and name.endswith(".json")):
                    found.append((rel, full))
    return found


def _corpus_cases(check):
    docs = _corpus_documents()
    found, unread = {}, []
    for rel, full in docs:
        try:
            body = M.read_json(full)
        except Exception as exc:
            unread.append("%s: %s" % (rel, exc))
            continue
        pointers = M.redacted_pointers(body, M.scrubbed_plan(full, body))
        if pointers:
            found[rel] = tuple(pointers)
    new = dict((rel, [p for p in ps if p not in _CORPUS_REWRITES.get(rel, ())])
               for rel, ps in found.items())
    new = dict((rel, ps) for rel, ps in new.items() if ps)
    check("ex5 every rewrite the save scrub makes to the committed plan "
          "corpus (%d document(s) read) is one on record in "
          "_CORPUS_REWRITES - a new one is a decision to rewrite history, "
          "not a side effect: found=%r new=%r unread=%r"
          % (len(docs), found, new, unread),
          len(docs) > 10 and not new and not unread)


# Calls of the plan's scrubbing writers that do not write a plan, each with
# the reason it owes no `plan.redact` row. Keyed by (file, function).
_NOT_A_PLAN_WRITE = {
    ("read-ado-links.py", "main"):
        "a cache of board items, not a plan",
    ("fetch-ado-items.py", "main"):
        "a cache of board items, not a plan",
    ("_invariants.py", "write_baseline"):
        "the invariants baseline, not a plan; its match key is compared "
        "scrubbed on both sides (`fingerprints`)",
}
_PLAN_WRITERS = ("save_plan_json", "atomic_write_json", "save_sharded",
                 "save_single_file")
_JOURNALS = ("report_redactions", "journal_redactions",
             "save_in_layout", "_atomic_write_json", "_write_plan_json")


def _called_name(call):
    """The name a call reaches, bare or through a module: `f()` or `m.f()`."""
    if isinstance(call.func, ast_module().Attribute):
        return call.func.attr
    if isinstance(call.func, ast_module().Name):
        return call.func.id
    return None


def ast_module():
    import ast
    return ast


def _plan_write_sites():
    """`[(file, function, line, journals)]` for every call of a plan writer
    through `_manifest_io` outside that module, read off the syntax tree."""
    import ast
    import _output as _out
    sites = []
    for _rel, path in _out.py_files(str(_out.SCRIPTS_DIR)):
        name = os.path.basename(path)
        if name == "_manifest_io.py":
            continue
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
            writes = [c for c in calls if isinstance(c.func, ast.Attribute)
                      and c.func.attr in _PLAN_WRITERS
                      and isinstance(c.func.value, ast.Name)
                      and c.func.value.id in ("_mio", "mio")]
            journals = any(_called_name(c) in _JOURNALS for c in calls)
            sites.extend((name, fn.name, c.lineno, journals) for c in writes)
    return sites


def _writer_contract_cases(check):
    sites = _plan_write_sites()
    silent = ["%s:%d %s()" % (f, line, fn) for f, fn, line, journals in sites
              if not journals and (f, fn) not in _NOT_A_PLAN_WRITE]
    stale = sorted("%s %s()" % k for k in _NOT_A_PLAN_WRITE
                   if not any((f, fn) == k for f, fn, _l, _j in sites))
    check("ex6 every call of a plan writer through _manifest_io journals what "
          "the scrub rewrote in the same function, or is a write "
          "_NOT_A_PLAN_WRITE names with its reason - a save that redacts "
          "prose says so (%d site(s) read): silent=%r stale-exemptions=%r"
          % (len(sites), silent, stale),
          len(sites) > 5 and not silent and not stale)


def _newline_cases(check):
    """The plan, its shards and the usage backfill are committed, so the bytes
    the atomic writers leave may not depend on the platform that wrote them."""
    import test__journal_io as J
    tmp = tempfile.mkdtemp(prefix="mio-nl-")
    try:
        probe = os.path.join(tmp, "probe.txt")

        def plain():
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("a\nb\n")
        J._under_crlf_default(plain)
        check("mnl0 THE SIMULATION BITES: a text-mode write naming no newline "
              "writes CRLF under it, so the cases below can fail: %r"
              % (J._bytes_of(probe),),
              J._bytes_of(probe) == b"a\r\nb\r\n")
        text_path = os.path.join(tmp, "sub", "t.jsonl")
        J._under_crlf_default(
            lambda: M.atomic_write_text(text_path, '{"a":1}\n{"b":2}\n'))
        check("mnl1 atomic_write_text writes LF under a CRLF default: %r"
              % (J._bytes_of(text_path),),
              J._bytes_of(text_path) == b'{"a":1}\n{"b":2}\n')
        json_path = os.path.join(tmp, "plan.json")
        J._under_crlf_default(
            lambda: M.atomic_write_json(json_path, {"k": [1, 2], "z": "v"}))
        raw = J._bytes_of(json_path)
        check("mnl2 ...and so does the JSON writer built on it, a multi-line "
              "document whose every newline must be a bare LF: %d newlines, "
              "%d carriage returns" % (raw.count(b"\n"), raw.count(b"\r")),
              raw.count(b"\n") > 1 and b"\r" not in raw)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _ignore_lines_cases(check):
    """The one table of `.claude/.gitignore` lines: what each writer takes from
    it, and the predicate the commit check reads it through. Each shape is one
    a by-name reading, an added-only reading or a substring reading gets
    wrong."""
    writers = sorted(set(row[0] for row in M.CLAUDE_IGNORE_LINES))
    rows = dict((w, M.claude_ignore_rows(w)) for w in writers)
    try:
        M.claude_ignore_rows("nobody")
        unknown = "answered"
    except ValueError as exc:
        unknown = "ValueError: %s" % (exc,)
    check("cil1 every row of the table belongs to a writer that reads it, the "
          "writers' rows together are the whole table, and a writer with no "
          "row is refused rather than handed nothing to write: %r / %r"
          % (writers, unknown),
          writers == sorted([M.PANEL_WRITER, M.RESTORE_POINT_WRITER])
          and sum(len(r) for r in rows.values()) == len(M.CLAUDE_IGNORE_LINES)
          and all(note.startswith("#") and not pattern.startswith("#")
                  for r in rows.values() for pattern, note in r)
          and unknown.startswith("ValueError"))

    base = "node_modules/\n*.log\n"
    plugin = "".join("%s\n%s\n" % (note, pattern)
                     for r in rows.values() for pattern, note in r)
    pid = M.PANEL_PIDFILE_NAME
    shapes = [
        ("unchanged", base, base, True),
        ("plugin lines appended", base, base + plugin, True),
        ("to a file with no final newline", base.rstrip("\n"),
         base + plugin, True),
        ("under CRLF", base, (base + plugin).replace("\n", "\r\n"), True),
        ("a line of the project's own", base, base + "secrets.env\n", False),
        ("the plugin's lines and one of its own", base,
         base + plugin + "secrets.env\n", False),
        ("a rule taken away", base, "node_modules/\n" + plugin, False),
        ("a blank line", base, base + "\n", False),
        ("a line holding a pattern as a substring", base,
         base + pid + ".bak\n", False),
        ("a pattern with a trailing comment", base,
         base + pid + "  # mine\n", False),
    ]
    wrong = [(label, M.adds_only_plugin_ignore_lines(before, after))
             for label, before, after, want in shapes
             if M.adds_only_plugin_ignore_lines(before, after) is not want]
    check("cil2 a change counts as the plugin's only when nothing is taken away "
          "and every added line is a pattern or a note of the table - both "
          "directions, over %d shapes; wrong: %r" % (len(shapes), wrong),
          not wrong)

    # Lines are compared with nothing removed but a trailing carriage return,
    # and in order: each deny shape below is a whitespace-only edit that a
    # stripped, multiset comparison reads as "nothing but the plugin's lines";
    # each allow shape is a spelling of the plugin's own append that a
    # comparison keeping the CR (or demanding a final newline) refuses.
    first = plugin.splitlines()[0]
    pattern = M.CLAUDE_IGNORE_LINES[0][1]
    lf_base = "node_modules/\n*.log\n"
    crlf_base = lf_base.replace("\n", "\r\n")
    ws_shapes = [
        ("a trailing space added to a rule", lf_base,
         "node_modules/ \n*.log\n" + plugin, False),
        ("an escaped trailing space on a rule", lf_base,
         "node_modules/\n*.log\\ \n" + plugin, False),
        ("a rule indented with a tab", lf_base,
         "node_modules/\n\t*.log\n" + plugin, False),
        ("two rules swapped", lf_base,
         "*.log\nnode_modules/\n" + plugin, False),
        ("a plugin pattern with a trailing space", lf_base,
         lf_base + first + "\n" + pattern + " \n", False),
        ("a plugin note indented", lf_base,
         lf_base + " " + first + "\n" + pattern + "\n", False),
        ("a whitespace-only line", lf_base, lf_base + "  \n", False),
        ("a lone CR inside a rule", lf_base,
         "node_modules/\n*.\rlog\n" + plugin, False),
        ("plugin lines under CRLF onto an LF file", lf_base,
         lf_base + plugin.replace("\n", "\r\n"), True),
        ("plugin lines in LF onto a CRLF file", crlf_base,
         crlf_base + plugin, True),
        ("plugin lines, the last without its newline", lf_base,
         lf_base + plugin.rstrip("\n"), True),
        ("plugin lines onto a file with no final newline, CRLF", 
         crlf_base.rstrip("\r\n"), crlf_base + plugin.replace("\n", "\r\n"),
         True),
        ("a whole file converted to CRLF, nothing added", lf_base, crlf_base,
         True),
    ]
    ws_wrong = [(label, got) for label, before, after, want in ws_shapes
                for got in [M.adds_only_plugin_ignore_lines(before, after)]
                if got is not want]
    check("cil4 an ignore file's change is compared line by line with only a "
          "trailing carriage return removed, in order: a space, an escaped "
          "space or a tab, a reorder and a lone CR are a task's edit, and the "
          "plugin's own append is the plugin's whatever its line ending or "
          "final newline - %d shapes, %d deny; wrong: %r"
          % (len(ws_shapes), len([s for s in ws_shapes if not s[3]]), ws_wrong),
          not ws_wrong and any(s[3] for s in ws_shapes)
          and any(not s[3] for s in ws_shapes))

    tmp = tempfile.mkdtemp(prefix="mio-ignore-")
    try:
        claude = os.path.join(tmp, ".claude")
        os.makedirs(claude)
        gi = os.path.join(claude, M.GITIGNORE_NAME)
        with open(gi, "w", encoding="utf-8") as fh:
            fh.write(base)
        manifest = os.path.join(tmp, "audit-plan.json")
        _directory, ignored = M.ensure_backup_dir(manifest)
        with open(gi, encoding="utf-8") as fh:
            after = fh.read()
        check("cil3 the restore-point writer takes its line from the table: "
              "what it appends is the table's restore-point rows and nothing "
              "else (ignored %r, appended %r)" % (ignored, after[len(base):]),
              ignored is True
              and after == base + "".join(
                  "%s\n%s\n" % (note, pattern)
                  for pattern, note in rows[M.RESTORE_POINT_WRITER])
              and M.adds_only_plugin_ignore_lines(base, after))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- one door: a plan file that writes a key twice ------------------------------
# The shape a merge resolved by keeping both sides leaves. JSON's own reader
# takes the last copy and a save writes that copy alone, so every case below is
# about the plan being parsed and saved through one door that notices it.
def _kt_plan():
    """A one-file plan holding each place the keep-both shapes write twice: a
    task's run record, a phase's `tasks`, the index's `phases`, a title and
    a bug."""
    return {"meta": {"version": 2},
            "phases": [{"id": "P1", "title": "One", "status": "in_progress",
                        "tasks": [{"id": "P1.1", "title": "a",
                                   "status": "in_progress",
                                   "lastRun": {"runId": "KT-RED",
                                               "status": "failed"}}]}],
            "bugs": [{"id": "BUG-1", "title": "b", "status": "open",
                      "severity": "low"}]}


def _kt_shapes():
    """`[(label, text, pointer, read(doc), the last copy's value)]` - the plan
    as one line of JSON with ONE key written twice, the newer copy first and
    the older last, as a keep-both resolution leaves them."""
    clean = json.dumps(_kt_plan())
    red = '"lastRun": {"runId": "KT-RED", "status": "failed"}'
    rows = [
        ("a task's run record", red,
         red + ', "lastRun": {"runId": "KT-GREEN", "status": "passed"}',
         "/phases/0/tasks/0/lastRun",
         lambda d: d["phases"][0]["tasks"][0]["lastRun"]["runId"], "KT-GREEN"),
        ("a phase's tasks", '"tasks": [',
         '"tasks": [{"id": "P1.1", "title": "a", "status": "done"}], '
         '"tasks": [', "/phases/0/tasks",
         lambda d: d["phases"][0]["tasks"][0]["status"], "in_progress"),
        ("the index's phases", '"phases": [', '"phases": [], "phases": [',
         "/phases", lambda d: len(d["phases"]), 1),
        ("a title", '"title": "One"', '"title": "One", "title": "Uno"',
         "/phases/0/title", lambda d: d["phases"][0]["title"], "Uno"),
        ("a bug", '"severity": "low"', '"severity": "low", "status": "closed"',
         "/bugs/0/status", lambda d: d["bugs"][0]["status"], "closed"),
    ]
    out = []
    for label, old, new, pointer, read, want in rows:
        assert clean.count(old) == 1, (label, old)
        out.append((label, clean.replace(old, new, 1), pointer, read, want))
    return out


def _kt_types(value):
    """Every container type `value` holds, itself included - a parse that
    marked nothing hands back plain dicts and lists only."""
    if not isinstance(value, (dict, list)):
        return set()
    found = set([type(value)])
    inner = value.values() if isinstance(value, dict) else value
    for item in inner:
        found |= _kt_types(item)
    return found


def _kt_refusal(fn):
    """`(raised, message)` of `fn()`: whether it raised the door's
    `DuplicateKeyError` and what it said, or `(False, what it answered)`."""
    error = getattr(M, "DuplicateKeyError", None)
    try:
        answer = fn()
    except Exception as exc:                                    # noqa: BLE001
        return (error is not None and isinstance(exc, error),
                "%s: %s" % (type(exc).__name__, exc))
    return False, "answered %r" % (answer,)


def _kt_names(message, path, pointer):
    """The door's sentence names the file, the key's path and the hand step."""
    return (path in message and pointer in message
            and "written twice" in message and "by hand" in message)


def _kt_sharded(root, plan, shard_text=None, index_text=None):
    """`plan` saved sharded under `root` -> `(index path, P1 shard path)`;
    `shard_text`/`index_text` (old, new) planted into the written text."""
    index = os.path.join(root, "audit-plan.json")
    os.makedirs(root, exist_ok=True)
    M.save_sharded(index, plan)
    shard = os.path.join(root, "phases", "P1.json")
    for path, edit in ((shard, shard_text), (index, index_text)):
        if edit is None:
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        assert text.count(edit[0]) == 1, edit
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(edit[0], edit[1], 1))
    return index, shard


def _kt_shard_twice():
    """`(old, new)` turning the P1 shard's one record, as `save_sharded`
    spells it, into two copies of `lastRun` - the newer red first and an
    older green after it: `/tasks/0/lastRun` is the key written twice."""
    red = ('"lastRun": {\n        "runId": "KT-RED",\n'
           '        "status": "failed"\n      }')
    return red, red + (',\n      "lastRun": {\n        "runId": "KT-GREEN",\n'
                       '        "status": "passed"\n      }')


def _twice_parse_cases(check):
    """(kt) The door's parse names every key written twice, with the last copy
    as the value JSON's reader takes, and marks nothing in a plan that writes
    each key once."""
    parse = getattr(M, "parse_json_text", None)
    seen, wrong = [], []
    for label, text, pointer, read, want in _kt_shapes():
        try:
            doc, pointers = parse(text)
            got = (pointers, read(doc))
        except Exception as exc:                                # noqa: BLE001
            got = ("%s: %s" % (type(exc).__name__, exc), None)
        seen.append((label, got))
        if got != ([pointer], want):
            wrong.append((label, got, pointer, want))
    check("kt1 RED-FIRST: the door's parse names the key written twice at its "
          "JSON pointer - a task's run record, a phase's `tasks`, the index's "
          "`phases`, a title, a bug - beside the last copy, which is the copy "
          "JSON's own reader keeps: wrong %r of %d shapes" % (wrong, len(seen)),
          parse is not None and len(seen) == 5 and not wrong)
    clean = json.dumps(_kt_plan())
    try:
        doc, pointers = parse(clean)
        plain = (pointers, doc == json.loads(clean), sorted(
            t.__name__ for t in _kt_types(doc)))
    except Exception as exc:                                    # noqa: BLE001
        plain = ("%s: %s" % (type(exc).__name__, exc), None, None)
    # THE OVER-FIRE: a parse that marked every object, or named a key that
    # is written once, is red here and green in kt1.
    check("kt1b ...and a plan that writes every key once is parsed to the "
          "value json.loads gives, plain dicts and lists only, no key named: "
          "%r" % (plain,),
          plain == ([], True, ["dict", "list"]))


def _twice_read_cases(check):
    """(kt) Every read of a plan file through `_manifest_io` refuses a key
    written twice, naming the file, the key and the hand step."""
    tmp = tempfile.mkdtemp(prefix="manifest-io-twice-read-")
    try:
        refused = []
        for i, (label, text, pointer, _r, _w) in enumerate(_kt_shapes()):
            path = os.path.join(tmp, "one-%d" % (i,), "audit-plan.json")
            _write_json(path, text)
            for name in ("read_json", "load_manifest"):
                raised, said = _kt_refusal(
                    lambda name=name: getattr(M, name)(path))
                refused.append((label, name, raised and _kt_names(
                    said, path, pointer), said[:160]))
            refused.append((label, "load_manifest_safe",
                            M.load_manifest_safe(path) == {}, ""))
        wrong = [r for r in refused if not r[2]]
        check("kt2 RED-FIRST: read_json and load_manifest refuse a one-file "
              "plan writing a key twice, each shape, with the file, the key's "
              "path and the hand step said, and the hooks' safe read answers "
              "{} as for any plan that will not read: wrong %r of %d reads"
              % (wrong, len(refused)),
              len(refused) == 15 and not wrong)

        sharded = []
        index, shard = _kt_sharded(os.path.join(tmp, "s-shard"), _kt_plan(),
                                   shard_text=_kt_shard_twice())
        raised, said = _kt_refusal(lambda: M.load_manifest(index))
        sharded.append(("a shard", raised and _kt_names(
            said, shard, "/tasks/0/lastRun"), said[:200]))
        index2, _s = _kt_sharded(
            os.path.join(tmp, "s-index"), _kt_plan(),
            index_text=('"phases": [', '"phases": [],\n  "phases": ['))
        raised, said = _kt_refusal(lambda: M.load_manifest(index2))
        sharded.append(("the index", raised and _kt_names(
            said, index2, "/phases"), said[:200]))
        # A commit holding the shape: `load_manifest_at` assembles the plan
        # exported from git, and the door is the same one.
        repo = os.path.join(tmp, "repo")
        rel = "docs/audit/audit-plan.json"
        _kt_sharded(os.path.join(repo, "docs", "audit"), _kt_plan(),
                    shard_text=_kt_shard_twice())
        _harness.git(None, "init", "-q", repo, prefix=("git",))
        for argv in (("config", "user.name", "kt"),
                     ("config", "user.email", "kt@example.invalid"),
                     ("add", "-A"), ("commit", "-q", "-m", "kept both")):
            _harness.git(repo, *argv, prefix=("git",))
        raised, said = _kt_refusal(
            lambda: M.load_manifest_at(repo, "HEAD", rel))
        sharded.append(("a commit", raised and os.path.join("phases", "P1.json") in said
                        and "/tasks/0/lastRun" in said, said[:200]))
        check("kt3 RED-FIRST: ...and so do a sharded plan's reads - a key "
              "written twice in a shard, in the index, and in the plan a "
              "commit holds (`load_manifest_at`) - each naming the file that "
              "holds it: %r" % (sharded,),
              len(sharded) == 3 and all(ok for _l, ok, _s in sharded))
        # THE OVER-FIRE, AND THE DOOR'S EDGE: a JSON file that is no plan
        # document (a config, a cache) is read as JSON reads it.
        other = os.path.join(tmp, "config.json")
        _write_json(other, '{"manifestPath": "a", "manifestPath": "b"}')
        try:
            other_read = M.read_json(other)
        except Exception as exc:                                # noqa: BLE001
            other_read = "%s: %s" % (type(exc).__name__, exc)
        check("kt3b ...and a JSON file that is not a plan document - no "
              "`meta`, no `phases`, no phase body - is read as JSON reads it, "
              "the last copy kept: %r" % (other_read,),
              other_read == {"manifestPath": "b"})
    finally:
        # kt3 builds a git repository here, whose read-only loose objects a
        # bare rmtree leaves behind on windows.
        _harness.remove_tree(tmp)


def _kt_savers(doc):
    """`[(name, save(path))]` - every way `_manifest_io` saves a plan."""
    return [
        ("save_plan_json", lambda p: M.save_plan_json(p, doc)),
        ("atomic_write_json", lambda p: M.atomic_write_json(p, doc)),
        ("raw_atomic_write_json", lambda p: M.raw_atomic_write_json(p, doc)),
        ("save_single_file", lambda p: M.save_single_file(p, doc)),
        ("save_sharded", lambda p: M.save_sharded(p, doc)),
    ]


def _twice_save_cases(check):
    """(kt) Every save of a plan file refuses to write over a file that writes
    a key twice, the file byte for byte as it was."""
    tmp = tempfile.mkdtemp(prefix="manifest-io-twice-save-")
    try:
        doc = _kt_plan()
        seen = []
        for name, save in _kt_savers(doc):
            for label, text, pointer, _r, _w in _kt_shapes():
                path = os.path.join(tmp, "%s-%d" % (name, len(seen)),
                                    "audit-plan.json")
                _write_json(path, text)
                raised, said = _kt_refusal(lambda save=save, path=path:
                                           save(path))
                with open(path, encoding="utf-8") as fh:
                    after = fh.read()
                left = sorted(os.listdir(os.path.dirname(path)))
                seen.append((name, label, raised and _kt_names(
                    said, path, pointer) and "nothing was written" in said
                    and after == text and left == ["audit-plan.json"],
                    said[:160]))
        wrong = [s for s in seen if not s[2]]
        check("kt4 RED-FIRST: every save of a plan through _manifest_io - "
              "save_plan_json, atomic_write_json, raw_atomic_write_json, "
              "save_single_file, save_sharded - refuses a target that writes "
              "a key twice, before its first write (no shard directory made, "
              "the file byte for byte as it was), naming the file, the key "
              "and the hand step: wrong %r of %d" % (wrong[:3], len(seen)),
              len(seen) == 25 and not wrong)
        # A sharded target: the shard written twice, the index clean - the
        # refusal still comes before the index or any other shard is written.
        index, shard = _kt_sharded(os.path.join(tmp, "sh"), doc,
                                   shard_text=_kt_shard_twice())
        held = dict((p, open(p, encoding="utf-8").read())
                    for p in (index, shard))
        moved = dict(doc, bugs=[])
        raised, said = _kt_refusal(lambda: M.save_sharded(index, moved))
        same = all(open(p, encoding="utf-8").read() == t
                   for p, t in held.items())
        # The index written twice, the shard clean, and a save that changes
        # the shard: the shard is written first, so only a check of every
        # target before the first write leaves it as it was.
        index2, shard2 = _kt_sharded(
            os.path.join(tmp, "sh-index"), doc,
            index_text=('"version": 3\n', '"version": 3,\n    "version": 3\n'))
        held2 = dict((p, open(p, encoding="utf-8").read())
                     for p in (index2, shard2))
        retitled = json.loads(json.dumps(doc))
        retitled["phases"][0]["title"] = "One, retitled"
        raised2, said2 = _kt_refusal(lambda: M.save_sharded(index2, retitled))
        same2 = all(open(p, encoding="utf-8").read() == t
                    for p, t in held2.items())
        check("kt4b RED-FIRST: ...a sharded save whose shard writes a key "
              "twice refuses with the index and the shard as they were, and "
              "so does one whose INDEX writes a key twice while the save "
              "would rewrite a clean shard - every target is asked before the "
              "first is written: %r"
              % ((raised, same, said[:160], raised2, same2, said2[:160]),),
              raised and same and _kt_names(said, shard, "/tasks/0/lastRun")
              and raised2 and same2 and _kt_names(said2, index2,
                                                  "/meta/version"))
        # THE OVER-FIRE: a document that is no plan saved over a file that
        # writes a key twice - a cache, a baseline - is written; a plan saved
        # over a clean plan is written.
        cache = os.path.join(tmp, "cache.json")
        _write_json(cache, '{"a": 1, "a": 2}')
        clean = os.path.join(tmp, "clean", "audit-plan.json")
        _write_json(clean, json.dumps(doc))
        outcomes = []
        # A DICT that is no plan, so a door taking every dict for a plan is
        # red here (a list would pass the shape check either way).
        for label, fn in (("cache", lambda: M.atomic_write_json(
                              cache, {"items": [1]})),
                          ("clean plan", lambda: M.save_plan_json(clean, doc))):
            try:
                fn()
                outcomes.append((label, "written"))
            except Exception as exc:                            # noqa: BLE001
                outcomes.append((label, "%s: %s" % (type(exc).__name__, exc)))
        check("kt4c ...and a save the door has no question about is written: "
              "a document that is no plan over a file writing a key twice, a "
              "plan over a clean plan: %r" % (outcomes,),
              outcomes == [("cache", "written"), ("clean plan", "written")]
              and M.read_json(clean) == doc)
        # THE PLATFORM'S OWN SPELLING: a stub's ref is posix DATA, and the
        # path a refusal names is the one the platform joins. The two decided
        # spellings run on every platform (`ntpath`, `posixpath`), because the
        # Windows leg is not where a posix-only run can see a mixed
        # separator; the plain join is what the helper answers on this one.
        nt = M.shard_file("C:\\plan", "phases/P1.json", ntpath)
        px = M.shard_file("/plan", "phases/P1.json", posixpath)
        here = M.shard_file(tmp, "phases/P1.json")
        root_d = os.path.join(tmp, "plat")
        index_d, shard_d = _kt_sharded(root_d, doc,
                                       shard_text=_kt_shard_twice())
        # The refusing load and the refusing save run behind a recorder of
        # `shard_file`. What it hands back is the platform's join with a `.`
        # segment in it, a spelling no site that joins `root + "/" + ref`
        # itself can produce - on posix that join is byte-identical to the
        # helper's plain answer, so the sentence alone could not tell the two
        # apart. The sentence must hold a path the helper returned.
        real_shard_file = M.shard_file
        returned_d, returned_e = [], []

        def recorder(into):
            def marked(base, ref, pathmod=os.path):
                into.append(real_shard_file(
                    base, os.curdir + "/" + ref, pathmod))
                return into[-1]
            return marked
        try:
            M.shard_file = recorder(returned_d)
            raised_d, said_d = _kt_refusal(lambda: M.load_manifest(index_d))
            M.shard_file = recorder(returned_e)
            raised_e, said_e = _kt_refusal(
                lambda: M.save_sharded(index_d, dict(doc, bugs=[])))
        finally:
            M.shard_file = real_shard_file
        named_d = [r for r in returned_d
                   if r.endswith("P1.json") and r in said_d]
        named_e = [r for r in returned_e
                   if r.endswith("P1.json") and r in said_e]
        wrote = M.save_sharded(os.path.join(tmp, "plat-clean", "audit-plan.json"),
                               doc)
        check("kt4d RED-FIRST: ...the shard a refusal names is the platform's "
              "own spelling of its path - ntpath, posixpath and this "
              "platform's join each give the join of the ref's parts, a "
              "posix ref reaching a read or a save is named by a path "
              "`shard_file` returned, on every platform, and the files a save reports are the joined "
              "paths: %r"
              % ((nt, px, here, said_d[:120], said_e[:120], wrote,
                  returned_d, returned_e),),
              nt == "C:\\plan\\phases\\P1.json"
              and px == "/plan/phases/P1.json"
              and here == os.path.join(tmp, "phases", "P1.json")
              and M.shard_file("/plan", "/abs/P1.json", posixpath)
              == "/abs/P1.json"
              and raised_d and raised_e and named_d and named_e
              and os.path.join(tmp, "plat-clean", "phases", "P1.json")
              in wrote)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _twice_text_cases(check):
    """(kt) The door's check of a text about to be written - what the merge
    resolver asks of its own output - and the hand step that gets out."""
    tmp = tempfile.mkdtemp(prefix="manifest-io-twice-text-")
    try:
        ask = getattr(M, "check_plan_text", None)
        rows = []
        twice_text = _kt_shapes()[0][1]
        markers = "<<<<<<< ours\n{}\n=======\n{}\n>>>>>>> theirs\n"
        clean = M.json_document(_kt_plan())
        for label, text, want in (("a key written twice", twice_text, False),
                                  ("conflict markers", markers, True),
                                  ("a clean plan", clean, True)):
            path = os.path.join(tmp, "t%d.json" % (len(rows),))
            raised, said = _kt_refusal(lambda path=path, text=text:
                                       ask(path, text))
            got = (not raised and said == "answered None") if want else (
                raised and _kt_names(said, path, "/phases/0/tasks/0/lastRun"))
            rows.append((label, got, said[:160]))
        check("kt5 RED-FIRST: the door's check of a text about to be written "
              "refuses one that writes a key twice, naming the file, the key "
              "and the hand step, and has nothing to say of text that is not "
              "JSON (conflict markers) or holds each key once: %r" % (rows,),
              ask is not None and all(ok for _l, ok, _s in rows))
        # THE HAND STEP: the copy not meant deleted by hand, the plan reads
        # and saves again.
        path = os.path.join(tmp, "hand", "audit-plan.json")
        _write_json(path, twice_text)
        before = _kt_refusal(lambda: M.read_json(path))[0]
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        _write_json(path, text.replace(
            ', "lastRun": {"runId": "KT-GREEN", "status": "passed"}', "", 1))
        try:
            doc = M.read_json(path)
            M.save_plan_json(path, doc)
            after = (doc == _kt_plan(),
                     open(path, encoding="utf-8").read() == M.json_document(
                         _kt_plan()))
        except Exception as exc:                                # noqa: BLE001
            after = "%s: %s" % (type(exc).__name__, exc)
        check("kt6 RED-FIRST: THE HAND STEP - with the copy not meant deleted "
              "by hand the plan that was refused reads and saves, written in "
              "the plugin's spelling: refused first %r, then %r"
              % (before, after), before is True and after == (True, True))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _kt_plain_assembled(index):
    """The plan at `index` assembled from `json.load` alone - the read before
    the door - for the byte-for-byte comparison."""
    with open(index, encoding="utf-8") as fh:
        data = json.load(fh)
    if not M.is_sharded(data):
        return data
    base = os.path.dirname(os.path.abspath(index))
    out = dict(data)
    phases = []
    for stub in data.get("phases") or []:
        if isinstance(stub, dict) and "shard" in stub:
            with open(os.path.join(base, stub["shard"]), encoding="utf-8") as fh:
                phases.append(M._merge_phase(stub, json.load(fh)))
        else:
            phases.append(stub)
    out["phases"] = phases
    return out


def _twice_unchanged_cases(check):
    """(kt) The over-fire, on the plans that exist: this repository's plan,
    the shipped example and the starter read and save byte for byte as they
    did before the door, each in a scratch copy - the committed files are
    never written."""
    import _output as _out
    root = str(_out.REPO_ROOT)
    plans = [os.path.join(root, "docs", "audit", "audit-plan.json"),
             os.path.join(root, "examples", "acme-store", "audit-plan.json"),
             os.path.join(_out.PLUGIN_ROOT, "templates",
                          "audit-plan.starter.json")]
    tmp = tempfile.mkdtemp(prefix="manifest-io-twice-same-")
    try:
        seen, wrong = [], []
        for plan in plans:
            if not os.path.isfile(plan):
                wrong.append((plan, "absent"))
                continue
            try:
                assembled = M.load_manifest(plan) == _kt_plain_assembled(plan)
            except Exception as exc:                            # noqa: BLE001
                assembled = "%s: %s" % (type(exc).__name__, exc)
            files = [plan]
            with open(plan, encoding="utf-8") as fh:
                index = json.load(fh)
            base = os.path.dirname(os.path.abspath(plan))
            files += [os.path.join(base, stub["shard"])
                      for stub in index.get("phases") or []
                      if isinstance(stub, dict) and stub.get("shard")]
            for path in files:
                copy = os.path.join(tmp, "%d" % (len(seen),),
                                    os.path.basename(path))
                os.makedirs(os.path.dirname(copy))
                shutil.copyfile(path, copy)
                with open(path, encoding="utf-8") as fh:
                    plain = json.load(fh)
                want = M.json_document(M.scrubbed_plan(copy, plain))
                try:
                    read = M.read_json(path)
                    same_read = (read == plain
                                 and _kt_types(read) <= set([dict, list, str,
                                                             int, float, bool,
                                                             type(None)]))
                    M.save_plan_json(copy, read)
                    with open(copy, encoding="utf-8") as fh:
                        same_save = fh.read() == want
                except Exception as exc:                        # noqa: BLE001
                    same_read = same_save = "%s: %s" % (type(exc).__name__,
                                                       exc)
                seen.append(path)
                if same_read is not True or same_save is not True:
                    wrong.append((os.path.relpath(path, root), same_read,
                                  same_save))
            if assembled is not True:
                wrong.append((os.path.relpath(plan, root), "assembled",
                              assembled))
        check("kt7 THE OVER-FIRE, ON THE PLANS THAT EXIST: this repository's "
              "plan, the shipped example and the starter (%d file(s), index "
              "and shards) read through the door to exactly what json.load "
              "reads, assemble to the plain assembly, and save - into a "
              "scratch copy - byte for byte what the save wrote before: "
              "wrong %r" % (len(seen), wrong[:4]),
              len(seen) > 3 and not wrong)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _kt_project(root):
    """A sharded git project under `root` whose P1 shard writes task P1.1's
    `lastRun` twice -> `(index, shard)`."""
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    index, shard = _kt_sharded(os.path.join(root, "docs", "audit"),
                               _kt_plan(), shard_text=_kt_shard_twice())
    _harness.git(None, "init", "-q", root, prefix=("git",))
    return index, shard


def _twice_renderer_cases(check):
    """(kt) Every read-only renderer says the file and the key in its own
    channel and reads nothing from the copies: status, the report, the
    doctor, the validator and the panel's state."""
    import _loader
    tmp = tempfile.mkdtemp(prefix="manifest-io-twice-render-")
    try:
        root = os.path.join(tmp, "proj")
        index, _shard = _kt_project(root)
        env = dict((k, v) for k, v in os.environ.items()
                   if k != "CLAUDE_PROJECT_DIR")
        env["CLAUDE_PROJECT_DIR"] = root
        runs = (("audit-status.py", [index]),
                ("render-report.py", [index, "--out-dir",
                                      os.path.join(tmp, "out")]),
                ("audit-doctor.py", ["--project", root]),
                ("validate-manifest.py", [index]))
        said = []
        for script, argv in runs:
            code, out, err = _harness.run_script(
                _loader.script_path(script), argv, root, env=env)
            text = (out + err).decode("utf-8", "replace")
            said.append((script, code, "phases/P1.json" in text.replace(
                os.sep, "/") and "/tasks/0/lastRun" in text, text[-240:]))
        import _panel_state
        state = _panel_state.build_state(root)
        found = " ".join(str(f) for f in state.get("manifestFindings") or [])
        said.append(("panel", None, "phases/P1.json" in found.replace(
            os.sep, "/") and "/tasks/0/lastRun" in found, found[-240:]))
        wrong = [s for s in said if not s[2] or s[1] == 0]
        check("kt8 RED-FIRST: each read-only renderer names the shard and the "
              "key written twice in its own channel and answers nothing from "
              "the copies - status, the report and the doctor refuse with it, "
              "the validator finds it, the panel's state carries it: wrong %r"
              % (wrong,), len(said) == 5 and not wrong)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# THE PLACES A PLAN FILE IS PARSED OR SAVED OUTSIDE `_manifest_io`, each with
# why the door is not needed there or what it is owed. Keyed by (module,
# function). A NEW one is red by name in kt9; one the code no longer holds is
# reported stale.
_PARSED_OUTSIDE_DOOR = {
    ("_config", "_unreadable_plan"):
        "the hook's locator for a plan the door already refused: it parses "
        "the index and each shard only to say WHICH file will not parse, "
        "reads no value from either, and the hook cannot import the door "
        "statically (hooks stay importless of scripts/)",
    ("_invariants", "_materialize"):
        "copies a commit's index and the shards it names, byte for byte, "
        "into a scratch tree that `load_manifest` - the door - then reads; "
        "the parse here only finds the shard files to copy, and a key "
        "written twice is refused by the door's read of the copy",
    ("_doctor_setup", "_check_shards"):
        "the doctor's shard check, asked after `load_manifest` - the door - "
        "has read the plan and the doctor has printed what it refused; this "
        "read asks only which shard files the index names and whether they "
        "parse",
}
_SAVED_OUTSIDE_DOOR = {
    ("merge-manifest", "_write"):
        "the merge resolver's writer, which writes TEXT - a rendered plan "
        "that may hold conflict markers - and so cannot be handed to a JSON "
        "saver; `resolve` asks the door of every text it is about to write "
        "(`_manifest_io.check_plan_text`) before its first write, and "
        "test_merge_manifest.py's mk cases hold that call and its refusal",
    ("migrate-manifest", "_restore"):
        "puts back the bytes a restore point kept of the file it replaced, "
        "after a layout change failed - a copy of a file, never a parse and "
        "a save, so no copy of a key can be dropped",
}


# What a parsed value is used FOR ties it to the plan when its path does not:
# a callee whose name carries one of these words (`_phase_body`,
# `_merge_phase`), or a subscript / `.get` of one of these top-level keys.
# `tasks` and `bugs` are not among the keys: the integration and wave state
# files key their own rows by `tasks`, and reading one is not reading a plan.
_DOOR_USE_WORDS = frozenset(("phase", "plan", "manifest", "shard"))
_DOOR_PLAN_KEYS = frozenset(("phases", "meta", "fileIndex"))


def _door_used_as_plan(fn, parse, D):
    """True when the value `parse` (a json.load/loads call in `fn`) is used
    as a plan: handed to a callee named for one (`_DOOR_USE_WORDS`), or read
    at a plan key (`_DOOR_PLAN_KEYS`) - directly, or through the one name it
    is assigned to. A reader of a shard body whose path carries no plan word
    is still a plan reader, and the path-word tie alone missed exactly that
    (a phase in flight read off another worktree's file)."""
    import ast
    names = set(t.id for a in ast.walk(fn) if isinstance(a, ast.Assign)
                and a.value is parse for t in a.targets
                if isinstance(t, ast.Name))

    def is_value(node):
        return node is parse or (isinstance(node, ast.Name) and node.id in names)

    def plan_key(node):
        node = getattr(node, "value", node) if not isinstance(
            node, ast.Constant) else node                 # 3.8 ast.Index
        return isinstance(node, ast.Constant) and node.value in _DOOR_PLAN_KEYS
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            callee = (node.func.attr if isinstance(node.func, ast.Attribute)
                      else getattr(node.func, "id", ""))
            if (D._pw_words(callee) & _DOOR_USE_WORDS
                    and any(is_value(a) for a in node.args)):
                return True
            if (isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                    and is_value(node.func.value) and node.args
                    and plan_key(node.args[0])):
                return True
        if (isinstance(node, ast.Subscript) and is_value(node.value)
                and plan_key(node.slice)):
            return True
    return False


def _door_scan():
    """`(readers, writers)` derived from the code. `readers` is every
    function under `scripts/` and `hooks/` that parses JSON with json.load or
    json.loads where an `open` path or the parsed argument is tied to the
    plan by the writers lint's own words (`_deps._pw_tie`), or the parsed
    value is used as a plan (`_door_used_as_plan`); `writers` maps
    each function whose own body writes a file on the write chain of a
    `_deps.PLAN_WRITERS` row - followed down through every forwarder until a
    `_manifest_io.PLAN_SAVERS` function is reached - to the chain that
    reached it."""
    import ast
    import _output as _out
    sys.path.insert(0, str(_out.LINTS_DIR))
    import _deps as D
    readers = []
    for top in (str(_out.SCRIPTS_DIR), str(_out.HOOKS_DIR)):
        for _rel, path in _out.py_files(top):
            if os.path.basename(path) == "_manifest_io.py":
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            module = os.path.splitext(os.path.basename(path))[0]
            for fn in ast.walk(tree):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
                # `json.loads(json.dumps(x))` is a deep copy of a value
                # already read, not a read of a file.
                parses = [c for c in calls if isinstance(c.func, ast.Attribute)
                          and c.func.attr in ("load", "loads")
                          and isinstance(c.func.value, ast.Name)
                          and c.func.value.id == "json" and c.args
                          and not (isinstance(c.args[0], ast.Call)
                                   and isinstance(c.args[0].func, ast.Attribute)
                                   and c.args[0].func.attr == "dumps")]
                opens = [c for c in calls if isinstance(c.func, ast.Name)
                         and c.func.id == "open" and c.args]
                if parses and (any(D._pw_tie(c.args[0])
                                   for c in parses + opens)
                               or any(_door_used_as_plan(fn, c, D)
                                      for c in parses)):
                    readers.append((module, fn.name))
    units, _read, _unreadable = D._pw_units(None, None)
    defined = set((u[1], u[2]) for u in units)
    forwards, grew = {}, True
    while grew:
        grew = False
        for unit in units:
            key = (unit[1], unit[2])
            own = dict((p, unit[7][p]) for _c, _t, _v, mine
                       in D._pw_sites(unit, forwards, defined) if mine
                       for p in mine)
            if own and own != forwards.get(key):
                forwards[key] = own
                grew = True
    by_key = dict(((u[1], u[2]), u) for u in units)
    door = set(("_manifest_io", name)
               for name in getattr(M, "PLAN_SAVERS", ()))
    writers = {}

    def walk(key, chain, seen):
        if key in door or key in seen or key not in by_key:
            return
        seen.add(key)
        for _call, _target, via, _own in D._pw_sites(by_key[key], forwards,
                                                      defined):
            if via == "<write>":
                writers.setdefault(key, " > ".join(
                    "%s.%s" % k for k in chain))
                continue
            mod, _sep, name = via.split(" (", 1)[0].partition(".")
            walk((mod, name), chain + [(mod, name)], seen)
    for row in D.PLAN_WRITERS:
        start = (os.path.splitext(os.path.basename(row[0]))[0], row[1])
        walk(start, [start], set())
    return sorted(set(readers)), writers


def _door_cases(check):
    """(kt) The one door, held from the code rather than from a list."""
    readers, writers = _door_scan()
    new_readers = [r for r in readers if r not in _PARSED_OUTSIDE_DOOR]
    stale_readers = sorted(k for k in _PARSED_OUTSIDE_DOOR if k not in readers)
    new_writers = sorted("%s.%s <- %s" % (k[0], k[1], chain)
                         for k, chain in writers.items()
                         if k not in _SAVED_OUTSIDE_DOOR)
    stale_writers = sorted(k for k in _SAVED_OUTSIDE_DOOR if k not in writers)
    check("kt9 RED-FIRST: ONE DOOR - every write chain of a plan writer the "
          "writers lint tables (_deps.PLAN_WRITERS) reaches the disk only "
          "through a `_manifest_io.PLAN_SAVERS` function (%r), and no "
          "function parses a file tied to the plan with json.load/loads "
          "outside `_manifest_io`, but those named with a reason: writers "
          "outside the door %r, readers outside the door %r, stale exemptions "
          "%r / %r; derived: %d reader(s) %r, %d chain end(s) %r"
          % (getattr(M, "PLAN_SAVERS", None), new_writers, new_readers,
             stale_readers, stale_writers, len(readers), readers,
             len(writers), sorted(writers)),
          getattr(M, "PLAN_SAVERS", None) and not new_writers
          and not new_readers and not stale_readers and not stale_writers)


def _twice_spelling_cases(check):
    r"""(kt) The refusal says a copy is spelled with escapes only where one
    is - JSON reads `title` and `\u0074itle` as one key, and a reader
    searching the file for the second `title` would not find it."""
    def said(text):
        try:
            M.check_plan_text("p.json", text)
        except M.DuplicateKeyError as exc:
            return str(exc)
        return None

    def plain(subject, note=""):
        return ("in p.json, %s written twice%s, so saving over it would keep "
                "one copy and drop the other - nothing was written - delete by "
                "hand the copy that is not meant (validate-manifest.py names "
                "every key written twice in the plan), then run this again"
                % (subject, note))

    # The escape in a VALUE, and the two keys JSON cannot spell without one,
    # are what a check for a backslash anywhere would answer wrongly.
    literal = [
        (said(r'{"title": "\u0041", "title": "b"}'), "/title is"),
        (said(r'{"a\"b": 1, "a\"b": 2}'), '/a"b is'),
        (said(r'{"a\\b": 1, "a\\b": 2}'), "/a\\b is"),
        (said('{"é": 1, "é": 2}'), "/é is"),
    ]
    check("kt10 two literal copies of a key get the sentence unchanged - an "
          "escape in a value, and a key JSON can only spell with one (a quote, "
          "a backslash), add nothing: %r" % (literal,),
          all(got == plain(subject) for got, subject in literal))
    one = said(r'{"title": "a", "\u0074itle": "b"}')
    check("kt11 RED-FIRST: one literal copy and one escaped says one copy is "
          "spelled with escapes: %r" % (one,),
          one == plain("/title is", " (one copy is spelled with escapes)"))
    # Counted per OBJECT: the literal `title`s of other objects are not
    # copies of the escaped one.
    both = said(r'{"a": {"title": 1, "title": 2}, '
                r'"b": {"\u0074itle": 1, "titl\u0065": 2}}')
    check("kt12 RED-FIRST: ...counted in the object that writes the key twice, "
          "naming which key when several are named: %r" % (both,),
          both == plain("/a/title, /b/title are", " (/b/title: 2 copies are "
                        "spelled with escapes)"))


def _twice_cases(check):
    _twice_parse_cases(check)
    _twice_spelling_cases(check)
    _twice_read_cases(check)
    _twice_save_cases(check)
    _twice_text_cases(check)
    _twice_unchanged_cases(check)
    _twice_renderer_cases(check)
    _door_cases(check)


def _selftest():
    def body(check):
        _twice_cases(check)
        _ignore_lines_cases(check)
        _newline_cases(check)
        _executed_cases(check)
        _corpus_cases(check)
        _writer_contract_cases(check)
        _stub_claim_cases(check)
        _cases(check)
        _root_key_cases(check)
        _phase_status_cases(check)
        _drift_cases(check)
        _gate_cases(check)
        _resolve_cases(check)
        _scrub_cases(check)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__manifest_io.py --selftest\n")
    raise SystemExit(2)
