#!/usr/bin/env python3
"""
Whether the audit trail is complete, computed by reading the plan against the
journal - never remembered by the writer that was supposed to append a row.

The plan holds the newest copy of what happened: the sessions a task ran, the
gate runs it was graded by, the phase's CI run, the drive's stop and answer, the
writer's filed claim. Each of those writers also appends a journal row, and the
row is the copy that survives when the plan's copy is replaced. A row that was
not appended - the journal switched off, a write that failed and was only
warned of, a writer older than the row - leaves the plan holding an event the
trail cannot show. `trail_gaps()` names each one.

WHAT EACH EVENT IS MATCHED BY, so that a row about something else never closes
a gap:

  session   a `sessions[]` entry, by its `sessionId` against a `session.ran`
            row's `session`; an outcome with no session id by its `record`
            path - the same repo-relative path the plan holds, or an absolute
            one ending in it
  gate      a run id the plan holds (a timing stage's, `lastRun`'s, a phase's
            `fullGateRuns[]`, `meta.lastFullRun`) against a row of a gate
            run's action - a moved pointer, a full run or a base run - with
            that `runId`
  ci        `phase.ci.runId` against a `phase.ci` row with that `runId`
  drive     the held `drive.stop` / `drive.answer` against a row of that action
            on that phase recording the same decision - a stop by its
            `decision` and `subject`, an answer by its `word` - stamped no
            earlier than the held `at`. Never by `ts` equal to `at`: the held
            `at` is taken before the write that appends the row, whose `ts` is
            the append, and the row carries no `at` of its own. Not by the
            stop's `basis` or the answer's `reason` either: the journal clips
            long text, so a row's copy can differ from the plan's
  claim     a task's `writerClaim` against its `task.writerClaim` row, by the
            claim's start and round (`_filed_returns.record_row`)

`since` is the plan's `meta.trailSince`: a gap whose event is older than it is
returned apart, in `before`, because the plan does not claim a complete trail
there. A gap whose event carries no time of its own is never put there - it
cannot be shown to be older, so it is not excused.

A plan holding no event at all returns no gap AND `basis` saying it looked at
nothing, so an empty answer is never read as a complete trail.

The same journal rows give a phase's session cost: `trail_cost()` sums the
phase's `session.ran` rows, each session once.

The same session records also place spend: `session_subjects()` maps a session
id to the task or phase it ran for, and `placed_for()` gives the ledger rows
the meter left unattributed that place, at read time.

And they give WHO spent it where the ledger cannot: the ledger is local and
uncommitted, so a clone holds none of another person's rows, while a
`session.ran` row is committed with its `actor.author` and its `modelTokens`.
`journal_sessions()` reads one record per session off those rows, and
`with_journal_sessions()` adds ledger-shaped rows for the sessions the ledger
does not hold - each row marked with the basis it came from, so a session in
both counts once, from the ledger.
"""
import os
import re
import sys

# The path bootstrap: byte-identical in every `.py` under `scripts/`, counted by
# `_output.path_preamble_violations()`. It walks UP to the directory holding
# `_output.py` instead of counting `dirname()` calls, so it does not encode how deep
# this file sits and keeps working if the file is moved into a subdirectory.
# `install_path()` then adds that directory AND every subdirectory of it holding a
# `.py`: the folders are LABELS, NOT NAMESPACES, and every sibling below is still
# reached by a bare basename.
_anchor_dir = os.path.dirname(os.path.abspath(__file__))
while not os.path.isfile(os.path.join(_anchor_dir, "_output.py")):
    _anchor_up = os.path.dirname(_anchor_dir)
    if _anchor_up == _anchor_dir:
        raise ImportError("audit plugin: walked to the filesystem root from %s "
                          "without finding _output.py - the scripts/ anchor is "
                          "gone and no sibling can be imported" % (__file__,))
    _anchor_dir = _anchor_up
if _anchor_dir not in sys.path:
    sys.path.insert(0, _anchor_dir)

import _output  # noqa: E402  (the anchor: install_path, py_files, safe_stdio)

_output.install_path()

import _evidence_io  # noqa: E402  (ACTION_MOVED: the actions a recorded gate run's row carries)
import _filed_returns  # noqa: E402  (the writer's claim: its field, and the row that recorded it)
import _journal_io  # noqa: E402  (the event actions the plan's events are written as)
import _usage_core  # noqa: E402  (the one rule for what session entries cost)

KIND_SESSION = "session"
KIND_GATE = "gate"
KIND_CI = "ci"
KIND_DRIVE = "drive"
KIND_CLAIM = "claim"
KINDS = (KIND_SESSION, KIND_GATE, KIND_CI, KIND_DRIVE, KIND_CLAIM)
LOOKED_AT_NOTHING = ("the plan holds no session, gate run, CI run, drive stop or "
                     "answer, or writer's claim, so there was no event to look "
                     "for a row of - this is not a complete trail")
# The actions whose row records one gate run by its `runId`.
GATE_ACTIONS = tuple(sorted(set(_evidence_io.ACTION_MOVED.values())
                            | set([_journal_io.FULL_RUN_ACTION,
                                   _journal_io.BASE_RUN_ACTION])))
_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


# --- the journal, indexed ----------------------------------------------------

def _details(row):
    details = row.get("details") if isinstance(row, dict) else None
    return details if isinstance(details, dict) else {}


def _dict_rows(rows):
    return [row for row in rows or [] if isinstance(row, dict)]


def _row_index(rows):
    """What each kind of event is looked up by, read once off `rows`."""
    sessions, records, runs, ci, drive = set(), [], set(), set(), []
    for row in rows:
        action, details = row.get("action"), _details(row)
        if action == _journal_io.SESSION_RAN_ACTION:
            if details.get("session"):
                sessions.add(str(details["session"]))
            if details.get("record"):
                records.append(str(details["record"]).replace("\\", "/"))
        elif action in GATE_ACTIONS and details.get("runId"):
            runs.add(str(details["runId"]))
        elif action == _journal_io.PHASE_CI_ACTION and details.get("runId"):
            ci.add((str(details.get("phaseId")), str(details["runId"])))
        elif action in (_journal_io.DRIVE_STOP_ACTION, _journal_io.DRIVE_ANSWER_ACTION):
            drive.append((action, str(details.get("phaseId")), str(row.get("ts")),
                          _drive_key(action, details)))
    return {"sessions": sessions, "records": records, "runs": runs, "ci": ci,
            "drive": drive}


def _drive_key(action, decision):
    """What a drive stop or answer is matched by, read off the row's details
    or the held record alike: the stop's decision and its subject, the
    answer's word."""
    if action == _journal_io.DRIVE_STOP_ACTION:
        return (str(decision.get("decision")), str(decision.get("subject")))
    return (str(decision.get("word")),)


def _drive_logged(drive, action, pid, held):
    """True when a row of `action` on phase `pid` records the decision `held`
    holds, appended at or after the held `at`."""
    key, at = _drive_key(action, held), str(held["at"])
    return any(row[:2] == (action, pid) and row[3] == key and row[2] >= at
               for row in drive)


def _record_logged(records, record):
    """True when a row's record path is the plan's: the same repo-relative
    path, which is what the session writer logs, or an absolute one ending in
    it."""
    wanted = str(record).replace("\\", "/")
    return any(held == wanted or held.endswith("/" + wanted) for held in records)


# --- the plan's events ---------------------------------------------------------

def _event(kind, subject, ref, at, says, logged):
    return {"kind": kind, "subject": subject, "ref": ref, "at": at, "says": says,
            "logged": logged}


def _run_at(record, run_id):
    """The run's own time: the record's `at`/`startedAt`, else the stamp a run
    id opens with, else None."""
    held = record.get("at") or record.get("startedAt")
    if held:
        return held
    found = _STAMP_RE.match(str(run_id))
    return found.group(0) if found else None


def _gate_event(subject, record, index, where):
    run_id = record.get("runId") if isinstance(record, dict) else None
    if not run_id:
        return []
    return [_event(KIND_GATE, subject, str(run_id), _run_at(record, run_id),
                   "%s's gate run %s (%s) has no %s row"
                   % (subject, run_id, where, " / ".join(GATE_ACTIONS)),
                   str(run_id) in index["runs"])]


def _last_run_events(subject, holder, task, index):
    """The gate event of `holder`'s own run record (`task` None for a
    phase's), read through `_evidence_io.held_record`. A record that reader
    refuses still names its run on the problem, and that run still owes a row;
    nothing else of it is read, so its time is the run id's stamp or none."""
    record, problem = _evidence_io.held_record(holder, task)
    if problem is not None:
        record = {"runId": problem.get("runId")}
    return _gate_event(subject, record, index, "lastRun")


def _session_events(task, index):
    tid = str(task.get("id"))
    events = []
    for entry in task.get("sessions") or []:
        if not isinstance(entry, dict):
            continue
        at = entry.get("startedAt")
        if entry.get("sessionId"):
            ref = str(entry["sessionId"])
            events.append(_event(KIND_SESSION, tid, ref, at,
                                 "%s's session %s has no %s row"
                                 % (tid, ref, _journal_io.SESSION_RAN_ACTION),
                                 ref in index["sessions"]))
        elif entry.get("record"):
            ref = str(entry["record"])
            events.append(_event(KIND_SESSION, tid, ref, at,
                                 "%s's outcome with no session id (record %s) "
                                 "has no %s row naming that record"
                                 % (tid, ref, _journal_io.SESSION_RAN_ACTION),
                                 _record_logged(index["records"], ref)))
        else:
            events.append(_event(KIND_SESSION, tid, None, at,
                                 "%s holds a sessions entry naming neither a "
                                 "session id nor a record, so no row can be "
                                 "matched to it" % (tid,), False))
    return events


def _claim_events(task, rows):
    claim = task.get(_filed_returns.WRITER_CLAIM_FIELD)
    if not isinstance(claim, dict):
        return []
    tid = str(task.get("id"))
    ref = "%s round %s" % (claim.get("start"), claim.get("round"))
    found, _digest = _filed_returns.record_row(rows, task, claim)
    return [_event(KIND_CLAIM, tid, ref, claim.get("at") or claim.get("start"),
                   "%s's writer's claim (%s) has no %s row"
                   % (tid, ref, _filed_returns.WRITER_CLAIM_ACTION),
                   found is not None)]


def _task_events(task, index, rows):
    tid = str(task.get("id"))
    events = _session_events(task, index)
    for stage in (task.get("timing") or {}).get("stages") or []:
        if isinstance(stage, dict):
            events += _gate_event(tid, stage, index, "a %s timing stage"
                                  % (stage.get("kind") or "timing",))
    events += _last_run_events(tid, task, task, index)
    return events + _claim_events(task, rows)


def _phase_events(phase, index):
    pid = str(phase.get("id"))
    events = _last_run_events(pid, phase, None, index)
    for run in phase.get("fullGateRuns") or []:
        events += _gate_event(pid, run, index, "fullGateRuns")
    ci = phase.get("ci")
    if isinstance(ci, dict) and ci.get("runId"):
        ref = str(ci["runId"])
        events.append(_event(KIND_CI, pid, ref, ci.get("at"),
                             "%s's CI run %s has no %s row"
                             % (pid, ref, _journal_io.PHASE_CI_ACTION),
                             (pid, ref) in index["ci"]))
    drive = phase.get("drive") if isinstance(phase.get("drive"), dict) else {}
    for key, action in (("stop", _journal_io.DRIVE_STOP_ACTION),
                        ("answer", _journal_io.DRIVE_ANSWER_ACTION)):
        held = drive.get(key)
        if isinstance(held, dict) and held.get("at"):
            events.append(_event(KIND_DRIVE, pid, action, held["at"],
                                 "%s's held %s at %s has no %s row recording "
                                 "that decision" % (pid, key, held["at"], action),
                                 _drive_logged(index["drive"], action, pid, held)))
    return events


def _phases_of(body):
    """The phases `body` carries: a plan document's inline `phases`, or the
    body itself when it is one phase's shard."""
    if not isinstance(body, dict):
        return []
    if isinstance(body.get("phases"), list):
        return [phase for phase in body["phases"] if isinstance(phase, dict)]
    return [body] if "tasks" in body or "id" in body else []


def plan_events(bodies, rows):
    """Every event the plan's `bodies` hold, each with whether `rows` log it."""
    rows = _dict_rows(rows)
    index = _row_index(rows)
    events = []
    for body in bodies or []:
        meta = body.get("meta") if isinstance(body, dict) else None
        if isinstance(meta, dict):
            events += _gate_event("meta", meta.get("lastFullRun"), index,
                                  "meta.lastFullRun")
        for phase in _phases_of(body):
            for task in phase.get("tasks") or []:
                if isinstance(task, dict):
                    events += _task_events(task, index, rows)
            events += _phase_events(phase, index)
    return events


# --- the verdict ---------------------------------------------------------------

def _excused(event, since):
    return bool(since and event["at"] and str(event["at"]) < str(since))


def trail_gaps(bodies, rows, since):
    """`{"gaps", "before", "looked", "basis", "since"}` for the plan's `bodies`
    (plan documents or phase shards) against the journal's `rows`.

    `gaps` and `before` are the events with no row - `before` those older than
    `since`, the plan's `meta.trailSince` - each `{"kind", "subject", "ref",
    "at", "says"}`. `looked` counts the events read, by kind; `basis` is
    LOOKED_AT_NOTHING when that count is zero, else None."""
    events = plan_events(bodies, rows)
    missing = [dict((k, v) for k, v in event.items() if k != "logged")
               for event in events if not event["logged"]]
    looked = dict((kind, sum(1 for event in events if event["kind"] == kind))
                  for kind in KINDS)
    return {"gaps": [gap for gap in missing if not _excused(gap, since)],
            "before": [gap for gap in missing if _excused(gap, since)],
            "looked": looked,
            "basis": None if events else LOOKED_AT_NOTHING,
            "since": since}


# --- spend a ledger row holds no place for -----------------------------------

def claimed_sessions(bodies, rows):
    """`{sessionId: set((phaseId, taskId), ...)}` - every place the plan's
    `sessions[]` entries and the journal's `session.ran` rows name for each
    session. A row naming a task or phase the plan does not hold names no
    place."""
    places, claims = {}, {}
    for body in bodies or []:
        for phase in _phases_of(body):
            pid = str(phase.get("id"))
            places[pid] = (pid, None)
            for task in _dict_rows(phase.get("tasks")):
                tid = str(task.get("id"))
                places[tid] = (pid, tid)
                for entry in _dict_rows(task.get("sessions")):
                    if entry.get("sessionId"):
                        claims.setdefault(str(entry["sessionId"]),
                                          set()).add((pid, tid))
    for row in _dict_rows(rows):
        if row.get("action") != _journal_io.SESSION_RAN_ACTION:
            continue
        details = _details(row)
        place = places.get(str(details.get("taskId") or details.get("phaseId")))
        if details.get("session") and place:
            claims.setdefault(str(details["session"]), set()).add(place)
    return claims


def session_subjects(bodies, rows):
    """`{sessionId: (phaseId, taskId)}`, `taskId` None for a phase's own
    session. A session claimed by more than one place is left out: nothing
    says which of them its spend belongs to."""
    return dict((session, next(iter(places)))
                for session, places in claimed_sessions(bodies, rows).items()
                if len(places) == 1)


def placed_rows(ledger_rows, subjects):
    """`ledger_rows`, each unattributed row of a session in `subjects` replaced
    by a copy carrying that place and the attribution `session`, the word the
    meter writes for a session started for a task. Every other row is handed
    back as it is."""
    def placed(row):
        place = subjects.get(row.get("sessionId"))
        if place is None or (row.get("attr") or "unattributed") != "unattributed":
            return row
        return dict(row, phaseId=place[0], taskId=place[1], attr="session")
    return [placed(row) for row in ledger_rows]


def journal_rows(manifest_path, project_dir=None):
    """The journal's rows kept for THIS manifest
    (`_evidence_io.project_config_for`)."""
    project, config = _evidence_io.project_config_for(manifest_path,
                                                      project_dir=project_dir)
    return _journal_io.read_all(project, config)


def placed_for(manifest, manifest_path, ledger_rows, project_dir=None):
    """`placed_rows` for one plan on disk: its own `sessions[]` and the journal
    kept for THIS manifest (`_evidence_io.project_config_for`). The ledger is
    not rewritten, so a reader that wants the place has to call this; nothing
    enforces that one does. No plan means no task to place on, and the rows
    come back unchanged."""
    if not manifest or not manifest_path:
        return ledger_rows
    return placed_rows(ledger_rows, session_subjects(
        [manifest], journal_rows(manifest_path, project_dir)))


# --- what a phase's sessions cost --------------------------------------------

def _phase_session_rows(rows, pid, tasks):
    """The `session.ran` rows of phase `pid`, oldest first: those naming the
    phase or one of its tasks, and those naming a session one of its tasks
    holds, whose row can carry the id the task had before a move. Ordered by
    the moment each `ts` names (`_evidence_io.oldest_first`) because the
    journal is read file by file, and a resumed run's row can sit in another
    file than its first."""
    tids = set(str(task.get("id")) for task in tasks)
    held = set(str(entry["sessionId"]) for task in tasks
               for entry in _dict_rows(task.get("sessions"))
               if entry.get("sessionId"))

    def ours(row):
        details = _details(row)
        return (str(details.get("phaseId")) == pid
                or str(details.get("taskId")) in tids
                or str(details.get("session")) in held)
    return _evidence_io.oldest_first(
        [row for row in rows
         if row.get("action") == _journal_io.SESSION_RAN_ACTION and ours(row)])


def _unlogged_sessions(rows, tasks):
    """The refs of the sessions `tasks` hold that no row logs, each once; an
    entry naming neither a session id nor a record counts by itself."""
    index = _row_index(rows)
    refs = [event["ref"] for task in tasks
            for event in _session_events(task, index) if not event["logged"]]
    return [ref for at, ref in enumerate(refs)
            if ref is None or ref not in refs[:at]]


def trail_cost(rows, phase):
    """What the sessions of `phase` (its plan dict) cost, read off the
    journal's `rows`: `{"cost", "recorded", "sessions", "unknown", "basis"}`.

    Every `session.ran` row of the phase counts, whatever the session's role or
    purpose. A session is counted ONCE, by its last row: the runner's total
    after `--resume` is the whole session's so far.

    `cost` is None when it cannot be given whole - a session's last row holds
    no cost, a session a task holds has no row, or no session is recorded at
    all. `recorded` is then the sum of what is known (None when nothing is) and
    `unknown` names the sessions that are missing a figure.

    A session is matched to its rows by id, so a resumed run whose own row was
    never appended leaves the earlier total standing: nothing here sees that."""
    rows = _dict_rows(rows)
    pid, tasks = str(phase.get("id")), _dict_rows(phase.get("tasks"))
    entries = [{"sessionId": _details(row).get("session"),
                "cost": _details(row).get("costUsd")}
               for row in _phase_session_rows(rows, pid, tasks)]
    got = _usage_core._session_sum(entries)
    unlogged = _unlogged_sessions(rows, tasks)
    sessions = got["sessions"] + len(unlogged)
    unknown = [e["sessionId"] for e in got["unknown"]] + unlogged
    if not sessions:
        basis = ("no session of %s is recorded, so its cost is unknown"
                 % (pid,))
    elif unknown:
        basis = ("%d of %d session(s) of %s have no recorded cost (a last "
                 "session.ran row without one, or no row), so its cost is "
                 "unknown" % (len(unknown), sessions, pid))
        if got["recorded"] is not None:
            basis += "; the rest sum to %.4g, a floor" % (got["recorded"],)
    else:
        basis = ("sum over %d session(s) of %s, each read off its last "
                 "session.ran row" % (sessions, pid))
    return {"cost": None if unknown or not sessions else got["cost"],
            "recorded": got["recorded"], "sessions": sessions,
            "unknown": unknown, "basis": basis}


# --- who spent it, where the ledger holds no row ----------------------------
LEDGER_BASIS = "ledger"
JOURNAL_BASIS = "journal"


def _actor_author(row):
    """A row's `actor.author` when it is a non-empty string, else None."""
    actor = row.get("actor")
    author = actor.get("author") if isinstance(actor, dict) else None
    return author if isinstance(author, str) and author else None


def journal_sessions(rows):
    """One record per session the journal's `session.ran` rows name:
    `{"sessionId", "author", "tokens", "costUsd", "ts", "taskId", "phaseId"}`,
    in session-id order.

    Each is read off the session's LAST row by the moment its `ts` names
    (`_evidence_io.oldest_first`), as `trail_cost` counts a session: a resumed
    run's row is the whole session so far. So a last row that carries no
    tokens gives a record with none, even when an earlier row had some - the
    earlier figure is a part, not the session. `author` and `tokens` are None
    when the row holds none, and nothing here fills either in. A row naming no
    session is no session's record and is left out."""
    last = {}
    for row in _evidence_io.oldest_first(
            [row for row in _dict_rows(rows)
             if row.get("action") == _journal_io.SESSION_RAN_ACTION]):
        details = _details(row)
        if not details.get("session"):
            continue
        tokens = details.get("modelTokens")
        last[str(details["session"])] = {
            "sessionId": str(details["session"]), "author": _actor_author(row),
            "tokens": tokens if isinstance(tokens, dict) and tokens else None,
            "costUsd": details.get("costUsd"), "ts": row.get("ts"),
            "taskId": details.get("taskId"), "phaseId": details.get("phaseId")}
    return [last[sid] for sid in sorted(last)]


def _whole_tokens(tokens):
    """`{model: {TOKEN_KEYS: int}}` when every model holds every one of the
    ledger's token fields as an int, else None: a block missing a field is not
    a reading of zero, and a session whose figure is not whole adds no row."""
    if not isinstance(tokens, dict) or not tokens:
        return None
    whole = all(isinstance(block, dict) and all(
        isinstance(block.get(key), int) and not isinstance(block.get(key), bool)
        for key in _usage_core.TOKEN_KEYS) for block in tokens.values())
    return tokens if whole else None


def _journal_ledger_rows(record):
    """A record's ledger-shaped rows, one per model. No `msgs`, `maxContext`
    or rate stamp: the journal records none, so a reader prices these at read
    (`_usage_core.priced_at_read`) and never from a figure written here."""
    tokens = _whole_tokens(record["tokens"])
    attr = "session" if record["taskId"] or record["phaseId"] else "unattributed"
    return [dict([("ts", _usage_core.hour_bucket(record["ts"])),
                  ("author", record["author"]),
                  ("sessionId", record["sessionId"]), ("agentId", None),
                  ("agentType", None), ("phaseId", record["phaseId"]),
                  ("taskId", record["taskId"]), ("attr", attr),
                  ("model", model), ("branch", None), ("repo", None),
                  ("basis", JOURNAL_BASIS)]
                 + [(key, tokens[model][key]) for key in _usage_core.TOKEN_KEYS])
            for model in sorted(tokens)]


def with_journal_sessions(ledger_rows, records):
    """The ledger's rows plus ledger-shaped rows for every session of `records`
    (`journal_sessions`) the ledger holds no row of:
    `{"rows", "fromJournal", "noAuthor", "noTokens", "basis"}`.

    Every row carries `basis`: `ledger` on a copy of a ledger row, `journal`
    on one built from a record. A session the ledger holds is counted once,
    from the ledger, whatever the journal says of it - the ledger's rows are
    per turn and per agent, the journal's one total per model.

    What may not count toward a PER-PERSON figure is counted rather than
    filled in: `noAuthor` names every session, of either basis, whose rows
    carry no author - those rows are returned with `author` None, never a
    default name, so a total still holds their tokens and no person does -
    and `noTokens` names each journal session the ledger does not hold whose
    record carries no whole token figure, which adds no row at all.
    `fromJournal` names the sessions the journal's rows were built for."""
    ledger = [row for row in (ledger_rows or []) if isinstance(row, dict)]
    held = set(str(row["sessionId"]) for row in ledger if row.get("sessionId"))
    rows = [dict(row, basis=LEDGER_BASIS) for row in ledger]
    fresh = [record for record in records or []
             if record.get("sessionId") not in held]
    no_tokens = [record["sessionId"] for record in fresh
                 if _whole_tokens(record.get("tokens")) is None]
    built = [record for record in fresh if record["sessionId"] not in no_tokens]
    for record in built:
        rows.extend(_journal_ledger_rows(record))
    no_author = sorted(set(str(row["sessionId"]) for row in rows
                           if row.get("sessionId") and not row.get("author")))
    basis = ("%d session(s) from the ledger, %d from the journal's session.ran "
             "rows" % (len(held), len(built)))
    if no_tokens:
        basis += ("; %d journal session(s) carry no whole token figure and add "
                  "nothing" % (len(no_tokens),))
    if no_author:
        basis += ("; %d session(s) carry no author and count toward no person"
                  % (len(no_author),))
    return {"rows": rows,
            "fromJournal": [record["sessionId"] for record in built],
            "noAuthor": no_author, "noTokens": no_tokens, "basis": basis}


# --- one plan, as the doctor and the gate grade it ---------------------------
TRAIL_OFF = ("journal.enabled is false: the trail is switched off, so no event "
             "was checked for its row - this is not a complete trail")


def plan_trail(manifest, rows):
    """`trail_gaps` for one assembled plan under its own `meta.trailSince`.

    A plan recording none claims no complete trail yet - no start has stamped
    the boundary - so every gap is returned in `before` and none in `gaps`."""
    meta = manifest.get("meta") if isinstance(manifest, dict) else None
    since = meta.get("trailSince") if isinstance(meta, dict) else None
    found = trail_gaps([manifest], rows, since)
    if since:
        return found
    return dict(found, gaps=[], before=found["gaps"])


def before_line(found):
    """The sentence for the gaps `plan_trail` does not grade, or None."""
    if not found["before"]:
        return None
    where = ("older than meta.trailSince (%s), where the plan does not claim a "
             "complete trail" % (found["since"],) if found["since"] else
             "and the plan records no meta.trailSince, so it claims no complete "
             "trail yet")
    return ("%d event(s) have no row, %s" % (len(found["before"]), where))
