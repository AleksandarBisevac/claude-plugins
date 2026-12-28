"""Which uncommitted change in a task's declared files another started task
holds - the one reading `start --adopt` refuses by and the task commit's
paste-ready `--adopt` hint is spelled from, so the hint never offers a path the
start then refuses.

A path is held when another not-done task that has spent an attempt (blocked,
or in_progress) declares it, unless the journal and the filed returns show its
bytes are the starting task's own work (`held_reading`). The journal readers
below are that evidence: the status changes a task went through, which of them
are one change written twice, and whether a filed return was written while its
task ran.
"""
import os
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

import _evidence_io  # noqa: E402  (where a manifest's evidence directory lives)
import _filed_returns as _fr  # noqa: E402  (a filed return's path, shape and filing row)
import _invariants  # noqa: E402  (the journal actions that record a state)
import _journal_io  # noqa: E402  (read_all, row_moment: the journal's rows and their moments)
import _loader  # noqa: E402  (load_hooks_config: plan-to-git spelling of a declared entry)
import _manifest_io as _mio  # noqa: E402  (tasks_by_id, recorded_attempt)
import _manifest_vocab as _vocab  # noqa: E402  (one reading of a `files` entry's line suffix)
import _scoped_commit  # noqa: E402  (status_paths: the NUL-separated git status)
import _task_outputs as _touts  # noqa: E402  (covers: a declared entry over a path)
import _tree_stamp  # noqa: E402  (the per-path digests a record holds)
import _worktrees  # noqa: E402  (a task tree's provenance)


# --- the journal a CLI row is read with ---
def journal_cfg(config, mpath, project):
    """The journal config a CLI row is written AND read with - one answer, so a
    reader looking for the rows this file wrote looks where they were written.
    A project with a config keeps its own; one without gets `manifestPath` pinned
    to where the named manifest is, so the journal lands beside it."""
    return None if config else {"manifestPath": _output.posix_rel(mpath, project)}


# --- the held reading ---
# `held_reading`'s default for `rows`: read the journal itself. None is a
# journal that could not be read, which releases nothing, so it cannot also
# mean "not given".
READ_ROWS = ("read the journal",)


def held_reading(project, git_root, plan, node, mpath=None, config=None,
                  rows=READ_ROWS, dirty=None):
    """`(held, released)` - `held` is `[(path, task id, status, attempt)]`, a
    git-root-relative path of `node`'s declared files holding an uncommitted
    change paired with each other not-done task, having spent an attempt, that
    declares it; `released` is `[(path, task id, basis)]` for each pairing it
    did not charge, with the evidence. With no `mpath` nothing is released.

    `dirty` names the changed paths when the caller has already read them (the
    task commit, whose refusal lists them); None reads `git status` over the
    declared files here.

    ATTRIBUTION IS PER PATH AND BY EVIDENCE: a held path is released only when
    `_own_work_paths` shows its bytes are the starting task's own filed work
    and that no other declarer could have written into them. Anything else -
    a declarer's task tree elsewhere included, which says where its work was
    meant to go and not where its bytes are - stays charged, and so does every
    question that cannot be answered: a journal that will not read, a return
    with no filing row, a stamp that does not parse, an exception anywhere in
    the reading."""
    if dirty is None:
        mine = declared_rels(project, git_root, node)
        dirty = (porcelain_paths(git_root, mine) or []) if mine else []
    if not dirty:
        return [], []
    holders = [t for t in _mio.tasks_by_id(plan).values()
               if isinstance(t, dict) and t.get("id") != node.get("id")
               and t.get("status") in ("blocked", "in_progress")
               and (_mio.recorded_attempt(t) or 0) > 0]
    held = [(path, str(t.get("id")), t.get("status"), _mio.recorded_attempt(t))
            for path in dirty for t in holders
            if any(_touts.covers(f, path)
                   for f in declared_rels(project, git_root, t))]
    if not held or not mpath:
        return held, []
    if rows is READ_ROWS:
        rows = filing_rows(project, config, mpath)
    try:
        vouched = _own_work_paths(project, git_root, mpath, config, plan, node,
                                  held, rows)
    except Exception:
        vouched = {}
    released = [(h[0], h[1], vouched[h[0]]) for h in held if h[0] in vouched]
    return [h for h in held if h[0] not in vouched], released


# --- the journal evidence a release rests on ---
# The writer `hooks/journal-writes.py` stamps on every row it appends (its
# `_actor`), and the action of its edit row - the one carrying its diff of a
# plan file after a tool call (`_manifest_rows`); the rows that diff derives
# (`task.blocked`, `task.complete`) are appended straight after it, under a
# copy of its actor, to the same file.
_HOOK_VIA = "hook"
_HOOK_PRIMARY = "manifest.edit"

# The marks journal-writes.py writes in the details of every row it builds
# from a diff (`_call_marks` there). `callBegan` is when the hook's own tool
# call began with the diff's `from` side standing, in the `ts` spelling,
# floored to the second: a start the hook ties to the call by its
# `tool_use_id` - on the sweep lane the call's PreToolUse record, raised to
# the slot's read when that is later; on the edit lane the read of the slot
# that call's PreToolUse wrote - and None when it could tie none. `hookRun` is
# one id an edit row shares with the rows it derives. A row whose details lack
# the `callBegan` key says nothing about its start: written before the hook
# recorded one, written since by an older copy of the hook still running
# somewhere, or appended through a journal whose allow-list dropped the key.
_HOOK_BEGAN = "callBegan"
_HOOK_RUN_ID = "hookRun"

# The window, read two ways and proving an echo in neither. For a row that
# carries no start it is the whole reading, kept so the history keeps its
# answers: those rows were folded inside it before the start was recorded. For
# a row that does, it is a ceiling only: a call that began before the verb's
# row may have run on while the task moved away and back, which its diff
# cannot show, and the window caps that blind stretch at the one rows without
# a start are read with. It counts a Bash call at the most Claude Code's Bash
# tool takes as its `timeout`, 600000 ms, plus the PostToolUse timeout
# hooks.json gives journal-writes.py; a permission wait, an MCP call, a host's
# raised Bash cap and the pause before the hook starts are counted by neither,
# and a row inside it may still come from a later call of the same session.
_BASH_CALL_CAP_SECONDS = 600
_ECHO_HOOK_TIMEOUT_SECONDS = 10
_ECHO_WINDOW_SECONDS = _BASH_CALL_CAP_SECONDS + _ECHO_HOOK_TIMEOUT_SECONDS


def _row_origin(row):
    """`(via, sessions, file, action)` - who wrote `row`, under which session
    names, and the journal file it was read from: what `_status_chain` reads
    to tell one change written twice from two changes the journal holds."""
    actor = row.get("actor") if isinstance(row.get("actor"), dict) else {}
    sessions = tuple(sorted(set(str(actor.get(key))
                                for key in ("sessionId", "envSessionId")
                                if actor.get(key))))
    return (actor.get("via"), sessions, row.get("_file"), row.get("action"))


def _call_marks(row):
    """`(began, run)` - the moment `row`'s `callBegan` names (None when it is
    None or does not read as a moment) and its `hookRun` (None when absent) -
    or None when `row`'s details lack the `callBegan` key: a row from before
    the hook recorded starts, from an older copy of the hook, or through a
    journal that dropped the key (see `_HOOK_BEGAN`)."""
    details = row.get("details") if isinstance(row, dict) else None
    if not isinstance(details, dict) or _HOOK_BEGAN not in details:
        return None
    began = details.get(_HOOK_BEGAN)
    run = details.get(_HOOK_RUN_ID)
    return (_journal_io.row_moment({"ts": began})
            if isinstance(began, str) else None,
            str(run) if isinstance(run, str) and run else None)


def _hook_run(row, index, before):
    """The row index of the hook edit row whose run `row` belongs to, given
    `before`, the run of the row before it in its own journal file: the hook
    appends its edit row and then the rows that edit derives, so a hook row
    other than an edit row continues the run before it, and any other writer's
    row ends it. None when `row` is in no run. Read by adjacency, so it is the
    reading for rows that carry no `hookRun` only: a row of another writer
    stamped in the run's second can be read between the two and end it."""
    via, _sessions, _name, action = _row_origin(row)
    if via != _HOOK_VIA:
        return None
    return index if action == _HOOK_PRIMARY else before


def _status_events(rows, tid):
    """`[(moment, row index, from, to, origin)]` - every status change the
    journal records for `tid`, in the journal's order: a `status` entry in a
    row's `changes`, and the drive's `task.blocked` row; `origin` is
    `_row_origin`'s with the row's hook run (`_hook_run`) and its marks
    (`_call_marks`) after it. None when
    a row carrying one names no readable moment - an order that cannot be read
    is no evidence."""
    out, runs = [], {}
    for index, row in enumerate(rows):
        if isinstance(row, dict):
            runs[row.get("_file")] = _hook_run(row, index,
                                               runs.get(row.get("_file")))
        details = row.get("details") if isinstance(row, dict) else None
        if not isinstance(details, dict):
            continue
        found = [(c.get("from"), c.get("to"))
                 for c in details.get("changes") or []
                 if isinstance(c, dict) and c.get("field") == "status"
                 and str(c.get("id")) == tid]
        if (row.get("action") == "task.blocked"
                and str(details.get("taskId")) == tid):
            found.append((details.get("from"), "blocked"))
        if not found:
            continue
        moment = _journal_io.row_moment(row)
        if moment is None:
            return None
        origin = _row_origin(row) + (runs.get(row.get("_file")),
                                     _call_marks(row))
        out += [(moment, index, was, now, origin) for was, now in found]
    return out


def _start_keys(rows, tid):
    """The return keys of every start the journal records for `tid` - each
    `startedAt` a row set, spelled as `_fr.return_start_key` names a return."""
    keys = set()
    for row in rows:
        details = row.get("details") if isinstance(row, dict) else None
        for c in (details or {}).get("changes") or [] if isinstance(
                details, dict) else []:
            if (isinstance(c, dict) and c.get("field") == "startedAt"
                    and str(c.get("id")) == tid and c.get("to")):
                keys.add(_fr.return_start_key(c.get("to")))
    return keys


def _origin(event):
    """An event's `_row_origin`, hook run and marks; an event built without
    one names no writer, and nothing about it can be proved an echo."""
    return event[4] if len(event) > 4 else (None, (), None, None, None, None)


def _one_tree(name, was_name):
    """Whether two journal files are one writer's in one tree: the name with
    its month taken off (`_journal_io.writer_of`) - the session, and a linked
    worktree's key after it - so a run across a month's end stays one."""
    return (name is not None and was_name is not None
            and _journal_io.writer_of(str(name))
            == _journal_io.writer_of(str(was_name)))


def _echoes(event, last):
    """Whether `event` is provably the journal-writes hook's record of the
    change the row before it (`last`) recorded: the same `from` and `to`,
    written by the hook, in the same tree's journal file as `last`, and
    either

      - after the row of the writer whose write the hook diffed, a named
        writer other than the hook, when both of these hold:
          * the row records (`callBegan`) that its call began, with its
            `from` standing, in a second EARLIER than `last`'s. This proves
            the `from` is the state before `last`'s write, so the change the
            row records holds the verb's rather than a restart begun after
            it. Both stamps are floored to the second, so a start inside
            `last`'s own second may have followed the write and is not
            read as before it. That is an accepted cost, not a hole: an echo
            whose call began in the verb row's own second answers
            can't-tell, which releases nothing;
          * the row is at most `_ECHO_WINDOW_SECONDS` after `last`. This
            proves nothing about the echo. A call that began before the verb
            row and ran on could have seen the task move away and back while
            it ran, and a diff of its two ends cannot show that; the bound
            caps that blind stretch at the window rows without a start are
            read with, so a marked row is never read more loosely than one
            without a start.
        Its edit row, or a row that edit row derived when the edit row's list
        of changes was clipped before reaching this task; or
      - a derived row naming the `hookRun` of the hook edit row before it:
        one run of the hook wrote both, whatever row was read between them.

    The hook's row names as its `from` the plan as of its own call's start,
    so a row whose call began after the verb's row says the task was in that
    state again - a change the journal does not hold. A row whose
    `callBegan` is None - the hook could tie no start to its call - folds
    into no named writer's row; the `hookRun` binding of a derived row does
    not read the start. A second edit row of the hook is never an echo - each
    records a write of its own. A row whose details lack the `callBegan` key
    is read by `_echoes_unstarted`."""
    via, _sessions, name, action, _run, marks = _origin(event)
    was_via, _was_sessions, was_name, was_action, _was_run, was_marks = \
        _origin(last)
    if via != _HOOK_VIA or event[2] is None or event[2:4] != last[2:4] \
            or not _one_tree(name, was_name):
        return False
    if marks is None:
        return _echoes_unstarted(event, last)
    began, run = marks
    if was_via not in (None, "unknown", _HOOK_VIA):
        return (began is not None and began < last[0]
                and 0 <= event[0] - last[0] <= _ECHO_WINDOW_SECONDS)
    return (action != _HOOK_PRIMARY and was_via == _HOOK_VIA
            and was_action == _HOOK_PRIMARY and run is not None
            and was_marks is not None and run == was_marks[1])


def _echoes_unstarted(event, last):
    """`_echoes`' reading for a hook row whose details lack the `callBegan`
    key - written before the hook recorded starts, by an older copy of the
    hook, or through a journal that dropped the key. It is the reading those
    rows had, kept so the history keeps its answers, with one change:
    `_echoes` asks `_one_tree` before it reaches here, so a hook row in
    another tree's journal file, which this reading once folded after a named
    writer's row, now never folds. The reading: after a named writer's row
    under a session name the hook's row also carries, at most
    `_ECHO_WINDOW_SECONDS` later; or a derived row in
    the run of the edit row before it (`_hook_run`), in the same file under
    the same session names, at most `_ECHO_HOOK_TIMEOUT_SECONDS` later. A gap
    cannot show which call the row came from, so a later call of the same
    session inside the window folds too; only the recorded start tells them
    apart."""
    via, sessions, name, action, run, _marks = _origin(event)
    was_via, was_sessions, was_name, was_action, _was_run, _was_marks = \
        _origin(last)
    gap = event[0] - last[0]
    if was_via not in (None, "unknown", _HOOK_VIA):
        return (bool(set(sessions) & set(was_sessions))
                and 0 <= gap <= _ECHO_WINDOW_SECONDS)
    return (action != _HOOK_PRIMARY and was_via == _HOOK_VIA
            and was_action == _HOOK_PRIMARY
            and name is not None and name == was_name
            and sessions == was_sessions
            and run is not None and run == last[1]
            and 0 <= gap <= _ECHO_HOOK_TIMEOUT_SECONDS)


def _ordered_seconds(events):
    """`events` with every second whose rows came from more than one journal
    file put in the one order those rows can be read in, or None when they
    have none.

    `_journal_io.read_all` breaks a tie of moments by file NAME, and a name
    says nothing about which writer wrote first (`_filed_while_running` meets
    the same limit). Rows of one file keep that file's order, the order they
    were appended in. Rows of several files in one second are readable only
    when they all record the same change: any order is then the same chain,
    and the other writers' rows go before the hook's, so an echo follows the
    row it echoes. Two different changes in such a second answer nothing."""
    out, start = [], 0
    while start < len(events):
        end = start
        while end < len(events) and events[end][0] == events[start][0]:
            end += 1
        group = events[start:end]
        if len(set(_origin(e)[2] for e in group)) > 1:
            if len(set(e[2:4] for e in group)) > 1:
                return None
            group = sorted(group, key=lambda e: _origin(e)[0] == _HOOK_VIA)
        out += group
        start = end
    return out


def _status_chain(events):
    """`(chain, unaccounted)` - `events` with every row that records no change
    of its own folded away, and `[(start, end)]` for each span of moments the
    journal cannot account for; None when a link is missing, or when a second
    holds rows with no order to read (`_ordered_seconds`).

    A row folds without a trace when it is provably no new change: a closing
    row naming the state reached and no other (no `from`, or that state as its
    `from`), or the journal-writes hook's echo of the row before it
    (`_echoes`). A closing row between a verb's row and the hook's echo of it
    is not a change, and does not stand between them.

    Any other repeat of the change the chain stands on - the same `from` and
    `to`, with no echo to prove it - is two readings at once: the change
    written again, or a round trip back to `from` the journal never recorded.
    The span from the row it repeats to itself is returned as unaccounted: the
    chain holds outside it under both readings, inside it under neither. A row
    that moves on must start where the chain stands; a `from` of None is
    accepted only for the closing row, since nothing says where a change into
    a different state began."""
    events = _ordered_seconds(events)
    if events is None:
        return None
    chain, unaccounted, last = [], [], None
    for event in events:
        if not chain:
            chain.append(event)
        elif event[3] == chain[-1][3] and event[2] in (None, chain[-1][3]):
            continue
        elif event[2:4] == chain[-1][2:4]:
            if not _echoes(event, last):
                unaccounted.append((chain[-1][0], event[0]))
        elif event[2] != chain[-1][3]:
            return None
        else:
            chain.append(event)
        last = event
    return chain, unaccounted


def _ran_within(events, current, since, until):
    """Whether a task with these `_status_events` was in_progress at any moment
    from `since` to `until` - True, False, or None when the journal cannot say:
    no events at all, a chain with a link missing or a second it cannot order
    (`_status_chain`), a last change that does not end at the task's status
    now - each a change the journal never saw - or a window that touches a
    span `_status_chain` could not account for, where a restart the journal
    missed may lie, unless a recorded change inside the window already says
    running. A second's resolution is all a row carries, so a change in the
    boundary second counts as inside, and so does a span's boundary second."""
    if not events or events[-1][3] != current:
        return None
    folded = _status_chain(events)
    if folded is None:
        return None
    events, unaccounted = folded
    before = [e for e in events if e[0] < since]
    status = before[-1][3] if before else events[0][2]
    if status is None:
        return None
    if any("in_progress" in (e[2], e[3])
           for e in events if since <= e[0] <= until):
        return True
    if any(start <= until and end >= since for start, end in unaccounted):
        return None
    return status == "in_progress"


def _filed_while_running(rows, tid, filing):
    """Whether `tid` was in_progress when the filing row at index `filing` was
    written. A change in the same journal file is ordered by that file's own
    order; one in another file only by its moment, and one in the very second
    of the filing cannot be placed before or after it - so it answers False,
    the reading that releases nothing."""
    events = _status_events(rows, tid)
    if not events:
        return False
    row = rows[filing]
    moment, where = _journal_io.row_moment(row), row.get("_file")
    before = []
    for event in events:
        same_file = rows[event[1]].get("_file") == where
        if same_file and event[1] < filing:
            before.append(event)
        elif not same_file and event[0] < moment:
            before.append(event)
        elif not same_file and event[0] == moment:
            return False
    return bool(before) and before[-1][3] == "in_progress"


def _vouching_return(project, mpath, node, rows, since):
    """`(where, row index, stamp)` for the starting task's newest executor
    return that can vouch for anything, or None - `where` as a reason prints
    it. One that can is: recorded under one of the task's own journaled
    starts; read against its row - the writer's record against the
    `_fr.WRITER_CLAIM_ACTION` row naming it, a return file filed before the
    record existed through the checked read - with that row present and the
    record or bytes the ones it recorded; recorded at or after `since`, the
    start its snapshot was taken at; recorded while the task was in_progress;
    carrying a stamp that parses with a per-path list. The record is the
    newest a task can hold, so it is asked first."""
    tid = str(node.get("id"))
    keys = _start_keys(rows, tid)
    found = _vouching_record(node, rows, since, keys)
    if found is not None:
        return found
    current = return_path(project, mpath, node, "executor")
    folder = os.path.dirname(current) if current else None
    if not folder or not os.path.isdir(folder):
        return None
    suffix = ".executor.json"
    for name in sorted((n for n in os.listdir(folder) if n.endswith(suffix)),
                       reverse=True):
        if name[:-len(suffix)] not in keys:
            continue
        path = os.path.join(folder, name)
        _text, body, problem, unchecked = _fr.read_filed_return_checked(
            path, rows, project)
        row = _fr.already_filed_row(rows, path, project)
        if problem or unchecked or row is None or not isinstance(body, dict):
            continue
        index = next(i for i, r in enumerate(rows) if r is row)
        moment = _journal_io.row_moment(row)
        if moment is None or moment < since:
            continue
        if not _filed_while_running(rows, tid, index):
            continue
        stamp, problem = _tree_stamp.parse_stamp(body.get("stamp"))
        if problem or not isinstance(stamp.get("dirtyPaths"), dict):
            continue
        return "the return %s" % (_output.posix_rel(path, project),), index, stamp
    return None


def _vouching_record(node, rows, since, keys):
    """`_vouching_return`'s answer from the writer's record `node` carries, or
    None when it cannot vouch: its start is not one of `keys`, no row of its
    filing names it or the record hashes otherwise than that row recorded, the
    row is from before `since` or from a moment the task was not in_progress,
    or its stamp does not parse with a per-path list."""
    tid = str(node.get("id"))
    record = node.get(_fr.WRITER_CLAIM_FIELD)
    if not isinstance(record, dict) or not record.get("start") \
            or _fr.return_start_key(record.get("start")) not in keys:
        return None
    index, recorded = _fr.record_row(rows, node, record)
    if index is None or recorded != _fr.record_digest(record):
        return None
    moment = _journal_io.row_moment(rows[index])
    if moment is None or moment < since:
        return None
    if not _filed_while_running(rows, tid, index):
        return None
    body = record.get("return") if isinstance(record.get("return"), dict) else {}
    stamp, problem = _tree_stamp.parse_stamp(body.get("stamp"))
    if problem or not isinstance(stamp.get("dirtyPaths"), dict):
        return None
    return ("the writer's record %s" % (_fr.record_where(node, record),),
            index, stamp)


def _own_work_paths(project, git_root, mpath, config, plan, node, held, rows):
    """`{path: basis}` for each held path (git-root-relative) that is the
    starting task's own filed work, by evidence; `{}` when any of it is
    missing. A path is released only when ALL of these hold:

      * the task's newest vouching return (`_vouching_return`) recorded the
        path's bytes, and they are its bytes now - one per-path digest list
        from `_tree_stamp.take` on each side, the filed one and one taken
        now, so the two are the same arithmetic;
      * the path was clean in the task's start snapshot, the one `start` kept
        from its first attempt, read from the record this clone keeps
        (`_scoped_commit.start_paths`) - so nothing written before the task
        began is inside those bytes; a clone not holding that record releases
        nothing;
      * every other declarer holding the path works in a task tree of its own
        (`_tree_resident`) AND was not in_progress at any moment from that
        start to the filing, by the journal's status rows - so nothing written
        while the task worked is anyone else's.

    THE PREMISE OF THE LAST CONDITION, said because it is one: a declarer
    writes only in the tree its work lives in, and only while it runs. Status
    alone does not hold that in a shared checkout - a declarer the drive
    blocked on a timeout can still have its agent running here, writing - so
    a declarer with no task tree of its own, or whose marker is on the very
    tree the start runs in, is never released, whatever the window says. A
    declarer with a tree elsewhere writes there; the window rules out the
    rest, its attempts that ran beside this one.

    `rows` None is a journal that could not be read: nothing is released."""
    if rows is None:
        return {}
    tid = str(node.get("id"))
    record, _why = _scoped_commit.start_snapshot(node)
    since = (_journal_io.row_moment({"ts": record.get("startedAt")})
             if record is not None else None)
    dirty_then = (_scoped_commit.start_paths(git_root, record)[0]
                  if since is not None else None)
    if dirty_then is None:
        return {}
    found = _vouching_return(project, mpath, node, rows, since)
    if found is None:
        return {}
    where, index, stamp = found
    until = _journal_io.row_moment(rows[index])
    owner, cfg = _evidence_io.project_config_for(mpath, project)
    excluded = sorted(set(_invariants.record_rels(
        os.path.realpath(mpath), None, os.path.realpath(owner),
        os.path.realpath(git_root), config=cfg)))
    now = (_tree_stamp.take(git_root, [], excluded=excluded)[0]
           .get("dirtyPaths"))
    if not isinstance(now, dict):
        return {}
    then = stamp["dirtyPaths"]
    by_id = _mio.tasks_by_id(plan)
    trees = _tree_resident(git_root, sorted(set(h[1] for h in held)))
    out = {}
    for rel in sorted(set(h[0] for h in held)):
        others = sorted(set(h[1] for h in held if h[0] == rel))
        if rel in dirty_then or then.get(rel) is None \
                or then.get(rel) != now.get(rel):
            continue
        if any(o not in trees for o in others):
            continue
        if any(_ran_within(_status_events(rows, o),
                           (by_id.get(o) or {}).get("status"), since, until)
               is not False for o in others):
            continue
        out[rel] = ("its bytes are %s's own filed work - %s, "
                    "filed while it ran, recorded them; the path was clean "
                    "at its start (%s); and %s works in its own task tree "
                    "(%s) and the journal shows it not in_progress from that "
                    "start to the filing"
                    % (tid, where,
                       record.get("startedAt"), ", ".join(others),
                       "; ".join(trees[o] for o in others)))
    return out


def _tree_resident(git_root, task_ids):
    """`{task id: tree}` for each of `task_ids` whose work lives in a task tree
    of its own: a linked worktree of this repository, OTHER than the one
    `git_root` stands in, carrying the marker that names the task - the reading
    `drive-phase.py` adopts a kept tree by (`_worktrees.read_provenance` with
    `expect_task`). The tree the change was read in is left out: a declarer
    whose marker is there works HERE. `{}` when git will not list the
    worktrees or name this one - no declarer then counts as elsewhere."""
    listing = _worktrees.list_worktrees(git_root)
    here = _worktrees.tree_root(git_root).get("root")
    if listing.get("error") or not here:
        return {}
    found = {}
    for tree in listing.get("trees") or []:
        path = tree.get("path")
        if (not path or tree.get("bare") or not os.path.isdir(path)
                or _worktrees.same_tree(path, here)):
            continue
        for tid in task_ids:
            if tid not in found and _worktrees.read_provenance(
                    path, expect_task=tid).get("ours") is True:
                found[tid] = path
    return found


# --- the paths and rows the reading reads ---
def return_path(project, mpath, task, role):
    """Absolute path of `task`'s `role` return for its current start, under THIS
    manifest's evidence directory (`_evidence_io.project_config_for`, the
    resolution every ledger reader makes), or None with no start recorded."""
    proj, cfg = _evidence_io.project_config_for(mpath, project)
    return _fr.return_path(_evidence_io.evidence_dir(proj, cfg), task, role)


def porcelain_paths(git_root, pathspec=()):
    """The paths `git status` lists, untracked files included, or None when git
    could not be asked - which reads apart from `[]`, a tree that is clean.

    `_scoped_commit.status_paths`, the NUL-separated reading: a name with a
    space or a non-ASCII byte comes back unquoted and matches its declared
    entry, and a rename lists both of its names."""
    paths, _why = _scoped_commit.status_paths(git_root, pathspec)
    return paths


def declared_rels(project, git_root, task):
    """The task's `files`, line suffix dropped, relative to the git root; the
    entries outside it are not returned (`_scoped_commit.declared_change`
    names those in its notes)."""
    hc = _loader.load_hooks_config(modname="audit__config")
    rels = [hc.plan_to_git(entry, git_root, project)
            for entry in sorted(set(_vocab._strip_line_suffix(f).strip()
                                    for f in (task.get("files") or [])
                                    if isinstance(f, str) and f.strip()))]
    return [rel for rel in rels if rel is not None]


def filing_rows(project, config, mpath):
    """The journal's full read, which `_fr.read_filed_return_checked` compares a
    return against, or None when it cannot be read - the read then goes on
    unchecked and says so, rather than refusing every close over a journal
    fault."""
    try:
        return _journal_io.read_all(project, journal_cfg(config, mpath, project))
    except Exception:
        return None
