#!/usr/bin/env python3
"""
The cases for `_merge_bytes.py` - the one three-way merge of a path's bytes.

WHAT IS PINNED, and why each one is here rather than trusted:

- **The cases the verb's own merge answered before it moved.** A clean merge of
  two edits in different places, a conflict of two edits in one place, sides that
  are equal, a side that equals the base, and a deletion against an edit - each
  with the answer `integrate-task.py` gave when the function lived there.
- **The conflict count is read off git's exit code,** so a fixture with exactly
  two clashing hunks says two, and one with a single clash says one: a fixture
  with one clash alone could not tell a count from a constant.
- **Both entry points call this function and neither holds another copy.** The
  check reads the two sources, because a copy re-added beside a working import
  would leave every behavioural case green.
- **Git that cannot be started raises, it is not a conflict.** The verb's exit 4
  and the drive's refusal to re-file both hang on telling the two apart; the case
  runs with an empty PATH.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import ast
import os
import re
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
from _output import safe_stdio                     # noqa: E402
import _merge_bytes as M                           # noqa: E402

BASE = b"one\ntwo\nthree\nfour\nfive\nsix\nseven\n"
TOP = b"ONE\ntwo\nthree\nfour\nfive\nsix\nseven\n"
BOTTOM = b"one\ntwo\nthree\nfour\nfive\nsix\nSEVEN\n"
BOTH = b"ONE\ntwo\nthree\nfour\nfive\nsix\nSEVEN\n"


def _source(rel):
    with open(os.path.join(_output.SCRIPTS_DIR, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def _string_pieces(node):
    """The string constants under `node`, leaving out any under a list, tuple or
    set: those are separate argv words, which no join turns into one verb."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return []
    if isinstance(node, ast.Constant):
        return [(node.lineno, node.col_offset, node.value)] \
            if isinstance(node.value, str) else []
    return [p for child in ast.iter_child_nodes(node) for p in _string_pieces(child)]


def _merge_file_spellings(src):
    """Line numbers where `src` spells the `merge-file` verb: a string literal in
    either quote style, or a call argument assembled from pieces that joins to it.

    The pieces are joined in SOURCE order (line, then column): `ast.walk` is
    breadth first, so a three-piece concatenation such as `'merge' + '-' + 'file'`
    visits the outer operand before the inner pair and joins as `filemerge-`. A
    verb split across list elements is several argv words and not the verb, so
    constants under a list or tuple are not joined."""
    lines = set(src.count("\n", 0, m.start()) + 1
                for m in re.finditer(r"['\"]merge-file['\"]", src))
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Call):
            continue
        for arg in list(node.args) + [k.value for k in node.keywords]:
            for part in ast.walk(arg):
                pieces = sorted(_string_pieces(part))
                if "".join(p[2] for p in pieces) == "merge-file":
                    lines.add(node.lineno)
    return sorted(lines)


def _without_path(call):
    saved = os.environ.get("PATH")
    os.environ["PATH"] = os.path.join(_output.REPO_ROOT, "no-such-directory")
    try:
        return call()
    except (OSError, subprocess.SubprocessError) as exc:
        return exc
    finally:
        if saved is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = saved


def _cases(check):
    check("m1 two edits in different places merge clean, and the result holds both "
          "- compared as bytes, because a merge that kept only one side is the "
          "wrong answer a presence check would pass",
          M.merge_bytes(TOP, BASE, BOTTOM) == (BOTH, None),
          repr(M.merge_bytes(TOP, BASE, BOTTOM)))
    one = M.merge_bytes(b"A\ntwo\n", b"one\ntwo\n", b"B\ntwo\n")
    far = b"\n".join(b"keep%d" % (n,) for n in range(8)) + b"\n"
    two = M.merge_bytes(b"A\n" + far + b"C\n", b"one\n" + far + b"three\n",
                        b"B\n" + far + b"D\n")
    check("m2 two edits to one line are refused as a conflict naming ONE hunk, and "
          "two clashes in one file name TWO - the count is git's exit code, so "
          "the two fixtures differ where a constant would not",
          one == (None, "1 conflicting hunk(s)") and two == (None, "2 conflicting hunk(s)"),
          repr((one, two)))
    check("m3 equal sides need no merge: the same bytes come back whether or not "
          "they differ from the base",
          M.merge_bytes(TOP, BASE, TOP) == (TOP, None)
          and M.merge_bytes(BASE, BASE, BASE) == (BASE, None))
    check("m4 a side equal to the base yields the other side, in BOTH directions "
          "- the one that ignores the second reads a phase tree that moved as a "
          "task that wrote nothing",
          M.merge_bytes(BASE, BASE, TOP) == (TOP, None)
          and M.merge_bytes(TOP, BASE, BASE) == (TOP, None))
    check("m5 a deletion against an edit, an absent side and a link are refused "
          "with the reason that names them, and no git is asked",
          M.merge_bytes(None, BASE, TOP)
          == (None, "one side is deleted, absent at the base or a link")
          and M.merge_bytes(TOP, BASE, None)[0] is None
          and M.merge_bytes(TOP, ("link", "x"), BOTTOM)[0] is None)
    check("m6 a file added by both sides with different bytes has no base and is "
          "merged against an empty one: git calls that a conflict, so it is one "
          "here rather than a pick of a side",
          M.merge_bytes(b"x\n", None, b"y\n")[0] is None)
    check("m7 binary content is refused, not merged: the answer says git refused "
          "it, and is not the hunk count a text conflict gives",
          M.merge_bytes(b"\0\1\2a", b"\0\1\2", b"\0\1\2b")[0] is None
          and "conflicting hunk" not in M.merge_bytes(b"\0\1\2a", b"\0\1\2",
                                                       b"\0\1\2b")[1])
    raised = _without_path(lambda: M.merge_bytes(TOP, BASE, BOTTOM))
    check("m8 git that cannot be started RAISES, so the verb can say 'could not be "
          "asked' and the drive can refuse to re-file - it is not returned as a "
          "conflict: %r" % (raised,),
          isinstance(raised, (OSError, subprocess.SubprocessError)))
    verb = _source("git/integrate-task.py")
    drive = _source("governance/drive-phase.py")
    held = [len(_merge_file_spellings(t)) for t in (verb, drive)]
    scratch = ["x = _git_run('merge-file', a)\n",
               "x = subprocess.run(['git', 'merge' + '-file'])\n",
               'x = _git_run("merge-file")\n',
               "x = subprocess.run(['git', 'merge' + '-' + 'file'])\n"]
    seen = [_merge_file_spellings(t) for t in scratch]
    check("m9 EACH ENTRY POINT CALLS THE ONE MERGE AND HOLDS NONE: both name "
          "`_merge_bytes.merge_bytes`, neither defines `merge_bytes`, and neither "
          "spells `merge-file` in a call or a quote of either kind - the shared "
          "module does, which proves the walk can see it; a scratch source with the "
          "verb single-quoted, double-quoted or assembled from two or three pieces is refused, and a verb split across "
          "list elements is several argv words and is not",
          "_merge_bytes.merge_bytes(" in verb and "_merge_bytes.merge_bytes(" in drive
          and not re.search(r"^def merge_bytes\b", verb, re.M)
          and held == [0, 0]
          and len(_merge_file_spellings(_source("git/_merge_bytes.py"))) > 0
          and all(len(x) == 1 for x in seen)
          and _merge_file_spellings("x = f(['merge', '-file'])\n") == [],
          repr((held, seen)))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__merge_bytes.py --selftest\n")
    raise SystemExit(2)
