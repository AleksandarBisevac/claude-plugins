#!/usr/bin/env python3
"""
Dual-format manifest loader for the audit plugin — dependency-free (stdlib only).

The audit manifest can be stored two ways, and this module makes both read as the
SAME in-memory dict so every downstream consumer stays format-agnostic:

  * LEGACY (single file): one JSON file whose `phases[]` hold full phase bodies,
    each with inline `tasks[]`. The original format; still fully supported forever.

  * SHARDED (index + per-phase shards): the file at `manifestPath` is an INDEX whose
    `phases[]` are lightweight STUBS — each `{id, title, status, shard, claim?}` with a
    `shard` pointing at a sibling file (e.g. "phases/P2.json") that holds the full phase
    body (`tasks[]`, `review`, `branch`, `baseRef`, `mergedAt`, `summary`, ...). The
    shared, rarely-churned data — `meta`, `bugs[]`, `fileIndex`, `deferred`, `proposals`
    — stays in the index.

Detection is structural: a manifest is SHARDED iff any phase stub carries a `shard`
key (a legacy phase never does). `load_manifest(path)` returns the assembled dict for
either format.

Why the split exists: a phase command loads only its own shard (fewer tokens), and two
parallel phase branches edit different shard files (no manifest merge conflict). All
whole-tree work (validate, rollup, readiness, render) assembles here, in Python, off the
model's context — so `audit-status.rollup` / `validate-manifest.validate` etc. keep their
pure `dict -> summary` contract unchanged.

This module also owns READING that shape once it is assembled — `iter_tasks`,
`tasks_by_id`, `phase_of_task` and `effective_bug_status`. It is not a second
responsibility: those answers were being re-derived by hand in twenty files, and a
re-derivation of a shape is a second opinion about that shape. Owning the layout and
owning the traversal of it is one job, and the bottom of the graph is the only place both
the report fragments and the entry-point commands can reach.

I/O contract: `load_manifest` raises (like open()/json.load) on a missing or invalid
index/shard, so existing callers' `try/except -> exit 2` keeps working. Hooks that must
never raise use `load_manifest_safe` (returns {} on any error).

Every plan file is parsed through ONE door (`parse_json_text`), which notices a key
written twice - the shape a merge that kept both sides leaves - and every read that
answers from the plan and every save through this module refuses it
(`DuplicateKeyError`, a ValueError, so it travels the channel an unparseable plan
already does). See the block of that name below.

This module carries no `--selftest` of its own any more; its cases live in
`tests/test__manifest_io.py`, byte-identical labels and all - see
`tests/_harness.py`.
"""
import json
import os
import re
import sys
import tempfile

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

import _machine_paths  # noqa: E402  (what a committed plan may not say, and its redaction)


# --- the one door: a key written twice ----------------------------------------------
# A PLAN FILE THAT WRITES A KEY TWICE is the shape a merge resolved by keeping
# both sides leaves. JSON leaves which copy counts to the reader (RFC 8259 says
# names SHOULD be unique and no more), Python's reader keeps the last, and a save
# writes that one copy back - so one unrelated verb used to rewrite the file with
# whichever copy happened to come last, and from then every reader answered from
# it. Every plan file is parsed here, through `parse_json_text`, which notices the
# shape; every read that answers from a plan refuses it (`read_plan`, `read_json`,
# `load_manifest`), and every save through this module refuses to write over a
# file that holds it (`raw_atomic_write_json`, which every JSON save here reaches,
# and `save_sharded`, which asks before its first write). The way out is a
# person's: delete the copy that is not meant, by hand.
class DuplicatedKeys(dict):
    """A JSON object a plan file wrote some key of more than once, as the door
    parses it: each key's LAST value, as JSON's own reader keeps it, with
    `duplicated` naming the keys written twice and `escaped` how many copies
    of each are spelled with escapes. A plain dict to every reader but the ones
    that ask; the door refuses to save over the file it came from."""
    duplicated = ()
    escaped = ()


class TwicePointer(str):
    """The JSON pointer of a key written twice - the string itself to every
    reader - carrying `escaped`, so the count reaches whoever words the finding
    through callers that only pass pointers along."""
    escaped = 0


def spelled_with_escapes(pointer):
    """What to add about the copies behind `pointer`, '' when none is spelled
    with escapes. JSON reads `title` and `\\u0074itle` as one key, and a reader
    searching the file for the second `title` would not find it."""
    count = getattr(pointer, "escaped", 0)
    if not count:
        return ""
    return ("one copy is spelled with escapes" if count == 1
            else "%d copies are spelled with escapes" % count)


def _escapes_note(pointers):
    """The bracketed clause of the door's sentence, naming the key it speaks of
    when the sentence names several."""
    said = [(p, spelled_with_escapes(p)) for p in pointers]
    parts = [text if len(pointers) == 1 else "%s: %s" % (p, text)
             for p, text in said if text]
    return " (%s)" % _output.some_of(parts, sep="; ") if parts else ""


class DuplicateKeyError(ValueError):
    """A plan file that writes a key twice, refused by a read or a save.

    A `ValueError`, as an unparseable file's `json.JSONDecodeError` is, so every
    caller that already reports a plan that will not read reports this one in
    the same channel; the sentence names the file, the JSON pointer of each key
    written twice and the hand step. `path` and `pointers` carry the same."""

    def __init__(self, path, pointers, writing=False):
        self.path = str(path)
        self.pointers = list(pointers)
        many = len(self.pointers) != 1
        ValueError.__init__(self, (
            "in %s, %s %s written twice%s, so %s - delete by hand the copy that "
            "is not meant (validate-manifest.py names every key written twice "
            "in the plan), then run this again"
            % (self.path, _output.some_of(self.pointers),
               "are" if many else "is",
               _escapes_note(self.pointers),
               "saving over it would keep one copy and drop the other - "
               "nothing was written" if writing else
               "which copy is meant is not established and nothing was read "
               "from it")))


def _marking_hook(marked):
    """`json`'s object hook for the door: a plain dict, or a `DuplicatedKeys`
    - appended to `marked` - when a key came more than once. A plain dict is
    built in C and compared by length, so a file writing each key once pays
    one function call per object and nothing more."""
    def hook(pairs):
        out = dict(pairs)
        if len(out) == len(pairs):
            return out
        held, twice = set(), []
        for key, _value in pairs:
            if key in held and key not in twice:
                twice.append(key)
            held.add(key)
        found = DuplicatedKeys(out)
        found.duplicated = tuple(twice)
        marked.append(found)
        return found
    return hook


# One backslash escape. JSON holds a backslash only inside a string.
_ESCAPE = re.compile(r"\\(.)", re.DOTALL)


def _unread(match):
    """The escape written so that JSON's reader hands back its own characters."""
    char = match.group(1)
    return "\\\\" + ("\\" if char in '"\\' else "") + char


def _escaped_counts(text):
    """`[{key: copies spelled with escapes}]`, one per object of `text` that
    writes a key twice, in the order `_marking_hook` marks them. A copy counts
    when it is not the key as JSON has to spell it, so a quote or a backslash
    in a key is not by itself an escape. `text` must already have parsed."""
    found = []

    def hook(pairs):
        copies = [(json.loads('"%s"' % raw), raw) for raw, _value in pairs]
        if len(set(key for key, _raw in copies)) == len(copies):
            return None
        counts = {}
        for key, raw in copies:
            if raw != json.dumps(key, ensure_ascii=False)[1:-1]:
                counts[key] = counts.get(key, 0) + 1
        found.append(counts)
        return None
    json.loads(_ESCAPE.sub(_unread, text), object_pairs_hook=hook)
    return found


def written_twice_at(value, at=""):
    """The JSON pointer of every key written twice inside `value` (as the door
    parsed it), in document order - [] for a value that writes each once."""
    found = []
    if isinstance(value, DuplicatedKeys):
        for key in value.duplicated:
            pointer = TwicePointer("%s/%s" % (at, _pointer_token(key)))
            pointer.escaped = dict(value.escaped).get(key, 0)
            found.append(pointer)
    if isinstance(value, dict):
        items = value.items()
    elif isinstance(value, list):
        items = enumerate(value)
    else:
        return found
    for key, inner in items:
        found.extend(written_twice_at(inner, "%s/%s" % (at, _pointer_token(key))))
    return found


def parse_json_text(text):
    """`(document, pointers)` - THE DOOR'S PARSE: `text` as JSON, every object
    that wrote a key twice a `DuplicatedKeys`, and the JSON pointer of each
    such key ([] when there is none). Raises as `json.loads` does on text that
    is not JSON."""
    marked = []
    doc = json.loads(text, object_pairs_hook=_marking_hook(marked))
    if not marked:
        return doc, []
    for found, counts in zip(marked, _escaped_counts(text)):
        found.escaped = counts
    return doc, written_twice_at(doc)


def parse_json_file(path):
    """`parse_json_text` over the file at `path`, read as UTF-8. Raises like
    open()/json.load on a missing or invalid file."""
    with open(path, "r", encoding="utf-8") as fh:
        return parse_json_text(fh.read())


def is_plan_document(doc):
    """True for what a plan file holds: a whole plan or an index (`meta` or
    `phases` at the top) or a phase body (an `id` beside `tasks` or a
    `title`). The door refuses a key written twice in these; any other JSON a
    caller reads through `read_json` - a config, a cache of board items - is
    read as JSON reads it."""
    if not isinstance(doc, dict):
        return False
    return ("meta" in doc or "phases" in doc
            or ("id" in doc and ("tasks" in doc or "title" in doc)))


def read_plan(path):
    """A plan file parsed through the door, refused (`DuplicateKeyError`) when
    it writes any key twice. Raises like open()/json.load otherwise."""
    doc, twice = parse_json_file(path)
    if twice:
        raise DuplicateKeyError(path, twice)
    return doc


class UnknownInBase(object):
    """The value of a key a merge's BASE writes twice: NOT ESTABLISHED.

    It equals nothing (not even another of its kind), so a three-way merge
    reading it can take neither side as "unchanged" against it; it is falsy
    and iterates as empty, so a reader walking the base for ids finds none
    under it. It is never written: a merge only ever writes a side's value."""

    def __init__(self, pointer):
        self.pointer = pointer

    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    __hash__ = object.__hash__

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def get(self, _key, default=None):
        return default

    def __repr__(self):
        return "<%s written twice in the merge base>" % (self.pointer,)


def without_written_twice(value, at=""):
    """A plain copy of `value` (as the door parsed it) in which every key
    some object wrote twice holds an `UnknownInBase` - THE MERGE BASE'S
    READING, and no other.

    A three-way merge reads its base only to tell which side changed what,
    and never writes it back. A key the base writes twice has no established
    value there, so ONE RULE covers a scalar and a container alike: its base
    is unknown. Two sides that agree on it merge; two that differ conflict on
    the whole value, and neither copy decides - as reading the last copy
    would, by making the side that kept it look unchanged. Under a container
    (`tasks`, `phases`) written twice no record is in the base at all, so no
    id under it is ever counted as minted on both sides, and nothing offers
    to renumber one: the base cannot vouch for what was there before."""
    if isinstance(value, dict):
        twice = (set(value.duplicated) if isinstance(value, DuplicatedKeys)
                 else set())
        return dict((k, UnknownInBase("%s/%s" % (at, _pointer_token(k)))
                     if k in twice else
                     without_written_twice(v, "%s/%s" % (at, _pointer_token(k))))
                    for k, v in value.items())
    if isinstance(value, list):
        return [without_written_twice(v, "%s/%d" % (at, i))
                for i, v in enumerate(value)]
    return value


def unknown_in_base(value, at=()):
    """`[(path, UnknownInBase)]` - where `without_written_twice` left the
    base unknown, `path` the keys down to it (a record in a list named by its
    `id` when it has one, else its index)."""
    if isinstance(value, UnknownInBase):
        return [(at, value)]
    found = []
    if isinstance(value, dict):
        for k, v in value.items():
            found.extend(unknown_in_base(v, at + (k,)))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            key = (("id", v["id"]) if isinstance(v, dict)
                   and isinstance(v.get("id"), str) else i)
            found.extend(unknown_in_base(v, at + (key,)))
    return found


def read_base_plan(path):
    """A plan file read as a merge's BASE (`without_written_twice`): a key
    written twice is unknown rather than refused. Only a merge's base may be
    read so - a reader whose answer is shown, kept or written back goes
    through `read_plan`."""
    return without_written_twice(parse_json_file(path)[0])


def check_plan_text(path, text):
    """None, or `DuplicateKeyError` raised when `text` - about to be written
    to `path` - is JSON that writes a key twice. Text that is not JSON (a file
    holding conflict markers) is not this question's: the door refuses only
    the shape it can read."""
    try:
        _doc, twice = parse_json_text(text)
    except ValueError:
        return None
    if twice:
        raise DuplicateKeyError(path, twice, writing=True)
    return None


def refuse_written_twice(path):
    """Raise `DuplicateKeyError` when the file a save is about to replace
    writes a key twice. A file that is absent, unreadable or not JSON is not
    this question's: whatever reads it next says so."""
    try:
        _doc, twice = parse_json_file(path)
    except (OSError, ValueError):
        return
    if twice:
        raise DuplicateKeyError(path, twice, writing=True)


def written_twice(path):
    """`[(file, pointer)]` - every key written twice in every file of the plan
    at `path`: the index, then each shard its stubs name (the last copy's,
    when the index writes `phases` twice). A file that will not read is left
    to the reader that reports it."""
    try:
        index, twice = parse_json_file(path)
    except (OSError, ValueError):
        return []
    out = [(path, pointer) for pointer in twice]
    if not is_sharded(index):
        return out
    base = os.path.dirname(os.path.abspath(path))
    for stub in index.get("phases") or []:
        if not isinstance(stub, dict) or "shard" not in stub:
            continue
        shard = shard_file(base, str(stub["shard"]))
        try:
            _body, found = parse_json_file(shard)
        except (OSError, ValueError):
            continue
        out.extend((shard, pointer) for pointer in found)
    return out


# --- reading + assembly ---------------------------------------------------------
def read_json(path):
    """Parse a JSON file through the door. A plan document (`is_plan_document`)
    that writes a key twice is refused (`DuplicateKeyError`); raises like
    open()/json.load on a missing/invalid file."""
    doc, twice = parse_json_file(path)
    if twice and is_plan_document(doc):
        raise DuplicateKeyError(path, twice)
    return doc


# Back-compat private alias — other modules in this file (and historically,
# callers that reached in directly) use the underscore name.
_read_json = read_json


def is_sharded(data):
    """True iff `data` (a parsed index dict) uses the sharded layout — i.e. at least
    one phase is a stub carrying a `shard` reference. Legacy phases never have one."""
    if not isinstance(data, dict):
        return False
    phases = data.get("phases")
    if not isinstance(phases, list):
        return False
    return any(isinstance(p, dict) and "shard" in p for p in phases)


# The two values `meta.version` uses, and the layout each one names. The field is a
# SECOND, independent reading of something `is_sharded()` already answers by looking at
# the phase stubs, and the two agreed on the forward migration only because
# `split_manifest` happened to write the sharded number. A manifest whose stubs carry no
# `shard` while its version still names the sharded layout is single-file to everything
# here and sharded to `/audit:doctor`, so the number is not a free-floating stamp: it is
# a claim about the structure, and both writers below take it from this table.
LAYOUT_VERSION = {"single-file": 2, "sharded": 3}


def layout_of(data):
    """Which layout `data` - a parsed INDEX, before assembly - is stored in.

    `is_sharded()` with a name instead of a boolean, so a writer, a refusal message and
    a doctor line can all say the same word for the same shape rather than each
    restating a version number of its own.
    """
    return "sharded" if is_sharded(data) else "single-file"


def declared_layout(data):
    """The layout `data`'s `meta.version` CLAIMS, or None when it claims nothing.

    None rather than a default, and that is the whole point of the function: a manifest
    carrying no readable version has ONE reading of its layout, not two that agree, and
    a caller comparing this against `layout_of()` has to be able to tell "the two
    disagree" from "there is nothing here to disagree with". Defaulting to either name
    would let exactly the confusion this exists to expose come back wearing a missing
    field.

    A version this table does not list - an older stamp, or one some future layout
    takes - is None for the same reason: it names no layout THIS code can read or
    write, and guessing which one was meant is how a manifest gets converted the
    opposite way from the one that was asked for.
    """
    if not isinstance(data, dict):
        return None
    meta = data.get("meta")
    if not isinstance(meta, dict):
        return None
    version = meta.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        return None
    for name in sorted(LAYOUT_VERSION):
        if LAYOUT_VERSION[name] == version:
            return name
    return None


# Fields the INDEX owns outright in the sharded layout — a value found in a shard
# body is ignored, never merged. `claim` is the coordination field that fell back
# from the stub; `priority` is stricter than that and the difference is the point:
#
#   * the stub already carries `status`, so execution order is computable WITHOUT
#     opening a single shard — which is the entire reason the sharded layout exists;
#   * there is ONE writer. Priority is a structural field written under the index
#     lock, while a phase run touches only its own shard;
#   * two phases running in parallel therefore cannot collide on it.
#
# Ignored is not the same as dropped in silence: `index_only_in_bodies()` below
# reports a value sitting where nothing will read it, and `validate-manifest.py`
# prints it as a finding.
INDEX_ONLY_FIELDS = ("priority",)


def _merge_phase(stub, body):
    """Assemble one phase from its index `stub` and shard `body`.

    The shard body is the source of truth for the phase (status / tasks / branch /
    baseRef / ...). Identity and index-only coordination fields (`claim`) fall back
    from the stub when the body omits them. Returns a NEW dict; never mutates inputs.

    `INDEX_ONLY_FIELDS` are the exception to that fallback direction: the STUB wins
    outright and a body value is discarded, so the assembled manifest can never
    honour an ordering nobody could see without reading every shard.
    """
    merged = dict(body) if isinstance(body, dict) else {}
    if isinstance(stub, dict):
        for k in ("id", "title"):
            if merged.get(k) is None:
                merged[k] = stub.get(k)
        if "status" not in merged and "status" in stub:
            merged["status"] = stub.get("status")
        if "claim" in stub and "claim" not in merged:
            merged["claim"] = stub.get("claim")
        for k in INDEX_ONLY_FIELDS:
            merged.pop(k, None)
            if k in stub:
                merged[k] = stub.get(k)
    return merged


def shard_body(phase):
    """`(body, moved)` -- what a shard file holds for an ASSEMBLED `phase`.

    THE ONE PLACE AN ASSEMBLED PHASE BECOMES A SHARD BODY. `_merge_phase` puts
    the stub's `INDEX_ONLY_FIELDS` onto every phase it assembles, so a writer
    that dumps a patched phase whole into its shard carries `priority` into a
    body where nothing reads it, and `index_only_in_bodies()` reports it on
    every later run. The stub's `shard` pointer is dropped for the same reason:
    the stub owns it. `moved` is `{field: value}` for each index-only field the
    phase carried, which is what a caller building the STUB needs.

    Returns a NEW dict; `phase` is never mutated."""
    body = dict(phase) if isinstance(phase, dict) else {}
    body.pop("shard", None)
    moved = dict((k, body.pop(k)) for k in INDEX_ONLY_FIELDS if k in body)
    return body, moved


def index_without_stub_claim(index, phase_id):
    """(index, dropped) -- `index` with `phase_id`'s stub carrying no `claim`.

    A FINISHED PHASE MUST LOSE ITS CLAIM IN BOTH HALVES. `_merge_phase` lets a
    stub's claim stand in for a body that has none, so a writer that pops the
    claim from the body alone leaves the phase claimed again the next time the
    manifest is assembled. A claim on a stub is legacy - the writers put it in
    the shard - but a plan written before that still carries one.

    Returns a NEW index (the stub list and the one stub copied, the rest
    shared) and the claim it dropped, or None when that stub held none, which
    is the caller's answer to whether the index needs writing at all. A stub
    whose claim is `null` is cleared too and answers `{}`, so the answer stays
    None for exactly the stub that was left alone."""
    stubs = (index or {}).get("phases") or []
    for i, stub in enumerate(stubs):
        if isinstance(stub, dict) and stub.get("id") == phase_id \
                and "claim" in stub:
            cleared = dict(stub)
            dropped = cleared.pop("claim")
            out = dict(index)
            out["phases"] = stubs[:i] + [cleared] + stubs[i + 1:]
            return out, dropped if dropped is not None else {}
    return index, None


def load_manifest_at(git_root, commit, rel, as_base=False):
    """The assembled plan as `commit` holds it, or None when it holds none.
    `as_base` is `load_manifest`'s: a merge base, read only to compare.

    `rel` is the manifest's path relative to `git_root`. The directory beside it is
    exported whole, so a sharded plan arrives with its shards. The imports are
    local on purpose: this module sits on the hook path, and only the callers that
    ask a commit - a merge's resolve, a landing's settlement - pay for an archive.
    """
    import io
    import shutil
    import subprocess
    import tarfile
    rel_dir = os.path.dirname(rel) or "."
    try:
        r = subprocess.run(["git", "-C", git_root, "archive", "--format=tar", commit,
                            "--", rel_dir], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    tmp = tempfile.mkdtemp(prefix="audit-plan-at-")
    try:
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
            tar.extractall(tmp)
        path = os.path.join(tmp, rel)
        return (load_manifest(path, as_base=as_base) if os.path.isfile(path)
                else None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_manifest(path, as_base=False):
    """Return the fully-assembled manifest dict for either storage format.

    `as_base` reads every file as a merge's base (`read_base_plan`), for the
    one caller that reads a plan only to compare against it.

    LEGACY -> the parsed file unchanged. SHARDED -> the index with every `shard`
    stub replaced by its assembled phase body (read from a sibling file resolved
    relative to the index's directory). Raises on an unreadable/unparseable index
    or shard — callers already treat that as exit 2 — and on one that writes a
    key twice (`DuplicateKeyError`, a ValueError), which every reader refuses
    as it refuses one that will not parse.
    """
    read = read_base_plan if as_base else read_plan
    data = read(path)
    if not is_sharded(data):
        return data
    base = os.path.dirname(os.path.abspath(path))
    assembled = []
    for stub in data.get("phases", []):
        if isinstance(stub, dict) and "shard" in stub:
            body = read(shard_file(base, stub["shard"]))
            assembled.append(_merge_phase(stub, body))
        else:
            assembled.append(stub)          # already an inline phase (mixed/defensive)
    out = dict(data)
    out["phases"] = assembled
    return out


def plan_files(path):
    """The files the plan at `path` is assembled from, in the order
    `load_manifest` reads them: the index, then each shard a stub names.
    Only the index is parsed, through the door (`read_plan`); a shard is
    listed, never opened. Raises like `read_plan` on an index that will not
    read or parse, or that writes a key twice."""
    index = read_plan(path)
    files = [path]
    if is_sharded(index):
        base = os.path.dirname(os.path.abspath(path))
        files += [shard_file(base, stub["shard"])
                  for stub in index.get("phases") or []
                  if isinstance(stub, dict) and isinstance(stub.get("shard"), str)]
    return files

def index_only_in_bodies(path):
    """`[(phase id, field)]` for every `INDEX_ONLY_FIELDS` value sitting in a shard.

    THE ONE QUESTION `validate()` CANNOT ASK. The validator is a pure
    `dict -> (findings, warnings)` over the ASSEMBLED manifest, and by the time a
    manifest is assembled the ignored value is gone — which is exactly the state
    the reader must be told about, because a `priority` written into a shard body
    looks like it was accepted and orders nothing. So the question is asked here,
    where both halves of the file are open, and `validate-manifest.py` folds the
    answer into its findings.

    Returns [] for the single-file layout (there are no bodies) and for an
    unreadable shard — a shard nobody can read is a louder failure that
    `load_manifest` already raises for its own callers, and inventing a finding
    about a file this function could not open would name the wrong defect.
    """
    try:
        data = _read_json(path)
    except Exception:
        return []
    if not is_sharded(data):
        return []
    base = os.path.dirname(os.path.abspath(path))
    out = []
    for stub in (data.get("phases") or []):
        if not isinstance(stub, dict) or "shard" not in stub:
            continue
        try:
            body = _read_json(shard_file(base, stub["shard"]))
        except Exception:
            continue
        if not isinstance(body, dict):
            continue
        for field in INDEX_ONLY_FIELDS:
            if field in body:
                out.append((stub.get("id") or body.get("id"), field))
    return out


def stale_stubs(path):
    """`[(phase id, key, stub value, shard value)]` for every `_STUB_KEYS` value an
    index stub mirrors differently from its shard.

    `index_only_in_bodies`' reason, the other way round: the assembled manifest lets
    the body win, so by the time `validate()` sees it the stub's stale copy is gone -
    and the stub is exactly what a reader of the index alone is answered from. Asked
    here, where both halves are open, for `validate-manifest.py` to warn about and
    for the writers that re-mirror a stub to decide what moved. [] for the
    single-file layout and for an unreadable shard, for that function's reasons.
    """
    try:
        data = _read_json(path)
    except Exception:
        return []
    if not is_sharded(data):
        return []
    base = os.path.dirname(os.path.abspath(path))
    out = []
    for stub in (data.get("phases") or []):
        if not isinstance(stub, dict) or "shard" not in stub:
            continue
        try:
            body = _read_json(shard_file(base, stub["shard"]))
        except Exception:
            continue
        if not isinstance(body, dict):
            continue
        for key in _STUB_KEYS:
            if key in body and stub.get(key) != body.get(key):
                out.append((stub.get("id") or body.get("id"), key, stub.get(key),
                            body.get(key)))
    return out


def load_manifest_safe(path):
    """Like `load_manifest` but returns {} on ANY error — for the hooks' read path,
    which must never raise (a blocking guard degrades to 'no in-progress coverage'
    safely rather than crashing the tool call). A plan file writing a key twice is
    one of those errors: the hooks read it as a plan that will not read, which
    SECURITY.md's fail-mode table states."""
    try:
        result = load_manifest(path)
        return result if isinstance(result, dict) else {}
    except Exception:
        return {}


# --- where the manifest is -------------------------------------------------------
# One answer to "which file is the plan", for every script a command runs. A command
# document that handed its script a `<manifestPath>` placeholder made the model fill
# it in, and a thin command never reads the reference that states the default - so
# the model guessed, and said out loud that it had. The script answers instead.
DEFAULT_MANIFEST_REL = "docs/audit/audit-plan.json"
CONFIG_REL = ".claude/audit.config.json"


def _config_manifest_rel(cfg_path):
    """(rel, finding, problem) for the config file at `cfg_path`.

    `rel` is the `manifestPath` it names, or None. `finding` says what was seen
    there. `problem` is True - the resolver stops on it - only when the file
    exists and cannot be read as an object with a usable `manifestPath`: a config
    the user wrote is never silently swapped for the default.
    """
    if not os.path.isfile(cfg_path):
        return None, "absent", False
    try:
        cfg = read_json(cfg_path)
    except Exception as exc:
        return None, "unreadable: %s" % (exc,), True
    if not isinstance(cfg, dict):
        return None, "not a JSON object", True
    if "manifestPath" not in cfg:
        return None, "names no manifestPath", False
    rel = cfg["manifestPath"]
    if not isinstance(rel, str) or not rel.strip():
        return None, "manifestPath is not a non-empty string: %r" % (rel,), True
    return rel, "names manifestPath %r" % (rel,), False


def resolve_manifest(project, explicit=None):
    """Where the manifest is: the explicit argument, else the config's
    `manifestPath`, else `DEFAULT_MANIFEST_REL` - read against `project`, except
    an absolute `manifestPath`, which is used as given.

    Returns {"path", "source", "looked", "problem"}. `path` is None when no
    manifest exists where the rule points, and `looked` then lists every
    (place, what was found there) the answer was read from, so a refusal can name
    them. `source` is "argument", "config" or "default". An explicit argument is
    returned as given, unchecked: the caller's load reports a missing file with
    the path the user typed.

    A config naming a path that does not exist is NOT followed by the default:
    that would render some other plan than the one the project points at.
    """
    if explicit:
        return {"path": explicit, "source": "argument", "looked": [],
                "problem": None}
    cfg_path = os.path.join(project, *CONFIG_REL.split("/"))
    rel, finding, problem = _config_manifest_rel(cfg_path)
    looked = [(cfg_path, finding)]
    if problem:
        return {"path": None, "source": "config", "looked": looked,
                "problem": "%s: %s" % (cfg_path, finding)}
    source = "config" if rel is not None else "default"
    if rel is None:
        rel = DEFAULT_MANIFEST_REL
    # An absolute path is used as given - the hooks join it onto the project,
    # which keeps an absolute path whole - so both readers find the same file.
    cand = os.path.normpath(rel if os.path.isabs(rel)
                            else os.path.join(project, *rel.split("/")))
    if os.path.isfile(cand):
        return {"path": cand, "source": source, "looked": looked, "problem": None}
    looked.append((cand, "does not exist"))
    return {"path": None, "source": source, "looked": looked, "problem": None}


def describe_unresolved(resolved):
    """The refusal a command prints when `resolve_manifest` found nothing: every
    place it looked and what it saw there, then the two ways forward."""
    lines = ["no audit manifest found - looked at:"]
    lines.extend("  %s - %s" % (place, seen) for place, seen in resolved["looked"])
    lines.append("pass the manifest path as an argument, set manifestPath in %s, "
                 "or create a plan with /audit:init" % (CONFIG_REL,))
    return "\n".join(lines)


# --- traversal ------------------------------------------------------------------
# Malformed entries are SKIPPED here, not reported. That is deliberate and it is the
# behaviour every hand-rolled loop already had: a non-dict phase or a non-dict task is
# a VALIDATOR finding — `validate-manifest` names it, with its path — and a traversal
# helper that raised instead would take down every read-only consumer (status, report,
# panel, doctor) of a manifest the validator is already about to fail. Skipping is not
# a silent pass because a louder reader owns exactly this class of defect.


def keyable_id(value):
    """True for an id an index may be keyed by: present, and not a list or an
    object. Those two cannot be a dict key, and hashing one raised out of every
    reader below with an error naming no field; the validator names it instead."""
    return bool(value) and not isinstance(value, (list, dict))


def iter_tasks(manifest):
    """Yield `(phase, task)` for every task in the manifest, in document order.

    Exists so consumers stop re-deriving "every task, and which phase it came
    from". The PAIR is the point: the phase carries the area, the branch and the
    review, so a loop that yielded bare tasks had to look its phase back up by id —
    which is how a second, subtly different index gets built.

    A phase with no tasks yields NOTHING — there is no `(phase, None)` pair — so a
    caller counting or listing phases must read `manifest["phases"]` and not this.
    That covers a missing `tasks` key, an empty list, and a `tasks` value that is
    not a list at all.

    A non-dict `manifest` (a JSON document whose root is a list survives
    `load_manifest` unchanged) yields nothing rather than raising AttributeError,
    matching `audit-status.rollup`'s stance on a non-object root.
    """
    if not isinstance(manifest, dict):
        return
    for phase in (manifest.get("phases") or []):
        if not isinstance(phase, dict):
            continue
        for task in (phase.get("tasks") or []):
            if isinstance(task, dict):
                yield phase, task


def moved_from_ids(task):
    """Every id `task` was moved from, newest first: `movedFrom.id`, then each
    `previous` link `move` nests inside it. A link that is not an object ends the
    chain. One walk, because the allocator (which must never mint one of these
    again) and the evidence readers (which join old-id runs to the live task)
    both need it."""
    out = []
    link = task.get("movedFrom") if isinstance(task, dict) else None
    while isinstance(link, dict) and link.get("id"):
        out.append(str(link.get("id")))
        link = link.get("previous")
    return out


def tasks_by_id(manifest):
    """`{task id: task}` — the ONE id -> task index.

    Three files built this by hand and a fourth built it WITHOUT the truthy-id
    filter, so a task missing its `id` became a `None` key that a bug carrying no
    `taskId` could then match. Tasks with a falsy id are excluded for that reason:
    an index is a lookup BY IDENTITY, and an entry with no identity has no place in
    one — it is a validator finding, not a key.

    A duplicate id resolves LAST-wins, the plain dict-comprehension semantics every
    hand-rolled copy already had. This does not reconcile duplicates and must not:
    `validate-manifest` is what reports them, and a lookup that silently merged two
    tasks would hide the thing being reported.
    """
    return {t["id"]: t for _, t in iter_tasks(manifest) if keyable_id(t.get("id"))}


def resolve_phase_id(manifest, wanted):
    """`(phaseId, error)` — the phase `wanted` names, or a sentence naming the ids.

    There was no shared resolver, so every script answered `/audit:phase 2`
    its own way and none of them mapped a bare integer to `P2`. A bare `<n>` is
    what an operator types when the plan is small and the ids are `P1`…`P9`, and
    the failure they got was whatever that script happened to print.

    THREE READINGS, TIGHTEST FIRST, and none of them guesses: exact, then
    case-insensitive (`p2` is not a different phase from `P2`), then a bare integer
    mapped onto `P<n>` — but ONLY when `P<n>` really exists. A `2` in a plan whose
    phases are `BF1`/`BF2` resolves to nothing rather than to something plausible,
    because a resolver that invents a phase is worse than one that refuses.

    The error NAMES the ids that exist. `close-phase.py` already printed `(have: …)`
    and that is the shape spread here rather than a second one invented: the reader
    of a failed lookup wants the alternatives, not a restatement of what they typed.
    """
    ids = [str(p.get("id")) for p in ((manifest or {}).get("phases") or [])
           if isinstance(p, dict) and p.get("id")]
    want = str(wanted or "").strip()
    if not want:
        return None, "no phase id given (have: %s)" % (", ".join(ids) or "none")
    if want in ids:
        return want, None
    folded = [pid for pid in ids if pid.lower() == want.lower()]
    if folded:
        return folded[0], None
    if want.isdigit():
        for candidate in ("P" + want, "P" + str(int(want))):
            if candidate in ids:
                return candidate, None
    return None, ("no phase %r in this manifest (have: %s)"
                  % (want, ", ".join(ids) or "none"))


def status_index(manifest):
    """`{phase id or task id: status}` — what a `blockedBy`/`dependsOn` ref
    resolves through.

    Lives here, beside the other traversals, because it had two consumers that
    cannot import each other: `_status_facts` builds readiness from it and
    `_manifest_crossrefs` needs the same answer to say whether a PINNED
    phase is waiting on something unfinished. Two walks would be two answers,
    and the tie-breaks below are exactly the kind of detail one copy learns and
    the other does not.

    ONE id space, holding PHASES as well as tasks, is why this walk is hand-rolled
    rather than `iter_tasks`, and both halves of that matter:

      * a task may be blocked by a whole phase, INCLUDING a phase that carries no
        tasks of its own — and `iter_tasks` yields nothing at all for such a phase,
        so its status would be missing and every dependent task would read ready;
      * because phase and task ids share the map, WHICH ONE WINS on a collision is
        observable, and document order is what decides it here. Filling the phases
        in one pass and the tasks in another makes the task win instead. That is a
        `duplicate id` manifest either way (the validator reports it across phases
        + tasks + bugs), but this is the read-only surface that has to RENDER an
        invalid manifest rather than refuse it, so its tie-breaks are held fixed.
    """
    status = {}
    if not isinstance(manifest, dict):
        return status
    for ph in (manifest.get("phases") or []):
        if not isinstance(ph, dict):
            continue
        # The DERIVED status: a phase signed off with every task terminal is done
        # as a blocker too, and a phase only awaiting sign-off is not - unsigned
        # work does not release what waits on it.
        if keyable_id(ph.get("id")):
            status[ph["id"]] = effective_phase_status(ph)
        for t in (ph.get("tasks") or []):
            if isinstance(t, dict) and keyable_id(t.get("id")):
                status[t["id"]] = t.get("status")
    # DECISIONS ARE THE FOURTH KIND IN THIS MAP, and they are here rather than in
    # a resolver of their own because a second resolver would be a second answer
    # to "is this blocker settled". They carry the SAME status vocabulary phases
    # and tasks carry, so `TERMINAL` below reads them with no translation — which
    # is the property that makes a decision safe to name in `blockedBy` at all. A
    # kind with a private vocabulary would resolve and never clear, and a
    # dependency that cannot be cleared is a row that lies about what the plan is
    # waiting for. They are filled AFTER the phases for the same reason the tasks
    # are: document order decides a collision, and the validator reports the
    # duplicate id across all four kinds.
    decisions = manifest.get("decisions")
    for d in (decisions if isinstance(decisions, list) else []):
        if isinstance(d, dict) and keyable_id(d.get("id")):
            status[d["id"]] = d.get("status")
    return status


def phase_of_task(manifest):
    """`{task id: phase id}` — which phase owns each task.

    Kept apart from `tasks_by_id` because the answer wanted here is an ID, not a
    phase body: a caller that only needs "where does this task live" (a bug row's
    phase link, a readiness line) would otherwise hold every phase dict — tasks
    included — alive to read one field out of it.

    Same truthy-id filter and same LAST-wins duplicate rule as `tasks_by_id`, so
    the two indexes always have an identical key set; a caller may zip them.
    """
    return {t["id"]: p.get("id") for p, t in iter_tasks(manifest)
            if keyable_id(t.get("id"))}


def recorded_attempt(task):
    """The attempt count this task RECORDS — zero included, absence not.

    THREE ANSWERS, NOT TWO, and that is the whole shape of this function. A
    recorded 0 is a value: two documented paths take the count back DOWN — the
    orchestrator reverts the increment after an infrastructure failure, and
    `/audit:run` resets a blocked or re-opened task — so zero is a thing the plan
    SAYS, not a gap in it. A MISSING or non-integer `attempts` is the other
    answer entirely: this task records nothing, and a number invented for it is a
    claim with no basis. Those return None, and every caller must spell that as
    absence rather than as a figure.

    `bool` is excluded explicitly: `True` is an `int` in Python, and a manifest
    carrying `attempts: true` would otherwise read as one attempt — the same trap
    the validator's own `id: true` case exists for.

    HERE RATHER THAN IN EITHER CALLER, because both `_usage_routing` (the mean
    attempts behind a routing recommendation) and the gate runner (the attempt an
    evidence row is stamped with) must read one field the same way, and they sit
    in layers that cannot import each other. The rule was written once as
    `int(t.get("attempts") or 1)` and answered 1 for a task the manifest says has
    0; a second copy of the repaired reading is how that comes back.
    """
    if not isinstance(task, dict):
        return None
    value = task.get("attempts")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def gate_entries(phase, task=None):
    """`(entries, source)` - the gate entries that measure `task`, and WHOSE.

    The task's own `tests.gate` when it declares one, else the phase's
    `testGate`; `source` is `"task"` or `"phase"` accordingly. A gate cleared on
    purpose (`gate_cleared`) is the task's own EMPTY answer. Otherwise ABSENT, EMPTY
    AND ALL-BLANK ARE ONE ANSWER: a task with no `tests` block, one with
    `tests.gate: []` and one whose entries are all blank strings declare no gate
    and fall back, so the three cannot come to disagree about one question. Only
    non-blank string entries are returned, which is what a gate may run.

    HERE, IN A MODULE EVERY ONE OF THEM CAN IMPORT, BECAUSE EVERY READER OF "WHICH GATE MEASURES
    THIS" MUST GIVE ONE ANSWER: `run-test-gate` (which resolves the entries into
    the commands it runs), `commit-task-work` (which binds a commit to that
    gate's verdict), the panel's gate badge, the report's gate-configured read
    and the demo generator. Entry points cannot import one another, and a second
    spelling of the fallback is how a task the runner measures by its phase's
    gate would read to another surface as gateless.

    The entries are returned as declared, unresolved: resolving them through
    `meta.buildCommands` is the runner's job.
    """
    if isinstance(task, dict):
        tests = task.get("tests")
        own = declared_gate_entries(tests.get("gate") if isinstance(tests, dict)
                                    else None)
        if own or gate_cleared(tests):
            return own, "task"
    phase = phase if isinstance(phase, dict) else {}
    return declared_gate_entries(phase.get("testGate")), "phase"


def gate_cleared(tests):
    """Whether a task's `tests` block records its gate as cleared ON PURPOSE.

    `--gate-clear` writes `tests.gateBasis: cleared`, and that empty gate is the
    caller's recorded decision: the task is measured by NO gate of its own, and
    the phase's `testGate` grades it at sign-off. It is the one exception to
    absent, empty and all-blank falling back to the phase - an empty gate that
    was chosen is an answer, not a missing one."""
    return isinstance(tests, dict) and tests.get("gateBasis") == "cleared"


def declared_gate_entries(entries):
    """ONE gate declaration (`testGate` or `tests.gate`) as the entries that will
    run: non-blank strings, in order.

    A non-list is [], a non-string entry is dropped (nothing resolves it and
    nothing runs it), and a blank string is dropped too - `["lint", ""]` and
    `["lint"]` run the same commands. Order is KEPT: entries run in the order
    they are written. `gate_entries` reads both declarations through this, and so
    does the validator's comparison of a task's gate with its phase's.
    """
    return [e for e in (entries if isinstance(entries, list) else [])
            if isinstance(e, str) and e.strip()]


# --- readiness ------------------------------------------------------------------
# The statuses that mean the work will not move again. `cancelled` is the second
# one and it arrived later, which is exactly how the rule ended up written three
# ways: `audit-status` and `validate-manifest` each declared this tuple, and
# `audit-task._waiting_on` tested `!= "done"` and never followed. A task blocked
# by a CANCELLED task was therefore ready according to `/audit:status` and still
# waiting according to `/audit:task add` — the same manifest, two answers.
TERMINAL = ("done", "cancelled")


def unsatisfied(refs, status_by_id):
    """Which of `refs` are not settled yet, each as a string safe to print.

    `status_by_id` maps phase AND task ids to their status; a ref naming neither
    is unsatisfied, because nothing says it is finished.

    THE REFS ARE UNVALIDATED INPUT. This runs on the read-only surfaces whose job
    is to render a manifest the validator has already faulted, so `blockedBy`
    holds whatever the file holds. Two things went wrong when each caller did its
    own `status_by_id.get(r)`:

    - a NON-HASHABLE ref (`blockedBy: [[1, 2]]`) raised `TypeError` inside `.get`
      itself, taking down `audit-status` entirely;
    - a hashable non-string (`null`, `7`) survived the lookup and was carried out
      to a `", ".join(...)` that then died on it.

    So every ref that is not a string is reported as unsatisfied — it names no
    task, so nothing can ever settle it — and rendered with `repr` rather than
    dropped. Dropping would be the worse bug: the row would go quietly blank and
    the reader would never learn WHICH entry the validator is complaining about.
    A crash and a silent blank are both worse than showing `None` in the column.
    """
    out = []
    for ref in (refs or []):
        if not isinstance(ref, str):
            out.append(repr(ref))
        elif status_by_id.get(ref) not in TERMINAL:
            out.append(ref)
    return out


# --- derived bug status ---------------------------------------------------------
# The statuses a PERSON wrote that no derivation may overwrite. `wontfix` says the
# report is real and the fix will not be made; `not_a_bug` says somebody
# investigated and the reported behaviour is correct. Both close the bug and
# neither means `fixed`, so a linked task going done must not relabel either of
# them — the tuple is what stops that from being a chain of `==` comparisons that
# learns the next word one call site at a time. It lives HERE rather than beside
# `_manifest_vocab.BUG_STATUS` because what it expresses is a property of the
# derivation below, and the derivation is this module's.
HUMAN_BUG_VERDICT = ("wontfix", "not_a_bug")


def effective_bug_status(bug, task_by_id):
    """A bug's status, DERIVING 'fixed' from its linked task.

    Lives below both readers because the rule had two homes that could drift:
    `audit-status.effective_bug_status` and `_report_html._bug_view`, whose own
    docstring says it "mirrors" the other. The report module cannot import the
    status entry point above it, so that copy was STRUCTURAL rather than lazy — the only place
    one implementation can serve both readers is underneath them.

    The rule itself: a bug materialized into a task (`bug.taskId` <->
    `task.bugId`) reads 'fixed' once that task is done, whatever `bug.status`
    stores - the close that makes it so stores it too (`audit-task.py done`), but a
    plan closed before that, or by hand, still carries the old value and still
    reads 'fixed' here. A stored `in_progress` whose task was cancelled reads
    'triaged': the work the status promised is not going to happen, and the
    bug is free for a new fix task (a reader never rewrites the stored value;
    `settle` stores it). A human verdict always wins — `HUMAN_BUG_VERDICT`
    above is the pair, and reading the tuple rather than testing one word is what
    keeps the second one from being learned here and nowhere else; an
    un-materialized bug keeps its reported status (open / triaged / in_progress).

    `task_by_id` is a parameter rather than something derived here so one caller
    builds the index once for a whole `bugs[]` sweep; `tasks_by_id(manifest)` is
    the index to pass.
    """
    stored = bug.get("status")
    if stored in HUMAN_BUG_VERDICT:
        return stored
    tid = bug.get("taskId")
    # The `if tid` guard is load-bearing, not defensive noise. An index built
    # WITHOUT the truthy-id filter (audit-status.py's ready-list index is one such)
    # carries a `None` key, and a bug with no `taskId` would then look that key up,
    # find a task, and read 'fixed'. `_report_html._bug_view` omits this guard.
    # `keyable_id` beside it: a list or object `taskId` cannot be looked up.
    task = task_by_id.get(tid) if keyable_id(tid) else None
    if isinstance(task, dict) and task.get("status") == "done":
        return "fixed"
    if (stored == "in_progress" and isinstance(task, dict)
            and task.get("status") == "cancelled"):
        return "triaged"
    return stored


# --- derived phase status --------------------------------------------------------
# A PHASE'S STATUS IS DERIVED, the way a bug's already is, because the writer it
# relied on did not exist for every phase. `status: done` was written by hand at
# sign-off, on the phase branch, before `close-phase` merged it - so a phase worked
# on its parent branch had nothing to hand `close-phase`, and phases that finished
# stayed `in_progress` for ever, holding this repository's own plan gate in its
# denying tier across releases while every reader was correct by its own rule.
#
# The rule: a stored `done`/`cancelled` wins (a person or a sign-off wrote it).
# Otherwise a phase is `done` when every task is terminal, sign-off is RECORDED
# (`review.status` passed/skipped - the field `phase-signoff.md` writes), and, for a
# phase with a branch, the branch merged (`mergedAt`). Every task terminal without a
# recorded sign-off is SIGN-OFF DUE: finishing the work is not reviewing it.
SIGNOFF_VERDICTS = ("passed", "skipped")


def _phase_tasks(phase):
    """The phase's tasks, or None when any entry is not a task - an unreadable
    entry is a fault in the plan, and a fault is never a finished phase."""
    tasks = (phase or {}).get("tasks") or []
    if not isinstance(tasks, list) or not all(isinstance(t, dict) for t in tasks):
        return None
    return tasks


def _all_terminal(phase):
    tasks = _phase_tasks(phase)
    return bool(tasks) and all(t.get("status") in TERMINAL for t in tasks)


def signoff_recorded(phase):
    """True when the phase's review carries a sign-off verdict."""
    review = (phase or {}).get("review")
    return isinstance(review, dict) and review.get("status") in SIGNOFF_VERDICTS


def effective_phase_status(phase):
    """A phase's status, DERIVING `done` from its tasks, its recorded sign-off and,
    when it has a branch, its merge. Lives here, beside `effective_bug_status`, for
    that function's reason: the hooks, the status surfaces, the panel and the report
    all ask, and one answer underneath them is the only way they cannot disagree."""
    phase = phase or {}
    stored = phase.get("status")
    if stored in TERMINAL:
        return stored
    if (_all_terminal(phase) and signoff_recorded(phase)
            and (not phase.get("branch") or phase.get("mergedAt"))):
        return "done"
    return stored


def signoff_due(phase):
    """Every task terminal, no sign-off recorded, and the phase not closed - the
    state a finished phase waits in, and the one the plan gate must not read as a
    phase still running."""
    return (effective_phase_status(phase) not in TERMINAL and _all_terminal(phase)
            and not signoff_recorded(phase))


def phase_running(phase):
    """Whether this phase is work in flight - what the plan gate's denying tier is
    earned by. An in_progress task always is; a phase marked in_progress is while it
    has an open task or has no task yet. Merged, terminal, and only-sign-off-due
    phases are not: none of them has an edit left to make."""
    phase = phase or {}
    if phase.get("mergedAt") or effective_phase_status(phase) in TERMINAL:
        return False
    tasks = _phase_tasks(phase)
    if tasks is None:
        return phase.get("status") == "in_progress"
    if any(t.get("status") == "in_progress" for t in tasks):
        return True
    if phase.get("status") != "in_progress":
        return False
    return not tasks or any(t.get("status") not in TERMINAL for t in tasks)


def area_active(phase):
    """Whether a phase's AREA rules apply: while it runs, and while it awaits sign-off
    too. Wider than `phase_running` on purpose - sign-off's review and fix runs work
    in that area, and a capability policy that went quiet there would let them past
    it - while the plan gate's denying tier is not held by a phase with nothing left
    to edit. The hook and the panel's preview both ask this, so they cannot disagree."""
    if (phase or {}).get("mergedAt"):
        return False
    return phase_running(phase) or signoff_due(phase)


# --- stored against derived -------------------------------------------------------
# THE DERIVED VALUE IS ALSO STORED, because not every reader derives. An older
# plugin's hooks, `jq`, an agent reading the shard, a teammate reading the index stub
# all read `status` as written - and a phase that signed off while nothing wrote its
# status reads `in_progress` to every one of them, for ever. So each write that
# changes an input of the derivations above stores what they now answer, and this is
# the one question every such writer, the validator, `audit-lookup` and the `settle`
# verb ask: where does the stored value differ from the derived one, and on what
# basis. A stored terminal status wins inside the derivation, so a row here only
# ever moves a value TOWARDS the derived one and never overrides a person's verdict.

def phase_basis(phase):
    """The inputs `effective_phase_status` read, as a clause a reader can check."""
    phase = phase or {}
    stored = phase.get("status")
    if stored in TERMINAL:
        return "the stored %s wins" % (stored,)
    review = phase.get("review") if isinstance(phase.get("review"), dict) else {}
    tasks = _phase_tasks(phase)
    return ("%s, review.status %s, %s"
            % ("every task terminal" if _all_terminal(phase)
               else ("tasks unreadable" if tasks is None
                     else ("no task" if not tasks else "a task still open")),
               review.get("status") or "unset",
               ("mergedAt %s" % (phase["mergedAt"],)) if phase.get("mergedAt")
               else ("branch %s not merged" % (phase["branch"],)
                     if phase.get("branch") else "no branch")))


def _fix_task(bug, task_by_id):
    """The bug's linked task when it is done, else None."""
    tid = (bug or {}).get("taskId")
    task = task_by_id.get(tid) if keyable_id(tid) else None
    return task if isinstance(task, dict) and task.get("status") == "done" else None


def bug_basis(bug, task_by_id):
    """The input `effective_bug_status` read, as a clause a reader can check."""
    bug = bug or {}
    if bug.get("status") in HUMAN_BUG_VERDICT:
        return "the stored %s is a person's verdict" % (bug["status"],)
    tid = bug.get("taskId")
    if not tid:
        return "no fix task linked"
    task = _fix_task(bug, task_by_id)
    if task is None:
        linked = task_by_id.get(tid) if keyable_id(tid) else None
        if isinstance(linked, dict) and linked.get("status") == "cancelled":
            return "fix task %s is cancelled" % (tid,)
        return "fix task %s is not done" % (tid,)
    return "fix task %s is done at %s" % (tid, task.get("commit") or "no commit")


def derived_disagreements(manifest):
    """[{"kind", "id", "field", "stored", "derived", "basis"}] -- every stored value
    a derivation answers differently, in plan order: a phase's `status`, and a
    bug's `status` and `fixedIn`.

    `fixedIn` is derived only where `fixed` is derived from the fix task, and only
    filled, never replaced: a recorded commit was put there by someone, and the
    task's commit is merely the plugin's reading of the same fact.
    """
    out = []
    if not isinstance(manifest, dict):
        return out
    for ph in (manifest.get("phases") or []):
        if not isinstance(ph, dict):
            continue
        derived = effective_phase_status(ph)
        if derived != ph.get("status"):
            out.append({"kind": "phase", "id": ph.get("id"), "field": "status",
                        "stored": ph.get("status"), "derived": derived,
                        "basis": phase_basis(ph)})
    index = tasks_by_id(manifest)
    for bug in (manifest.get("bugs") or []):
        if not isinstance(bug, dict):
            continue
        derived = effective_bug_status(bug, index)
        if derived != bug.get("status"):
            out.append({"kind": "bug", "id": bug.get("id"), "field": "status",
                        "stored": bug.get("status"), "derived": derived,
                        "basis": bug_basis(bug, index)})
        task = _fix_task(bug, index)
        if (derived == "fixed" and task is not None and task.get("commit")
                and bug.get("status") not in HUMAN_BUG_VERDICT
                and not bug.get("fixedIn")):
            out.append({"kind": "bug", "id": bug.get("id"), "field": "fixedIn",
                        "stored": bug.get("fixedIn"), "derived": task["commit"],
                        "basis": bug_basis(bug, index)})
    return out


# --- writer (split a manifest into index + per-phase shards) ---------------------
# The index keeps the shared, rarely-churned data; each phase's full body becomes a
# shard. The phase STUB is minimal on purpose, and `status` is on it for the reason
# this module's own docstring and `reference/orchestrator.md` both give: execution
# order has to be computable WITHOUT opening a shard, which is the entire reason the
# sharded layout exists. The stub is a MIRROR and never the source of truth --
# `_merge_phase` lets the body win outright -- so a stub that has fallen behind
# costs a reader of the index alone a stale answer and costs the assembled manifest
# nothing.
#
# WHAT THIS IS NOT is a phase run writing the index on every task. The mirror is
# refreshed only when the value it copies actually MOVES (`audit-task._write_add`
# compares before it dirties the index), so it is written on a phase's own
# transitions rather than on the work inside them, and two phase branches still
# touch one stub each. A run `claim` stays out of the index entirely: it is
# per-run coordination with no reader that may not open the shard.
_STUB_KEYS = ("id", "title", "status")


def _shard_name(pid):
    """Filesystem-safe shard basename for a phase id (ids are already validated;
    this is defensive).

    IT IS NOT INJECTIVE and it cannot be: every character outside `[A-Za-z0-9._-]`
    collapses onto `_`, so distinct ids share a name. That is safe here only
    because `shard_name_collisions()` below is asked before anything is written —
    a sanitiser is allowed to lose information as long as somebody checks what it
    lost.
    """
    safe = "".join(c if (c.isalnum() or c in "._-") else "_" for c in str(pid))
    return safe or "phase"


def shard_rel_path(pid, shard_rel_dir="phases"):
    """Where a phase's body is stored, relative to the index. Posix separators —
    the value goes into the stub as a portable reference and `load_manifest`
    joins it back against the index's own directory.

    ONE DERIVATION, because there were three. `split_manifest` composed the
    stub's `shard` value, `save_sharded` rebuilt the same name from `_shard_name`
    to decide which file to open, and `migrate-manifest._preview` spelled it a
    third time with the directory hardcoded to the default. Three expressions of
    one filename are three chances for the index to point at a file the writer
    did not write, and the collision check below only means anything if it asks
    the same question the writer answers.
    """
    return "%s/%s.json" % (shard_rel_dir, _shard_name(pid))


def shard_file(base, ref, pathmod=os.path):
    """The path of the shard a stub's posix `ref` names, under `base`, spelled
    the way the platform spells it. The ref stays posix wherever it is DATA (the
    index's `shard` field); the moment it becomes a file to open, and the path a
    refusal tells a person to open, it passes through here. A bare join left
    `C:\\...\\phases/P1.json` on Windows - a file that opens, named in a form
    the person and the fixture's own join do not spell. `pathmod` is `ntpath` or
    `posixpath` for a case that decides the other platform's spelling; on posix
    the answer is the plain join, byte for byte.
    """
    return pathmod.join(base, ref.replace("/", pathmod.sep))


def shard_name_collisions(manifest, shard_rel_dir="phases"):
    """`[(shard path, [phase ids])]` for every shard file more than one phase
    would be written to. `[]` when every phase gets a file of its own.

    THIS IS A DATA-LOSS CHECK, not a tidiness one. `_shard_name` maps `P/9` and
    `P_9` onto one basename, `save_sharded` writes the shards in document order,
    and the second body lands on the first. Nothing raises: the index still lists
    both stubs, both point at the surviving file, and `load_manifest` hands back
    a manifest carrying the same phase twice — id, title and tasks — while the
    phase that was overwritten is gone from disk entirely.

    CASE IS FOLDED, AND THAT IS THE SECOND WAY IN rather than a nicety. `P1` and
    `p1` survive `_shard_name` as different names and are one file on macOS and on
    Windows, which lose the phase exactly the way the sanitiser does — measured on
    darwin, where `os.path.normcase` is the identity and therefore answers this
    question wrong. Folding always, on every platform, is the portable answer for
    a document that travels: a plan that splits cleanly on a Linux runner must not
    lose a phase the first time a colleague on a laptop saves it. The cost is
    naming a pair that one filesystem could in fact keep apart, which is a rename
    the user can make; the alternative cost is a phase that is simply gone.

    Asked of the manifest and answered through `split_manifest`, so "which phases
    get a shard" is decided in the one place that decides it. A phase the split
    passes through untouched (no id, not a dict) has no file and cannot collide.

    Groups come back ordered by the folded path, the ids inside a group in
    document order, and the path REPORTED is the first spelling of it — so a
    refusal reads the same on every machine.
    """
    shards = split_manifest(manifest, shard_rel_dir)[1]
    grouped = {}
    for pid in shards:
        rel = shard_rel_path(pid, shard_rel_dir)
        grouped.setdefault(rel.casefold(), []).append((rel, pid))
    return [(grouped[key][0][0], [pid for _rel, pid in grouped[key]])
            for key in sorted(grouped) if len(grouped[key]) > 1]


def describe_shard_collisions(collisions):
    """The `ids -> file` clauses a refusal prints, joined into one string.

    Here rather than at each refusal because there are two of them and they name
    the same pairs: `save_sharded` (which protects every writer) and
    `/audit:migrate` (which has to answer a `--dry-run` that never reaches the
    writer). Two spellings of one sentence are how the preview and the run start
    describing different problems.
    """
    return "; ".join("phase ids %s -> %s" % (", ".join(str(i) for i in ids), rel)
                     for rel, ids in collisions)


def split_manifest(manifest, shard_rel_dir="phases"):
    """Split an ASSEMBLED manifest into (index_dict, {phaseId: shard_body}).

    index_dict holds `$schema`, `meta` (version set to the one that names the layout
    the index ACTUALLY reads as, from `LAYOUT_VERSION`), `fileIndex`,
    `bugs`, `deferred`, `proposals` and a lightweight `{id, title, shard}` stub per
    phase; each phase's full body (tasks + branch/baseRef/mergedAt/review/summary/
    claim/…) is the shard. `load_manifest` reverses this exactly (modulo
    meta.version).

    THE VERSION IS STAMPED FROM THE RESULT, NOT FROM THE DIRECTION OF TRAVEL, and
    that is the whole of the fix: a split with nothing to shard — no phases at all,
    or none carrying an id — produces an index with no `shard` pointer anywhere,
    which `is_sharded()` and therefore every consumer in this plugin reads as
    single-file. Stamping the sharded number on it regardless is how a manifest
    ends up with the two readings of its layout disagreeing at the moment it is
    written, before any caller has touched it: `/audit:doctor` reports the
    disagreement, and the next writer to ask `is_sharded()` inlines the document
    while the number goes on claiming otherwise. An `/audit:init` that parks every
    phase and is asked for the sharded layout reaches it in one step.

    So `declared_layout(index) == layout_of(index)` is an invariant of this
    function's output rather than a coincidence of which caller ran it."""
    index = {}
    if "$schema" in manifest:
        index["$schema"] = manifest["$schema"]
    meta = dict(manifest.get("meta") or {})
    index["meta"] = meta
    index["phases"] = []
    shards = {}
    for ph in manifest.get("phases", []):
        if not isinstance(ph, dict) or not ph.get("id"):
            index["phases"].append(ph)                 # defensive passthrough
            continue
        pid = ph["id"]
        rel = shard_rel_path(pid, shard_rel_dir)
        stub = {k: ph.get(k) for k in _STUB_KEYS if k in ph}
        stub["shard"] = rel
        # The index-only fields MOVE: into the stub, out of the body. A migration
        # that left `priority` in the shard would produce, in one step, exactly the
        # state `index_only_in_bodies()` exists to report.
        body, moved = shard_body(ph)
        stub.update(moved)
        shards[pid] = body
        index["phases"].append(stub)
    # AFTER the loop, off the stubs that were actually written — see the docstring.
    # `meta` is the dict already installed under `index["meta"]`, so this lands in
    # the position the key had (or at the end, when the source carried none), which
    # is where the unconditional stamp above it used to land.
    meta["version"] = LAYOUT_VERSION[layout_of(index)]
    # EVERY ROOT KEY SURVIVES THE SPLIT. This copied four named keys, so `decisions`
    # - in the schema - and any key a later release adds vanished on every sharded
    # save, while COMPATIBILITY promises unknown root keys are tolerated. The four
    # keep their place, so an existing index re-saves byte for byte; the rest
    # follow in the order the manifest holds them.
    for k in ("fileIndex", "bugs", "deferred", "proposals"):
        if k in manifest:
            index[k] = manifest[k]
    for k in manifest:
        if k not in index and k not in ("$schema", "meta", "phases"):
            index[k] = manifest[k]
    return index, shards


# --- atomic writing -------------------------------------------------------------
# THE ESCAPING IS CHOSEN HERE, ONCE, AND IT IS LITERAL UTF-8.
#
# A manifest has three writers and this plugin is only one of them. The other two
# are the operator's editor -- a session's Edit tool, a human's -- and whatever
# merge machinery git hands a conflict to, and both of those emit the character
# that was typed. Escaping to ASCII puts a backslash escape sequence in its place
# instead. So a plan whose title carries an em dash is rewritten wholesale every
# time the two writers
# alternate: the editor lands the character, the next plugin write escapes it
# back, and a shard merge that should have been the lines that moved becomes the
# lines that were re-spelled. That is the failure this direction is picked to end,
# and this plugin is the only one of the three writers that can be changed -- so
# it moves to what the other two already produce rather than asking them to escape.
#
# Nothing is bought by escaping on the other side. The stream is opened with an
# explicit `encoding="utf-8"` here and in `read_json`, so the bytes never depend on
# a locale; escaping to ASCII is for channels that are not eight-bit clean, and a
# file on disk is not one of those.
#
# WHAT THIS IS NOT. The journal's canonical row and the hook that appends to it
# also choose an escaping, and they are deliberately untouched by this: that string
# is a sha256 INPUT chaining one row to the next, not a document anybody diffs, and
# re-spelling it would break every chain already written.
# `_deps.json_encoding_violations()` holds the rule this block states, and it is
# scoped to this writer for exactly that reason.
def json_document(obj, indent=2):
    """The exact text a JSON document written by this plugin has: the chosen
    escaping, `indent`, and a trailing newline.

    THE ONE SPELLING, and it is a function rather than a line inside the writer
    because two callers need it. `atomic_write_json` writes what this returns;
    anything asking whether a file ALREADY has this shape compares against it
    instead of re-deriving the bytes, and re-deriving the bytes is how the
    second escaping arrived the first time.
    """
    return json.dumps(obj, indent=indent, ensure_ascii=False) + "\n"


def atomic_write_text(path, text):
    """Replace `path` with `text` atomically: a unique temp file (mkstemp, in the
    SAME directory as `path` so os.replace stays on one filesystem) is written
    and closed, then swapped into place with os.replace. No os.fsync is called,
    so this makes no durability promise across a power loss -- only that a
    reader never observes a partially-written file. The parent directory is
    created if missing. On any failure the temp file is removed (never left
    behind) and the exception propagates.

    THE TEMP NAME IS THIS CALL'S OWN. A name derived from the target alone is
    shared by every writer of that target, so a second writer running at once
    truncates the first one's temp, or moves it into place as its own, and one
    of the two writes is lost with both reporting success. `mkstemp` creates a
    name nobody else holds, which is the whole reason this is a function rather
    than three lines repeated beside each state file.

    LF ON EVERY PLATFORM (`newline="\n"`): the plan, its shards and the usage
    ledger are committed, and a text-mode handle writes CRLF on Windows, so the
    same document would differ byte for byte between two machines and read as a
    change in git. `_deps.state_write_violations()` refuses an
    `os.replace` outside the sanctioned writers it lists, this one among them.
    """
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        # A reader holding `path` open makes Windows refuse the replace;
        # `while_shared` waits that reader out and raises only past its bound.
        _output.while_shared(lambda: os.replace(tmp, path))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def raw_atomic_write_json(path, obj, indent=2):
    """Write `obj` as JSON to `path` atomically and EXACTLY as given, through
    `atomic_write_text` -- the temp file, the replace and the cleanup are that
    function's, so there is one implementation of them.

    THE WRITER A CALLER NAMES ON PURPOSE. Every string passes through untouched,
    which is right for a file whose bytes must come back as they were (a
    re-encoding that may change escaping and nothing else) or whose values are
    a person's own settings rather than a record the plugin composed. It is
    wrong for anything else, so the default name is the scrubbing one below and
    `_output.raw_json_writer_violations()` refuses a call of this one from any
    site its allow-list does not name, with the reason.

    The escaping is `json_document`'s, not the caller's -- see the block above
    for which way and why. `indent` stays a parameter because it is a shape a
    caller may legitimately want; every caller in this tree asks for the
    readable one.

    THE DOOR'S SAVE. Every JSON save in this module reaches the disk here, so
    a plan document is refused (`DuplicateKeyError`) when the file it would
    replace writes a key twice, before anything is written: writing it would
    keep the one copy the reader took and drop the other unsaid.
    `PLAN_SAVERS` names this function for the case that holds every plan
    writer's chain to it.
    """
    if is_plan_document(obj):
        refuse_written_twice(path)
    atomic_write_text(path, json_document(obj, indent))


# The functions of this module through which a plan file reaches the disk, each
# refusing a target that writes a key twice: `tests/test__manifest_io.py`'s
# kt9 follows the write chain of every plan writer `_deps.PLAN_WRITERS` tables
# and fails one that reaches a write without passing through one of these.
PLAN_SAVERS = ("raw_atomic_write_json",)


def _pointer_token(key):
    """One JSON-pointer reference token (RFC 6901): `~` and `/` escaped."""
    return str(key).replace("~", "~0").replace("/", "~1")


def redacted_pointers(before, after, at=""):
    """The JSON pointers of every string `after` holds differently from
    `before`, in document order; `[]` when the two hold the same strings.

    THE NEWS A SCRUB OWES. A value rewritten on the way to disk is a record
    changed by its writer, and a writer that changed one silently is how a
    plan's historic prose was rewritten with nothing saying so. Pointers and
    never values: the value is what was taken out."""
    if isinstance(before, str):
        return [at or "/"] if before != after else []
    if isinstance(before, dict) and isinstance(after, dict):
        found = []
        for key, value in before.items():
            found.extend(redacted_pointers(value, after.get(key),
                                           "%s/%s" % (at, _pointer_token(key))))
        return found
    if isinstance(before, list) and isinstance(after, list):
        found = []
        for i, value in enumerate(before):
            found.extend(redacted_pointers(
                value, after[i] if i < len(after) else None, "%s/%d" % (at, i)))
        return found
    return []


def atomic_write_json(path, obj, indent=2):
    """Write `obj` as JSON to `path` atomically, every string in it scrubbed of
    machine paths first. Returns the JSON pointers the scrub rewrote (`[]` for a
    clean document, which is then written byte for byte as given).

    SCRUBBING IS THE DEFAULT AND NOT A SECOND NAME, because a rule each caller
    has to remember is the rule the next caller does not know about: the plan's
    own savers were scrubbed while the CLI's single writer, a priority write and
    three repair tools still reached this function raw, and the checkout's
    absolute root went on landing in shards. The path is enough to judge by --
    `checkout_of` derives the root the in-repo paths are spelled against -- so
    nothing has to be passed and nothing can be forgotten.

    A WRITE THAT MUST STAY BYTE-EXACT names `raw_atomic_write_json`, and only a
    site `_output.RAW_JSON_WRITERS` lists, with its reason, may.

    The pointers are what the caller journals: this module sits beside the
    journal in the layer table and may not write to it, so the news goes UP to
    a writer that can, through `report_redactions` - `_panel_write`'s writer
    for every CLI verb, and each other plan writer in its own function.

    A VALUE THE PLAN EXECUTES IS NOT SCRUBBED (`executed_positions`), because
    rewriting a command breaks it; the doors that write one refuse a machine
    path instead.
    """
    clean = scrubbed_plan(path, obj)
    raw_atomic_write_json(path, clean, indent=indent)
    return redacted_pointers(obj, clean)


def _atomic_write_json(path, data):
    """Private alias for the in-file callers (`save_sharded`, `save_single_file`).
    It carries no encoding of its own — there is one encoding and the writer
    above holds it — and it scrubs, because the writer above does."""
    return atomic_write_json(path, data, indent=2)


def checkout_of(path):
    """The directory above `path` holding a `.git` (directory or file), else None.

    The scrub needs the checkout's root to tell an in-repo absolute path from a
    machine one, and a save is handed only the target's path. A file outside any
    checkout has no root to spell paths against, and then only the shapes that
    name a machine (a home directory, a scratch directory) are redacted."""
    here = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return here
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up


# --- private files under the project's .claude/ ---------------------------------------
# Where a layout change parks the copy it can restore from. Under `.claude/`, not
# beside the plan: a `<manifest>.bak-<UTC>` next to the plan reads as a second plan
# and nothing ignores that name.
BACKUP_DIR_NAME = "audit-backups"
GITIGNORE_NAME = ".gitignore"
CONFIG_NAME = "audit.config.json"
# The panel's own per-project files, spelled here because the ignore lines
# below are built from them and the commit check reads those lines: the
# panel's paths and its rules are one fact. The pidfile is written to a temp
# sibling and renamed into place, so a launch killed between the two leaves
# the sibling behind, holding the live token.
PANEL_PIDFILE_NAME = "audit-panel.json"
PANEL_LAUNCH_LOG_NAME = "audit-panel.log"
PANEL_PIDFILE_TMP_PREFIX = PANEL_PIDFILE_NAME + ".tmp-"

# The writers of `.claude/.gitignore`, each the key its rows are read by.
RESTORE_POINT_WRITER = "restore-points"
PANEL_WRITER = "panel"

# EVERY LINE THE PLUGIN WRITES INTO A `.claude/.gitignore`, as
# `(writer, pattern, note)`: the one table each writer takes its rows from
# (`claude_ignore_rows`) and the commit check reads, so a tracked ignore file
# a task edited is the plugin's only while every line the edit adds is one of
# these (`adds_only_plugin_ignore_lines`). A note is its OWN line above the
# pattern: git reads `#` as a comment only at the start of a line, so
# `name  # why` would be a pattern matching that whole string. A writer that
# appended a line missing from this table would make its own write read as a
# task's edit, and the commit would refuse it by name.
CLAUDE_IGNORE_LINES = (
    (RESTORE_POINT_WRITER, BACKUP_DIR_NAME + "/",
     "# audit plugin: restore points a layout change parks, never to be committed"),
    (PANEL_WRITER, PANEL_PIDFILE_NAME,
     "# audit plugin: the panel pidfile holds a live session token"),
    (PANEL_WRITER, PANEL_LAUNCH_LOG_NAME,
     "# ...and the stderr of its detached launch, so a failure has a reason"),
    (PANEL_WRITER, PANEL_PIDFILE_TMP_PREFIX + "*",
     "# ...and the pidfile's temp sibling, which a killed launch leaves behind"),
)


def claude_ignore_rows(writer):
    """`((pattern, note), ...)` - the rows of `CLAUDE_IGNORE_LINES` that
    `writer` writes, in the table's order. Raises `ValueError` for a writer
    with no row: an empty answer would write nothing and report success."""
    rows = tuple((pattern, note) for who, pattern, note in CLAUDE_IGNORE_LINES
                 if who == writer)
    if not rows:
        raise ValueError("no ignore lines are written by %r" % (writer,))
    return rows


def _ignore_lines(text):
    """The lines of an ignore file, each with only a trailing carriage return
    removed - the one whitespace that varies with the checkout (git's CRLF
    conversion) and says nothing about a rule. Every other space or tab is
    part of the line, because git reads an escaped trailing space as part of
    the pattern and an indented one as a different pattern. A final newline
    ends the last line rather than starting an empty one, so a file with and
    without it hold the same lines."""
    if not text:
        return []
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [ln[:-1] if ln.endswith("\r") else ln for ln in lines]


def _line_counts(lines):
    counts = {}
    for line in lines:
        counts[line] = counts.get(line, 0) + 1
    return counts


def _is_subsequence(old, new):
    """True when `old` appears in `new` in the same order, other lines allowed
    between. A reorder is not an append, and counting lines cannot tell them
    apart."""
    rest = iter(new)
    return all(any(line == got for got in rest) for line in old)


def adds_only_plugin_ignore_lines(before, after):
    """True when the ignore file's text `after` is `before` with nothing taken
    away and every added line a pattern or a note of `CLAUDE_IGNORE_LINES`.

    Lines are compared whole, counted, and in order (`_ignore_lines`): a
    repeated line counts as often as it appears, and `before`'s lines must
    still run in their order through `after`'s. Nothing removed, because every
    writer only appends (`ensure_claude_ignored`): a dropped rule is somebody's
    edit. A blank added line is not the plugin's either - no writer writes one."""
    plugin = set()
    for _writer, pattern, note in CLAUDE_IGNORE_LINES:
        plugin.update((pattern, note))
    old, new = _ignore_lines(before), _ignore_lines(after)
    if not _is_subsequence(old, new):
        return False
    held = _line_counts(old)
    return all(line in plugin for line, n in _line_counts(new).items()
               if n > held.get(line, 0))

# EVERY PATH UNDER A `.claude/` THE PLUGIN WRITES FOR ITS OWN REASONS, as
# `(name, why)`: the one table the writers' constants above and the commit check
# both read. A task commit asks what changed during an attempt that no
# in_progress task declares; these are changes no task made - a restore point a
# layout change parked, the ignore line that hides it, the configuration file a
# session or the panel creates - so that check names them as plugin-owned and
# leaves them out of the commit instead of refusing the close for them. A path
# the plugin starts writing under `.claude/` belongs here, beside the writer
# that creates it; the check reads the table and has no list of its own. Nothing
# forces a new writer to add its row: the `ctw-at9` case pins the rows below by
# name and no more, and the panel's own files stay out because git ignores them.
PLUGIN_OWNED_IN_CLAUDE = (
    (BACKUP_DIR_NAME, "a restore point the plugin parked before a layout change"),
    (GITIGNORE_NAME, "the ignore lines the plugin adds for its restore points "
                     "and panel files"),
    (CONFIG_NAME, "the plugin's own configuration"),
)

# THE ROWS ABOVE THAT ARE THE PLUGIN'S ONLY WHILE GIT DOES NOT TRACK THEM. A
# configuration file a session or the panel just created is nobody's edit; one
# the project commits is a file a task can really change, and exempting it
# there would let that change pass the commit and the close as a note. The
# reader of the table (`_scoped_commit.plugin_owned_rels`) asks git per path;
# the restore points are not a project's own files.
PLUGIN_OWNED_WHILE_UNTRACKED = (CONFIG_NAME,)

# THE ROWS ABOVE THAT, ONCE TRACKED, ARE THE PLUGIN'S ONLY WHILE THE CHANGE
# ADDS NOTHING BUT `CLAUDE_IGNORE_LINES`. A project may commit its ignore file,
# and the plugin's writers append to it; a task's own line in it is an edit
# like any other, so the reader compares the file on disk with HEAD's copy
# (`adds_only_plugin_ignore_lines`) rather than waving it by name.
PLUGIN_OWNED_WHILE_ONLY_ITS_LINES = (GITIGNORE_NAME,)


def plugin_owned_under(claude_dir):
    """`[(absolute path, why), ...]` - the table's rows placed under `claude_dir`.

    A directory row is the directory: everything under it is the plugin's."""
    return [(os.path.join(claude_dir, name), why)
            for name, why in PLUGIN_OWNED_IN_CLAUDE]


def ensure_claude_ignored(claude_dir, rows):
    """Write the targeted ignore lines `rows` into `<claude_dir>/.gitignore`.

    `rows` is a sequence of `(pattern, note)`; the note goes on its OWN line above
    the pattern, because git reads `#` as a comment only at the start of a line and
    `name  # why` would be a pattern matching that whole string. Never a blanket
    ignore: `audit.config.json` and `settings.json` beside it are what a team
    commits. Returns True when every pattern is in place, False when any could not
    be ensured - the caller warns then and does not claim."""
    try:
        gi = os.path.join(claude_dir, GITIGNORE_NAME)
        try:
            with open(gi, "r", encoding="utf-8") as fh:
                content = fh.read()
        except OSError:
            content = None
        have = [ln.strip() for ln in (content or "").splitlines()]
        missing = [row for row in rows if row[0] not in have]
        if not missing:
            return True
        os.makedirs(claude_dir, exist_ok=True)
        with open(gi, "a", encoding="utf-8", newline="\n") as fh:
            if content and not content.endswith("\n"):
                fh.write("\n")
            for base, note in missing:
                fh.write("%s\n%s\n" % (note, base))
        return True
    except Exception:
        return False


def backup_dir_for(path):
    """The ignored directory a restore point for the manifest at `path` goes in:
    `<checkout>/.claude/audit-backups`, or beside the manifest's own directory when
    no checkout holds it."""
    root = checkout_of(path) or os.path.dirname(os.path.abspath(path))
    return os.path.join(root, ".claude", BACKUP_DIR_NAME)


def ensure_backup_dir(path):
    """Create `backup_dir_for(path)` and make sure git ignores it.

    Returns `(directory, ignored)`; `ignored` False means the ignore line could not
    be written and the caller must say so."""
    directory = backup_dir_for(path)
    os.makedirs(directory, exist_ok=True)
    ignored = ensure_claude_ignored(
        os.path.dirname(directory), claude_ignore_rows(RESTORE_POINT_WRITER))
    return directory, ignored


# --- what the scrub leaves alone ---------------------------------------------------
# EVERY POSITION IN A PLAN WHOSE VALUE SOMETHING EXECUTES OR CONFIGURES, as the
# JSON pointer it sits at. Enumerated from the readers, not guessed: every
# caller of `_evidence_io.resolved_commands` hands it `meta.fullGate`, a
# phase's `testGate` or a task's `tests.gate`, resolved through
# `meta.buildCommands` with `meta.nodePreamble` in front;
# `derive-phase-gate` reads `meta.phaseGate` and writes `testGateDerived`'s
# runner, always-run and smoke entries off it; sign-off boots
# `meta.runtimeBoot`; and `meta.gitRoot` is the directory every one of those
# runs in. A parked proposal carries a whole phase that materialize moves into
# `phases` as it is, so its gates are gates already.
#
# A value at one of these positions is written AS GIVEN, with everything
# under it: a rewritten interpreter path is a gate that stops running, and a
# checkout-relative path is a different file once a gate runs with cwd set
# to a project below the checkout's root. What keeps a machine path out of
# them is the refusal at each door that writes one
# (`_machine_paths.executed_value_refusal`), and `tools/check-committed-pii.py`
# for a hand edit no door saw.
PHASE_EXECUTED_POSITIONS = ("/testGate", "/testGateDerived/entry",
                            "/testGateDerived/always", "/testGateDerived/smoke",
                            "/tasks/*/tests/gate")
PLAN_EXECUTED_POSITIONS = (
    ("/meta/buildCommands", "/meta/nodePreamble", "/meta/fullGate",
     "/meta/phaseGate", "/meta/runtimeBoot", "/meta/gitRoot")
    + tuple("/phases/*" + p for p in PHASE_EXECUTED_POSITIONS)
    + tuple("/proposals/*/payload/phase" + p for p in PHASE_EXECUTED_POSITIONS))


def executed_positions(document):
    """The exempt positions of `document`, read off its shape: a whole plan or
    an index (`meta` or `phases` at the top) takes the plan's table, a shard
    body (an `id` and a `tasks` list) the phase's, and anything else - a
    baseline, a cache of board items - none, so every string in it is
    scrubbed. The writer is handed only a path and a value, and a shard is
    written both by the layout save and by a verb rewriting one phase in
    place; the shape is what both of those share."""
    if not isinstance(document, dict):
        return ()
    if "meta" in document or "phases" in document:
        return _machine_paths.exempt_positions(PLAN_EXECUTED_POSITIONS)
    if "id" in document and isinstance(document.get("tasks"), list):
        return _machine_paths.exempt_positions(PHASE_EXECUTED_POSITIONS)
    return ()


def scrubbed_plan(index_path, manifest):
    """`manifest` as a committed file may say it: every string passed through
    `_machine_paths.scrubbed_values`, in a NEW structure - except the values
    at `executed_positions`, which are kept as written.

    THE WRITE IS THE ONLY PLACE THIS CAN BE HELD. A red helper's sandbox
    description, a runner's stderr and a hook's rendered change all land in the
    plan through callers that composed the text themselves. Text with no path
    in it comes back unchanged, so a clean plan is written byte for byte as
    before."""
    return _machine_paths.scrubbed_values(checkout_of(index_path), manifest,
                                          exempt=executed_positions(manifest))


def planned_redactions(path, manifest):
    """The pointers a save of the ASSEMBLED `manifest` at `path` rewrites,
    asked before a layout save splits it - the split scatters the values over
    files, and the news is about values. What a writer journals."""
    return redacted_pointers(manifest, scrubbed_plan(path, manifest))


# --- the news a redacting save owes ---------------------------------------------
def redaction_entry(path, pointers):
    """The `plan.redact` journal row for a save of `path` whose scrub rewrote
    the values at `pointers`: where, never what - the value is what was taken
    out. One spelling, whichever writer appends it."""
    n = len(pointers)
    return {"action": "plan.redact", "target": path,
            "summary": "%d value%s held a machine path and %s written without "
                       "it: %s" % (n, "" if n == 1 else "s",
                                   "was" if n == 1 else "were",
                                   _output.some_of(pointers)),
            "actor": {"via": "plan-write"}}


def report_redactions(path, pointers, append_from_cli_why, project=None):
    """Journal a redacting save of `path` -> `(journal file, None)`,
    `(None, why)` when the save rewrote nothing, or `(False, why)` when the
    row could not be written. Never raises: the write it reports on has
    already happened, and the news of it must not undo it.

    `append_from_cli_why` IS THE JOURNAL'S OWN CLAIMING APPEND OF THAT NAME,
    HANDED IN - named for the one function it may be, so the write guard's
    claim rule (`test__journal_io.py`'s `pw6`) reads this call as the claimed
    append it is. This module sits beside the journal in the layer table and may
    not import it, so a writer above both passes the pointers its save
    returned through here; `tests/test__manifest_io.py`'s `ex6` reads every
    plan write in `scripts/` and fails one whose function never does, so the
    row is the writer's contract and not a duty its caller may forget. A plan
    outside any checkout has no journal, and nothing is said elsewhere.

    `project` is the writer's own root when it has one - a `--project-dir`
    below the checkout's root keeps its journal there - and the checkout
    above `path` otherwise."""
    if not pointers:
        return None, "the save rewrote no value"
    project = project or checkout_of(path)
    if not project:
        return False, "the plan sits in no checkout, so it has no journal"
    try:
        return append_from_cli_why(project, redaction_entry(path, pointers))
    except Exception as exc:
        return False, exc


def save_plan_json(path, obj, indent=2):
    """Write one committed plan document (an index, a shard or a whole plan) at
    `path`. `atomic_write_json` under the name a plan writer reads best; the
    scrub is that writer's, so the two cannot disagree. Returns its pointers."""
    return atomic_write_json(path, obj, indent=indent)


# --- sharded save ---------------------------------------------------------------
def save_sharded(index_path, manifest, shard_rel_dir="phases"):
    """Write an assembled `manifest` as index + per-phase shards, each file written
    atomically (temp + os.replace). Returns the list of written paths (shards first,
    then the index — so a reader never sees an index pointing at a missing shard).

    IT REFUSES BEFORE THE FIRST WRITE when `shard_name_collisions()` reports one.
    Raising is the only honest answer available: renaming a shard to make room
    would move a file a parallel worktree may already be holding open, and writing
    anyway loses a phase in silence — the failure this guard exists for.

    THE GUARD IS HERE RATHER THAN IN THE CALLERS, and that placement is the fix.
    `/audit:phase add` grew a refusal of its own for the id it is about to mint,
    which covers the id that command allocates and nothing else: `/audit:migrate`,
    `/audit:init`, the panel and `/audit:propose materialize` all reach this
    function with a whole manifest and none of them asked. A rule enforced by
    every caller is a rule the next caller does not know about.

    Nothing is created before the check, so a refused save leaves the shard
    directory exactly as it found it — including not existing. The same holds
    for a target that writes a key twice: every file this save would replace
    is asked (`refuse_written_twice`) before the first is written, so a refusal
    never leaves some shards rewritten and the index not.
    """
    collisions = shard_name_collisions(manifest, shard_rel_dir)
    if collisions:
        raise ValueError(
            "refusing to write %s: %s. Two phase ids the shard filename cannot "
            "tell apart would be written to one file and the second would "
            "silently replace the first -- rename one of them. Filenames are "
            "compared without case, because a split that is clean on a "
            "case-sensitive volume loses a phase on macOS or Windows."
            % (index_path, describe_shard_collisions(collisions)))
    index, shards = split_manifest(manifest, shard_rel_dir)
    base = os.path.dirname(os.path.abspath(index_path))
    # Through `shard_rel_path` so the file opened here IS the file the stub in
    # `index` points at; the two used to be composed separately.
    targets = [(shard_file(base, shard_rel_path(pid, shard_rel_dir)), body)
               for pid, body in shards.items()]
    for p in [p for p, _body in targets] + [index_path]:
        refuse_written_twice(p)
    os.makedirs(shard_file(base, shard_rel_dir), exist_ok=True)
    written = []
    for p, body in targets:
        _atomic_write_json(p, body)
        written.append(p)
    _atomic_write_json(index_path, index)
    written.append(index_path)
    return written


# --- joining shards back into one file -------------------------------------------
def _without_shard(phase):
    """A phase with no `shard` pointer, or the phase unchanged when it carries none.

    Not defensive noise. `_merge_phase` starts from the shard BODY, so a body that
    itself holds a `shard` key - a hand-edit, or a body written out of an index that
    was already sharded - hands that key straight through into the assembled phase.
    Written into a single file it would be a pointer to a file the single-file layout
    does not have, and `is_sharded()` would then read the result as sharded.
    """
    if not isinstance(phase, dict) or "shard" not in phase:
        return phase
    trimmed = dict(phase)
    trimmed.pop("shard", None)
    return trimmed


def join_manifest(manifest):
    """`split_manifest`'s counterpart: an ASSEMBLED manifest as the SINGLE-FILE layout.

    Returns a NEW dict - `meta.version` back down to the value that names the
    single-file layout, and no `shard` key on any phase. Never mutates the input.

    There is deliberately no merging here, and the shortness is the finding rather than
    a shortcut: `load_manifest` has already replaced every stub with its full body,
    `INDEX_ONLY_FIELDS` included, so the reverse of the split is a disciplined WRITE and
    not a second assembler. What this owns is the one thing assembly does NOT do -
    putting the version back - because a version still naming the sharded layout is
    precisely the state in which two readers of one file disagree about its shape.
    """
    out = dict(manifest)
    meta = dict(manifest.get("meta") or {})
    meta["version"] = LAYOUT_VERSION["single-file"]
    out["meta"] = meta
    phases = manifest.get("phases")
    if isinstance(phases, list):
        out["phases"] = [_without_shard(p) for p in phases]
    return out


def save_single_file(path, manifest):
    """Write an assembled `manifest` as ONE file in the single-file layout, atomically.

    Returns the list of written paths - one entry, the same shape `save_sharded`
    returns, so a caller can report either direction the same way.

    It writes, and nothing else. The shard files the index used to point at are still
    on disk afterwards and this does not touch them: what becomes of a user's files is
    the calling command's decision, and a writer that removed them here would make its
    own failure path unrecoverable - restoring the index is what undoes this write, and
    an index whose shards have been deleted restores to nothing.
    """
    _atomic_write_json(path, join_manifest(manifest))
    return [path]


def shard_dir_to_retire(index_data, index_path):
    """`(directory, reason)` - the ONE directory that goes dead once this index's shards
    are inlined, or `""` and the reason there is no such directory.

    Asked of the INDEX and never assumed to be `save_sharded`'s default: a `shard` value
    is whatever relative path the index happens to carry, and a caller about to move a
    directory aside must not move one it guessed at. `index_data` is the RAW index - the
    stubs, before assembly - because an assembled manifest has no pointers left to read.

    `""` always comes with a reason and never on its own. Three shapes reach it, all of
    them legitimate manifests and none with a directory of its own to retire: an index
    with no shard pointers, pointers spread over more than one directory, and pointers
    sitting in the index's own directory, which holds the manifest too.
    """
    base = os.path.dirname(os.path.abspath(index_path))
    phases = index_data.get("phases") if isinstance(index_data, dict) else None
    dirs = []
    for stub in (phases or []):
        if not isinstance(stub, dict) or not isinstance(stub.get("shard"), str):
            continue
        d = os.path.dirname(os.path.abspath(shard_file(base, stub["shard"])))
        if d not in dirs:
            dirs.append(d)
    if not dirs:
        return "", "the index carries no shard pointer"
    if len(dirs) > 1:
        return "", ("the shards are spread over more than one directory (%s)"
                    % ", ".join(sorted(dirs)))
    if os.path.normcase(dirs[0]) == os.path.normcase(base):
        return "", ("the shards sit beside the index in %s, which holds the manifest too"
                    % (dirs[0],))
    return dirs[0], ""


# --- cli ------------------------------------------------------------------------
