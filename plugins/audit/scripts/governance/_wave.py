"""Which ready tasks may run together, and what an overlap between two is.

A wave is a set of ready tasks whose declared paths are provably disjoint, so
each can be edited in a tree of its own and integrated afterwards. Declared means
both halves a task writes through: its `files` and its honoured `outputs`
patterns - less the files it declared only to answer a reading (`readers`),
which it reads and does not change. The proof is the declaration and nothing else: a task that declares no
files cannot be shown disjoint from anything, so it runs alone. These are pure
functions over task dicts (`id`, `files`, `outputs`) so the driver's wave step,
the integration step and their tests all ask ONE rule; whether an entry covers a
path is `_task_outputs.covers` or `output_covers`, never re-spelled here.

An overlap is graded, not just found. A file two tasks both edit can usually be
merged per path; a lockfile cannot - two machine-written files merged by text
produce a file no tool wrote - so an overlap that reaches one is refused
whatever else it reaches.

This module carries no `--selftest` of its own; its cases live in
`tests/test__wave.py` - see `tests/_harness.py`.

Stdlib only, Python 3.8 compatible.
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

import _task_outputs  # noqa: E402


# --- what is not mergeable -------------------------------------------------------
# Machine-written files whose text cannot be merged by line. A name ending in
# `.lock` covers Cargo.lock, uv.lock, poetry.lock, yarn.lock, Gemfile.lock,
# composer.lock and Pipfile.lock; the rest do not end that way.
NON_MERGEABLE_NAMES = frozenset((
    "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml",
    "bun.lockb", "go.sum",
))


def _bare(entry):
    """The entry as a path: backslashes read as separators, a `:line-range`
    suffix and a trailing slash dropped - the spelling `covers` itself reads."""
    text = re.sub(r":[0-9][0-9,-]*\Z", "", str(entry).replace("\\", "/"))
    return text.rstrip("/")


def is_non_mergeable(path):
    """Whether this path's class cannot be merged by text."""
    name = _bare(path).rsplit("/", 1)[-1]
    return name in NON_MERGEABLE_NAMES or name.endswith(".lock")


def readers(task):
    """The files `task` declared only to answer a reading - each a dated note
    with a `reader` key, the record `audit-task.py scope --files +` keeps when
    the start asks for a file that reads one the task edits - bare, sorted."""
    return sorted(set(_bare(n["reader"]) for n in task.get("notes") or []
                      if isinstance(n, dict) and isinstance(n.get("reader"), str)
                      and _bare(n["reader"])))


def _declared(task):
    """The task's non-blank declared `files` entries, bare, in a stable order,
    without the ones it declared only as readers (`readers`): a file a task
    reads is no file it changes, so two tasks reading one file do not
    overlap. An edit to a reader after all is met at the integration, which
    compares what each tree changed."""
    read_only = set(readers(task))
    return sorted(set(b for b in (_bare(f) for f in (task.get("files") or [])
                                  if isinstance(f, str))
                      if b and b not in read_only))


# --- both halves of what a task declares -----------------------------------------
# A task writes its `files` AND whatever its `outputs` patterns cover - the plan
# gate opens both and the task commit stages both - so two tasks whose `files`
# are disjoint can still write one path in two trees. Disjointness is therefore
# read over both halves. The outputs half is the graded list every other reader
# acts on (`_task_outputs.honoured`), so a pattern the rule refuses covers
# nothing here either, and what a pattern reaches is `output_covers`.
def _outputs(task):
    """The task's honoured `outputs` patterns, separators read as `/`, in a
    stable order."""
    return sorted(set(str(p).replace("\\", "/").strip()
                      for p in _task_outputs.honoured(task.get("outputs"))))


def _entries(task):
    """`[(half, spelling), ...]` - every path the task declares it may write:
    its bare `files` entries, then its honoured `outputs` patterns."""
    return ([("files", f) for f in _declared(task)]
            + [("outputs", p) for p in _outputs(task)])


def _entry_is_pattern(entry):
    """Whether the `(half, spelling)` entry is read as a pattern at all -
    `_task_outputs.entry_is_pattern`'s answer, the one reading every reader of
    a declared entry asks: only an `outputs` entry can be one."""
    half, text = entry
    return _task_outputs.entry_is_pattern(half, text)


# A segment is `(text, is_pattern)`, the flag decided by the half the entry
# came from; `_ANY` is the one segment standing for any number of segments.
_ANY = object()


def _segments(entry):
    """The entry as path segments, `_ANY` at the end standing for "and
    everything under it": a `files` entry covers itself and its subtree
    (`covers`), and so does an `outputs` entry spelled with a trailing `/`
    (`output_covers`). A `files` segment is never a pattern, whatever
    characters it holds; an `outputs` segment `**` is `_ANY`."""
    half, text = entry
    parts = [s for s in text.split("/") if s != ""]
    if half == "files":
        return [(s, False) for s in parts] + [_ANY]
    segs = [_ANY if s == "**" else (s, _task_outputs.entry_is_pattern(half, s))
            for s in parts]
    return segs + [_ANY] if text.endswith("/") else segs


def _segment_meets(x, y):
    """Whether one path segment can satisfy both spellings. Two literals meet
    when equal; a literal meets a wildcard segment it matches - asked of
    `output_covers` over the one segment, so the match is the shared rule's;
    two wildcard segments are taken to meet, because a wave that defers a task
    it need not costs a turn, and one that admits two writers of a path costs
    the integration."""
    (x_text, x_pat), (y_text, y_pat) = x, y
    if x_pat and y_pat:
        return True
    if y_pat:
        return _task_outputs.output_covers(y_text, x_text)
    if x_pat:
        return _task_outputs.output_covers(x_text, y_text)
    return x_text == y_text


def _meets(a_segs, b_segs):
    """Whether some path is reached by both segment lists - `_ANY` stands for
    any number of segments, every other segment for exactly one."""
    if a_segs and a_segs[0] is _ANY:
        return any(_meets(a_segs[1:], b_segs[i:]) for i in range(len(b_segs) + 1))
    if b_segs and b_segs[0] is _ANY:
        return any(_meets(a_segs[i:], b_segs[1:]) for i in range(len(a_segs) + 1))
    if not a_segs or not b_segs:
        return not a_segs and not b_segs
    return _segment_meets(a_segs[0], b_segs[0]) and _meets(a_segs[1:], b_segs[1:])


def _reaches(entry, path):
    """Whether a declared entry covers the literal `path`, by the shared rule
    for its half."""
    half, text = entry
    if half == "files":
        return _task_outputs.covers(text, path)
    return _task_outputs.output_covers(text, path)


def _named(x, y):
    """What to report for two entries that meet: the MORE SPECIFIC one - a
    literal the other reaches (the directory or the pattern covers it, so the
    literal is what both can touch), else the entry with more segments, else
    both, because two patterns of one depth name no single path."""
    xs, ys = x[1].rstrip("/"), y[1].rstrip("/")
    if not _entry_is_pattern(x) and _reaches(y, xs):
        return [xs]
    if not _entry_is_pattern(y) and _reaches(x, ys):
        return [ys]
    xn, yn = len(_segments(x)), len(_segments(y))
    if xn != yn:
        return [xs if xn > yn else ys]
    return [xs, ys]


def _shared(a_entries, b_entries):
    """The paths both lists reach: for each pair that meets, what `_named`
    reports for it."""
    found = set()
    for x in a_entries:
        for y in b_entries:
            if _meets(_segments(x), _segments(y)):
                found.update(_named(x, y))
    return sorted(found)


def overlap(a, b):
    """None when the two tasks share no declared path, else
    `{"tasks": [id, id], "paths": [...], "mergeable": bool, "nonMergeable":
    [...]}` with the ids in sorted order, so the argument order changes
    nothing. Both halves are read - `files` and the honoured `outputs`
    patterns - so a pattern reaching another task's file, or another task's
    pattern, is an overlap. A task declaring nothing shares nothing it can
    name: None."""
    paths = _shared(_entries(a), _entries(b))
    if not paths:
        return None
    bad = [p for p in paths if is_non_mergeable(p)]
    return {"tasks": sorted([a.get("id"), b.get("id")]), "paths": paths,
            "mergeable": not bad, "nonMergeable": bad}


# --- choosing a wave -------------------------------------------------------------
def _valid_width(width):
    return isinstance(width, int) and not isinstance(width, bool) and width >= 1


# --- a task that fixes the base's red goes first ---------------------------------
def _added_suite(entry):
    """The suite path a `tests.add` entry names - the text before its first
    `: `, the separator a plan writes between the path and the clause."""
    return _bare(str(entry).split(": ", 1)[0].strip())


def _same_suite(one, other):
    """Two spellings of one suite path: equal, or one a `/`-bounded suffix of
    the other, because a runner may print a path relative to its own directory
    while the plan writes it from the project root."""
    return bool(one) and bool(other) and (
        one == other or one.endswith("/" + other) or other.endswith("/" + one))


def fixes_red_at_base(task, red_at_base):
    """Whether the task's `tests.add` names a suite in `red_at_base` - the
    suites a recorded run at the tasks' base commit names as failing. That a
    task adds a case to the suite is the signal; the caller supplies the base
    run's reading, so a suite no run recorded red never promotes anything."""
    tests = task.get("tests") if isinstance(task.get("tests"), dict) else {}
    named = [_added_suite(e) for e in (tests.get("add") or [])
             if isinstance(e, str)]
    return any(_same_suite(n, _bare(r)) for n in named
               for r in red_at_base or [] if isinstance(r, str))


def base_red_first(tasks, red_at_base):
    """`tasks` with every task that `fixes_red_at_base` moved ahead of the
    rest, each group keeping the caller's order. With nothing red at base the
    order is the caller's, unchanged."""
    first = [t for t in tasks if fixes_red_at_base(t, red_at_base)]
    return first + [t for t in tasks if not fixes_red_at_base(t, red_at_base)]


def select(tasks, width, red_at_base=None):
    """`{"wave": [ids], "deferred": [{"id", "reason", "with"}]}`.

    `tasks` are the READY tasks in the order the caller wants them run (id
    order); this takes each in turn and adds it when the wave has room and its
    declared paths - `files` and honoured `outputs` - are disjoint from every
    task already chosen (`overlap`). A task with no declared
    files is chosen only into an EMPTY wave and then closes it. A deferred task
    says why - `width`, `overlap` (with whom) or `undeclared` - so nothing is
    left out silently. `width` must be an integer of at least 1: 'auto' is
    resolved by the caller, and a 0 would otherwise read as 'run nothing,
    successfully'.

    `red_at_base` is the suites a recorded run at the base commit names as
    failing; a task fixing one of them is taken first (`base_red_first`),
    because until it lands every other task's gate is red on that suite too."""
    if not _valid_width(width):
        raise ValueError("wave width must be an integer of at least 1, got %r"
                         % (width,))
    wave, deferred = [], []
    chosen = []
    closed = False
    for task in base_red_first(list(tasks), red_at_base):
        tid = task.get("id")
        files = _declared(task)
        if closed:
            deferred.append({"id": tid, "reason": "undeclared",
                             "with": wave[0]})
            continue
        if len(wave) >= width:
            deferred.append({"id": tid, "reason": "width", "with": None})
            continue
        if not files:
            if wave:
                deferred.append({"id": tid, "reason": "undeclared",
                                 "with": None})
                continue
            wave.append(tid)
            chosen.append(task)
            closed = True
            continue
        clash = next((c.get("id") for c in chosen if overlap(c, task)), None)
        if clash is not None:
            deferred.append({"id": tid, "reason": "overlap", "with": clash})
            continue
        wave.append(tid)
        chosen.append(task)
    return {"wave": wave, "deferred": deferred}

