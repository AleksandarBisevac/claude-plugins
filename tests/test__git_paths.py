#!/usr/bin/env python3
"""
The cases for `_git_paths.py` - the readers of git's NUL-separated listings.

Each reader is fed output holding a space, a quote, a tab, a newline and a
non-ASCII character in one name: every one of those is a byte git quotes in
line output, so a reader that splits by line, or unquotes by hand, returns a
spelling that is not the path.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _git_paths as M                             # noqa: E402

ODD = 'a b"c\td\neé.py'
SHA1 = "1" * 40
SHA2 = "ab" * 20


# --- cases --------------------------------------------------------------------
def _cases(check):
    got = M.names("plain.py\0%s\0dir/x.py\0" % (ODD,))
    check("gp1 names() reads every NUL field verbatim - space, quote, tab, "
          "newline and a non-ASCII byte kept: %r" % (got,),
          got == ["plain.py", ODD, "dir/x.py"])
    check("gp2 ...and empty output is [], for None too",
          M.names("") == [] and M.names(None) == [])
    st = M.status_entries(" M %s\0R  new name.py\0old\tname.py\0?? café.py\0"
                          % (ODD,))
    check("gp3 status_entries() keeps a rename record's two paths, and the "
          "records around it, verbatim: %r" % (st,),
          st == [(" M", ODD, ""), ("R ", "new name.py", "old\tname.py"),
                 ("??", "café.py", "")])
    check("gp4 ...status_paths() names both halves of the rename",
          M.status_paths("R  b.py\0a.py\0") == ["b.py", "a.py"])
    check("gp5 ...and empty status output is []",
          M.status_entries("") == [] and M.status_paths("") == [])
    log = "@%s\0\n%s\0two.py\0@%s\0@%s\0\nthree.py\0" % (SHA1, ODD, SHA2, SHA1)
    rows = M.log_names(log, "@")
    check("gp6 log_names() pairs each name with its commit - the newline git "
          "puts before a commit's first name dropped, a commit with no names "
          "contributing nothing: %r" % (rows,),
          rows == [(SHA1, ODD), (SHA1, "two.py"), (SHA1, "three.py")])
    check("gp7 ...a name that merely starts with the marker is a name, not a "
          "commit line",
          M.log_names("@%s\0\n@notasha.py\0" % (SHA1,), "@")
          == [(SHA1, "@notasha.py")])
    check("gp8 ...and empty log output is []", M.log_names("", "@") == [])
    check("gp9 LISTING_WORDS holds the words that make git print paths",
          {"--name-only", "--porcelain", "ls-files", "diff-tree"}
          <= M.LISTING_WORDS and "-z" not in M.LISTING_WORDS)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__git_paths.py --selftest\n")
    raise SystemExit(2)
