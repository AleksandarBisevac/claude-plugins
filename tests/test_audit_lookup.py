#!/usr/bin/env python3
"""
The cases for `status/audit-lookup.py` - one question, one answer, one pointer.

THE DISCIPLINE EVERY CASE HOLDS TO: a lookup that matches nothing SAYS SO
(`al0`, `al5`, `al7`) and never reads a sibling id or a similar path as the
answer instead - `al7` is the over-fire case, a path that almost matches an
indexed one, and it must come back exactly as unmatched as a path sharing
nothing with the index at all. An id that exists but does not apply to the
question (a task that was never cancelled) is a different, legitimate answer
and not a miss (`al2`).

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import contextlib
import io
import copy
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                      # noqa: E402
import _output                                      # noqa: E402  (CLIPPED_MARK, the cut a payload must never carry)
import _journal_io                                  # noqa: E402
import _evidence_io as _evio                        # noqa: E402
import _clause_coverage as _cc                      # noqa: E402  (the one numbering the drive reads a writer's answer against)
import _filed_returns as _fr                        # noqa: E402  (the note a retry's reason is kept in)
import test__suite_command as _sc                   # noqa: E402  (the self-running suite fixtures)

M = _loader.load_script("audit-lookup.py", modname="audit_lookup")


def _manifest():
    return {
        "phases": [
            {"id": "P1", "status": "done", "tasks": [
                {"id": "P1.1", "status": "done",
                 "files": ["src/a.py", "src/c.py"]},
                {"id": "P1.2", "status": "cancelled",
                 "outcome": {"descriptive": "Cancelled: superseded by P1.3"}},
                {"id": "P1.3", "status": "pending"},
            ]},
            {"id": "P2", "status": "cancelled", "summary": "Cancelled: scope dropped",
             "tasks": []},
        ],
        "bugs": [
            {"id": "BUG-1", "status": "wontfix", "notes": "not reachable in prod",
             "fixedIn": None, "taskId": None},
        ],
        "fileIndex": {
            "src/a.py": ["P1.1", "P1.2"],
            "src/b.py": ["P1.1"],
        },
    }


def _cases(check):
    man = _manifest()

    # --- cancel -------------------------------------------------------------
    found, msg = M.cancel_lookup(man, [], "P9.9")
    check("al0 an id this manifest does not have at all is the one true miss "
          "- found is False and the message names the id: %r" % (msg,),
          found is False and "P9.9" in msg)

    found, payload = M.cancel_lookup(man, [], "P1.1")
    check("al2 a task that exists but was never cancelled is a legitimate "
          "answer, not a miss - `cancelled: False` with its real status: %r"
          % (payload,),
          found is True and payload["cancelled"] is False
          and payload["status"] == "done")

    found, payload = M.cancel_lookup(man, [], "P1.2")
    check("al3 a cancelled TASK's reason comes off `outcome.descriptive`, "
          "exactly where the cancel verb itself writes it, with a pointer at "
          "that field: %r" % (payload,),
          found is True and payload["cancelled"] is True
          and "superseded by P1.3" in payload["reasonText"]
          and payload["pointer"] == "P1.2.outcome.descriptive in the manifest")

    found, payload = M.cancel_lookup(man, [], "P2")
    check("al4 a cancelled PHASE's reason comes off `summary` instead - the "
          "field the cancel verb actually writes for a phase, never "
          "`outcome` which phases do not carry: %r" % (payload,),
          found is True and payload["kind"] == "phase"
          and "scope dropped" in payload["reasonText"]
          and payload["pointer"] == "P2.summary in the manifest")

    # A journal row for the SAME task, plus a decoy row for its phase under one
    # id that could be confused for the other if matching read `target`
    # instead of `details`.
    rows = [
        {"action": "phase.cancel", "ts": "2026-01-01T00:00:00Z",
         "details": {"phaseId": "P1", "reason": "phase-level reason"},
         "_file": "2026-01.a.jsonl"},
        {"action": "task.cancel", "ts": "2026-01-02T00:00:00Z",
         "details": {"taskId": "P1.2", "phaseId": "P1",
                    "reason": "superseded by P1.3"},
         "_file": "2026-01.a.jsonl"},
    ]
    found, payload = M.cancel_lookup(man, rows, "P1.2")
    check("al5 the journal cross-check matches by `details.taskId`, never by "
          "a shared phase id or the row's shard `target` - the decoy "
          "phase.cancel row above must not be picked up for the task's own "
          "question: %r" % (payload.get("journal"),),
          payload["journal"]["reason"] == "superseded by P1.3"
          and payload["journal"]["ts"] == "2026-01-02T00:00:00Z")

    found, payload = M.cancel_lookup(man, [], "P1.2")
    check("al6 with NO journal rows at all the manifest's own fields still "
          "answer the question - the journal cross-check is a bonus pointer, "
          "never a requirement for the answer to exist: %r" % (payload,),
          found is True and "journal" not in payload)

    # --- bug ------------------------------------------------------------------
    found, msg = M.bug_lookup(man, "BUG-9")
    check("al7 a bug id not in `bugs[]` is a true miss: %r" % (msg,),
          found is False and "BUG-9" in msg)

    found, payload = M.bug_lookup(man, "BUG-1")
    check("al8 a bug's conclusion is its own `status`/`notes` - there is no "
          "separate resolution field in this schema, so this is the honest "
          "answer rather than an invented one: %r" % (payload,),
          found is True and payload["status"] == "wontfix"
          and payload["notes"] == "not reachable in prod"
          and payload["pointer"] == "bugs[0] in the manifest")

    # --- stored against derived ------------------------------------------------
    # The answer is the DERIVED value, and where the stored one differs both are
    # printed with the basis - a lookup that echoed the stored field would give the
    # stale answer the derivation exists to correct.
    stale = _manifest()
    stale["phases"].append({"id": "P3", "status": "in_progress",
                            "review": {"status": "passed"},
                            "tasks": [{"id": "P3.1", "status": "done",
                                       "commit": "abc1234", "bugId": "BUG-2"}]})
    stale["bugs"].append({"id": "BUG-2", "status": "triaged", "notes": None,
                          "fixedIn": None, "taskId": "P3.1"})
    found, payload = M.bug_lookup(stale, "BUG-2")
    lines = M._render_human("bug", "BUG-2", found, payload)
    check("al30 a bug whose fix task is done reads its DERIVED status and "
          "fixedIn, and the render says what is stored, what is derived, and on "
          "what basis: %r / %r" % (payload, lines),
          found is True and payload["status"] == "fixed"
          and payload["fixedIn"] == "abc1234"
          and payload["stored"] == {"status": "triaged", "fixedIn": None}
          and any("stored triaged, derived fixed" in ln
                  and "fixedIn stored None, derived abc1234" in ln
                  and "(fix task P3.1 is done at abc1234)" in ln for ln in lines))
    found, payload = M.cancel_lookup(stale, [], "P3")
    lines = M._render_human("cancel", "P3", found, payload)
    check("al31 a phase's status is the derived one too, with the stored value "
          "and basis beside it where they differ: %r" % (lines,),
          payload["status"] == "done" and payload["stored"] == "in_progress"
          and any("stored in_progress, derived done" in ln
                  and "review.status passed" in ln for ln in lines))
    found, payload = M.bug_lookup(man, "BUG-1")
    lines = M._render_human("bug", "BUG-1", found, payload)
    check("al32 SECOND DIRECTION: where stored and derived agree nothing about a "
          "difference is said - the case that goes red when the line is printed "
          "unconditionally: %r" % (lines,),
          "stored" not in payload and not any("derived" in ln for ln in lines))

    # --- file -------------------------------------------------------------
    found, msg = M.file_lookup(man, "src/c.py")
    check("al9 a path fileIndex never recorded is a miss - no nearest-path "
          "guess: %r" % (msg,), found is False)

    found, msg = M.file_lookup(man, "src/a")
    check("al10 THE OVER-FIRE CASE: a path that is a PREFIX of an indexed one "
          "must read exactly as unmatched as one sharing nothing with the "
          "index - a lookup that matched on prefix would be a search wearing "
          "a lookup's name: %r" % (msg,), found is False)

    found, payload = M.file_lookup(man, "src/a.py")
    check("al11 the LAST entry in fileIndex[path] is the answer, by the "
          "index's own append-only convention - never the first or a count: "
          "%r" % (payload,),
          found is True and payload["last"] == "P1.2"
          and payload["lastStatus"] == "cancelled"
          and payload["declaringTasks"] == ["P1.1", "P1.2"])

    # A RANGED DECLARATION: `add`/`scope` key the row by the PATH, so a lookup of
    # the entry as the task spells it must find that row, not report it absent.
    _rg = _manifest()
    _rg["phases"][0]["tasks"].append({"id": "P1.4", "status": "pending",
                                      "files": ["src/q.ts:10-20"]})
    _rg["fileIndex"]["src/q.ts"] = ["P1.4"]
    found, payload = M.file_lookup(_rg, "src/q.ts:10-20")
    found_b, brief = M.brief_lookup(_rg, "P1.4")
    check("al40 a `:line-range` entry is looked up by its PATH - the key the gate, "
          "the validator and the writers use - and keeps the entry as typed in "
          "the answer: %r" % ((payload, brief),),
          found is True and payload["last"] == "P1.4"
          and payload["path"] == "src/q.ts:10-20" and found_b is True
          and brief["files"][0]["last"] == "P1.4")
    found, msg = M.file_lookup(_rg, "src/q")
    check("al41 SECOND DIRECTION: the match is still exact on the path - a prefix "
          "of the key is a miss: %r" % (msg,), found is False)

    # --- brief --------------------------------------------------------------
    # The one thing a spawn prompt is missing: `task.files` is already handed
    # to an executor, but who last declared each of those paths is not - and
    # that is the question `brief_lookup` answers in one call, folding
    # `file_lookup` over a task's own `files` instead of leaving an agent to
    # grep the manifest or the journal for it.
    found, msg = M.brief_lookup(man, "P9.9")
    check("al14 a task id this manifest does not have at all is a miss, "
          "exactly like the other three questions: %r" % (msg,),
          found is False and "P9.9" in msg)

    found, msg = M.brief_lookup(man, "P2")
    check("al15 a PHASE id is a miss here, never an empty-files answer - "
          "`files` is a task field, and brief_lookup does not inherit "
          "cancel_lookup's phase reading just because a phase id resolves "
          "fine there: %r" % (msg,),
          found is False)

    found, payload = M.brief_lookup(man, "P1.3")
    check("al16 a task that declares no files yet is a legitimate answer, "
          "not a miss - the question was answerable and the plan simply "
          "names nothing here yet: %r" % (payload,),
          found is True and payload["files"] == [])

    found, payload = M.brief_lookup(man, "P1.1")
    check("al17 brief_lookup is file_lookup folded over the task's OWN "
          "files, in the task's own declared order - one entry per "
          "declared path, including one `fileIndex` never recorded, so a "
          "caller does not have to tell the two cases apart itself: %r"
          % (payload,),
          found is True and payload["files"] == [
              {"path": "src/a.py", "declaringTasks": ["P1.1", "P1.2"],
               "last": "P1.2", "lastStatus": "cancelled"},
              {"path": "src/c.py", "declaringTasks": [], "last": None,
               "lastStatus": None},
          ])

    # --- run ------------------------------------------------------------------
    # A long gate runs in the background under `run_in_background` and its
    # verdict is read from the evidence ledger, not from a truncated terminal -
    # these rows are shaped exactly as `_evio.row_for` writes them, MAX_FAILING
    # truncation already applied by the writer, never re-derived here.
    r1 = {"v": 1, "runId": "R-1", "ts": "2026-06-01T10:00:00Z",
          "scope": "task", "taskId": "P1.1", "status": "passed", "failed": [],
          "steps": [{"name": "lint", "exit": 0, "durationMs": 120}]}
    r2 = {"v": 1, "runId": "R-2", "ts": "2026-06-02T10:00:00Z",
          "scope": "task", "taskId": "P1.1", "status": "failed",
          "failed": ["gate"],
          "steps": [{"name": "gate", "exit": 1, "durationMs": 500,
                     "outcome": "failed",
                     "failing": ["AssertionError: x != y"],
                     "failingBasis": "jest summary line",
                     "failingSuites": ["tests/test_x.py"],
                     "failingSuitesBasis": "1 suite named"}],
          "verdictSource": "reused",
          "reusedFrom": {"runId": "R-1", "ts": "2026-06-01T10:00:00Z",
                         "status": "passed"}}
    r3 = {"v": 1, "runId": "R-3", "ts": "2026-06-03T10:00:00Z",
          "scope": "phase", "phaseId": "P1", "status": "passed", "failed": [],
          "steps": [{"name": "selftests", "exit": 0, "durationMs": 300}]}
    run_rows = [r1, r2, r3]

    found, payload = M.run_lookup(run_rows, "R-2")
    check("rl1 a known runId answers the bounded render of that one row - "
          "status, per-step exit/duration/outcome, the failing lines and "
          "failingSuites with their bases EXACTLY as recorded, and "
          "verdictSource/reusedFrom because this row is a repeat: %r"
          % (payload,),
          found is True and payload["status"] == "failed"
          and payload["steps"][0]["failing"] == ["AssertionError: x != y"]
          and payload["steps"][0]["failingSuites"] == ["tests/test_x.py"]
          and payload["verdictSource"] == "reused"
          and payload["reusedFrom"]["runId"] == "R-1")

    # A PASSED run can carry a step that exited 1 with failing lines: the
    # failure a mute quarantined. The lookup says which mute, or the row reads
    # as a contradiction.
    r_muted = {"v": 1, "runId": "R-M", "ts": "2026-06-04T10:00:00Z",
               "scope": "task", "taskId": "P1.2", "status": "passed",
               "failed": [],
               "steps": [{"name": "unit", "exit": 1, "durationMs": 40,
                          "failing": ["cart > rejects a negative quantity"],
                          "failingSuites": ["src/cart.test.ts"],
                          "muted": [{"test": "src/cart.test.ts",
                                     "bugId": "B1", "until": "2026-10-01"}]}],
               "muted": [{"test": "src/cart.test.ts", "bugId": "B1",
                          "until": "2026-10-01"}]}
    found_m, payload_m = M.run_lookup([r_muted], "R-M")
    muted_lines = M._render_human("run", "R-M", found_m, payload_m)
    check("rl1m a MUTED step is explained: the run lookup prints "
          "`muted: <test> (bug <id>, until <date>)` under the step, so a "
          "passed run showing exit=1 and failing lines is not a "
          "contradiction: %r" % (muted_lines,),
          found_m is True
          and "    muted: src/cart.test.ts (bug B1, until 2026-10-01)"
          in muted_lines)
    check("rl1n ALLOW: a step no mute excused prints no `muted:` line: %r"
          % (M._render_human("run", "R-2", True,
                             M.run_lookup(run_rows, "R-2")[1]),),
          not any("muted:" in ln for ln in M._render_human(
              "run", "R-2", True, M.run_lookup(run_rows, "R-2")[1])))

    found, msg = M.run_lookup(run_rows, "R-9")
    check("rl2 an unknown runId is a miss worded like `bug`'s own unknown-id "
          "miss - never 'no such run', which reads as a stronger claim than "
          "an unreadable ledger is entitled to: %r" % (msg,),
          found is False and "R-9" in msg)

    found, payload = M.run_lookup(run_rows, "latest", task_id="P1.1")
    check("rl3 'latest' with --task answers the NEWEST recorded row for that "
          "task - never the first with a matching subject, which is exactly "
          "the mutation this case is written to catch on a fixture holding "
          "two rows for the same task: %r" % (payload,),
          found is True and payload["runId"] == "R-2")

    found, payload = M.run_lookup(run_rows, "latest", phase_id="P1")
    check("rl4 'latest' with --phase reads the phase's own subject key, not "
          "the task's: %r" % (payload,),
          found is True and payload["runId"] == "R-3")

    found, msg = M.run_lookup(run_rows, "latest", task_id="P9.9")
    check("rl5 'latest' for a subject with no recorded run at all is a miss "
          "too, worded for the subject rather than a runId: %r" % (msg,),
          found is False and "P9.9" in msg)

    found, msg = M.run_lookup([], "R-9", unreadable=2)
    check("rl6 an unreadable ledger is SAID, never read as 'no such run' - "
          "the miss folds in how many ledger files could not be read, so a "
          "caller does not mistake a run that is genuinely absent for one "
          "sitting in a file nothing here could open: %r" % (msg,),
          found is False and "2" in msg and "could not be read" in msg)

    aliased_rows = [{"v": 1, "runId": "R-old", "ts": "2026-06-01T10:00:00Z",
                     "scope": "task", "taskId": "P1.1old", "status": "passed",
                     "failed": [], "steps": []}]
    found, payload = M.run_lookup(
        aliased_rows, "latest", task_id="P1.9",
        aliases={("task", "P1.1old"): ("task", "P1.9")})
    check("rl7 a task moved to a new id still answers 'latest' under the new "
          "id - the alias map `subject_aliases` builds is read exactly as "
          "`_evio.latest_by_subject` reads it elsewhere: %r" % (payload,),
          found is True and payload["runId"] == "R-old")

    r4 = {"v": 1, "runId": "R-4", "ts": "2026-06-04T10:00:00Z",
          "scope": "task", "taskId": "P1.1", "status": "could-not-run",
          "failed": [],
          "steps": [{"name": "unit", "exit": 1, "durationMs": 90,
                     "outcome": "could-not-run",
                     "outcomeBasis": "no test files found",
                     "derivedGap": True}]}
    found, payload = M.run_lookup([r1, r4], "R-4")
    check("rl8 a `could-not-run` row keeps its step's `outcomeBasis` and "
          "`derivedGap` in the rendered payload - the reason nothing was "
          "measured, not only the word that says nothing was: %r"
          % (payload,),
          found is True
          and "outcomeBasis" in payload["steps"][0]
          and payload["steps"][0]["outcomeBasis"] == "no test files found"
          and payload["steps"][0].get("derivedGap") is True)
    lines = M._render_human("run", "R-4", found, payload)
    check("rl9 `audit-lookup run <runId>` NAMES why the step could not run, "
          "in its human rendering, and marks a derived-run gap as such rather "
          "than leaving a reader to guess from the bare outcome word: %r"
          % (lines,),
          any("no test files found" in line for line in lines)
          and any("derived" in line.lower() for line in lines))

    found, payload = M.run_lookup([r1], "R-1")
    lines_r1 = M._render_human("run", "R-1", found, payload)
    check("rl10 THE ALLOW CASE: a PASSED step's rendered lines read exactly "
          "as they did before either key existed - no `outcomeBasis`/"
          "`derivedGap` line appears for a step that carries neither: %r"
          % (lines_r1,),
          lines_r1 == ["run R-1 (task P1.1): passed",
                      "  lint: exit=0 durationMs=120",
                      "pointer: evidence ledger row for runId 'R-1'"])

    # --- CLI: main(), a real manifest on disk, --json and the exit code ----
    tmp = _harness.fixture_root("audit-lookup-")
    try:
        os.makedirs(os.path.join(tmp, "docs", "audit"))
        mpath = os.path.join(tmp, "docs", "audit", "audit-plan.json")
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(man, fh)
        _journal_io.append(tmp, {"action": "task.cancel", "actor": "probe",
                                 "ts": "2026-01-02T00:00:00Z",
                                 "details": {"taskId": "P1.2", "phaseId": "P1",
                                            "reason": "superseded by P1.3"}})

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "cancel", "P1.2", "--json"])
        payload = json.loads(out.getvalue())
        check("al12 the CLI answers a real manifest+journal pair and exits 0 "
              "on a match, with the journal cross-check attached: %r"
              % (payload,),
              rc == M.E_OK and payload["found"] is True
              and payload["answer"]["journal"]["reason"]
              == "superseded by P1.3")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "file", "src/nope.py"])
        check("al13 a CLI miss exits non-zero rather than zero-with-a-message "
              "- a caller scripting this cannot mistake a miss for a match: "
              "%r" % (rc,),
              rc == M.E_NOMATCH and "no match" in out.getvalue())

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "brief", "P1.1", "--json"])
        payload = json.loads(out.getvalue())
        check("al18 the CLI answers `brief` for a real manifest on disk and "
              "exits 0 on a match: %r" % (payload,),
              rc == M.E_OK and payload["found"] is True
              and payload["answer"]["files"][0]["last"] == "P1.2")

        # --- CLI: brief also carries `executor.runsGate`, resolved ----------
        # A project of its own beside the manifest, so a config written here
        # never reaches the `run` cases below, which resolve `tmp` as theirs.
        proj = os.path.join(tmp, "proj")
        cfg_dir = os.path.join(proj, ".claude")
        os.makedirs(cfg_dir)
        cfg_path = os.path.join(cfg_dir, "audit.config.json")

        def _write_cfg(text):
            with open(cfg_path, "w", encoding="utf-8") as fh:
                fh.write(text)

        def _brief(*extra):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = M.main([mpath, "brief", "P1.1", "--project", proj]
                            + list(extra))
            return rc, out.getvalue(), err.getvalue()

        _write_cfg(json.dumps({"executor": {"runsGate": "full"}}))
        rc, text, _err = _brief()
        check("rg1 a config setting executor.runsGate to `full` puts that "
              "reading in brief's text, with the key and the file as its "
              "basis, beside the file answers it already printed: %r" % (text,),
              rc == M.E_OK
              and "executor.runsGate: full" in text
              and "set by executor.runsGate in .claude/audit.config.json" in text
              and "default" not in text
              and "last declared by P1.2" in text)
        rc, text, _err = _brief("--json")
        gate = json.loads(text)["answer"].get("runsGate") if rc == M.E_OK else None
        check("rg2 the same reading in --json: `runsGate` carries the word, "
              "default false, and the key as its basis: %r" % (gate,),
              gate is not None and gate.get("reading") == "full"
              and gate.get("default") is False
              and "executor.runsGate" in (gate.get("basis") or ""))

        os.remove(cfg_path)
        rc, text, _err = _brief()
        rc_j, text_j, _err = _brief("--json")
        gate = json.loads(text_j)["answer"].get("runsGate") if rc_j == M.E_OK else None
        check("rg3 with NO config file, brief prints own-tests and says it is "
              "the default because the file is absent - in text and in "
              "--json: %r / %r" % (text, gate),
              rc == M.E_OK
              and "executor.runsGate: own-tests (the default" in text
              and "no .claude/audit.config.json" in text
              and gate is not None and gate.get("reading") == "own-tests"
              and gate.get("default") is True)

        _write_cfg(json.dumps({"executor": {"maxHours": 2}}))
        rc, text, _err = _brief()
        check("rg4 a config file WITHOUT the key reads the same default, and "
              "the basis says the key is what is absent, not the file: %r"
              % (text,),
              rc == M.E_OK
              and "executor.runsGate: own-tests (the default" in text
              and "not set in .claude/audit.config.json" in text)

        # The allow twin of rg5: own-tests WRITTEN in the file is a setting,
        # not the default - catches a refusal or a basis that keys on the
        # word rather than on whether the key was present.
        _write_cfg(json.dumps({"executor": {"runsGate": "own-tests"}}))
        rc, text, _err = _brief()
        check("rg6 own-tests set explicitly is reported as SET, not as the "
              "default it happens to equal: %r" % (text,),
              rc == M.E_OK
              and "executor.runsGate: own-tests (set by executor.runsGate" in text
              and "default" not in text)

        _write_cfg(json.dumps({"executor": {"runsGate": "fast"}}))
        rc, text, err = _brief()
        rc_j, text_j, err_j = _brief("--json")
        check("rg5 an unrecognised value is a refusal: non-zero exit, the "
              "value named, and NO reading printed - never the default it "
              "might have been folded into - in text and in --json: "
              "%r %r %r / %r %r %r" % (rc, text, err, rc_j, text_j, err_j),
              rc not in (M.E_OK, M.E_NOMATCH) and rc_j == rc
              and "'fast'" in err and "'fast'" in err_j
              and text == "" and text_j == ""
              and "own-tests" not in err.split("one of")[0])

        _write_cfg("{not json")
        rc, text, err = _brief()
        check("rg7 a config file that does not parse is refused too, with "
              "the parse error named - the reading cannot be known, so "
              "printing the default would be a guess: %r %r %r"
              % (rc, text, err),
              rc not in (M.E_OK, M.E_NOMATCH) and text == ""
              and "audit.config.json" in err)
        os.remove(cfg_path)

        # --- CLI: run, through a real evidence ledger on disk -----------------
        # `mpath` already sits at the DEFAULT `docs/audit/audit-plan.json`
        # location, so the ledger's own default resolution finds it with no
        # config override - the same path `project_config_for` would compute.
        _evio.append_row(tmp, dict(r1))
        _evio.append_row(tmp, dict(r2))

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "run", "R-2", "--json"])
        payload = json.loads(out.getvalue())
        check("al20 the CLI answers `run` for a real evidence ledger on disk, "
              "read through the same `--project` resolution `cancel` already "
              "uses: %r" % (payload,),
              rc == M.E_OK and payload["found"] is True
              and payload["answer"]["runId"] == "R-2"
              and payload["answer"]["verdictSource"] == "reused")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "run", "latest", "--task", "P1.1", "--json"])
        payload = json.loads(out.getvalue())
        check("al21 the CLI wires `latest` --task through to the newest "
              "recorded run for that task: %r" % (payload,),
              rc == M.E_OK and payload["found"] is True
              and payload["answer"]["runId"] == "R-2")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "run", "latest"])
        check("al22 `run latest` with NEITHER --phase nor --task is a usage "
              "error (exit 2), not a miss (exit 1) - the caller asked an "
              "ambiguous question, not one this ledger could answer 'no' to: "
              "%r" % (rc,),
              rc == M.E_USAGE)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "run", "latest", "--phase", "P1", "--task",
                        "P1.1"])
        check("al23 SECOND DIRECTION: `run latest` with BOTH --phase and "
              "--task is the same usage error, not a silent pick of one: %r"
              % (rc,), rc == M.E_USAGE)

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = M.main([mpath, "run", "R-9"])
        check("al24 an unknown runId through the real CLI exits non-zero "
              "with the miss sentence, exactly as `bug`/`file`/`brief` do "
              "for their own unknowns: %r" % (rc,),
              rc == M.E_NOMATCH and "no" in out.getvalue().lower())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cli(argv, cwd):
    """`(exit, stdout)` of this command run as the main loop runs it: a process."""
    import subprocess
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")
    done = subprocess.run(
        [sys.executable, _loader.script_path("audit-lookup.py")] + argv,
        cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _in_process(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = M.main(argv)
    return code, out.getvalue()


def _success_line_cases(check):
    """A lookup's answer is a payload, printed whole, `--verbose` or not; a
    miss, in full, as it always was."""
    tmp = _harness.fixture_root("audit-lookup-sl-")
    mpath = os.path.join(tmp, "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(_manifest(), fh)
    code, answer = _cli([mpath, "file", "src/a.py"], tmp)
    check("sl1 a `file` answer prints whole - the answer line AND its pointer, "
          "byte for byte what `main` prints - never folded into a success "
          "line: %r" % (answer,),
          code == M.E_OK
          and answer == _in_process([mpath, "file", "src/a.py"])[1]
          and len(answer.splitlines()) == 2
          and answer.splitlines()[1].startswith("pointer: "))
    vcode, verbose = _cli([mpath, "brief", "P1.1", "--verbose"], tmp)
    check("sl2 `--verbose` is accepted and prints the answer `main` prints, "
          "byte for byte: %r" % (verbose,),
          vcode == M.E_OK
          and verbose == _in_process([mpath, "brief", "P1.1"])[1]
          and len(verbose.splitlines()) > 1)
    bcode, brief = _cli([mpath, "brief", "P1.1"], tmp)
    check("sl3 a `brief` longer than the byte bound - the answer folded into an "
          "executor's spawn prompt - prints byte-identical to `--verbose`: "
          "nothing cut, `executor.runsGate` included: %r" % (brief,),
          bcode == M.E_OK and brief == verbose
          and len(brief.encode("utf-8")) > 200
          and "executor.runsGate: " in brief
          and _output.CLIPPED_MARK not in brief)
    miss = _cli([mpath, "file", "src/nope.py", "--verbose"], tmp)
    check("sl4 a miss prints as it always did, `--verbose` or not: %r"
          % (miss,),
          miss[0] == M.E_NOMATCH
          and miss == _cli([mpath, "file", "src/nope.py"], tmp)
          and miss[1] == _in_process([mpath, "file", "src/nope.py"])[1])


_BF_START = "2026-01-01T00:00:00Z"
_BF_REQUEST = "Make refunds add up exactly.\n  Keep the remainder rule as it is.\n"
_BF_EXEC = ('{"gates": {}, "outcome": {"technical": "t", "descriptive": "d"},\n'
            ' "testsAdded": ["bf_case"], "stamp": "audit-stamp: v2 x",\n'
            ' "redFirst": {"status": "proved", "basis": "exit 1", "at": "z"}}\n')


def _bf_manifest(attempts=1, request=_BF_REQUEST):
    phase = {"id": "P1", "title": "Refunds", "status": "in_progress",
             "desiredOutcome": "refunds add up to the order total",
             "testGate": ["test"],
             "tasks": [{"id": "P1.1", "title": "split", "status": "in_progress",
                        "description": "Split a refund across lines,\n"
                                       "  remainder to the last line.",
                        "files": ["src/refund.py", "tests/test_refund.py"],
                        "docs": ["docs/refunds.md"],
                        "skills": ["writing-python"],
                        "tests": {"mode": "tdd", "expectRedFirst": True,
                                  "add": ["tests/test_refund.py: sums exactly"],
                                  "gate": ["test", "unit:api",
                                           "python3 tests/test_refund.py"]},
                        "startedAt": _BF_START, "attempts": attempts,
                        "maxAttempts": 3}]}
    if request is not None:
        phase["request"] = request
    return {"meta": {"version": 2,
                     "buildCommands": {"test": "python3 -m pytest"}},
            "phases": [phase],
            "fileIndex": {"src/refund.py": ["P1.1"],
                          "tests/test_refund.py": ["P1.1"]},
            "bugs": []}


def _bf_signed_phase():
    """A phase of three closed tasks, each with its own commit, files and gate."""
    man = _bf_manifest()
    tasks = []
    for n, sha in ((1, "a" * 40), (2, "b" * 40), (3, "c" * 40)):
        tasks.append({"id": "P1.%d" % n, "title": "t%d" % n, "status": "done",
                      "description": "task %d asked this" % n,
                      "files": ["src/m%d.py" % n],
                      "tests": {"mode": "gate-only", "add": [],
                                "expectRedFirst": False,
                                "gate": ["test", "unit:api"] if n == 2
                                else ["python3 tests/t%d.py" % n]},
                      "commit": sha, "startedAt": _BF_START, "attempts": 1,
                      "maxAttempts": 3,
                      "testEvidence": {"runId": "run-%d" % n,
                                       "status": "passed", "at": "z"}})
    man["phases"][0]["tasks"] = tasks
    return man


def _brief_cases(check):
    """`brief --role` writes the whole brief to a file the agent is handed by
    path; the reviewer's waits for the executor's filed return; the phase
    reviewer's carries the request and every task's own record."""
    root = _harness.fixture_root("audit-lookup-bf-")
    # Read with a default so a module without them fails its cases rather
    # than raising out of the block before any case ran.
    refused = getattr(M, "E_REFUSED", "no E_REFUSED")

    def project(name, manifest):
        proj = os.path.join(root, name)
        os.makedirs(os.path.join(proj, ".claude"))
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
        return proj, mpath

    def brief(proj, mpath, node_id, role):
        out, err = io.StringIO(), io.StringIO()
        # argparse answers an unknown flag with SystemExit; caught, so a parser
        # that does not know `--role` is a failed case and not an aborted run.
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = M.main([mpath, "brief", node_id, "--role", role,
                               "--project", proj])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue() + err.getvalue()

    def brief_file(proj, node_id, name):
        return os.path.join(proj, ".claude", "state", "briefs", node_id, name)

    def read(path):
        try:
            with open(path, "r", encoding="utf-8", newline="") as fh:
                return fh.read()
        except OSError:
            return None


    # ---- the executor's brief ---------------------------------------------
    proj, mpath = project("bf-exec", _bf_manifest())
    path = brief_file(proj, "P1.1", "20260101T000000Z.executor.md")
    text = read(path) or ""
    task = _bf_manifest()["phases"][0]["tasks"][0]

    # The brief's sentence is read off what `case_binding_gaps` accepts: the
    # binding it asks for is shown to draw no gap, an entry left unbound is
    # shown to draw one, and only then is the brief asked to name that binding.
    none_task = _bf_manifest()
    none_task["phases"][0]["tasks"][0]["tests"]["add"] = []
    proj_n, mpath_n = project("bf-exec-none", none_task)
    def brief_streams(proj, mpath, node_id, role):
        """stdout and stderr kept APART - `drive-phase.py`'s
        `re.search(r"written: (.+)$", out.strip())` reads only the verb's
        stdout, so a regression here would feed it a byte count instead of a
        path and read as no brief at all."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = M.main([mpath, "brief", node_id, "--role", role,
                               "--project", proj])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    _bf_bare = [ln.strip() for ln in text.splitlines()
                if "file-return" in ln or "stamp-verification.py" in ln]
    # WHICH COMMAND "WHAT YOU RUN" PRINTS UNDER own-tests. `run-test-gate.py
    # --own` keeps only a TASK's own gate entries pointed at nothing but its
    # tests.add paths; with none it answers "nothing of its own to run" and
    # exits non-zero, so printing it there hands the executor a dead request.
    def run_section(brief_text):
        lines = brief_text.splitlines()
        if "## What you run" not in lines:
            return []
        start = lines.index("## What you run") + 1
        end = next((i for i in range(start, len(lines))
                    if lines[i].startswith("## ")), len(lines))
        return lines[start:end]

    def suite_lines(section):
        return [ln for ln in section if "python3 tests/test_refund.py" in ln]


    borrowed = _bf_manifest()
    del borrowed["phases"][0]["tasks"][0]["tests"]["gate"]
    borrowed["phases"][0]["testGate"] = ["python3 tests/test_refund.py"]
    projg, mpathg = project("bf-exec-phase-gate", borrowed)

    unnamed = _bf_manifest()
    unnamed["phases"][0]["tasks"][0]["tests"]["gate"] = ["test"]
    proju, mpathu = project("bf-exec-no-entry", unnamed)

    # ONE RULE, TWO CALLERS. The brief and `run-test-gate --own` both ask
    # `_manifest_phases.own_gate_entries`; the rule's own cases live in that
    # module's suite. What is pinned here is the delegation: the shared
    # function is swapped for one that answers the OPPOSITE of the truth on
    # each fixture, and both callers must follow it. A caller holding its own
    # copy of the rule keeps answering the truth and goes red.
    _follow = {}

    check("bf2 a first attempt's brief carries no retry section: %r"
          % (text[-200:],), "Retry" not in text)
    retry = _bf_manifest(attempts=2)
    retry["phases"][0]["tasks"][0]["testEvidence"] = {
        "runId": "run-red", "status": "failed", "at": "z"}
    proj2, mpath2 = project("bf-retry", retry)

    # ---- a retry names the red step and what it printed ---------------------
    smoke_cmd = "python3 smoke.py"
    smoke_line = "FAIL smoke_test: expected 3 got 4"
    row_result = {"status": "failed", "durationMs": 10, "failed": ["smoke"],
                  "ranTotal": 2, "coverageBasis": None, "treeBasis": "b",
                  "treeMutated": [], "overlap": None,
                  "steps": [{"name": "unit", "exit": 0},
                            {"name": "smoke", "command": smoke_cmd, "exit": 1,
                             "failing": [smoke_line]}]}
    proj3, mpath3 = project("bf-retry-row", retry)
    _evio.append_row(proj3, _evio.row_for(
        proj3, row_result, "task", {"taskId": "P1.1"},
        {"runId": "run-red", "ts": "2026-01-01T00:00:00Z", "attempt": 1,
         "via": "cli"}, published=[smoke_cmd]))

    # ---- the retry section quotes the operator's own `--reason` -------------
    # `drive-phase.py` notes the reason on the task, for the start the retry
    # began (`_filed_returns.RETRY_REASON_MARK`), so the brief reads it off the
    # plan rather than inventing a second place to carry it. A reason noted for
    # an earlier start is that start's, and is never quoted for this one.
    reasoned = json.loads(json.dumps(retry))
    task_r = reasoned["phases"][0]["tasks"][0]
    task_r["notes"] = list(task_r.get("notes") or []) + [
        {"at": "z", "text": _fr.mark_note_text(None,
            dict(task_r, startedAt="2025-12-31T00:00:00Z"),
            _fr.RETRY_REASON_MARK, "an earlier start's reason")},
        {"at": "z", "text": _fr.mark_note_text(None,
            task_r, _fr.RETRY_REASON_MARK,
            "flaky infra the first time; rerun as-is")}]
    projr, mpathr = project("bf-retry-reason", reasoned)

    # ---- the retry section names EVERY failing line a red sweep step -------
    # recorded, not just the ones a further, SECOND excerpt-cut would have
    # left inside its kept head/tail - `run-test-gate.py` already bounds a
    # step's `failing` to `MAX_FAILING` lines before it ever reaches the row,
    # so re-excerpting that bounded list drops names the row still carries.
    pad_before = ["FAIL  tests/test_pad%02d.py: exited 1 - a long "
                  "padding reason so the joined text crosses the excerpt's "
                  "own head and tail bound before the real target is reached"
                  % (i,) for i in range(1, 4)]
    target_line = "FAIL  tests/test__deps.py: exited 1 (rc16)"
    pad_after = ["FAIL  tests/test_pad%02d.py: exited 1 - more "
                 "trailing padding so the target sits well inside the middle "
                 "a single excerpt call would have elided, not its kept tail"
                 % (i,) for i in range(4, 8)]
    sweep_failing = pad_before + [target_line] + pad_after
    sweep_cmd = "python3 tools/sweep-selftests.py"
    sweep_row = {"status": "failed", "durationMs": 10, "failed": ["selftests"],
                 "ranTotal": 2, "coverageBasis": None, "treeBasis": "b",
                 "treeMutated": [], "overlap": None,
                 "steps": [{"name": "selftests", "command": sweep_cmd,
                            "exit": 1, "failing": sweep_failing}]}
    sweep_task = retry["phases"][0]["tasks"][0]
    sweep_task["testEvidence"] = {"runId": "run-sweep", "status": "failed",
                                  "at": "z"}
    projs, mpaths = project("bf-retry-sweep", retry)
    _evio.append_row(projs, _evio.row_for(
        projs, sweep_row, "task", {"taskId": "P1.1"},
        {"runId": "run-sweep", "ts": "2026-01-01T00:00:00Z", "attempt": 1,
         "via": "cli"}, published=[sweep_cmd]))

    # bf54 variant: more failing lines than the row's bound, over many files.
    # The row cuts `failing` to MAX_FAILING lines but keeps the file list, so
    # the files are read from `failingSuites`; the last files have no line.
    many = ["tests/test_many%02d.py" % (i,)
            for i in range(1, _evio.MAX_FAILING + 6)]
    many_failing = ["FAIL  %s: rc1 at a%d" % (p, i)
                    for i, p in enumerate(many)]
    many_row = {"status": "failed", "durationMs": 10, "failed": ["selftests"],
                "ranTotal": 2, "coverageBasis": None, "treeBasis": "b",
                "treeMutated": [], "overlap": None,
                "steps": [{"name": "selftests", "command": sweep_cmd,
                           "exit": 1, "failing": many_failing,
                           "failingSuites": many,
                           "failingSuitesBasis": "the sweep named them"}]}
    sweep_task["testEvidence"] = {"runId": "run-many", "status": "failed",
                                  "at": "z"}
    projm, mpathm = project("bf-retry-many", retry)
    _evio.append_row(projm, _evio.row_for(
        projm, many_row, "task", {"taskId": "P1.1"},
        {"runId": "run-many", "ts": "2026-01-01T00:00:00Z", "attempt": 1,
         "via": "cli"}, published=[sweep_cmd]))

    # A red sweep file that printed no case line: the row keeps an empty
    # `failing` beside the gate's sentence saying so, and no cut was taken.
    unread_basis = ("no failing case readable from step selftests: no runner "
                    "this gate reads wrote failure lines in its output")
    unread_row = {"status": "failed", "durationMs": 10, "failed": ["selftests"],
                  "ranTotal": 2, "coverageBasis": None, "treeBasis": "b",
                  "treeMutated": [], "overlap": None,
                  "steps": [{"name": "selftests", "command": sweep_cmd,
                             "exit": 1, "failing": [],
                             "failingBasis": unread_basis,
                             "failingSuites": ["tests/test_boot.py"],
                             "failingSuitesBasis": "the sweep named them"}]}
    sweep_task["testEvidence"] = {"runId": "run-unread", "status": "failed",
                                  "at": "z"}
    proju, mpathu = project("bf-retry-unread", retry)
    _evio.append_row(proju, _evio.row_for(
        proju, unread_row, "task", {"taskId": "P1.1"},
        {"runId": "run-unread", "ts": "2026-01-01T00:00:00Z", "attempt": 1,
         "via": "cli"}, published=[sweep_cmd]))

    # ---- the retry section reads the FILED return, not the task's own -----
    # fields - `task.outcome`/`task.redFirst` move only at `done`
    # (`audit-task.py`'s `close_task`), so a retried attempt that was never
    # closed leaves them exactly as an earlier attempt left them. The Retry
    # section must read what attempt N-1 actually FILED instead.
    retry_fresh = _bf_manifest(attempts=2)
    projf, mpathf = project("bf-retry-filed", retry_fresh)

    # ---- the reviewer's brief waits for the executor's filed return --------
    proj, mpath = project("bf-review", _bf_manifest())
    brief_file(proj, "P1.1", "20260101T000000Z.reviewer.md")
    code1, said1 = brief(proj, mpath, "P1.1", "reviewer")
    code2, _said2 = brief(proj, mpath, "P1.1", "reviewer")
    code3, said3 = brief(proj, mpath, "P1.1", "reviewer")

    # ---- the executor's return as the writer's claim record on the task ---
    # Each round's submit replaces the record, so the reviewer reads the round
    # the record holds; one of an EARLIER start is no return of this start's,
    # and a retry quotes it as what the attempt before left.
    claim_b = "claims:\n1 src/refund.py:1 splits the remainder, the fix round"
    record = {"start": _BF_START, "round": 2, "at": "2026-01-01T00:05:00Z",
              "scopeDigest": "sha256:" + "b" * 64,
              "scope": ["src/refund.py", "tests/test_refund.py"],
              "return": {"gates": {}, "claims": claim_b,
                         "outcome": {"technical": "the fix round split it",
                                     "descriptive": "d"},
                         "testsAdded": ["bf_case"], "stamp": "audit-stamp: v2 x",
                         "redFirst": {"status": "proved", "basis": "round two's red",
                                      "at": "z"}}}
    held = _bf_manifest()
    held["phases"][0]["tasks"][0]["writerClaim"] = record
    projr, mpathr = project("bf-review-record", held)
    coder, saidr = brief(projr, mpathr, "P1.1", "reviewer")
    earlier = _bf_manifest(attempts=2)
    earlier["phases"][0]["tasks"][0]["writerClaim"] = dict(
        record, start="2025-12-31T00:00:00Z")
    proje, mpathe = project("bf-review-record-earlier", earlier)
    codee, saide = brief(proje, mpathe, "P1.1", "reviewer")

    # ---- the phase reviewer's brief ----------------------------------------
    proj, mpath = project("bf-phase", _bf_signed_phase())
    code4, said4 = brief(proj, mpath, "P1", "phase")
    ptext = read(brief_file(proj, "P1", "phase.md")) or ""
    signed = _bf_signed_phase()["phases"][0]["tasks"]
    check("bf6 the phase reviewer's brief holds the saved request "
          "byte-identical and, for each of three tasks, its SHA, its files and "
          "every tests.gate entry byte-identical to the plan's, with its "
          "recorded run: %r" % ((code4, said4),),
          code4 == M.E_OK and _BF_REQUEST in ptext
          and all(t["commit"] in ptext and t["files"][0] in ptext
                  and t["testEvidence"]["runId"] in ptext
                  and all(g in ptext for g in t["tests"]["gate"])
                  for t in signed)
          and "where does a task choose something the request leaves open"
          in ptext.lower())
    check("bf7 a `key:project` gate entry the plan cannot resolve is printed "
          "with the entry kept and said to be unresolved, never dropped: %r"
          % ([ln for ln in ptext.splitlines() if "unit:api" in ln],),
          any("unit:api" in ln and "unresolved" in ln
              for ln in ptext.splitlines()))
    bare = _bf_signed_phase()
    del bare["phases"][0]["request"]
    proj2, mpath2 = project("bf-phase-bare", bare)
    brief(proj2, mpath2, "P1", "phase")
    ptext2 = read(brief_file(proj2, "P1", "phase.md")) or ""
    check("bf8 a phase with no saved request SAYS so rather than leaving the "
          "field empty: %r" % ([ln for ln in ptext2.splitlines()
                                if "request" in ln.lower()][:3],),
          "no request was saved" in ptext2.lower()
          and _BF_REQUEST not in ptext2)
    open_phase = _bf_signed_phase()
    open_phase["phases"][0]["tasks"][1].update(status="in_progress", commit=None)
    proj3, mpath3 = project("bf-phase-open", open_phase)
    code5, said5 = brief(proj3, mpath3, "P1", "phase")
    check("bf9 a phase brief over a task with no commit yet is refused and "
          "writes nothing - the binding would have no diff: %r"
          % ((code5, said5[:160]),),
          code5 == refused and "P1.2" in said5
          and not os.path.exists(brief_file(proj3, "P1", "phase.md")))

    # ---- the phase brief under `review.perTask` ------------------------------
    choices = _bf_signed_phase()
    choices["phases"][0]["openChoices"] = ["round half-even or half-up",
                                           "  refund shipping too?"]
    proj4, mpath4 = project("bf-phase-choices", choices)
    brief(proj4, mpath4, "P1", "phase")
    ptext4 = read(brief_file(proj4, "P1", "phase.md")) or ""
    none_left = _bf_signed_phase()
    none_left["phases"][0]["openChoices"] = []
    proj5, mpath5 = project("bf-phase-nochoices", none_left)
    brief(proj5, mpath5, "P1", "phase")
    ptext5 = read(brief_file(proj5, "P1", "phase.md")) or ""
    check("bf12 the phase brief prints each of `phase.openChoices` verbatim "
          "beside the request, says an empty list is the planner's answer that "
          "none was left, and says an absent one was never asked: %r"
          % ([ln for ln in ptext4.splitlines() if "refund" in ln.lower()][:4],),
          "- round half-even or half-up" in ptext4
          and "-   refund shipping too?" in ptext4
          and "left no choice open" in ptext5
          and "phase.openChoices is absent" in ptext)

    keyed = _bf_signed_phase()
    keyed["phases"][0]["tasks"][2]["reviewPerTask"] = "always"
    proj6, mpath6 = project("bf-phase-owed", keyed)
    for argv in (["init", "-q"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"], ["add", "-A"],
                 ["commit", "-qm", "fixture"]):
        subprocess.run(["git", "-C", proj6] + argv, capture_output=True,
                       timeout=60)
    head = subprocess.run(["git", "-C", proj6, "rev-parse", "HEAD"],
                          capture_output=True, timeout=60).stdout.decode().strip()
    answered = os.path.join(proj6, "docs", "audit", "evidence", "returns", "P1",
                            "%s.reviewer.json" % ("d" * 40,))
    os.makedirs(os.path.dirname(answered))
    with open(answered, "w", encoding="utf-8") as fh:
        json.dump({"findings": [], "intent": {"answer": "matches"},
                   "verdict": "clean",
                   "tasks": [{"id": "P1.2", "commit": "b" * 40,
                              "answer": "matches"}]}, fh)
    code7, said7 = brief(proj6, mpath6, "P1", "phase")
    ptext6 = read(brief_file(proj6, "P1", "phase.md")) or ""
    owed = [ln for ln in ptext6.splitlines() if ln.startswith("owed:")]
    # The questions are read off the brief itself - the lines after "Ask of
    # each:" up to the next section - and compared as a list with the
    # constant, so one dropped, reworded or reordered turns this red - two
    # substrings could not say which of the three questions was missing.
    after6 = ptext6.split("Ask of each:\n", 1)[1:]
    asked6 = (after6[0].split("\n## ", 1)[0].split("\n")[:len(M.PER_TASK_QUESTIONS)]
              if after6 else [])
    check("bf13 under the shipped `review.perTask: phase` the phase brief names "
          "the head it was computed at, lists exactly the tasks owed their "
          "three answers - not the one a filed return already answers at its "
          "commit, not the one whose key reads `always` - asks the three "
          "questions, and names the filing command keyed on that head: %r"
          % ((code7, owed, head, asked6),),
          code7 == M.E_OK and len(head) == 40 and ("head: %s" % (head,)) in ptext6
          and owed == ["owed: P1.1"]
          and "submit P1 --role reviewer" in ptext6
          and "--head %s" % (head,) in ptext6 and "file-return" not in ptext6
          and asked6 == list(M.PER_TASK_QUESTIONS)
          and "recorded by returns/P1/" in ptext6)
    shape6 = list(getattr(M, "TEST_SHAPE_LINES", None) or ())
    ask6 = getattr(M, "TEST_SHAPE_ASK", "no TEST_SHAPE_ASK")
    plines6 = ptext6.split("\n")
    # The questions the phase brief does ask are read off the same text, so a
    # brief that rendered nothing cannot pass for one carrying no shape line.
    check("bf13s the phase sign-off brief under `review.perTask: phase` asks "
          "PER_TASK_QUESTIONS and carries no test-shape question or line: "
          "asked=%r shape=%r ask=%r"
          % (asked6, _shape_counts(plines6, shape6), plines6.count(ask6)),
          len(shape6) >= 3 and asked6 == list(M.PER_TASK_QUESTIONS)
          and _shape_counts(plines6, shape6) == [0] * len(shape6)
          and ask6 not in ptext6)

    unowed = _bf_signed_phase()
    for task in unowed["phases"][0]["tasks"]:
        task["reviewPerTask"] = "always"
    proj7, mpath7 = project("bf-phase-unowed", unowed)
    for argv in (["init", "-q"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"], ["add", "-A"],
                 ["commit", "-qm", "fixture"]):
        subprocess.run(["git", "-C", proj7] + argv, capture_output=True,
                       timeout=60)
    head7 = subprocess.run(["git", "-C", proj7, "rev-parse", "HEAD"],
                           capture_output=True, timeout=60).stdout.decode().strip()
    code8, _said8 = brief(proj7, mpath7, "P1", "phase")
    ptext7 = read(brief_file(proj7, "P1", "phase.md")) or ""
    check("bf20 a phase brief owing no task its answers still names the filing "
          "command keyed on its head, with an empty `tasks` list - the step "
          "driver reads the review from the filed return, never from a final "
          "message: %r" % ([ln for ln in ptext7.splitlines()
                            if "submit" in ln or "tasks" in ln][:4],),
          code8 == M.E_OK and len(head7) == 40
          and "submit P1 --role reviewer" in ptext7
          and "--head %s" % (head7,) in ptext7
          and "`\"tasks\": []`" in ptext7
          and not [ln for ln in ptext7.splitlines() if ln.startswith("owed:")])

    ro_man = _bf_manifest()
    ro_man["meta"]["buildCommands"]["claimsMatchCode"] = (
        "review-only: sign-off reviewer refuses diff prose")
    ro_proj, ro_mpath = project("bf-review-only", ro_man)
    brief(ro_proj, ro_mpath, "P1.1", "reviewer")

    # WHERE THE RETURN GOES. The reviewer has no Write tool and the plan gate
    # refuses an executor's write outside its task files, so a brief saying
    # "write it to a file" with no location costs a refused guess per agent.
    # The return travels on the submit's stdin as a quoted heredoc instead:
    # nothing is written, and a quoted delimiter keeps `$` and backticks in the
    # JSON as typed. Its closing line must start the line, or the shell never
    # ends the heredoc - which an indented code block would do to it.
    def heredoc_shape(text):
        lines = text.splitlines()
        opens = [i for i, ln in enumerate(lines)
                 if ln.rstrip().endswith("<<'AUDIT_RETURN'")]
        closes = [i for i, ln in enumerate(lines) if ln == "AUDIT_RETURN"]
        return {"opens": len(opens), "closes": len(closes),
                "ordered": bool(opens and closes and closes[0] > opens[0]),
                "submitOpens": bool(opens and "submit" in lines[opens[0]]),
                "toAFile": "to a file" in text or "return file" in text}


    # THE LAST THING READ IS THE COMMAND TO RUN. A reviewer that reached the
    # end of its brief on a sentence printed its return as a final message,
    # which files nothing; so every brief ends on its submit block - the last
    # non-blank line closes the fence that opened on the submit - and says,
    # before that block, that a printed return files nothing.
    def ending(text):
        lines = [ln for ln in text.splitlines() if ln.strip()]
        fences = [i for i, ln in enumerate(lines) if ln.startswith("```")]
        last_open = fences[-2] if len(fences) >= 2 else None
        return {"endsOnFence": bool(lines) and lines[-1] == "```",
                "fenceIsSubmit": last_open is not None and any(
                    "drive-phase.py\" submit" in ln
                    for ln in lines[last_open:len(lines) - 1]),
                "printedFilesNothing": text.count(warning) if warning else 0}
    warning = getattr(M, "PRINTED_FILES_NOTHING", None)

    # A GREEN RUN THAT DID NOT MEASURE THE WORK. The gate exits 0 and still
    # prints NO OVERLAP or TREE CHANGED; the row keeps what those banners rest
    # on (`observations.coverage` empty, `observations.treeMutated` non-empty),
    # and the phase reviewer reads the task's recorded run from this brief.
    projb, mpathb = project("bf-phase-banner", _bf_signed_phase())
    ledger = os.path.join(projb, "docs", "audit", "evidence",
                          "2026-10.fixture.jsonl")
    os.makedirs(os.path.dirname(ledger), exist_ok=True)

    def _row(run_id, subject, coverage, mutated):
        return json.dumps({"v": 1, "runId": run_id, "ts": "2026-10-01T00:00:00Z",
                           "scope": "task", "taskId": subject, "status": "passed",
                           "failed": [], "steps": [],
                           "observations": {"ranTotal": 3, "coverage": coverage,
                                            "treeMutated": mutated}})
    with open(ledger, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join([_row("run-1", "P1.1", [], []),
                            _row("run-2", "P1.2", ["src/m2.py"],
                                 ["src/elsewhere.py"]),
                            _row("run-3", "P1.3", ["src/m3.py"], [])]) + "\n")
    brief(projb, mpathb, "P1", "phase")
    btext = read(brief_file(projb, "P1", "phase.md")) or ""
    runs = dict((ln.split("runId ", 1)[1].split(",", 1)[0], ln)
                for ln in btext.splitlines()
                if ln.startswith("recorded run: runId "))
    check("bf22 a task whose recorded run printed NO OVERLAP or TREE CHANGED "
          "carries that banner beside the run in the phase brief, so the "
          "reviewer sees the gate did not measure the work - and a run that "
          "named the task's own file with the tree untouched carries neither "
          "(the over-fire twin): %r" % (runs,),
          "NO OVERLAP" in runs.get("run-1", "")
          and "TREE CHANGED" not in runs.get("run-1", "")
          and "TREE CHANGED" in runs.get("run-2", "")
          and "src/elsewhere.py" in runs.get("run-2", "")
          and "NO OVERLAP" not in runs.get("run-2", "")
          and runs.get("run-3", "") != ""
          and "NO OVERLAP" not in runs["run-3"]
          and "TREE CHANGED" not in runs["run-3"])
    no_row = [ln for ln in ptext.splitlines()
              if ln.startswith("recorded run: runId ")]
    check("bf23 a recorded run whose ledger row is not there says so - whether "
          "the gate printed a banner is then unknown, never read as none: %r"
          % (no_row,),
          no_row != [] and all("not found" in ln for ln in no_row))

    # ---- what the phase brief computes for the reviewer -----------------------
    def git(repo, *argv):
        return subprocess.run(["git", "-C", repo, "-c", "user.email=t@t",
                               "-c", "user.name=t", "-c", "commit.gpgsign=false"]
                              + list(argv), capture_output=True, timeout=60)

    def put(repo, rel, text):
        path = os.path.join(repo, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)

    grown = _bf_signed_phase()
    projg, mpathg = project("bf-phase-existing", grown)
    git(projg, "init", "-q")
    put(projg, "tests/test_old.py", "def test_old():\n    assert True\n")
    put(projg, "tests/test_untouched.py", "def test_same():\n    assert True\n")
    put(projg, "src/m1.py", "x = 1\n")
    git(projg, "add", "-A")
    git(projg, "commit", "-qm", "base")
    base = git(projg, "rev-parse", "HEAD").stdout.decode().strip()
    put(projg, "tests/test_old.py", "def test_appended():\n    assert True\n")
    put(projg, "tests/test_new.py", "def test_new():\n    assert True\n")
    put(projg, "src/m1.py", "y = 2\n")
    grown["phases"][0]["baseRef"] = base
    with open(mpathg, "w", encoding="utf-8") as fh:
        json.dump(grown, fh)
    git(projg, "add", "-A")
    git(projg, "commit", "-qm", "the phase")
    brief(projg, mpathg, "P1", "phase")
    gtext = read(brief_file(projg, "P1", "phase.md")) or ""
    section = gtext.split("## Existing test files the phase modifies", 1)
    listed = ([ln for ln in section[1].split("\n## ", 1)[0].splitlines()
               if ln.startswith("- ")] if len(section) == 2 else None)
    nobase = _bf_signed_phase()
    projn, mpathn = project("bf-phase-nobase", nobase)
    brief(projn, mpathn, "P1", "phase")
    ntext = read(brief_file(projn, "P1", "phase.md")) or ""
    check("bf24 the phase brief lists the existing test file the phase appended "
          "a test to - and not the test file it added, the one it left alone "
          "or the source file it changed - and a phase with no baseRef says "
          "the list cannot be computed rather than listing none: %r"
          % ((base, listed, [ln for ln in ntext.splitlines()
                             if "baseRef" in ln]),),
          len(base) == 40 and listed == ["- tests/test_old.py"]
          and "## Existing test files the phase modifies" in ntext
          and "phase.baseRef is absent" in ntext)

    mixed = _bf_signed_phase()
    mixed["phases"][0]["tasks"][0]["tests"]["gate"] = ["test"]
    mixed["phases"][0]["tasks"][2]["tests"]["gate"] = [
        "python3 tests/test_m3.py"]
    projm, mpathm = project("bf-phase-mech", mixed)
    git(projm, "init", "-q")
    git(projm, "add", "-A")
    git(projm, "commit", "-qm", "fixture")
    sv = _loader.load_script("stamp-verification.py",
                             modname="stamp_verification_for_bf")
    helper = sv.red_verdict(
        {"cmd": ["python3", "tests/t1.py"], "code": 1, "text": "Error\n",
         "problem": None, "second": None, "head": None, "fix": None},
        {"root": None, "implementation": [], "tests": ["tests/t1.py"],
         "cases": [], "symbols": [], "dropped": [], "new": [],
         "head_files": None, "head_defs": None, "head_modules": None,
         "path": None})[2]
    helper = dict(helper, source="red-first-helper")   # as `submit` marks it
    brief(projm, mpathm, "P1", "phase")
    mtext = read(brief_file(projm, "P1", "phase.md")) or ""

    def answer_lines(tid):
        part = mtext.split("\n## %s " % (tid,), 1)
        body = part[1].split("\n## ", 1)[0] if len(part) == 2 else ""
        return [ln for ln in body.splitlines()
                if ln.startswith(("red-first:", "inherited tests:"))]
    lines_m = dict((tid, answer_lines(tid)) for tid in ("P1.1", "P1.2", "P1.3"))

    def says(tid, prefix, word):
        return any(ln.startswith(prefix) and word in ln for ln in lines_m[tid])

    # ---- the phase brief's per-task diffs, computed once rather than left
    # for the reviewer to re-derive --------------------------------------------
    def task_diff_block(text, tid):
        """The fenced diff body of task `tid`'s own section in a phase brief,
        or None when that section carries no fenced diff."""
        part = text.split("\n## %s " % (tid,), 1)
        if len(part) != 2:
            return None
        body = part[1].split("\n## ", 1)[0]
        if "```diff\n" not in body:
            return None
        return body.split("```diff\n", 1)[1].split("\n```", 1)[0]

    proj8, mpath8 = project("bf-diff-concat", _bf_manifest())
    git(proj8, "init", "-q")
    put(proj8, "src/a.py", "x = 1\n")
    put(proj8, "src/b.py", "y = 1\n")
    git(proj8, "add", "-A")
    git(proj8, "commit", "-qm", "base")
    base8 = git(proj8, "rev-parse", "HEAD").stdout.decode().strip()
    put(proj8, "src/a.py", "x = 2\n")
    git(proj8, "add", "-A")
    git(proj8, "commit", "-qm", "task1")
    sha_t1 = git(proj8, "rev-parse", "HEAD").stdout.decode().strip()
    # A second task's commit also touches a file no task declares - the scope
    # the next check names, which a per-task diff (bound to that task's own
    # `files`) never shows.
    put(proj8, "src/b.py", "y = 2\n")
    put(proj8, "src/extra.py", "z = 1\n")
    git(proj8, "add", "-A")
    git(proj8, "commit", "-qm", "task2")
    sha_t2 = git(proj8, "rev-parse", "HEAD").stdout.decode().strip()
    man8 = _bf_manifest()
    man8["phases"][0]["baseRef"] = base8
    man8["phases"][0]["tasks"] = [
        {"id": "P1.1", "title": "t1", "status": "done", "description": "d1",
         "files": ["src/a.py"],
         "tests": {"mode": "gate-only", "add": [], "expectRedFirst": False,
                   "gate": ["python3 tests/t1.py"]},
         "commit": sha_t1, "startedAt": _BF_START, "attempts": 1,
         "maxAttempts": 3},
        {"id": "P1.2", "title": "t2", "status": "done", "description": "d2",
         "files": ["src/b.py"],
         "tests": {"mode": "gate-only", "add": [], "expectRedFirst": False,
                   "gate": ["python3 tests/t2.py"]},
         "commit": sha_t2, "startedAt": _BF_START, "attempts": 1,
         "maxAttempts": 3}]
    with open(mpath8, "w", encoding="utf-8") as fh:
        json.dump(man8, fh)
    brief(proj8, mpath8, "P1", "phase")
    text8 = read(brief_file(proj8, "P1", "phase.md")) or ""
    d1 = task_diff_block(text8, "P1.1")
    d2 = task_diff_block(text8, "P1.2")
    concatenated = "\n".join(p for p in (d1, d2) if p)
    expect = subprocess.run(
        ["git", "-C", proj8, "diff", base8, sha_t2, "--", "src/a.py",
         "src/b.py", ":(exclude)docs/audit"],
        capture_output=True, timeout=60
    ).stdout.decode("utf-8", "replace").rstrip("\n")
    check("bf50 the brief's per-task diffs - each `commit`'s own content "
          "restricted to that task's files, docs/audit excluded - "
          "concatenate to exactly `git diff <base> <head> -- "
          "':(exclude)docs/audit'` over the tasks' own files: %r"
          % ((d1, d2, expect),),
          d1 is not None and d2 is not None and expect != ""
          and concatenated == expect)
    outside_section = (text8.split("## Phase diff scope", 1)[1]
                       .split("\n## ", 1)[0] if
                       "## Phase diff scope" in text8 else "")
    check("bf51 a phase that changed a file no task declares (task2's commit "
          "also touched src/extra.py) names it, under the phase's whole diff "
          "path list, as outside every task's scope - and not src/a.py or "
          "src/b.py, which a task does declare: %r" % (outside_section,),
          "src/extra.py" in outside_section
          and "Paths outside every task's declared files:" in outside_section
          and outside_section.split("Paths outside every task's declared "
                                    "files:", 1)[1].count("src/a.py") == 0
          and outside_section.split("Paths outside every task's declared "
                                    "files:", 1)[1].count("src/b.py") == 0)

    # ---- what the phase reviewer is handed to judge from: the diff, each
    # task's gate results step by step, and the instruction to open the code --
    ledger8 = os.path.join(proj8, "docs", "audit", "evidence",
                           "2026-10.fixture.jsonl")
    os.makedirs(os.path.dirname(ledger8), exist_ok=True)
    gated = {"P1.1": ("run-8a", "passed", [{"name": "selftests", "exit": 0}]),
             "P1.2": ("run-8b", "failed", [
                 {"name": "selftests", "exit": 0},
                 {"name": "lint", "exit": 3, "outcome": "failed"}])}
    with open(ledger8, "w", encoding="utf-8", newline="") as fh:
        fh.write("\n".join(json.dumps({
            "v": 1, "runId": run_id, "ts": "2026-10-01T00:00:00Z",
            "scope": "task", "taskId": tid, "status": status, "failed": [],
            "steps": steps, "observations": {"ranTotal": len(steps)}})
            for tid, (run_id, status, steps) in sorted(gated.items())) + "\n")
    for task in man8["phases"][0]["tasks"]:
        run_id, status, _steps = gated[task["id"]]
        task["testEvidence"] = {"runId": run_id, "status": status, "at": "z"}
    with open(mpath8, "w", encoding="utf-8") as fh:
        json.dump(man8, fh)
    brief(proj8, mpath8, "P1", "phase")
    text8g = read(brief_file(proj8, "P1", "phase.md")) or ""

    def task_section(text, tid):
        part = text.split("\n## %s " % (tid,), 1)
        return part[1].split("\n## ", 1)[0] if len(part) == 2 else ""
    steps8 = dict((tid, [ln for ln in task_section(text8g, tid).splitlines()
                         if ln.startswith("gate results")])
                  for tid in ("P1.1", "P1.2"))
    opening = [ln for ln in text8g.splitlines()
               if "open each changed function" in ln.lower()]
    first_task = text8g.find("\n## P1.1 ")
    check("bf60 the phase-review brief carries the phase diff, each task's gate "
          "results and the instruction to open each changed function: every "
          "task's section holds its own diff and one line of its recorded run's "
          "steps, each with its exit - the red step on the task that ran it and "
          "on no other - and the instruction is said once, before the first "
          "task's section: %r" % ((steps8, opening),),
          task_diff_block(text8g, "P1.1") not in (None, "", "(empty)")
          and task_diff_block(text8g, "P1.2") not in (None, "", "(empty)")
          and len(steps8["P1.1"]) == 1 and len(steps8["P1.2"]) == 1
          and "selftests exit 0" in steps8["P1.1"][0]
          and "lint" not in steps8["P1.1"][0]
          and "selftests exit 0" in steps8["P1.2"][0]
          and "lint exit 3" in steps8["P1.2"][0]
          and len(opening) == 1 and first_task > 0
          and text8g.find(opening[0]) < first_task)

    # ---- a re-review brief carries only the fix tasks' diffs -----------------
    rereview = _bf_signed_phase()
    rereview["phases"][0]["review"] = {"findings": [
        {"id": "P1-R1", "severity": "med", "file": "src/m1.py:1",
         "issue": "x", "resolution": "y", "fixTask": "P1.4"}]}
    rereview["phases"][0]["tasks"].append({
        "id": "P1.4", "title": "fix1", "status": "done",
        "description": "fix the finding", "files": ["src/m1.py"],
        "fixes": ["P1-R1"],
        "tests": {"mode": "regression", "add": [], "expectRedFirst": False,
                  "gate": ["python3 tests/t1.py"]},
        "commit": "e" * 40, "startedAt": _BF_START, "attempts": 1,
        "maxAttempts": 3,
        "testEvidence": {"runId": "run-4", "status": "passed", "at": "z"}})
    proj9, mpath9 = project("bf-phase-rereview", rereview)
    # The earlier round is on the record the way a real one is: its filed
    # return answers the three tasks at their commits.
    round9 = os.path.join(proj9, "docs", "audit", "evidence", "returns", "P1",
                          "%s.reviewer.json" % ("9" * 40,))
    os.makedirs(os.path.dirname(round9))
    with open(round9, "w", encoding="utf-8") as fh:
        json.dump({"findings": [], "intent": {"answer": "matches"},
                   "verdict": "findings",
                   "tasks": [{"id": "P1.%d" % n, "commit": c * 40,
                              "answer": "matches"}
                             for n, c in ((1, "a"), (2, "b"), (3, "c"))]}, fh)
    brief(proj9, mpath9, "P1", "phase")
    text9 = read(brief_file(proj9, "P1", "phase.md")) or ""
    check("bf52 a re-review brief - this phase already carries a finding whose "
          "fix task is P1.4 - lists only that fix task's section, not the "
          "three tasks an earlier round already reviewed, and says so: %r"
          % ([ln for ln in text9.splitlines() if ln.startswith("## P1.")],),
          "## P1.4 fix1" in text9
          and "## P1.1 t1" not in text9
          and "## P1.2 t2" not in text9
          and "## P1.3 t3" not in text9
          and "## Re-review scope" in text9
          and "P1.4" in text9.split("## Re-review scope", 1)[1]
                            .split("\n## ", 1)[0])
    # The re-review brief also says what a NEW low found in a fix becomes: it
    # is carried, not looped into another fix and another round - read within
    # the section, so the same words elsewhere in the brief cannot satisfy it.
    _scope9 = (text9.split("## Re-review scope", 1)[1].split("\n## ", 1)[0]
               if "## Re-review scope" in text9 else "")
    check("bf52b the re-review scope says a new low in a fix is carried, not "
          "looped, names the carry answer, and that only a med or high one "
          "owes a fix: %r" % (_scope9,),
          "new `low`" in _scope9 and "carried" in _scope9
          and "not looped" in _scope9
          and "--answer carry --to" in _scope9
          and "`med` or `high`" in _scope9)

    # ---- a re-review shows what the earlier round did not review -------------
    # The earlier round is the filed phase return: it answers P1.1 at its
    # commit. P1.4 fixes that round's finding; P1.5 is an ordinary task closed
    # after it. A brief that shows only fix tasks owes P1.5 an answer while
    # giving it no section, so the sections and the owed list are both read.
    later = _bf_signed_phase()
    later_phase = later["phases"][0]
    later_phase["tasks"] = [later_phase["tasks"][0]]
    later_phase["review"] = {"findings": [
        {"id": "P1-R1", "severity": "med", "file": "src/m1.py:1",
         "issue": "x", "resolution": "y", "fixTask": "P1.4"}]}
    later_phase["tasks"] += [
        {"id": "P1.4", "title": "fix1", "status": "done",
         "description": "fix the finding", "files": ["src/m1.py"],
         "fixes": ["P1-R1"],
         "tests": {"mode": "regression", "add": [], "expectRedFirst": False,
                   "gate": ["python3 tests/t1.py"]},
         "commit": "e" * 40, "startedAt": _BF_START, "attempts": 1,
         "maxAttempts": 3},
        {"id": "P1.5", "title": "later1", "status": "done",
         "description": "a task added after the review", "files": ["src/m5.py"],
         "tests": {"mode": "gate-only", "add": [], "expectRedFirst": False,
                   "gate": ["python3 tests/t5.py"]},
         "commit": "f" * 40, "startedAt": _BF_START, "attempts": 1,
         "maxAttempts": 3}]
    proj10, mpath10 = project("bf-phase-rereview-later", later)
    first_round = os.path.join(proj10, "docs", "audit", "evidence", "returns",
                               "P1", "%s.reviewer.json" % ("9" * 40,))
    os.makedirs(os.path.dirname(first_round))
    with open(first_round, "w", encoding="utf-8") as fh:
        json.dump({"findings": [], "intent": {"answer": "matches"},
                   "verdict": "findings",
                   "tasks": [{"id": "P1.1", "commit": "a" * 40,
                              "answer": "matches"}]}, fh)
    brief(proj10, mpath10, "P1", "phase")
    text10 = read(brief_file(proj10, "P1", "phase.md")) or ""
    shown10 = [ln.split()[1] for ln in text10.splitlines()
               if ln.startswith("## P1.")]
    owed10 = [ln.split(": ", 1)[1] for ln in text10.splitlines()
              if ln.startswith("owed: ")]
    check("a re-review brief shows the fix tasks and every task closed after "
          "the earlier review, repeats none that round reviewed, and gives "
          "every owed task a section (P1.1 answered by the filed return, P1.4 "
          "its fix, P1.5 closed after it: sections, owed): %r"
          % ((shown10, owed10),),
          shown10 == ["P1.4", "P1.5"] and owed10 == ["P1.5"]
          and all(t in shown10 for t in owed10))

    # ---- a round's reviewed set is what its brief showed, not what it owed ---
    # A fix task is owed no answer, so no `tasks` entry can mark it reviewed;
    # the filed return's `shown` list does. Round one answered P1.1; round two
    # showed the fix tasks P1.4 and P1.6, owing neither. Since then P1.5 closed
    # and P1.6 was redone at a new commit, so round three shows those two and
    # repeats neither P1.1 nor P1.4. A reading keyed on the id alone would
    # drop P1.6 too, which is the other way to get this wrong.
    third = _bf_signed_phase()
    third_phase = third["phases"][0]
    third_phase["tasks"] = [third_phase["tasks"][0]]
    third_phase["review"] = {"findings": [
        {"id": "P1-R%d" % n, "severity": "med", "file": "src/m1.py:1",
         "issue": "x", "resolution": "y", "fixTask": "P1.%d" % n}
        for n in (4, 6)]}

    def closed(tid, commit, fixes=None):
        task = {"id": tid, "title": "t" + tid, "status": "done",
                "description": "closed " + tid, "files": ["src/%s.py" % (tid,)],
                "tests": {"mode": "gate-only", "add": [], "expectRedFirst": False,
                          "gate": ["python3 tests/t.py"]},
                "commit": commit, "startedAt": _BF_START, "attempts": 1,
                "maxAttempts": 3}
        if fixes:
            task["fixes"] = fixes
        return task
    third_phase["tasks"] += [closed("P1.4", "e" * 40, ["P1-R4"]),
                             closed("P1.5", "f" * 40),
                             closed("P1.6", "d" * 40, ["P1-R6"])]
    proj11, mpath11 = project("bf-phase-round-three", third)
    rounds11 = os.path.join(proj11, "docs", "audit", "evidence", "returns", "P1")
    os.makedirs(rounds11)
    for name, body in (
            ("9" * 40, {"tasks": [{"id": "P1.1", "commit": "a" * 40,
                                   "answer": "matches"}]}),
            ("8" * 40, {"tasks": [],
                        "shown": [{"id": "P1.4", "commit": "e" * 40},
                                  {"id": "P1.6", "commit": "c" * 40}]})):
        with open(os.path.join(rounds11, "%s.reviewer.json" % (name,)), "w",
                  encoding="utf-8") as fh:
            json.dump(dict(body, findings=[], verdict="findings",
                           intent={"answer": "matches"}), fh)
    git(proj11, "init", "-q")
    git(proj11, "add", "-A")
    git(proj11, "commit", "-qm", "round three")
    brief(proj11, mpath11, "P1", "phase")
    text11 = read(brief_file(proj11, "P1", "phase.md")) or ""
    shown11 = [ln.split()[1] for ln in text11.splitlines()
               if ln.startswith("## P1.")]
    owed11 = [ln.split(": ", 1)[1] for ln in text11.splitlines()
              if ln.startswith("owed: ")]
    check("Record what a round reviewed, not only what it owed (round three: "
          "the fix task P1.4 round two showed is not shown again, P1.5 closed "
          "since is, and so is P1.6, redone at a commit round two never "
          "showed; sections, owed): %r" % ((shown11, owed11),),
          shown11 == ["P1.5", "P1.6"] and owed11 == ["P1.5"])
    submit11 = [ln for ln in text11.splitlines() if " submit P1 " in ln]
    want11 = "--shown P1.5@%s,P1.6@%s" % ("f" * 40, "d" * 40)
    check("the phase brief's filing command carries the set it shows, each "
          "task at the commit its section names, so the filing verb records "
          "what this round reviewed: %r" % (submit11,),
          len(submit11) == 1 and submit11[0].count("--shown ") == 1
          and want11 in submit11[0])
    # The same set is recorded beside the brief, keyed by its head, in the
    # shape the filing verb reads (`test_audit_task.py` files against a record
    # hand-written in this shape). Every record in the folder is listed, so a
    # writer keying it on anything else, or writing two, reads as a failure.
    head11 = git(proj11, "rev-parse", "HEAD").stdout.decode().strip()
    folder11 = os.path.dirname(brief_file(proj11, "P1", "phase.md"))
    records11 = sorted(n for n in os.listdir(folder11)
                       if n.startswith("phase.shown."))
    body11 = read(os.path.join(folder11, records11[0])) if records11 else None
    check("the phase brief records the set it showed beside itself, keyed by "
          "the head it was computed at, each task at the commit its section "
          "names: %r" % ((head11, records11, body11),),
          records11 == ["phase.shown.%s.json" % (head11,)]
          and json.loads(body11 or "null") == {
              "head": head11,
              "shown": [{"id": "P1.5", "commit": "f" * 40},
                        {"id": "P1.6", "commit": "d" * 40}]})

    # ---- a wave task's brief says which tree it works in --------------------
    # The tree is the one git lists whose marker names the task in this phase,
    # where the drive reads it too, and the base is that marker's; a task with
    # no such tree (width 1) gets none of the lines. No drive state is read, so
    # a drive that lost its own still briefs the member into its tree.
    proj_w, mpath_w = project("bf-wave", _bf_manifest())
    for argv in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "base")):
        git(proj_w, *argv)
    import _worktrees
    trees_w = {}
    for key, phase_w in (("P1.1", "P1"), ("P1.9", "P1"), ("P1.1", "P9")):
        where = os.path.realpath(os.path.join(root, "bf-tree-%s-%s" % (phase_w, key)))
        git(proj_w, "worktree", "add", "-q", "--detach", where)
        _worktrees.write_record(where, {
            "createdBy": _worktrees.PROVENANCE_MARK, "taskId": key,
            "phaseId": phase_w, "base": ("b" if phase_w == "P1" else "c") * 40})
        trees_w[(key, phase_w)] = where

    import ntpath
    import posixpath
    win_abs = M.absolute_manifest("C:\\work\\proj", "docs/audit/audit-plan.json", ntpath)
    check("bf44 on the Windows shape the absolute manifest is one separator "
          "style, not the project's backslashes joined to the plan's slashes, "
          "and the POSIX shape is unchanged: %r" % (win_abs,),
          win_abs == "C:\\work\\proj\\docs\\audit\\audit-plan.json"
          and M.absolute_manifest("/w/p", "docs/audit/audit-plan.json", posixpath)
          == "/w/p/docs/audit/audit-plan.json")

    # ---- the order: the stable part first, the task's own part last -------
    # The headings that belong to one task. A brief must carry several of
    # them, or an order check over it would be read over nothing.
    task_heads = ("## Tree", "## Skills", "## Description (verbatim)",
                  "## Phase desired outcome", "## Files", "## Docs", "## Tests",
                  "## What you run", "## Retry")
    rules_line = "The rules and the return shape are agents/audit-executor.md's."

    def order(body):
        lines = body.splitlines()
        heads = [i for i, ln in enumerate(lines) if ln.startswith(task_heads)]
        rules = lines.index(rules_line) if rules_line in lines else None
        ret = lines.index("## Your return") if "## Your return" in lines else None
        return {"rules": rules, "return": ret, "firstTask": min(heads or [None]),
                "taskHeads": len(heads)}

    # The prefix a prompt cache reuses: two executor briefs for DIFFERENT
    # tasks must agree byte for byte up to the first task-specific heading.
    # The floor is the rules line plus the whole return contract, measured
    # from the text itself rather than written as a number: a brief that put
    # the id or the task's command back into that block shortens the shared
    # prefix to the rules line alone, which is below it.
    two_manifest = _bf_manifest()
    two_phase = two_manifest["phases"][0]
    second = json.loads(json.dumps(two_phase["tasks"][0]))
    second["id"] = "P1.2"
    second["title"] = "a second, differently named task"
    two_phase["tasks"].append(second)
    proj_two, mpath_two = project("bf-two", two_manifest)

    # ---- the reviewer and phase briefs carry the clause rule and tests.add --
    def heads(body):
        return [ln for ln in body.splitlines() if ln.startswith("## ")]

    clause_marker = M.CLAUSE_QUOTING_LINES[0]
    phase_heads = heads(ptext)
    task_at = [i for i, h in enumerate(phase_heads) if h == "## Task"]
    check("bo5 phase brief clause rule and order (the phase brief quotes the clause rule once and, for each of its "
          "listed tasks, carries a tests.add line and a '## Task' heading "
          "followed at once by '## Claim under review'): %r" % (phase_heads,),
          ptext.count(clause_marker) == 1 and ptext.count("\ntests.add:") == len(signed)
          and len(task_at) == len(signed)
          and all(phase_heads[i + 1].startswith("## Claim under review")
                  for i in task_at))
    proj_n, mpath_n = project("bf-unread", _bf_manifest())

    # A return filed on Windows carries CRLF, and a reviewer brief embeds it as
    # filed; the arrow is a character cp1252 cannot spell. The stand-in stdout
    # is what a Windows console pipe is: cp1252, strict, and every "\n"
    # written through it leaving as "\r\n".
    proj_w, mpath_w = project("bf-crlf", _bf_manifest())
    filed_w = _BF_EXEC.replace('"descriptive": "d"',
                               '"descriptive": "d \u2190 e"').replace("\n", "\r\n")
    rpath_w = os.path.join(proj_w, "docs", "audit", "evidence", "returns",
                           "P1.1", "20260101T000000Z.executor.json")
    os.makedirs(os.path.dirname(rpath_w))
    with open(rpath_w, "w", encoding="utf-8", newline="") as fh:
        fh.write(filed_w)
    crlf_code, _crlf_said = brief(proj_w, mpath_w, "P1.1", "reviewer")
    try:
        with open(brief_file(proj_w, "P1.1", "20260101T000000Z.reviewer.md"),
                  "rb") as fh:
            written_w = fh.read()
    except OSError:
        written_w = b""
    raw_w = io.BytesIO()
    console = io.TextIOWrapper(raw_w, encoding="cp1252", errors="strict",
                               newline="\r\n")
    err_w = io.StringIO()
    with contextlib.redirect_stdout(console), contextlib.redirect_stderr(err_w):
        try:
            read_w = M.main([mpath_w, "brief", "P1.1", "--role", "reviewer",
                             "--read", "--project", proj_w])
        except Exception as exc:                                   # noqa: BLE001
            read_w = "%s: %s" % (type(exc).__name__, exc)
    console.flush()
    printed_w = raw_w.getvalue()
    # Counted, not found: a stdout that translated "\n" a second time leaves
    # "\r\r\n", and a bare find of "\r\n" would still pass over it.
    check("bf27 a reviewer brief carrying a character cp1252 cannot spell and "
          "a CRLF return as filed, read back through `brief --read` under a "
          "cp1252 strict console, exits OK, prints exactly the bytes written "
          "and doubles no line ending: %r"
          % ((crlf_code, read_w, len(written_w), len(printed_w),
              printed_w.count(b"\r\r\n"), err_w.getvalue()[:120]),),
          crlf_code == M.E_OK and read_w == M.E_OK
          and filed_w.encode("utf-8") in written_w
          and "\u2190".encode("utf-8") in written_w
          and written_w.count(b"\r\n") >= filed_w.count("\r\n")
          and printed_w == written_w
          and printed_w.count(b"\r\r\n") == written_w.count(b"\r\r\n")
          and not err_w.getvalue())



_NESTED_GIT = ("git",) + _harness.NO_AUTO_MAINTENANCE + (
    "-c", "user.email=t@t.t", "-c", "user.name=t",
    "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main")


def _nested_scope_cases(check):
    """A project that is a SUBDIRECTORY of its git root: git names the phase
    diff's paths from the root, a task declares its files from the project."""
    root = os.path.realpath(_harness.fixture_root("audit-lookup-nested-"))
    repo = os.path.join(root, "repo")
    proj = os.path.join(repo, "proj")

    def put(rel, text):
        path = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def git(*argv):
        return _harness.git(repo, *argv, prefix=_NESTED_GIT, timeout=30).strip()

    os.makedirs(proj)
    put("proj/src/a.py", "a = 1\n")
    put("src/a.py", "root a = 1\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    # The declared file, an undeclared sibling in the project, and a checkout-root
    # file that shares the declared file's NAME: spelled from the root, the
    # declared change reads `proj/src/a.py` (undeclared) and the root file
    # reads `src/a.py` (covered) - the reverse of the truth.
    put("proj/src/a.py", "a = 2\n")
    put("proj/src/extra.py", "z = 1\n")
    put("src/a.py", "root a = 2\n")
    git("add", "-A")
    git("commit", "-qm", "work")
    head = git("rev-parse", "HEAD")
    phase = {"id": "P1", "baseRef": base,
             "tasks": [{"id": "P1.1", "files": ["src/a.py"]}]}
    lines = M._phase_scope_lines({"project": proj, "gitRoot": repo}, phase, head)
    marker = "Paths outside every task's declared files:"
    outside = lines[lines.index(marker) + 1:] if marker in lines else None
    check("nl1 the phase-diff outside-declared list is computed on one base for a "
          "nested project (%r)" % (lines,),
          outside is not None
          and sorted(outside) == ["- ../src/a.py", "- src/extra.py"])
    # The allow direction: a project that IS its git root keeps its paths as
    # git spells them, so rebasing must be a no-op there.
    flat = {"project": repo, "gitRoot": repo}
    flat_lines = M._phase_scope_lines(flat, phase, head)
    flat_out = flat_lines[flat_lines.index(marker) + 1:]
    check("nl2 a project that is its own git root lists the undeclared paths as "
          "git spells them (%r)" % (flat_lines,),
          sorted(flat_out) == ["- proj/src/a.py", "- proj/src/extra.py"])


NESTED_MEMBER_CLAUSE = ("nested project - phase diff excludes member/docs/audit; "
                        "task-commit diff and _diff_lines are non-empty for a "
                        "declared changed file")


def _nested_member_cases(check):
    """A real `git init` with the project at `member/`: every diff this module
    computes for a brief is run from the checkout's top, so its pathspecs and
    its exclusion must be spelled from there and its paths read back."""
    root = os.path.realpath(_harness.fixture_root("audit-lookup-member-"))
    repo = os.path.join(root, "repo")
    proj = os.path.join(repo, "member")

    def put(top, rel, text):
        path = os.path.join(top, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def git(cwd, *argv):
        return _harness.git(cwd, *argv, prefix=_NESTED_GIT, timeout=30).strip()

    def label(n, which):
        return "nl%d %s (%s)" % (n, NESTED_MEMBER_CLAUSE, which)

    put(repo, "member/src/a.py", "a = 1\n")
    put(repo, "member/docs/audit/journal.jsonl", "{}\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")
    put(repo, "member/src/a.py", "a = 2\n")
    put(repo, "member/docs/audit/journal.jsonl", "{}\n{}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "work")
    head = git(repo, "rev-parse", "HEAD")
    ctx = {"project": proj, "gitRoot": repo}

    paths, why = M._phase_diff_paths(ctx, base, head)
    check(label(3, "the phase diff names the declared file in plan spelling "
                   "and leaves the member's docs/audit out: %r" % ((paths, why),)),
          why is None and paths == ["src/a.py"])
    # A member project whose config names no gitRoot hands the project itself
    # over as the git root; git still prints from the checkout's top.
    unset = M._phase_diff_paths({"project": proj, "gitRoot": proj}, base, head)
    check(label(7, "the same phase diff when the configured git root is the "
                   "project itself rather than the checkout's top: %r" % (unset,)),
          unset == (["src/a.py"], None))

    task_diff = M._task_commit_diff_lines(ctx, head, ["src/a.py"])
    check(label(4, "the task-commit diff of a declared changed file carries its "
                   "change: %r" % (task_diff,)),
          "(empty)" not in task_diff and "+a = 2" in "\n".join(task_diff))

    put(repo, "member/src/a.py", "a = 3\n")
    put(repo, "member/src/new.py", "n = 1\n")
    lines = M._diff_lines(ctx, ["src/a.py", "src/new.py"])
    text = "\n".join(lines)
    check(label(5, "_diff_lines against HEAD carries the declared change and "
                   "names the untracked declared file in plan spelling: %r"
                % (lines,)),
          "(empty)" not in lines and "+a = 3" in text
          and lines[-1].endswith(": src/new.py"))

    tree = os.path.join(root, "wave-tree")
    git(repo, "worktree", "add", "-q", "--detach", tree, head)
    put(tree, "member/src/a.py", "a = 4\n")
    put(tree, "member/src/only-here.py", "w = 1\n")
    new = M._diff_read(ctx, ["src/only-here.py"], tree, head)[1]
    check(label(8, "an untracked declared file of a wave member is read in that "
                   "tree, not in the project: %r" % (new,)),
          M._untracked_reading(new) == (["w = 1\n"], []))
    wave = M._diff_lines(ctx, ["src/a.py"], tree, head)
    check(label(6, "_diff_lines in a wave member's tree carries the declared "
                   "change: %r" % (wave,)),
          "(empty)" not in wave and "+a = 4" in "\n".join(wave))


# The plain reference the owner's baseline measured, held as a literal: the
# writer's prompt is this text for the fixture task, line for line, except the
# lines the task names as deliberate differences. Held here and not derived
# from the module, so a template that drifts is a failed case and not a
# template that agrees with itself.
_WP_DESCRIPTION = ("Do (1) this and (2) that for refunds.\n"
                   "Acceptance: (1) the split sums exactly (2) the remainder "
                   "goes to the last of (7) lines (3) a zero refund is refused")
_WP_BASELINE = [
    "Implement the following task in this repository.",
    "",
    "Task: Split a refund across lines",
    "",
    _WP_DESCRIPTION,
    "",
    "Files the task declares:",
    "- src/refund.py",
    "- tests/test_refund.py",
    "",
    "Tests to add:",
    "- tests/test_refund.py: sums exactly",
    "- tests/test_refund.py: the remainder rule",
    "",
    "Before you finish, check that everything passes:",
    "- python3 tools/sweep-selftests.py",
    "- ruff check plugins/audit tools && vermin -t=3.8- --no-tips plugins/audit",
    "- python3 plugins/audit/scripts/report/render-report.py docs/audit/audit-plan.json --out-dir /tmp/audit-report",
    "",
    "@@BROWSER@@",
    "",
    "@@COMMIT@@",
    "",
    "@@CLOSING@@",
]
_WP_BROWSER = ["node tools/capture-screenshots.mjs --check",
               "node tools/check-report-interactive.mjs examples/acme-store/acme-store-audit.html"]


def _wp_manifest(gate=("selftests", "lint", "report", "shots", "interactive"),
                 add=("tests/test_refund.py: sums exactly",
                      "tests/test_refund.py: the remainder rule"),
                 description=_WP_DESCRIPTION):
    commands = {
        "selftests": "python3 tools/sweep-selftests.py",
        "lint": "ruff check plugins/audit tools && vermin -t=3.8- --no-tips plugins/audit",
        "report": "python3 plugins/audit/scripts/report/render-report.py "
                  "docs/audit/audit-plan.json --out-dir /tmp/audit-report",
        "shots": _WP_BROWSER[0],
        "interactive": _WP_BROWSER[1],
        # a user project's own gate, spelled the way a project may spell it
        "verifysh": "./scripts/verify.sh --fast",
        # the sweep handed one suite, as a plan spells it for a task's own
        # gate: the basis on which the whole-tree sweep is read as running it
        "onesuite": "python3 tools/sweep-selftests.py tests/test_other.py"}
    task = {"id": "P1.1", "title": "Split a refund across lines",
            "status": "in_progress", "description": description,
            "files": ["src/refund.py", "tests/test_refund.py"],
            "docs": ["docs/refunds.md"], "skills": ["writing-python"],
            "tests": {"mode": "tdd", "expectRedFirst": True,
                      "add": list(add), "gate": list(gate)},
            "startedAt": _BF_START, "attempts": 1, "maxAttempts": 3}
    # THE PHASE GATE HOLDS THE TASK'S ENTRIES: an entry `executor.phaseGateOnly`
    # names is left to the phase gate only when that gate runs it, so a fixture
    # whose cases leave the browser checks out gives the phase a gate that has
    # them. A task declaring none gets no phase gate either, or it would borrow
    # one. `_writer_agreement_cases` takes them away to see the other half.
    phase = {"id": "P1", "title": "Refunds", "status": "in_progress",
             "desiredOutcome": "refunds add up to the order total",
             "tasks": [task]}
    if gate:
        phase["testGate"] = list(gate)
    return {"meta": {"version": 2, "buildCommands": commands},
            "phases": [phase], "bugs": [],
            "fileIndex": {"src/refund.py": ["P1.1"],
                          "tests/test_refund.py": ["P1.1"]}}


# What this repository's own config names as left to the phase gate; the
# composition itself carries no such list, so a case that wants the browser
# sentence passes it, as `brief --role writer` passes the project's.
_WP_LEFT = ("capture-screenshots.mjs", "check-report-interactive.mjs")


def _wp_text(manifest, left=_WP_LEFT):
    phase = manifest["phases"][0]
    return "\n".join(M.compose_writer_prompt(
        manifest, phase, phase["tasks"][0], phase_gate_only=left)) + "\n"


def _phase_gate_only_own_suite_cases(check):
    """A gate entry `executor.phaseGateOnly` names, naming the task's added
    suite: the writer is told to run no command made from it - neither the
    entry nor its cut - and the prompt says red-first's run of the cut is the
    drive's, once, never both "run X" and "do not run X"."""
    entry = "python3 tools/sweep-selftests.py tests/test_refund.py tests/test_other.py"
    cut = "python3 tools/sweep-selftests.py tests/test_refund.py"
    man = _wp_manifest(gate=("selftests", "both"))
    man["meta"]["buildCommands"]["both"] = entry
    phase = man["phases"][0]
    lines = M.compose_writer_prompt(man, phase, phase["tasks"][0],
                                    phase_gate_only=("tests/test_other.py",))
    gate_at = lines.index("Before you finish, check that everything passes:")
    items = []
    for ln in lines[gate_at + 1:]:
        if not ln.startswith("- "):
            break
        items.append(ln)
    told = [ln for ln in lines if cut in ln and entry not in ln]
    check("wp17 a phaseGateOnly entry naming an added suite gets no run line "
          "in the writer prompt, its cut included, and the one line naming the "
          "cut says the drive runs it: %r" % ((items, told),),
          not any(cut in ln or "tests/test_refund.py" in ln for ln in items)
          and lines.count("Do not run %s: left to the phase gate." % (entry,)) == 1
          and told == [M.DRIVE_RUNS_LINE % (cut,)])
    plain = M.compose_writer_prompt(man, phase, phase["tasks"][0])
    check("wp18 THE OTHER DIRECTION: with no phaseGateOnly the same entry is a "
          "command to run, its cut listed beside it, and no drive line: %r"
          % ([ln for ln in plain if "test_refund" in ln],),
          "- %s" % (entry,) in plain
          and "- %s (%s)" % (cut, M.OWN_SUITES_NOTE) in plain
          and not [ln for ln in plain if ln.startswith("The drive runs")])
    # A task owing no red-first: nothing runs the cut after its session, so the
    # prompt says the entry is left to the phase gate and nothing else.
    man["phases"][0]["tasks"][0]["tests"].update(mode="regression",
                                                 expectRedFirst=False)
    reg = M.compose_writer_prompt(man, phase, phase["tasks"][0],
                                  phase_gate_only=("tests/test_other.py",))
    after = reg[reg.index("Before you finish, check that everything passes:"):]
    check("wp19 a regression-mode task whose suite-naming entry phaseGateOnly "
          "names is told only that the entry is left to the phase gate - no "
          "drive-runs line, no run line for the cut: %r"
          % ([ln for ln in after if "test_refund" in ln],),
          not [ln for ln in reg if ln.startswith("The drive runs")]
          and [ln for ln in after if "test_refund" in ln]
          == ["Do not run %s: left to the phase gate." % (entry,)])
    # THE OTHER DIRECTION of wp19, on the same manifest: the tdd twin owes
    # red-first and is still told the drive runs the cut.
    man["phases"][0]["tasks"][0]["tests"].update(mode="tdd", expectRedFirst=True)
    tdd = M.compose_writer_prompt(man, phase, phase["tasks"][0],
                                  phase_gate_only=("tests/test_other.py",))
    check("wp20 THE OTHER DIRECTION: the tdd twin of wp19 is told, once, that "
          "the drive runs the cut: %r" % ([ln for ln in tdd if "drive" in ln],),
          tdd.count(M.DRIVE_RUNS_LINE % (cut,)) == 1)


def _gate_items(lines):
    """The `- ` lines under the prompt's "check that everything passes" head."""
    at = lines.index("Before you finish, check that everything passes:")
    items = []
    for ln in lines[at + 1:]:
        if not ln.strip():
            break
        items.append(ln)
    return items


# The words of a recorded gate run a writer was once handed; the driven prompt
# holds none of them, since the drive measures the task's gate itself.
_RECORDER_WORDS = ("run-test-gate.py", "--record", "--leave-out", "--reuse-only")


def _driven(manifest, **kw):
    """The driven writer prompt of the fixture's one task - `[]` when this
    `compose_writer_prompt` takes no `driven` (the code before it), so a case
    reading it goes red rather than raising."""
    phase = manifest["phases"][0]
    try:
        return M.compose_writer_prompt(manifest, phase, phase["tasks"][0],
                                       driven=True, **kw)
    except TypeError:
        return []


def _items_of(lines):
    """`_gate_items` of a prompt, `[]` for no prompt at all."""
    return _gate_items(lines) if lines else []


def _driven_prompt_cases(check):
    """(wp1-3) The writer the drive dispatches is handed no recorded gate run:
    it is told to run, bare, one path-scoped command per suite the task adds,
    never the whole-tree step, and that the drive measures the gate after the
    session with a red coming back to it."""
    entry = "python3 tools/sweep-selftests.py tests/test_refund.py tests/test_other.py"
    man = _wp_manifest(gate=("both", "lint"),
                       add=("tests/test_refund.py: sums exactly",
                            "tests/test_refund.py: the remainder rule",
                            "tests/test_other.py: still splits"))
    man["meta"]["buildCommands"]["both"] = entry
    driven = _driven(man)
    items = _items_of(driven)
    lint = man["meta"]["buildCommands"]["lint"]
    own = ["- python3 tools/sweep-selftests.py tests/test_refund.py",
           "- python3 tools/sweep-selftests.py tests/test_other.py"]
    # Counted, not found: two tests.add entries name one file, and a prompt
    # listing a line per entry would carry the refund line twice.
    check("wp1 the driven writer prompt names no recorder word (%s) and lists "
          "exactly one own-suite line per tests.add file, neither the gate's "
          "entry nor its lint: %r" % (", ".join(_RECORDER_WORDS), items),
          bool(driven)
          and not any(w in ln for ln in driven for w in _RECORDER_WORDS)
          and [items.count(ln) for ln in own] == [1, 1]
          and not any(ln in ("- %s" % (entry,), "- %s" % (lint,)) for ln in items))
    whole = _wp_manifest(gate=("selftests", "lint"))
    sweep = whole["meta"]["buildCommands"]["selftests"]
    told = _driven(whole)
    plain = M.compose_writer_prompt(whole, whole["phases"][0],
                                    whole["phases"][0]["tasks"][0])
    check("wp2 a gate whose selftests step is the whole-tree sweep: no line of "
          "the driven prompt is that command, and its one own-suite line runs "
          "the added suite alone - while the plain composition still lists "
          "the sweep (the other direction): %r" % ((_items_of(told),),),
          bool(told)
          and not any(ln.strip() in (sweep, "- %s" % (sweep,)) for ln in told)
          and _items_of(told).count("- %s tests/test_refund.py" % (sweep,)) == 1
          and _gate_items(plain).count("- %s" % (sweep,)) == 1)
    said = getattr(M, "DRIVE_MEASURES_LINE", None)
    none_added = _driven(_wp_manifest(gate=("lint",), add=()))
    at = (none_added.index("Before you finish, check that everything passes:")
          if none_added else -1)
    check("wp3 the driven prompt says, once, that the drive measures the gate "
          "after the session and a red comes back to this session; a task "
          "adding no suite gets that sentence and no list line at all: %r"
          % ((none_added[at:at + 3] if none_added else none_added),),
          bool(said) and "after your session" in said
          and "comes back to this session" in said
          and driven.count(said) == 1 and none_added.count(said) == 1
          and none_added[at + 1] == said
          and not any(ln.startswith("- ") for ln in _items_of(none_added)))


def _driven_no_command_cases(check):
    """(wp21) A suite no declared command can run has no command to list: the
    driven prompt says why as a sentence of its own, and the `- ` bullets
    under the list head stay commands to run."""
    mjs = "tools/ui-tests/calendar.test.mjs"
    py = "tests/test_refund.py"
    man = _wp_manifest(gate=("lint",), add=("%s: renders" % (mjs,),
                                            "%s: sums" % (py,)))
    driven = _driven(man)
    at = (driven.index("Before you finish, check that everything passes:")
          if driven else -1)
    below = driven[at + 1:at + 3] if driven else []
    check("wp21 a suite with no derivable command is named with its reason as "
          "an unbulleted sentence under the list head, never as a `- ` line, "
          "once per suite: %r" % (below,),
          len(below) == 2
          and all(ln.startswith(path + ": no command") and not ln.startswith("-")
                  for ln, path in zip(below, (mjs, py)))
          and not any(mjs in ln or py in ln for ln in _items_of(driven)
                      if ln.startswith("- ")))
    # THE OTHER DIRECTION: a suite that does get a command stays a bullet.
    got = _driven(_wp_manifest(gate=("selftests", "lint")))
    check("wp22 a suite with a derivable command is still a `- ` line: %r"
          % (_items_of(got),),
          "- python3 tools/sweep-selftests.py tests/test_refund.py"
          in _items_of(got))



# The self-running suite fixtures are the derivation's own, in the suite that
# tests it; the cases here read only how the driven prompt renders them.
_SR_HANDS_ON, _SR_NO_MAIN = _sc.SR_HANDS_ON, _sc.SR_NO_MAIN
_sr_project = _sc.sr_project


def _driven_self_running_cases(check):
    """(wp23-wp25) A gate whose sweep takes no suite paths derives no command
    for the suite a task adds; when that suite runs itself, the driven prompt
    hands it as its own program - with the interpreter the gate starts and
    the options the sweep, or the suite's own main block, gives it - and
    keeps the reason, below every command and unbulleted, for a suite no
    command can run."""
    man = _wp_manifest(gate=("selftests", "lint"))
    # No command of the plan hands the sweep a suite, so it is not known to
    # take suite paths: the shape of a repository whose gate is the sweep.
    del man["meta"]["buildCommands"]["onesuite"]
    root = _sr_project({"tests/test_refund.py": _SR_HANDS_ON})
    try:
        bare = _driven(man)
        told = _driven(man, project=root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    want = "- python3 tests/test_refund.py --selftest"
    bullets = [ln for ln in _items_of(told) if ln.startswith("- ")]
    # Counted, not found: two tests.add entries name the one suite.
    check("wp23 a driven prompt for a task adding a self-running suite, on a "
          "gate whose sweep takes no suite paths, lists exactly one command "
          "for it - the suite as its own program, with the sweep's option - "
          "and no reason line for it: %r" % (_items_of(told),),
          bullets == [want]
          and not any("known to take suite paths" in ln for ln in told))
    # THE OTHER DIRECTION: with no project to read, nothing is known of what
    # the file does when run, and the reason stays, unbulleted.
    check("wp23b THE OTHER DIRECTION: with no project read the same task gets "
          "no command and keeps its reason as an unbulleted line: %r"
          % (_items_of(bare),),
          bool(bare) and not [ln for ln in _items_of(bare) if ln.startswith("- ")]
          and [ln for ln in _items_of(bare)
               if ln.startswith("tests/test_refund.py: no command")] != [])
    # A suite no command can run - a JavaScript suite, and a Python suite
    # with no main block - keeps its reason, after every command, unbulleted.
    mjs, other = "tools/ui-tests/calendar.test.mjs", "tests/test_other.py"
    mixed = _wp_manifest(gate=("selftests", "lint"),
                         add=("%s: renders" % (mjs,),
                              "tests/test_refund.py: sums",
                              "%s: splits" % (other,)))
    del mixed["meta"]["buildCommands"]["onesuite"]
    root = _sr_project({"tests/test_refund.py": _SR_HANDS_ON,
                        other: _SR_NO_MAIN})
    # An affected suite's command too: the reasons sit below it as well, not
    # between the suite's own command and it.
    affected = "python3 tools/sweep-selftests.py tests/test_split.py"
    try:
        got = _driven(mixed, project=root, affected=(affected,))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    items = _items_of(got)
    marks = [i for i, ln in enumerate(items) if ln.startswith("- ")]
    reasons = [(i, ln) for i, ln in enumerate(items)
               if ln.startswith((mjs + ": no command", other + ": no command"))]
    check("wp25 a suite no command can run still gets its reason, once each, "
          "as an unbulleted line below every command, and no bullet names "
          "it: %r" % (items,),
          len([ln for _i, ln in reasons if ln.startswith(mjs)]) == 1
          and len([ln for _i, ln in reasons if ln.startswith(other)]) == 1
          and marks == [0, 1] and items[0] == "- python3 tests/test_refund.py --selftest"
          and items[1] == "- %s (%s)" % (affected, M.AFFECTED_NOTE)
          and all(i > max(marks) for i, _ln in reasons)
          and not any(mjs in items[i] or other in items[i] for i in marks))


def _own_bullets(manifest, files, step=None, **kw):
    """The bulleted and the unbulleted lines under the driven prompt's list
    head, for the fixture with `files` on disk and, when `step` is
    `(name, command)`, that step as the gate's first with the sweep handed no
    suite anywhere in the plan."""
    if step is not None:
        name, command = step
        manifest["meta"]["buildCommands"][name] = command
    manifest["meta"]["buildCommands"].pop("onesuite", None)
    root = _sr_project(files)
    try:
        got = _driven(manifest, project=root, **kw)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    items = _items_of(got)
    return ([ln for ln in items if ln.startswith("- ")],
            [ln for ln in items if not ln.startswith("- ")], got)


def _own_suite_command_cases(check):
    """(wp29) The command handed for the suite a task adds is never a command
    `executor.phaseGateOnly` leaves to the phase gate: a suite run as its own
    program that the setting names is the drive's red-first run for a task
    owing one, said once, and its reason for one that owes none. How that
    command is derived is `test__suite_command.py`'s `sr` cases."""
    want = "- python3 tests/test_refund.py --selftest"
    # phaseGateOnly holding the sweep: the suite's own program is handed, the
    # sweep itself is not, and its "Do not run" sentence is said once.
    held = "Do not run python3 tools/sweep-selftests.py: left to the phase gate."
    bullets, _rest, got = _own_bullets(
        _wp_manifest(gate=("selftests", "lint")),
        {"tests/test_refund.py": _SR_HANDS_ON},
        phase_gate_only=("tools/sweep-selftests.py",))
    check("wp29 a sweep held for the phase gate is never handed beside its "
          "own \"Do not run\" sentence; the suite's own program is: %r"
          % ((bullets, got.count(held)),),
          bullets == [want] and got.count(held) == 1
          and not any("sweep-selftests" in ln for ln in bullets))
    # THE OTHER DIRECTION: a phaseGateOnly entry naming the suite holds its
    # own program too - read by the setting's own matcher - so it is not
    # handed; red-first runs it after the session, and the prompt says so once.
    own = "python3 tests/test_refund.py --selftest"
    bullets, rest, got = _own_bullets(
        _wp_manifest(gate=("selftests", "lint")),
        {"tests/test_refund.py": _SR_HANDS_ON},
        phase_gate_only=("tests/test_refund.py",))
    check("wp29b THE OTHER DIRECTION: a command phaseGateOnly names is not "
          "handed, and for a task owing red-first the drive's run of it is "
          "said once, as the suite's own program and never as a command "
          "made from a gate step: %r" % ((bullets, rest),),
          bullets == [] and got.count(M.DRIVE_RUNS_SELF_LINE % (own,)) == 1
          and got.count(M.DRIVE_RUNS_LINE % (own,)) == 0
          and not any(ln.startswith("tests/test_refund.py: no command")
                      for ln in rest))
    # A task owing no red-first: nothing runs the command after its session
    # and no step carries it, so the reason stays and no drive line is said.
    reg = _wp_manifest(gate=("selftests", "lint"))
    reg["phases"][0]["tasks"][0]["tests"].update(mode="regression",
                                                 expectRedFirst=False)
    bullets, rest, got = _own_bullets(
        reg, {"tests/test_refund.py": _SR_HANDS_ON},
        phase_gate_only=("tests/test_refund.py",))
    check("wp29c a regression task whose own program phaseGateOnly names gets "
          "no bullet and no drive line, and keeps its reason once: %r"
          % ((bullets, rest),),
          bullets == [] and not [ln for ln in got if ln.startswith("The drive runs")]
          and len([ln for ln in rest
                   if ln.startswith("tests/test_refund.py: no command")]) == 1)


def _driven_phase_gate_only_cases(check):
    """(wp17d, wp19d) The driven twins of wp17 and wp19: a suite whose only
    command `executor.phaseGateOnly` leaves to the phase gate is the drive's
    run (a task owing red-first) or the phase gate's (one that does not), and
    the driven prompt bullets no command for it - never "run X" beside "do
    not run X" or "the drive runs X"."""
    entry = "python3 tools/sweep-selftests.py tests/test_refund.py tests/test_other.py"
    cut = "python3 tools/sweep-selftests.py tests/test_refund.py"
    left = ("tests/test_other.py",)
    man = _wp_manifest(gate=("selftests", "both"))
    man["meta"]["buildCommands"]["both"] = entry
    tdd = _driven(man, phase_gate_only=left)
    bullets = [ln for ln in _items_of(tdd) if ln.startswith("- ")]
    # Counted, not found: the line saying the drive runs the cut is wanted
    # exactly once, and no bullet may name the suite at all.
    check("wp17d with executor.phaseGateOnly the driven prompt of a task owing "
          "red-first bullets no command for its suite left to the phase gate; "
          "the drive's run is said once and the entry is left once: %r"
          % ((bullets, [ln for ln in tdd if "test_refund" in ln]),),
          bool(tdd)
          and not any("tests/test_refund.py" in ln for ln in bullets)
          and tdd.count(M.DRIVE_RUNS_LINE % (cut,)) == 1
          and tdd.count("Do not run %s: left to the phase gate." % (entry,)) == 1)
    man["phases"][0]["tasks"][0]["tests"].update(mode="regression",
                                                 expectRedFirst=False)
    reg = _driven(man, phase_gate_only=left)
    after = reg[reg.index("Before you finish, check that everything passes:"):] if reg else []
    named = [ln for ln in after if "test_refund" in ln]
    check("wp19d the driven prompt of a regression task whose suite's only "
          "command is left to the phase gate bullets no command for it and "
          "has no drive-runs line: the one line naming the suite is the "
          "\"Do not run\" sentence: %r" % (named,),
          bool(after)
          and not [ln for ln in reg if ln.startswith("The drive runs")]
          and named == ["Do not run %s: left to the phase gate." % (entry,)])
    # THE OTHER DIRECTION: with no phaseGateOnly the suite is the writer's,
    # and the driven prompt bullets its cut, once.
    free = _driven(man)
    check("wp19e THE OTHER DIRECTION: with no phaseGateOnly the driven prompt "
          "bullets the suite's cut once: %r" % (_items_of(free),),
          _items_of(free).count("- %s" % (cut,)) == 1)


def _hs_brief(man, listing, reuse=None, head_start=True):
    """`(code, lines, runs)` of `brief P1.1 --role writer` over `man` in a
    project of its own, the listing runner replaced by `listing(command)` and,
    when given, the reuse read by `reuse(real, ctx, task)`; `head_start` False
    puts the listing back in line, as the brief read it before it ran ahead.
    `code` is "interrupted" when the brief raised KeyboardInterrupt. `runs`
    holds `(command, on the main thread)` for every listing run."""
    import threading
    root = _harness.fixture_root("audit-lookup-hs-")
    proj = os.path.join(root, "proj")
    os.makedirs(os.path.join(proj, ".claude"))
    # A checkout holding the suite the listing names, so the selection finds
    # it in the tree and the listing's answer reaches the brief.
    for rel in ("tests/test_billing.py", "tests/test_refund.py", "src/refund.py"):
        os.makedirs(os.path.dirname(os.path.join(proj, rel)), exist_ok=True)
        with open(os.path.join(proj, rel), "w", encoding="utf-8") as fh:
            fh.write("x = 1\n")
    subprocess.run(["git", "init", "-q", proj], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(man, fh)
    runs = []

    def run(project, meta, command, timeout):
        runs.append((command, threading.current_thread() is threading.main_thread()))
        return listing(command)
    saved = (M._affected.run_listing, M.reuse_lines, M.affected_head_start)
    M._affected.run_listing = run
    if reuse is not None:
        M.reuse_lines = lambda ctx, task: reuse(saved[1], ctx, task)
    if not head_start:
        M.affected_head_start = lambda *a, **k: (lambda stop=False: None)
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = M.main([mpath, "brief", "P1.1", "--role", "writer",
                               "--project", proj])
            except KeyboardInterrupt:
                code = "interrupted"
        written = os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                               "20260101T000000Z.writer.md")
        try:
            with open(written, "r", encoding="utf-8", newline="") as fh:
                lines = fh.read().split("\n")
        except OSError:
            lines = []
    finally:
        M._affected.run_listing, M.reuse_lines, M.affected_head_start = saved
        shutil.rmtree(root, ignore_errors=True)
    return code, lines, runs


def _head_start_cases(check):
    """(hs) The project's related listing runs while the writer brief's other
    reads do, and is joined before the selection reads it: run once, off the
    main thread, with the brief byte for byte the one the brief wrote with the
    listing in line; an interrupt in those reads stops the listing."""
    import threading
    import time
    man = _wp_manifest(gate=("onesuite",))
    man["phases"][0]["testGate"] = ["onesuite", "lint"]
    man["meta"]["phaseGate"] = {"derived": {
        "listing": {"related": "list-related {paths}"},
        "spelling": "python3 tools/sweep-selftests.py {paths}",
        "verifiedOn": {"command": "echo v1", "answer": "v1"}}}
    related = "list-related src/refund.py tests/test_refund.py"
    reading = threading.Event()
    seen_reading = []

    def waits_for_reuse(command):
        if command == related:
            seen_reading.append(reading.wait(20))
            return {"exit": 0, "output": "tests/test_billing.py\n"}
        return {"exit": 0, "output": "v1\n"}

    def reuse_marks(real, ctx, task):
        reading.set()
        return real(ctx, task)
    code, lines, runs = _hs_brief(man, waits_for_reuse, reuse_marks)
    listed = [on_main for command, on_main in runs if command == related]
    check("hs1 the related listing runs once, off the main thread, while the "
          "brief's other reads run - it saw the reuse read start before it "
          "answered: code=%r runs=%r saw=%r" % (code, runs, seen_reading),
          code == M.E_OK and listed == [False] and seen_reading == [True])

    def answers(command):
        return {"exit": 0, "output": "tests/test_billing.py\n"
                if command == related else "v1\n"}
    ahead = _hs_brief(man, answers)
    in_line = _hs_brief(man, answers, head_start=False)
    check("hs2 THE TWIN: the brief with the listing run ahead is byte for byte "
          "the brief with it run in line, and either runs it once: %r"
          % ((ahead[0], in_line[0], [c for c, _m in ahead[2]],
              [c for c, _m in in_line[2]]),),
          ahead[0] == in_line[0] == M.E_OK and ahead[1] == in_line[1]
          and len(ahead[1]) > 10
          and [c for c, _m in ahead[2]].count(related) == 1
          and [c for c, _m in in_line[2]].count(related) == 1
          and sum(1 for ln in ahead[1] if "tests/test_billing.py" in ln) == 1)

    stopped, begun = [], threading.Event()

    def waits_for_stop(command):
        if command != related:
            return {"exit": 0, "output": "v1\n"}
        begun.set()
        stop = M._affected._LISTING_STOP.get()
        deadline = time.time() + 20
        while time.time() < deadline and not (stop and stop.is_set()):
            time.sleep(0.02)
        stopped.append(bool(stop and stop.is_set()))
        return {"exit": 130, "output": "stopped"}

    def interrupted(real, ctx, task):
        # Raised once the listing runs, so the case judges a started listing.
        begun.wait(20)
        raise KeyboardInterrupt()
    code, _lines, _runs = _hs_brief(man, waits_for_stop, interrupted)
    check("hs3 an interrupt in the brief's other reads stops the listing that "
          "runs ahead before the interrupt goes on - the listing saw its stop "
          "set by then: code=%r stopped=%r" % (code, stopped),
          code == "interrupted" and stopped == [True])


def _gate_command_refused_cases(check):
    """(al1) `--gate-command` is no option of `audit-lookup brief` any more:
    the drive hands a writer no recorder command, so the flag is refused as
    an unknown argument, exit 2, and no brief is written."""
    tmp = _harness.fixture_root("audit-lookup-gc-")
    try:
        mpath = os.path.join(tmp, "audit-plan.json")
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(_wp_manifest(), fh)
        code, out = _cli([mpath, "brief", "P1.1", "--role", "writer",
                          "--project", tmp, "--gate-command", "true"], tmp)
        check("al1 `brief --role writer --gate-command` exits 2 as an unknown "
              "argument and writes no brief: %r" % ((code, out),),
              code == 2 and "written:" not in out
              and not os.path.isdir(os.path.join(tmp, ".claude", "state", "briefs")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- the affected selection, as `brief --role writer` lists it -----------------
# The selection reads the tree through `_affected_tests`; each case stubs its
# gathering and its answer, so what is asserted is the brief's handling of an
# answer: listed, deduplicated, left out, or said to be unreadable.
_AF_BILLING = "python3 tools/sweep-selftests.py tests/test_billing.py"
_AF_OWN = "python3 tools/sweep-selftests.py tests/test_refund.py"


def _af_brief(man, stubs, config=None):
    """`(code, lines, calls)` of `brief P1.1 --role writer` over `man` in a
    project of its own, its config `config`'s keys beside `manifestPath`, each `_affected_tests` function `stubs` names replaced
    for the call and restored after: `lines` the written brief, `calls` the
    names of the stubbed functions the brief called."""
    root = _harness.fixture_root("audit-lookup-af-")
    proj = os.path.join(root, "proj")
    os.makedirs(os.path.join(proj, ".claude"))
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump(dict(config or {},
                       manifestPath="docs/audit/audit-plan.json"), fh)
    mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(man, fh)
    calls = []
    real = dict((name, getattr(M._affected, name)) for name in stubs)

    def kept(name, fn):
        def call(*a, **k):
            calls.append(name)
            return fn(*a, **k)
        return call
    for name, fn in stubs.items():
        setattr(M._affected, name, kept(name, fn))
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = M.main([mpath, "brief", "P1.1", "--role", "writer",
                           "--project", proj])
    finally:
        for name, fn in real.items():
            setattr(M._affected, name, fn)
    written = os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                           "20260101T000000Z.writer.md")
    try:
        with open(written, "r", encoding="utf-8", newline="") as fh:
            lines = fh.read().split("\n")
    except OSError:
        lines = []
    shutil.rmtree(root, ignore_errors=True)
    return code, lines, calls


def _gate_affected(man, stubs, changed, always=(), required=()):
    """`(steps, info)` of `run-test-gate.affected_steps` for P1.1's own run
    over `man`, each `_affected_tests` function `stubs` names replaced and the
    runner's changed-path and gathering readers answering the paths `changed`,
    so the split (`task_gate_split`) and `keep_named` are the runner's own."""
    rtg = _loader.load_script("run-test-gate.py", modname="rtg_for_split")
    mods = [m for m in {id(M._affected): M._affected,
                        id(rtg._affected): rtg._affected}.values()]
    real = [(m, name, getattr(m, name)) for m in mods for name in stubs]
    saved = (rtg.task_changed_paths, rtg._affected_facts)
    for m in mods:
        for name, fn in stubs.items():
            setattr(m, name, fn)
    rtg.task_changed_paths = lambda *a, **k: (list(changed), None)
    rtg._affected_facts = lambda *a, **k: {}
    root = _harness.fixture_root("audit-lookup-split-")
    try:
        commands = _evio.resolved_commands(man, ["onesuite"])
        steps, _pub, info = rtg.affected_steps(
            root, root, man, "P1", "P1.1", commands, always=tuple(always),
            required=tuple(required))
    finally:
        for m, name, fn in real:
            setattr(m, name, fn)
        rtg.task_changed_paths, rtg._affected_facts = saved
        shutil.rmtree(root, ignore_errors=True)
    return steps, info


def _gate_kept_suites(man, stubs, always):
    """The suite paths `run-test-gate.affected_steps` keeps in P1.1's own run
    when one changed module is the whole diff."""
    return sorted(s["path"] for s in _gate_affected(
        man, stubs, ["pkg/near_mod.py"], always)[1].get("suites") or [])


def _af_answers(steps, widen=None):
    """Stubs for a gathering that succeeds and a selection answering `steps`
    (`[(name, command)]`), widened to the phase gate when `widen` is given."""
    info = {"suites": [], "lines": [], "widen": widen}
    return {"gather_facts": lambda *a, **k: {},
            "select": lambda *a, **k: dict(info),
            "steps_for": lambda *a, **k: (list(steps), dict(info))}


def _affected_brief_cases(check):
    """(af) The suites a task's declared files can break reach the driven
    prompt as one line each, beside the own-suite lines and never repeating
    one; a selection that widens, or that the gate defers to the phase gate,
    lists none; one that could not be read says so instead of looking like
    a selection that found nothing."""
    # A gate running another suite: the task's own suite is a derived line,
    # and the gate does not run it, so the selection is not deferred. The
    # phase's gate is wider than the task's, or the task's gate would already
    # carry it and nothing would join (af5).
    man = _wp_manifest(gate=("onesuite",))
    man["phases"][0]["testGate"] = ["onesuite", "lint"]
    note = "- %s (%s)" % (_AF_BILLING, M.AFFECTED_NOTE)
    code, lines, calls = _af_brief(man, _af_answers(
        [("affected/python: a", _AF_BILLING), ("affected/python: b", _AF_OWN),
         ("affected/walk: c", _AF_BILLING)]))
    items = _items_of(lines)
    # Counted: the stub answers the billing command twice and the own suite's
    # command once more, so a list that did not deduplicate shows both.
    check("af1 an answering selection puts its command in the brief once, with "
          "its note, and a command already listed as the task's own suite is "
          "not listed again: code=%r items=%r" % (code, items),
          code == M.E_OK and calls.count("steps_for") == 1
          and items.count(note) == 1
          and sum(1 for ln in items if _AF_OWN in ln) == 1
          and items.count("- %s" % (_AF_OWN,)) == 1
          and not any(ln.startswith(M.AFFECTED_UNREAD.split("(")[0]) for ln in lines))
    code, lines, calls = _af_brief(man, _af_answers(
        [("affected/python: a", _AF_BILLING)],
        widen="a listing could not answer - the task's gate widens to the phase gate"))
    check("af2 THE OTHER DIRECTION: a selection that widens to the phase gate "
          "lists no affected line, and says nothing of an unread selection: "
          "code=%r items=%r" % (code, _items_of(lines)),
          code == M.E_OK and calls.count("steps_for") == 1 and bool(lines)
          and not any(M.AFFECTED_NOTE in ln or _AF_BILLING in ln for ln in lines)
          and not any(ln.startswith(M.AFFECTED_UNREAD.split("(")[0]) for ln in lines))
    # A deferring task: the selection holds a changed module's own suite
    # (near) and a suite two imports away (far). The runner's split
    # (`keep_near`, not stubbed) keeps the near one only, and the stub spells
    # whatever suites reach it, so the far suite's command shows only if the
    # split was skipped.
    near_path, far_path = "tests/test_near_mod.py", "tests/test_far_mod.py"
    split = {"suites": [{"path": near_path, "arm": "python"},
                        {"path": far_path, "arm": "python"}],
             "lines": [], "widen": None, "near": {near_path: "own"}}

    def spelled(info, *a, **k):
        return ([("affected/python: %s" % (x["path"],),
                  "python3 sweep.py %s" % (x["path"],))
                 for x in info.get("suites") or []], dict(info))
    near_line = "- python3 sweep.py %s (%s)" % (near_path, M.AFFECTED_NOTE)
    far_line = "- python3 sweep.py %s (%s)" % (far_path, M.AFFECTED_NOTE)
    gathering = {"gather_facts": lambda *a, **k: {},
                 "select": lambda *a, **k: dict(split), "steps_for": spelled}
    code, lines, calls = _af_brief(man, dict(
        gathering, defers_arms=lambda *a, **k: True,
        defers_everything=lambda *a, **k: True))
    items = _items_of(lines)
    check("af3 a task whose gate leaves the selection to the phase gate is "
          "listed the near suite its own run still executes, once, not the far "
          "one, and told once that the rest is left to the phase gate: "
          "code=%r calls=%r items=%r" % (code, calls, items),
          code == M.E_OK and calls.count("gather_facts") == 1
          and items.count(near_line) == 1 and far_line not in items
          and lines.count(M.AFFECTED_DEFERRED) == 1)
    code, lines, calls = _af_brief(man, dict(
        gathering, defers_arms=lambda *a, **k: False,
        defers_everything=lambda *a, **k: True))
    items = _items_of(lines)
    check("af3b THE OTHER DIRECTION: the same selection for a task whose gate "
          "defers nothing lists the near and the far suite and says nothing "
          "of a deferral: code=%r items=%r" % (code, items),
          code == M.E_OK and items.count(near_line) == 1
          and items.count(far_line) == 1
          and M.AFFECTED_DEFERRED not in lines)
    # No near suite listed: the selection widened, so the deferral sentence
    # must not speak of suites "one import from the change".
    defers = {"defers_arms": lambda *a, **k: True,
              "defers_everything": lambda *a, **k: True}
    code, lines, calls = _af_brief(man, dict(_af_answers(
        [], widen="a listing could not answer - the task's gate widens to the "
                  "phase gate"), **defers))
    check("af3c a deferring task whose brief lists no near suite does not say "
          "'beyond those one import from the change', and says once that the "
          "suites are left to the phase gate: code=%r lines=%r"
          % (code, [ln for ln in lines if "phase gate" in ln]),
          code == M.E_OK and lines.count(M.AFFECTED_DEFERRED_NONE) == 1
          and not any("beyond those one import from the change" in ln
                      for ln in lines)
          and M.AFFECTED_DEFERRED not in lines)
    # A deferring task declaring only a suite and a document has no changed
    # module, so no near suite can exist and nothing is gathered.
    docs_only = _wp_manifest(gate=("onesuite",))
    docs_only["phases"][0]["testGate"] = ["onesuite", "lint"]
    docs_only["phases"][0]["tasks"][0]["files"] = [
        "tests/test_refund.py", "docs/refunds.md"]
    code, lines, calls = _af_brief(docs_only, dict(gathering, **defers))
    check("af3d a deferring task declaring only suites and docs makes no "
          "gather_facts call and no selection, and says the suites are left "
          "to the phase gate: code=%r calls=%r" % (code, calls),
          code == M.E_OK and calls.count("gather_facts") == 0
          and calls.count("select") == 0
          and lines.count(M.AFFECTED_DEFERRED_NONE) == 1)
    code, lines, calls = _af_brief(docs_only, dict(
        gathering, defers_arms=lambda *a, **k: False,
        defers_everything=lambda *a, **k: True))
    check("af3e THE OTHER DIRECTION: the same suites-and-docs task whose gate "
          "defers nothing still gathers its selection: code=%r calls=%r"
          % (code, calls),
          code == M.E_OK and calls.count("gather_facts") == 1
          and M.AFFECTED_DEFERRED_NONE not in lines)

    # A SUITE THE PROJECT NEVER DEFERS, in the brief. The same deferring
    # selection with `executor.taskGateAlways` naming the far suite: the gate
    # runs it (`task_gate_split`), so the brief lists its command and does not
    # say it is left to the phase gate.
    always_cfg = {"executor": {"taskGateAlways": [far_path]}}
    deferring = dict(gathering, **defers)
    code, lines, calls = _af_brief(man, deferring, config=always_cfg)
    items = _items_of(lines)
    left_far = [ln for ln in lines if far_path in ln and "phase gate" in ln]
    check("tga-brief1 a deferring task's brief lists the command of a suite "
          "executor.taskGateAlways names, once, beside the near one, and no "
          "line says that suite is left to the phase gate: code=%r items=%r "
          "left=%r" % (code, items, left_far),
          code == M.E_OK and items.count(far_line) == 1
          and items.count(near_line) == 1 and left_far == [])
    code, lines, calls = _af_brief(man, deferring,
                                   config={"executor": {"taskGateAlways": "x"}})
    unread = [ln for ln in lines
              if ln.startswith(M.AFFECTED_UNREAD.split("(")[0])]
    check("tga-brief1b a taskGateAlways that is not a list is said in the "
          "brief, never read as unset - no suite listed: code=%r unread=%r"
          % (code, unread),
          code == M.E_OK and len(unread) == 1
          and "executor.taskGateAlways is" in unread[0]
          and far_line not in _items_of(lines)
          and near_line not in _items_of(lines))
    # THE ALLOW TWIN: no key, and a key naming no selected suite, write the
    # same bytes - the split adds nothing unless the key names a suite.
    _c, plain, _k = _af_brief(man, deferring)
    _c, unnamed, _k = _af_brief(
        man, deferring,
        config={"executor": {"taskGateAlways": ["tests/test_none.py"]}})
    check("tga-brief2 with taskGateAlways absent, or naming no selected suite, "
          "the brief is byte-identical and lists only the near suite, with "
          "the deferral sentence: same=%r items=%r"
          % (plain == unnamed, _items_of(plain)),
          plain == unnamed and _items_of(plain).count(near_line) == 1
          and far_line not in _items_of(plain)
          and plain.count(M.AFFECTED_DEFERRED) == 1)
    # ONE SPLIT, TWO CALLERS: the suites the brief hands `steps_for` equal the
    # ones `run-test-gate.affected_steps` keeps, over the same selection and
    # the same key; the selection, the gathering and the changed paths are
    # stubbed on both sides, the split and its keys are not.
    for label, always in (("always", (far_path,)), ("absent", ())):
        brief_seen = []

        def spelled_seen(info, *a, **k):
            brief_seen.append(sorted(s["path"] for s in info.get("suites") or []))
            return spelled(info, *a, **k)
        _af_brief(man, dict(deferring, steps_for=spelled_seen),
                  config={"executor": {"taskGateAlways": list(always)}})
        gate_seen = _gate_kept_suites(man, dict(deferring, steps_for=spelled),
                                      always)
        check("tga-brief3-%s the brief's kept suites equal affected_steps' "
              "kept suites for one fixture: brief=%r gate=%r"
              % (label, brief_seen, gate_seen),
              len(brief_seen) == 1 and brief_seen[0] == gate_seen
              and (far_path in gate_seen) == bool(always)
              and near_path in gate_seen)

    # A DEFERRING TASK DECLARING ONLY DOCUMENTS: the diff names no module, so
    # the selection picks nothing, and `executor.taskGateRequired` alone is
    # what the gate runs. The brief and the gate spell the same command list;
    # with the key unset both are empty (the twin that goes red if the brief
    # lists a required suite unconditionally).
    prose = _wp_manifest(gate=("onesuite",))
    prose["phases"][0]["testGate"] = ["onesuite", "lint"]
    prose_files = ["CONTRIBUTING.md", "changelog.d/P1.1.fixed.md"]
    prose["phases"][0]["tasks"][0]["files"] = list(prose_files)
    prose.setdefault("meta", {})["phaseGate"] = {"derived": {
        "spelling": "python3 tools/sweep-selftests.py {paths}"}}
    nothing = dict(_af_answers([]), **defers)
    required_path = "tests/test__deps.py"
    for label, required in (("set", [required_path]), ("unset", [])):
        _c, lines, _k = _af_brief(
            prose, nothing,
            config={"executor": {"taskGateRequired": required}} if required
            else None)
        brief_cmds = [ln[2:].split(" (")[0] for ln in _items_of(lines)
                      if ln.startswith("- ") and "sweep-selftests" in ln
                      and M.AFFECTED_NOTE in ln]
        steps, _info = _gate_affected(prose, nothing, prose_files,
                                      required=required)
        gate_cmds = [command for _name, command in steps]
        check("tgr-brief1-%s a deferring task declaring only a document and "
              "a fragment is %s the suites executor.taskGateRequired names, "
              "and the brief's list equals the gate's: brief=%r gate=%r"
              % (label, "told" if required else "told nothing extra about",
                 brief_cmds, gate_cmds),
              brief_cmds == gate_cmds and len(gate_cmds) == len(required)
              and all(required_path in c for c in gate_cmds))
        if required:
            check("tgr-brief2 the deferral sentence still says the rest is "
                  "left to the phase gate: lines=%r" % (
                      [ln for ln in lines if "phase gate" in ln],),
                  lines.count(M.AFFECTED_DEFERRED_NONE)
                  + lines.count(M.AFFECTED_DEFERRED) == 1)

    def broken(*a, **k):
        raise OSError("the listing could not start")
    code, lines, calls = _af_brief(man, dict(_af_answers([]), gather_facts=broken))
    unread = [ln for ln in lines if ln.startswith(M.AFFECTED_UNREAD.split("(")[0])]
    check("af4 a gathering that raises lists no affected line, still writes the "
          "brief, and says once that the selection could not be read, naming "
          "the exception - never the silence of a selection that found none: "
          "code=%r unread=%r" % (code, unread),
          code == M.E_OK and calls == ["gather_facts"] and len(unread) == 1
          and "OSError" in unread[0] and "the listing could not start" in unread[0]
          and not any(M.AFFECTED_NOTE in ln for ln in lines))
    # THE OTHER DIRECTION of af1, on the same answering stub: a task gate
    # carrying every entry of the phase's is already the wide gate, so the
    # recorded task gate joins no affected suite (`already_wide`) and the
    # writer is told to run none - nothing is gathered either.
    man["phases"][0]["testGate"] = ["onesuite"]
    code, lines, calls = _af_brief(man, _af_answers(
        [("affected/python: a", _AF_BILLING)]))
    check("af5 a task gate already carrying every entry of the phase gate lists "
          "no affected line and gathers nothing: code=%r calls=%r items=%r"
          % (code, calls, _items_of(lines)),
          code == M.E_OK and bool(lines) and calls == []
          and not any(M.AFFECTED_NOTE in ln or _AF_BILLING in ln for ln in lines))


def _operator_note_cases(check):
    """A note the operator adds to a started task, and the retry reason its
    start was answered with, reach the writer's prompt verbatim, under their
    own heading ABOVE the description; a note of an earlier start and a
    machine mark note never do. A brief opens a fresh session, so an operator
    note of an earlier start is quoted too. The fixture's texts are found
    nowhere else in the prompt, so a prompt that never reads `notes` fails op1
    and op2."""
    after = "Do not add a @since JSDoc tag; the description is wrong there."
    earlier = "Use the legacy rounding helper for every line."
    reason = "flaky infra the first time; rerun as-is"
    old_reason = "an earlier start's reason"
    man = _wp_manifest(gate=("selftests",))
    phase = man["phases"][0]
    task = phase["tasks"][0]
    bare = M.compose_writer_prompt(man, phase, task)
    earlier_start = dict(task, startedAt="2025-12-31T00:00:00Z")
    quiet = [
        {"at": "2025-12-31T00:05:00Z", "text": earlier, "origin": "operator"},
        {"at": "2025-12-31T00:06:00Z", "text": _handout(earlier_start),
         "origin": "drive"},
        {"at": "2025-12-31T00:05:00Z", "text": _fr.mark_note_text(
            None, earlier_start, _fr.RETRY_REASON_MARK, old_reason),
         "origin": "drive"},
        {"at": "2026-01-01T00:01:00Z", "text": _fr.mark_note_text(
            None, task, "integrated", {"run": "run-op-mark"}), "origin": "drive"}]
    task["notes"] = quiet + [
        {"at": "2026-01-01T00:00:00Z", "text": _fr.mark_note_text(
            None, task, _fr.RETRY_REASON_MARK, reason), "origin": "drive"},
        {"at": "2026-01-01T00:01:35Z", "text": after, "origin": "operator"}]
    lines = M.compose_writer_prompt(man, phase, task)
    head = "%s:" % (M.OPERATOR_NOTES_TITLE,)
    note_line = "- Note of 2026-01-01T00:01:35Z: %s" % (after,)
    reason_line = "- Retry reason given with this start: %s" % (reason,)
    desc_at = lines.index(_WP_DESCRIPTION) if _WP_DESCRIPTION in lines else -1
    head_at = lines.index(head) if head in lines else -1
    check("op1 a note added after the start is in the writer prompt verbatim, "
          "once, under the operator-notes heading and its lead, above the "
          "description: %r" % (lines[:desc_at + 1],),
          lines.count(note_line) == 1 and lines.count(head) == 1
          and lines[head_at + 1:head_at + 2] == [M.OPERATOR_NOTES_LEAD]
          and 0 <= head_at < lines.index(note_line) < desc_at)
    check("op2 the current start's retry reason is in the writer prompt, once, "
          "under the operator-notes heading above the description: %r"
          % (lines[:desc_at + 1],),
          lines.count(reason_line) == 1
          and 0 <= head_at < lines.index(reason_line) < desc_at)
    text = "\n".join(lines)
    check("op3 THE QUIET TWIN: an earlier start's retry reason and a machine "
          "mark note are absent from the prompt, while the operator note an "
          "earlier start's writer was shown is quoted once more: %r"
          % (lines[:desc_at + 1],),
          old_reason not in text and "run-op-mark" not in text
          and _fr.MARK_NOTE_PREFIX not in text and text.count(earlier) == 1)
    task["notes"] = [n for n in quiet if n["text"] != earlier]
    only_quiet = M.compose_writer_prompt(man, phase, task)
    check("op3b a task whose every note is the drive's (a hand-out, a machine "
          "mark) gets no notes section: its prompt is the bytes of one with no "
          "notes: %r" % (only_quiet[:6],),
          only_quiet == bare and head not in only_quiet)
    _unseen_note_cases(check)


def _handout(task, kind="session"):
    """A writer hand-out note exactly as the drive writes it for `task`."""
    drive = _loader.load_script("drive-phase.py", "drive_phase_unseen")
    return drive.stop_note_text(task, "executor", kind)


def _unseen_note_cases(check):
    """A brief opens a FRESH session, which remembers nothing: it quotes every
    note an operator wrote (the `origin` `audit-task.py note` stamps), of
    every start, whatever an earlier writer was shown; a note with no origin
    is quoted under its own heading, below, without the operator notes'
    authority. Every case's fixture is one the selection after the newest
    hand-out, and the dropping of origin-less notes, answers otherwise."""
    man = _wp_manifest(gate=("selftests",))
    phase = man["phases"][0]
    task = phase["tasks"][0]
    first = dict(task, startedAt="2025-12-30T00:00:00Z")
    tag = "Do not create a git tag for this task; the release owns tags."
    # The field case: hand-out, an operator's note, then `--answer retry`
    # re-stamped `startedAt` past the note before this brief was written.
    task["notes"] = [
        {"at": "2025-12-30T00:00:05Z", "text": _handout(first), "origin": "drive"},
        {"at": "2025-12-31T09:00:00Z", "text": tag, "origin": "operator"}]
    text = "\n".join(M.compose_writer_prompt(man, phase, task))
    line = "- Note of 2025-12-31T09:00:00Z: %s" % (tag,)
    check("un1 a note written before a retry re-stamped startedAt, after the "
          "last writer hand-out, reaches the retry's brief once: %r"
          % (M._fr.prompt_notes(task),),
          text.count(line) == 1
          and M._fr.prompt_notes(task) == ([("2025-12-31T09:00:00Z", tag)], []))
    # The drive's own notes through the verb (origin `drive`) never reach the
    # brief; notes with no origin - written by other tools, or by the verb
    # before it stamped one - reach it under the author-not-recorded heading.
    drive_texts = ["writer session 1 cost 0.42 USD",
                   "files widened by src/a.py: the reading needs it",
                   "declared to answer a reading of src/b.py",
                   "waived the gate step for this start"]
    told = "Keep the public name; only the body changes."
    task["notes"] = [
        {"at": "2026-01-01T00:00:10Z", "text": drive_texts[0], "origin": "drive"},
        {"at": "2026-01-01T00:00:11Z", "text": drive_texts[1]},
        {"at": "2026-01-01T00:00:12Z", "text": drive_texts[2], "reader": "x"},
        {"at": "2026-01-01T00:00:13Z", "text": drive_texts[3], "waives": ["y"]},
        {"at": "2026-01-01T00:00:14Z", "text": told, "origin": "operator"}]
    lines = M.compose_writer_prompt(man, phase, task)
    text = "\n".join(lines)
    unrec = "%s:" % (M._fr.UNATTRIBUTED_NOTES_TITLE,)
    at_unrec = lines.index(unrec) if unrec in lines else -1
    check("un2 a note the drive stamped never reaches the brief; each with no "
          "origin is quoted once under the author-not-recorded heading, below "
          "the operator notes: %r" % (M._fr.prompt_notes(task),),
          drive_texts[0] not in text
          and all(text.count(t) == 1 and lines.index(
              [ln for ln in lines if t in ln][0]) > at_unrec
              for t in drive_texts[1:])
          and 0 <= lines.index("- Note of 2026-01-01T00:00:14Z: %s" % (told,))
          < at_unrec
          and M._fr.prompt_notes(task)[0] == [("2026-01-01T00:00:14Z", told)])
    check("un2b THE TWIN: the same words, written by the note verb for an "
          "operator, are operator notes: %r" % (M._fr.prompt_notes(dict(
              task, notes=[dict(n, origin="operator") for n in task["notes"]])),),
          M._fr.prompt_notes(dict(task, notes=[
              dict(n, origin="operator") for n in task["notes"]])) == (
                  [(n["at"], n["text"]) for n in task["notes"]], []))
    # Attempt 1's brief showed `seen`; attempt 2 is a new start, a fresh
    # session, so its brief quotes `seen` again and `new` too.
    seen = "Round to cents, not to whole units."
    new = "Also keep the CSV header unchanged."
    task["notes"] = [
        {"at": "2026-01-01T00:00:20Z", "text": seen, "origin": "operator"},
        {"at": "2026-01-01T00:00:30Z", "text": _handout(first, "agent"),
         "origin": "drive"},
        {"at": "2026-01-01T00:00:40Z", "text": new, "origin": "operator"}]
    second = dict(task, startedAt="2026-01-01T00:00:50Z")
    text = "\n".join(M.compose_writer_prompt(man, phase, second))
    check("un3 a note attempt 1's brief showed is in attempt 2's fresh brief "
          "once, beside one written after that hand-out: %r"
          % (M._fr.prompt_notes(second),),
          text.count(seen) == 1 and text.count(new) == 1
          and M._fr.prompt_notes(second)[0] == [
              ("2026-01-01T00:00:20Z", seen), ("2026-01-01T00:00:40Z", new)])
    check("un3b THE TWIN: a resumed session whose newest prompt was that "
          "hand-out is given only the note after it: %r"
          % (M._fr.prompt_notes(second, "2026-01-01T00:00:30Z"),),
          M._fr.prompt_notes(second, "2026-01-01T00:00:30Z")[0]
          == [("2026-01-01T00:00:40Z", new)])
    _unattributed_note_cases(check, man, phase, task)
    check("un4 THE PIN: the hand-out shape restated here matches the note "
          "drive-phase writes for a writer, as an agent and as a session, and "
          "not the reviewer's",
          bool(M._fr.WRITER_HANDOUT_RE.match(_handout(task, "agent")))
          and bool(M._fr.WRITER_HANDOUT_RE.match(_handout(task, "session")))
          and not M._fr.WRITER_HANDOUT_RE.match(_loader.load_script(
              "drive-phase.py", "drive_phase_unseen").stop_note_text(
                  task, "reviewer", "agent")))


def _unattributed_note_cases(check, man, phase, task):
    """A note with no recorded origin is quoted on every prompt path - the
    fresh brief, a resume, a cold send-back - under the author-not-recorded
    heading, below the operator notes and without their lead's authority."""
    drive = _loader.load_script("drive-phase.py", "drive_phase_unrec")
    told = "Use the shared money formatter."
    unknown = "Prefer the v2 endpoint for exports."
    task = dict(task, notes=[
        {"at": "2026-01-01T00:01:00Z", "text": told, "origin": "operator"},
        {"at": "2026-01-01T00:02:00Z", "text": unknown}])
    unrec = "%s:" % (M._fr.UNATTRIBUTED_NOTES_TITLE,)
    line = "- Note of 2026-01-01T00:02:00Z: %s" % (unknown,)
    brief = M.compose_writer_prompt(man, phase, task)
    resume = drive.correction_lines(None, task, "2026-01-01T00:00:30Z")
    cold = drive.cold_prompt("\n".join(brief), task, "Findings:",
                             ["- f1"]).split("\n")
    for cid, where, lines, lead in (
            ("un5", "fresh brief", brief, M.OPERATOR_NOTES_LEAD),
            ("un5b", "resume", resume, drive.CORRECTIONS_LEAD),
            ("un5c", "cold send-back", cold, drive.FRESH_CORRECTIONS_LEAD)):
        at = lines.index(unrec) if unrec in lines else -1
        check("%s an origin-less note is in the %s once, under the "
              "author-not-recorded heading, below the operator notes and "
              "their lead, with no authority of its own: %r"
              % (cid, where, lines[:12]),
              lines.count(line) == 1 and lines.count(unrec) == 1
              and lines[at + 1:at + 2] == [M._fr.UNATTRIBUTED_NOTES_LEAD]
              and 0 <= lines.index(lead) < lines.index(
                  "- Note of 2026-01-01T00:01:00Z: %s" % (told,)) < at
              < lines.index(line)
              and "wins" not in M._fr.UNATTRIBUTED_NOTES_LEAD)
    stamped = dict(task, notes=[dict(n, origin="operator") for n in task["notes"]])
    check("un5d THE TWIN: the same note stamped by an operator is under the "
          "operator heading, and no author-not-recorded heading is written",
          unrec not in M.compose_writer_prompt(man, phase, stamped)
          and unrec not in drive.correction_lines(None, stamped, None)
          and line in M.compose_writer_prompt(man, phase, stamped))


def _skill_reading_cases(check):
    """A task resolving skills: the writer prompt asks for the applied ones
    under `skillsInvoked`, and the reviewer's skills section lists them as rule
    sources beside the runner's declared/invoked/never-invoked reading. A task
    resolving none keeps both compositions' bytes."""
    skilled = _wp_manifest()
    plain = copy.deepcopy(skilled)
    plain["phases"][0]["tasks"][0].pop("skills")
    bare = "\n".join(_driven(plain)) + "\n"
    text = "\n".join(_driven(skilled)) + "\n"
    ask = getattr(M, "writer_skills_lines", lambda _s: [])(["writing-python"])
    check("sk1 a task resolving writing-python: the writer prompt ends on the "
          "ask naming it and the field skillsInvoked, and the prompt is the "
          "unskilled one plus exactly that ask: %r" % (text[len(bare) - 1:],),
          text.count("'skillsInvoked' list") == 1
          and "Skills resolved for this task: writing-python." in text
          and text == bare + "\n".join(ask) + "\n")
    check("sk2 a task resolving no skill: the writer prompt names no "
          "skillsInvoked, the bytes the unskilled composition always had; the "
          "plain composition, the measured baseline, never carries the ask",
          "skillsInvoked" not in bare and len(bare) > 1
          and getattr(M, "writer_skills_lines", lambda _s: None)([]) == []
          and "skillsInvoked" not in _wp_text(skilled))
    lines = getattr(M, "skills_review_lines", lambda *_a: [])
    reading = {"declared": ["writing-python", "no-silent-pass"],
               "invoked": ["writing-python"], "why": None}
    section = "\n".join(lines(["writing-python", "no-silent-pass"], reading,
                              ["writing-python"]))
    check("sk3 the reviewer's skills section lists the resolved skills as rule "
          "sources, asks a breach be a finding naming the skill and the rule, "
          "and carries the runner's reading: %r" % (section,),
          "Rule sources: writing-python, no-silent-pass." in section
          and "name the skill and the rule" in section
          and "declared writing-python, no-silent-pass; invoked through the "
          "Skill tool writing-python; never invoked no-silent-pass." in section
          and "matching the runner's record" in section
          and "Discrepancy" not in section)
    check("sk4 a task resolving no skill gets no skills section in the "
          "reviewer's brief, whatever the runner read",
          lines([], reading, ["writing-python"]) == [])
    blind = "\n".join(lines(["writing-python"], None, ["writing-python"]))
    check("sk5 no runner reading handed: the section says loading is not "
          "established and the writer's claim stays unchecked: %r" % (blind,),
          "is not established" in blind and "unchecked" in blind
          and "Discrepancy" not in blind)
    seen = {"declared": ["writing-python"], "invoked": ["writing-python"],
            "why": None}
    unclaimed = "\n".join(lines(["writing-python"], seen, []))
    matched = "\n".join(lines(["writing-python"], seen, ["writing-python"]))
    check("sk6 a skill the runner saw invoked and the return does not claim is "
          "named as invoked but not claimed, and the twin - the same skill "
          "claimed - carries no discrepancy: %r" % (unclaimed,),
          "claimed but never invoked: none; invoked but not claimed: "
          "writing-python." in unclaimed
          and "Discrepancy" not in matched
          and "invoked but not claimed" not in matched)
    unread = {"declared": ["writing-python"], "invoked": None,
              "why": "its record carries no skillsInvoked"}
    told = "\n".join(lines(["writing-python"], unread, ["writing-python"]))
    silent = "\n".join(lines(["writing-python"], dict(unread, why=None),
                              ["writing-python"]))
    check("sk7 a reading the runner could not make says why, and the writer's "
          "claim is unchecked; with no why recorded the section names none "
          "and still leaves the claim unchecked: %r" % (told,),
          "recorded no reading of the writer's Skill tool calls (declared: "
          "writing-python): its record carries no skillsInvoked." in told
          and told.count("unchecked") == 1
          and "(declared: writing-python)." in silent
          and "carries no" not in silent and silent.count("unchecked") == 1)
    _skill_brief_cases(check)


def _skill_brief_cases(check):
    """The reviewer brief `brief --role reviewer` writes carries the skills
    section for a skilled task, built from `--skills-reading` and the claim in
    the writer's filed return; an unskilled task's brief has no such heading
    and instead names every level the resolver read, an opted-out task's says
    it opted out, and a `--skills-reading` that is not a JSON object writes no
    brief."""
    root = _harness.fixture_root("audit-lookup-skb-")
    reading = json.dumps({"declared": ["writing-python"], "invoked": [],
                          "why": None})

    def skilled(task):
        task["skills"] = ["writing-python"]

    def unskilled(task):
        task.pop("skills", None)

    def opted(task):
        task["skills"] = None
    try:
        brief = _tn_brief(root, "skilled", "Make the split strict.",
                          task_edit=skilled,
                          claim={"skillsInvoked": ["writing-python"]},
                          extra=["--skills-reading", reading])
        bare = _tn_brief(root, "unskilled", "Make the split strict.",
                         task_edit=unskilled,
                         extra=["--skills-reading", reading])
        broken = _tn_brief(root, "broken", "Make the split strict.",
                           task_edit=skilled,
                           extra=["--skills-reading", "{not json"])
        listed = _tn_brief(root, "listed", "Make the split strict.",
                           task_edit=skilled,
                           extra=["--skills-reading", "[1]"])
        out = _tn_brief(root, "opted", "Make the split strict.",
                        task_edit=opted)
    finally:
        _harness.remove_tree(root)
    section = brief.split("## Skills as rule sources", 1)[-1].split("\n## ", 1)[0]
    check("skb1 a skilled task's written reviewer brief holds the skills "
          "heading once, writing-python as a rule source, the runner's "
          "never-invoked reading and the filed claim as a discrepancy: %r"
          % (section,),
          brief.count("## Skills as rule sources") == 1
          and "Rule sources: writing-python." in section
          and "never invoked writing-python." in section
          and "claimed but never invoked: writing-python;" in section)
    check("skb2 THE TWIN: an unskilled task's brief, handed the same reading, "
          "has no rule-sources heading: %r" % (bare[:80],),
          bare.startswith("# Brief for P1.1")
          and "## Skills as rule sources" not in bare)
    check("skb3 a --skills-reading that is not JSON, or not a JSON object, "
          "writes no brief: %r" % ((broken[:60], listed[:60]),),
          broken.startswith("no brief written (%r)" % (M.E_USAGE,))
          and listed.startswith("no brief written (%r)" % (M.E_USAGE,)))
    none_head = "## Skills resolved: none"
    none = bare.split(none_head, 1)[-1].split("\n## ", 1)[0]
    check("skb4 a brief whose task resolves no skills names the file-root area "
          "level among the levels read, after the tagged areas and before the "
          "task's own list: %r" % (none,),
          bare.count(none_head) == 1
          and "the skills of every area whose root holds a declared file" in none
          and none.index("the skills of each area the phase is tagged with")
          < none.index("whose root holds a declared file")
          < none.index("task.skills"))
    check("skb5 THE TWIN: a skilled task's brief has no none-resolved section, "
          "and an opted-out task's says it opted out instead of listing levels: "
          "%r" % (out.split(none_head, 1)[-1][:160],),
          none_head not in brief
          and out.count(none_head) == 1
          and "opted out of every level" in out
          and "whose root holds a declared file" not in out)


def _writer_prompt_cases(check):
    """The writer's prompt is plain's own prompt composed from the task, with
    one closing line asking for an answer per acceptance clause."""
    _operator_note_cases(check)
    _phase_gate_only_own_suite_cases(check)
    _driven_prompt_cases(check)
    _driven_no_command_cases(check)
    _driven_self_running_cases(check)
    _own_suite_command_cases(check)
    _driven_phase_gate_only_cases(check)
    _affected_brief_cases(check)
    _head_start_cases(check)
    _gate_command_refused_cases(check)
    man = _wp_manifest()
    text = _wp_text(man)
    lines = text.split("\n")[:-1]
    template = "\n".join(_WP_BASELINE).split("\n")
    # The three template lines that carry a deliberate difference: the browser
    # line (it names the drive, which the measured prompt could not), the commit
    # line and the closing line. Every other line must be the literal's.
    cut = [i for i, ln in enumerate(template) if ln.startswith("@@")]
    shape_ok = len(lines) == len(template)
    others_equal = shape_ok and all(lines[i] == template[i]
                                    for i in range(len(template))
                                    if i not in cut)
    commit = lines[cut[1]] if shape_ok else ""
    check("wpb1 on the fixture task the writer prompt equals the baseline "
          "literal line for line - same number of lines, every line but the "
          "three marked ones identical: lines=%d template=%d"
          % (len(lines), len(template)), others_equal)
    check("wpb2 the commit line is the one deliberate rewrite of the measured "
          "final sentence - the changes stay uncommitted and the drive commits "
          "them: %r" % (commit,),
          shape_ok and commit == "Fix whatever does not pass. When everything "
          "is green, leave the changes uncommitted: the drive commits them."
          and "commit the changes as one commit" not in text)

    browser = [ln for ln in lines if ln.startswith("Do not run")]
    gate_at = lines.index("Before you finish, check that everything passes:")
    gate_items = []
    for ln in lines[gate_at + 1:]:
        if not ln.startswith("- "):
            break
        gate_items.append(ln)
    check("wpb3 no browser gate is listed among the commands to run, and the "
          "non-browser three are: %r" % (gate_items,),
          len(gate_items) == 3
          and not any("capture-screenshots" in g or "check-report-interactive"
                      in g or "playwright" in g or "verify.sh" in g
                      for g in gate_items))
    check("wp4 ONE line names the commands the project left to the phase gate, "
          "each once, and says that and nothing about who runs them: %r" % (browser,),
          len(browser) == 1
          and all(browser[0].count(c) == 1 for c in _WP_BROWSER)
          and "left to the phase gate" in browser[0]
          and "drive runs" not in browser[0] and "browser" not in browser[0])
    # THE USER PROJECT: its gate is ./scripts/verify.sh, a name this repository's
    # own gates share. With no config key the writer is told to run it, and is
    # told nothing about browsers; the key naming it is what leaves it to the
    # phase gate (the over-fire mutation: a hard-coded name set leaves it out of
    # the commands to run in the first case).
    user = _wp_manifest(gate=("selftests", "verifysh"))
    user_phase = user["phases"][0]
    user_task = user_phase["tasks"][0]
    default_lines = M.compose_writer_prompt(user, user_phase, user_task)
    named_lines = M.compose_writer_prompt(user, user_phase, user_task,
                                          phase_gate_only=("verify.sh",))
    check("wp13 a project whose gate is ./scripts/verify.sh and which sets no key "
          "is told to run it, and nothing is said about browser gates or about "
          "leaving anything to the drive: %r" % (default_lines[-8:],),
          "- ./scripts/verify.sh --fast" in default_lines
          and not [ln for ln in default_lines if ln.startswith("Do not")]
          and not [ln for ln in default_lines
                   if "browser" in ln or "phase gate" in ln])
    left = [ln for ln in named_lines if ln.startswith("Do not run")]
    check("wp14 the key naming verify.sh leaves that command to the phase gate, "
          "in those words, and takes it out of the commands to run: %r" % (left,),
          left == ["Do not run ./scripts/verify.sh --fast: left to the phase gate."]
          and "- ./scripts/verify.sh --fast" not in named_lines
          and "- python3 tools/sweep-selftests.py" in named_lines)
    pw = _wp_manifest(gate=("selftests",))
    pw["meta"]["buildCommands"]["pw"] = "npx playwright test --project=chromium"
    pw["phases"][0]["tasks"][0]["tests"]["gate"] = ["selftests", "pw"]
    pw["phases"][0]["testGate"].append("pw")
    pw_default = M.compose_writer_prompt(pw, pw["phases"][0],
                                         pw["phases"][0]["tasks"][0])
    pw_named = M.compose_writer_prompt(pw, pw["phases"][0],
                                       pw["phases"][0]["tasks"][0],
                                       phase_gate_only=("playwright test",))
    check("wp15 a multi-word entry matches its words in a row, and only when the "
          "key names it: playwright test is run by the writer by default and left "
          "to the phase gate when named; a different word order is not it: %r"
          % ([ln for ln in pw_named if ln.startswith("Do not")],),
          "- npx playwright test --project=chromium" in pw_default
          and not [ln for ln in pw_default if ln.startswith("Do not")]
          and [ln for ln in pw_named if ln.startswith("Do not run")]
          == ["Do not run npx playwright test --project=chromium: left to the "
              "phase gate."]
          and not M.left_to_phase_gate("npx test playwright", ("playwright test",))
          and M.left_to_phase_gate("\"./a/verify.sh\" --x", ("verify.sh",))
          and not M.left_to_phase_gate("./scripts/verify.sh", ()))
    plain = M.compose_writer_prompt(
        _wp_manifest(gate=("selftests", "lint")), _wp_manifest()["phases"][0],
        _wp_manifest(gate=("selftests", "lint"))["phases"][0]["tasks"][0])
    check("wp5 THE ALLOW TWIN of wp4: a gate with no browser entry gets no "
          "browser line, because naming gates the task does not have is a claim "
          "with no basis: %r" % ([ln for ln in plain if ln.startswith("Do not")],),
          not [ln for ln in plain if ln.startswith("Do not")]
          and "- python3 tools/sweep-selftests.py" in plain)

    forbidden = ("brief", "Skill", "skill", "submit", "AUDIT_RETURN",
                 "drive-phase", "audit-executor", "redFirst",
                 "Invoke each", "executor", "docs/refunds.md", "writing-python",
                 "Refunds", "desired outcome")
    hits = [w for w in forbidden if w in text]
    check("wp6 the prompt carries no brief path, no guidance, no skills list, "
          "no submit instruction, no docs list and no phase outcome - none of "
          "those words appears: %r" % (hits,), not hits)

    closing = lines[-1]
    check("wp7 the closing line numbers the clauses the way the task does - the "
          "two tests.add entries are clauses 1 to 2 and the three Acceptance "
          "items, read after the LAST 'Acceptance:' and by sequence so the "
          "'(7)' inside item 2 and the '(1)' before the marker are not items, "
          "are clauses 3 to 5: %r" % (closing,),
          "clauses 1 to 2" in closing and "clauses 3 to 5" in closing
          and "(1) to (3)" in closing and "delivered" in closing
          and "reason" in closing)
    # Red before: the line asked only to finish with one JSON object, and a
    # writer that put a note after it was graded no-json three sessions running.
    check("wp7c the closing line asks for the casesAdded list per tests.add "
          "entry, and a task with no tests.add entry is not asked: %r" % (closing,),
          "\"casesAdded\" list with one item per entry" in closing
          and "casesAdded" not in M.writer_closing_line(
              {"title": "T", "description": "Refuse the start."}))
    check("wp7b the closing line says the JSON object must be the last thing in "
          "the message and that a note goes before it: %r" % (closing,),
          "must be the last thing in your message" in closing
          and "put any note before it" in closing)
    check("wp8 the clause list the closing line is built from, read straight "
          "off the task: %r" % ([(c["n"], c["kind"]) for c in M.task_clauses(
              man["phases"][0]["tasks"][0])],),
          [(c["n"], c["kind"]) for c in M.task_clauses(
              man["phases"][0]["tasks"][0])]
          == [(1, "tests.add"), (2, "tests.add"), (3, "acceptance"),
              (4, "acceptance"), (5, "acceptance")]
          and M.task_clauses(man["phases"][0]["tasks"][0])[3]["text"]
          .startswith("the remainder goes to the last of (7) lines"))

    task_one = man["phases"][0]["tasks"][0]
    last_n = _cc.task_clauses(task_one)[-1]["n"]
    check("wp8b ONE NUMBERING: the brief's clause list and the list the drive "
          "reads a writer's answer against are the same function and the same "
          "numbers for one fixture task - not two implementations that agree on "
          "it today - and the closing line's last clause is the list's last "
          "(%d): %r" % (last_n, closing),
          M.task_clauses is _cc.task_clauses
          and M.acceptance_items is _cc.acceptance_items
          and M.task_clauses(task_one) == _cc.task_clauses(task_one)
          and ("clauses 3 to %d" % (last_n,)) in closing)

    # The other order, which a numbering that put Acceptance first would pass
    # wp7 on: no tests.add entry, so the Acceptance items are clauses 1 to 3.
    bare = _wp_manifest(add=())
    bare_closing = _wp_text(bare).split("\n")[-2]
    tests_section = _wp_text(bare).split("Tests to add:\n")[1].split("\n")[0]
    check("wp9 a task with no tests.add entry numbers its Acceptance items "
          "from 1, says so in the section, and the closing line names no "
          "tests.add clause: %r / %r" % (tests_section, bare_closing),
          tests_section == "- none"
          and "clauses 1 to 3" in bare_closing
          and "Tests to add" not in bare_closing
          and bare_closing.count("clauses") == 1)

    # With no Acceptance marker the title is a clause, so only a task with no
    # title, no tests.add entry and no imperative sentence numbers nothing.
    titled = _wp_manifest(add=(), description="The thing has no list.")
    titled_closing = _wp_text(titled).split("\n")[-2]
    none = _wp_manifest(add=(), description="The thing has no list.")
    none["phases"][0]["tasks"][0]["title"] = ""
    none_closing = _wp_text(none).split("\n")[-2]
    check("wp10 a task that numbers no clause says so instead of asking for "
          "entries that do not exist - the empty object, not a gap - while the "
          "same task with a title owes the title as clause 1: %r / %r"
          % (none_closing, titled_closing),
          "no acceptance clause" in none_closing and "{}" in none_closing
          and "clauses 1" not in none_closing
          and "clause 1 is the task's title" in titled_closing)

    # Derived clauses are quoted beside their numbers; an Acceptance block's
    # line is the one it always was.
    two = {"title": "T", "description": "Refuse the start. The drive must not "
           "delete the branch."}
    two_line = M.writer_closing_line(two)
    check("wp10b a task with no Acceptance marker and two imperative sentences "
          "has a closing line quoting each stated clause beside its number: %r"
          % (two_line,),
          "clauses 2 to 3 are the description's imperative sentences in order: "
          "2 \"Refuse the start.\"; 3 \"The drive must not delete the branch.\""
          in two_line)
    long_task = {"title": "T", "description": " ".join(
        "Write file %d." % i for i in range(_cc.DERIVED_CLAUSE_CAP + 3))}
    long_clauses = _cc.task_clauses(long_task)
    long_line = M.writer_closing_line(long_task)
    rest = long_clauses[-1]
    check("wp10c a rest clause's text, naming the count left in the description, "
          "is quoted beside its number: %r" % (long_line,),
          rest["kind"] == "rest" and "5 more imperative sentences" in rest["text"]
          and ("clause %d is the rest of those sentences, left in the description "
               "by the cap: %d %s" % (rest["n"], rest["n"],
                                      json.dumps(rest["text"]))) in long_line)
    marked = {"title": "T", "description": "Refuse the start. Acceptance: (1) a. "
              "(2) b."}
    marked_line = M.writer_closing_line(marked)
    check("wp10d a task with an Acceptance block gets the closing line it got "
          "before, no clause text quoted: %r" % (marked_line,),
          "clauses 1 to 2 are the Acceptance items (1) to (2) of the task "
          "description." in marked_line and "\"" not in
          marked_line.split("keyed by the clause's number:")[1].split(
              ". Each entry")[0])

    check("wp11 two calls give identical bytes: %r"
          % (_wp_text(man) == text,),
          _wp_text(man) == text and _wp_text(_wp_manifest()) == text)

    # --- the command, as the drive runs it -----------------------------------
    root = _harness.fixture_root("audit-lookup-wp-")
    proj = os.path.join(root, "proj")
    os.makedirs(os.path.join(proj, ".claude"))
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json",
                   "executor": {"phaseGateOnly": list(_WP_LEFT)}}, fh)
    mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(man, fh)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = M.main([mpath, "brief", "P1.1", "--role", "writer",
                           "--project", proj])
        except SystemExit as exc:
            code = exc.code
    written = os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                           "20260101T000000Z.writer.md")
    try:
        with open(written, "r", encoding="utf-8", newline="") as fh:
            on_disk = fh.read()
    except OSError:
        on_disk = None
    # The command adds the dependants section the composition alone leaves out,
    # and the ledger's reading of each gate step - this project has no ledger, so
    # every step reads unmeasured. The expected prompt is that composition with
    # the same two, so every other byte is still the measured baseline's (`wpb1`).
    phase_one = man["phases"][0]
    deps = M.dependant_lines(M._brief_context(mpath, proj), phase_one["tasks"][0],
                             M.DEPENDANTS_ASK_WRITER)
    unread = M.gate_step_readings([], phase_one["tasks"][0]["tests"]["gate"])
    # The brief a writer is handed is the driven prompt (`driven`), with the
    # affected selection the command reads; the plain composition of the same
    # task is still the measured baseline once the unmeasured notes go.
    affected, affected_why, deferred = M.affected_commands(
        M._brief_context(mpath, proj), man, phase_one, phase_one["tasks"][0])
    # The driven brief also carries the reuse section, read off the same
    # described task the command reads.
    reuse = M.reuse_lines(M._brief_context(mpath, proj),
                          _fr.described(phase_one["tasks"][0], phase_one, man))
    expected = "\n".join(M.compose_writer_prompt(
        man, phase_one, phase_one["tasks"][0], deps,
        phase_gate_only=_WP_LEFT, slow=unread, driven=True,
        affected=affected, affected_unread=affected_why, reuse=reuse,
        affected_deferred=deferred)) + "\n"
    no_deps = "\n".join(M.compose_writer_prompt(
        man, phase_one, phase_one["tasks"][0],
        phase_gate_only=_WP_LEFT, slow=unread, driven=True,
        affected=affected, affected_unread=affected_why,
        affected_deferred=deferred)) + "\n"
    plain = "\n".join(M.compose_writer_prompt(
        man, phase_one, phase_one["tasks"][0],
        phase_gate_only=_WP_LEFT, slow=unread)) + "\n"
    check("wp12 `brief P1.1 --role writer` exits 0 and writes exactly the "
          "driven prompt, with the dependants and reuse sections, to a file "
          "of its own beside the executor's: code=%r file=%s"
          % (code, "found" if on_disk is not None else "missing"),
          code == M.E_OK and on_disk == expected
          and on_disk.replace("\n\nWho depends on this:\n%s" % (
              "\n".join(deps),), "").replace("\n\n%s:\n%s" % (
              M.REUSE_TITLE, "\n".join(reuse)), "") == no_deps
          and plain.replace(" (%s)" % (M.UNMEASURED_NOTE,), "") == text
          and written in out.getvalue())
    # A key the reader cannot use stops the brief by name; it is not read as the
    # empty default, which would put the browser gates back in the writer's list.
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json",
                   "executor": {"phaseGateOnly": "verify.sh"}}, fh)
    os.remove(written)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            bad_code = M.main([mpath, "brief", "P1.1", "--role", "writer",
                               "--project", proj])
        except SystemExit as exc:
            bad_code = exc.code
    check("wp16 a non-list executor.phaseGateOnly stops `brief --role writer` "
          "with the config exit code, naming the key, and writes no brief: "
          "code=%r said=%r"
          % (bad_code, (out.getvalue() + err.getvalue())[:120]),
          bad_code == M.E_CONFIG and not os.path.exists(written)
          and "executor.phaseGateOnly" in out.getvalue() + err.getvalue())
    shutil.rmtree(root, ignore_errors=True)


def _linked_report_brief_cases(check):
    """`brief --role` gives a task with no description of its own the report its
    bug link names, to the writer and to both reviewer briefs."""
    root = _harness.fixture_root("audit-lookup-lr-")
    report = {"title": "Refund drops a cent",
              "description": "A three-way split loses money.",
              "repro": "split(100, 3) returns [33, 33, 33]",
              "expected": "the parts add up to the amount passed in",
              "actual": "the parts add up to ninety-nine"}

    def briefs(name, description, link):
        man = _wp_manifest(description=description)
        man["bugs"] = [dict(report, id="BUG-1", status="open", taskId="P1.1")]
        task = man["phases"][0]["tasks"][0]
        task["bugId"] = link
        task[M._fr.WRITER_CLAIM_FIELD] = M._fr.claim_record(
            None, task, {"outcome": {"technical": "split evenly"}},
            _BF_START)[0]
        proj = os.path.join(root, name)
        os.makedirs(os.path.join(proj, ".claude"))
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
        mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(man, fh)
        got = {}
        for role in ("writer", "reviewer"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(out):
                M.main([mpath, "brief", "P1.1", "--role", role,
                        "--project", proj])
            try:
                with open(os.path.join(
                        proj, ".claude", "state", "briefs", "P1.1",
                        "20260101T000000Z.%s.md" % (role,)),
                        encoding="utf-8") as fh:
                    got[role] = fh.read()
            except OSError:
                got[role] = "NOT WRITTEN: " + out.getvalue()
        task["commit"] = "0" * 40
        parts = M.phase_brief_parts(man, man["phases"][0],
                                    M._brief_context(mpath, proj))
        got["phase"] = "\n".join(parts["units"][0][1])
        return got

    def task_section(text):
        return text.partition("## Task\n")[2].partition(
            "## Claim under review")[0]

    got = briefs("linked", "", "BUG-1")
    parts = {"writer": got["writer"].partition("Files the task declares:")[0],
             "reviewer": task_section(got["reviewer"]),
             "phase": task_section(got["phase"])}
    for role in ("writer", "reviewer", "phase"):
        check("lr-%s the %s brief of a task with no description carries the "
              "linked bug's report verbatim, labelled with the bug: %r"
              % (role, role, parts[role][:400]),
              "bug BUG-1" in parts[role]
              and "records no description" not in parts[role]
              and all(v in parts[role] for v in report.values()))
    own = briefs("own", "Own words for the task.", "BUG-1")
    check("lr-own a task with its own description is given that and nothing "
          "of the linked bug",
          all("Own words for the task." in own[r]
              and report["repro"] not in own[r] and "bug BUG-1" not in own[r]
              for r in ("writer", "reviewer", "phase")))
    lost = briefs("lost", "", "BUG-9")
    check("lr-lost a link naming no bug says no description is recorded and "
          "names the link, in all three briefs",
          all("records no description" in lost[r] and "BUG-9" in lost[r]
              for r in ("writer", "reviewer", "phase")))
    shutil.rmtree(root, ignore_errors=True)


def _writer_agreement_cases(check):
    """(wa) The writer's brief and the recorded task gate name the same
    entries as left to the phase gate: both ask `_config_rules`'
    `phase_gate_only_split`, so an entry the setting names is left out by
    both when the phase gate holds it and run by both when it does not. The
    recorder's side is its own `phase_gate_only_plan`, asked of the same plan,
    never a copy of the rule written here."""
    rtg = _loader.load_script("run-test-gate.py", modname="rtg_for_agreement")
    recorder = getattr(rtg, "phase_gate_only_plan", None)
    seen = {}
    for label, phase_gate in (
            ("held", None),
            ("unheld", ["selftests", "lint", "report", "verifysh"])):
        man = _wp_manifest()
        phase = man["phases"][0]
        if phase_gate is not None:
            phase["testGate"] = phase_gate
        task = phase["tasks"][0]
        lines = M.compose_writer_prompt(man, phase, task,
                                        phase_gate_only=_WP_LEFT)
        said = [ln for ln in lines if ln.startswith("Do not run")]
        brief_left = [c for c in _WP_BROWSER if said and c in said[0]]
        items = _ws_items(lines)
        steps = _evio.resolved_commands(man, task["tests"]["gate"])
        got = (recorder(steps, _evio.resolved_commands(man, phase["testGate"]),
                        _WP_LEFT) if recorder is not None else None)
        run_left = (None if got is None else
                    [c for n, c in steps if n in [e["name"] for e in got["left"]]])
        seen[label] = (brief_left, run_left, items)
    held_brief, held_run, _items = seen["held"]
    check("wa1 with the phase gate holding both browser checks, the brief leaves "
          "out exactly the entries the recorded run leaves out: brief=%r run=%r"
          % (held_brief, held_run),
          held_brief == _WP_BROWSER and held_run == _WP_BROWSER)
    free_brief, free_run, free_items = seen["unheld"]
    check("wa2 with the phase gate holding neither, neither side leaves them "
          "out: the brief lists both to run, each saying it would otherwise run "
          "nowhere, and the run leaves nothing out: brief=%r run=%r items=%r"
          % (free_brief, free_run, free_items),
          free_brief == [] and free_run == []
          and all(any(ln.startswith("- %s" % (c,)) and "runs nowhere" in ln
                      for ln in free_items) for c in _WP_BROWSER))


def _ws_items(lines):
    """The bullet lines under 'Before you finish', in order."""
    at = lines.index("Before you finish, check that everything passes:")
    items = []
    for ln in lines[at + 1:]:
        if not ln.startswith("- "):
            break
        items.append(ln)
    return items


def _ws_compose(manifest, slow, left=_WP_LEFT):
    """`(True, lines)` or `(False, "TypeError: ...")`, so a composition that
    does not take `slow` is each case's failure rather than the block's."""
    phase = manifest["phases"][0]
    return _harness.attempt(M.compose_writer_prompt, manifest, phase,
                            phase["tasks"][0], phase_gate_only=left, slow=slow)


def _writer_slow_cases(check):
    """(ws) A gate step whose recorded mean outlives the Bash tool's foreground
    bound is left to the drive's gate, named once with the mean and the count
    it was taken over; a step under the bound, or with no measured run, stays
    in the writer's list."""
    sweep = "python3 tools/sweep-selftests.py"
    lint = "ruff check plugins/audit tools && vermin -t=3.8- --no-tips plugins/audit"
    report = ("python3 plugins/audit/scripts/report/render-report.py "
              "docs/audit/audit-plan.json --out-dir /tmp/audit-report")
    man = _wp_manifest()
    readings = (("selftests", 400000, 3), ("lint", 2000, 5), ("report", None, 0))
    ok, lines = _ws_compose(man, readings)
    lines = lines if ok else []
    items = _ws_items(lines) if ok else []
    left_lines = [ln for ln in lines if ln.startswith("Do not run")]
    narrowed = "- %s tests/test_refund.py " % (sweep,)
    check("ws1 a step measured above the bound is not under 'Before you finish' "
          "- only its runner handed the task's suite is - and is named once, on "
          "the line leaving it to the phase gate, with its mean and its run "
          "count: items=%r left=%r" % (items, left_lines),
          ok and ("- %s" % (sweep,)) not in items
          and [i for i in items if sweep in i]
          == [i for i in items if i.startswith(narrowed)]
          and len([i for i in items if sweep in i]) == 1
          and "\n".join(left_lines).count(sweep) == 1
          and len(left_lines) == 1 and sweep in left_lines[0]
          and "400 s" in left_lines[0] and "3 runs" in left_lines[0]
          and left_lines[0].endswith(": left to the phase gate."))
    check("ws2 a step measured under the bound stays, its line unchanged: %r"
          % (items,),
          ok and ("- %s" % (lint,)) in items
          and not [ln for ln in left_lines if lint in ln])
    report_items = [i for i in items if i.startswith("- %s" % (report,))]
    check("ws3 an unmeasured step stays, and its line says it is unmeasured: %r"
          % (report_items,),
          ok and len(report_items) == 1 and "unmeasured" in report_items[0]
          and not [ln for ln in left_lines if report in ln])
    # The browser command is already left to the phase gate by the project's key;
    # measured slow too, it is still one name on the one line.
    both = readings + (("shots", 300000, 2),)
    ok5, lines5 = _ws_compose(man, both)
    text5 = "\n".join(lines5) if ok5 else ""
    left5 = [ln for ln in (lines5 if ok5 else []) if ln.startswith("Do not run")]
    check("ws5 a slow step the project also leaves to the phase gate is named "
          "once: count=%d left=%r" % (text5.count(_WP_BROWSER[0]), left5),
          ok5 and text5.count(_WP_BROWSER[0]) == 1 and len(left5) == 1
          and _WP_BROWSER[0] in left5[0] and left5[0].count(sweep) == 1)
    bound_line = M.foreground_bound_line()
    check("ws1b ...and the bound is stated once, on the line after: %r"
          % ([ln for ln in lines if "foreground" in ln],),
          ok and lines.count(bound_line) == 1
          and lines.index(bound_line) == lines.index(left_lines[0]) + 1
          and "120 s" in bound_line)
    # THE ALLOW TWIN of ws1: the over-fire mutation (every measured step left
    # out, or the bound read as at-or-past) leaves the sweep out here.
    at_bound = (("selftests", _evio.FOREGROUND_BOUND_MS, 4), ("lint", 2000, 5))
    ok7, lines7 = _ws_compose(man, at_bound)
    ok0, lines0 = _ws_compose(man, ())
    check("ws7 a step measured AT the bound is not past it and stays; with no "
          "step past it there is no bound line and the leftover line is the "
          "one with no reading: %r" % (_ws_items(lines7) if ok7 else lines7,),
          ok7 and ok0 and ("- %s" % (sweep,)) in _ws_items(lines7)
          and bound_line not in lines7
          and [ln for ln in lines7 if ln.startswith("Do not run")]
          == [ln for ln in lines0 if ln.startswith("Do not run")])
    ok6, lines6 = _ws_compose(man, ())
    check("ws6 slow=() leaves wpb1's bytes unchanged - the composition with no "
          "reading is the one wpb1 holds to the baseline: ok=%r" % (ok6,),
          ok6 and "\n".join(lines6) + "\n" == _wp_text(man))
    _writer_own_suite_cases(check)

    # --- through `brief --role writer`, reading the project's evidence ledger
    root = _harness.fixture_root("audit-lookup-ws-")
    try:
        proj = os.path.join(root, "proj")
        os.makedirs(os.path.join(proj, ".claude"))
        with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json",
                       "executor": {"phaseGateOnly": list(_WP_LEFT)}}, fh)
        mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.join(proj, "docs", "audit", "evidence"))
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(man, fh)
        # One measured run of the sweep, and one of lint under the bound.
        with open(os.path.join(proj, "docs", "audit", "evidence",
                               "2026-10.fixture.jsonl"), "w",
                  encoding="utf-8", newline="") as fh:
            fh.write(json.dumps({
                "v": 1, "runId": "run-ws", "ts": "2026-10-01T00:00:00Z",
                "scope": "task", "taskId": "P1.0", "status": "passed",
                "failed": [], "observations": {"ranTotal": 2},
                "steps": [{"name": "selftests", "exit": 0, "durationMs": 400000},
                          {"name": "lint", "exit": 0, "durationMs": 2000}]})
                + "\n")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = M.main([mpath, "brief", "P1.1", "--role", "writer",
                               "--project", proj])
            except SystemExit as exc:
                code = exc.code
        written = os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                               "20260101T000000Z.writer.md")
        try:
            with open(written, "r", encoding="utf-8", newline="") as fh:
                on_disk = fh.read().split("\n")
        except OSError:
            on_disk = []
        disk_left = [ln for ln in on_disk if ln.startswith("Do not run")]
        disk_items = _ws_items(on_disk) if on_disk else []
        # The brief is the driven prompt: no gate step is listed, so lint is
        # not, and the one suite line is the added suite alone.
        check("ws4 `brief --role writer` reads a ledger row's durationMs into the "
              "prompt: the sweep, measured once at 400 s, is left to the phase "
              "gate as a mean over 1 run, and the added suite is listed alone: "
              "code=%r left=%r items=%r" % (code, disk_left, disk_items),
              code == M.E_OK and len(disk_left) == 1
              and sweep in disk_left[0] and "400 s" in disk_left[0]
              and "1 run" in disk_left[0] and "1 runs" not in disk_left[0]
              and ("- %s" % (sweep,)) not in disk_items
              and [i for i in disk_items if sweep in i]
              == ["- %s tests/test_refund.py" % (sweep,)]
              and ("- %s" % (lint,)) not in disk_items)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _writer_own_suite_cases(check):
    """(ws) A slow gate step that names the task's own suites is left to the
    phase gate, and the writer is still told to run those suites through the
    same runner; a gate with no command the writer can run says that, never
    that no command is declared."""
    narrowed = "python3 tools/sweep-selftests.py tests/test_refund.py"
    whole = narrowed + " tests/test_other.py tools/_suite.py"
    only = _wp_manifest(gate=(whole,))
    ok, lines = _ws_compose(only, ((whole, 400000, 3),))
    lines = lines if ok else []
    items = _ws_items(lines) if ok else []
    left = [ln for ln in lines if ln.startswith("Do not run")]
    check("ws8 a task whose only gate step is slow is still told to run the "
          "suite its tests.add names, through that step's own runner and with "
          "the other suites cut, and is never told no command is declared: "
          "items=%r left=%r" % (items, left),
          ok and len(items) == 1 and items[0].startswith("- %s" % (narrowed,))
          and items[0].count("tests/test_refund.py") == 1
          and "tests/test_other.py" not in items[0]
          and "tools/_suite.py" not in items[0]
          and "none declared" not in "\n".join(lines)
          and len(left) == 1 and whole in left[0])
    keyed = _wp_manifest(gate=("selftests",))
    del keyed["meta"]["buildCommands"]["onesuite"]
    ok9, lines9 = _ws_compose(keyed, (("selftests", 400000, 3),))
    lines9 = lines9 if ok9 else []
    items9 = _ws_items(lines9) if ok9 else []
    check("ws9 a gate whose every step is slow and names no suite of the task "
          "says no command is left to run in the foreground - a declared "
          "command is never 'none declared'; the suite the plan never spells "
          "the sweep with is named after it, with the reason: items=%r"
          % (items9,),
          ok9 and len(items9) == 2 and "none declared" not in items9[0]
          and "phase gate" in items9[0]
          and items9[1].startswith("- tests/test_refund.py: ")
          and "none declared" not in "\n".join(lines9))
    # THE OVER-FIRE TWIN of ws9: a task with no gate entry at all still reads
    # 'none declared', since nothing is declared.
    bare = _wp_manifest(gate=())
    ok10, lines10 = _ws_compose(bare, ())
    check("ws10 a task declaring no gate command still reads 'none declared': %r"
          % (_ws_items(lines10) if ok10 else lines10,),
          ok10 and _ws_items(lines10)[:1] == ["- none declared"])
    _writer_suite_coverage_cases(check)


def _ws_suites_manifest(gate, suites=("tests/test_refund.py",), known=()):
    """The writer fixture with `gate` and one tests.add entry per suite, every
    suite among the files the task declares; `known` is the gate of a second,
    finished task - where the plan spells a runner given a suite path."""
    man = _wp_manifest(gate=gate,
                       add=tuple("%s: the case" % (s,) for s in suites))
    task = man["phases"][0]["tasks"][0]
    task["files"] = ["src/refund.py"] + list(suites)
    if known:
        man["phases"][0]["tasks"].append(
            {"id": "P1.0", "title": "An earlier task", "status": "done",
             "files": ["tests/test_other.py"],
             "tests": {"mode": "regression", "add": [], "gate": list(known)}})
    return man


def _ws_naming(items, suite):
    """The bullets under 'Before you finish' naming `suite` as a word."""
    return [i for i in items if suite in i.replace("`", " ").split()
            or (suite + ":") in i.split()]


def _writer_suite_coverage_cases(check):
    """(ws) Every suite the task's tests.add names is run by a command the
    writer is told to run, or is named with the reason no command could be
    given for it - whatever the gate's slow steps are spelled as."""
    sweep = "python3 tools/sweep-selftests.py"
    refund, split = "tests/test_refund.py", "tests/test_split.py"
    # A whole-tree sweep, slow, as the gate's only test step: it names no suite
    # of the task, and its runner takes suite paths.
    spelled = ("%s tests/test_other.py" % (sweep,),)
    man = _ws_suites_manifest(("selftests", "lint"), known=spelled)
    ok, lines = _ws_compose(man, (("selftests", 400000, 3), ("lint", 2000, 5)))
    items = _ws_items(lines) if ok else []
    left = [ln for ln in (lines if ok else []) if ln.startswith("Do not run")]
    named = _ws_naming(items, refund)
    check("ws12 a slow whole-tree sweep naming no suite of the task is left to "
          "the phase gate, and the writer is told to run the task's suite "
          "through that runner: items=%r left=%r" % (items, left),
          ok and len(named) == 1
          and named[0].startswith("- %s %s" % (sweep, refund))
          and len(left) == 1 and sweep in left[0])
    # THE OVER-FIRE TWIN: a fast step already naming the suite adds no line.
    narrowed = "%s %s" % (sweep, refund)
    man13 = _ws_suites_manifest(("selftests", narrowed))
    ok13, lines13 = _ws_compose(man13, (("selftests", 400000, 3),
                                        (narrowed, 2000, 4)))
    items13 = _ws_items(lines13) if ok13 else []
    check("ws13 a fast step already naming the suite is the one line naming "
          "it - no second line is derived: items=%r" % (items13,),
          ok13 and len(_ws_naming(items13, refund)) == 1
          and _ws_naming(items13, refund)[0].startswith("- %s" % (narrowed,)))
    # Two slow path-taking steps, two suites: each suite on one line, no line
    # twice.
    pytest = "python3 -m pytest -q"
    man14 = _ws_suites_manifest(("selftests", pytest), (refund, split),
                                known=spelled)
    ok14, lines14 = _ws_compose(man14, (("selftests", 400000, 3),
                                        (pytest, 300000, 2)))
    items14 = _ws_items(lines14) if ok14 else []
    check("ws14 two slow steps and two suites: each suite is named by exactly "
          "one line, and no line repeats: items=%r" % (items14,),
          ok14 and len(_ws_naming(items14, refund)) == 1
          and len(_ws_naming(items14, split)) == 1
          and len(set(items14)) == len(items14)
          and "none declared" not in "\n".join(lines14))
    # A compound slow step: no suite can be handed to it, and the suite is
    # named with that reason.
    compound = "ruff check src && %s" % (sweep,)
    man15 = _ws_suites_manifest((compound,), known=spelled)
    ok15, lines15 = _ws_compose(man15, ((compound, 400000, 3),))
    items15 = _ws_items(lines15) if ok15 else []
    named15 = _ws_naming(items15, refund)
    check("ws15 a compound slow step yields a line naming the suite with the "
          "reason no command was derived, never silence: items=%r" % (items15,),
          ok15 and len(named15) == 1 and "compound" in named15[0]
          and not named15[0].startswith("- %s" % (sweep,)))
    # A slow step whose runner is not known to take suite paths.
    script = "./scripts/verify.sh --fast"
    man16 = _ws_suites_manifest(("verifysh",))
    ok16, lines16 = _ws_compose(man16, (("verifysh", 400000, 3),))
    items16 = _ws_items(lines16) if ok16 else []
    named16 = _ws_naming(items16, refund)
    check("ws16 a slow step whose runner is not known to take suite paths "
          "yields a line naming the suite and saying so: items=%r" % (items16,),
          ok16 and len(named16) == 1 and "suite path" in named16[0]
          and script not in named16[0].split(": ", 1)[0])
    # THE ALLOW CASE: the cut of a slow step naming the suite is unchanged.
    whole = "%s %s tests/test_other.py" % (sweep, refund)
    man17 = _ws_suites_manifest((whole,))
    ok17, lines17 = _ws_compose(man17, ((whole, 400000, 3),))
    items17 = _ws_items(lines17) if ok17 else []
    check("ws17 a slow step that names the suite is still cut to it, one line, "
          "nothing appended: items=%r" % (items17,),
          ok17 and len(items17) == 1
          and items17[0].startswith("- %s" % (narrowed,))
          and items17[0].count("tests/test_refund.py") == 1
          and "test_other" not in items17[0])
    # THE OVER-FIRE TWIN of ws12: an interpreter running a script with no path
    # is not, by that shape alone, a runner that takes suites - the plan must
    # spell that runner given one. Another runner spelled so is not evidence.
    measure = "python3 tools/measure-context.py --gate"
    man19 = _ws_suites_manifest((measure,), known=spelled)
    ok19, lines19 = _ws_compose(man19, ((measure, 400000, 3),))
    items19 = _ws_items(lines19) if ok19 else []
    named19 = _ws_naming(items19, refund)
    check("ws19 a slow script run the plan never spells with a suite path is "
          "not handed the suite; the suite is named with that reason: %r"
          % (items19,),
          ok19 and len(named19) == 1 and "suite path" in named19[0]
          and not [i for i in items19 if i.startswith("- %s" % (measure,))])
    # A plan that never spells the sweep with a suite: the whole-tree sweep
    # stays listed as declared, and the suite is named beside it, since
    # nothing says the sweep runs it.
    bare_plan = _ws_suites_manifest(("selftests",))
    del bare_plan["meta"]["buildCommands"]["onesuite"]
    ok20, lines20 = _ws_compose(bare_plan, ())
    items20 = _ws_items(lines20) if ok20 else []
    named20 = _ws_naming(items20, refund)
    check("ws20 with no spelling of the sweep handed a suite, the listed "
          "whole-tree sweep is not read as running the suite: it stays as "
          "declared and the suite is named with the reason: %r" % (items20,),
          ok20 and items20[:1] == ["- %s" % (sweep,)]
          and len(named20) == 1 and "suite path" in named20[0])
    _writer_suite_reading_cases(check)
    _writer_suite_invariant_cases(check)


def _ws_run(manifest, slow):
    """`(items, ok)`: the bullets under 'Before you finish' for `manifest`."""
    ok, lines = _ws_compose(manifest, slow)
    return (_ws_items(lines) if ok else []), ok


def _writer_suite_reading_cases(check):
    """(ws) A suite counts as run only by a command that really runs it, is
    handed only to a runner the plan hands that kind of suite, and a derived
    command keeps the step's own words as written."""
    sweep = "python3 tools/sweep-selftests.py"
    refund = "tests/test_refund.py"
    on_pytest = ("python3 -m pytest tests/test_other.py",)
    # A filtered run names no path, so it used to read as a whole run.
    filtered = {}
    for step in ("python3 -m pytest -k smoke", "python3 -m pytest --lf"):
        items, ok = _ws_run(_ws_suites_manifest((step,), known=on_pytest),
                            ((step, 2000, 3),))
        filtered[step] = (ok, _ws_naming(items, refund))
    check("ws21 a fast listed command selecting cases (-k, --lf) is not a whole "
          "run: the suite is still named by exactly one bullet, and that bullet "
          "is not the filtered run handed the suite: %r" % (filtered,),
          all(ok and len(named) == 1 and " -k " not in named[0]
              and "--lf" not in named[0] for ok, named in filtered.values()))
    # THE OVER-FIRE TWIN: a whole run with only output options really runs the
    # suite, so nothing is added; reading every run as partial turns this red.
    whole = "python3 -m pytest -q"
    items22, ok22 = _ws_run(_ws_suites_manifest((whole,), known=on_pytest),
                            ((whole, 2000, 3),))
    check("ws22 a fast whole run of a runner the plan hands the suite's kind is "
          "the one line - no command is derived beside it: %r" % (items22,),
          ok22 and items22 == ["- %s" % (whole,)])
    # The plan hands the sweep only .py suites.
    ui = "tests/ui.test.js"
    items23, ok23 = _ws_run(_ws_suites_manifest(("selftests",), (refund, ui)),
                            (("selftests", 400000, 3),))
    named23 = _ws_naming(items23, ui)
    check("ws23 a .js suite is never handed to a runner the plan only hands .py "
          "suites: it is named on a reason line, and the .py suite is still "
          "given to the sweep: %r" % (items23,),
          ok23 and len(named23) == 1
          and named23[0].startswith("- %s: " % (ui,))
          and "suite path" in named23[0]
          and [i for i in items23 if i.startswith("- %s %s" % (sweep, refund))]
          and not [i for i in items23 if i.startswith("- python3") and ui in i])
    # The only spelling of the sweep with a suite is the phase's own testGate.
    inherit = _ws_suites_manifest(())
    del inherit["meta"]["buildCommands"]["onesuite"]
    phase_step = "%s tests/test_other.py" % (sweep,)
    inherit["phases"][0]["testGate"] = [phase_step]
    items24, ok24 = _ws_run(inherit, ((phase_step, 400000, 3),))
    named24 = _ws_naming(items24, refund)
    check("ws24 a task inheriting a phase testGate that spells the sweep with a "
          "suite gets a derived command, never a reason saying no runner is "
          "known: %r" % (items24,),
          ok24 and len(named24) == 1
          and named24[0].startswith("- %s %s" % (sweep, refund)))
    # Shell words the derivation must not quote into literals.
    tilde = "python3 ~/tools/sweep-selftests.py tests/test_other.py"
    items25, ok25 = _ws_run(_ws_suites_manifest((tilde,)),
                            ((tilde, 400000, 3),))
    named25 = _ws_naming(items25, refund)
    check("ws25 a derived command for a step spelled with ~ keeps that word "
          "unquoted: items=%r" % (items25,),
          ok25 and len(named25) == 1
          and named25[0].startswith(
              "- python3 ~/tools/sweep-selftests.py %s" % (refund,)))
    only = "%s --only=tests/test_other.py" % (sweep,)
    items26, ok26 = _ws_run(_ws_suites_manifest((only,), known=(phase_step,)),
                            ((only, 400000, 3),))
    check("ws26 a --only=<suite> word is a flag: no derived command replaces "
          "it with the suite: items=%r" % (items26,),
          ok26 and len(_ws_naming(items26, refund)) == 1
          and not [i for i in items26
                   if i.startswith("- %s %s" % (sweep, refund))])
    # A fixture under tests/ reads as a suite by its directory, so it is the
    # kind of suite the plan hands no runner that keeps it off the sweep; one
    # outside every test directory is no suite at all and gets no line.
    fixture, rates = "tests/fixtures/x.json", "fixtures/rates.json"
    items27, ok27 = _ws_run(
        _ws_suites_manifest(("selftests",), (refund, fixture, rates)),
        (("selftests", 400000, 3),))
    check("ws27 a tests.add file that is no suite (a .json fixture) is not "
          "handed to a runner, one no reading takes for a suite is on no line, "
          "and the suite beside them is still given to the sweep: %r"
          % (items27,),
          ok27 and not [i for i in items27
                        if i.startswith("- python3") and fixture in i]
          and not [i for i in items27 if rates in i]
          and [i for i in items27 if i.startswith("- %s %s" % (sweep, refund))])
    _writer_spelling_cases(check)


def _writer_spelling_cases(check):
    """(ws) The runner spelling the plan records (`meta.phaseGate.derived.
    spelling`) is the plan saying how its runner takes suite paths, so the
    writer's brief reads it the way the gate's selector does."""
    runner = "python3 tools/sweep-selftests.py"
    spelled = "%s {paths}" % (runner,)
    one, ui = "tests/test_a.py", "tests/ui.test.js"

    def plan(gate, suites, spelling, bare=runner):
        man = _ws_suites_manifest(("bare",) if gate else (), suites)
        man["meta"]["buildCommands"] = {"bare": bare}
        if spelling is not None:
            man["meta"]["phaseGate"] = {"mode": "shadow",
                                        "derived": {"spelling": spelling}}
        return man

    # RED FIRST: the spelling is the only place the plan says the runner takes
    # a suite, and the gate step is the runner with no path.
    slow, fast = (("bare", 400000, 3),), (("bare", 2000, 3),)
    items28, ok28 = _ws_run(plan(True, (one,), spelled), slow)
    named28 = _ws_naming(items28, one)
    check("ws28 a recorded runner spelling taking {paths} makes the bare gate "
          "runner one that takes suite paths: the task's suite is handed to it "
          "as a command of its own, never the not-known sentence: %r"
          % (items28,),
          ok28 and len(named28) == 1
          and named28[0].startswith("- %s %s (" % (runner, one))
          and "known to take" not in "\n".join(items28))
    # A fast bare runner is a whole run of that runner, so it is the one line
    # and no command is added beside it.
    items29, ok29 = _ws_run(plan(True, (one,), spelled), fast)
    check("ws29 a fast bare gate step of a runner the spelling takes suites is "
          "a whole run: the one line, no second one: %r" % (items29,),
          ok29 and items29 == ["- %s" % (runner,)])
    # THE OVER-FIRE TWIN of ws28: with no spelling recorded nothing says the
    # bare runner takes a suite, so the suite is named with the reason.
    items30, ok30 = _ws_run(plan(True, (one,), None), slow)
    named30 = _ws_naming(items30, one)
    check("ws30 with no spelling recorded the bare runner is not handed the "
          "suite: it is named with the reason no command is known: %r"
          % (items30,),
          ok30 and len(named30) == 1 and "suite path" in named30[0]
          and not [i for i in items30 if i.startswith("- %s %s" % (runner, one))])
    # A spelling is a template for ANOTHER runner too: it says nothing about
    # a script it does not name.
    other = "python3 tools/y.py --gate"
    man31 = plan(True, (one,), spelled)
    man31["meta"]["buildCommands"]["bare"] = other
    items31, ok31 = _ws_run(man31, slow)
    check("ws31 a spelling of one runner does not hand a suite to another "
          "script: %r" % (items31,),
          ok31 and not [i for i in items31 if i.startswith("- %s" % (other,))
                        and one in i])
    # The spelling carries no kind: the kinds are the ones the runner's own
    # collection rule reads, so the .js suite is not handed to the sweep.
    items32, ok32 = _ws_run(plan(True, (one, ui), spelled), slow)
    named32 = _ws_naming(items32, ui)
    check("ws32 the spelling's slot does not widen the kinds the runner takes: "
          "the .py suite is handed to it, the .js suite is named with the "
          "reason and on no command: %r" % (items32,),
          ok32 and len(_ws_naming(items32, one)) == 1
          and _ws_naming(items32, one)[0].startswith("- %s %s" % (runner, one))
          and len(named32) == 1 and named32[0].startswith("- %s: " % (ui,))
          and not [i for i in items32 if i.startswith("- python3") and ui in i])
    # A spelling with no {paths} slot is the derivation's own refusal: it is
    # no basis here either.
    items33, ok33 = _ws_run(plan(True, (one,), runner), slow)
    check("ws33 a spelling carrying no {paths} slot is no basis: the suite is "
          "named with the reason, as when none is recorded: %r" % (items33,),
          ok33 and items33 == items30)
    # THIS REPOSITORY'S SPELLING, RED FIRST: a .mjs suite under a tools/ tree,
    # the sweep spelled with {paths}. The sweep refuses a path it does not
    # cover, so no command naming the suite may be offered, and no whole run of
    # the sweep counts the suite covered.
    mjs = "tools/ui-tests/calendar.test.mjs"
    for label, steps in (("slow", slow), ("fast", fast)):
        items34, ok34 = _ws_run(plan(True, (one, mjs), spelled), steps)
        named34 = _ws_naming(items34, mjs)
        check("ws34 (%s) a .mjs suite under a {paths} sweep spelling is no "
              "command's suite and not counted covered by the bare sweep: it "
              "is named once, with the reason, and the .py suite is not: %r"
              % (label, items34),
              ok34 and len(named34) == 1
              and named34[0].startswith("- %s: no command" % (mjs,))
              and "suite paths" in named34[0]
              and not [i for i in items34
                       if i.startswith("- python3") and mjs in i]
              and len(_ws_naming(items34, one)) <= 1)
    # THE KIND IS UNKNOWN: a runner whose collection rule this reading does not
    # know, spelled with {paths}, is handed no suite - not even a .py one.
    items35, ok35 = _ws_run(plan(True, (one,), "python3 tools/x.py {paths}",
                                 bare="python3 tools/x.py"), slow)
    named35 = _ws_naming(items35, one)
    check("ws35 a runner whose collection rule is not known, spelled with "
          "{paths}, is handed no suite: the suite is named with the reason, "
          "and the line says the kind is unknown: %r" % (items35,),
          ok35 and len(named35) == 1 and "kind" in named35[0]
          and not [i for i in items35
                   if i.startswith("- python3 tools/x.py %s" % (one,))])


def _writer_suite_invariant_cases(check):
    """(ws) The invariant over the composer: for every fixture task, every
    tests.add suite is on a bullet under 'Before you finish' - a command naming
    it, or a line naming it with a reason."""
    sweep = "python3 tools/sweep-selftests.py"
    suites = ("tests/test_refund.py", "tests/test_split.py")
    on_sweep = ("%s tests/test_other.py" % (sweep,),)
    on_pytest = ("python3 -m pytest tests/test_other.py",)
    fixtures = (
        ("slow sweep", ("selftests", "lint"),
         (("selftests", 400000, 3), ("lint", 2000, 5)), on_sweep),
        ("slow pytest", ("python3 -m pytest -q",),
         (("python3 -m pytest -q", 400000, 3),), on_pytest),
        ("fast filtered", ("python3 -m pytest -k smoke",),
         (("python3 -m pytest -k smoke", 2000, 3),), on_pytest),
        ("slow compound", ("ruff check src && %s" % (sweep,),),
         (("ruff check src && %s" % (sweep,), 400000, 3),), on_sweep),
        ("fast steps only", ("%s tests/test_refund.py" % (sweep,), "lint"),
         (("%s tests/test_refund.py" % (sweep,), 2000, 3), ("lint", 2000, 5)),
         ()),
        ("no gate", (), (), ()),
    )
    gaps, strays = [], []
    for name, gate, slow, known in fixtures:
        manifest = _ws_suites_manifest(gate, suites, known)
        ok, lines = _ws_compose(manifest, slow)
        if not ok:
            gaps.append((name, "raised", lines))
            continue
        items = _ws_items(lines)
        strays += [(name,) + s for s in _ws_unrendered(manifest, slow, lines)]
        for suite in suites:
            if len(_ws_naming(items, suite)) != 1:
                gaps.append((name, suite, _ws_naming(items, suite)))
    check("ws18 every tests.add suite of every fixture task (slow sweep, slow "
          "pytest, fast filtered, slow compound, fast steps only, no gate) is "
          "named by exactly "
          "one bullet under 'Before you finish': gaps=%r" % (gaps,),
          gaps == [])
    # A slow step naming exactly the task's suite: its own cut is the held
    # step, so a run line for it would be a command also left to the phase gate.
    exact = "%s tests/test_refund.py" % (sweep,)
    for mode in ("tdd", "regression"):
        manifest = _ws_suites_manifest((exact,))
        manifest["phases"][0]["tasks"][0]["tests"].update(
            mode=mode, expectRedFirst=mode == "tdd")
        ok, lines = _ws_compose(manifest, ((exact, 400000, 3),))
        strays += ([("slow exact " + mode,) + s for s in
                    _ws_unrendered(manifest, ((exact, 400000, 3),), lines)]
                   if ok else [("slow exact " + mode, "raised", lines)])
    check("ws40 every suite line of the writer prompt, over the same fixtures, "
          "is the rendering of suite_plan's entry for that suite, and no "
          "command is both a line to run and in the 'Do not run' sentence: %r"
          % (strays,), strays == [])


def _ws_unrendered(manifest, slow, lines, left=_WP_LEFT):
    """`[(what, line)]` for each way `lines`, the writer prompt for `manifest`,
    is not a rendering of `_suite_command.suite_plan`'s answer: a bullet that
    is neither a listed step nor an entry's rendering, a suite named on a
    bullet that is not its own entry's, and a run line whose command the "Do
    not run" sentence also names."""
    phase = manifest["phases"][0]
    plan = M._suites.suite_plan(manifest, phase, phase["tasks"][0], left, slow)
    steps = [s["command"] for s in plan["steps"] if s["held"] is None]
    held = [s["command"] for s in plan["steps"] if s["held"]]

    def shows(line, command):
        return line == "- %s" % (command,) or line.startswith("- %s (" % (command,))

    def rendering(e):
        if e["who"] == "writer":
            return ("- %s" % (e["command"],) if e["command"] in steps
                    else "- %s (%s)" % (e["command"], e["reason"]))
        return "- %s" % (e["reason"],) if e["who"] == "none" else None

    items = _ws_items(lines)
    out = [("a line twice", line) for i, line in enumerate(items) if line in items[:i]]
    for line in items:
        is_step = any(shows(line, c) for c in steps)
        mine = [e for e in plan["entries"] if e["suite"] in line.replace(":", " ").split()]
        if not is_step and line not in [rendering(e) for e in plan["entries"]] \
                and line not in ("- " + M.NOTHING_IN_FOREGROUND, "- none declared"):
            out.append(("a line no entry renders", line))
        if not is_step and [e for e in mine if rendering(e) != line]:
            out.append(("a suite on another entry's line", line))
        if any(shows(line, c) for c in held):
            out.append(("run and do-not-run", line))
    return out


_DI_FILES = {
    "src/refund.py": "def split_refund(total, lines):\n    return total\n",
    "tests/test_refund.py": "import refund\n",
    "tools/check.sh": "python3 src/refund.py --check\n",
    "src/app.py": "print(split_refund(9, 3))\n",
}
_DI_ASK = "still correct"


def _di_project(root, name, manifest, files):
    """A git checkout holding the plan and `files`, all tracked - the plan too,
    so a scan that read the plan's own fileIndex as a dependant is visible."""
    proj = os.path.join(root, name)
    os.makedirs(os.path.join(proj, ".claude"))
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)
    for rel, text in files.items():
        path = os.path.join(proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    _harness.git(proj, "init", "-q")
    _harness.git(proj, "add", "-A")
    _harness.git(proj, "commit", "-q", "-m", "fixture")
    return proj, mpath


def _di_brief(proj, mpath, role, extra=()):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = M.main([mpath, "brief", "P1.1", "--role", role,
                           "--project", proj] + list(extra))
        except SystemExit as exc:
            code = exc.code
    name = {"writer": "writer", "executor": "executor",
            "reviewer": "reviewer"}[role]
    path = os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                        "20260101T000000Z.%s.md" % name)
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return code, fh.read()
    except OSError:
        return code, ""


def _di_section(text):
    """The `Who depends on this` section's lines, heading excluded - `None`
    when the heading is absent, so an absent section and an empty one differ."""
    lines = text.split("\n")
    # The briefs title it as a `##` heading, the writer's prose prompt as a
    # `Files the task declares:`-style line.
    heads = [i for i, ln in enumerate(lines)
             if ln.lstrip("#").strip().rstrip(":") == "Who depends on this"]
    if len(heads) != 1:
        return None
    body = []
    for ln in lines[heads[0] + 1:]:
        if ln.startswith("#") or (body and not ln.strip()):
            break
        if ln.strip():
            body.append(ln)
    return body


def _dependants_cases(check):
    """The executor's brief, the writer's prompt and the reviewer's brief name
    who depends on the task's files, and the first two ask for an answer per
    dependant."""
    root = _harness.fixture_root("audit-lookup-di-")
    proj, mpath = _di_project(root, "di", _bf_manifest(), _DI_FILES)
    code, text = _di_brief(proj, mpath, "executor")

    wcode, wtext = _di_brief(proj, mpath, "writer")
    wbody = _di_section(wtext) or []
    check("di3 the writer prompt carries the same dependant list and the same "
          "one-line ask: code=%r %r" % (wcode, wbody),
          wcode == M.E_OK and _di_section(wtext) is not None
          and "tools/check.sh" in "\n".join(wbody)
          and "src/app.py" in "\n".join(wbody)
          and sum(1 for ln in wbody if _DI_ASK in ln) == 1)

    rpath = os.path.join(proj, "docs", "audit", "evidence", "returns", "P1.1",
                         "20260101T000000Z.executor.json")
    os.makedirs(os.path.dirname(rpath))
    with open(rpath, "w", encoding="utf-8", newline="") as fh:
        fh.write(_BF_EXEC)
    rcode, rtext = _di_brief(proj, mpath, "reviewer")
    rbody = _di_section(rtext) or []
    check("di4 the reviewer brief carries the same list, so the review can "
          "check each answer, and asks the reviewer to check them rather than "
          "to give them: code=%r %r" % (rcode, rbody),
          rcode == M.E_OK and _di_section(rtext) is not None
          and "tools/check.sh" in "\n".join(rbody)
          and any("check" in ln.lower() and "answer" in ln for ln in rbody))
    wlisted = [ln for ln in wbody if ln.startswith(("- ", "  "))]
    rlisted = [ln for ln in rbody if ln.startswith(("- ", "  "))]
    check("di5 the writer prompt and the per-task reviewer brief render the same "
          "dependants lines for one task - one bounded block read by both, only "
          "the closing ask differs: %r %r" % (wlisted, rlisted),
          wcode == M.E_OK and rcode == M.E_OK and len(wlisted) >= 2
          and wlisted == rlisted
          and not any(M.DEPENDANTS_CHECK in ln for ln in wlisted + rlisted))

    alone = _bf_manifest()
    proj_n, mpath_n = _di_project(root, "di-none", alone, {
        "src/refund.py": "X = 1\n", "tests/test_refund.py": "Y = 2\n"})
    ncode, ntext = _di_brief(proj_n, mpath_n, "executor")
    wn_code, wn_text = _di_brief(proj_n, mpath_n, "writer")

    # A task declaring more files than the brief's budget scans.
    many = _bf_manifest()
    count = 30
    pages = ["docs/p%02d.md" % n for n in range(count)]
    many_task = many["phases"][0]["tasks"][0]
    many_task["files"] = pages
    many_task["description"] = "Rewrite the last page, p29.md, first."
    page_files = dict((p, "page\n") for p in pages)
    page_files.update(dict(("refs/r%02d.txt" % n, "see p%02d.md\n" % n)
                           for n in range(count)))
    proj_m, mpath_m = _di_project(root, "di-many", many, page_files)
    mcode, mtext = _di_brief(proj_m, mpath_m, "executor")
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            pass
        except SystemExit:
            pass
    _harness.remove_tree(root)


# Each heading's line is its index in this list plus one. Matching headings:
# the path in a span, a bare basename span beside another path, the path in
# plain text. Not matching: the same basename under another directory, a
# heading-shaped line inside a fence, a longer name sharing the prefix.
_GD_GUIDE = [
    "# Guide",                                   # 1
    "",                                          # 2
    "## Refunds",                                # 3
    "",                                          # 4
    "### `src/refund.py`",                       # 5  match
    "",                                          # 6
    "Splits a refund.",                          # 7
    "",                                          # 8
    "### `lib/refund.py`",                       # 9  other directory
    "",                                          # 10
    "```sh",                                     # 11
    "# `src/refund.py` is a comment in a fence",  # 12 not a heading
    "```",                                       # 13
    "",                                          # 14
    "### `src/refund.pyc`",                      # 15 longer name
    "",                                          # 16
    "### `src/ledger.py`, `refund.py`",          # 17 match, bare basename
    "",                                          # 18
    "### Notes on src/refund.py",                # 19 match, plain text
    "",                                          # 20
]
_GD_README = ["# Readme", "", "## `tests/test_refund.py`", ""]
_GD_GENERIC = [
    "# Guide",                                   # 1
    "",                                          # 2
    "## Adding tests",                           # 3  a word, not the directory
    "",                                          # 4
    "### `tests/`",                              # 5  match, the directory
    "",                                          # 6
    "### `README.md`",                           # 7  two tracked files share it
    "",                                          # 8
    "### `docs/README.md`",                      # 9  match, the path in full
    "",                                          # 10
    "### `tests/test_refund.py`",                # 11 another file's path
    "",                                          # 12
]
_GD_TITLE = "Where your files are documented"


def _gd_section(text):
    """The `Where your files are documented` section's lines, heading
    excluded - `None` when the heading is absent or repeated."""
    lines = text.split("\n")
    heads = [i for i, ln in enumerate(lines)
             if ln.startswith("## ") and ln[3:].strip() == _GD_TITLE]
    if len(heads) != 1:
        return None
    body = []
    for ln in lines[heads[0] + 1:]:
        if ln.startswith("## "):
            break
        if ln.strip():
            body.append(ln)
    return body


def _guide_section_cases(check):
    """The executor's brief names, per declared file, each heading of a
    tracked Markdown document that names it, and whether that document is in
    the task's files - the doc section being the edit an executor most often
    makes outside its scope."""
    root = _harness.fixture_root("audit-lookup-gd-")
    files = dict(_DI_FILES)
    files["docs/GUIDE.md"] = "\n".join(_GD_GUIDE)
    files["README.md"] = "\n".join(_GD_README)
    proj, mpath = _di_project(root, "gd", _bf_manifest(), files)
    code, text = _di_brief(proj, mpath, "executor")

    declared = _bf_manifest()
    declared["phases"][0]["tasks"][0]["files"].append("docs/GUIDE.md")
    proj_d, mpath_d = _di_project(root, "gd-declared", declared, files)
    dcode, dtext = _di_brief(proj_d, mpath_d, "executor")

    both = _bf_manifest()
    both["phases"][0]["tasks"][0]["files"] += ["docs/GUIDE.md", "README.md"]
    proj_b, mpath_b = _di_project(root, "gd-both", both, files)
    bcode, btext = _di_brief(proj_b, mpath_b, "executor")

    proj_n, mpath_n = _di_project(root, "gd-none", _bf_manifest(), _DI_FILES)
    ncode, ntext = _di_brief(proj_n, mpath_n, "executor")

    # A HEADING COUNTS WHERE IT NAMES THE MODULE. A basename two tracked files
    # share, and a directory's last component, are ordinary words in a heading:
    # matched alone they would list a row per heading of every document.
    generic = _bf_manifest()
    generic["phases"][0]["tasks"][0]["files"] = ["docs/README.md", "tests"]
    generic["fileIndex"] = {"docs/README.md": ["P1.1"], "tests": ["P1.1"]}
    g_files = dict(_DI_FILES)
    g_files["README.md"] = "# Readme\n"
    g_files["docs/README.md"] = "# Docs\n"
    g_files["docs/GUIDE.md"] = "\n".join(_GD_GENERIC)
    proj_g, mpath_g = _di_project(root, "gd-generic", generic, g_files)
    gcode, gtext = _di_brief(proj_g, mpath_g, "executor")

    shared = dict(files)
    shared["lib/refund.py"] = "def other():\n    return 0\n"
    proj_s, mpath_s = _di_project(root, "gd-shared", _bf_manifest(), shared)
    scode, stext = _di_brief(proj_s, mpath_s, "executor")

    def broken(argv, cwd):
        return 128, "", "fatal: not a git repository\n"

    def quiet(argv, cwd):
        return 1, "", ""

    failed = M.documented_rows(proj, ["src/refund.py"], git=broken)
    empty = M.documented_rows(proj, ["src/refund.py"], git=quiet)
    check("gd8 a `git grep` that fails is an error, never an empty answer; "
          "git's own 'nothing matched' exit is the empty one: %r / %r"
          % (failed, empty),
          failed == (None, "fatal: not a git repository")
          and empty == ([], None))

    def unlisted(argv, cwd):
        if argv[:1] == ["ls-files"]:
            return 128, "", "fatal: index file corrupt\n"
        return M._impact.run_git(argv, cwd)

    no_list = M.documented_rows(proj, ["src/refund.py"], git=unlisted)
    check("gd11 documents found but the tracked files unlisted is an error "
          "naming git's reason, never rows matched without knowing which "
          "basenames are shared: %r" % (no_list,),
          no_list == (None, "fatal: index file corrupt"))
    _harness.remove_tree(root)


def _tree_unknown_said(lookup):
    """`(said, refused, twins, words)` - what a task whose tree is not known
    prints for each cause, run through `lookup` as it stands (the path rules
    `_worktrees.native_spelling` reads are the caller's to set): the two lines
    by cause, each cause's text, and the drive's own sentence for the trees
    carrying one key."""
    real = lookup._worktrees.task_trees
    ctx, phase, task = ({"gitRoot": "/nowhere", "config": None}, {"id": "P1"},
                        {"id": "P1.1"})
    dup = [{"key": "P1.1", "path": "/one", "chosen": None},
           {"key": "P1.1", "path": "/two", "chosen": None},
           {"key": "P1.2", "path": "/three", "chosen": None}]
    answers = {
        "refused": {"trees": None, "duplicates": None, "basis": "git",
                    "error": "git worktree list exited 128"},
        "twins": {"trees": {}, "duplicates": dup, "error": None, "basis": "git"}}
    said = {}
    real_in = lookup._worktrees.in_a_repository
    lookup._worktrees.in_a_repository = lambda root: True
    try:
        for name, answer in sorted(answers.items()):
            lookup._worktrees.task_trees = lambda *a, **k: answer
            said[name] = lookup.wave_tree_lines(ctx, phase, task)
    finally:
        lookup._worktrees.task_trees = real
        lookup._worktrees.in_a_repository = real_in
    refused, twins = (" ".join(said[k]) for k in ("refused", "twins"))
    words = lookup._worktrees.unresolved_trees_words(
        "/nowhere", None, [d for d in dup if d["key"] == "P1.1"])
    return said, refused, twins, words


def _tree_unknown_cases(check):
    """(tu) A task whose tree is not known says which cause - git would not list
    its worktrees, or two trees carry its key with none where it is cut - in the
    words of that cause, and the second in the drive's own words, naming each
    tree in the platform's one spelling (`_worktrees.native_spelling`) the way
    every other path the drive prints is named - read here through the same
    helper, so the case holds on the platform it runs on."""
    import ntpath
    lookup = _loader.load_script("audit-lookup.py", "lookup_tree_unknown", cache=False)
    spell = lookup._worktrees.native_spelling
    said, refused, twins, words = _tree_unknown_said(lookup)
    both = "%s and %s" % (spell("/one"), spell("/two"))
    check("tu1 a task whose tree is not known says why in the words of its cause: "
          "git refusing to list the worktrees says so and carries git's answer, "
          "and two trees carrying the key say so in the drive's own words, naming "
          "both and neither of another task's - neither saying `could not be told "
          "apart`: %r" % (said,),
          all(len(v) == 1 and v[0].startswith("tree: not known - ")
              for v in said.values())
          and "would not list the worktrees of /nowhere" in refused
          and "exited 128" in refused and "trees carry the key" not in refused
          and words in twins and both in twins and spell("/three") not in twins
          and "would not list" not in twins
          and "told apart" not in refused + twins)
    # The same under the windows path rules on any platform, since the posix
    # spelling the twins carry is exactly what the windows runner does not print.
    lookup._worktrees.native_spelling = lambda path, flavour=None: spell(
        path, ntpath if flavour is None else flavour)
    try:
        _w_said, _w_refused, w_twins, w_words = _tree_unknown_said(lookup)
    finally:
        lookup._worktrees.native_spelling = spell
    check("tu2 under the windows path rules the trees carrying one key are named "
          "with the platform's own separator - `\\one and \\two`, never `/one "
          "and /two` - and the sentence is the one `unresolved_trees_words` "
          "gives: %r" % ((w_twins, w_words),),
          "\\one and \\two" in w_twins and "/one" not in w_twins
          and "/two" not in w_twins and w_words in w_twins
          and w_words.count("\\") >= 3)


def _retired_executor_cases(check):
    """The executor brief is gone: asking for it is a usage error that names
    the writer prompt, and the roles that remain still parse. Run as a process,
    because the refusal is argparse's exit and its message is on stderr."""
    import subprocess
    script = _loader.script_path("audit-lookup.py")

    def asked(role):
        done = subprocess.run(
            [sys.executable, script, "no-such-plan.json", "brief", "P1.1",
             "--role", role], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, encoding="utf-8")
        return done.returncode, done.stderr

    code, said = asked("executor")
    check("rx1 RED-FIRST: `brief <id> --role executor` exits 2 and names the "
          "writer prompt - the executor brief no longer exists: (%r, %r)"
          % (code, said[-160:]),
          code == 2 and "writer" in said and "retired" in said
          and "executor" not in M.BRIEF_ROLES)
    # SECOND DIRECTION: a role that is still a role is not refused as the
    # retired one - it gets past the parser and fails later, on the missing plan.
    kept, kept_said = asked("writer")
    check("rx2 `--role writer` is not refused by the parser: (%r, %r)"
          % (kept, kept_said[-120:]),
          "retired" not in kept_said and "invalid choice" not in kept_said)


# The section a driven writer brief lists reusable code under, read by its
# title the way `_di_section` reads the dependants.
def _rs_section(text):
    lines = text.split("\n")
    heads = [i for i, ln in enumerate(lines)
             if ln.rstrip(":") == M.REUSE_TITLE]
    if len(heads) != 1:
        return None, -1
    body = []
    for ln in lines[heads[0] + 1:]:
        if not ln.strip():
            break
        body.append(ln)
    return body, heads[0]


_RS_HELPER = ('def remainder_share(total, count):\n'
              '    """The part of a total the last of `count` lines carries."""\n'
              '    return total % count\n')


def _reuse_section_cases(check):
    """The driven writer brief lists the existing code that already answers
    what the task is about, bounded, a cut closing with the command that lists
    every candidate; the plain composition never carries it."""
    root = _harness.fixture_root("audit-lookup-rs-")
    files = dict(_DI_FILES)
    files["src/money.py"] = _RS_HELPER
    proj, mpath = _di_project(root, "rs", _bf_manifest(), files)
    code, text = _di_brief(proj, mpath, "writer")
    body, at = _rs_section(text)
    lines = text.split("\n")
    deps_at = [i for i, ln in enumerate(lines) if ln == "%s:" % (M.DEPENDANTS_TITLE,)]
    tests_at = [i for i, ln in enumerate(lines) if ln == "Tests to add:"]
    listed = [ln for ln in body or [] if "remainder_share" in ln]
    check("rs1 the driven writer brief lists the existing helper whose name "
          "shares the task's subject, with its file:line and docstring line, "
          "under the reuse title after the dependants and before Tests to add: "
          "code=%r at=%r deps=%r tests=%r body=%r"
          % (code, at, deps_at, tests_at, body),
          code == M.E_OK and body is not None
          and len(listed) == 1 and "src/money.py:1" in listed[0]
          and "The part of a total" in listed[0]
          and body[0] == M.REUSE_ASK
          and len(deps_at) == 1 and len(tests_at) == 1
          and deps_at[0] < at < tests_at[0])

    man = _wp_manifest()
    phase, task = man["phases"][0], man["phases"][0]["tasks"][0]
    plain = M.compose_writer_prompt(man, phase, task)
    plain_reuse = M.compose_writer_prompt(man, phase, task,
                                          reuse=["- same-name x, a.py:1 - y"])
    driven = M.compose_writer_prompt(man, phase, task, driven=True,
                                     reuse=["- same-name x, a.py:1 - y"])
    title = "%s:" % (M.REUSE_TITLE,)
    check("rs2 the plain composition is byte-identical with reuse lines or "
          "without, and carries no reuse title; the driven one carries it "
          "once: plain=%d driven=%d"
          % (plain_reuse.count(title), driven.count(title)),
          plain_reuse == plain and title not in plain_reuse
          and driven.count(title) == 1)

    many = dict(_DI_FILES)
    names = ["remainder_share_%02d" % (n,) for n in range(M._reuse.CAP + 4)]
    many["src/money.py"] = "".join(
        'def %s(total):\n    """Share %d of a remainder."""\n    return total\n'
        % (name, n) for n, name in enumerate(names))
    proj_m, mpath_m = _di_project(root, "rs-many", _bf_manifest(), many)
    mcode, mtext = _di_brief(proj_m, mpath_m, "writer")
    mbody, _at = _rs_section(mtext)
    mbody = mbody or [""]
    shown = [ln for ln in mbody if ln.startswith("- ")]
    cut = mbody[-1]
    tail = cut.split("every one: ", 1)[-1]
    argv = shlex.split(tail) if "every one: " in cut else []
    ran = (subprocess.run(
        [sys.executable] + argv[1:], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8")
        if argv else None)
    out = ran.stdout if ran is not None else ""
    printed = [name for name in names
               if sum(1 for ln in out.splitlines()
                      if (" %s," % (name,)) in ln) == 1]
    check("rs3 past the cap the section's last line is the reuse command, and "
          "running it prints every candidate exactly once: code=%r shown=%d "
          "cut=%r exit=%r printed=%d of %d"
          % (mcode, len(shown), cut, ran and ran.returncode, len(printed),
             len(names)),
          mcode == M.E_OK and len(shown) == M._reuse.CAP
          and "%d of %d" % (M._reuse.CAP, len(names)) in cut
          and argv[-4:] == ["reuse", "P1.1", "--project", proj_m]
          and ran is not None and ran.returncode == M.E_OK
          and printed == names)
    back = M._fr.reuse_listed(mtext)
    check("rs3b the drive's reading of the reuse section (`_fr.reuse_listed`) "
          "gets back, off the brief as written, the file of every candidate "
          "the section shows and no other: %r" % (back,),
          list(back) == ["src/money.py"]
          and back["src/money.py"] == names[:M._reuse.CAP])

    proj_n, mpath_n = _di_project(root, "rs-none", _bf_manifest(), {
        "src/refund.py": "def split_refund(total):\n    return total\n",
        "tests/test_refund.py": "import refund\n"})
    ncode, ntext = _di_brief(proj_n, mpath_n, "writer")
    nbody, _nat = _rs_section(ntext)
    nbody = nbody or [""]
    check("rs4 when nothing is found the section names the terms and the "
          "files it searched rather than reading as nothing to reuse: "
          "code=%r %r" % (ncode, nbody),
          ncode == M.E_OK and len(nbody) == 1
          and "refund" in nbody[0] and "remainder" in nbody[0]
          and "src/refund.py" in nbody[0] and M.REUSE_ASK not in nbody[0])



def _shape_counts(lines, shape):
    """How many times each line of `shape` occurs in `lines` - counted, so a
    prompt carrying the block twice reads 2, not merely present."""
    return [lines.count(ln) for ln in shape]


def _test_shape_cases(check):
    """The driven writer brief states the shape a test it adds must have, once,
    right after the Tests to add list; the plain composition stays the
    measured baseline's bytes; a task owing no new test is told none of it."""
    shape = list(getattr(M, "TEST_SHAPE_LINES", None) or ())
    man = _wp_manifest(add=("tests/test_refund.py: sums exactly",
                            "tests/test_refund.py: the remainder rule"))
    driven = _driven(man)
    at = driven.index("Tests to add:") if "Tests to add:" in driven else -1
    listed = driven[at + 1:at + 3] if at >= 0 else []
    follows = driven[at + 3:at + 4 + len(shape)] if at >= 0 else []
    check("ts1 the driven brief holds every TEST_SHAPE_LINES line exactly once, "
          "as one block right after the Tests to add list and a blank line: "
          "counts=%r follows=%r" % (_shape_counts(driven, shape), follows),
          len(shape) >= 3
          and _shape_counts(driven, shape) == [1] * len(shape)
          and listed == ["- tests/test_refund.py: sums exactly",
                         "- tests/test_refund.py: the remainder rule"]
          and follows == [""] + shape)
    red_line = ("- the drive proves red by running the declared test command at "
                "HEAD, so the new case must fail there and live in a declared "
                "test file.")
    check("ts8 the driven brief's test-shape lines state, once, that the drive "
          "proves red at HEAD with the declared test command: count=%r"
          % (driven.count(red_line),),
          driven.count(red_line) == 1 and red_line in shape)
    gate_only = _wp_manifest(add=())
    gate_only["phases"][0]["tasks"][0]["tests"].update(mode="gate-only",
                                                       expectRedFirst=False)
    bare_brief = _driven(gate_only)
    check("ts9 THE QUIET TWIN: a gate-only task, which proves no red, is told "
          "no red-at-HEAD line: count=%r" % (bare_brief.count(red_line),),
          bare_brief.count(red_line) == 0)

    plain = _wp_text(man).split("\n")[:-1]
    base = _wp_text(_wp_manifest()).split("\n")[:-1]
    template = "\n".join(_WP_BASELINE).split("\n")
    cut = [i for i, ln in enumerate(template) if ln.startswith("@@")]
    literal = (len(base) == len(template)
               and all(base[i] == template[i] for i in range(len(template))
                       if i not in cut))
    check("ts2 the plain composition still equals the baseline literal line for "
          "line, and carries no test-shape line with tests.add entries or "
          "without: literal=%r counts=%r"
          % (literal, _shape_counts(plain + base, shape)),
          bool(shape) and literal
          and _shape_counts(plain + base, shape) == [0] * len(shape))

    told = {}
    for mode in ("gate-only", "tdd", "regression"):
        bare = _wp_manifest(add=())
        bare["phases"][0]["tasks"][0]["tests"].update(
            mode=mode, expectRedFirst=mode == "tdd")
        told[mode] = _shape_counts(_driven(bare), shape)
    # THE OTHER DIRECTION, on the same fixture with no tests.add entry: the
    # tdd and regression twins of the gate-only task are told the rule once.
    check("ts3 a gate-only task with no tests.add entry gets no test-shape "
          "line in the driven brief, while its tdd and regression twins get "
          "each line once: %r" % (told,),
          bool(shape) and told["gate-only"] == [0] * len(shape)
          and told["tdd"] == [1] * len(shape)
          and told["regression"] == [1] * len(shape))


def _ceiling_cases(check):
    """The driven writer brief says the declared files are a ceiling, once,
    right after the declared files and before the dependants; the plain
    composition stays the measured baseline's bytes, dependants or not."""
    ceiling = getattr(M, "CEILING_LINE", "no CEILING_LINE")
    man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
    task = man["phases"][0]["tasks"][0]
    phase = man["phases"][0]
    deps = ["- tests/test_x.py: imports it"]
    driven = _driven(man, dependants=deps)
    files = ["- %s" % (f,) for f in task["files"]]
    head = driven.index("Files the task declares:") if driven else -1
    after = head + 1 + len(files)
    check("ce1 the driven brief carries the ceiling sentence once, as the one "
          "line right after the declared files list and a blank line, then a "
          "blank line and the dependants heading: count=%r around=%r"
          % (driven.count(ceiling), driven[after:after + 4]),
          bool(files) and head >= 0 and driven.count(ceiling) == 1
          and driven[head + 1:after] == files
          and driven[after:after + 4] == ["", ceiling, "",
                                          "%s:" % (M.DEPENDANTS_TITLE,)])
    # THE OTHER DIRECTION: the plain composition, with the dependants section
    # and without, holds no ceiling line and is the baseline literal.
    plain = M.compose_writer_prompt(man, phase, task, dependants=deps)
    base = _wp_text(_wp_manifest()).split("\n")[:-1]
    template = "\n".join(_WP_BASELINE).split("\n")
    cut = [i for i, ln in enumerate(template) if ln.startswith("@@")]
    literal = (len(base) == len(template)
               and all(base[i] == template[i] for i in range(len(template))
                       if i not in cut))
    check("ce2 the plain composition still equals the baseline literal and "
          "holds no ceiling sentence, with the dependants section or "
          "without: literal=%r plain=%r base=%r"
          % (literal, plain.count(ceiling), base.count(ceiling)),
          bool(ceiling) and literal and plain.count(ceiling) == 0
          and base.count(ceiling) == 0)


def _scope_request_cases(check):
    """The driven writer brief tells the writer how to ask for a file outside
    its declared files - the scope key's exact shape, literally - right after
    the reuse section; the plain composition stays the baseline's bytes."""
    shape = ('"scope": {"files": ["<path>"], '
             '"reason": "<why the work needs them>"}')
    judged = ("An edit outside the declared files without a request is "
              "judged as an undeclared change")
    man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
    phase = man["phases"][0]
    task = phase["tasks"][0]
    reuse = ["- same-name f, a.py:1 - reads it"]
    driven = _driven(man, reuse=reuse)
    text = "\n".join(driven)
    title = "A file outside the declared files:"
    at = driven.index(title) if title in driven else -1
    tests_at = driven.index("Tests to add:") if "Tests to add:" in driven else -1
    reuse_end = (driven.index(reuse[0]) + 1) if reuse[0] in driven else -1
    check("sq1 the driven brief carries the scope-request section once, right "
          "after the reuse section and before Tests to add, with the scope "
          "key's literal shape and the undeclared-change sentence: shape=%r "
          "judged=%r at=%r reuse_end=%r tests_at=%r"
          % (text.count(shape), text.count(judged), at, reuse_end, tests_at),
          text.count(shape) == 1 and text.count(judged) == 1
          and driven.count(title) == 1 and reuse_end > 0
          and driven[reuse_end:at + 1] == ["", title]
          and at < tests_at)
    # THE OTHER DIRECTION: the plain composition, handed the same reuse
    # lines, says nothing of a scope request.
    plain = "\n".join(M.compose_writer_prompt(man, phase, task, reuse=reuse))
    check("sq2 the plain composition carries no scope-request section, no "
          "scope key shape and no undeclared-change sentence: %r"
          % ((plain.count(shape), plain.count(judged), plain.count(title)),),
          bool(plain) and plain.count(shape) == 0 and plain.count(judged) == 0
          and plain.count(title) == 0)
    base = _wp_text(_wp_manifest()).split("\n")[:-1]
    template = "\n".join(_WP_BASELINE).split("\n")
    cut = [i for i, ln in enumerate(template) if ln.startswith("@@")]
    literal = (len(base) == len(template)
               and all(base[i] == template[i] for i in range(len(template))
                       if i not in cut))
    check("sq3 the plain composition still equals the literal baseline line "
          "for line, with no scope-request line in it: literal=%r count=%r"
          % (literal, "\n".join(base).count(shape)),
          literal and "\n".join(base).count(shape) == 0
          and title not in base)


_REVIEWER_MD = os.path.join(_output.PLUGIN_ROOT, "agents", "audit-reviewer.md")


def _md_section(text, heading):
    """The lines under `heading` up to the next heading of any level - None
    when the heading is absent, so a missing section and an empty one differ."""
    lines = text.split("\n")
    if heading not in lines:
        return None
    body = []
    for ln in lines[lines.index(heading) + 1:]:
        if ln.startswith("#"):
            break
        body.append(ln)
    return body


def _review_shape_cases(check):
    """The per-task reviewer is asked the test-shape question in the writer
    brief's own lines, a task owing no test is asked none of it, the phase
    path's call stays without it, and the agent file names the med floor."""
    shape = list(getattr(M, "TEST_SHAPE_LINES", None) or ())
    ask = getattr(M, "TEST_SHAPE_ASK", "no TEST_SHAPE_ASK")
    root = _harness.fixture_root("audit-lookup-rv-")
    seen = {}
    for mode in ("tdd", "gate-only"):
        man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
        man["phases"][0]["tasks"][0]["tests"].update(
            mode=mode, expectRedFirst=mode == "tdd")
        proj, mpath = _di_project(root, "rv-%s" % (mode,), man, _DI_FILES)
        rpath = os.path.join(proj, "docs", "audit", "evidence", "returns",
                             "P1.1", "20260101T000000Z.executor.json")
        os.makedirs(os.path.dirname(rpath))
        with open(rpath, "w", encoding="utf-8", newline="") as fh:
            fh.write(_BF_EXEC)
        code, text = _di_brief(proj, mpath, "reviewer")
        section = _md_section(text, "## tests.add") or []
        seen[mode] = (code, section, _shape_counts(text.split("\n"), shape),
                      _driven(man))
    code, section, counts, writer = seen["tdd"]
    at = section.index(ask) if ask in section else -1
    check("rv1 the per-task reviewer brief's tests.add section asks the "
          "test-shape question once, followed by every TEST_SHAPE_LINES line, "
          "and each line occurs once in the writer brief and once in the "
          "reviewer brief: code=%r counts=%r writer=%r section=%r"
          % (code, counts, _shape_counts(writer, shape), section),
          code == M.E_OK and len(shape) >= 3 and at >= 0
          and section.count(ask) == 1
          and section[at + 1:at + 1 + len(shape)] == shape
          and counts == [1] * len(shape)
          and _shape_counts(writer, shape) == [1] * len(shape))
    gcode, gsection, gcounts, _w = seen["gate-only"]
    # THE OTHER DIRECTION, on the same fixture: a gate-only task owes no new
    # test, so its reviewer is asked no shape question.
    check("rv2 a gate-only task's per-task reviewer brief carries the tests.add "
          "section but no test-shape question or line: code=%r counts=%r %r"
          % (gcode, gcounts, gsection),
          gcode == M.E_OK and "- tests/test_refund.py: sums exactly" in gsection
          and ask not in gsection and gcounts == [0] * len(shape))

    task = _wp_manifest(add=("tests/test_refund.py: sums exactly",)
                        )["phases"][0]["tasks"][0]
    task["tests"].update(mode="tdd")
    plain = M._tests_add_review_lines(task, {})
    asked = M._tests_add_review_lines(task, {}, per_task=True)
    check("rv3 the call the phase sign-off brief makes carries no shape line, "
          "the per-task one carries each once, and PER_TASK_QUESTIONS holds "
          "none: %r %r" % (_shape_counts(plain, shape),
                           _shape_counts(asked, shape)),
          bool(shape) and _shape_counts(plain, shape) == [0] * len(shape)
          and ask not in plain
          and _shape_counts(asked, shape) == [1] * len(shape)
          and asked.count(ask) == 1
          and not [q for q in M.PER_TASK_QUESTIONS if q in shape or q == ask])

    with open(_REVIEWER_MD, "r", encoding="utf-8") as fh:
        agent = fh.read()
    lines = agent.split("\n")
    under = (lines.index("## Can this test fail?")
             < lines.index("### The shape of an added test")
             if "### The shape of an added test" in lines
             and "## Can this test fail?" in lines else False)
    floor = " ".join(_md_section(agent, "### The shape of an added test") or [])
    check("rv4 audit-reviewer.md names, under Can this test fail?, the med "
          "floor for a tests.add clause with no literal assertion and for a "
          "firing check with no quiet twin, with the case's file:line: "
          "under=%r %r" % (under, floor),
          under and "is a **med** finding" in floor
          and "`tests.add` clause with no literal assertion" in floor
          and "firing check with no quiet twin" in floor
          and "`file:line`" in floor
          and "never by claiming a run you did not make" in floor)


def _requirement_home_cases(check):
    """The driven writer brief says the declared files are not a cage: a
    requirement whose home is undeclared is asked for, a clause declined
    without a request comes back, and Tests to add is a minimum; the
    per-task reviewer brief carries the edge probe, once, after the intent
    question, while the writer brief carries none of it."""
    man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
    man["phases"][0]["tasks"][0]["tests"].update(mode="tdd")
    driven = _driven(man)
    text = " ".join(" ".join(driven).split())
    cage = ("a requirement whose right home is an undeclared file is asked "
            "for (below), never dropped")
    back = ("the drive sends a clause answered not delivered without one "
            "back to you, then to a human")
    minimum = ("Tests to add is a minimum: every refusal and edge the "
               "description names gets its own case")
    check("rh1 the driven writer brief says once each that an undeclared home "
          "is asked for and never dropped, that a clause declined without a "
          "request comes back, and that Tests to add is a minimum naming the "
          "edges the change creates: %r"
          % ((text.count(cage), text.count(back), text.count(minimum)),),
          text.count(cage) == 1 and text.count(back) == 1
          and text.count(minimum) == 1 and "a cycle" in text)
    gate_only = _wp_manifest(add=())
    gate_only["phases"][0]["tasks"][0]["tests"].update(mode="gate-only",
                                                       expectRedFirst=False)
    bare = " ".join(" ".join(_driven(gate_only)).split())
    phase = man["phases"][0]
    plain = " ".join(" ".join(M.compose_writer_prompt(
        man, phase, phase["tasks"][0])).split())
    check("rh2 THE QUIET TWINS: a gate-only task, which adds no test, is told "
          "no minimum, and the plain composition carries none of the three: "
          "%r" % ((bare.count(minimum), plain.count(cage), plain.count(back),
                   plain.count(minimum)),),
          bool(bare) and bare.count(minimum) == 0 and bare.count(cage) == 1
          and plain.count(cage) == plain.count(back) == plain.count(minimum) == 0)

    probe = list(getattr(M, "EDGE_PROBE_LINES", None) or ())
    title = "## %s" % (getattr(M, "EDGE_PROBE_TITLE", "no EDGE_PROBE_TITLE"),)
    root = _harness.fixture_root("audit-lookup-rh-")
    proj, mpath = _di_project(root, "rh", man, _DI_FILES)
    rpath = os.path.join(proj, "docs", "audit", "evidence", "returns",
                         "P1.1", "20260101T000000Z.executor.json")
    os.makedirs(os.path.dirname(rpath))
    with open(rpath, "w", encoding="utf-8") as fh:
        fh.write(_BF_EXEC)
    code, brief = _di_brief(proj, mpath, "reviewer")
    lines = brief.split("\n")
    section = _md_section(brief, title) or []
    intent = lines.index("## The intent question") if "## The intent question" in lines else -1
    at = lines.index(title) if title in lines else -1
    words = " ".join(" ".join(probe).split())
    check("rh3 the per-task reviewer brief carries the edge-probe section once, "
          "after the intent question, holding every probe line: clause by "
          "clause, a cycle, empty and duplicate input, refused state, and the "
          "med and low severities: code=%r at=%r intent=%r section=%r"
          % (code, at, intent, section),
          code == M.E_OK and len(probe) >= 2 and lines.count(title) == 1
          and 0 <= intent < at and section[:len(probe)] == probe
          and all(w in words for w in ("clause by clause", "a cycle",
                                       "empty and duplicate input",
                                       "must refuse", "med when", "low when")))
    check("rh4 THE QUIET TWIN: the writer brief carries no edge-probe line: %r"
          % (_shape_counts(driven, probe),),
          bool(probe) and _shape_counts(driven, probe) == [0] * len(probe))


def _comment_rule_cases(check):
    """Every driven writer prompt, in every tests mode, carries the comment
    rule's lines once each while the plain baseline carries none, and the per-task reviewer brief asks the
    same question in those words under its own section."""
    rule = list(getattr(M, "COMMENT_RULE", None) or ())
    ask = getattr(M, "COMMENT_ASK", "no COMMENT_ASK")
    counts = {}
    for mode in ("tdd", "regression", "gate-only"):
        man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
        man["phases"][0]["tasks"][0]["tests"].update(mode=mode)
        phase = man["phases"][0]
        counts[(mode, "driven")] = _shape_counts(_driven(man), rule)
        counts[(mode, "plain")] = _shape_counts(
            M.compose_writer_prompt(man, phase, phase["tasks"][0]), rule)
    check("cr1 every driven writer prompt, in tdd, regression and gate-only "
          "mode, holds each COMMENT_RULE line exactly once, the plain baseline "
          "none, and the rule is three lines naming ids and history: rule=%r "
          "counts=%r" % (rule, counts),
          len(rule) == 3 and "no task, phase, finding or bug id" in rule[1]
          and "no history of the change" in rule[1]
          and all(c == ([1] if k[1] == "driven" else [0]) * len(rule)
                  for k, c in counts.items()))

    root = _harness.fixture_root("audit-lookup-cr-")
    man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
    proj, mpath = _di_project(root, "cr", man, _DI_FILES)
    rpath = os.path.join(proj, "docs", "audit", "evidence", "returns",
                         "P1.1", "20260101T000000Z.executor.json")
    os.makedirs(os.path.dirname(rpath))
    with open(rpath, "w", encoding="utf-8", newline="") as fh:
        fh.write(_BF_EXEC)
    code, text = _di_brief(proj, mpath, "reviewer")
    section = [ln for ln in (_md_section(text, "## Comments") or []) if ln]
    check("cr2 the per-task reviewer brief's Comments section is the ask, a "
          "med finding on breach, then every COMMENT_RULE line in the writer's "
          "words: code=%r section=%r" % (code, section),
          code == M.E_OK and bool(rule) and section == [ask] + rule
          and "is a med finding" in ask and "file:line" in ask)


def _entry_point_cases(check):
    """The class a fix that holds only inside its test's environment belongs
    to: every driven writer prompt is told to run the change through its real
    entry point from another context and never to lean on a chdir, a patch or
    a stub, the plain baseline is told nothing, and the per-task reviewer brief
    asks the same class under its own section, which the reviewer's own rules
    permit it to run."""
    rule = list(getattr(M, "ENTRY_POINT_RULE", None) or ())
    counts = {}
    for mode in ("tdd", "regression", "gate-only"):
        man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
        man["phases"][0]["tasks"][0]["tests"].update(mode=mode)
        phase = man["phases"][0]
        counts[(mode, "driven")] = _shape_counts(_driven(man), rule)
        counts[(mode, "plain")] = _shape_counts(
            M.compose_writer_prompt(man, phase, phase["tasks"][0]), rule)
    words = " ".join(rule)
    check("ep1 every driven writer prompt, in tdd, regression and gate-only "
          "mode, holds each ENTRY_POINT_RULE line exactly once and the plain "
          "baseline none; the rule names the entry point, another working "
          "directory, the project given by flag, and the chdir, patch and stub "
          "a test must not lean on: rule=%r counts=%r" % (rule, counts),
          len(rule) == 2
          and all(w in words for w in ("entry point", "another working directory",
                                       "the project given by flag",
                                       "a path with a space", "chdirs",
                                       "patches the function under change",
                                       "stubs the module it tests"))
          and all(c == ([1] if k[1] == "driven" else [0]) * len(rule)
                  for k, c in counts.items()))
    # The rule is paid on every driven writer start, so its bytes are held
    # small: the driven prompt grows by the rule's lines and the one line
    # break that joins them to the prompt, no more (an emptied rule still
    # leaves its blank separator, so that line is in both).
    man = _wp_manifest(add=("tests/test_refund.py: sums exactly",))
    grown = len("\n".join(_driven(man)).encode("utf-8"))
    saved = getattr(M, "ENTRY_POINT_RULE", ())
    try:
        M.ENTRY_POINT_RULE = ()
        base = len("\n".join(_driven(man)).encode("utf-8"))
    finally:
        M.ENTRY_POINT_RULE = saved
    rule_bytes = len("\n".join(rule).encode("utf-8"))
    check("ep2 the driven prompt grows by the rule's own bytes and one line "
          "break, and the rule stays under 400 bytes: grown=%r base=%r rule=%r"
          % (grown, base, rule_bytes),
          bool(rule) and grown - base == rule_bytes + 1 and rule_bytes < 400)

    lines_ = list(getattr(M, "ENTRY_POINT_REVIEW_LINES", None) or ())
    title = "## %s" % (getattr(M, "ENTRY_POINT_REVIEW_TITLE",
                               "no ENTRY_POINT_REVIEW_TITLE"),)
    edge = "## %s" % (M.EDGE_PROBE_TITLE,)
    root = _harness.fixture_root("audit-lookup-ep-")
    proj, mpath = _di_project(root, "ep", man, _DI_FILES)
    rpath = os.path.join(proj, "docs", "audit", "evidence", "returns",
                         "P1.1", "20260101T000000Z.executor.json")
    os.makedirs(os.path.dirname(rpath))
    with open(rpath, "w", encoding="utf-8", newline="") as fh:
        fh.write(_BF_EXEC)
    code, brief = _di_brief(proj, mpath, "reviewer", ["--session"])
    blines = brief.split("\n")
    section = _md_section(brief, title) or []
    at = blines.index(title) if title in blines else -1
    after = blines.index(edge) if edge in blines else -1
    said = " ".join(" ".join(lines_).split())
    sandbox = "## %s" % (getattr(M, "SANDBOX_TITLE", "no SANDBOX_TITLE"),)
    check("ep3 the reviewer SESSION's brief carries the entry-point section "
          "once, after the edge probe, holding every line: the real entry "
          "point, run in the sandbox its runner names under %r and never the "
          "tree, the chdir, patched global and stub it reads tests for, and a "
          "med finding: code=%r at=%r edge=%r section=%r"
          % (sandbox, code, at, after, section),
          code == M.E_OK and len(lines_) == 2 and blines.count(title) == 1
          and 0 <= after < at and section[:len(lines_)] == lines_
          and sandbox in lines_[0]
          and all(w in said for w in ("real entry point", "never the tree",
                                      "a chdir", "a patched global", "a stub",
                                      "med finding", "med when")))
    read_ = list(getattr(M, "ENTRY_POINT_READ_LINES", None) or ())
    os.remove(os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                           "20260101T000000Z.reviewer.md"))
    pcode, by_path = _di_brief(proj, mpath, "reviewer")
    psection = _md_section(by_path, title) or []
    check("ep3b THE TWIN: a brief read by path has no sandbox behind it, so its "
          "entry-point section asks for no run and names no sandbox, while "
          "keeping the masking line: code=%r section=%r" % (pcode, psection),
          pcode == M.E_OK and len(read_) == 2 and psection[:2] == read_
          and by_path.count(title) == 1 and sandbox not in by_path
          and "run no entry point" in read_[0] and read_[1] == lines_[1]
          and lines_[0] not in by_path)
    check("ep4 THE QUIET TWINS: the writer prompt carries no reviewer line and "
          "the reviewer brief carries no writer rule line: %r"
          % ((_shape_counts(_driven(man), lines_),
              [blines.count(r) for r in rule]),),
          bool(lines_) and _shape_counts(_driven(man), lines_) == [0] * len(lines_)
          and [blines.count(r) for r in rule] == [0] * len(rule))
    with open(_REVIEWER_MD, "r", encoding="utf-8") as fh:
        may = " ".join(" ".join(_md_section(
            fh.read(), "## What you may run, and what you must not") or []).split())
    check("ep5 the reviewer's own rules permit the runs its brief asks for only "
          "in its sandbox, still refuse a write to the tree, and name what refuses "
          "the CLIs, so the section is not an instruction the rules forbid: %r"
          % (may,),
          "runs your brief asks for, in its sandbox" in may
          and "a write to the tree" in may
          and "PATH refuses `claude`, `gh`, `az`" in may)
    runner = _loader.load_script("run-agent-session.py", modname="ep_runner")
    check("ep6 the heading the brief sends the reviewer to is the one the session "
          "runner appends: lookup=%r runner=%r"
          % (getattr(M, "SANDBOX_TITLE", None), getattr(runner, "SANDBOX_TITLE", None)),
          getattr(M, "SANDBOX_TITLE", None) is not None
          and M.SANDBOX_TITLE == getattr(runner, "SANDBOX_TITLE", None))


def _fragment_cases(check):
    """A project document spells the changelog fragment rule with placeholders,
    and a writer made a file named with them; the driven brief names this
    task's own fragment resolved - the declared one when the files carry it,
    else one name per kind - and says nothing where there is no fragment rule."""
    title = "%s:" % (getattr(M, "FRAGMENT_TITLE", "no FRAGMENT_TITLE"),)
    root = _harness.fixture_root("audit-lookup-fg-")
    try:
        with_dir = os.path.join(root, "with")
        os.makedirs(os.path.join(with_dir, "changelog.d"))
        without = os.path.join(root, "without")
        os.makedirs(without)
        man = _wp_manifest()
        driven = _driven(man, project=with_dir)
        said = [ln for ln in driven if "changelog.d/" in ln]
        kinds = ("breaking", "added", "changed", "deprecated", "removed",
                 "fixed", "security", "documentation", "compatibility")
        check("fg1 in a project keeping changelog.d/, the driven brief carries "
              "the fragment section once, naming P1.1's file for every kind "
              "and no placeholder: %r" % (said,),
              driven.count(title) == 1 and len(said) == 1
              and all("changelog.d/P1.1.%s.md" % (k,) in said[0] for k in kinds)
              and "<" not in said[0] and "{" not in said[0])
        man = _wp_manifest()
        man["phases"][0]["tasks"][0]["files"].append("changelog.d/P1.1.fixed.md")
        declared = [ln for ln in _driven(man, project=without)
                    if "changelog.d/" in ln and not ln.startswith("- ")]
        check("fg2 a task whose files declare its fragment is told that one "
              "name, even where the folder does not exist yet, and no other "
              "kind's: %r" % (declared,),
              len(declared) == 1 and "changelog.d/P1.1.fixed.md" in declared[0]
              and "P1.1.added.md" not in declared[0])
        man = _wp_manifest()
        phase = man["phases"][0]
        quiet = {"driven-no-folder": _driven(man, project=without),
                 "driven-no-project": _driven(man),
                 "plain": M.compose_writer_prompt(man, phase, phase["tasks"][0],
                                                  project=with_dir)}
        check("fg3 QUIET TWINS: no fragment section where the project keeps no "
              "changelog.d/ and the task declares no fragment, with no project "
              "at all, or in the plain composition: %r"
              % (dict((k, [ln for ln in v if "changelog" in ln])
                      for k, v in quiet.items()),),
              all(v and title not in v
                  and not [ln for ln in v if "changelog.d/" in ln]
                  for v in quiet.values()))
    finally:
        _harness.remove_tree(root)


def _selftest():
    def body(check):
        # Each block staged, so one that raises still lets the other run.
        _harness.stage(check, "fg-block", _fragment_cases)
        _harness.stage(check, "rx-block", _retired_executor_cases)
        _harness.stage(check, "gd-block", _guide_section_cases)
        _harness.stage(check, "di-block", _dependants_cases)
        _harness.stage(check, "rs-block", _reuse_section_cases)
        _harness.stage(check, "ts-block", _test_shape_cases)
        _harness.stage(check, "ce-block", _ceiling_cases)
        _harness.stage(check, "sq-block", _scope_request_cases)
        _harness.stage(check, "rv-block", _review_shape_cases)
        _harness.stage(check, "rh-block", _requirement_home_cases)
        _harness.stage(check, "cr-block", _comment_rule_cases)
        _harness.stage(check, "ep-block", _entry_point_cases)
        _harness.stage(check, "al-block", _cases)
        _harness.stage(check, "sl-block", _success_line_cases)
        _harness.stage(check, "bf-block", _brief_cases)
        _harness.stage(check, "nl-block", _nested_scope_cases)
        _harness.stage(check, "nm-block", _nested_member_cases)
        _harness.stage(check, "wp-block", _writer_prompt_cases)
        _harness.stage(check, "lr-block", _linked_report_brief_cases)
        _harness.stage(check, "wa-block", _writer_agreement_cases)
        _harness.stage(check, "ws-block", _writer_slow_cases)
        _harness.stage(check, "ow-block", _owed_red_first_brief_cases)
        _harness.stage(check, "co-block", _conventions_order_cases)
        _harness.stage(check, "hd-block", _unborn_head_entry_cases)
        _harness.stage(check, "rk-block", _review_skill_brief_cases)
        _harness.stage(check, "gb-block", _cut_banner_cases)
        _harness.stage(check, "lu-block", _unreadable_latest_cases)
        _harness.stage(check, "pg-block", _pre_gate_cases)
        _harness.stage(check, "fr-block", _reviewer_filed_return_cases)
        _harness.stage(check, "tu-block", _tree_unknown_cases)
        _harness.stage(check, "tn-block", _task_named_cases)
        _harness.stage(check, "bgb-block", _beside_gate_cases)
        _harness.stage(check, "uc-block", _unchanged_brief_cases)
        _harness.stage(check, "fc-block", _function_context_cases)
        _harness.stage(check, "gf-block", _generated_files_cases)
        _harness.stage(check, "gr-block", _recorded_gate_run_cases)
        _harness.stage(check, "sk-block", _skill_reading_cases)
    return _harness.run(body)


def _reviewer_filed_return_cases(check):
    """`filed_return` for the reviewer role reads the reviewer record the task
    holds in its shard, and only for its current start; with none it falls
    back to the file an older plugin filed."""
    root = _harness.fixture_root("lookup-fr-")
    try:
        ctx = {"evidence": os.path.join(root, "evidence")}
        body = {"findings": [], "verdict": "clean",
                "intent": {"answer": "matches", "note": "as asked"}}
        task = {"id": "P1.1", "startedAt": "2026-01-02T00:00:00Z",
                _fr.REVIEWER_RECORD_FIELD: {
                    "start": "2026-01-02T00:00:00Z",
                    "at": "2026-01-02T00:05:00Z", "return": body}}
        where, text = M.filed_return(ctx, task, "reviewer")
        check("fr1 the reviewer's filed return is the record the task holds "
              "for its current start, named as the record: %r" % ((where, text),),
              "`reviewerRecord`" in str(where)
              and json.loads(text or "null") == body)
        older = dict(task, startedAt="2026-01-03T00:00:00Z")
        where2, text2 = M.filed_return(ctx, older, "reviewer")
        check("fr2 THE TWIN: a record of an earlier start is not read as the "
              "current one - the read falls to the file path, which holds "
              "nothing: %r" % ((where2, text2),),
              text2 is None and str(where2).endswith(".reviewer.json"))
    finally:
        _harness.remove_tree(root)


_TN_HEADING = "## Names the task text spells"


_TN_BEFORE = ("def _at_head():\n    return 1\n\n\n"
              "def _one_declared():\n    return 2\n")


def _tn_brief(root, name, description, new_files=(), before=_TN_BEFORE,
              edit=("def _one_declared():", "def _one_declared(strict=False):"),
              session=True, extra=(), evidence=None, argv_of=None,
              tracked=(), owner=None, attrs=None, claim=None, task_edit=None,
              rows=(), start=None, landed_by=None):
    """The task-mode reviewer brief of a project whose one source file holds
    `before` (by default `_at_head` and `_one_declared`), with `edit` - an
    `(old, new)` replacement - made in the working tree, for a task saying
    `description`. Each `(name, bytes)` of `new_files` is a further declared
    file under `src/` that git does not track. `session` says the brief is the
    one a reviewer session is handed (`--session`); False is the one an Agent
    reviewer is handed the path of. `extra` are more `brief` arguments, and
    `evidence` the task's `testEvidence` when given. `argv_of`, given, builds
    the whole command line from the plan's path and the project's in place of
    the three above. Each `(path, before, after)` of `tracked` is a further
    declared file, relative to the project, committed holding `before` and
    changed to `after` (bytes) in the working tree; `owner` is the text of a
    follower owner script the project holds, and `attrs` its `.gitattributes`.
    `claim` is merged into the writer's filed return, `task_edit` is called
    with the plan's one task, and each of `rows` is a ledger row written to
    the project's evidence ledger. `start` writes the journal row recording
    where the attempt began: "base" the commit holding `before`, "orphan" a
    commit git holds that is no ancestor of HEAD. `landed_by` commits the
    edit as the work of that other task of the plan, whose record names the
    commit, and leaves the working tree clean."""
    manifest = _bf_manifest()
    task = manifest["phases"][0]["tasks"][0]
    if evidence is not None:
        task["testEvidence"] = dict(evidence)
    task.update({"description": description,
                 "files": ["src/refund.py"] + ["src/" + n for n, _ in new_files]
                 + [rel for rel, _b, _a in tracked],
                 "writerClaim": {"start": _BF_START,
                                 "return": dict({"claims": "c"}, **(claim or {}))}})
    if task_edit is not None:
        task_edit(task)
    proj = os.path.join(root, name)
    for rel in (".claude", "src", os.path.join("docs", "audit")):
        os.makedirs(os.path.join(proj, rel))
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)
    source = os.path.join(proj, "src", "refund.py")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(before)
    for rel, was, _now in tracked:
        os.makedirs(os.path.dirname(os.path.join(proj, rel)), exist_ok=True)
        with open(os.path.join(proj, rel), "wb") as fh:
            fh.write(was)
    if rows:
        ledger = os.path.join(proj, "docs", "audit", "evidence",
                              "2026-01.fixture.jsonl")
        os.makedirs(os.path.dirname(ledger))
        with open(ledger, "w", encoding="utf-8", newline="") as fh:
            fh.write("\n".join(json.dumps(r) for r in rows) + "\n")
    _harness.git(None, "init", "-q", proj)
    _harness.git(None, "-C", proj, "add", "src/refund.py",
                 *[rel for rel, _b, _a in tracked])
    _harness.git(proj, "commit", "-q", "-m", "base", prefix=_NESTED_GIT)
    if start is not None:
        head = _harness.git(proj, "rev-parse", "HEAD").strip()
        if start == "orphan":
            tree_id = _harness.git(proj, "rev-parse", "HEAD^{tree}").strip()
            head = _harness.git(proj, "commit-tree", tree_id, "-m", "elsewhere",
                                prefix=_NESTED_GIT).strip()
        journal = os.path.join(proj, "docs", "audit", "journal")
        os.makedirs(journal)
        with open(os.path.join(journal, "2026-01.fixture.jsonl"), "w",
                  encoding="utf-8", newline="") as fh:
            fh.write(json.dumps({
                "action": "task.start", "ts": _BF_START,
                "details": {"taskId": "P1.1", "attempt": 1,
                            "commit": head}}) + "\n")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write(before.replace(*edit))
    if landed_by is not None:
        _harness.git(proj, "add", "src/refund.py")
        _harness.git(proj, "commit", "-q", "-m", "landed", prefix=_NESTED_GIT)
        manifest["phases"][0]["tasks"].append({
            "id": landed_by, "title": "other", "status": "done",
            "commit": _harness.git(proj, "rev-parse", "HEAD").strip(),
            "files": ["src/refund.py"]})
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)
    for rel, _was, now in tracked:
        with open(os.path.join(proj, rel), "wb") as fh:
            fh.write(now)
    for rel, text in (("tools/check-rendered-artifacts.py", owner), (".gitattributes", attrs)):
        if text is not None:
            os.makedirs(os.path.dirname(os.path.join(proj, rel)), exist_ok=True)
            with open(os.path.join(proj, rel), "w", encoding="utf-8",
                      newline="\n") as fh:
                fh.write(text)
    for new_name, data in new_files:
        with open(os.path.join(proj, "src", new_name), "wb") as fh:
            fh.write(data)
    argv = (argv_of(mpath, proj) if argv_of is not None
            else [mpath, "brief", "P1.1", "--role", "reviewer"]
            + (["--session"] if session else []) + list(extra))
    code, said = _cli(argv, proj)
    path = os.path.join(proj, ".claude", "state", "briefs", "P1.1",
                        "20260101T000000Z.reviewer.md")
    if code != M.E_OK or not os.path.isfile(path):
        return "no brief written (%r): %s" % (code, said)
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _beside_gate_cases(check):
    """(bgb) The brief of a reviewer launched beside the task gate says the
    gate is running over the tree it reads and is deliberately not an input,
    and prints no earlier run - one taken over a tree the round replaced
    would read as this round's. The twin without the flag still prints the
    recorded run; the flag without `--session` is refused. And the command
    line `drive-phase.py` builds for that reviewer (`brief_args`) is one this
    lookup takes, writing the beside brief - a flag renamed on either side
    reads as this case going red."""
    root = _harness.fixture_root("audit-lookup-bgb-")
    old = {"runId": "run-old-7", "status": "passed", "at": "2026-01-01T00:00:00Z"}
    drive = _loader.load_script("drive-phase.py", "drive_phase_bgb", cache=False)

    def driven(mpath, proj):
        return drive.brief_args({"manifest": mpath, "project": proj},
                                {"id": "P1.1"}, "reviewer", True)
    try:
        dispatched = _tn_brief(root, "driven", "Make the split strict.",
                               evidence=old, argv_of=driven)
        beside = _tn_brief(root, "beside", "Make the split strict.",
                           extra=["--beside-gate"], evidence=old)
        plain = _tn_brief(root, "plain", "Make the split strict.", evidence=old)
        refused = _tn_brief(root, "nosession", "Make the split strict.",
                            session=False, extra=["--beside-gate"])
    finally:
        _harness.remove_tree(root)
    section = beside.split("## The recorded gate run", 1)[-1].split("\n## ", 1)[0]
    check("bgb1 the beside reviewer's brief says the gate runs beside it over "
          "this tree, that its verdict is deliberately not an input and not a "
          "reason for cannot-tell, and names no earlier run: %r" % (section,),
          "running beside this review" in section
          and "deliberately not an input" in section
          and "`cannot-tell`" in section and "run-old-7" not in beside)
    check("bgb2 THE TWIN: without --beside-gate the same task's brief prints "
          "its recorded run: %r" % (plain[:80],),
          "runId run-old-7, status passed" in plain
          and "running beside this review" not in plain)
    check("bgb3 --beside-gate without --session writes no brief: %r"
          % (refused[:120],), refused.startswith("no brief written (%r)"
                                                 % (M.E_USAGE,)))
    check("bgb4 the command line drive-phase's dispatch builds for a reviewer "
          "beside the gate is taken, and writes the beside brief: %r"
          % (dispatched[:160],),
          dispatched.count("running beside this review") == 1
          and "run-old-7" not in dispatched)


_UC_NOTHING = ("def _one_declared():", "def _one_declared():")
_UC_STAMP = re.compile(r"^Computed by audit-lookup\.py brief .* at \S+, plugin",
                       re.M)


def _unchanged_brief_cases(check):
    """(uc) The reviewer brief of a task whose declared work carries no change
    since its start says so, names the basis, and asks whether the intent
    already holds at HEAD. Three twins stay quiet for three different
    wrong implementations: a declared change (a section always written),
    a start no history leads to (a reading of `cannot-tell` taken as
    unchanged), and no recorded start at all (the whole history read as the
    attempt's span)."""
    root = _harness.fixture_root("audit-lookup-uc-")
    title = "## %s" % (M.UNCHANGED_TITLE,)
    try:
        held = _tn_brief(os.path.join(root, "a"), "p", "Make the split strict.",
                         edit=_UC_NOTHING, start="base")
        landed = _tn_brief(os.path.join(root, "b"), "p", "Make the split strict.",
                           start="base", landed_by="P1.2")
        changed = _tn_brief(os.path.join(root, "c"), "p", "Make the split strict.",
                            start="base")
        unread = _tn_brief(os.path.join(root, "d"), "p", "Make the split strict.",
                           edit=_UC_NOTHING, start="orphan")
        unrecorded = _tn_brief(os.path.join(root, "e"), "p",
                               "Make the split strict.", edit=_UC_NOTHING)
        plain = _tn_brief(os.path.join(root, "f"), "p", "Make the split strict.")
    finally:
        _harness.remove_tree(root)
    section = held.split(title + "\n", 1)[-1].split("\n## ", 1)[0]
    check("uc1 a task whose declared work carries no change since its start "
          "gets one section saying so, naming the commit the file was last "
          "changed in, asking whether the intent already holds at HEAD, and "
          "telling `matches` it means nothing was owed: %r" % (section,),
          held.count(title) == 1
          and re.search(r"^- src/refund\.py is unchanged since [0-9a-f]{12}$",
                        section, re.M) is not None
          and "no change since the task started" in section
          and "already hold at HEAD" in section
          and "nothing was owed" in section and "`diverges`" in section
          and "## The diff" in held
          and held.index(title) < held.index("## The diff"))
    landed_section = landed.split(title + "\n", 1)[-1].split("\n## ", 1)[0]
    check("uc2 a declared file another task of the plan landed in the span is "
          "unchanged for this task, and the basis names that task and its "
          "commit: %r" % (landed_section,),
          landed.count(title) == 1
          and re.search(r"^- src/refund\.py was already landed by P1\.2 in "
                        r"[0-9a-f]{12}$", landed_section, re.M) is not None)
    check("uc3 THE TWIN: a task with a declared change gets no section and "
          "none of its words: %r" % (changed[:60],),
          title not in changed and "already hold at HEAD" not in changed
          and "nothing was owed" not in changed)
    check("uc4 THE TWIN: a recorded start no history leads to cannot be told "
          "from a moved file, so it is no claim of `unchanged`, and no start "
          "recorded reads no span: neither writes the section",
          title not in unread and title not in unrecorded)
    # Byte for byte but for the stamp: the start row a brief reads the head
    # from changes nothing the section is not in.
    check("uc5 THE TWIN: a changed task's brief is the same with and without "
          "a recorded start, but for the stamp line",
          _UC_STAMP.sub("", changed) == _UC_STAMP.sub("", plain))


_GR_UNIT = "python3 tests/test_unit.py"
_GR_TABLET = "python3 tests/test_tablet.py"
_GR_UNCHECKED = ("tests/test_tablet.py: signs in - not checked: the submit's "
                 "command did not run `tests/test_tablet.py`, so the ids bound "
                 "to it were not compared with any printed label")


def _gr_row(steps, run_id="run-gr", status="passed"):
    return {"v": 1, "runId": run_id, "ts": "2026-01-01T00:00:00Z",
            "scope": "task", "taskId": "P1.1", "status": status,
            "failed": [], "steps": steps}


def _gr_task(add, gate):
    def edit(task):
        task["tests"] = {"mode": "tdd", "expectRedFirst": True, "add": add,
                         "gate": gate}
    return edit


def _gr_section(text, title):
    """The lines under the brief's `## title` heading, up to the next one."""
    body = text.split("## %s\n" % (title,), 1)[-1].split("\n## ", 1)[0]
    return body.rstrip("\n").split("\n")


def _recorded_gate_run_cases(check):
    """(gr) The task reviewer's brief lists each step of the recorded gate run
    from its ledger row, words an id the writer's submit did not run by the
    gate step that did, and names the suites no gate step runs."""
    root = _harness.fixture_root("audit-lookup-gr-")
    evidence = {"runId": "run-gr", "status": "failed", "at": "2026-01-01T00:00:00Z"}
    steps = [{"name": _GR_UNIT, "exit": 0, "ran": 4},
             {"name": _GR_TABLET, "exit": 0, "ran": 9},
             {"name": "python3 -m ruff", "exit": 1, "outcome": "failed",
              "failing": ["f%d" % n for n in range(7)],
              "failingBasis": "runner summary",
              "muted": [{"test": "tests/test_old.py", "bugId": "BUG-9",
                         "until": "2027-01-01"}]}]
    gate = [_GR_UNIT, _GR_TABLET, "python3 -m ruff"]
    edit = _gr_task(["tests/test_unit.py: sums"], gate)
    try:
        ran = _tn_brief(root, "ran", "Make the split strict.", evidence=evidence,
                        task_edit=edit, rows=[_gr_row(steps, status="failed")])
        beside = _tn_brief(root, "beside", "Make the split strict.",
                           evidence=evidence, task_edit=edit,
                           extra=["--beside-gate"],
                           rows=[_gr_row(steps, status="failed")])
        lost = _tn_brief(root, "lost", "Make the split strict.", evidence=evidence,
                         task_edit=edit, rows=[_gr_row(steps, run_id="other")])
        first = _tn_brief(root, "claimed", "Make the split strict.",
                          evidence=evidence, claim={"testsAddUnchecked": [
                              _GR_UNCHECKED]},
                          task_edit=_gr_task(["tests/test_tablet.py: signs in"],
                                             [_GR_UNIT, _GR_TABLET]),
                          rows=[_gr_row(steps[:2])])
        unrow = _tn_brief(root, "unrun", "Make the split strict.",
                          evidence=evidence, claim={"testsAddUnchecked": [
                              _GR_UNCHECKED]},
                          task_edit=_gr_task(["tests/test_tablet.py: signs in"],
                                             [_GR_UNIT]),
                          rows=[_gr_row(steps[:1])])
        listed = _tn_brief(
            root, "listed", "Make the split strict.",
            new_files=[("test_extra.py", b"x = 1\n")],
            task_edit=_gr_task(["tests/test_unit.py: sums",
                                "apps/api/test/x.e2e-spec.ts: lists"], [_GR_UNIT]))
        named = _tn_brief(
            root, "named", "Make the split strict.",
            new_files=[("test_extra.py", b"x = 1\n")],
            task_edit=_gr_task(["tests/test_unit.py: sums"],
                               [_GR_UNIT, "python3 src/test_extra.py"]))
    finally:
        _harness.remove_tree(root)
    run = _gr_section(ran, "The recorded gate run")
    check("gr1 the brief lists each step of the recorded run with its exit and "
          "the checks it ran, the failing names cut at the bound with their "
          "basis, and the mute that excused a step: %r" % (run,),
          "- %s exit 0, ran 4" % (_GR_UNIT,) in run
          and "- %s exit 0, ran 9" % (_GR_TABLET,) in run
          and "- python3 -m ruff exit 1 (failed)" in run
          and "  failing (runner summary): f0; f1; f2; f3; f4; and 2 more" in run
          and any(ln.startswith("  muted") and "tests/test_old.py (BUG-9, "
                  "until 2027-01-01)" in ln for ln in run))
    check("gr2 THE TWIN: a reviewer beside the gate is shown no step, and a "
          "run whose ledger row is not there says the steps are not known "
          "instead of listing none: beside=%r lost=%r"
          % (_gr_section(beside, "The recorded gate run")[:2],
             _gr_section(lost, "The recorded gate run")),
          _GR_TABLET not in beside.split("## Gate commands", 1)[0]
          and "- %s exit 0" % (_GR_UNIT,) not in beside
          and _gr_section(lost, "The recorded gate run")[1].startswith(
              "Per-step results are not known: no ledger row carries"))
    tests_add = _gr_section(first, "tests.add")
    word = ("tests/test_tablet.py: signs in - the writer's submit did not run "
            "`tests/test_tablet.py`; gate step %s ran it (exit 0)" % (_GR_TABLET,))
    check("gr3 an id the writer's submit did not run, whose suite a recorded "
          "gate step ran, is worded as run by that step with its exit, and "
          "not as an unrun suite: %r" % (tests_add,),
          "- " + word in tests_add
          and not [ln for ln in tests_add if "so the ids bound" in ln
                   or "verify them yourself" in ln])
    check("gr4 THE TWIN: with no recorded step running that suite the id keeps "
          "the submit's own wording: %r" % (_gr_section(unrow, "tests.add"),),
          "- " + _GR_UNCHECKED in _gr_section(unrow, "tests.add")
          and "ran it (exit" not in unrow)
    unrun = _gr_section(listed, "Suites no gate step runs")
    check("gr5 a suite the task adds and a suite its diff changes, neither "
          "named by a gate step, are listed with the writer prompt's reason "
          "line, and the suite a step names is not: %r" % (unrun,),
          any(ln.startswith("- apps/api/test/x.e2e-spec.ts: no command to run "
                            "it is given") for ln in unrun)
          and any(ln.startswith("- src/test_extra.py: no command to run it is "
                                "given") for ln in unrun)
          and not [ln for ln in unrun if "tests/test_unit.py" in ln])
    check("gr6 THE TWIN: a task whose every suite a step names carries no "
          "such heading at all, not a heading over `none`: %r"
          % (named.count("Suites no gate step runs"),),
          "Suites no gate step runs" not in named)


def mpath_of(root, name):
    """The plan path of a project `_tn_brief` built under `root`."""
    return os.path.join(root, name, "docs", "audit", "audit-plan.json")


def _tn_first_section(text):
    """The brief's `## ` headings, and the lines of the section that follows
    the desired outcome."""
    lines = text.split("\n")
    heads = [ln for ln in lines if ln.startswith("## ")]
    if len(heads) < 2:
        return heads, []
    body = []
    for ln in lines[lines.index(heads[1]) + 1:]:
        if ln.startswith("## "):
            break
        body.append(ln)
    return heads, body


def _tn_listed(body, label):
    """The names listed as bullets under the line starting `label`."""
    starts = [i for i, ln in enumerate(body) if ln.startswith(label)]
    names = []
    for ln in body[starts[0] + 1:] if starts else []:
        if not ln.startswith("- "):
            break
        names.append(ln[2:])
    return names


def _task_named_cases(check):
    """(tn) The task reviewer's brief asks first which names the task text
    spells the diff leaves unchanged, and which contracts sit on the changed
    path - ahead of the intent question and every provenance section."""
    root = _harness.fixture_root("audit-lookup-tn-")
    try:
        text = _tn_brief(root, "named", "Make `_at_head` and `_one_declared()` "
                         "strict; run `python3 -m pytest` after.")
        heads, body = _tn_first_section(text)
        said = (_tn_listed(body, "changed"), _tn_listed(body, "unchanged"))
        check("tn1 the reviewer brief opens, after the desired outcome, with "
              "the task text's names split by the diff: `_one_declared` "
              "changed, `_at_head` unchanged, the command not a name: %r"
              % ((heads[:2], said, text[:200]),),
              heads[:2] == ["## Phase desired outcome", _TN_HEADING]
              and said == (["`_one_declared`"], ["`_at_head`"])
              and any("`diverges`" in ln for ln in body)
              and any("contracts" in ln for ln in body))
        order = [heads.index(h) if h in heads else None for h in (
            _TN_HEADING, "## The intent question", "## tests.add",
            "## The recorded gate run")]
        check("tn2 that section precedes the intent question, tests.add and "
              "the recorded gate run, and the task text and the claim stay "
              "last, adjacent: %r" % ((order, heads),),
              None not in order and order == sorted(order)
              and heads[-2:] == ["## Task",
                                 "## Claim under review (the executor's "
                                 "filed return)"])
        _heads, bare = _tn_first_section(
            _tn_brief(root, "bare", "Make the split strict."))
        check("tn3 THE TWIN: a task text with no backticked name gets the "
              "section saying so, with no list and the contracts question "
              "still asked: %r" % (bare,),
              any("no backticked" in ln for ln in bare)
              and not [ln for ln in bare if ln.startswith(("- ", "changed",
                                                           "unchanged"))]
              and any("contracts" in ln for ln in bare))
        diff = ["`git diff HEAD -- a b`:", "```diff",
                "diff --git a/pkg/mod.py b/pkg/mod.py\n--- a/pkg/mod.py\n"
                "+++ b/pkg/mod.py\n@@ -1,3 +1,3 @@ def kept_in_hunk_head():\n"
                " context_only = 1\n-old = removed_name\n+new = added_name_x",
                "```"]
        got = M.named_split("`pkg/mod.py` `mod.py:12` `removed_name` "
                            "`added_name` `context_only` "
                            "`kept_in_hunk_head` `other/mod.py`", diff)
        check("tn4 a name is changed when an added or removed line mentions it "
              "whole, or it is a path the diff changes; a context line, a hunk "
              "header and a longer word are not mentions: %r" % (got,),
              got == (["pkg/mod.py", "mod.py", "removed_name", "added_name",
                       "context_only", "kept_in_hunk_head", "other/mod.py"],
                      ["pkg/mod.py", "mod.py", "removed_name"]))
        new = M.named_split("`new.py` `pkg/other.py` `absent.py`", diff + [
            M.UNTRACKED_LEAD + "pkg/new.py, pkg/other.py"])
        check("tn6 a declared file git does not track yet is a changed path, "
              "though the diff does not show it: %r" % (new,),
              new[1] == ["new.py", "pkg/other.py"])
        unread = M.named_split("`_at_head`", ["`git diff` exited 128 here"])
        check("tn5 a diff that could not be read gives no split - never every "
              "name as unchanged: %r" % (unread,),
              unread == (["_at_head"], None))
        asked = "Add `new_helper`; `_at_head` and `absent_name` too."
        _heads, body = _tn_first_section(_tn_brief(
            root, "new", asked,
            [("new.py", b"def new_helper():\n    return 1\n")]))
        said = (_tn_listed(body, "changed"), _tn_listed(body, "unchanged"))
        check("tn7 a name spelled only in an untracked declared file is "
              "changed, a name neither it nor the tracked diff spells stays "
              "unchanged, and nothing is called unread: %r" % ((said, body),),
              said == (["`new_helper`"], ["`_at_head`", "`absent_name`"])
              and not [ln for ln in body
                       if "not read" in ln or "Not read" in ln])
        _heads, body = _tn_first_section(_tn_brief(
            root, "unreadable", "Add `new_helper`.",
            [("blob.bin", b"new_helper\x00\x01"),
             ("latin.py", b"new_helper = '\xe9'\n")]))
        said = (_tn_listed(body, "changed"), _tn_listed(body, "unchanged"))
        told = [ln for ln in body if ln.startswith(M.UNREAD_LEAD)]
        check("tn8 a binary untracked file and one that is not UTF-8 are each "
              "named as unread and neither counts as spelling the name: %r"
              % ((said, body),),
              said == ([], ["`new_helper`"]) and len(told) == 1
              and "src/blob.bin" in told[0] and "src/latin.py" in told[0])
        disk = os.path.join(root, "reads")
        os.makedirs(os.path.join(disk, "a-directory"))
        for leaf, size in (("at-cap", M.UNTRACKED_READ_BYTES),
                           ("past-cap", M.UNTRACKED_READ_BYTES + 1)):
            with open(os.path.join(disk, leaf), "wb") as fh:
                fh.write(b"x" * size)
        leaves = ["at-cap", "past-cap", "a-directory", "missing"]
        try:
            os.symlink(os.path.join(disk, "at-cap"), os.path.join(disk, "link"))
            leaves.append("link")
        except (OSError, NotImplementedError, AttributeError):
            pass    # no symlink to make here, so none for git to list either
        texts, why = M._untracked_reading(
            [(leaf, os.path.join(disk, leaf)) for leaf in leaves])
        check("tn9 the read stops at its cap - a file at it is read, one past "
              "it is unread, as are a directory, a missing file and a link: %r"
              % (([len(t) for t in texts], why),),
              [len(t) for t in texts] == [M.UNTRACKED_READ_BYTES]
              and [w.split(" ")[0] for w in why] == leaves[1:])
        crlf = os.path.join(disk, "crlf")
        with open(crlf, "wb") as fh:
            fh.write(b"w = 1\r\nv = 2\r\n")
        read = M._untracked_reading([("crlf", crlf)])
        check("tn10 an untracked file written with CRLF endings reads with LF "
              "ones, on every platform: %r" % (read,),
              read == (["w = 1\nv = 2\n"], []))
    finally:
        _harness.remove_tree(root)


def _function_context_cases(check):
    """(fc) A session's task brief shows each changed function whole, falls
    back to the plain hunk past the byte bound and says so, reads the names
    split off the plain diff, and carries no submit block."""
    root = _harness.fixture_root("audit-lookup-fc-")
    try:
        # Two body lines spell the names the task keeps, far from the edited
        # line: only the function-context hunk carries them, as context.
        body = "".join(
            {5: "    first = _at_head()\n", 35: "    last = _after()\n"}.get(
                i, "    step_%d = %d\n" % (i, i)) for i in range(40))
        before = ("def _at_head():\n    return 1\n\n\n"
                  "def _long_one():\n%s    return 2\n\n\n"
                  "def _after():\n    return 3\n" % (body,))
        edit = ("    step_20 = 20\n", "    step_20 = 21\n")
        text = _tn_brief(root, "whole", "Change `step_20`; keep `_at_head` and "
                         "`_after`.", before=before, edit=edit)
        check("fc1 a one-line change inside a function shows the function's "
              "def line and its last line, and the command says function "
              "context: %r" % (text[text.find("## The diff"):][:300],),
              "git diff --function-context HEAD" in text
              and "\n def _long_one():\n" in text
              and "\n     return 2\n" in text
              and "-    step_20 = 20" in text)
        fc_heads = [ln for ln in text.split("\n") if ln.startswith("## ")]
        check("fc2 the brief has no submit block - the drive files the "
              "reviewer's last message - and ends on the task text then the "
              "claim: %r" % ([ln for ln in text.split("\n")
                              if ln.startswith("## ")],),
              "## Your return" not in text
              and 'drive-phase.py" submit' not in text
              and "submit P1.1 --role reviewer" not in text
              and fc_heads[-2:-1] == ["## Task"]
              and fc_heads[-1].startswith("## Claim under review")
              and text.split("\n## Task\n", 1)[-1]
              .split("\n## Claim under review", 1)[0]
              .endswith("\nChange `step_20`; keep `_at_head` and "
                        "`_after`.\n"))
        # Counted, not found: the title line sits once, directly under the
        # heading and above the description. A brief composed without the task
        # at the call site has no title to print and goes red here, which no
        # case that calls `claim_section` itself can see.
        check("fc2t the composed brief prints the task's title directly under "
              "## Task and above its description, once: %r"
              % (text.partition("\n## Task\n")[2][:80],),
              text.count("\nTitle: split\n") == 1
              and text.partition("\n## Task\n")[2].startswith(
                  "Title: split\n\nChange `step_20`; keep `_at_head` and "))
        agent = _tn_brief(root, "agent", "Change `step_20`; keep `_at_head` "
                          "and `_after`.", before=before, edit=edit,
                          session=False)
        agent_heads = [ln for ln in agent.split("\n") if ln.startswith("## ")]
        check("fc5 a task-mode reviewer brief written for the Agent path "
              "(no --session) keeps its return section, last and after the "
              "claim, with the submit command that files the return - and the "
              "session brief of the same task has neither: %r"
              % (agent_heads,),
              agent_heads[-1:] == ["## Your return"]
              and agent_heads[-2].startswith("## Claim under review")
              and "submit P1.1 --role reviewer" in agent
              and "## Your return" not in text
              and "submit P1.1 --role reviewer" not in text)
        code_w, said_w = _cli([mpath_of(root, "agent"), "brief", "P1.1",
                               "--role", "writer", "--session"],
                              os.path.join(root, "agent"))
        check("fc6 `--session` belongs to the reviewer role alone: a writer "
              "brief asked for it is refused and writes nothing: %r"
              % ((code_w, said_w),),
              code_w == M.E_USAGE and not os.path.exists(os.path.join(
                  root, "agent", ".claude", "state", "briefs", "P1.1",
                  "20260101T000000Z.writer.md")))
        _heads, names = _tn_first_section(text)
        shown = text[text.find("## The diff"):]
        check("fc3 the names split reads the plain diff: `_at_head` and "
              "`_after` stand in the function-context hunk's context lines "
              "(the diff shown holds both, as context) and stay unchanged: %r"
              % (names,),
              "\n     first = _at_head()\n" in shown
              and "\n     last = _after()\n" in shown
              and "+    first" not in shown and "-    first" not in shown
              and _tn_listed(names, "unchanged") == ["`_at_head`", "`_after`"]
              and _tn_listed(names, "changed") == ["`step_20`"])
        big = "".join("    v%d = %d\n" % (i, i) for i in range(12000))
        before2 = ("def _at_head():\n    return 1\n\n\n"
                   "def _huge():\n%s    return 2\n" % (big,))
        text2 = _tn_brief(root, "huge", "Change `v6000`.", before=before2,
                          edit=("    v6000 = 6000\n", "    v6000 = 6001\n"))
        diff2 = text2[text2.find("## The diff"):]
        check("fc4 THE TWIN: a function-context diff past the byte bound falls "
              "back to the plain hunk and the section says so and why: %r"
              % (diff2[:400],),
              "--function-context" not in diff2.split("\n")[1]
              and "not each changed function whole" in diff2
              and str(M.FUNCTION_CONTEXT_BYTES) in diff2
              and "\n def _huge():\n" not in diff2
              and len(diff2) < M.FUNCTION_CONTEXT_BYTES)
    finally:
        _harness.remove_tree(root)


_GF_OWNER = ("import json\n"
             "print('FOLLOWER-OWED ' + json.dumps({'path': 'site/report.html',\n"
             "      'recipe': 'python3 tools/render.py', 'owner': 'render'}))\n")


def _gf_section(text, title):
    """The lines of the brief's `## title` section, or None when it has none."""
    lines = text.split("\n")
    if "## %s" % (title,) not in lines:
        return None
    body = []
    for ln in lines[lines.index("## %s" % (title,)) + 1:]:
        if ln.startswith("## "):
            break
        body.append(ln)
    return body


def _generated_files_cases(check):
    """(gf) A task reviewer's brief carries the source diff and a summary of
    the generated files, never their bytes: a follower-claimed file and an
    attribute-marked one leave the diff, a file whose own diff passes the
    bound is summarised the same way, and a task with only small source
    changes is told nothing new."""
    root = _harness.fixture_root("audit-lookup-gf-")
    try:
        html_was = b"<html>\n" + b"<p>old row</p>\n" * 20 + b"</html>\n"
        html_now = (b"<html>\n<p>NEWROW-007</p>\n" + b"<p>old row</p>\n" * 20
                    + b"</html>\n")
        text = _tn_brief(root, "owned", "Make the split strict.",
                         tracked=[("site/report.html", html_was, html_now)],
                         owner=_GF_OWNER)
        diff = text[text.find("## The diff"):].split("\n## ", 1)[0]
        gen = _gf_section(text, M.GENERATED_TITLE) or []
        row = [ln for ln in gen if ln.startswith("- ")]
        check("gf1 a follower-claimed declared file is out of the diff, which "
              "keeps the source hunks, and is one line under Generated files "
              "naming its path, its bytes before and after, its lines "
              "changed and the owner's recipe: %r" % ((diff[:300], gen),),
              "+def _one_declared(strict=False):" in diff
              and "NEWROW-007" not in text
              and "diff --git a/site/report.html" not in diff
              and len(row) == 1 and row[0].startswith("- `site/report.html`:")
              and "%d bytes before" % (len(html_was),) in row[0]
              and "%d bytes after" % (len(html_now),) in row[0]
              and "1 lines changed" in row[0]
              and "regenerated by `python3 tools/render.py`" in row[0])
        marked = _tn_brief(root, "marked", "Make the split strict.",
                           tracked=[("site/page.html", html_was, html_now)],
                           attrs="site/page.html linguist-generated\n")
        mrow = [ln for ln in (_gf_section(marked, M.GENERATED_TITLE) or [])
                if ln.startswith("- ")]
        check("gf2 a file only .gitattributes marks generated is summarised "
              "and says that no recipe is on record, never a recipe it does "
              "not have: %r" % (mrow,),
              len(mrow) == 1 and "no recipe on record" in mrow[0]
              and "regenerated by" not in mrow[0]
              and "NEWROW-007" not in marked)
        unset = _tn_brief(root, "nodiff", "Make the split strict.",
                          tracked=[("site/page.html", html_was, html_now)],
                          attrs="site/page.html -diff\n")
        check("gf3 a file marked -diff is summarised the same way: %r"
              % (_gf_section(unset, M.GENERATED_TITLE),),
              "NEWROW-007" not in unset and any(
                  "no recipe on record" in ln for ln in
                  _gf_section(unset, M.GENERATED_TITLE) or []))
        big_now = b"".join(b"line %d changed\n" % (i,) for i in
                           range(M.GENERATED_DIFF_BYTES // 8))
        big = _tn_brief(root, "bound", "Make the split strict.",
                        tracked=[("src/data.txt", b"", big_now)])
        brow = [ln for ln in (_gf_section(big, M.GENERATED_TITLE) or [])
                if ln.startswith("- ")]
        check("gf4 a declared file whose plain diff alone passes the bound is "
              "summarised with the bound as its reason and none of its bytes "
              "are in the brief: %r" % (brow,),
              len(brow) == 1 and "- `src/data.txt`:" in brow[0]
              and "past the bound" in brow[0]
              and "line 100 changed" not in big
              and "+def _one_declared(strict=False):" in big)
        plain = _tn_brief(root, "plain", "Make the split strict.",
                          tracked=[("src/small.txt", b"a\n", b"b\n")])
        check("gf5 ALLOW: a task with only small source changes has no "
              "Generated files section and its diff holds every hunk: %r"
              % (plain[plain.find("## The diff"):][:200],),
              _gf_section(plain, M.GENERATED_TITLE) is None
              and "+b" in plain and "+def _one_declared(strict=False):" in plain)
        named = _tn_brief(root, "named", "Add `NEWROW` to the page.",
                          tracked=[("site/report.html", html_was, html_now)],
                          owner=_GF_OWNER)
        split = _tn_first_section(named)[1]
        check("gf6 the names split reads the source diff alone, so a name "
              "only the generated file spells stays unchanged: %r" % (split,),
              _tn_listed(split, "unchanged") == ["`NEWROW`"]
              and _tn_listed(split, "changed") == [])
        repo = os.path.join(root, "commit")
        os.makedirs(os.path.join(repo, "src"))

        def put(rel, data):
            with open(os.path.join(repo, rel), "wb") as fh:
                fh.write(data)

        def git(*argv):
            return _harness.git(repo, *argv, prefix=_NESTED_GIT,
                                timeout=30).strip()
        git("init", "-q")
        put("src/a.py", b"a = 1\n")
        put("src/page.html", html_was)
        git("add", "-A")
        git("commit", "-qm", "base")
        put("src/a.py", b"a = 2\n")
        put("src/page.html", html_now)
        os.makedirs(os.path.join(repo, "tools"))
        put("tools/check-rendered-artifacts.py", _GF_OWNER.replace(
            "site/report.html", "src/page.html").encode("utf-8"))
        git("add", "-A")
        git("commit", "-qm", "work")
        head = git("rev-parse", "HEAD")
        ctx = {"project": repo, "gitRoot": repo}
        said = M._task_commit_diff_lines(ctx, head, ["src/a.py", "src/page.html"])
        body = "\n".join(said)
        check("gf7 the phase brief's per-task diff splits the same way: the "
              "source hunk stays, the claimed file is a line under Generated "
              "files with its sizes and no hunk: %r" % (said,),
              "+a = 2" in body and "NEWROW-007" not in body
              and "Generated files:" in said
              and "- `src/page.html`: %d bytes before, %d bytes after" % (
                  len(html_was), len(html_now)) in body)
        quiet = M._task_commit_diff_lines(ctx, head, ["src/a.py"])
        check("gf8 ALLOW: a task declaring only the source file gets the diff "
              "and no Generated files line: %r" % (quiet,),
              "+a = 2" in "\n".join(quiet)
              and "Generated files:" not in quiet)
    finally:
        _harness.remove_tree(root)


_LU_FILE = "docs/audit/phases/P1.json"


def _lu_row(run_id, ts, status, task="P1.1"):
    return {"v": 1, "runId": run_id, "ts": ts, "scope": "task",
            "taskId": task, "phaseId": "P1", "status": status,
            "durationMs": 10, "gateSource": "task",
            "failed": [] if status == "passed" else ["sweep"],
            "testedState": {"head": "abc123", "scopeDigest": "sha256:s"},
            "steps": [{"name": "sweep", "exit": 0 if status == "passed" else 1,
                       "ran": 3, "measured": "measured", "durationMs": 8}]}


def _lu_project(root):
    """A sharded plan whose task P1.1 holds a MALFORMED newest red record and
    whose ledger holds an OLDER green of it; P1.2's newest is in the ledger."""
    os.makedirs(os.path.join(root, ".claude"))
    os.makedirs(os.path.join(root, "docs", "audit", "phases"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    red = _evio.run_record(_lu_row("LU-RED", "2026-11-18T12:00:00Z", "failed"))
    red["steps"] = 5
    tasks = [{"id": "P1.1", "title": "t", "status": "in_progress",
              _evio.RECORD_KEY: red,
              _evio.POINTER_KEY: _evio.pointer_from_record(red)},
             {"id": "P1.2", "title": "t", "status": "in_progress"}]
    with open(os.path.join(root, _LU_FILE), "w") as fh:
        json.dump({"id": "P1", "title": "one", "status": "in_progress",
                   "testGate": ["sweep"], "tasks": tasks}, fh)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    with open(mpath, "w") as fh:
        json.dump({"meta": {"version": 3}, "phases": [
            {"id": "P1", "title": "one", "shard": "phases/P1.json"}]}, fh)
    _evio.append_row(root, _lu_row("LU-GR0", "2026-11-18T08:00:00Z", "passed"))
    _evio.append_row(root, _lu_row("LU-B", "2026-11-18T09:00:00Z", "passed",
                                   task="P1.2"))
    return mpath


def _unreadable_latest_cases(check):
    """(lu) `run latest` goes through the one newest-or-unreadable answer: for a
    subject whose own newest record would not read it never prints an older
    run as the newest, and names the record; a miss names the plan records
    that would not read beside the ledger files."""
    root = _harness.fixture_root("audit-lookup-lu-")
    try:
        mpath = _lu_project(root)
        code, out = _cli([mpath, "run", "latest", "--task", "P1.1"], root)
        jcode, jout = _cli([mpath, "run", "latest", "--task", "P1.1", "--json"],
                           root)
        try:
            payload = json.loads(jout)
        except ValueError:
            payload = {}
        check("lu1 RED-FIRST: `run latest` for a task whose own newest record "
              "would not read prints no older run as its newest - a miss "
              "naming the plan file and the field, in text and in --json: "
              "%r / %r" % ((code, out[-300:]), (jcode, payload)),
              code == M.E_NOMATCH and "LU-GR0" not in out
              and _LU_FILE in out and "lastRun.steps" in out
              and jcode == M.E_NOMATCH and payload.get("found") is False
              and "LU-GR0" not in jout and _LU_FILE in jout)
        code, out = _cli([mpath, "run", "LU-RED"], root)
        check("lu2 A MISS NAMES THE PLAN RECORDS THAT WOULD NOT READ, as it "
              "names ledger files: the malformed record's own run is not "
              "said to be absent: %r" % ((code, out[-300:]),),
              code == M.E_NOMATCH and _LU_FILE in out
              and "lastRun.steps" in out)
        code, out = _cli([mpath, "run", "latest", "--task", "P1.2"], root)
        gcode, gout = _cli([mpath, "run", "LU-GR0"], root)
        check("lu3 ALLOW: a readable subject beside it answers its newest run, "
              "and a run asked for by its own id is still answered: %r / %r"
              % ((code, out[-200:]), (gcode, gout[-200:])),
              code == M.E_OK and "LU-B" in out and _LU_FILE not in out
              and gcode == M.E_OK and "LU-GR0" in gout)
    finally:
        _harness.remove_tree(root)


def _cut_banner_cases(check):
    """(gb) A tree-changed observation the record cut past its bound is said
    as cut, with the record's own basis - never read as a run that changed
    nothing - and a run that changed nothing still prints no banner."""
    record = _evio.run_record({
        "runId": "GB1", "ts": "2026-11-18T11:00:00Z", "scope": "task",
        "taskId": "P1.1", "phaseId": "P1", "status": "passed", "steps": [],
        "observations": {"coverage": ["src/a.py"],
                         "treeMutated": [" M src/%s.py" % ("m" * 60,)]}})
    cut = dict(record, **{_evio.RECORD_CUT_KEY: ["observations.treeMutated"]})
    cut["observations"] = dict(cut["observations"])
    cut["observations"].pop("treeMutated", None)
    row = _evio.record_row(cut, "task", "P1.1", "P1")
    said = M.gate_banners(row)
    check("gb1 RED-FIRST: the tree-changed observation cut from the record "
          "is said as cut, with the record's basis: %r" % (said,),
          any("TREE CHANGED" in s and "cut" in s
              and "RECORD_MAX_BYTES" in s for s in said))
    clean = _evio.record_row(dict(record, observations={
        "coverage": ["src/a.py"], "treeMutated": []}), "task", "P1.1", "P1")
    check("gb2 ALLOW: a run whose tree did not change prints no banner - the "
          "case that goes red if a missing list were said as cut: %r"
          % (M.gate_banners(clean),), M.gate_banners(clean) == [])


def _unborn_head_entry_cases(check):
    """The head a brief is computed at, on an unborn branch whose tree holds an
    entry git can read as the path `HEAD`: a `HEAD` directory anywhere, a `head`
    file where the filesystem folds case. Plain `rev-parse HEAD` exits 0 there
    and prints the word, which names no commit."""
    root = _harness.fixture_root("audit-lookup-hd-")
    try:
        named = os.path.join(root, "unborn-HEAD-dir")
        folded = os.path.join(root, "unborn-head-file")
        for repo in (named, folded):
            os.makedirs(repo)
            _harness.git(None, "init", "-q", repo)
        os.makedirs(os.path.join(named, "HEAD"))
        with open(os.path.join(folded, "head"), "w", encoding="utf-8") as fh:
            fh.write("not a ref\n")
        plain = subprocess.run(["git", "-C", named, "rev-parse", "HEAD"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        echoed = (plain.returncode, plain.stdout.decode("utf-8", "replace").strip())
        heads = [M._head({"gitRoot": repo}) for repo in (named, folded)]
        check("hd1 an unborn branch whose tree holds a `HEAD` directory or a "
              "`head` file gives the brief no head and a reason - plain "
              "`rev-parse HEAD` is shown to echo the word on that fixture: %r"
              % ((echoed, heads),),
              echoed == (0, "HEAD")
              and [sha for sha, _why in heads] == [None, None]
              and all(why for _sha, why in heads))
        for key, value in (("user.email", "fixture@example.com"),
                           ("user.name", "Fixture"), ("commit.gpgsign", "false")):
            _harness.git(named, "config", key, value)
        with open(os.path.join(named, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("a\n")
        _harness.git(named, "add", "a.txt")
        _harness.git(named, "commit", "-q", "-m", "first")
        sha = _harness.git(named, "rev-parse", "--verify", "-q", "HEAD").strip()
        check("hd2 the other direction: once that tree has a commit the brief's "
              "head is the commit: %r" % ((M._head({"gitRoot": named}), sha),),
              len(sha) == 40 and M._head({"gitRoot": named}) == (sha, None))
    finally:
        _harness.remove_tree(root)


def _conventions_order_cases(check):
    """The executor-skills bullet of manifest-conventions.md names the levels in
    the order `_areas.resolve_skills` resolves them, the file-root level
    between the tagged areas and the task."""
    import _areas
    manifest = {"meta": {"defaultSkills": ["from-plan"],
                         "areas": {"api": {"skills": ["from-area"]}}}}
    resolved = _areas.resolve_skills(
        manifest, {"id": "P1", "area": "api"},
        {"id": "P1.1", "skills": ["from-task"]})
    path = os.path.join(_output.PLUGIN_ROOT, "reference",
                        "manifest-conventions.md")
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    start = text.find("**Executor skills**")
    end = text.find("\n- ", start + 1) if start >= 0 else -1
    bullet = " ".join(text[start:end if end > start else None].split()) \
        if start >= 0 else ""
    at_plan = bullet.find("meta.defaultSkills")
    at_area = bullet.find("meta.areas[tag].skills")
    at_root = bullet.find("whose `root` holds")
    at_task = bullet.find("task.skills")
    check("co1 the conventions bullet for executor skills states the three "
          "levels in the order the resolver applies them, plan default then "
          "each tag's area then the task, and no longer calls the area first: "
          "%r" % (bullet,),
          resolved == ["from-plan", "from-area", "from-task"]
          and 0 <= at_plan < at_area < at_task
          and "area first" not in bullet)
    rooted = _areas.resolve_skills(
        {"meta": {"areas": {"api": {"root": "services/api",
                                    "skills": ["from-root"]}}}},
        {"id": "P1"}, {"id": "P1.1", "files": ["services/api/x.py"],
                       "skills": ["from-task"]})
    check("co2 the same bullet names the file-root level after the tagged areas "
          "and before the task, the order the resolver applies it: %r"
          % ((at_area, at_root, at_task, rooted),),
          rooted == ["from-root", "from-task"]
          and 0 <= at_area < at_root < at_task)


_RK_HEADING = "## Review skill"


def _rk_brief(root, name, phase_extra, meta_extra):
    """The phase brief `audit-lookup.py brief P1 --role phase` writes for
    `_bf_signed_phase()` with `phase_extra` on the phase and `meta_extra` on
    the plan's meta, or "" when none was written."""
    manifest = _bf_signed_phase()
    manifest["phases"][0].update(phase_extra)
    manifest["meta"].update(meta_extra)
    proj = os.path.join(root, name)
    os.makedirs(os.path.join(proj, ".claude"))
    with open(os.path.join(proj, ".claude", "audit.config.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json"}, fh)
    mpath = os.path.join(proj, "docs", "audit", "audit-plan.json")
    os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            M.main([mpath, "brief", "P1", "--role", "phase", "--project", proj])
        except SystemExit:
            pass
    try:
        with open(os.path.join(proj, ".claude", "state", "briefs", "P1",
                               "phase.md"), "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def _rk_section(text):
    """`(headings, body)`: how many review-skill headings `text` holds, and the
    non-blank lines under the first one up to the next heading."""
    lines = text.splitlines()
    headings = [n for n, ln in enumerate(lines) if ln.strip() == _RK_HEADING]
    if not headings:
        return 0, []
    body = []
    for ln in lines[headings[0] + 1:]:
        if ln.startswith("#"):
            break
        if ln.strip():
            body.append(ln)
    return len(headings), body


def _review_skill_brief_cases(check):
    """The phase brief names the review skill `_areas.resolve_review_skill`
    resolves, with the basis it returns, and has no such section when none
    resolves. Each level is set beside a lower one carrying a DIFFERENT name,
    so a second precedence chain that read the levels in another order names
    the wrong skill rather than passing."""
    import _areas
    root = _harness.fixture_root("audit-lookup-rk-")
    area = {"areas": {"api": {"root": "src", "reviewSkill": "area-review"}}}
    try:
        levels = (
            ("rk1", "phase", {"reviewSkill": "phase-review", "area": "api"},
             dict(area, reviewSkill="plan-review"), "phase-review"),
            ("rk2", "area", {"area": "api"},
             dict(area, reviewSkill="plan-review"), "area-review"),
            ("rk3", "meta", {}, {"reviewSkill": "plan-review"}, "plan-review"))
        for cid, name, phase_extra, meta_extra, skill in levels:
            manifest = _bf_signed_phase()
            manifest["phases"][0].update(phase_extra)
            manifest["meta"].update(meta_extra)
            resolved = _areas.resolve_review_skill(manifest, manifest["phases"][0])
            text = _rk_brief(root, name, phase_extra, meta_extra)
            count, body = _rk_section(text)
            others = [s for s in ("phase-review", "area-review", "plan-review")
                      if s != skill and s in text]
            check("%s the phase brief of a phase whose review skill resolves "
                  "from the %s level names that skill once, under one %r "
                  "heading, with the basis the resolver returns (%r), and names "
                  "no skill another level declares: %r"
                  % (cid, name, _RK_HEADING, resolved, (count, body, others)),
                  resolved == (skill, resolved[1]) and resolved[1]
                  and count == 1
                  and len([ln for ln in body if skill in ln]) == 1
                  and any(skill in ln and "basis: %s" % resolved[1] in ln
                          for ln in body)
                  and others == [])
        # The allow direction - the case a section printed unconditionally
        # fails, and the only one that does.
        bare = _rk_brief(root, "none", {}, {})
        stopped = _rk_brief(root, "null", {"area": "api"},
                            {"areas": {"api": {"root": "src", "reviewSkill": None}},
                             "reviewSkill": "plan-review"})
        resolved_null = _areas.resolve_review_skill(
            {"meta": {"areas": {"api": {"reviewSkill": None}},
                      "reviewSkill": "plan-review"}}, {"area": "api"})
        check("rk4 a phase with no review skill at any level gets a written "
              "phase brief with NO review-skill section: %r"
              % ((len(bare), _rk_section(bare)),),
              bare != "" and _rk_section(bare) == (0, [])
              and "review skill" not in bare.lower())
        check("rk5 a phase whose area sets reviewSkill null - the resolver "
              "stops there (%r) though meta.reviewSkill is set - gets a written "
              "brief with NO review-skill section and never names the plan's "
              "skill: %r" % (resolved_null, (len(stopped), _rk_section(stopped))),
              resolved_null == (None, "area api")
              and stopped != "" and _rk_section(stopped) == (0, [])
              and "plan-review" not in stopped)
        # The field the section asks for is the one `drive-phase.py submit`
        # reads, so a rename on either side reads as this case going red.
        drive = _loader.load_script("drive-phase.py", "drive_phase_rk",
                                    cache=False)
        _count, body = _rk_section(_rk_brief(root, "field", {},
                                             {"reviewSkill": "plan-review"}))
        asks = [ln for ln in body if "`%s`" % (drive.INVOKED_FIELD,) in ln]
        check("rk6 the review-skill section asks, on one line, for the skill to "
              "be named in the return's `%s` field and says submit refuses a "
              "phase return that does not name it: %r"
              % (drive.INVOKED_FIELD, body),
              len(asks) == 1 and "submit" in asks[0] and "refuses" in asks[0]
              and drive.INVOKED_FIELD == "skillsInvoked")
        field = "`%s`" % (drive.UNAVAILABLE_FIELD,)
        written = _rk_brief(root, "unavailable", {}, {"reviewSkill": "plan-review"})
        _count, body = _rk_section(written)
        tells = [ln for ln in body if field in ln and "submit" in ln
                 and "files" in ln and "med finding" in ln]
        rules = [ln for ln in written.splitlines() if ln.startswith("The rules")]
        bare_rules = [ln for ln in bare.splitlines() if ln.startswith("The rules")]
        check("rk7 the review-skill section tells a reviewer whose Skill tool "
              "will not load the skill to say so in %s, which submit files with "
              "a med finding; the header says the brief adds both fields to the "
              "agent file's shape, and a brief with no review skill keeps the "
              "plain header: %r" % (field, (tells, rules, bare_rules)),
              len(tells) == 1 and drive.UNAVAILABLE_FIELD == "skillUnavailable"
              and len(rules) == 1 and field in rules[0]
              and "`skillsInvoked`" in rules[0]
              and bare_rules == ["The rules and the return shape are "
                                 "agents/audit-reviewer.md's."])
    finally:
        _harness.remove_tree(root)


def _owed_red_first_brief_cases(check):
    """The executor's brief asks for a test command after `--` of the task that
    owes a red-first proof, read off the stored `expectRedFirst`: the same tdd
    task with an empty `tests.add` and a gate naming no file, the field being
    all that differs between the two briefs."""




_PG_COMMAND = "python3 -m pytest -x tests/fast"


def _pg_heads(text):
    """The `## Pre-gate` headings of a brief, and the lines under the first
    one up to the next heading - `(count, body)`."""
    lines = text.split("\n")
    heads = [i for i, ln in enumerate(lines) if ln.strip() == "## Pre-gate"]
    body = []
    for ln in lines[heads[0] + 1:] if heads else []:
        if ln.startswith("## "):
            break
        if ln.strip():
            body.append(ln)
    return len(heads), body


def _pre_gate_cases(check):
    """A plan's `meta.buildCommands.preGate` is listed, by the writer's prompt
    and the executor's brief, as a check that must pass before the writer
    returns; a plan without it - or with a near-miss spelling - gets neither a
    section nor a changed byte."""
    base = _wp_manifest()
    withpg = _wp_manifest()
    withpg["meta"]["buildCommands"]["preGate"] = _PG_COMMAND
    base_text = _wp_text(base)
    pg_text = _wp_text(withpg)
    lines = pg_text.split("\n")
    heads = [i for i, ln in enumerate(lines) if "pre-gate" in ln.lower()]
    gate_at = lines.index("Before you finish, check that everything passes:")
    listed = [i for i, ln in enumerate(lines) if ln == "- " + _PG_COMMAND]
    check("pg1 the writer prompt of a plan declaring `preGate` names the pre-gate "
          "ONCE in a heading line and lists its command ONCE, both before the "
          "gate's own 'Before you finish' list: heads=%r listed=%r gate_at=%d"
          % (heads, listed, gate_at),
          len(heads) == 1 and len(listed) == 1
          and heads[0] < listed[0] < gate_at
          and "must pass" in lines[heads[0]])
    # THE ALLOW TWIN of pg1 (over-fire mutation: a section written whatever the
    # plan declares). A plan with no key, and a plan with only near-miss
    # spellings of it, is the baseline byte for byte.
    near = _wp_manifest()
    near["meta"]["buildCommands"].update(
        {"pregate": _PG_COMMAND, "pre-gate": _PG_COMMAND, "PreGate": _PG_COMMAND})
    check("pg2 a plan declaring no `preGate` - or only near-miss spellings of "
          "it - gets the writer prompt it got before the key existed, byte for "
          "byte, with no mention of a pre-gate",
          _wp_text(near) == base_text and "pre-gate" not in base_text.lower())
    # The command is spelled as the gate spells it: through `nodePreamble`.
    pre = _wp_manifest()
    pre["meta"]["buildCommands"]["preGate"] = _PG_COMMAND
    pre["meta"]["nodePreamble"] = "source ~/.nvm/nvm.sh"
    pre_lines = _wp_text(pre).split("\n")
    spelled = _evio.resolved_commands(pre, ["preGate"])[0][1]
    check("pg3 the listed command is the one the gate would run - through "
          "`meta.nodePreamble`, as `resolved_commands` spells it: %r" % (spelled,),
          spelled != _PG_COMMAND and ("- " + spelled) in pre_lines
          and ("- " + _PG_COMMAND) not in pre_lines)
    bad = _wp_manifest()
    bad["meta"]["buildCommands"]["preGate"] = "   "
    bad_lines = _wp_text(bad).split("\n")
    bad_said = [ln for ln in bad_lines if "preGate" in ln]
    check("pg4 a blank `preGate` is said to be unusable in one line naming the "
          "key and listing nothing as a must-pass check - a declared pre-gate "
          "the writer is never told about would read as none declared: %r"
          % (bad_said,),
          len(bad_said) == 1 and "cannot be run" in bad_said[0]
          and not [ln for ln in bad_lines if ln.strip() in ("-", "- ")]
          and "must pass" not in " ".join(bad_said))



if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_audit_lookup.py --selftest\n")
    raise SystemExit(2)
