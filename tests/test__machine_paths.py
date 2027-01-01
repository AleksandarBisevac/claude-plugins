#!/usr/bin/env python3
"""
The cases for `_machine_paths.py` - what counts as machine identity in a string,
and how the plugin's own text is scrubbed of it before a committed file keeps it.

WHAT IS PINNED, and why each one is here rather than trusted:

- **Every shape, both directions.** Each machine-path shape is named by the
  detector and removed by the redaction, and each has an ALLOW twin that a
  widened pattern would wrongly rewrite. A scrub only ever seen redacting may
  be redacting everything.
- **The pre-reject drops nothing real.** `may_hold_path` skips the regexes for a
  string with none of the characters a machine path needs. The case runs the
  full redaction twice over one corpus - once through the shipped pre-reject,
  once with it replaced by a match-all - and demands identical output, so a
  pre-reject narrowed past a shape fails by naming the string.
- **The roots are resolved once, and a change is still seen.** The checkout,
  home and temp roots are kept per state of what they read; `mc1`, `mc2` and
  `mc4` change HOME, the working directory and `tempfile.tempdir` between two
  redactions in one process and demand the new root replaced whole, and `mc3`
  and `mc5` count `realpath` calls so a memo that stopped remembering is red.
- **The old door still opens.** `_journal_io` re-exports these names as the SAME
  objects, so `tools/check-committed-pii.py` and every caller keep judging by
  the one pattern set.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import json
import os
import re
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402
from _output import safe_stdio                     # noqa: E402
import _machine_paths as M                         # noqa: E402
import _journal_io                                 # noqa: E402


def _samples():
    """One machine-path string per shape, each built so this file never spells
    one whole, and each paired with an allow twin."""
    return (
        ("posix-home", "/".join(("", "Users", "someone", "x")),
         "docs/users/x.md"),
        ("windows-user-path", "C:\\" + "\\".join(("Users", "someone", "x")) + "\\f",
         "C:docs"),
        ("session-slug", "/x/" + "-".join(("", "Users", "someone", "Desktop")) + "/s",
         "see docs/users-guide.md"),
        ("escaped-path", "%2F".join(("q=", "Users", "someone", "x")),
         "q=%2Fdocs%2Fx"),
        ("tempdir-session", "/".join(("", "private", "tmp", "claude-501", "p")),
         "src/tmp/claude-7.ts"),
        ("tempdir-session", "/".join(("", "var", "folders", "ab", "cdef", "T",
                                      "audit-red-1", "npmrc")),
         "docs/var/folders/ab/T/x.md"),
        ("unexpanded-home", "cwd=" + "~" + "/probe/notes.md",
         "costs ~5% more, see src/~/x"),
    )


def _bare_slugs():
    """Machine-path strings with NO separator and no percent sign: the only
    shapes the pre-reject's dash literals exist for, so a mutation that drops
    either literal cannot hide behind a sample that carries a `/`."""
    return ("-".join(("", "Users", "someone", "Desktop")),
            "-".join(("", "home", "someone", "work")),
            "-".join(("", "private", "tmp", "claude", "probe")))


def _shape_patterns():
    """{name: pattern} over the shape table, whatever else a row carries."""
    return dict((row[0], row[1]) for row in M.MACHINE_PATH_SHAPES)


def _needle_lines():
    """A line firing every ARM of every shape, in each spelling the arm accepts:
    both home words, a separator kept and cut, a backslash at one escaping depth
    and at two, a percent escape in either letter case, and the upper-case
    spelling a case-insensitive shape reads. A needle that one arm can do
    without is found only by a line that takes that arm, so the arms are listed
    rather than sampled. Built in pieces, so this file spells no path whole."""
    bs = chr(92)
    who = "someone"
    return (
        "/".join(("", "Users", who, "x")),
        "/".join(("", "home", who, "x")),
        "among them: " + "/".join(("Users", who, "p", "x.js")),
        "open file://localhost" + "/".join(("", "Users", who, "r.html")),
        "C:" + bs + "Users" + bs + who,
        "C:" + bs * 2 + "Users" + bs * 2 + who,
        bs * 2 + "server" + bs + "share" + bs + "f",
        bs * 4 + "server" + bs * 2 + "share" + bs * 2 + "f",
        "/projects/" + "-".join(("", "home", who)) + "/s.jsonl",
        "D:" + bs + "p" + bs + "C-" + "-".join(("", "Users", who)),
        "dir C-" + "-".join(("", "Users", who)) + " here",
        '{"b":"' + "-".join(("", "home", who)) + '"}',
        "/projects/" + "-".join(("", "private", "tmp", "probe")) + "/s",
        "%2F".join(("q=", "Users", who, "x")),
        "%2f".join(("q=", "home", who, "x")),
        "q=" + "%5C".join(("", "Users", who)),
        "q=" + "%5c".join(("", "USERS", who)),
        "/".join(("", "private", "tmp", "claude-501", "p")),
        "/".join(("", "TMP", "CLAUDE-7", "p")),
        "/".join(("", "var", "folders", "ab", "T", "x")),
        "/".join(("", "VAR", "Folders", "ab")),
        "at C:" + bs + "x" + bs + "Temp" + bs + "claude-1",
        "at C:" + bs + "x" + bs + "TEMP" + bs + "CLAUDE-1",
        "cwd=" + "~" + "/probe/notes.md",
        "(" + "~" + "/x)",
    )


def _strip_needles(line, needles, flags):
    """`line` with every occurrence of every needle removed, repeated until none
    is left - one pass can join the halves around a removed needle into a new
    one - and case-folded exactly where the shape's own pattern is."""
    spelled = re.compile("|".join(re.escape(n) for n in needles), flags & re.I)
    while True:
        cut = spelled.sub("", line)
        if cut == line:
            return cut
        line = cut


def _needle_cases(check):
    """A shape's needles are part of its contract: its pattern cannot match a
    string holding none of them, so a line `NEEDLE` rejects is a line no shape
    could have fired on. The prefilter in `tools/check-committed-pii.py` skips
    such a line, and a needle that is not mandatory would blind that detector
    on exactly the spelling the needle missed - with every other case green."""
    rows = M._MACHINE_PATH_SHAPES
    bare = [row[0] for row in rows
            if len(row) < 3 or not row[2] or not all(row[2])]
    samples, real = _corpus()
    lines = list(_needle_lines()) + samples + real
    fired, still = {}, []
    for row in rows:
        name, pattern = row[0], row[1]
        needles = row[2] if len(row) > 2 and row[2] else ()
        hits = [s for s in lines if pattern.search(s)]
        fired[name] = len(hits)
        for s in hits:
            cut = _strip_needles(s, needles, pattern.flags) if needles else s
            if pattern.search(cut):
                still.append((name, cut[:60]))
    check("mp17 a shape whose needles are stripped from a line no longer fires: "
          "every line that fires a shape - one per arm and spelling, the "
          "samples and the shipped example plan - is quiet once the shape's own "
          "needles are cut from it. Rows with no needle %r, lines per shape %r, "
          "still firing %r" % (bare, fired, still[:6]),
          not bare and not still
          and all(fired.get(row[0], 0) > 0 for row in rows))

    needle = getattr(M, "NEEDLE", None)
    unseen = sorted(set(name for name, count in fired.items()
                        for s in lines
                        if needle is not None
                        and _shape_patterns()[name].search(s)
                        and not needle.search(s)))
    rejected = (sum(1 for s in real if not needle.search(s))
                if needle is not None else 0)
    # THE SECOND DIRECTION: a NEEDLE matching everything passes the first half by
    # construction and saves nothing, so the share it rejects is counted.
    check("mp18 NEEDLE, the one alternation built from every row's needles, "
          "accepts every line any shape fires on and rejects most of the "
          "shipped example plan's strings (%d of %d): shapes it missed %r"
          % (rejected, len(real), unseen),
          needle is not None and unseen == [] and rejected > len(real) // 2)


def _corpus():
    """Every sample, plus every string of the shipped example plan and its shards."""
    strings = list(_bare_slugs())
    for _name, raw, allow in _samples():
        strings += [raw, allow, "probe at %s here" % (raw,)]
    here = os.path.join(_output.REPO_ROOT, "examples", "acme-store")
    found = []

    def walk(value):
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    if here:
        for dirpath, _dirs, files in os.walk(here):
            for name in files:
                if name.endswith(".json"):
                    with open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                        walk(json.load(fh))
    return strings, found


def _cases(check):
    proj = _harness.fixture_root("machine-paths-")
    try:
        repo = os.path.join(proj, "repo")
        os.makedirs(os.path.join(repo, "src"))
        got = []
        for name, raw, allow in _samples():
            said = "probe at %s here" % (raw,)
            red = M.redacted_free_text(repo, said)
            got.append((name, M.machine_path_shape(said) == name,
                        raw not in red and M.machine_path_shape(red) is None,
                        M.machine_path_shape(allow) is None
                        and M.redacted_free_text(repo, allow) == allow))
        check("mp1 each shape is named by the detector and removed by the "
              "redaction, and its allow twin is left byte for byte: %r" % (got,),
              all(g[1] and g[2] and g[3] for g in got))

        inside = os.path.join(repo, "src", "a.py")
        out = M.redacted_free_text(repo, "wrote %s and %s" % (inside, os.path.join(
            repo, "..", "elsewhere", "b.txt")))
        check("mp2 an in-repo absolute path becomes repo-relative and an "
              "outside one the outside token, the sentence around both kept: %r"
              % (out,),
              out == "wrote src/a.py and %s" % (M.OUTSIDE_TOKEN,))

        # THE PRE-REJECT, both directions. First: it must accept every shape.
        check("mp3 the pre-reject lets every shape sample through, and every "
              "bare dash-joined slug that carries no separator at all, and "
              "the detector really names those slugs: %r"
              % ([n for n, raw, _a in _samples() if not M.may_hold_path(raw)]
                 + [x for x in _bare_slugs() if not M.may_hold_path(x)],),
              all(M.may_hold_path(raw) for _n, raw, _a in _samples())
              and all(M.may_hold_path(x) and M.machine_path_shape(x) is not None
                      for x in _bare_slugs()))
        samples, real = _corpus()
        corpus = samples + real
        shipped = M._MAY_HOLD_PATH
        fast = [M.redacted_free_text(repo, s) for s in corpus]
        M._MAY_HOLD_PATH = re.compile("")
        try:
            slow = [M.redacted_free_text(repo, s) for s in corpus]
        finally:
            M._MAY_HOLD_PATH = shipped
        differ = [s[:60] for s, a, b in zip(corpus, fast, slow) if a != b]
        check("mp4 the shipped pre-reject and a match-all give the same output "
              "over %d strings (%d from the shipped example plan): differ=%r"
              % (len(corpus), len(real), differ),
              not differ and len(real) > 50)
        # SECOND DIRECTION: a pre-reject that accepts everything would pass mp4
        # by construction, so the share it skips is counted.
        skipped = sum(1 for s in real if not M.may_hold_path(s))
        check("mp5 the pre-reject actually skips strings (%d of the example "
              "plan's %d): a match-all would pass mp4 and save nothing"
              % (skipped, len(real)), skipped > len(real) // 2)

        tree = {"a": ["x %s y" % (_samples()[0][1],), {"k": 3, "ok": "plain words"}],
                "n": None, "b": True}
        keep = json.dumps(tree, sort_keys=True)
        scrubbed = M.scrubbed_values(repo, tree)
        check("mp6 scrubbed_values returns a NEW structure with every string "
              "scrubbed, keys and scalars untouched, the argument unchanged: %r"
              % (scrubbed,),
              json.dumps(tree, sort_keys=True) == keep
              and scrubbed["a"][1] == {"k": 3, "ok": "plain words"}
              and scrubbed["n"] is None and scrubbed["b"] is True
              and M.machine_path_shape(json.dumps(scrubbed)) is None
              and scrubbed["a"][0].startswith("x ")
              and scrubbed["a"][0].endswith(" y"))

        home = "/".join(("", "Users", "someone", "work", "secret", "run.py"))
        row = {"steps": [{"command": "python3 " + home, "note": "ran " + home},
                         {"command": "python3 " + home}],
               "other": {"command": "python3 " + home}}
        kept = M.scrubbed_values(repo, row,
                                 exempt=M.exempt_positions(["/steps/*/command"]))
        plain = M.scrubbed_values(repo, row)
        check("mp8 a value at an EXEMPT POSITION passes through byte for byte, "
              "every index the wildcard covers included, while a sibling "
              "free-text field AND a field of the same NAME at another "
              "position are still scrubbed - the exemption is where a value "
              "sits, never what its key is called: %r" % ((kept, plain),),
              [s["command"] for s in kept["steps"]]
              == [s["command"] for s in row["steps"]]
              and home not in kept["steps"][0]["note"]
              and home not in kept["other"]["command"]
              and home not in json.dumps(plain)
              and row["steps"][0]["note"].endswith(home))
        whole = M.scrubbed_values(repo, row, exempt=M.exempt_positions(["/steps"]))
        check("mp9 an exempt position covers the whole subtree under it, and "
              "nothing outside it: %r" % (whole,),
              whole["steps"] == row["steps"]
              and home not in whole["other"]["command"])

        said = M.executed_value_refusal(repo, "meta.buildCommands.test",
                                        "python3 " + home)
        inner = M.executed_value_refusal(
            repo, "testGate", "sh " + os.path.join(repo, "tools", "gate.sh"))
        check("mp10 a machine path in an executed value is refused naming the "
              "field, the shape and the remedy a command can take - a "
              "repo-relative or PATH-resolved spelling, never a placeholder "
              "that would stop it running - and never the value; an in-repo "
              "absolute path is refused as the checkout root: %r"
              % ((said, inner),),
              said and "meta.buildCommands.test" in said and "posix-home" in said
              and "PATH" in said and "repo-relative" in said
              and "someone" not in said and "<home>" not in said
              and inner and "checkout-root" in inner and repo not in inner)
        check("mp11 ALLOW twin: a repo-relative command and a PATH-resolved "
              "one are no refusal - a door that refused every command would "
              "pass mp10: %r"
              % ([M.executed_value_refusal(repo, "testGate", v)
                  for v in ("python3 tools/gate.py", "npx vitest run",
                            ["test", "lint"])],),
              all(M.executed_value_refusal(repo, "testGate", v) is None
                  for v in ("python3 tools/gate.py", "npx vitest run",
                            ["test", "lint"])))

        # THE ONE PREDICATE `tools/check-committed-pii.py` now reads too
        # (`shape_fires`): a home directory deep enough still fires with its
        # leading separator cut, and a sentence's words joined by slashes do
        # not pick up a separator from standing nowhere near one.
        _pattern = _shape_patterns()["posix-home"]
        _cut = "among them: Users/someone/p/x.js"
        _prose = "callers pass home/cwd/project directories"
        check("mp16 shape_fires still finds a cut home path (no leading "
              "separator, but deep enough) and leaves alone a prose phrase "
              "slashes merely join (shallower, no separator either): cut=%r "
              "prose=%r"
              % ([m.group(0) for m in _pattern.finditer(_cut)
                  if M.shape_fires("posix-home", m)],
                 [m.group(0) for m in _pattern.finditer(_prose)
                  if M.shape_fires("posix-home", m)]),
              any(M.shape_fires("posix-home", m)
                  for m in _pattern.finditer(_cut))
              and not any(M.shape_fires("posix-home", m)
                         for m in _pattern.finditer(_prose)))

        _spaced_root_cases(check, proj)

        check("mp7 the journal re-exports the SAME objects, so the detector "
              "tool and every old caller judge by one pattern set",
              _journal_io.MACHINE_PATH_SHAPES is M.MACHINE_PATH_SHAPES
              and _journal_io.machine_path_shape is M.machine_path_shape
              and _journal_io.redacted_free_text is M.redacted_free_text
              and _journal_io.OUTSIDE_TOKEN == M.OUTSIDE_TOKEN
              and _journal_io.canonical is M.canonical)
    finally:
        _harness.remove_tree(proj)


def _spaced_root_cases(check, proj):
    """A machine root holding a space - a home directory, the checkout's own
    root - is one path to the scrub, not two words.

    The fixture builds both under a directory named with a space and points
    HOME at it for the length of the block, so the run does not depend on the
    temp directory the sweep happened to hand this suite. Every fragment of
    the home spelling is asked for in the output, because a scrub that stops
    at the space leaves the tail of the user's path beside the token."""
    home = os.path.join(proj, "Some One")
    repo = os.path.join(home, "My Projects", "repo")
    os.makedirs(os.path.join(repo, "src"))
    os.makedirs(os.path.join(home, ".config"))
    os.makedirs(os.path.join(home, "My Projects", "other"))
    said = "read %s and %s and %s then %s" % (
        os.path.join(home, ".config", "tool"),
        os.path.join(repo, "src", "a.py"),
        os.path.join(home, "My Projects", "other", "b.txt"),
        os.path.join(home, "My Docs", "c.md"))
    want = "read %s and src/a.py and %s then %s" % (
        M.OUTSIDE_TOKEN, M.OUTSIDE_TOKEN, M.OUTSIDE_TOKEN)
    held = dict((k, os.environ.get(k)) for k in ("HOME", "USERPROFILE"))
    os.environ["HOME"] = home
    os.environ["USERPROFILE"] = home
    try:
        free = M.redacted_free_text(repo, said)
        output = M.redacted_paths(repo, said)
        bare = M.redacted_free_text(repo, "home is %s" % (home,))
    finally:
        for key, value in held.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    fragments = ("One", "Projects", ".config", "other", "b.txt", "Docs", "c.md")
    check("mp12 a home root and a checkout root that HOLD A SPACE are each "
          "replaced whole - no fragment of the user's path survives beside "
          "the token - and a path inside the spaced checkout stays "
          "repo-relative, in free text and in program output alike: %r"
          % ((free, output, bare),),
          free == want and output == want
          and bare == "home is %s" % (M.OUTSIDE_TOKEN,)
          and not [f for f in fragments if f in free + output + bare])
    plain = "see docs/My Projects.md and src/a b/c.py"
    check("mp13 ALLOW twin for mp12: a repo-relative path holding a space is "
          "no machine root and is kept byte for byte: %r"
          % (M.redacted_free_text(repo, plain),),
          M.redacted_free_text(repo, plain) == plain)

    # The Windows shape, built on every OS: the home is named with a drive
    # and backslashes, and a posix-spelled home is named drive-less - the
    # spelling `abspath` rewrites with the current drive on Windows.
    for label, home, line in (
            ("backslash", "C:\\Users\\Some One",
             "read C:\\Users\\Some One\\My Projects\\proj\\notes.md ok"),
            ("drive-less", "/Users/Some One",
             "read /Users/Some One/My Projects/proj/notes.md ok")):
        known = M._known_roots(None, environ={"HOME": home})
        got = M.redacted_free_text(None, line, known=known)
        check("mp14 a home holding a space, spelled the Windows way (%s), is "
              "replaced whole: %r" % (label, got),
              got == "read %s ok" % (M.OUTSIDE_TOKEN,))

    # A relative spelling is no machine root: it would otherwise scrub that
    # substring out of ordinary repository text.
    ordinary = "see proj/sub/notes.md and rel dir/x.md"
    for rel in ("proj/sub", "rel dir", "proj\\sub"):
        known = M._known_roots(None, environ={"HOME": rel})
        kept = M.redacted_free_text(None, ordinary, known=known)
        check("mp15 a RELATIVE home spelling (%r) adds no known root and "
              "leaves ordinary text alone: %r" % (rel, kept),
              kept == ordinary
              and not [r for r in known if r[0] in ("proj/sub", "rel dir")])


def _escape_cases(check):
    bs = chr(92)
    dbl = bs + bs
    # A CRLF described as backslash-r backslash-n, then doubled for JSON: every
    # segment between two separators is ONE character, which no server, share
    # or user name is. Several spellings so one lucky length cannot pass.
    quiet = [dbl + "r" + dbl + "r" + dbl + "n",
             "text " + dbl + "r" + dbl + "n" + dbl + "r" + dbl + "n done",
             dbl + dbl + "r" + dbl + dbl + "n" + dbl + dbl + "t" + dbl,
             "a" + dbl + "t" + dbl + "b" + dbl + "n" + dbl]
    got = [(s, M.machine_path_shape(s)) for s in quiet]
    check("escaped control characters written as backslash sequences (a CRLF "
          "described as backslash-r backslash-n, doubled for JSON) are not a "
          "Windows user path, while an escaped C:/Users/<name> home and an "
          "escaped UNC server/share path still are (quiet side, %d strings, "
          "found %r)" % (len(quiet), [g for g in got if g[1] is not None]),
          all(g[1] is None for g in got))
    # The other direction, for the mutation that makes the shape never fire.
    home = "C:" + dbl + "Users" + dbl + "someone" + dbl + "x"
    unc = dbl + dbl + "server" + dbl + "share" + dbl + "f"
    short = dbl + dbl + "ab" + dbl + "cd" + dbl + "f"
    kept = [(label, M.machine_path_shape("probe at %s here" % (s,)))
            for label, s in (("home", home), ("unc", unc), ("two-char", short))]
    check("escaped control characters written as backslash sequences are not a "
          "Windows user path, while an escaped C:/Users/<name> home and an "
          "escaped UNC server/share path still are (found side: an escaped "
          "home, an escaped UNC path and a two-character server/share, %r)"
          % (kept,),
          all(k[1] == "windows-user-path" for k in kept))


# The variables and the temp directory the roots memo keys on, held and put
# back around each memo case so the rest of the suite sees the process's own.
_HELD_ENV = ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "TMPDIR", "TEMP",
             "TMP")


def _restore(held, tempdir, cwd):
    for key, value in held.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    tempfile.tempdir = tempdir
    os.chdir(cwd)


def _counting_realpath(calls, real):
    """A `realpath` that appends each path it is asked about to `calls` and
    answers as `real` does."""
    def counted(path, *args, **kwargs):
        calls.append(path)
        return real(path, *args, **kwargs)
    return counted


def _memo_cases(check):
    """The roots are resolved once per state of what they read, and a change
    to that state between two calls in one process is seen by the second.

    The fixture's home, temp directory and checkouts all sit under one
    scratch directory that is itself none of them, and each home holds a
    SPACE: without its home as a known root the token grammar ends the path
    at the space and the tail survives beside the token, so a memo answering
    with the roots from before the change leaves a fragment a case can name."""
    base = _harness.fixture_root("machine-paths-memo-")
    home_a = os.path.join(base, "Home One")
    home_b = os.path.join(base, "Home Two")
    temp = os.path.join(base, "t")
    repo_a = os.path.join(base, "work", "repo")
    repo_b = os.path.join(base, "elsewhere", "Other Repo")
    for path in (home_a, home_b, temp, os.path.join(repo_a, "src"),
                 os.path.join(repo_b, "src")):
        os.makedirs(path)
    held = dict((k, os.environ.get(k)) for k in _HELD_ENV)
    held_tempdir, held_cwd = tempfile.tempdir, os.getcwd()
    try:
        for key in ("HOMEDRIVE", "HOMEPATH"):
            os.environ.pop(key, None)
        for key in ("TMPDIR", "TEMP", "TMP"):
            os.environ[key] = temp
        tempfile.tempdir = temp
        said = "read %s then %s"
        os.environ["HOME"] = os.environ["USERPROFILE"] = home_a
        first = M.redacted_free_text(repo_a, said % (
            os.path.join(home_a, "My Notes", "a.md"), os.path.join(repo_a, "src", "x.py")))
        os.environ["HOME"] = os.environ["USERPROFILE"] = home_b
        second = M.redacted_free_text(repo_a, said % (
            os.path.join(home_b, "My Notes", "b.md"), os.path.join(repo_a, "src", "x.py")))
        output = M.redacted_paths(repo_a, "at %s" % (
            os.path.join(home_b, "My Notes", "b.md"),))
        want = said % (M.OUTSIDE_TOKEN, "src/x.py")
        check("mc1 HOME changed between two redactions in one process: the "
              "second replaces the NEW home whole, in free text and program "
              "output alike, no fragment of it kept beside the token: %r"
              % ((first, second, output),),
              first == want and second == want
              and output == "at %s" % (M.OUTSIDE_TOKEN,)
              and "Notes" not in second + output)

        # The temp directory set on `tempfile` alone, no variable changed.
        temp_c = os.path.join(base, "Temp Three")
        os.makedirs(temp_c)
        tempfile.tempdir = temp_c
        moved = M.redacted_free_text(repo_a, "kept %s" % (
            os.path.join(temp_c, "My Run", "c.log"),))
        check("mc4 the temp directory set on `tempfile` between two "
              "redactions, no environment variable changed: the new one is "
              "replaced whole, no fragment kept beside the token: %r" % (moved,),
              moved == "kept %s" % (M.OUTSIDE_TOKEN,))
        tempfile.tempdir = temp

        # Each path spelled as the working directory spells it, which is the
        # spelling `.` resolves to.
        os.chdir(repo_a)
        here_a = M.redacted_free_text(".", "wrote %s" % (
            os.path.join(os.getcwd(), "src", "x.py"),))
        os.chdir(repo_b)
        in_b = os.path.join(os.getcwd(), "src", "y.py")
        here_b = M.redacted_free_text(".", "wrote %s" % (in_b,))
        rel_b = M.repo_relative_or_token(".", in_b)
        check("mc2 the checkout changed between two redactions in one process "
              "(the project spelled `.`, the working directory moved): the "
              "second is spelled against the NEW checkout: %r"
              % ((here_a, here_b, rel_b),),
              here_a == "wrote src/x.py" and here_b == "wrote src/y.py"
              and rel_b == "src/y.py")
        os.chdir(held_cwd)

        # A project spelling no earlier call used, so the first redaction
        # resolves its roots and every later one must not.
        # Free text holding only repo-relative tokens, and program output
        # holding no path token: neither resolves a path of its own, so every
        # `realpath` either makes is the roots'.
        fresh = os.path.join(repo_a, "src", "..")
        free_lines = ["see src/f%d.py and docs/n%d.md" % (i, i) for i in range(200)]
        plain_lines = ["step %d finished" % (i,) for i in range(200)]
        one, many, rel = [], [], []
        real = os.path.realpath
        os.path.realpath = _counting_realpath(one, real)
        try:
            M.redacted_free_text(fresh, free_lines[0])
            M.redacted_paths(fresh, plain_lines[0])
            os.path.realpath = _counting_realpath(many, real)
            free = [M.redacted_free_text(fresh, line) for line in free_lines]
            plain = [M.redacted_paths(fresh, line) for line in plain_lines]
            os.path.realpath = _counting_realpath(rel, real)
            spelled = [M.repo_relative_or_token(fresh, "src/f%d.py" % (i,))
                       for i in range(len(free_lines))]
        finally:
            os.path.realpath = real
        check("mc3 the roots are resolved ONCE for many strings: the first "
              "redaction against a new project resolves them (%d realpath "
              "calls) and %d more strings through both redactions add %d, "
              "each string kept as written: %s"
              % (len(one), len(free_lines) + len(plain_lines), len(many),
                 _output.some_of(many, render=repr)),
              len(one) > 0 and many == [] and free == free_lines
              and plain == plain_lines)
        check("mc5 resolving many paths against one project resolves each PATH "
              "and the project ONCE: the project asked %d time(s) over %d "
              "paths, every answer repo-relative: %s"
              % (rel.count(fresh), len(spelled),
                 _output.some_of(spelled, render=repr)),
              rel.count(fresh) == 1 and len(rel) > len(spelled)
              and spelled == ["src/f%d.py" % (i,) for i in range(len(spelled))])
    finally:
        _restore(held, held_tempdir, held_cwd)


def _selftest():
    return _harness.run(lambda check: (_cases(check), _escape_cases(check),
                                       _needle_cases(check),
                                       _harness.stage(check, "mc-block",
                                                      _memo_cases)))


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__machine_paths.py --selftest\n")
    raise SystemExit(2)
