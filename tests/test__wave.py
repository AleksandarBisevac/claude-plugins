#!/usr/bin/env python3
"""
The cases for `_wave.py` - which ready tasks may run together, and what an
overlap between two of them is.

Every case is pure data in, data out: no repository, no temp directory. Fixtures
are chosen so the wrong implementation disagrees with the right one - `w4` uses a
sibling that shares only a name prefix (`src` vs `src-old/`), which a
`startswith` without the separator would call an overlap, and `w6` is the
quiet-tree direction for the lockfile class (an ordinary overlap must NOT be
non-mergeable).

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _wave as M                                  # noqa: E402


def _t(tid, *files):
    return {"id": tid, "files": list(files)}


def _o(tid, files, outputs):
    """A ready task declaring `outputs` patterns beside its `files`."""
    return dict(_t(tid, *files), outputs=list(outputs))


def _outputs_cases(check):
    """Disjointness is read over BOTH halves of what a task declares: the
    `files` it edits and the `outputs` patterns its run produces. Every fixture
    keeps the two tasks' `files` disjoint, so a selector reading `files` alone
    puts them in one wave and these cases go red."""
    shared = M.select([_o("P1.1", ["src/a.py"], ["reports/*.json"]),
                       _o("P1.2", ["src/b.py"], ["reports/run.json"])], 2)
    check("wp1 two tasks with disjoint files whose outputs patterns overlap "
          "are NOT one wave - the second is deferred as an overlap with the "
          "first: %r" % (shared,),
          shared["wave"] == ["P1.1"]
          and [d["id"] for d in shared["deferred"]] == ["P1.2"]
          and shared["deferred"][0]["reason"] == "overlap"
          and shared["deferred"][0]["with"] == "P1.1")

    against_files = M.select([_o("P1.1", ["src/a.py"], ["docs/gen/*.md"]),
                              _t("P1.2", "docs/gen/index.md")], 2)
    under_dir = M.select([_t("P1.1", "docs"),
                          _o("P1.2", ["src/b.py"], ["docs/gen/*.md"])], 2)
    check("wp2 an outputs pattern overlaps another task's files entry it "
          "covers, and a files directory entry overlaps an outputs pattern "
          "under it: %r %r" % (against_files, under_dir),
          against_files["wave"] == ["P1.1"]
          and against_files["deferred"][0]["id"] == "P1.2"
          and under_dir["wave"] == ["P1.1"]
          and under_dir["deferred"][0]["id"] == "P1.2")

    # The over-fire twin: a reading that called every pair of outputs an
    # overlap, or every pattern sharing a top directory, goes red here; and a
    # pattern the shared rule refuses (it begins at the repository itself)
    # covers nothing, so it may not defer anybody either.
    apart = M.select([_o("P1.1", ["src/a.py"], ["reports/a/*.json"]),
                      _o("P1.2", ["src/b.py"], ["reports/b/*.json"]),
                      _o("P1.3", ["src/c.py"], ["reports/a/x.md"])], 3)
    refused = M.select([_o("P1.1", ["src/a.py"], ["**/out.json"]),
                        _o("P1.2", ["src/b.py"], ["reports/out.json"])], 2)
    check("wp3 SECOND DIRECTION: outputs patterns that reach no common path, "
          "and a pattern the shared rule refuses, keep disjoint-files tasks "
          "in one wave: %r %r" % (apart, refused),
          apart["wave"] == ["P1.1", "P1.2", "P1.3"] and apart["deferred"] == []
          and refused["wave"] == ["P1.1", "P1.2"]
          and refused["deferred"] == [])

    hit = M.overlap(_o("P1.2", ["src/b.py"], ["reports/run.json"]),
                    _o("P1.1", ["src/a.py"], ["reports/*.json"]))
    lock = M.overlap(_o("P1.1", ["src/a.py"], ["web/*.yaml"]),
                     _t("P1.2", "web/pnpm-lock.yaml"))
    check("wp4 an outputs overlap NAMES BOTH TASKS in id order and the path "
          "both reach (the literal the pattern covers), and a pattern "
          "reaching a lockfile another task edits is non-mergeable: %r %r"
          % (hit, lock),
          hit is not None and hit["tasks"] == ["P1.1", "P1.2"]
          and hit["paths"] == ["reports/run.json"] and hit["mergeable"] is True
          and lock is not None and lock["mergeable"] is False
          and lock["nonMergeable"] == ["web/pnpm-lock.yaml"])

    # A `files` entry is a literal path, so the bracketed directory names of a
    # dynamic-route layout are names, not character classes: a reading that
    # took `[slug]` for a glob calls `app/[slug]/page.tsx` an overlap of
    # `app/s/page.tsx` and of `app/[id]/page.tsx` and serialises all three.
    routes = [_t("P1.1", "app/[slug]/page.tsx"), _t("P1.2", "app/[id]/page.tsx"),
              _t("P1.3", "app/s/page.tsx"), _t("P1.4", "src/*.py"),
              _t("P1.5", "src/b.py")]
    pairs = [M.overlap(routes[i], routes[j])
             for i in range(len(routes)) for j in range(i + 1, len(routes))]
    together = M.select(routes, len(routes))
    check("wp5 files entries are compared LITERALLY - three dynamic-route "
          "tasks share one wave, and a files entry spelling a star covers no "
          "sibling: %r %r" % (together, pairs),
          together["wave"] == ["P1.1", "P1.2", "P1.3", "P1.4", "P1.5"]
          and together["deferred"] == [] and pairs == [None] * len(pairs))

    # Both twins of the literal reading: an outputs pattern is still a pattern
    # over a bracketed files path, and the same bracketed literal in two tasks'
    # files is still one path - a reading that stopped matching any segment
    # holding a bracket goes red on the second half.
    star = M.overlap(_o("P1.1", ["src/a.py"], ["app/*/page.tsx"]),
                     _t("P1.2", "app/[slug]/page.tsx"))
    deferred = M.select([_o("P1.1", ["src/a.py"], ["app/*/page.tsx"]),
                         _t("P1.2", "app/[slug]/page.tsx")], 2)
    same = M.overlap(_t("P1.1", "app/[slug]/page.tsx"),
                     _t("P1.2", "app/[slug]/page.tsx"))
    check("wp6 an outputs pattern still overlaps a files path it covers, "
          "bracketed segment and all, and one bracketed literal in two tasks' "
          "files is one shared path: %r %r %r" % (star, deferred, same),
          star is not None and star["tasks"] == ["P1.1", "P1.2"]
          and star["paths"] == ["app/[slug]/page.tsx"]
          and deferred["wave"] == ["P1.1"]
          and [d["id"] for d in deferred["deferred"]] == ["P1.2"]
          and same is not None and same["paths"] == ["app/[slug]/page.tsx"])


def _select_cases(check):
    two = [_t("P1.1", "src/a.py"), _t("P1.2", "src/b.py")]
    got = M.select(two, 2)
    check("w1 two disjoint ready tasks at width 2 are ONE wave of two: %r"
          % (got,), got["wave"] == ["P1.1", "P1.2"] and got["deferred"] == [])

    one = M.select(two, 1)
    check("w2 width 1 is today's path - the first task in order, alone, the "
          "other deferred and named as waiting on width: %r" % (one,),
          one["wave"] == ["P1.1"]
          and [d["id"] for d in one["deferred"]] == ["P1.2"]
          and one["deferred"][0]["reason"] == "width")

    lone = M.select([_t("P1.1"), _t("P1.2", "src/b.py")], 3)
    check("w3 a task with empty `files` runs ALONE even when width allows more, "
          "because it cannot be proved disjoint: %r" % (lone,),
          lone["wave"] == ["P1.1"]
          and lone["deferred"][0]["reason"] == "undeclared")

    after = M.select([_t("P1.1", "src/a.py"), _t("P1.2"),
                      _t("P1.3", "src/c.py")], 3)
    check("w3b an empty-files task met AFTER a chosen one is deferred, and a "
          "later disjoint task still joins - skipping is not stopping: %r"
          % (after,),
          after["wave"] == ["P1.1", "P1.3"]
          and after["deferred"][0]["id"] == "P1.2")

    nest = M.select([_t("P1.1", "src"), _t("P1.2", "src/deep/x.py:10-20"),
                     _t("P1.3", "src-old/y.py")], 3)
    check("w4 a directory entry covers its subpath (a `:line` suffix is "
          "dropped) and a sibling sharing only a name prefix does not: %r"
          % (nest,),
          nest["wave"] == ["P1.1", "P1.3"]
          and nest["deferred"][0]["id"] == "P1.2"
          and nest["deferred"][0]["with"] == "P1.1"
          and nest["deferred"][0]["reason"] == "overlap")

    check("w4b nothing ready is an EMPTY wave that says so, not a wave of "
          "nobody: %r" % (M.select([], 2),),
          M.select([], 2) == {"wave": [], "deferred": []})

    refused = []
    for bad in (0, -1, None, "auto", True):
        try:
            M.select(two, bad)
            refused.append(False)
        except ValueError:
            refused.append(True)
    check("w4c a width that is not an integer of at least 1 is refused loudly - "
          "'auto' is resolved by the caller, and a 0 must not read as 'run "
          "nothing, successfully': %r" % (refused,), all(refused))


def _fixer(tid, suite, *files):
    """A ready task whose `tests.add` names `suite`, as a plan writes the entry."""
    return dict(_t(tid, *files), tests={"add": ["%s: the case that fixes it"
                                                % (suite,)]})


def _base_red_cases(check):
    suite = "tests/test_s.py"
    ready = [_t("P1.1", "src/a.py"), _t("P1.2", "src/b.py"),
             _fixer("P1.3", suite, "src/c.py")]
    first = M.select(ready, 1, red_at_base=[suite])
    wide = M.select(ready, 3, red_at_base=[suite])
    plain_one, plain_wide = M.select(ready, 1), M.select(ready, 3)
    # The over-fire twin: a suite red at base that NO ready task names must
    # leave the order exactly as it was - a selector that promoted every task
    # carrying a tests.add, or the last one, would move P1.3 here too.
    other = M.select(ready, 1, red_at_base=["tests/test_t.py"])
    empty = M.select(ready, 1, red_at_base=[])
    check("ws9 a ready task whose tests.add names a suite red at base is "
          "selected first, and selection is unchanged when no suite is red at "
          "base: %r" % ((first, wide, other, empty),),
          first["wave"] == ["P1.3"]
          and [d["id"] for d in first["deferred"]] == ["P1.1", "P1.2"]
          and wide["wave"] == ["P1.3", "P1.1", "P1.2"]
          and plain_one["wave"] == ["P1.1"]
          and plain_wide["wave"] == ["P1.1", "P1.2", "P1.3"]
          and other == plain_one and empty == plain_one)


def _overlap_cases(check):
    a, b = _t("P1.1", "src/app.py"), _t("P1.2", "src", "docs/x.md")
    hit = M.overlap(a, b)
    check("w5 an overlap NAMES BOTH TASKS and the path both reach (the more "
          "specific of the two entries): %r" % (hit,),
          hit is not None and hit["tasks"] == ["P1.1", "P1.2"]
          and hit["paths"] == ["src/app.py"])

    check("w5b ...and order of arguments changes neither the pair's id order "
          "nor the paths: %r" % (M.overlap(b, a),),
          M.overlap(b, a) == hit)

    check("w5c disjoint tasks overlap in nothing - None, not an empty record: "
          "%r" % (M.overlap(_t("P1.1", "a.py"), _t("P1.2", "b.py")),),
          M.overlap(_t("P1.1", "a.py"), _t("P1.2", "b.py")) is None)

    plain = M.overlap(_t("P1.1", "src/app.py"), _t("P1.2", "src/app.py"))
    check("w6 an ordinary shared file is mergeable (the quiet direction for "
          "the lockfile class): %r" % (plain,),
          plain is not None and plain["mergeable"] is True)

    lock = M.overlap(_t("P1.1", "web/pnpm-lock.yaml", "a.py"),
                     _t("P1.2", "web/pnpm-lock.yaml"))
    check("w7 a lockfile overlap is NON-MERGEABLE and still names both "
          "tasks: %r" % (lock,),
          lock is not None and lock["mergeable"] is False
          and lock["tasks"] == ["P1.1", "P1.2"]
          and lock["nonMergeable"] == ["web/pnpm-lock.yaml"])

    mixed = M.overlap(_t("P1.1", "a.py", "Cargo.lock"),
                      _t("P1.2", "a.py", "Cargo.lock"))
    check("w7b one lockfile among ordinary shared paths makes the whole "
          "overlap non-mergeable, and says which path did: %r" % (mixed,),
          mixed["mergeable"] is False
          and mixed["paths"] == ["Cargo.lock", "a.py"]
          and mixed["nonMergeable"] == ["Cargo.lock"])

    check("w7c a task with no declared files overlaps nothing it can name - "
          "None here, because `select` is what keeps it alone: %r"
          % (M.overlap(_t("P1.1"), _t("P1.2", "a.py")),),
          M.overlap(_t("P1.1"), _t("P1.2", "a.py")) is None)


def _r(tid, files, readers):
    """A ready task whose `files` hold `readers`, each recorded by a dated
    note with a `reader` key - the record a declared reader leaves."""
    return dict(_t(tid, *files), notes=[
        {"at": "2026-01-01T00:00:00Z", "reader": r, "text": "reads it"}
        for r in readers])


def _reader_cases(check):
    """A file a task declared only as a reader is no file it changes: two
    tasks reading one file are one wave, and an edit of that file by one is
    still an overlap with a task that changes it."""
    both = M.select([_r("P1.1", ["src/a.py", "src/shared.py"], ["src/shared.py"]),
                     _r("P1.2", ["src/b.py", "src/shared.py"], ["src/shared.py"])], 2)
    check("wr1 two tasks declaring one file only as a reader are one wave: %r"
          % (both,), both["wave"] == ["P1.1", "P1.2"] and not both["deferred"])
    one_edits = M.select([_t("P1.1", "src/a.py", "src/shared.py"),
                          _r("P1.2", ["src/b.py", "src/shared.py"],
                             ["src/shared.py"])], 2)
    check("wr2 a task that changes the file another only reads is one wave "
          "with it - the change is met at the integration, which compares "
          "what each tree changed: %r" % (one_edits,),
          one_edits["wave"] == ["P1.1", "P1.2"])
    check("wr2b THE TWIN: an ordinary entry of one file in two tasks is still "
          "an overlap when neither records it as a reader: %r" % (M.select(
              [_t("P1.1", "src/a.py", "src/shared.py"),
               _t("P1.2", "src/b.py", "src/shared.py")], 2),),
          M.select([_t("P1.1", "src/a.py", "src/shared.py"),
                    _t("P1.2", "src/b.py", "src/shared.py")], 2)["wave"]
          == ["P1.1"])
    check("wr3 readers() reads the notes' `reader` keys, bare and once each, "
          "and nothing else a note holds: %r" % (M.readers(_r(
              "P1.1", ["a"], ["x.py/", "x.py", "y.py"])),),
          M.readers(_r("P1.1", ["a"], ["x.py/", "x.py", "y.py"]))
          == ["x.py", "y.py"]
          and M.readers({"id": "P1.1", "notes": [{"text": "x.py"}, "y.py"]})
          == [])


def _cases(check):
    _harness.stage(check, "ws", _select_cases)
    _harness.stage(check, "wr", _reader_cases)
    _harness.stage(check, "wb", _base_red_cases)
    _harness.stage(check, "wo", _overlap_cases)
    _harness.stage(check, "wp", _outputs_cases)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__wave.py --selftest\n")
    raise SystemExit(2)
