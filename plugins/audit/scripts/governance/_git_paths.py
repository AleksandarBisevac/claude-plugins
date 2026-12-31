"""The readers of git's NUL-separated path listings.

Without `-z`, git quotes a path holding a non-ASCII byte, a quote, a backslash,
a tab or a newline (`"caf\\303\\251.py"`), and a caller splitting by line reads
that spelling as a different path; `-c core.quotepath=off` lifts only the
non-ASCII half. With `-z` every path arrives verbatim between NUL bytes, so each
listing on the commit path passes `-z` and is read here. This module runs no git:
each caller keeps its own runner and hands the output over.

`LISTING_WORDS` are the argv words that make a git call print paths;
`_output_lints.unquoted_git_listing_violations()` reports an argv literal holding
one of them and no `-z`.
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

LISTING_WORDS = frozenset(("--name-only", "--name-status", "--porcelain",
                           "ls-files", "ls-tree", "diff-tree", "--raw",
                           "--numstat"))


def _slashed(path):
    """Forward slashes: an allow-list is built from `os.path` joins, and two
    spellings of one path compare unequal."""
    return path.replace("\\", "/")


def names(out):
    """The paths of `--name-only -z`, `ls-files -z` or `ls-tree --name-only -z`
    output, in git's order; [] for empty output."""
    return [_slashed(f) for f in (out or "").split("\0") if f]


def status_entries(out):
    """`[(xy, path, source)]` from `status --porcelain -z` output.

    A rename or copy record (`R`/`C` in either column) is followed by a second
    NUL field holding the path it came from, so it carries two paths; `source`
    is "" for every other record.
    """
    fields = (out or "").split("\0")
    entries, i = [], 0
    while i < len(fields):
        rec = fields[i]
        i += 1
        if len(rec) < 4:
            continue
        xy, path, source = rec[:2], _slashed(rec[3:]), ""
        if ("R" in xy or "C" in xy) and i < len(fields):
            source = _slashed(fields[i])
            i += 1
        entries.append((xy, path, source))
    return entries


def status_paths(out):
    """Every path a `status --porcelain -z` output names, both halves of a
    rename or copy included."""
    return [p for _xy, path, source in status_entries(out)
            for p in (path, source) if p]


def _is_header(field, marker):
    body = field[len(marker):]
    return (field.startswith(marker) and len(body) in (40, 64)
            and all(c in "0123456789abcdef" for c in body))


def log_names(out, marker):
    """`[(commit, path)]` from `log --format=<marker>%H --name-only -z` output.

    Git ends the format line with NUL and opens the commit's name list with a
    newline, so the first name of each commit arrives prefixed by one; a field
    is a commit line when it is `marker` followed by a full hex object name.
    A name before any commit line is dropped.
    """
    rows, commit = [], None
    for field in (out or "").split("\0"):
        if field.startswith("\n"):
            field = field[1:]
        if not field:
            continue
        if _is_header(field, marker):
            commit = field[len(marker):]
        elif commit:
            rows.append((commit, _slashed(field)))
    return rows
