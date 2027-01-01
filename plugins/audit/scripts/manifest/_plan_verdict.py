#!/usr/bin/env python3
"""
Whether the plan's exact bytes were already validated clean - so the check a
writing verb makes BEFORE its write is not made again over bytes nothing
changed.

WHAT IT SKIPS AND WHAT IT NEVER SKIPS. A verb that writes the plan validates it
twice: before the write, to refuse laying a change on a plan that is already
invalid (its findings would be blamed on the change), and after the write, to
refuse a change that leaves the plan invalid. Only the first is ever answered
from here. A verdict is kept only for a validation that found nothing, under a
key (`verdict_key`) made of every byte the plan is assembled from, the
validator's own code and schema, and the day mute expiries are graded against
(`_manifest_vocab.mute_today`) - the only inputs `validate()` has. The check
after a write is always made. So a kept verdict that lies - one written by hand
for bytes that were never clean - can only change WHICH refusal an invalid plan
meets ("already invalid" rather than "would leave it invalid"), never let an
invalid plan through.

A WRITER THAT VALIDATES BEFORE IT WRITES. The drive validates the plan with its
change made to a copy, then writes; `keep_written` keeps the verdict for the
bytes it wrote when they assemble exactly the copy it validated clean, so the
next verb's check before its write is not made over them again.

WHY IT PAYS. A drive call runs several writing verbs in a row, each its own
process, and each one's check before its write re-reads what the previous
verb's check after its write had just graded: the same bytes, the same answer,
a whole validation of every phase each time.

AND EACH PHASE'S SCHEMA ANSWER. The check after a write is never skipped, but
most of its time is the published schema walked over every phase again, while a
write changes one. `schema_answers` hands `_manifest_rules.validate` the memo it
reads (`known`: the comment above `_manifest_rules._answer_of`) - each phase's
schema answer, keyed by that phase's own bytes, the schema and
`validator_digest` - and `keep_schema_answers` keeps what the validation added
in `ANSWERS_FILE`, beside the verdicts. Every hand-written rule still reads the
whole plan, and a phase whose bytes changed is walked by the schema again; a
kept answer that lies can hide a schema warning about bytes it names, never a
finding, since the schema check raises warnings alone.

WHERE. One small file per verdict under the git common directory
(`VERDICT_DIR`), as the kept selections are: in no tree, no ignore list and no
record, and shared by every worktree of one clone - harmless, since the key is
the content. A plan git cannot place, or one any of whose files cannot be read,
keeps no verdict and is always validated. The newest `KEEP` verdicts are kept.
Every failure here is a verdict not kept or not found - the validation is then
made, as it always was - so nothing in this module can refuse a write.

This module carries no `--selftest` of its own; its cases live in
`tests/test__plan_verdict.py` - see `tests/_harness.py`.

Stdlib only, Python 3.8 compatible.
"""
import hashlib
import json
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
import _loader  # noqa: E402  (load_hooks_config: git_place)
import _manifest_io as _mio  # noqa: E402  (plan_files, atomic_write_text)
import _manifest_vocab as _vocab  # noqa: E402  (mute_today)

# The directory under the git common directory the verdicts live in.
VERDICT_DIR = "audit-plan-verdicts"
# How many verdicts are kept: the newest by write time. A drive call's verbs
# need the last one; the rest let a second tree of the clone keep its own.
KEEP = 32
# The file each phase's schema answer is kept in - not a `.json`, which
# `_prune` reads as a verdict - and how many answers it keeps: every phase of
# the plan last validated, then the newest of the rest, so a second tree of the
# clone keeps its own.
ANSWERS_FILE = "phase-schema.answers"
ANSWERS_KEEP = 4096
# The bound on the one git question that places the store.
GIT_TIMEOUT_SECONDS = 10
# The directory whose files are the validator and the schema it reads.
SCHEMA_DIR = os.path.join(_output.PLUGIN_ROOT, "schema")


def _file_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def validator_digest():
    """The sha256 of the code and schema a validation runs: every `.py` under
    the plugin's `scripts/` and every file of its `schema/`, each under its
    name. Wider than what `validate()` imports, on purpose: a helper added to
    the validator later is inside it without anybody listing it."""
    digest = hashlib.sha256()
    files = [("scripts/" + rel, path)
             for rel, path in _output.py_files(_output.SCRIPTS_DIR)]
    if os.path.isdir(SCHEMA_DIR):
        files += [("schema/" + name, os.path.join(SCHEMA_DIR, name))
                  for name in sorted(os.listdir(SCHEMA_DIR))
                  if os.path.isfile(os.path.join(SCHEMA_DIR, name))]
    for name, path in files:
        data = _file_bytes(path)
        digest.update(b"%s\0%d\0" % (name.encode("utf-8"), len(data)))
        digest.update(data)
    return digest.hexdigest()


def verdict_key(mpath, today=None):
    """The key a verdict on the plan at `mpath` is kept under, or None when a
    file of the plan cannot be read: the validator's digest, the day, and
    every plan file's name and bytes. `today` is a `datetime.date`; None asks
    `_manifest_vocab.mute_today()`."""
    try:
        digest = hashlib.sha256()
        digest.update(validator_digest().encode("ascii"))
        digest.update(b"\0%s\0" % (str(today or _vocab.mute_today()).encode("ascii"),))
        for path in _mio.plan_files(mpath):
            data = _file_bytes(path)
            digest.update(b"%s\0%d\0" % (os.path.basename(path).encode("utf-8"),
                                         len(data)))
            digest.update(data)
        return digest.hexdigest()
    except (OSError, ValueError, TypeError, KeyError):
        return None


def store_dir(mpath):
    """Where the verdicts for the plan at `mpath` live, or None when git
    cannot place the directory holding it."""
    try:
        got, _why = _loader.load_hooks_config(modname="audit__config").git_place(
            os.path.dirname(os.path.abspath(mpath)), ["--git-common-dir"],
            timeout=GIT_TIMEOUT_SECONDS)
        common = (got or [""])[0]
        if not common:
            return None
        if not os.path.isabs(common):
            common = os.path.join(os.path.dirname(os.path.abspath(mpath)), common)
        return os.path.join(os.path.realpath(common), VERDICT_DIR)
    except Exception:                                          # noqa: BLE001
        return None


def _verdict_file(store, key):
    return os.path.join(store, key[:40] + ".json")


def was_clean(mpath, today=None):
    """True when a validation that found nothing was kept for the plan's
    bytes as they are now; False when none was, or when anything needed to
    tell cannot be read."""
    key = verdict_key(mpath, today)
    store = store_dir(mpath) if key else None
    if not store:
        return False
    try:
        with open(_verdict_file(store, key), encoding="utf-8") as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(kept, dict) and kept.get("key") == key


def keep_clean(mpath, today=None):
    """Keep the verdict that a validation of the plan at `mpath`, as its
    bytes are now, found nothing - the caller has just made it. None when
    kept, else why not (the caller need not say: the next check validates)."""
    key = verdict_key(mpath, today)
    if not key:
        return "a file of the plan could not be read"
    return _keep(mpath, key)


def keep_written(mpath, plan, today=None):
    """Keep the verdict for a plan its writer validated clean BEFORE writing
    it - `plan` as validated, graded on `today` (None: this day) - when the
    bytes at `mpath` now assemble exactly `plan`. None when kept, else why
    not (the next check validates, as it would have).

    The bytes are tied to `plan` by reading them between two keys: the same
    key before and after the read means the plan compared is the plan those
    bytes assemble, whatever writer came between."""
    key = verdict_key(mpath, today)
    if not key:
        return "a file of the plan could not be read"
    try:
        written = _mio.load_manifest(mpath)
    except Exception as exc:                                   # noqa: BLE001
        return "the written plan could not be read: %s" % (exc,)
    if verdict_key(mpath, today) != key:
        return "the plan changed while it was read"
    if written != plan:
        return "the written plan is not the plan that was validated"
    return _keep(mpath, key)


def _keep(mpath, key):
    """Write the verdict `key` for the plan at `mpath`; None when written."""
    store = store_dir(mpath)
    if not store:
        return "git could not place the directory holding %s" % (mpath,)
    try:
        _mio.atomic_write_text(_verdict_file(store, key),
                               json.dumps({"key": key, "clean": True}))
        _prune(store)
    except OSError as exc:
        return "the verdict could not be written: %s" % (exc,)
    return None


def _prune(store):
    """Drop all but the newest `KEEP` verdicts."""
    kept = []
    for name in os.listdir(store):
        path = os.path.join(store, name)
        if name.endswith(".json"):
            try:
                kept.append((os.path.getmtime(path), path))
            except OSError:
                continue
    for _mtime, path in sorted(kept, reverse=True)[KEEP:]:
        try:
            os.remove(path)
        except OSError:
            continue


def schema_answers(mpath):
    """The memo `_manifest_rules.validate(known=...)` reads for the plan at
    `mpath`: the answers kept for this `validator_digest`, or none when the
    store cannot be placed or read - the memo then still answers, within the
    one process, a phase a second validation meets unchanged."""
    store = store_dir(mpath)
    known = {"salt": validator_digest(), "answers": {}, "store": store,
             "read": 0}
    if not store:
        return known
    try:
        with open(os.path.join(store, ANSWERS_FILE), encoding="utf-8") as fh:
            kept = json.load(fh)
    except (OSError, ValueError):
        return known
    if isinstance(kept, dict) and kept.get("salt") == known["salt"] \
            and isinstance(kept.get("answers"), dict):
        known["answers"] = kept["answers"]
        known["read"] = len(kept["answers"])
    return known


def keep_schema_answers(known):
    """Keep the answers `known` holds after a validation: the live phases'
    first, then the rest in the order the file held them - its writer's live
    phases first - up to `ANSWERS_KEEP`. None when kept or when nothing was
    added since the read, else why not (the next validation walks the schema
    over every phase it meets, as it always did)."""
    store = known.get("store") if isinstance(known, dict) else None
    if not store:
        return "the store for the schema answers could not be placed"
    answers = known.get("answers") or {}
    live = [k for k in known.get("live") or [] if k in answers]
    if len(answers) == known.get("read"):
        return None
    kept = dict((k, answers[k]) for k in live)
    for key in answers:
        if len(kept) >= ANSWERS_KEEP:
            break
        kept.setdefault(key, answers[key])
    try:
        _mio.atomic_write_text(os.path.join(store, ANSWERS_FILE), json.dumps(
            {"salt": known.get("salt"), "answers": kept}))
    except OSError as exc:
        return "the schema answers could not be written: %s" % (exc,)
    known["read"] = len(kept)
    known["answers"] = kept
    return None
