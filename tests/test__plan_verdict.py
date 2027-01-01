#!/usr/bin/env python3
"""
The cases for `manifest/_plan_verdict.py` - whether the plan's exact bytes were
already validated clean, so a writing verb's check before its write is not made
twice over bytes nothing changed.

- **A kept verdict is found for the same bytes and no other** (`pv1`): one byte
  of a shard changed, or another day, finds none.
- **A plan git cannot place keeps nothing** (`pv2`): the keep says why, and
  nothing is found - the validation is then made.
- **Only the newest `KEEP` verdicts stay** (`pv3`).
- **A verdict that lies cannot let an invalid plan through** (`pv4`): with a
  forged clean verdict for an invalid plan, `audit-task.py note` skips its
  check before the write, and the check after it refuses and rolls back - the
  bytes are unchanged. Without the forgery the check before the write refuses
  first. The two refusals are told apart by their text.
- **A writing verb keeps the verdict its checks graded** (`pv5`): after a note,
  the plan as written is found clean, so the next verb's check before its
  write is skipped.
- **Each phase's schema answer is kept for the next process** (`pv6`): the
  answers a validation adds are read back by the next `schema_answers` under
  the same `validator_digest`, and under another one none is.
- **A verdict is kept for written bytes only when they are the plan
  validated** (`pv7`): `keep_written` keeps it for bytes assembling exactly
  the plan handed in, and refuses for a plan one value apart.
- **A writing verb keeps each phase's schema answer** (`pv8`): after a note,
  the store holds an answer for every phase of the plan.
"""
import datetime
import io
import json
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _plan_verdict as M                          # noqa: E402

_INDEX = {"meta": {"version": 3},
          "phases": [{"id": "P1", "title": "one", "shard": "phases/P1.json"}]}


def _shard(depends=()):
    return {"id": "P1", "title": "one", "status": "pending",
            "tasks": [{"id": "P1.1", "title": "a task", "status": "pending",
                       "files": ["a.py"], "dependsOn": list(depends)}]}


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=2)
        fh.write("\n")


def _project(tmp, name, depends=(), repo=True):
    root = os.path.join(tmp, name)
    _write(os.path.join(root, "docs", "audit", "audit-plan.json"), _INDEX)
    _write(os.path.join(root, "docs", "audit", "phases", "P1.json"), _shard(depends))
    _write(os.path.join(root, ".claude", "audit.config.json"),
           {"manifestPath": "docs/audit/audit-plan.json"})
    if repo:
        _harness.git(root, "init", "-q")
    return root, os.path.join(root, "docs", "audit", "audit-plan.json")


def _bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def _key_cases(check, tmp):
    root, mpath = _project(tmp, "keys")
    day = datetime.date(2026, 11, 18)
    kept = M.keep_clean(mpath, day)
    found = M.was_clean(mpath, day)
    other_day = M.was_clean(mpath, datetime.date(2026, 11, 19))
    shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
    held = _bytes(shard)
    with open(shard, "ab") as fh:
        fh.write(b" ")
    moved = M.was_clean(mpath, day)
    with open(shard, "wb") as fh:
        fh.write(held)
    back = M.was_clean(mpath, day)
    check("pv1 a kept verdict is found for the same bytes on the same day, and "
          "not after one byte of a shard changed or on another day: kept %r / "
          "found %r / other day %r / moved %r / back %r"
          % (kept, found, other_day, moved, back),
          kept is None and found is True and other_day is False
          and moved is False and back is True)

    bare, bare_plan = _project(tmp, "no-repo", repo=False)
    ceiling = os.environ.get("GIT_CEILING_DIRECTORIES")
    os.environ["GIT_CEILING_DIRECTORIES"] = tmp
    try:
        said = M.keep_clean(bare_plan, day)
        seen = M.was_clean(bare_plan, day)
    finally:
        if ceiling is None:
            os.environ.pop("GIT_CEILING_DIRECTORIES", None)
        else:
            os.environ["GIT_CEILING_DIRECTORIES"] = ceiling
    check("pv2 a plan git cannot place keeps no verdict, says why, and finds "
          "none: %r / %r" % (said, seen),
          isinstance(said, str) and "git could not place" in said and seen is False)

    store = M.store_dir(mpath)
    for i in range(M.KEEP + 3):
        M.keep_clean(mpath, day + datetime.timedelta(days=i + 1))
    names = [n for n in os.listdir(store) if n.endswith(".json")]
    check("pv3 only the newest KEEP verdicts stay: %d kept of %d written"
          % (len(names), M.KEEP + 4), len(names) == M.KEEP)


def _answer_cases(check, tmp):
    import _manifest_rules as rules
    root, mpath = _project(tmp, "answers")
    plan = M._mio.load_manifest(mpath)
    schema = rules.load_validation_schema()[0]
    known = M.schema_answers(mpath)
    rules.validate(plan, schema=schema, known=known)
    said = M.keep_schema_answers(known)
    again = M.schema_answers(mpath)
    real = M.validator_digest
    M.validator_digest = lambda: "other code"
    try:
        other = M.schema_answers(mpath)
    finally:
        M.validator_digest = real
    check("pv6 each phase's schema answer a validation adds is read back by the "
          "next process under the same code, and under other code none is: "
          "kept %r / read %d of %d live / other code %d"
          % (said, len(again["answers"]), len(known["live"]),
             len(other["answers"])),
          said is None and len(known["live"]) == 1
          and set(known["live"]) <= set(again["answers"])
          and other["answers"] == {})

    written, wplan = _project(tmp, "written")
    plan = M._mio.load_manifest(wplan)
    apart = json.loads(json.dumps(plan))
    apart["phases"][0]["title"] = "another title"
    refused = M.keep_written(wplan, apart)
    after_refusal = M.was_clean(wplan)
    kept = M.keep_written(wplan, plan)
    check("pv7 keep_written keeps the verdict for bytes that assemble exactly "
          "the plan handed in, and not for a plan one value apart: refused %r "
          "/ found after it %r / kept %r / found %r"
          % (refused, after_refusal, kept, M.was_clean(wplan)),
          isinstance(refused, str) and "not the plan" in refused
          and after_refusal is False and kept is None
          and M.was_clean(wplan) is True)


def _note(root, mpath):
    task = _loader.load_script("audit-task.py", "audit_task_pv")
    lines = []
    real_stdin = sys.stdin
    sys.stdin = io.StringIO("a note\n")
    try:
        code = task.main(["note", "P1.1", mpath, "--project-dir", root,
                          "--text", "-"], out=lines.append)
    finally:
        sys.stdin = real_stdin
    return code, "\n".join(str(x) for x in lines)


def _verb_cases(check, tmp):
    root, mpath = _project(tmp, "forged", depends=["P9.9"])
    shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
    before = _bytes(shard)
    forged = M.keep_clean(mpath)
    code, said = _note(root, mpath)
    check("pv4 a forged clean verdict for an invalid plan skips only the check "
          "before the write: the check after it refuses, and the shard is as "
          "it was: forged %r / exit %r / unchanged %r / %s"
          % (forged, code, _bytes(shard) == before, said[:300]),
          forged is None and code == 1 and _bytes(shard) == before
          and "would leave the manifest invalid" in said
          and "already invalid" not in said)

    plain, plain_plan = _project(tmp, "plain", depends=["P9.9"])
    code2, said2 = _note(plain, plain_plan)
    check("pv4b with no verdict kept the check before the write refuses the "
          "invalid plan first: exit %r / %s" % (code2, said2[:300]),
          code2 == 1 and "already invalid" in said2
          and "would leave the manifest invalid" not in said2)

    good, good_plan = _project(tmp, "good")
    code3, said3 = _note(good, good_plan)
    check("pv5 a note keeps the verdict its checks graded: the plan as written "
          "is found clean: exit %r / found %r / %s"
          % (code3, M.was_clean(good_plan), said3[:200]),
          code3 == 0 and M.was_clean(good_plan) is True)
    import _manifest_rules as rules
    known = M.schema_answers(good_plan)
    rules.validate(M._mio.load_manifest(good_plan),
                   schema=rules.load_validation_schema()[0], known=known)
    check("pv8 a note keeps each phase's schema answer for the next verb: the "
          "plan as written is validated with every phase answered from the "
          "store and none added: %d read / %d after / live %d"
          % (known["read"], len(known["answers"]), len(known.get("live") or [])),
          known["read"] > 0 and len(known["answers"]) == known["read"]
          and len(known.get("live") or []) == 1)


def _selftest():
    def body(check):
        tmp = _harness.fixture_root("plan-verdict-")
        try:
            _key_cases(check, tmp)
            _answer_cases(check, tmp)
            _verb_cases(check, tmp)
        finally:
            _harness.remove_tree(tmp)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__plan_verdict.py --selftest\n")
    raise SystemExit(2)
