#!/usr/bin/env python3
"""
The cases for `_refs.py`, moved out of it - a lint that scans the tree, from
inside the tree it scans.

`M` is the module under test; see `test__cli_fmt.py` for why that prefix and not a
`from ... import` list.

THE ONE SHAPE THIS MOVE HAD TO CARRY WITH IT, AND IT IS THE UNUSUAL ONE. Nothing here
patches a module global, reads `globals()` or slices a source file - the three hazards
the earlier batches were about are all absent. What this suite has instead is a hazard
of its own, and it did not go away by moving: `_refs` scans `tests` as an
ANCHORED surface, so THIS FILE is one of the documents it reads. An anchor written
immediately in front of a `scripts/…py` inside a case would be a REAL reference to a
fixture that exists for four milliseconds, and `c5` - a case in this very file - would
report it as a missing file in the live tree. The suite's first run inside `_refs.py`
proved exactly that: c5 came back red naming ten of its own fixture lines and one
genuine defect, and the ten were indistinguishable from the one. So every fixture path
below is BUILT from `M.PLUGIN_REL` and never spelled, and the anchor lives in
`_ANCHOR_LITERAL` as its own token. The constants moved here with the cases because
nothing in `_refs.py` ever read them; the surface changed name (`scripts/` to `tests/`)
and the rule did not.

`_write` and `_fixture_tree` moved for the same reason - both were declared in
`_refs.py`'s own `# --- selftest ---` section and had no caller outside it.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import ast
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _refs as M                                  # noqa: E402
import _loader                                     # noqa: E402  (the reference resolver)
import _evidence_io as _ev                         # noqa: E402  (follower_line)
# The one home for which files a surface's pictures are OF, asked here the way
# `tools/capture-screenshots.mjs` asks it. Seeding a fixture's sidecar from it is
# what a capture does and is not circular: every RED case below then edits a source
# WITHOUT re-recording, so the two sides of the comparison come from two different
# states of the tree.
import _output                                     # noqa: E402
import _output_lints  # noqa: E402  (the lint half, development code)
import _surface_digest                             # noqa: E402  (the digest sc2 and sc14 read live)


# --- fixture paths: built, never spelled --------------------------------------
_ANCHOR_LITERAL = "${CLAUDE_PLUGIN_ROOT}/"
_FX_SCRIPTS = M.PLUGIN_REL + "/scripts/"
_FX_HOOKS = M.PLUGIN_REL + "/hooks/"
_LINTS_HOME = "tools/lints/"   # where the lint modules moved to; fixture paths build on it
_FX_COMMANDS = M.PLUGIN_REL + "/commands/"
_FX_AGENTS = M.PLUGIN_REL + "/agents/"
_FX_REFERENCE = M.PLUGIN_REL + "/reference/"
# The suites are at the repository root, so a reference to one is repo-relative and
# carries no plugin prefix; `_FX_TESTS_OLD` is the spelling that is stale on sight.
_FX_TESTS = "tests/"
_FX_TESTS_OLD = M.PLUGIN_REL + "/tests/"
# The two lint modules left `scripts/`; their own root is anchor enough.
_FX_LINTS = "tools/lints/"

# The two tools, named rather than spelled as paths, for the same reason every fixture
# path above is built: a basename is what survives a move, and `tool_basename_drift()`
# is the lint that makes that true of `tools/` prose as well.
_MJS_TOOL = "capture-screenshots.mjs"
_GIF_TOOL = "capture-demo-gif.py"

# ONE node invocation, every answer. Each JavaScript string is injected with
# `json.dumps`, which emits a valid JS string literal too - and on Windows that is not a
# nicety, it is the only thing that stops a backslash in a temp path from being read as
# an escape sequence. The import is a `file://` URL rather than a relative specifier
# because `--input-type=module -e` resolves relative imports against the cwd, which is a
# second thing that would have to be right.
_JS_PROBE = """
import { scriptIndex, resolveScript } from %(url)s;
const err = (fn) => {
  try { return { ok: true, value: fn() }; }
  catch (e) { return { ok: false, message: String((e && e.message) || e) }; }
};
const index = {};
for (const [name, paths] of scriptIndex()) index[name] = paths;
process.stdout.write(JSON.stringify({
  index: index,
  depth: err(() => resolveScript(%(depth)s)),
  missing: err(() => resolveScript(%(nosuch)s)),
  emptyTree: err(() => resolveScript(%(nosuch)s, %(empty)s)),
  duplicate: err(() => resolveScript(%(dup)s, %(fixture)s)),
  single: err(() => resolveScript(%(one)s, %(fixture)s)),
  separator: err(() => resolveScript(%(sep)s))
}));
"""


def _tool_src(name):
    """The source text of a `tools/` file, read off the repo root."""
    with open(os.path.join(M.REPO_ROOT, "tools", name), "r", encoding="utf-8") as fh:
        return fh.read()


def _tool_src_refs():
    """`_refs.py`'s own source, the file under test."""
    with open(os.path.join(M.REPO_ROOT, "tools", "lints", "_refs.py"),
              "r", encoding="utf-8") as fh:
        return fh.read()


def _write(root, rel, text):
    path = os.path.join(root, rel.replace("/", os.sep))
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _sc_sidecar(root, entries):
    """The sidecar `screenshot_capture_drift()` reads, written as the tool writes it."""
    _write(root, M._CAPTURED_AT,
           json.dumps({"note": "fixture", "images": entries}) + "\n")


def _sc_digest(root, rel):
    """The hash the tool would have recorded for the bytes now on disk."""
    with open(os.path.join(root, rel.replace("/", os.sep)), "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _sweep_doc(rel, command, prose=""):
    """`command` written into `rel`'s RUNNABLE region, with `prose` outside it.

    The sweep fixtures have to be format-valid now that `M._runnable_text()` reads a
    region rather than the whole file: a bash fence in Markdown, a `run:` block in the
    workflow, `meta.buildCommands` in the manifest. A fixture that ignored that would
    fail every case below for the wrong reason - which is exactly what the first run
    after the region scope landed did, and why this helper exists rather than six
    literals. `prose` goes where each format puts a sentence: a paragraph, a comment,
    an unrelated key.
    """
    if rel.endswith(".md"):
        return "%s\n```bash\n%s\n```\n" % (prose, command)
    if rel.endswith((".yml", ".yaml")):
        return ("# %s\njobs:\n  t:\n    steps:\n      - run: |\n          %s\n"
                % (prose.replace("\n", " "), command))
    return json.dumps({"prose": prose,
                       "meta": {"buildCommands": {"sweep": command}}}, indent=2) + "\n"


# --- the floor `tb2` reads ----------------------------------------------------
# `tb1` answers "did any reference go stale", and that answer is worth nothing from a
# walk nobody watched: a walk that reached one file names no stale reference either.
# So `tb2` carries a floor. The original floor was two ABSOLUTE
# terms, and on the day it was written both sat far below what the run printed beside
# them, so the walk could have shed almost the whole tree and still cleared them. The
# same defect `p1`'s floor had, one file over.
#
# TWO TERMS EACH NOW. The absolute ones are unchanged - they answer "did this walk
# return anything at all", and nothing about them was wrong. The derived ones measure
# the walk against the tree it is supposed to be reading, counted by `_tools_tree_
# size()` rather than by the walk itself.
#
# WHAT THE DERIVED TERMS GIVE UP, SAID RATHER THAN IMPLIED. They COUPLE the walk to
# the tree: delete most of `tools/` and the floor falls with it, so a tree that really
# did shrink stays green - as it should, because the same deletion is a legitimate
# change and no floor derived from the thing it measures can tell the two apart. The
# case that direction leaves uncovered is a `tools/` that emptied, and it is covered
# by the ABSOLUTE terms, which is the whole reason they stay.
#
# THE DIVISORS DIFFER, AND NOT DECORATIVELY. `files` is judged at a fraction because
# the walk filters by extension: a picture or a `.txt` dropped into `tools/` is a file
# the tree holds and the walk is right to skip, and a floor at the full count would
# report that as a lost tree. `checked` counts OCCURRENCES across those files and owes
# no such allowance, so its derived term is one basename literal per file the tree
# holds. The case prints both figures beside both floors, which is where the margin is
# read rather than claimed here.
TB2_CHECKED_MINIMUM = 20
TB2_FILES_MINIMUM = 3
TB2_FILES_DIVISOR = 2


def _tools_tree_size(repo_root):
    """How many files sit under `tools/`, counted WITHOUT the walk under test.

    `os.walk` here and not `M._surface_files()`: a floor derived from the call it is
    judging cannot fail, because the walk that lost the tree shrinks the floor by
    exactly as much. Cruder than that call on purpose - no extension filter - and
    crude in the safe direction for a number a fraction is then taken of.
    """
    total = 0
    top = os.path.join(repo_root, M.TOOLS_REL.replace("/", os.sep))
    for _dir, dirnames, filenames in os.walk(top):
        if "__pycache__" in dirnames:
            dirnames.remove("__pycache__")
        total += len(filenames)
    return total


def _tb2_floors(tree_size):
    """`(checked, files)` - the fewest of each that still evidences a read tree."""
    return (max(TB2_CHECKED_MINIMUM, tree_size),
            max(TB2_FILES_MINIMUM,
                (tree_size + TB2_FILES_DIVISOR - 1) // TB2_FILES_DIVISOR))


def _fixture_tree(tmp, command_line, hook_line=None):
    """A minimal repo: one real script, one commands/ document, one hooks/ file."""
    _write(tmp, _FX_SCRIPTS + "real.py", "# a real file\n")
    _write(tmp, _FX_COMMANDS + "x.md", "Run %s to do the thing.\n" % command_line)
    if hook_line is not None:
        _write(tmp, _FX_HOOKS + "h.py", hook_line + "\n")
    return tmp


# --- reading the plugin's own command documents --------------------------------
# The phase-verb cases below judge REAL product prose rather than a fixture: the
# rule they hold is a rule about `plugins/audit/commands/`, and a fixture would
# encode the assumption instead of the documents.
def _product_doc(rel):
    """A file under `plugins/audit/`, as text. Unreadable comes back EMPTY, which
    every case below fails on - a document that could not be opened must not be
    indistinguishable from one that satisfies the rule."""
    path = os.path.join(M.REPO_ROOT, M.PLUGIN_REL.replace("/", os.sep),
                        *rel.split("/"))
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return ""


def _frontmatter(text, key):
    """One `key: value` line out of a command document's frontmatter, unquoted."""
    hit = re.search(r"^%s:\s*(.+)$" % re.escape(key), text, re.M)
    if hit is None:
        return ""
    val = hit.group(1).strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
        val = val[1:-1]
    return val


def _squash(text):
    """One line, single-spaced - so a substring pin survives a re-wrap of the prose
    it is pinning. A rule that has to keep its line breaks is a rule the next editor
    breaks by tidying it."""
    return " ".join(text.split())


def _question_lines(text, *tokens):
    """Every QUESTION a document asks that names all of `tokens`, squashed to one line.

    A question and not a sentence, which is the whole narrowing: a brief that MENTIONS
    a description and an outcome somewhere in its prose has ASKED its reader nothing,
    and being asked is the entire mechanism of an intent check.

    BLANK-LINE BLOCKS RATHER THAN LINES, because a question long enough to name both
    halves is a question that wraps - the first version of this read physical lines and
    reported the brief as asking nothing while the question sat in front of it, across
    two of them. Blockquote, emphasis and heading markers are stripped as formatting.
    """
    out = []
    for block in re.split(r"\n\s*\n", text):
        line = _squash(block.replace(">", " ")).strip("#* ").strip()
        if not line.endswith("?"):
            continue
        if all(tok in line for tok in tokens):
            out.append(line)
    return out


def _reason_blocks(text, *tokens):
    """Every blank-line block of a document naming all of `tokens`, squashed to one line.

    A BLOCK and not a line, for `_question_lines`' reason: a reason long enough to
    state a cause and its consequence wraps, and a physical-line read reports it
    absent while it sits in front of the reader. ALL tokens in ONE block is the
    narrowing - a document that happens to use the same words in separate paragraphs
    has given its reader no reason at all.
    """
    out = []
    for block in re.split(r"\n\s*\n", text):
        line = _squash(block.replace(">", " ")).strip("#* ").strip()
        if all(tok in line for tok in tokens):
            out.append(line)
    return out


def _return_top_keys(text):
    """The TOP-LEVEL keys of the last JSON-shaped return block in an agent brief.

    Read by INDENTATION rather than by parsing, because the block is a template with
    `...` in it and parses as nothing - and indentation is the only thing that
    separates a sibling key from a field inside one, which is the distinction the
    block exists to record. `[]` when no block is found, which every case reading
    this fails on.
    """
    start = text.rfind("\n{\n")
    if start < 0:
        return []
    block = text[start + 1:]
    end = block.find("\n}")
    if end < 0:
        return []
    return re.findall(r'^ "([A-Za-z]+)":', block[:end], re.M)


def _return_nested_keys(text, parent):
    """The field names declared INSIDE one top-level key of that return block.

    `_return_top_keys` reads the outer layer by indentation and stops there, which
    left the inner one unread: the PROSE naming a field and the TEMPLATE declaring
    it are two sentences, and a case pinning only the prose stayed green while the
    template renamed the field under it. A nested field has no column of its own,
    so this reads braces instead - from `"<parent>": {` to the matching close.
    `[]` for a parent that is not declared, which every case reading this fails on.
    """
    at = text.rfind('"%s": {' % parent)
    if at < 0:
        return []
    start = text.find("{", at)
    depth, i = 0, start
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return re.findall(r'"([A-Za-z]+)":', text[start:i])
        i += 1
    return []


def _md_section(text, heading_prefix):
    """The lines from the first `## ` heading starting with `heading_prefix` up to
    the next `## `. `""` when nothing matches, for `_product_doc`'s reason."""
    out, taking = [], False
    for line in text.split("\n"):
        if line.startswith("## "):
            if taking:
                break
            taking = line.startswith(heading_prefix)
            if not taking:
                continue
        if taking:
            out.append(line)
    return "\n".join(out)


# --- cases --------------------------------------------------------------------
def _cases(check):
    """Nothing else in the tree stats a referenced script path, so this is the gate."""
    # --- the repo root ---------------------------------------------------------------
    # This module used to derive REPO_ROOT itself, three `dirname`s off its own
    # `__file__`, beside an identical derivation in `_output`. One went. The case
    # recomputes the OLD expression rather than asserting the new one looks right.
    import _output as _out
    check("rr1 REPO_ROOT is the one in `_output`, not a second walk that happens "
          "to agree: %r" % (M.REPO_ROOT,), M.REPO_ROOT is _out.REPO_ROOT)
    check("rr2 ...and it is the directory three levels above this module, which "
          "now sits under `tools/lints/` - with `plugins/audit` under it where "
          "every `rel` this module emits expects to find it",
          M.REPO_ROOT == os.path.dirname(os.path.dirname(os.path.dirname(
              os.path.abspath(M.__file__))))
          and os.path.isdir(os.path.join(M.REPO_ROOT, M.PLUGIN_REL.replace("/", os.sep))))

    # --- the tables ----------------------------------------------------------------
    surfaces = [s for s, _m in M.SURFACES]
    check("t1 every SURFACES entry is a real path - a surface pointing at nothing "
          "produces zero matches and reads exactly like a clean surface",
          [s for s in surfaces
           if not os.path.exists(os.path.join(M.REPO_ROOT, s))] == [],
          repr([s for s in surfaces
                if not os.path.exists(os.path.join(M.REPO_ROOT, s))]))
    _overlap = [x for x, _why in M.EXCLUDED
                if any(x == s or x.rstrip("/") == s for s in surfaces)]
    check("t2 nothing is both scanned and excluded - two tables disagreeing about one "
          "file is how an exclusion outlives its reason", _overlap == [], repr(_overlap))

    # --- a missing reference is reported --------------------------------------------
    tmp = tempfile.mkdtemp()
    try:
        _fixture_tree(tmp, "scripts/no-such.py")
        res = M.missing_references(tmp, tmp)
        check("m1 a commands/ file naming a script that is not there is reported",
              len(res["missing"]) == 1
              and res["missing"][0][3] == _FX_SCRIPTS + "no-such.py"
              and res["missing"][0][0] == _FX_COMMANDS + "x.md",
              repr(res["missing"]))
        check("m2 ...and the placeholder/concrete split accounts for it: 1 checked, "
              "0 placeholders, 1 total",
              (res["checked"], len(res["placeholders"]), res["total"]) == (1, 0, 1),
              repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # MUTATION, BOTH DIRECTIONS. m3 is the case that looks vacuous and is not: it is the
    # only one that fails if the check becomes unconditional. m4 changes ONE character of
    # the same name, so a version that merely matched the regex would score m3 and m4
    # identically - `real.py` exists, `rea1.py` does not, and nothing else differs.
    tmp = tempfile.mkdtemp()
    try:
        _fixture_tree(tmp, "scripts/real.py")
        res = M.missing_references(tmp, tmp)
        check("m3 a reference to a file that IS there is not reported, and the run "
              "still says it checked one - the always-fires mutation dies here",
              res["missing"] == [] and res["checked"] == 1, repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        _fixture_tree(tmp, "scripts/rea1.py")
        res = M.missing_references(tmp, tmp)
        check("m4 one character of that same name changed and it is reported again - "
              "the check is the isfile, not the regex",
              len(res["missing"]) == 1
              and res["missing"][0][2] == "scripts/rea1.py", repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- placeholders are classified, never dropped ---------------------------------
    tmp = tempfile.mkdtemp()
    try:
        _fixture_tree(tmp, "scripts/<name>.py and scripts/*.py")
        res = M.missing_references(tmp, tmp)
        check("ph1 a placeholder and a glob are both SEEN (total 2) and both held out of "
              "the stat (checked 0), so neither vanishes and neither is a false miss",
              (res["total"], len(res["placeholders"]), res["checked"],
               res["missing"]) == (2, 2, 0, []), repr(res))
        # The three arguments stay SPELLED where every fixture path is built, and the
        # difference is the point: these are inputs to a pure predicate, not files a
        # case creates. Two are placeholders (held out of the stat by the very rule
        # under test) and the third is a real file, so all three are references this
        # module is happy to have - and keeping them literal is what makes `c1`'s
        # count identical on both sides of the move.
        check("ph2 is_placeholder is the one rule, and it answers for both shapes",
              M.is_placeholder("plugins/audit/scripts/<n>.py")
              and M.is_placeholder("plugins/audit/scripts/*.py")
              and not M.is_placeholder("tools/lints/_refs.py"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- anchored mode ---------------------------------------------------------------
    tmp = tempfile.mkdtemp()
    try:
        # The exact shape hooks/guard-secrets-read.py carries: a CONSUMER repo's file,
        # inside a bash payload, with nothing in front of it.
        _fixture_tree(tmp, "scripts/real.py",
                      hook_line="    bash('python3 -c \"open(\\'scripts/build.py\\')\"')")
        hits = [h for h in M.referenced_paths(tmp) if h[0].startswith(_FX_HOOKS)]
        check("a1 an UNanchored scripts/ path inside a hooks/*.py is a fixture about "
              "somebody else's repo and is not a reference here", hits == [], repr(hits))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        _fixture_tree(tmp, "scripts/real.py",
                      hook_line='    MSG = "python3 \\"' + _ANCHOR_LITERAL
                                + 'scripts/real.py\\" status"')
        hits = [h for h in M.referenced_paths(tmp) if h[0].startswith(_FX_HOOKS)]
        check("a2 ...and the anchored form in the very same position IS one - the mode "
              "narrows by anchor, not by giving up on .py files",
              len(hits) == 1 and hits[0][3] == _FX_SCRIPTS + "real.py", repr(hits))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The same two claims on the REAL files, because a hand-written fixture and a
    # hand-written matcher can encode one assumption twice and agree about nothing.
    real = M.referenced_paths()
    hook_hits = [h for h in real if h[0].startswith(_FX_HOOKS)]
    hook_script_hits = [h for h in hook_hits if h[3].startswith(_FX_SCRIPTS)]
    check("a3 the real hooks/ tree reaches SCRIPTS through one pointer and no "
          "other - ${CLAUDE_PLUGIN_ROOT}/scripts/governance/audit-lock.py, carried "
          "by the hooks that can refuse a manifest write: require-plan on the Edit "
          "side and guard-secrets-read on the shell side. Asserted as the two SETS "
          "rather than as a tally, because the tally rotted the moment the second "
          "of those hooks learned to refuse the write and had to name the same "
          "remedy. The DEPTH is part of the claim: the anchored pattern's tail "
          "spans directories, so a domain folder appearing in the path must keep "
          "the hit resolving to the file rather than dropping it",
          bool(hook_script_hits)
          and set(h[0] for h in hook_script_hits)
          == set([_FX_HOOKS + "require-plan.py",
                  _FX_HOOKS + "guard-secrets-read.py"])
          and set(h[3] for h in hook_script_hits)
          == set([_FX_SCRIPTS + "governance/audit-lock.py"]), repr(hook_script_hits))
    # a4's subject moved with the suite it belongs to. The unanchored
    # `build.py` and `hooks/require-plan.py` inside guard-secrets-read's
    # Bash payloads are text a CONSUMER's shell command carries, and those cases now
    # live in `tests/test_guard_secrets_read.py`. The claim is unchanged - an
    # unanchored plugin path inside the plugin's OWN Python is a fixture, not a
    # reference - so it is made where the fixture actually is. Both halves matter:
    # the test file must not start counting it, and the hook must carry no fixture
    # path of its own. The second half asks which FILE a hit resolves to rather
    # than whether the hook contributes any: the hook now names the lock script
    # for real, in the refusal it prints when a shell write meets a live lock, and
    # a check reading "this hook reaches scripts/ nowhere" would have to be
    # weakened to a lie to keep that.
    _fx_file = _FX_TESTS + "test_guard_secrets_read.py"
    check("a4 ...and guard-secrets-read.py's build.py fixture contributes none of them",
          [h for h in real if h[0] == _fx_file] == []
          and [h for h in hook_script_hits
               if h[0].endswith("guard-secrets-read.py")
               and h[3] != _FX_SCRIPTS + "governance/audit-lock.py"] == [],
          repr([h for h in real if h[0] == _fx_file]))
    # The tests/ branch, on the real tree rather than on a fixture: every hook is a
    # migrated hook now, and each one's docstring and `--selftest` pointer name where
    # its cases went. Those are references, they are anchored, and they are stat'd -
    # which is the whole reason the branch was added. Asserted as a MAP rather than as
    # a count: every hit must resolve either to `_harness.py` or to the test file
    # `_output._test_name_for()` derives from that hook's own name, so a docstring
    # pointing a reader at some OTHER hook's suite fails here rather than passing as
    # one more anchored path that happens to exist.
    hook_test_hits = [h for h in hook_hits if h[3].startswith(_FX_TESTS)]

    def _own_suite(hook_rel):
        base = os.path.basename(hook_rel)[:-3].replace("-", "_")
        return _FX_TESTS + "test_%s.py" % base

    # A hook's prose may name ANOTHER hook's suite when it is explaining what that
    # suite holds, and with the suites unprefixed that is now seen and stat'd like
    # any other - which is why it is declared here, by the pair, rather than the
    # claim being loosened to "any suite that exists".
    _cross_named = (("plugins/audit/hooks/_config.py",
                     _FX_TESTS + "test__usage_core.py"),)
    check("a5 a suite-named tests/ path in the plugin's own source is a reference, "
          "is resolved into tests/, and names that file's OWN suite (or the "
          "harness) - bar the declared cross-reference: %d hits over %d hooks"
          % (len(hook_test_hits),
             len(set(h[0] for h in hook_test_hits))),
          len(set(h[0] for h in hook_test_hits)) == 11
          and all(h[3] in (_FX_TESTS + "_harness.py", _own_suite(h[0]))
                  or (h[0], h[3]) in _cross_named
                  for h in hook_test_hits)
          and all(any(h[0] == hook and h[3] == _own_suite(hook)
                      for h in hook_test_hits)
                  for hook in set(h[0] for h in hook_test_hits)),
          repr(hook_test_hits))
    # The two consumer-repo glob fixtures moved WITH `_config.py`'s suite, from
    # `hooks/_config.py` into `tests/test__config.py` - which is the arrival this
    # surface was made ANCHORED for, and the reason the case now names the file they
    # live in rather than the file they came from.
    _consumer = (_FX_TESTS + "test_cart.py", _FX_TESTS + "cart_test.py")
    check("a6 ...and a consumer repo's file name is not - `tests/test__config.py` "
          "carries two as glob fixtures, and neither may be looked for in this "
          "plugin. Reads vacuous, and is the case that fails if the suite-name "
          "anchor is ever loosened to any `tests/` path: %r"
          % ([h for h in real if h[3] in _consumer],),
          not any(h[3] in _consumer for h in real))

    # --- the suite-name anchor, on a tree of its own -----------------------------------
    # The suites left the plugin, so a reference to one has no `plugins/audit/` prefix
    # to be anchored by and the SUITE'S NAME is the anchor: `_harness`, or `test_<module>`
    # for a module the tree keeps. Fixtures, because the real tree has no deleted suite
    # and no consumer-repo name in its documents to try the rule on.
    sa_root = tempfile.mkdtemp(prefix="refs-suite-anchor-")
    try:
        _write(sa_root, _FX_SCRIPTS + "widget.py", "# a module\n")
        _write(sa_root, _FX_TESTS + "test_present.py", "# a suite that is there\n")
        _write(sa_root, _FX_TESTS + "_harness.py", "# the harness\n")
        _write(sa_root, _FX_LINTS + "widget_lint.py", "# a lint module\n")
        _write(sa_root, "README.md",
               "own suite, present: " + _FX_TESTS + "test_present.py\n"
               "own module's suite, DELETED: " + _FX_TESTS + "test_widget.py\n"
               "a consumer repo's file: " + _FX_TESTS + "test_cart.py\n"
               "the harness: " + _FX_TESTS + "_harness.py\n"
               "a placeholder: " + _FX_TESTS + "<name>.py\n"
               "the old spelling: " + _FX_TESTS_OLD + "test_present.py\n"
               "inside a longer path: other/" + _FX_TESTS + "test_widget.py\n"
               "a lint module, present: " + _FX_LINTS + "widget_lint.py\n"
               "a lint module, GONE: " + _FX_LINTS + "gone_lint.py\n"
               "inside a longer path: other/" + _FX_LINTS + "widget_lint.py\n")
        sa = M.missing_references(sa_root, sa_root)
        sa_all = [h[3] for h in M.referenced_paths(sa_root)]
        sa_missing = sorted(h[3] for h in sa["missing"])
    finally:
        shutil.rmtree(sa_root, ignore_errors=True)
    check("sa1 a bare tests/ path counts as a reference exactly when it names a "
          "suite: one that is there, the harness, the DELETED suite of a module "
          "the tree keeps, a placeholder and the old plugin-prefixed spelling are "
          "all read, as are a lint module that is there and one that is gone "
          "(the lint modules' own root is an anchor), and a consumer repo's "
          "file name is not (it would be "
          "reported missing for a file this tree never had to carry): %r"
          % (sa_all,),
          sorted(sa_all) == sorted([_FX_TESTS + "test_present.py",
                                    _FX_TESTS + "test_widget.py",
                                    _FX_TESTS + "_harness.py",
                                    _FX_TESTS + "<name>.py",
                                    _FX_TESTS_OLD + "test_present.py",
                                    _FX_LINTS + "widget_lint.py",
                                    _FX_LINTS + "gone_lint.py"])
          and _FX_TESTS + "test_cart.py" not in sa_all)
    check("sa2 ...and of those, the deleted suite, the old spelling and the "
          "lint module that is gone are what is MISSING - a reference to a suite "
          "or lint module that is gone is still caught, "
          "which is what keeping a name-derived half in the anchor buys; the "
          "path that merely sits inside a longer one is not read at all: %r"
          % (sa_missing,),
          sa_missing == sorted([_FX_TESTS + "test_widget.py",
                                _FX_TESTS_OLD + "test_present.py",
                                _FX_LINTS + "gone_lint.py"])
          and sa["placeholders"] and len(sa["placeholders"]) == 1)

    # The surface that holds the lint modules is read ANCHORED and once: `tools` is a
    # bare surface and `tools/lints` is nested in it, so a parent's walk that did not
    # prune it would read the fixtures in `_deps` and `_refs` unanchored a second time.
    sa_tools = set(M._surface_files(M.REPO_ROOT, "tools", M.BARE))
    sa_lints = set(M._surface_files(M.REPO_ROOT, "tools/lints", M.ANCHORED))
    sa_counts = M.counts_by_surface(surface_root=M.REPO_ROOT)
    check("sa3 `tools/lints` is a surface of its own and the bare `tools` walk "
          "does not enter it: the two file sets do not overlap, the lint modules "
          "are in the nested one, and the nested surface's hits are counted "
          "against IT and not against its parent: %d / %d"
          % (len(sa_tools), len(sa_lints)),
          not (sa_tools & sa_lints) and "tools/lints/_refs.py" in sa_lints
          and "tools/lints/_deps.py" in sa_lints
          and not [p for p in sa_tools if p.startswith("tools/lints/")]
          and sa_counts["tools/lints"] > 0)

    # --- anti-vacuity ----------------------------------------------------------------
    tmp = tempfile.mkdtemp()
    try:
        res = M.missing_references(tmp, M.REPO_ROOT)
        # A declared fixture is the one concrete reference that is not called
        # missing when its file is absent, so it is counted beside the misses.
        _absent = len(res["missing"]) + len(res["fixtures"])
        check("v1 with the tree pointed at an EMPTY directory every concrete reference "
              "comes back missing or a declared fixture (%d of %d checked) - the "
              "existence test is a real stat, not something that short-circuits to fine"
              % (_absent, res["checked"]),
              res["checked"] >= 120 and _absent == res["checked"]
              and res["staleFixtures"] == [],
              repr((len(res["missing"]), len(res["fixtures"]), res["checked"])))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- the count floor -------------------------------------------------------------
    counts = M.counts_by_surface(real)
    check("c1 the real tree carries at least 120 references (%d) - a pattern that "
          "quietly stops matching must fail HERE, not report 0 missing" % len(real),
          len(real) >= 120, repr(len(real)))
    # `tools`, where the workflow was: every ci.yml job is one verify.sh call now, so
    # the script paths the workflow used to spell live in tools/verify.sh.
    _load_bearing = ("plugins/audit/commands", "tools",
                     "PLUGIN-BUILD-GUIDE.md", "plugins/audit/README.md")
    check("c2 each of the four surfaces that carry the bulk is non-zero: %r"
          % (dict((s, counts[s]) for s in _load_bearing),),
          all(counts[s] > 0 for s in _load_bearing))
    # SEEN AND ACCEPTED, not unnoticed: both are keys in the tally, so the day one of
    # them stops being scanned at all this reads KeyError rather than a comfortable 0.
    # The root README used to be a zero here too. It stopped being one when its
    # enforcement table began naming `scripts/governance/verify-invariants.py` — the
    # script that turns the table's own `post-hoc` rows into checked ones — and a
    # README that names a script path is exactly what this scanner is FOR, so the
    # recorded fact moved rather than the rule.
    # `agents/` was the second recorded zero, and it has moved for the same
    # reason: `audit-executor.md` now cites `hooks/require-plan.py` as the holder
    # of the one definition of a trivial edit, instead of restating a second
    # definition of its own that the gate then refused. A brief naming the thing
    # that enforces it is what this scanner is FOR, so the fact moved and the
    # rule did not - every path an agent brief names is stat'd like any other.
    check("c3 agents/ names a script path now, and that is recorded rather than "
          "passed over; the root README still names at least one, and both "
          "surfaces are stat'd like any other: %r"
          % (dict((s, counts[s]) for s in ("plugins/audit/agents", "README.md")),),
          counts["plugins/audit/agents"] > 0 and counts["README.md"] > 0)
    check("c4 counts_by_surface is seeded from SURFACES, so every surface appears "
          "including the empty ones",
          sorted(counts) == sorted(surfaces))
    _res = M.missing_references()
    check("c5 nothing in the real tree references a script that is not there: %r"
          % (_res["missing"],), _res["missing"] == [])
    # The moved-file fixtures of the two suites below name plugin paths that exist
    # only inside a scratch repo. They stay out of `missing` by carrying the declared
    # marker, which files them under `fixtures` - counted, so a marker lost from one
    # line reads here as a short count and not only as a red c5 with nothing to say
    # why. The count is DERIVED: the probe paths those two suites' own source spells,
    # so a probe path added there without its marker (or a marker added to nothing)
    # moves one side and not the other.
    _probe_suites = ("tests/test_audit_task.py", "tests/test_drive_phase.py")
    _probe_path = re.compile(r"plugins/audit/[\w/]+/(?:_mvd_probe|_rrp_\w+)\.py")

    def _probe_paths_in(text):
        return len(_probe_path.findall(text))

    _probe_sources = {}
    for _suite in _probe_suites:
        with open(os.path.join(M.REPO_ROOT, _suite.replace("/", os.sep)), "r",
                  encoding="utf-8") as _fh:
            _probe_sources[_suite] = _fh.read()
    _probe_spelled = sum(_probe_paths_in(t) for t in _probe_sources.values())
    _probe_fixtures = [h for h in _res["fixtures"]
                       if h[0] in _probe_suites
                       and ("_mvd_probe.py" in h[3] or "_rrp_" in h[3])]
    def _agrees(spelled, fixtures, stale, missing):
        """c5b's predicate: the spelled count and the declared fixtures are equal
        and non-zero, none stale and none missing. c5c calls this same function,
        so weakening the equality here moves both cases."""
        return bool(spelled > 0 and spelled == fixtures and stale == []
                    and not missing)

    _probe_missing = [h for h in _res["missing"] if "_mvd_probe" in h[3]
                      or "_rrp_" in h[3]]
    check("c5b the moved-file probe paths of test_audit_task.py and "
          "test_drive_phase.py are declared fixtures, none missing "
          "and none stale: %r (%d spelled in the two suites), stale %r"
          % ([h[:2] for h in _probe_fixtures], _probe_spelled,
             _res["staleFixtures"]),
          _agrees(_probe_spelled, len(_probe_fixtures), _res["staleFixtures"],
                  _probe_missing))
    # The mutation c5b is there for: one more probe path in a source suite, with
    # the fixture list untouched, makes the two sides disagree - which is the red.
    _a_probe_line = [ln for ln in _probe_sources[_probe_suites[0]].split("\n")
                     if _probe_paths_in(ln)][0]
    _probe_grown = _probe_spelled + _probe_paths_in(_a_probe_line)
    check("c5c adding a probe path to a source suite without a fixture for it turns "
          "c5b's predicate red: spelled %d -> %d against %d fixtures - the real "
          "counts answer True and the grown one False, through c5b's own function"
          % (_probe_spelled, _probe_grown, len(_probe_fixtures)),
          _probe_grown == _probe_spelled + 1
          and _agrees(_probe_spelled, len(_probe_fixtures), _res["staleFixtures"],
                      _probe_missing) is True
          and _agrees(_probe_grown, len(_probe_fixtures), _res["staleFixtures"],
                      _probe_missing) is False)
    # The two prose uses of `scripts/*.py` in the guide have to survive as CLASSIFIED
    # placeholders. Counted, not merely found: one of the two disappearing would leave
    # a `>= 1` assertion green.
    _guide_globs = [h for h in _res["placeholders"]
                    if h[0] == "PLUGIN-BUILD-GUIDE.md"]
    check("c6 the guide's two prose `scripts/*.py` mentions are counted as "
          "placeholders, not dropped and not reported as missing files",
          len(_guide_globs) == 2 and all(h[2] == "scripts/*.py" for h in _guide_globs),
          repr(_guide_globs))

    # --- the plan's own file lists ---------------------------------------------------
    plan = M.manifest_moved_files()
    check("q1 the dogfood plan records no moved file, over %d recorded .py paths - "
          "the count is what separates that from having examined nothing"
          % plan["checked"],
          plan["moved"] == [] and plan["checked"] >= 70,
          "a task with work left names a path that moved - repoint it with "
          "`/audit:task scope`: %r" % (plan["moved"],))
    check("q2 ...and nothing in it is unreadable", plan["unreadable"] == [],
          repr(plan["unreadable"]))

    tmp = tempfile.mkdtemp()
    try:
        _moved_from = _FX_SCRIPTS + "_areas.py"
        _moved_to = _FX_SCRIPTS + "areas/_areas.py"
        _deleted = _FX_SCRIPTS + "_deleted.py"
        _write(tmp, _moved_to, "# moved down one\n")
        _write(tmp, M._MANIFEST_REL, json.dumps(
            {"fileIndex": {_moved_from: ["P1.1"], _deleted: ["P1.2"],
                           "docs/index.html": ["P1.3"]}}))
        _write(tmp, M._PHASES_REL + "/P1.json", json.dumps(
            {"tasks": [{"id": "P1.1", "files": [_moved_from]}]}))
        res = M.manifest_moved_files(tmp)
        check("q3 a recorded path whose file MOVED is loud, and says where it went - "
              "reported once per place that records it, index and shard alike",
              len(res["moved"]) == 2
              and all(m[1] == _moved_from and m[2] == _moved_to
                      for m in res["moved"]), repr(res["moved"]))
        # The other direction, and the case a reviewer would cut: a done task that
        # deleted a file is correct history, so an unconditional version fails here.
        check("q4 a recorded path whose basename exists NOWHERE is a deletion, stays "
              "out of `moved`, and is still counted in `gone`",
              res["gone"] == [("%s fileIndex" % M._MANIFEST_REL, _deleted)],
              repr(res["gone"]))
        check("q5 a recorded path that is not this plugin's .py is not this lint's "
              "business: 3 recorded, 3 checked, docs/index.html untouched",
              res["checked"] == 3, repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- a file that moved OUT of the plugin: to tests/ or to tools/lints/ ----------
    check("q7 a suite that left the plugin for tests/ and a lint module that left "
          "scripts/ for tools/lints/ are MOVES with their new home named, on the real "
          "tree, not files whose basename is nowhere",
          M.moved_file_target(M.PLUGIN_REL + "/tests/test__refs.py", M.REPO_ROOT)
          == "tests/test__refs.py"
          and M.moved_file_target(_FX_SCRIPTS + "_deps.py", M.REPO_ROOT)
          == _LINTS_HOME + "_deps.py")

    tmp = tempfile.mkdtemp()
    try:
        _old_suite = M.PLUGIN_REL + "/tests/test__x.py"
        _old_lint = _FX_SCRIPTS + "_y.py"
        _old_done = _FX_SCRIPTS + "_z.py"
        _write(tmp, "tests/test__x.py", "# the suite, now at the top\n")
        _write(tmp, _LINTS_HOME + "_y.py", "# a lint\n")
        _write(tmp, _LINTS_HOME + "_z.py", "# another lint\n")
        _write(tmp, M._MANIFEST_REL, json.dumps(
            {"fileIndex": {_old_suite: ["P1.1", "P1.2"], _old_lint: ["P1.4"],
                           _old_done: ["P1.3"]}}))
        _write(tmp, M._PHASES_REL + "/P1.json", json.dumps({"tasks": [
            {"id": "P1.1", "status": "pending", "files": [_old_suite]},
            {"id": "P1.2", "status": "done", "files": [_old_suite]},
            {"id": "P1.3", "status": "done", "files": [_old_done]},
            {"id": "P1.4", "status": "in_progress", "files": [_old_lint]}]}))
        res = M.manifest_moved_files(tmp)
        _loud = sorted((m[0].split(" ", 1)[-1], m[1], m[2]) for m in res["moved"])
        check("q8 a PENDING or running task naming either old path is loud - moved, "
              "with the new home, and not gone: the task's shard entry and the index "
              "row that lists it live, by id",
              _loud == sorted([
                  ("fileIndex", _old_suite, "tests/test__x.py"),
                  ("task P1.1", _old_suite, "tests/test__x.py"),
                  ("fileIndex", _old_lint, _LINTS_HOME + "_y.py"),
                  ("task P1.4", _old_lint, _LINTS_HOME + "_y.py")])
              and res["gone"] == [], repr((res["moved"], res["gone"])))
        # The other direction, which looks vacuous and is the case that goes red if
        # every task naming a moved path is made loud: a DONE task is history.
        _hist = sorted((h[0].split(" ", 1)[-1], h[1]) for h in res.get("history", []))
        check("q9 a DONE task naming an old path stays history - listed apart, never "
              "moved and never gone - and an index row only done tasks list is history "
              "with it",
              _hist == sorted([("task P1.2", _old_suite), ("task P1.3", _old_done),
                               ("fileIndex", _old_done)])
              and all(m[1] != _old_done for m in res["moved"]),
              repr((res.get("history"), res["moved"])))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        _write(tmp, M._MANIFEST_REL, "{not json")
        res = M.manifest_moved_files(tmp)
        check("q6 an unreadable plan is named, not reported as a clean zero",
              res["checked"] == 0 and len(res["unreadable"]) == 1
              and "unreadable" in res["unreadable"][0][1], repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- the basenames tools/ names --------------------------------------------------
    tb = M.tool_basename_drift()
    # The detail prints only on FAILURE, which is the one moment an author needs it:
    # meeting this rule with a fixture used to end in a guess, and it was guessed
    # twice.
    check("tb1 no `.py` basename written anywhere in tools/ names a file that is gone: "
          "%r" % (tb["unknown"],), tb["unknown"] == [],
          "if a name above is a FIXTURE rather than a reference, it is spelled around "
          "rather than exempted - `tool_basename_drift()`'s docstring lists the "
          "spellings; TOOL_FIXTURE_BASENAMES is only for a name that must be on disk")
    check("tb1b ...and no declared tool fixture has outlived what writes it: %r"
          % (tb["staleFixtures"],), tb["staleFixtures"] == [])
    _tb_size = _tools_tree_size(M.REPO_ROOT)
    _tb_cfloor, _tb_ffloor = _tb2_floors(_tb_size)
    check("tb2 ...and the run says how much it looked at - %d basename literals across "
          "%d files, against floors of %d and %d derived from the %d files tools/ holds. "
          "`unknown == []` means one thing at the counts printed here and something "
          "else entirely at 0, and a walk that lost most of the tree, or a regex that "
          "quietly stopped matching, would report the calm version of both"
          % (tb["checked"], tb["files"], _tb_cfloor, _tb_ffloor, _tb_size),
          tb["checked"] >= _tb_cfloor and tb["files"] >= _tb_ffloor,
          repr((tb["checked"], _tb_cfloor, tb["files"], _tb_ffloor, _tb_size)))

    # THE FIXTURE SIZE IS THE OLD FLOOR'S BLIND SPOT, which is the only reason
    # this case is worth anything: a walk down to a handful of files CLEARS two
    # absolute terms of this size, and both versions of the floor score this fixture
    # while disagreeing about it.
    check("tb2a a tree this size lifts both floors above their absolute terms, which "
          "is what makes a walk that dropped to a handful of files red rather than "
          "green: %r" % (_tb2_floors(40),),
          _tb2_floors(40) == (40, 20))
    check("tb2b ...and a tools/ that holds NOTHING falls back to the absolute terms. "
          "This is the direction the derived ones cannot cover on their own - a "
          "fraction of nothing is nothing, and a floor of 0 would accept the emptiest "
          "walk there is: %r" % (_tb2_floors(0),),
          _tb2_floors(0) == (TB2_CHECKED_MINIMUM, TB2_FILES_MINIMUM))

    tmp = tempfile.mkdtemp()
    try:
        _write(tmp, M.TOOLS_REL + "/probe.mjs", "// a tool\n")
        _write(tmp, M.TOOLS_REL + "/shot.png", "not really a picture\n")
        check("tb2c the size the floor is derived from is a SECOND walk, not the one "
              "it judges - it counts a file the lint's own walk filters out by "
              "extension, so a walk that lost the tree cannot shrink the floor with "
              "it: %r vs %r"
              % (_tools_tree_size(tmp), M._surface_files(tmp, M.TOOLS_REL, M.BARE)),
              _tools_tree_size(tmp) == 2
              and M._surface_files(tmp, M.TOOLS_REL, M.BARE)
              == [M.TOOLS_REL + "/probe.mjs"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        _write(tmp, _FX_SCRIPTS + "real.py", "# a real file\n")
        _write(tmp, "tools/t.mjs", "spawn(PY, [join(S, 'no-such-name.py')]);\n")
        res = M.tool_basename_drift(tmp)
        check("tb3 a tools/ file naming a `.py` that exists nowhere is reported, with "
              "the file, the line and the name - this is the RENAME and the DELETION "
              "the path-matching lint above cannot see, because the line carries a "
              "basename and no directory in front of it",
              res["unknown"] == [("tools/t.mjs", 1, "no-such-name.py")],
              repr(res["unknown"]))
        # MUTATION, THE OTHER DIRECTION. One character apart from tb3 and nothing else
        # differs, so a version that merely matched the regex scores both the same.
        _write(tmp, "tools/t.mjs", "spawn(PY, [join(S, 'real.py')]);\n")
        res = M.tool_basename_drift(tmp)
        check("tb4 ...and the same shape naming a script that IS there is not reported, "
              "while the run still says it examined one - the check is the lookup, not "
              "the regex", res["unknown"] == [] and res["checked"] == 1, repr(res))
        # The tool trees, each proven by a name only that tree can supply.
        _write(tmp, _FX_HOOKS + "h.py", "# a hook\n")
        _write(tmp, _FX_TESTS + "test_h.py", "# a suite\n")
        _write(tmp, "tools/self.py", "usage: self.py --check; drives h.py, test_h.py\n")
        res = M.tool_basename_drift(tmp)
        check("tb5 a tool naming ITSELF, a hook, and a test file is green on all three "
              "- the four trees in TOOL_NAME_TREES are the ones a tool may legitimately "
              "name, and a rule that flagged a usage line would be switched off",
              res["unknown"] == [] and res["checked"] == 4, repr(res))
        # ---- the declared fixture table, both directions -------------------------
        # It exists because a tool's own cases WRITE `.py` files into a temp dir, and
        # those names are not references. The danger of any such table is that it
        # quietly becomes a blanket, so both halves are asserted here.
        first_fixture = M.TOOL_FIXTURE_BASENAMES[0][0]
        _write(tmp, "tools/fx.py",
               "open(join(tmp, '%s'), 'w').write(src)\n" % (first_fixture,))
        res = M.tool_basename_drift(tmp)
        check("tb5b a DECLARED fixture basename is not reported, even though no such "
              "file exists - that is the whole point of the table: %r"
              % (res["unknown"],),
              not any(n == first_fixture for _f, _l, n in res["unknown"]))
        _write(tmp, "tools/fx.py",
               "open(join(tmp, 'undeclared-fixture-name.py'), 'w').write(src)\n")
        res = M.tool_basename_drift(tmp)
        check("tb5c ...while an UNDECLARED name in the very same position IS reported. "
              "One entry apart from tb5b and nothing else differs, so a version that "
              "exempted every fixture-looking name scores both the same: %r"
              % (res["unknown"],),
              any(n == "undeclared-fixture-name.py" for _f, _l, n in res["unknown"]))
        check("tb5d ...and in a tree where NO fixture name is written, every declared "
              "entry is reported as STALE - a table of exemptions that cannot go out "
              "of date is a table that stops describing the system: %d of %d"
              % (len(res["staleFixtures"]), len(M.TOOL_FIXTURE_BASENAMES)),
              len(res["staleFixtures"]) == len(M.TOOL_FIXTURE_BASENAMES),
              repr(res["staleFixtures"][:2]))
        # PUT THE FIXTURE TREE BACK. tb6 below reads the same tmp root, and leaving
        # `tools/fx.py` behind made its `unknown == []` fail on a name this block
        # invented - a fixture leaking one case forward, which is the shape that
        # makes a suite order-dependent.
        _write(tmp, "tools/fx.py", "# nothing named here\n")
        # THE LIMIT, AS A CASE RATHER THAN AS A SENTENCE IN A DOCSTRING.
        _write(tmp, _FX_SCRIPTS + "domain/moved.py", "# filed under a label\n")
        _write(tmp, "tools/t.mjs", "spawn(PY, [join(S, 'domain', 'moved.py')]);\n")
        res = M.tool_basename_drift(tmp)
        check("tb6 a file that MOVED into a subdirectory is NOT reported - the basename "
              "still exists, so this lint is blind to it by construction. That is the "
              "whole reason the joins became resolvers: this covers a name that ceased "
              "to exist, and only a resolver covers a name that moved",
              res["unknown"] == [], repr(res["unknown"]))
        # --- a fourth, repository-level tree: `.claude/hooks` -----------------------
        # `tools/release.py` loads this repository's own release-guard hook by path
        # and names its basename in prose; that tree is outside the plugin, so it has
        # to be named in TOOL_NAME_TREES in its own right, not folded into the three
        # plugin trees above.
        _write(tmp, ".claude/hooks/guard-release.py", "# a repo-level hook\n")
        _write(tmp, "tools/release.py",
               "usage: release.py --push; loads guard-release.py by path\n")
        res = M.tool_basename_drift(tmp)
        check("tb9 a tools/ file naming `.claude/hooks/guard-release.py`'s "
              "basename is recognised - that tree is outside the plugin and "
              "outside tools/ itself, so a reader cannot tell the two trees "
              "apart from the lint's behaviour unless both are checked: %r"
              % (res["unknown"],),
              not any(n == "guard-release.py" for _f, _l, n in res["unknown"]))
        _write(tmp, "tools/release.py",
               "usage: release.py --push; loads no-such-hook-anywhere.py by path\n")
        res = M.tool_basename_drift(tmp)
        check("tb9b ...while a basename naming NO hook anywhere is still "
              "reported - the widened tree recognises a real name, it does "
              "not stop checking: %r" % (res["unknown"],),
              any(n == "no-such-hook-anywhere.py" for _f, _l, n in res["unknown"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        _write(tmp, "tools/t.mjs", "docs say <name>.py and *.py and cached.pyc\n")
        res = M.tool_basename_drift(tmp)
        check("tb7 the placeholder shapes and a `.pyc` are not tokens at all - excluded "
              "at the regex, which is why nothing filters them afterwards. Its own tmp "
              "root, because `checked` is a whole-tree count and a fixture carried over "
              "from tb5 would have made this read 3",
              res["unknown"] == [] and res["files"] == 1 and res["checked"] == 0,
              repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        # THE DOCUMENTED CONVENTION, AS A CASE. The docstring tells an author
        # holding a fixture nothing creates to spell it around instead of adding a
        # table row, and names the shapes: no extension, the JavaScript module
        # extension, or a literal assembled from pieces. That is advice about THIS
        # REGEX, so it stops being true the moment the regex widens - and without
        # this case it would stop being true silently, in some later author's
        # unrelated edit. Every name below is invented, so any of the shapes
        # becoming a token raises `checked` AND puts a name that exists nowhere
        # into `unknown`.
        _write(tmp, "tools/t.mjs",
               "child = join(work, 'fixture_child')\n"
               "gates = ['tools/ghost.mjs', 'tools/alpha.mjs']\n"
               "probe = 'probe-' + 'no-such-tool' + '.py'\n")
        res = M.tool_basename_drift(tmp)
        check("tb7b the spellings the docstring offers for a fixture nothing creates "
              "are not tokens at all - an extensionless name, the JavaScript module "
              "extension, and an assembled literal - over a file that WAS read, "
              "which is what tells a convention that holds from a walk that found "
              "nothing",
              res["unknown"] == [] and res["files"] == 1 and res["checked"] == 0,
              repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        res = M.tool_basename_drift(tmp)
        check("tb8 a root with no tools/ at all reads as 0 files and 0 literals, never "
              "as a clean tree - `unknown == []` is the same empty list either way and "
              "the counts are the only thing that tells them apart",
              res["unknown"] == [] and (res["files"], res["checked"]) == (0, 0),
              repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # --- the JS resolver, held equal to `_loader`'s by READING both -------------------
    # `.mjs` cannot import Python, so `capture-screenshots.mjs` states the basename
    # resolution rule a fourth time (`_loader.py`, `_config.py`'s find_script and
    # `_output.py`'s script_files are the other three). It cannot be merged, so it is
    # pinned the way the pricing table is pinned between `_config.py` and
    # `_usage_core.py`: by a case that obtains both answers and compares them. The WHOLE
    # index, not one lookup - a probe asking about a single name would agree on that name
    # and know nothing about the other thirty-seven.
    _node = shutil.which("node")
    if _node is None:
        print("SKIP js1-js9 (node is not on PATH; the cross-language pin needs it)")
    else:
        tmp = tempfile.mkdtemp()
        try:
            _write(tmp, "fixture/one.py", "# the only claimant\n")
            _write(tmp, "fixture/a/dup.py", "# claimant one\n")
            _write(tmp, "fixture/b/dup.py", "# claimant two\n")
            os.makedirs(os.path.join(tmp, "empty"))
            _probe = _JS_PROBE % {
                "url": json.dumps(Path(os.path.join(M.REPO_ROOT, "tools",
                                                    _MJS_TOOL)).as_uri()),
                "depth": json.dumps("render-report.py"),
                "nosuch": json.dumps("no-such-script.py"),
                "dup": json.dumps("dup.py"),
                "one": json.dumps("one.py"),
                "sep": json.dumps("domain/render-report.py"),
                "empty": json.dumps(os.path.join(tmp, "empty")),
                "fixture": json.dumps(os.path.join(tmp, "fixture")),
            }
            _proc = subprocess.run([_node, "--input-type=module", "-e", _probe],
                                   cwd=M.REPO_ROOT, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
            check("js1 the probe ran - every case below is about its output, so a node "
                  "that refused to import the tool must fail HERE rather than leave "
                  "eight cases quietly asking about an empty dict",
                  _proc.returncode == 0 and _proc.stdout.strip(),
                  _proc.stderr.decode("utf-8", "replace")[-600:])
            js = json.loads(_proc.stdout.decode("utf-8")) if _proc.returncode == 0 \
                else {"index": {}}
            py_index = _loader.script_index()
            _only_py = sorted(set(py_index) - set(js["index"]))
            _only_js = sorted(set(js["index"]) - set(py_index))
            check("js2 the JavaScript index covers exactly the basenames "
                  "`_loader.script_index()` does - %d names, and the two difference "
                  "lists are the check: a walk that narrowed to nothing would disagree "
                  "about everything and a walk that widened would disagree about the "
                  "extras" % (len(py_index),),
                  py_index and not _only_py and not _only_js,
                  repr((_only_py, _only_js)))
            def _real(p):
                """Both sides build absolute paths their own way - one through
                `os.path.abspath`, one through node's path.join - and on macOS the
                temp root is a symlink, so the comparison has to be by realpath or it
                compares two spellings rather than two files."""
                return os.path.realpath(p or "")

            _differ = sorted(
                name for name in py_index
                if name in js["index"]
                and sorted(_real(p) for p in py_index[name])
                != sorted(_real(p) for p in js["index"][name]))
            check("js3 ...and every one of them resolves to the SAME FILE on both "
                  "sides, compared by realpath: %r" % (_differ,), not _differ)
            _depth = js.get("depth") or {}
            _py_depth = _loader.script_path("render-report.py")
            check("js4 the depth proof, and the one the migration turns on: the script "
                  "that has already moved resolves out of a SUBDIRECTORY of scripts/, "
                  "the same file `_loader` finds, and the tool never spelled the folder "
                  "- %r" % (_depth.get("value"),),
                  _depth.get("ok")
                  and _real(_depth.get("value") or "") == _real(_py_depth)
                  and os.path.dirname(_real(_py_depth))
                  != _real(_harness.SCRIPTS_DIR), repr(_depth))
            _miss = js.get("missing") or {}
            check("js5 refusal one: nothing with that name names the basename AND how "
                  "many files were searched, and the count here is non-zero",
                  not _miss.get("ok")
                  and "no-such-script.py" in (_miss.get("message") or "")
                  and ("among the %d " % sum(len(v) for v in py_index.values())
                       in (_miss.get("message") or "")), repr(_miss))
            _empty = js.get("emptyTree") or {}
            check("js6 ...and the SAME call over an empty tree says 0, which is what "
                  "keeps a typo distinguishable from a tree that was never walked. "
                  "Reads redundant beside js5 and is the only case that fails if the "
                  "count becomes a constant",
                  not _empty.get("ok")
                  and "among the 0 " in (_empty.get("message") or ""), repr(_empty))
            _dup = js.get("duplicate") or {}
            _single = js.get("single") or {}
            check("js7 refusal two: two files claiming one basename is refused naming "
                  "BOTH paths - picking either would run the wrong script under the "
                  "right name, which is the only failure this shape can produce in "
                  "silence",
                  not _dup.get("ok")
                  and os.path.join("a", "dup.py") in (_dup.get("message") or "")
                  and os.path.join("b", "dup.py") in (_dup.get("message") or ""),
                  repr(_dup))
            check("js8 ...and the very same fixture resolves the name only ONE file "
                  "claims, so js7 fails for the duplication and not because the test "
                  "seam was broken",
                  _single.get("ok")
                  and _real(_single.get("value") or "")
                  == _real(os.path.join(tmp, "fixture", "one.py")), repr(_single))
            _sep = js.get("separator") or {}
            check("js9 refusal three: a value carrying a directory separator is refused "
                  "naming the value, rather than being reduced to its basename - "
                  "dropping the directory a caller spelled is how a caller comes to "
                  "believe the directory mattered",
                  not _sep.get("ok")
                  and "domain/render-report.py" in (_sep.get("message") or ""),
                  repr(_sep))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # --- the domain name is gone from the tools --------------------------------------
    _mjs = _tool_src(_MJS_TOOL)
    _joins = re.findall(r"path\.join\(SCRIPTS,[^)]*\)", _mjs)
    check("d1 NO join of the SCRIPTS constant is left in the capture tool - every "
          "script site goes through the resolver (d2 counts them), and the one exempt "
          "site (a read of "
          "ui/panel.js, argued safe because a UI asset cannot be relabelled) died "
          "when panel.js was cut into parts and the path stopped existing. It asks "
          "Python for the ASSEMBLED page now. This is the case that goes red when a "
          "join creeps back: %r" % (_joins,),
          not _joins)
    check("d2 ...and TEN resolver calls are really there, resolving by BASENAME "
          "with no folder argument. Reads vacuous beside d1 and is the half that fails "
          "if the call sites were deleted rather than converted - the ninth arrived "
          "when the polled-state guard stopped reading ui/panel.js by path and started "
          "asking _panel_ui.py for the assembled page, three more when the "
          "report leg grew a PINNED fixture of its own (two set-priority.py writes and "
          "the render that reads them), and the newest when the run started asking "
          "_surface_digest.py for the digest of each surface's page - and three left "
          "when the demo generators moved out of the plugin to `tools/demo/`, which "
          "`resolveScript` (an index of the plugin's scripts) cannot find, so those "
          "sites call `demoScript`. The number is "
          "exact on purpose - a floor would go on passing while a site was deleted, "
          "which is the only thing this case is for (got %d)"
          % (_mjs.count("resolveScript('"),),
          _mjs.count("resolveScript('") == 10
          and not re.search(r"resolveScript\('[^']*[/\\]", _mjs))
    _gif = _tool_src(_GIF_TOOL)
    check("d3 the Python tool carries no join of the SCRIPTS constant at all - it can "
          "import the resolver that already owns the answer, so it does, and there is "
          "no fifth copy of the rule",
          "os.path.join(SCRIPTS" not in _gif and 'resolve_script("' in _gif)
    check("d4 ...while its HOOKS join is untouched, because hooks/ is not being "
          "reorganised - flat by design, reached by a launcher that knows only the "
          "directory. The scope of the change is a claim, so it is asserted",
          "os.path.join(HOOKS" in _gif)
    _gif_mod = _loader.load(os.path.join(M.REPO_ROOT, "tools", _GIF_TOOL))
    check("d5 and the Python tool's resolver IS `_loader`'s, not a lookalike: it "
          "returns the identical path for the script it drives, at depth or not",
          _gif_mod.resolve_script("audit-status.py")
          == _loader.script_path("audit-status.py")
          and _gif_mod.resolve_script("render-report.py")
          == _loader.script_path("render-report.py"))

    # --- the sweep -------------------------------------------------------------------
    drift = M.sweep_glob_drift()
    check("s1 every document that shows the selftest sweep runs the RUNNER, and "
          "neither hand-written loop survives in a runnable region: %r" % (drift,),
          drift == [])

    tmp = tempfile.mkdtemp()
    # One document per format, named rather than indexed, because the three cases that
    # matter now are each about a DIFFERENT runnable region and `SWEEP_DOCS[0]` says
    # nothing about which.
    #
    # THE WORKFLOW LEFT THE LIST when every CI job became one verify.sh call, so no
    # real sweep document is YAML any more - and the YAML region is still a rule
    # `_runnable_text` carries for the day one is. These cases add a workflow fixture
    # to the list for their own run alone, and put the real list back after.
    _real_sweep_docs = M.SWEEP_DOCS
    _yml = ".github/workflows/ci.yml"
    M.SWEEP_DOCS = _real_sweep_docs + (_yml,)
    _md = [r for r in M.SWEEP_DOCS if r.endswith(".md")][0]
    _jsn = [r for r in M.SWEEP_DOCS if r.endswith(".json")][0]
    try:
        for rel in M.SWEEP_DOCS:
            _write(tmp, rel, _sweep_doc(rel, M.SWEEP_RUNNER))
        check("s2 ...and that fixture is green, so the cases below fail for the reason "
              "they name and not because the fixture was broken",
              M.sweep_glob_drift(tmp) == [], repr(M.sweep_glob_drift(tmp)))
        _write(tmp, _yml, _sweep_doc(_yml, M.SWEEP_FLAT))
        _d = M.sweep_glob_drift(tmp)
        check("s3 a document that has drifted back to the flat glob is reported twice "
              "over - it lost the runner AND regained a retired shape",
              len([x for x in _d if x[0] == _yml]) == 2
              and any("flat sweep" in x[1] for x in _d)
              and any("sweep runner" in x[1] for x in _d), repr(_d))
        _write(tmp, _yml, _sweep_doc(_yml, "make test"))
        _d = M.sweep_glob_drift(tmp)
        check("s4 a document that simply stops carrying the sweep is reported once, "
              "and the two failures stay distinguishable",
              [x for x in _d if x[0] == _yml]
              == [(_yml, "does not carry the sweep runner %r" % M.SWEEP_RUNNER)],
              repr(_d))
        # Scoped to the executable shape AND to the executable REGION. A version aimed
        # at the substring `scripts/*.py` would fail the first half of this fixture, and
        # would fail the real guide - which is what c6's placeholders show it
        # legitimately writes twice. A version aimed at the whole FILE would fail the
        # second half exactly this way: a document warning against the
        # retired sweep, reported as carrying it.
        _write(tmp, _yml, _sweep_doc(
            _yml, M.SWEEP_RUNNER,
            "The map is the import graph of `scripts/*.py`. "
            "Never write `%s ...` - the glob is flat." % M.SWEEP_FLAT))
        check("s5 prose beside a correct sweep is NOT flagged, and that now covers the "
              "retired sweep QUOTED IN A WARNING AGAINST IT: the rule is the runnable "
              "region, not the substring and not the file",
              M.sweep_glob_drift(tmp) == [], repr(M.sweep_glob_drift(tmp)))
        os.remove(os.path.join(tmp, _yml.replace("/", os.sep)))
        _d = M.sweep_glob_drift(tmp)
        check("s6 a sweep document that has gone missing is unreadable, never absent",
              len(_d) == 1 and _d[0][0] == _yml
              and "unreadable" in _d[0][1], repr(_d))

        # ---- the quiet direction: prose that makes the check PASS ----------------
        _write(tmp, _yml, _sweep_doc(_yml, M.SWEEP_RUNNER))
        # The flat listing is BUILT, never spelled: this file is one of the ANCHORED
        # surfaces `_refs` scans, and an anchor written in front of a glob here would
        # be a real reference the placeholder counts have to account for. Same rule as
        # every other fixture path in this suite.
        _write(tmp, _md, _sweep_doc(
            _md, "for f in $(ls %s/scripts/*.py); do python3 \"$f\"; done"
                 % M.PLUGIN_REL,
            "The sweep is `%s`, never a hand-written loop." % M.SWEEP_RUNNER))
        _d = M.sweep_glob_drift(tmp)
        check("s8 a document whose PROSE quotes the recursive sweep while the block a "
              "reader would run is a flat listing does NOT satisfy the rule - the "
              "direction that hurts is the mention that makes a check pass, and the "
              "whole-file substring could not tell the two apart",
              [x for x in _d if x[0] == _md]
              == [(_md, "does not carry the sweep runner %r" % M.SWEEP_RUNNER)],
              repr(_d))

        # ---- mutation proof: the whole-file scan this replaced misses s8 ----------
        def _whole_file_sweep_drift(root):
            out = []
            for rel in M.SWEEP_DOCS:
                with open(os.path.join(root, rel.replace("/", os.sep)),
                          "r", encoding="utf-8") as fh:
                    text = fh.read()
                if M.SWEEP_RUNNER not in text:
                    out.append((rel, "does not carry the sweep runner %r"
                                % M.SWEEP_RUNNER))
                if M.SWEEP_FLAT in text:
                    out.append((rel, "still carries the flat sweep %r" % M.SWEEP_FLAT))
            return out

        check("s9 mutation proof: the whole-file form this replaced reads that same "
              "fixture as clean, because the prose mention satisfied it - red proves "
              "s8 tests the region and not the wording",
              [x for x in _whole_file_sweep_drift(tmp) if x[0] == _md] == [],
              repr(_whole_file_sweep_drift(tmp)))
        check("s10 mutation proof: the real, region-scoped sweep_glob_drift() still "
              "catches it - nothing was left mutated behind",
              any(x[0] == _md for x in M.sweep_glob_drift(tmp)))

        # ---- the OTHER retired shape, which is the half this rule just grew -----
        _write(tmp, _yml, _sweep_doc(_yml, M.SWEEP_FIND))
        _d = [x for x in M.sweep_glob_drift(tmp) if x[0] == _yml]
        check("s13 the hand-written recursive loop is RETIRED TOO, and reported for "
              "both halves: it is not the runner, and it is a shape a document may "
              "no longer tell anyone to run. It was the REQUIRED form until the "
              "runner existed, so without this case half the rule could be deleted "
              "with everything above still green: %r" % (_d,),
              len(_d) == 2
              and any("does not carry the sweep runner" in x[1] for x in _d)
              and any("hand-written sweep" in x[1] for x in _d))
        check("s14 ...and the two retired shapes are reported under DIFFERENT words, "
              "so a reader is told which loop they wrote rather than that something "
              "is wrong",
              M.RETIRED_SWEEPS[0][1] != M.RETIRED_SWEEPS[1][1]
              and len(M.RETIRED_SWEEPS) == 2)

        # ---- a region that cannot be read is loud, never a fallback --------------
        _write(tmp, _md, _sweep_doc(_md, M.SWEEP_RUNNER))
        _write(tmp, _jsn, "{ this is not json at all\n%s\n" % M.SWEEP_RUNNER)
        _d = M.sweep_glob_drift(tmp)
        check("s11 a manifest that will not parse is reported as unreadable commands, "
              "not read as text - a fallback to the whole file would let the very "
              "string it is looking for pass from a broken document",
              [x for x in _d if x[0] == _jsn]
              == [(_jsn, "will not parse as JSON; its commands cannot be read")],
              repr(_d))
        check("s12 ...and a format with no runnable-region rule is a violation too, "
              "for the same reason: %r"
              % (M._runnable_text("NOTES.rst", M.SWEEP_RUNNER),),
              M._runnable_text("NOTES.rst", M.SWEEP_RUNNER)[0] is None
              and "no runnable-region rule"
              in M._runnable_text("NOTES.rst", M.SWEEP_RUNNER)[1])
    finally:
        M.SWEEP_DOCS = _real_sweep_docs
        shutil.rmtree(tmp, ignore_errors=True)

    # And on the real guide, which is where the prose actually lives.
    with open(os.path.join(M.REPO_ROOT, "PLUGIN-BUILD-GUIDE.md"),
              "r", encoding="utf-8") as fh:
        _guide = fh.read()
    check("s7 the real guide writes `scripts/*.py` as prose twice and carries the "
          "recursive sweep, and is green on both counts",
          _guide.count("scripts/*.py") == 2 and M.SWEEP_RUNNER in _guide
          and M.SWEEP_FLAT not in _guide, repr(_guide.count("scripts/*.py")))

    # --- published fetch instructions -----------------------------------------
    _pins = M.raw_url_pin_drift()
    # The line the gate runner records as a follower this step owes.
    for _owed in M.pin_followers(_pins):
        print(_ev.follower_line(_owed["path"], _owed["recipe"], _owed["owner"]))
    check("p1 the tree publishes no runnable fetch from a moving ref, and no stale "
          "pin in the plugin README", _pins == [], repr(_pins))
    _pin_rows = [("plugins/audit/README.md", 9, "pinned to v1 but plugin.json says v2"),
                 ("plugins/audit/README.md", 12, "fetches from the moving ref 'main'"),
                 (".gitignore", 0, "unreadable")]
    check("p1a a stale pin owes its document once, by hand (no recipe), and an "
          "unreadable file owes nothing: %r" % (M.pin_followers(_pin_rows),),
          M.pin_followers(_pin_rows) == [
              {"path": "plugins/audit/README.md", "recipe": None,
               "owner": "_refs.raw_url_pin_drift"}]
          and M.pin_followers([]) == [])
    with open(os.path.join(M.REPO_ROOT, "plugins", "audit", ".claude-plugin",
                           "plugin.json"), "r", encoding="utf-8") as fh:
        _pv = json.load(fh)["version"]
    check("p2 the version the currency rule compares against is READ from plugin.json, "
          "never defaulted - a guessed version would fail every pin for the wrong "
          "reason", M.plugin_version() is not None and M.plugin_version() == _pv,
          repr(M.plugin_version()))

    tmp = tempfile.mkdtemp()
    try:
        for rel in ("plugins/audit/README.md", "docs/examples/azure-pipelines.yml",
                    "plugins/audit/.claude-plugin/plugin.json",
                    "docs/audit/audit-plan.json"):
            dst = os.path.join(tmp, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy(os.path.join(M.REPO_ROOT, rel.replace("/", os.sep)), dst)
        _rp = os.path.join(tmp, "plugins", "audit", "README.md")
        with open(_rp, "r", encoding="utf-8") as fh:
            _orig = fh.read()
        # READ the shipped version, never spell it. Both mutations below used to
        # name v0.39.0 and 0.40.0 as literals, so cutting 0.40.0 made p4's
        # replace() a no-op and p6's "bump" a no-op -- two cases that go GREEN by
        # measuring nothing, at the exact moment a release needs them.
        _pjr = os.path.join(tmp, "plugins", "audit", ".claude-plugin", "plugin.json")
        with open(_pjr, "r", encoding="utf-8") as fh:
            _cur = json.load(fh)["version"]
        # The candidate set is derived from `.gitignore`, so a fixture without one
        # exercises the loud path instead of the rule - p8 and p9 filter by path and
        # went green over that finding, which is exactly the shape they exist to catch.
        _write(tmp, ".gitignore", "# fixture\n")

        check("p3 ...and that fixture is green, so the cases below fail for the "
              "reason they name", M.raw_url_pin_drift(tmp) == [],
              repr(M.raw_url_pin_drift(tmp)))

        with open(_rp, "w", encoding="utf-8") as fh:
            fh.write(_orig.replace("/v%s/" % _cur, "/main/"))
        _d = M.raw_url_pin_drift(tmp)
        check("p4 a README reverted to the moving ref reports EVERY runnable fetch, "
              "not just the first", len(_d) == 3
              and all("moving ref" in r[2] for r in _d), repr(_d))
        check("p5 ...and names the line, because a file with three fetches needs the "
              "one that is wrong", all(isinstance(r[1], int) and r[1] > 0 for r in _d),
              repr(_d))
        with open(_rp, "w", encoding="utf-8") as fh:
            fh.write(_orig)

        # The release moment: plugin.json moves first, and the README must follow.
        _pj = os.path.join(tmp, "plugins", "audit", ".claude-plugin", "plugin.json")
        with open(_pj, "r", encoding="utf-8") as fh:
            _data = json.load(fh)
        _next = "99.0.0"
        _data["version"] = _next
        with open(_pj, "w", encoding="utf-8") as fh:
            json.dump(_data, fh, indent=2)
        _d = M.raw_url_pin_drift(tmp)
        check("p6 bumping plugin.json without the README turns the pin red - the rule "
              "fires at the moment it is needed", len(_d) == 3
              and all("plugin.json says %s" % _next in r[2] for r in _d), repr(_d))
        check("p7 ...and the report names both versions, since 'stale' without the "
              "pair is not actionable",
              all("v%s" % _cur in r[2] and _next in r[2] for r in _d), repr(_d))
        _data["version"] = _cur
        with open(_pj, "w", encoding="utf-8") as fh:
            json.dump(_data, fh, indent=2)

        # Two things that must STAY green. Without these the rule would "work" by
        # flagging everything, which is the failure mode a pin-checker falls into.
        check("p8 a deliberate historical pin outside the README is legal: "
              "azure-pipelines.yml names v0.5.0 on purpose and is not reported",
              [r for r in M.raw_url_pin_drift(tmp) if "azure" in r[0]] == [],
              repr(M.raw_url_pin_drift(tmp)))
        with open(os.path.join(tmp, "docs", "audit", "audit-plan.json"),
                  "r", encoding="utf-8") as fh:
            _mf = fh.read()
        check("p9 a `$schema` identity URL on `main` is NOT a fetch instruction - "
              "pinning an $id per release would break $ref resolution, so the rule "
              "must never reach it",
              "raw.githubusercontent.com" in _mf and "/main/" in _mf
              and [r for r in M.raw_url_pin_drift(tmp)
                   if r[0].endswith(".json")] == [], repr(_mf[:80]))

    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The boundary that makes the whole rule usable: PROSE IS NOT AN INSTRUCTION.
    # CHANGELOG.md quotes the dead `main` URL as history and must keep doing so. The
    # fence scope is what allows that - there is no CHANGELOG exemption, and this case
    # is what proves one would be dead code rather than a safety net.
    with open(os.path.join(M.REPO_ROOT, "CHANGELOG.md"), "r", encoding="utf-8") as fh:
        _ch = fh.read()
    check("p10 the CHANGELOG really does quote a `main` raw URL, so this case is not "
          "vacuous", len(re.findall(M._RAW_RE, _ch)) >= 1,
          repr(len(re.findall(M._RAW_RE, _ch))))
    check("p11 ...and it is reported by nothing, because it sits in prose rather than "
          "in a runnable fence - the scope, not an exemption, is what spares it",
          M._executable_raw_refs(_ch) == []
          and [r for r in M.raw_url_pin_drift() if r[0] == "CHANGELOG.md"] == [],
          repr(M._executable_raw_refs(_ch)))
    check("p12 a fenced URL in the SAME text is caught, which is what tells p11 apart "
          "from a scanner that simply never looks at this file",
          M._executable_raw_refs(
              "```bash\ncurl https://raw.githubusercontent.com/o/r/main/x\n```") != [],
          "the fence scope must be able to fire here")


    # --- the candidate set this rule walks ------------------------------------
    # It pruned four directory names by hand, and a hand list is the thing that rots:
    # it reached whatever the browser tool had last left in the tree - so the set moved
    # with what had recently run on the machine rather than with the commit - and it
    # pruned `.claude/` wholesale, which held the tracked skills out of a rule that is
    # exactly about a document publishing a fetch. Both wrong at once, in one list.
    # Read off the rule's OWN accessor, not off `_iter_docs` with the arguments the
    # rule is believed to pass: the second form passed with the hand list restored,
    # because it was testing the helper rather than what the rule hands it.
    _pats, _ = M._ignored_dirs(M.REPO_ROOT)
    _fdocs, _pat_problem = M._fetch_docs(M.REPO_ROOT)
    _ignored_hits = [r for r in _fdocs
                     if "/" in r and M._is_ignored(r.rsplit("/", 1)[0], _pats)]
    check("p13 the rule walks the documents this repo KEEPS: no candidate sits inside "
          "a directory `.gitignore` names, and the tracked documents under `.claude/` "
          "are judged rather than pruned by name",
          _pat_problem is None and _ignored_hits == []
          and [r for r in _fdocs if r.startswith(".claude/")] != [],
          repr(_ignored_hits[:4]))

    # p9 asserts no JSON is REPORTED, which a rule that reads every JSON in the tree
    # also satisfies - the identity URLs it must not touch sit in files carrying no
    # Markdown fence, so nothing separates the two. This is the case that does: the
    # format set is an argument, and the first version of the shared walk took it and
    # then judged by the sweep's. Green suites either way, because no candidate the
    # extra formats added carries a fence today.
    check("p19 the rule's formats are the ones it was handed: a schema identity is not "
          "reachable at all, rather than reachable and quiet - which is what p9 needs "
          "to be about the scope instead of about today's file contents",
          [r for r in _fdocs if not r.endswith(M._FETCH_DOC_EXT)] == []
          and [r for r in _fdocs if r.endswith(".json")] == [],
          repr([r for r in _fdocs if not r.endswith(M._FETCH_DOC_EXT)][:4]))

    tmp = tempfile.mkdtemp()
    # Built, never spelled: the host lives in the module and a literal here would be a
    # second copy of it, in a file the same rule reads.
    _ign_dir = "scratch"
    _scratch = "%s/notes.md" % _ign_dir
    _fetch_md = ("```bash\ncurl -O https://%s/o/r/main/x.json\n```\n" % M._RAW_HOST)
    try:
        _write(tmp, ".gitignore", "# fixture\n%s/\n" % _ign_dir)
        _write(tmp, _scratch, _fetch_md)
        # The currency arm reads this, and reading it is not optional: a root without
        # one raises rather than reporting, which is a boundary worth meeting here
        # rather than in whatever consumer tree hits it first.
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"version": "0.0.0"}) + "\n")
        check("p14 a runnable fetch inside a directory `.gitignore` names is not "
              "something this repo published: the walk that reached one read scratch "
              "output as an instruction a reader could copy",
              M.raw_url_pin_drift(tmp) == [], repr(M.raw_url_pin_drift(tmp)))

        _write(tmp, ".gitignore", "# fixture\n")
        _d = M.raw_url_pin_drift(tmp)
        check("p15 ...and the direction that proves p14 tests the derivation rather "
              "than the path: drop that one line and the same file IS reported",
              [(r[0], "moving ref" in r[2]) for r in _d] == [(_scratch, True)],
              repr(_d))

        os.remove(os.path.join(tmp, ".gitignore"))
        _d = M.raw_url_pin_drift(tmp)
        check("p16 with no readable `.gitignore` the rule reports THAT and stops - "
              "answering 'nothing is ignored' would scan the ignored copies and call "
              "what they carry published",
              len(_d) == 1 and _d[0][0] == ".gitignore"
              and "cannot be derived" in _d[0][2], repr(_d))

        def _no_prune_drift(root):
            """The fallback p16 refuses: an unreadable `.gitignore` prunes nothing."""
            out = []
            for rel in M._iter_docs(root, (), M._FETCH_DOC_EXT):
                with open(os.path.join(root, rel.replace("/", os.sep)),
                          "r", encoding="utf-8") as fh:
                    text = fh.read()
                out += [(rel, ref) for ref, _ln in M._executable_raw_refs(text)
                        if ref in M._MOVING_REFS]
            return out

        check("p17 mutation proof for p16: that fallback reports the ignored copy as a "
              "published fetch - a finding about a scratch directory wearing the shape "
              "of a finding about this repo: %r" % (_no_prune_drift(tmp),),
              [r[0] for r in _no_prune_drift(tmp)] == [_scratch])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # Looks vacuous, and is the only case that fails the other mutation. `EXCLUDED` is
    # the table that pairs with `SURFACES` (t2), and this walk once carried a filter
    # against it that could not fire - a path string tested against (path, reason)
    # pairs. Deleting it changed nothing, and this is what says so: the documents that
    # table names are CANDIDATES here, spared by the fence scope (p10-p12) and not by
    # an exemption. Make the filter work and p11 goes green for the wrong reason.
    check("p18 the documents `EXCLUDED` names are read by this rule rather than held "
          "out of it - prose is what spares them, which is what keeps p11 measured "
          "instead of assumed",
          "CHANGELOG.md" in _fdocs
          and [r for r in _fdocs if r.startswith("docs/design/")] != [],
          repr([r for r in _fdocs
                if r == "CHANGELOG.md" or r.startswith("docs/design/")]))

    # --- the version a committed artifact stamps -------------------------
    # The defect: the scale demo under `docs/` is published and linked from the
    # README, and it served a stamp several releases behind the plugin while every
    # check over it stayed green - they asserted CONTENT (no invalid-manifest
    # banner, a usage section present), which is true of a report rendered by any
    # version, for ever.
    _av = M.artifact_version_drift()
    check("av1 every committed page stamps the release plugin.json names - the live "
          "claim, and the one that goes red on the day a bump is not followed by a "
          "re-render: %r" % (_av,), _av == [])

    _pages, _pprob = M._stamp_pages(M.REPO_ROOT)
    _seen = []
    for _rel in (_pages or []):
        with open(os.path.join(M.REPO_ROOT, _rel.replace("/", os.sep)),
                  "r", encoding="utf-8") as fh:
            _seen += [(_rel, _v) for _v, _ln in M._artifact_stamps(fh.read())]
    check("av2 ...and it cleared real pages rather than an empty set - av1 returns "
          "[] over a walk that reaches nothing too, and this is what tells the two "
          "apart: the published reports are all in the candidate set, each carries "
          "exactly ONE stamp, and every stamp is the version read straight out of "
          "plugin.json: %r" % (_seen,),
          _pprob is None and len(_seen) >= 3
          and len(set(_r for _r, _v in _seen)) == len(_seen)
          and set(_v for _r, _v in _seen) == set([_pv]))

    _tmpl = _FX_SCRIPTS + "ui/panel.html"
    check("av3 the panel TEMPLATE is READ and stamps nothing, and that is not a "
          "finding: this rule is about a claim that is wrong, not about a page that "
          "makes none. Looks vacuous and is the only case that fails the other "
          "mutation - a rule demanding a stamp per page would report the template "
          "for ever",
          _tmpl in (_pages or []) and [_r for _r, _v in _seen if _r == _tmpl] == [])

    _two = M._artifact_stamps(
        '<span class="stampv" title="t">audit 1.2.3</span>\n'
        '<span class="stampv" title="t">audit 4.5.6</span>\n')
    check("av4 a page carrying two stamps contributes BOTH, with the line each sits "
          "on - a base template and an override each emitting one is the generated-"
          "output failure a presence test cannot see: %r" % (_two,),
          _two == [("1.2.3", 1), ("4.5.6", 2)])

    tmp = tempfile.mkdtemp()
    # Built from the module's own extension set, so a rule that stops reading this
    # format cannot leave a fixture behind that silently tests nothing.
    _av_page = "docs/demo" + M.STAMP_EXT[0]
    _av_ignored = "scratch"
    _av_scratch = _av_ignored + "/old" + M.STAMP_EXT[0]
    _av_html = ('<p class="meta">generated · <span class="stampv" '
                'title="The plugin version that rendered this file">audit '
                '%s</span></p>\n')
    try:
        _write(tmp, ".gitignore", "# fixture\n%s/\n" % _av_ignored)
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"version": _pv}) + "\n")
        _write(tmp, _av_page, _av_html % _pv)
        check("av5 a fixture whose page stamps the version plugin.json names is "
              "green, so every case below fails for the reason it names: %r"
              % (M.artifact_version_drift(tmp),),
              M.artifact_version_drift(tmp) == [])

        # A version the fixture's plugin.json cannot be mistaken for, so the buggy
        # and fixed comparisons disagree about it: a rule that compared a page with
        # itself, or that read the version off the page, is green here.
        _stale = "0.0.1"
        _write(tmp, _av_page, _av_html % _stale)
        _d = M.artifact_version_drift(tmp)
        check("av6 a page a release left behind IS reported - by path, by line, and "
              "with BOTH versions in the message, because 'stale' without the pair "
              "is not something a reader can act on: %r" % (_d,),
              len(_d) == 1 and _d[0][0] == _av_page and _d[0][1] > 0
              and _stale in _d[0][2] and _pv in _d[0][2])

        # The shape this actually takes in a release: plugin.json moves first.
        _next = "99.0.0"
        _write(tmp, _av_page, _av_html % _pv)
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"version": _next}) + "\n")
        _d = M.artifact_version_drift(tmp)
        check("av7 bumping plugin.json without re-rendering the published page turns "
              "it red at the moment the gate is needed, which is the release rather "
              "than whenever somebody next looks: %r" % (_d,),
              len(_d) == 1 and _pv in _d[0][2] and _next in _d[0][2])
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"version": _pv}) + "\n")

        _write(tmp, _av_page, "<p>a page that claims nothing about its version</p>\n")
        _d = M.artifact_version_drift(tmp)
        check("av8 a tree where NOTHING is stamped is reported as exactly that: a "
              "candidate set that narrowed to nothing must not be spelled the same "
              "way as a tree that is current, and that is the shape a renamed stamp "
              "or a walk that stopped reaching the reports takes: %r" % (_d,),
              len(_d) == 1 and _d[0][0] == "*" + M.STAMP_EXT[0]
              and "cleared nothing" in _d[0][2])

        _write(tmp, _av_page, _av_html % _pv)
        _write(tmp, _av_scratch, _av_html % _stale)
        check("av9 a page inside a directory `.gitignore` names is not something "
              "this repo published - a walk that reached one would read whatever a "
              "scratch render left behind as a live claim: %r"
              % (M.artifact_version_drift(tmp),),
              M.artifact_version_drift(tmp) == [])

        # av10-av12: the FILE half of the format, which the directory half cannot
        # reach. `av9` covers a page inside an ignored DIRECTORY; this is a page
        # ignored BY NAME - what `docs/audit/audit-report.html` is in the real tree.
        # Gitignored, untracked, on no branch, and reported as a stale published page
        # on any machine that had ever rendered one.
        _av_named = "kept/generated-report.html"
        _write(tmp, ".gitignore",
               "# fixture\n%s/\n%s\n" % (_av_ignored, _av_named))
        _write(tmp, _av_page, _av_html % _pv)
        _write(tmp, _av_named, _av_html % _stale)
        check("av14 a page `.gitignore` names BY FILE is not published either - this "
              "rule's own first line says COMMITTED, and its finding would otherwise "
              "depend on what somebody last rendered on this machine rather than on "
              "anything in the commit: %r" % (M.artifact_version_drift(tmp),),
              M.artifact_version_drift(tmp) == [])
        # The direction that would vanish. Dropping ignored files is a NARROWING, so
        # its failure mode is silence - and silence here reads exactly like a tree
        # that is current, which is the defect av8 exists for.
        _write(tmp, _av_page, _av_html % _stale)
        _d = M.artifact_version_drift(tmp)
        check("av15 ...and a page that is NOT ignored is still reported when its "
              "stamp is stale - the narrowing must cost the ignored file and nothing "
              "else: %r" % (_d,),
              len(_d) == 1 and _d[0][0] == _av_page and _stale in _d[0][2])
        _write(tmp, _av_page, _av_html % _pv)
        # And the reader itself, both halves: one line must not be read as both, or a
        # rule taking both would prune a path twice for two different reasons.
        _dirs, _dprob = _output_lints._ignored_dirs(tmp)
        _files, _fprob = _output_lints._ignored_files(tmp)
        check("av16 a trailing slash decides which half reads a line - `%s/` "
              "is a directory pattern and not a file one, `%s` is a file pattern "
              "and not a directory one: %r / %r"
              % (_av_ignored, _av_named, _dirs, _files),
              _dprob is None and _fprob is None
              and _av_ignored in _dirs and _av_named not in _dirs
              and _av_named in _files and _av_ignored not in _files)
        # Put the fixture back the way the cases below expect to find it. This block
        # both wrote a file and rewrote `.gitignore`, and the next case DROPS the
        # ignore line on purpose - so a leftover here would be reported by it and
        # read as that case failing, which is a defect in this file rather than in
        # the rule either case is about.
        os.remove(os.path.join(tmp, _av_named.replace("/", os.sep)))
        _write(tmp, ".gitignore", "# fixture\n%s/\n" % _av_ignored)

        _write(tmp, ".gitignore", "# fixture\n")
        _d = M.artifact_version_drift(tmp)
        check("av10 ...and the direction that proves av9 tests the derivation rather "
              "than the path: drop that one line and the same file IS reported: %r"
              % (_d,), [_r[0] for _r in _d] == [_av_scratch])

        os.remove(os.path.join(tmp, ".gitignore"))
        _d = M.artifact_version_drift(tmp)
        check("av11 with no readable `.gitignore` the rule reports THAT and stops - "
              "answering 'nothing is ignored' would publish a scratch render's "
              "claim on this repo's behalf: %r" % (_d,),
              len(_d) == 1 and _d[0][0] == ".gitignore"
              and "cannot be derived" in _d[0][2])

        # Undecodable rather than unreadable: a permission bit does not mean the same
        # thing on both platforms CI runs, and bytes that are not UTF-8 do.
        _write(tmp, ".gitignore", "# fixture\n")
        os.remove(os.path.join(tmp, _av_scratch.replace("/", os.sep)))
        _bad = "docs/bad" + M.STAMP_EXT[0]
        with open(os.path.join(tmp, _bad.replace("/", os.sep)), "wb") as fh:
            fh.write(b"\xff\xfe not utf-8 at all \xff")
        _d = M.artifact_version_drift(tmp)
        check("av12 a page that cannot be decoded is REPORTED, never counted as one "
              "that stamps nothing: 'I could not read this claim' and 'this page "
              "makes none' are different answers, and the second spares the file: %r"
              % (_d,),
              [(_r[0], "unreadable" in _r[2]) for _r in _d] == [(_bad, True)])
        os.remove(os.path.join(tmp, _bad.replace("/", os.sep)))

        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"name": "audit"}) + "\n")
        _d = M.artifact_version_drift(tmp)
        check("av13 a plugin.json with no readable version is reported, never "
              "defaulted - the comparison has no basis, and a guessed version would "
              "fail every page for the wrong reason: %r" % (_d,),
              len(_d) == 1 and _d[0][0] == M._PLUGIN_JSON_REL
              and "no readable version" in _d[0][2])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


    # --- screenshot_capture_drift: the same question, asked of a PICTURE -------
    # The claim cannot be read back out of the pixels - `capture-screenshots.mjs`
    # refuses to compare them at all, because font rasterisation differs between
    # hosts and no environment variable pins it - so the basis is recorded beside
    # them instead and this is what compares it.
    _sc = M.screenshot_capture_drift()
    check("sc1 every committed screenshot records the build plugin.json names - the "
          "live claim, and the one that goes red the day a bump is not followed by "
          "a re-capture: %r" % (_sc,), _sc == [])

    _sc_dir = os.path.join(M.REPO_ROOT, M.SHOT_DIR_REL.replace("/", os.sep))
    _sc_pngs = sorted(n for n in os.listdir(_sc_dir) if n.endswith(".png"))
    with open(os.path.join(M.REPO_ROOT, M._CAPTURED_AT.replace("/", os.sep)),
              "r", encoding="utf-8") as fh:
        _sc_rec = json.load(fh)["images"]
    _sc_live_ui = _surface_digest.surface_digests()
    check("sc2 ...and it cleared a real set rather than an empty one - sc1 returns "
          "[] over a directory it never reached too, and telling those two apart is "
          "the whole point of the rule: every committed .png has an entry, every "
          "entry names a committed .png, every recorded version is the one "
          "plugin.json carries, and every entry names a surface this tree "
          "assembles and carries THAT surface's live source digest: %r"
          % (len(_sc_pngs),),
          len(_sc_pngs) > 5 and sorted(_sc_rec) == _sc_pngs
          and set(v.get("version") for v in _sc_rec.values()) == set([_pv])
          and set(v.get("surface") for v in _sc_rec.values())
              == set(_output.UI_SURFACES)
          and [n for n, v in sorted(_sc_rec.items())
               if v.get("uiDigest")
               != _sc_live_ui["digests"].get(v.get("surface"))] == [])

    # sc2b is the panel slice of sc2: the same `surface_texts`, `without_version` and
    # `digest_of` path, restricted to the panel's entries, so a stale panel picture is
    # named on a line of its own. It derives nothing sc2 does not, and it is no second
    # opinion on that path.
    _sc_page = _surface_digest.surface_texts()["panel"]
    _sc_page_digest = _surface_digest.digest_of(
        _surface_digest.without_version(_sc_page, _pv))
    _sc_panel_stale = sorted(n for n, v in _sc_rec.items()
                             if v.get("surface") == "panel"
                             and v.get("uiDigest") != _sc_page_digest)
    _sc_panel_n = len([1 for v in _sc_rec.values() if v.get("surface") == "panel"])
    check("sc2b every picture of the panel recorded the digest of the page as it "
          "stands, none is stale (%r), and the set checked is the panel's own "
          "pictures rather than nothing (%r)"
          % (_sc_panel_stale, _sc_panel_n),
          _sc_panel_n > 5 and _sc_panel_stale == [])
    check("sc2c the panel page carries the `executor.writerEffort` settings row - a "
          "source that adds a row moves the panel's digest, which is sc2b's business; "
          "that the row exists is this case's",
          '"writerEffort"' in _sc_page)
    # The screenshot suite pins no setting by name inside sc2b: the conjunct that
    # did tied a freshness check to one row, so the day the row is renamed the
    # panel's pictures read as stale. Read from this file's own source, because the
    # pin is a property of the case's text.
    with open(os.path.abspath(__file__), "r", encoding="utf-8") as fh:
        _sc_tree = ast.parse(fh.read())
    _sc_named, _sc_seen = [], False
    for node in ast.walk(_sc_tree):
        if (isinstance(node, ast.Call) and len(node.args) >= 2
                and isinstance(node.func, ast.Name) and node.func.id == "check"):
            _sc_text = [c.value for c in ast.walk(node.args[0])
                        if isinstance(c, ast.Constant) and isinstance(c.value, str)]
            if _sc_text and _sc_text[0].startswith("sc2b "):
                _sc_named = [c.value for c in ast.walk(node.args[1])
                             if isinstance(c, ast.Constant)
                             and isinstance(c.value, str) and "writerEffort" in c.value]
                _sc_named += [t for t in _sc_text if "writerEffort" in t]
                _sc_seen = True
    check("sc2d sc2b names no setting in its test or its title, and the case was "
          "found to read: %r" % (_sc_named,),
          _sc_seen and _sc_named == [])

    tmp = tempfile.mkdtemp()
    _sc_a = M.SHOT_DIR_REL + "/one.png"
    _sc_b = M.SHOT_DIR_REL + "/two.png"
    try:
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"version": _pv}) + "\n")
        _write(tmp, _sc_a, "PIXELS-ONE\n")
        _write(tmp, _sc_b, "PIXELS-TWO\n")
        # The UI the fixture's pictures are OF. The rule is handed the answer the
        # `_surface_digest.py` command would give, since a fixture root holds no code
        # to assemble: `one.png` is a panel picture and `two.png` a report one, which
        # is what makes the separation cases below able to say anything. The digests
        # are placeholders that differ from each other and from any real one, so a
        # rule that compared against the live tree instead of the answer it was
        # handed would be red in sc3.
        _sc_ui_dir = M._UI_DIR_REL
        _sc_ui = {"digests": {"panel": "a" * 64, "report": "b" * 64},
                  "unassigned": [], "error": None}

        def _sc_drift():
            """The rule over this fixture, handed this fixture's UI answer."""
            return M.screenshot_capture_drift(tmp, ui=_sc_ui)

        def _sc_ui_now():
            """The digests a capture running against this fixture would record."""
            return dict(_sc_ui["digests"])

        def _sc_entries(surfaces=None, digests=None):
            """The sidecar a clean capture of this fixture would leave behind."""
            faces = surfaces if surfaces is not None else {"one.png": "panel",
                                                           "two.png": "report"}
            marks = digests if digests is not None else _sc_ui_now()
            out = {}
            for name, rel in (("one.png", _sc_a), ("two.png", _sc_b)):
                entry = {"sha256": _sc_digest(tmp, rel), "version": _pv}
                if faces.get(name) is not None:
                    entry["surface"] = faces[name]
                if marks.get(faces.get(name)) is not None:
                    entry["uiDigest"] = marks[faces[name]]
                out[name] = entry
            return out

        _sc_ok = _sc_entries()
        _sc_sidecar(tmp, _sc_ok)
        check("sc3 a fixture whose sidecar agrees with the BYTES, the VERSION and "
              "the SOURCE DIGEST of the surface each picture is of is green, so "
              "every case below fails for the reason it names: %r"
              % (_sc_drift(),),
              _sc_drift() == [])

        os.remove(os.path.join(tmp, M._CAPTURED_AT.replace("/", os.sep)))
        _sc_none = _sc_drift()
        check("sc4 no sidecar is a FINDING, not silence - the pictures still make a "
              "claim and nothing can settle it, which is the state this rule exists "
              "to end: %r" % (_sc_none,),
              len(_sc_none) == 1 and _sc_none[0][0] == M._CAPTURED_AT
              and "missing or unreadable" in _sc_none[0][2])

        # A version this fixture's plugin.json cannot be mistaken for, so a rule
        # that compared the sidecar with itself is green here.
        _sc_stale = dict(_sc_ok)
        _sc_stale["one.png"] = {"sha256": _sc_ok["one.png"]["sha256"],
                                "version": "0.0.1"}
        _sc_sidecar(tmp, _sc_stale)
        _sc_old = _sc_drift()
        check("sc5 a recorded version that is not the current one is named WITH the "
              "pair - 'stale' without both halves is not something a reader can act "
              "on: %r" % (_sc_old,),
              len(_sc_old) == 1 and _sc_old[0][0] == M.SHOT_DIR_REL + "/one.png"
              and "0.0.1" in _sc_old[0][2] and _pv in _sc_old[0][2])

        # The two branches must not be spelled the same way: here the VERSION is
        # right and the bytes are not, which is a re-capture that never finished.
        _sc_sidecar(tmp, _sc_ok)
        _write(tmp, _sc_a, "PIXELS-ONE-BUT-DIFFERENT\n")
        _sc_moved = _sc_drift()
        check("sc6 bytes that changed since the record was written are reported as "
              "CHANGED, not as a version mismatch - the recorded version is then "
              "about different pixels, and saying 'stale build' would send the "
              "reader to the wrong repair: %r" % (_sc_moved,),
              len(_sc_moved) == 1 and "has changed since" in _sc_moved[0][2]
              and "plugin.json says" not in _sc_moved[0][2])

        _write(tmp, _sc_a, "PIXELS-ONE\n")
        _sc_sidecar(tmp, {"one.png": _sc_ok["one.png"]})
        _sc_extra = _sc_drift()
        check("sc7 an image the sidecar does not mention is named - adding a "
              "screenshot without re-capturing leaves it claiming a build nothing "
              "wrote down: %r" % (_sc_extra,),
              len(_sc_extra) == 1 and _sc_extra[0][0] == M.SHOT_DIR_REL + "/two.png"
              and "unrecorded" in _sc_extra[0][2])

        _sc_ghost = dict(_sc_ok)
        _sc_ghost["gone.png"] = {"sha256": "0" * 64, "version": _pv}
        _sc_sidecar(tmp, _sc_ghost)
        _sc_orphan = _sc_drift()
        check("sc8 an entry whose picture is gone is named too - a record about "
              "nothing is how a deleted shot keeps being vouched for: %r"
              % (_sc_orphan,),
              len(_sc_orphan) == 1 and _sc_orphan[0][0] == M._CAPTURED_AT
              and "gone.png" in _sc_orphan[0][2])

        _sc_sidecar(tmp, _sc_ok)
        os.remove(os.path.join(tmp, _sc_a.replace("/", os.sep)))
        os.remove(os.path.join(tmp, _sc_b.replace("/", os.sep)))
        _sc_empty = _sc_drift()
        check("sc9 a directory with no .png at all is a FINDING - a candidate set "
              "that narrowed to nothing must not be spelled the same way as a set "
              "that all agrees, which is the shape a moved output directory takes: "
              "%r" % (_sc_empty,),
              len(_sc_empty) == 1 and _sc_empty[0][0] == M.SHOT_DIR_REL
              and "holds no .png" in _sc_empty[0][2])

        _write(tmp, _sc_a, "PIXELS-ONE\n")
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"name": "x"}) + "\n")
        _sc_nover = _sc_drift()
        check("sc10 a plugin.json with no readable version is reported instead of "
              "failing every image for the wrong reason - the comparison has no "
              "basis, and a guessed one would be worse than none: %r" % (_sc_nover,),
              len(_sc_nover) == 1 and _sc_nover[0][0] == M._PLUGIN_JSON_REL
              and "no readable version" in _sc_nover[0][2])

        # --- sc11-sc19: the picture against the UI it is a picture OF ----
        # The version answers "captured at this release". It cannot answer "still
        # shows this UI", and it did not: commits landed under `scripts/ui/` after
        # the last re-capture and this rule stayed green over stale pixels. Every
        # case below leaves the VERSION agreeing, so nothing here can pass for the
        # older reason.
        _write(tmp, M._PLUGIN_JSON_REL, json.dumps({"version": _pv}) + "\n")
        _write(tmp, _sc_b, "PIXELS-TWO\n")
        _sc_sidecar(tmp, _sc_entries())

        def _sc_named(findings, rel):
            """The findings about one image, by path."""
            return [f for f in findings if f[0] == rel]

        # THE SEPARATION, BOTH DIRECTIONS IN TWO CASES. A digest that fired on
        # everything would ask for every picture back on every commit and would be
        # switched off, so the negative half of each is the load-bearing half.
        _sc_ui["digests"]["panel"] = "c" * 64
        _sc_pan = _sc_drift()
        _sc_ui["digests"]["panel"] = "a" * 64
        check("sc11 a changed PANEL page reddens the panel picture and NOT the "
              "report one, naming the surface and both digests - the version still "
              "agrees throughout, so only the UI digest catches this: %r" % (_sc_pan,),
              len(_sc_pan) == 1 and _sc_pan[0][0] == _sc_a
              and "panel page" in _sc_pan[0][2]
              and "nobody re-shot" in _sc_pan[0][2]
              and _sc_named(_sc_pan, _sc_b) == [])

        _sc_ui["digests"]["report"] = "d" * 64
        _sc_rep = _sc_drift()
        _sc_ui["digests"]["report"] = "b" * 64
        check("sc12 ...and a changed REPORT page reddens the report picture and "
              "NOT the panel one. Both directions, because one of them alone is "
              "also what a rule that reddens everything prints: %r" % (_sc_rep,),
              len(_sc_rep) == 1 and _sc_rep[0][0] == _sc_b
              and "report page" in _sc_rep[0][2]
              and _sc_named(_sc_rep, _sc_a) == [])

        _sc_ui["digests"].update(panel="e" * 64, report="f" * 64)
        _sc_both = _sc_drift()
        _sc_ui["digests"].update(panel="a" * 64, report="b" * 64)
        check("sc13 both digests moving (what a `shared/` part or the token layer does) "
              "reddens BOTH pictures - the one place where firing on everything is the "
              "right answer, and the case that fails if the rule stops at the first "
              "surface it finds stale: %r" % (_sc_both,),
              len(_sc_both) == 2 and len(_sc_named(_sc_both, _sc_a)) == 1
              and len(_sc_named(_sc_both, _sc_b)) == 1)

        # THE REQUIRED CASE, and it is the only one in this block that asks the REAL
        # command: no `ui` is handed in, so the rule runs `_surface_digest.py` as a
        # child, and the sidecar is written from the digests THIS process computes. Two
        # computations from two places - a rule that compared the sidecar against
        # itself, or a command that disagreed with the module, is red here.
        _sc_real = _surface_digest.surface_digests()["digests"]
        _sc_live = _sc_entries(digests=_sc_real)
        _sc_sidecar(tmp, _sc_live)
        _sc_agrees = M.screenshot_capture_drift(tmp)
        _sc_flipped = _sc_entries(digests=_sc_real)
        _sc_was = _sc_flipped["one.png"]["uiDigest"]
        _sc_flipped["one.png"]["uiDigest"] = (
            ("0" if _sc_was[0] != "0" else "1") + _sc_was[1:])
        _sc_sidecar(tmp, _sc_flipped)
        _sc_stale_ui = M.screenshot_capture_drift(tmp)
        check("sc14 a sidecar entry whose digest differs from the assembled-surface "
              "digest is reported stale by screenshot_capture_drift, naming the "
              "surface - one hex digit of the panel's recorded digest changed, so "
              "exactly one finding, about the panel picture, naming the panel and "
              "both digests, while the report picture and the unaltered sidecar "
              "(which the real command must agree with) are quiet: %r %r"
              % (_sc_agrees, _sc_stale_ui),
              _sc_agrees == []
              and len(_sc_stale_ui) == 1 and _sc_stale_ui[0][0] == _sc_a
              and "panel page" in _sc_stale_ui[0][2]
              and _sc_flipped["one.png"]["uiDigest"][:12] in _sc_stale_ui[0][2]
              and _sc_real["panel"][:12] in _sc_stale_ui[0][2]
              and "report" not in _sc_stale_ui[0][2])

        _sc_nodig = _sc_entries()
        del _sc_nodig["one.png"]["uiDigest"]
        _sc_sidecar(tmp, _sc_nodig)
        _sc_missing = _sc_drift()
        check("sc15 an entry with NO source digest is a finding, not silence - "
              "absence is not agreement, and this is why the rule is red until a "
              "capture has written one rather than defaulting into a pass: %r"
              % (_sc_missing,),
              len(_sc_missing) == 1 and _sc_missing[0][0] == _sc_a
              and "records no UI source digest" in _sc_missing[0][2])

        _sc_wrongface = _sc_entries()
        _sc_wrongface["one.png"]["surface"] = "nowhere"
        _sc_sidecar(tmp, _sc_wrongface)
        _sc_face = _sc_drift()
        check("sc16 an entry naming a surface this tree does not assemble is "
              "reported rather than compared - a digest with nothing to compare it "
              "to must not be spelled the same way as one that matches: %r"
              % (_sc_face,),
              len(_sc_face) == 1 and _sc_face[0][0] == _sc_a
              and "'nowhere'" in _sc_face[0][2]
              and "stands for nothing" in _sc_face[0][2])

        _sc_sidecar(tmp, _sc_entries())
        _sc_ui["unassigned"] = ["widgets/thing.js"]
        _sc_unplaced = _sc_drift()
        _sc_ui["unassigned"] = []
        check("sc17 a `ui/` part under a directory no surface claims is named - it "
              "is covered by no picture's digest, so changing it could never turn "
              "one red, which is the silence this rule exists to end: %r"
              % (_sc_unplaced,),
              len(_sc_unplaced) == 1
              and _sc_unplaced[0][0] == _sc_ui_dir + "/widgets/thing.js"
              and "no surface this tree assembles" in _sc_unplaced[0][2])

        # THE SECOND-DIRECTION CASE, and it looks vacuous on purpose: it passes on
        # a rule that never fires. It is the only one that fails if the comparison
        # becomes unconditional - a rule permanently red once any source has ever
        # moved is a rule people delete.
        _sc_ui["digests"]["panel"] = "9" * 64
        _sc_sidecar(tmp, _sc_entries())
        _sc_recaptured = _sc_drift()
        check("sc18 a source that changed and was then RE-RECORDED, exactly as a "
              "re-capture records it, reports nothing again: %r"
              % (_sc_recaptured,), _sc_recaptured == [])

        # --- sc21-sc23: a picture written under --accept-host-date-format ----
        # Everything else about these fixtures agrees (bytes, version, digest), so a
        # finding here can only be the date-format record.
        _sc_host = _sc_entries()
        _sc_host["one.png"]["nativeDateInput"] = {
            "regionalFormat": "en_US@rg=rszzzz", "hostFormatAccepted": True}
        _sc_host["two.png"]["nativeDateInput"] = {"regionalFormat": "en_US"}
        _sc_sidecar(tmp, _sc_host)
        _sc_hostf = _sc_drift()
        check("sc21 File a follow-up task: have screenshot_capture_drift, or the "
              "release-set check, report any image whose entry has "
              "hostFormatAccepted true, so a release cannot ... ship host-shaped "
              "pictures unnoticed - exactly one finding, about that image, naming "
              "the field, while the entry beside it that recorded only its format "
              "is not named: %r" % (_sc_hostf,),
              len(_sc_hostf) == 1 and _sc_hostf[0][0] == _sc_a
              and "hostFormatAccepted" in _sc_hostf[0][2]
              and "host-shaped" in _sc_hostf[0][2]
              and _sc_named(_sc_hostf, _sc_b) == [])

        # THE SECOND-DIRECTION CASE: it passes on a rule that never fires, and is the
        # only one that fails if the finding becomes unconditional - on every entry
        # with a nativeDateInput record, or on one that says `false`, or on one whose
        # shape is not an object. Each of those is an entry no escape wrote.
        _sc_clean = _sc_entries()
        _sc_clean["one.png"]["nativeDateInput"] = {"regionalFormat": "en_US"}
        _sc_clean["two.png"]["nativeDateInput"] = {
            "regionalFormat": "en_US", "hostFormatAccepted": False}
        _sc_sidecar(tmp, _sc_clean)
        _sc_cleanf = _sc_drift()
        _sc_clean["two.png"]["nativeDateInput"] = "not an object"
        _sc_sidecar(tmp, _sc_clean)
        _sc_oddf = _sc_drift()
        check("sc22 an entry that recorded a format without the escape, one that "
              "says false, and one whose record is not an object are all quiet: "
              "%r %r" % (_sc_cleanf, _sc_oddf),
              _sc_cleanf == [] and _sc_oddf == [])

        # The record is a second question, not a variant of the first: a picture that
        # is ALSO stale owes both repairs, so neither finding may swallow the other.
        _sc_both_bad = _sc_entries()
        _sc_both_bad["one.png"]["version"] = "0.0.1"
        _sc_both_bad["one.png"]["nativeDateInput"] = {
            "regionalFormat": "en_US@rg=rszzzz", "hostFormatAccepted": True}
        _sc_sidecar(tmp, _sc_both_bad)
        _sc_bothf = _sc_drift()
        check("sc23 a stale picture that was also written under the escape gets BOTH "
              "findings, each about the same image: %r" % (_sc_bothf,),
              len(_sc_bothf) == 2
              and len(_sc_named(_sc_bothf, _sc_a)) == 2
              and sum("0.0.1" in f[2] for f in _sc_bothf) == 1
              and sum("hostFormatAccepted" in f[2] for f in _sc_bothf) == 1)
        _sc_sidecar(tmp, _sc_entries())

        _sc_ui.update(digests={}, error="cannot be walked, so which files the "
                      "pictures are of is unknown rather than unchanged: x")
        _sc_nosrc = _sc_drift()
        check("sc19 UI sources that cannot be walked are ONE finding and the rule "
              "stops - every image would otherwise be reported for want of a "
              "comparison rather than because it disagrees, which is a red run "
              "pointing at the wrong repair: %r" % (_sc_nosrc,),
              len(_sc_nosrc) == 1 and _sc_nosrc[0][0] == _sc_ui_dir
              and "unknown rather than unchanged" in _sc_nosrc[0][2])

        # --- sc24-sc27: the command the default path runs, and how it can fail ----
        # `_ui_digests_by_command` takes the script as an argument so these four are
        # about the CONTRACT between the rule and whatever it runs, with no need to
        # break the real module. Each child is a few lines written into the fixture.
        def _sc_child(name, body):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            return path

        _sc_good = _sc_child("good.py", "import sys\nsys.stdout.write('{\"digests\": "
                             "{\"panel\": \"p\"}, \"unassigned\": [], \"error\": "
                             "null}')\n")
        _sc_erred = _sc_child("erred.py", "import sys\nsys.stdout.write('{\"digests\": "
                              "{}, \"unassigned\": [], \"error\": \"no walk\"}')\n"
                              "sys.exit(1)\n")
        _sc_crash = _sc_child("crash.py", "import sys\nsys.stderr.write('boom')\n"
                              "sys.exit(3)\n")
        _sc_shape = _sc_child("shape.py", "import sys\nsys.stdout.write('{\"x\": 1}')\n")
        _sc_r_good = M._ui_digests_by_command(_sc_good)
        _sc_r_erred = M._ui_digests_by_command(_sc_erred)
        _sc_r_crash = M._ui_digests_by_command(_sc_crash)
        _sc_r_shape = M._ui_digests_by_command(_sc_shape)
        _sc_r_gone = M._ui_digests_by_command(os.path.join(tmp, "absent.py"))
        check("sc24 a command that prints an answer is believed, whatever its exit "
              "status: exit 0 hands the digests back, and exit 1 with an `error` of its "
              "own hands THAT error back rather than a generic one - the output of a "
              "command that fails by design is the answer: %r %r"
              % (_sc_r_good, _sc_r_erred),
              _sc_r_good == {"digests": {"panel": "p"}, "unassigned": [], "error": None}
              and _sc_r_erred["error"] == "no walk" and _sc_r_erred["digests"] == {})
        check("sc25 a command that dies, prints the wrong shape, or does not exist is "
              "an ERROR carrying its exit status and what it wrote to stderr, with no "
              "digests - never an empty answer the comparison below would read as "
              "'nothing is stale': %r %r %r"
              % (_sc_r_crash, _sc_r_shape, _sc_r_gone),
              all(r["digests"] == {} and r["error"] for r in
                  (_sc_r_crash, _sc_r_shape, _sc_r_gone))
              and "exited 3" in _sc_r_crash["error"] and "boom" in _sc_r_crash["error"]
              and "exited 0" in _sc_r_shape["error"])
        _sc_ui.update(digests=_sc_r_crash["digests"], error=_sc_r_crash["error"])
        _sc_cmd_fail = _sc_drift()
        check("sc26 ...and that error reaches the rule's verdict as the ONE finding "
              "against the `ui/` directory, so a broken digest command is a red run "
              "naming the command rather than every picture being cleared for want of "
              "a comparison: %r" % (_sc_cmd_fail,),
              len(_sc_cmd_fail) == 1 and _sc_cmd_fail[0][0] == _sc_ui_dir
              and "exited 3" in _sc_cmd_fail[0][2])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # A value that has to exist in two languages, pinned rather than commented.
    # The capture writes a LEG name into each entry and this rule looks it up among
    # the SURFACES; a leg whose name is not a surface would put sc16's finding on
    # every picture it took, and a surface no leg is named after would never be
    # photographed at all. Both directions, from one comparison.
    _sc_legs = re.search(r"const LEGS = \[([^\]]*)\]", _mjs)
    _sc_leg_names = sorted(re.findall(r"'([^']+)'", _sc_legs.group(1))
                           ) if _sc_legs else []
    check("sc20 the capture's legs and the surfaces this rule knows are the same "
          "names - the claim is about two files in two languages, so it is tested "
          "rather than written in a comment: %r"
          % ((_sc_leg_names, sorted(_output.UI_SURFACES)),),
          _sc_leg_names == sorted(_output.UI_SURFACES))

    # --- a command's flags vs the README row that catalogues them ---------
    # The defect this exists for was live when it was written: /audit:status had
    # grown --gate and --fail-on while its README row said "-", and /audit:doctor
    # had grown --deep while its row still said [--json]. A capability nobody can
    # find is the thing this repo keeps meeting.
    # --- the operator's own words, and the doc that has to say so -------
    # The journal is tamper-evident and works on whatever sentence it is given, so
    # a paraphrased reason makes the chain guarantee something its subject never
    # wrote. Measured live: "Tracked in ADO only, not executed here" was recorded
    # as "tracked on the board only; this work is not executed through the audit
    # pipeline" - longer, smoother, and a claim about this plugin's role the
    # operator never made.
    #
    # The RULE lives once, in `reference/manifest-conventions.md`; the command docs
    # carry a pointer. This asserts both halves, because a pointer at a heading
    # nobody kept is a pointer at nothing and every doc would still pass.
    _vrd = M.verbatim_rule_drift()
    check("vb1 every command doc that asks a human for text bound for the journal "
          "says it goes in UNCHANGED - the flag is the needle, not a doc list, so "
          "a new command that gathers a reason is covered the day it is written: "
          "%r" % (_vrd,),
          not _vrd["missing"] and _vrd["checked"] >= 4)
    check("vb2 ...and the section the pointers name still exists - the other half, "
          "since a pointer at a renamed heading reads as compliance while naming "
          "nothing: %r" % (_vrd["ruleDoc"],),
          _vrd["ruleDoc"] is True)
    # THE NEEDLE MUST REACH THE FOURTH DOC, and a flag-only one did not: `bug
    # close` records "a one-line `notes` justification" and names no flag, so the
    # census read three docs and treated the fourth as having nothing to discharge.
    # A MENTION IS NOT A STATEMENT, and this is the case that says so. The needle
    # started as the bare words and `commands/task.md` then grew an ordinary
    # cross-reference in prose - useful writing, not a rule being stated - which
    # alone discharged the check: deleting the real directive left the file
    # passing, and the mutation harness is what found it. Counted against the
    # DIRECTIVE, so a doc that only points at the rule elsewhere still owes it.
    check("vb4 the pointer is the BOLDED directive, so a doc that merely mentions "
          "the rule in prose has not stated it - the count-do-not-merely-find "
          "trap, caught here by a mutation rather than by reading: %r"
          % (M.VERBATIM_POINTER,),
          M.VERBATIM_POINTER.startswith("**")
          and M.VERBATIM_POINTER.endswith("**")
          and "words go in VERBATIM" in M.VERBATIM_POINTER)

    check("vb3 the census reaches a doc that gathers the text WITHOUT naming a "
          "flag - counted, because a needle that quietly covered three of four "
          "would report a clean sheet over the one it could not see: %r"
          % (sorted(M.VERBATIM_FLAGS),),
          "justification" in M.VERBATIM_FLAGS and len(M.VERBATIM_FLAGS) >= 2)

    _cfd = M.command_flag_drift()
    check("cf1 the README's command table names every flag its commands declare "
          "- %d command(s) with an argument-hint and a row, missing %r"
          % (_cfd["checked"], _cfd["missing"]),
          _cfd["checked"] >= 12 and _cfd["missing"] == [])
    # The vacuity guard, and it is not decoration: `missing == []` is also what a
    # scan that read no commands returns, which is exactly how this check would
    # rot into an always-green line.
    check("cf2 ...and it read the commands rather than finding nothing to read - "
          "a scan over an empty set reports no drift too",
          M.command_flag_drift()["checked"] > 0)
    # A SUBSET, never equality. The two are written for different readers: the
    # README column carries prose and escaped pipes that no frontmatter string
    # would, so demanding they match would fail on the difference that is the
    # point of having both.
    _tmp_ref = tempfile.mkdtemp(prefix="qg-cfd-")
    try:
        os.makedirs(os.path.join(_tmp_ref, "plugins", "audit", "commands"))
        with open(os.path.join(_tmp_ref, "plugins", "audit", "README.md"),
                  "w", encoding="utf-8") as fh:
            fh.write("| Command | Arguments | What |\n|---|---|---|\n"
                     "| `/audit:demo` | `push [a\\|b] [--task <id>] \\| pull` | x |\n")
        with open(os.path.join(_tmp_ref, "plugins", "audit", "commands", "demo.md"),
                  "w", encoding="utf-8") as fh:
            fh.write("---\nargument-hint: 'push [a|b] [--task <id>] | pull'\n---\n")
        _d = M.command_flag_drift(_tmp_ref)
        check("cf3 an escaped pipe inside the args cell does not truncate it: the "
              "cell ends at an UNESCAPED bar, and reading it the other way "
              "reported six commands as missing flags written two characters "
              "further along: %r" % (_d,),
              _d["checked"] == 1 and _d["missing"] == [])
        with open(os.path.join(_tmp_ref, "plugins", "audit", "commands", "demo.md"),
                  "w", encoding="utf-8") as fh:
            fh.write("---\nargument-hint: 'push [a|b] [--task <id>] [--deep] | pull'\n---\n")
        _d = M.command_flag_drift(_tmp_ref)
        check("cf4 ...and a flag the row really does omit IS reported, by command "
              "and by flag: %r" % (_d["missing"],),
              _d["missing"] == [("demo", "--deep")])
        with open(os.path.join(_tmp_ref, "plugins", "audit", "commands", "noargs.md"),
                  "w", encoding="utf-8") as fh:
            fh.write("---\ndescription: 'x'\n---\n")
        check("cf5 a command with no argument-hint is not a finding - it takes no "
              "arguments, and silence there is an answer",
              M.command_flag_drift(_tmp_ref)["checked"] == 1)
    finally:
        shutil.rmtree(_tmp_ref, ignore_errors=True)

    # --- (rf) P42: the third word, for a proof that could not be MADE ----------
    # An executor fixed a security defect, wrote the assertion for it, and could
    # not watch it fail: watching it fail meant undoing the fix for as long as the
    # run takes, and the HOST's permission classifier refused that edit as a
    # security-test removal. What it wrote was "treat that as an inference from the
    # code, not as an observed red" - the most honest sentence available to it, and
    # still a claim with no observation under it. The brief's rule (a verification
    # claim carries its evidence; a bare "verified" is reported as UNVERIFIED) was
    # followed to the letter. There was simply no word: a proof MADE and a proof
    # NOT ATTEMPTED were the whole vocabulary, and a refusal is neither.
    _rf = M.red_first_drift()
    check("rf1 every document that names a red-first proof offers the word for one "
          "that could not be MADE. Matched on the CONCEPT rather than on a list of "
          "documents, so the optional gate entry this repo intends to offer users "
          "- 'prove this test can fail', which ships the mutate-the-fix instruction "
          "to anybody's host - is covered by whatever document states it, the day "
          "it is written: %r" % (_rf,),
          not _rf["missing"] and _rf["checked"] >= 3)
    check("rf2 ...and the word is DECLARED where the record has to hold it. The "
          "other half, and the same argument one level down: every document can "
          "point at `could-not-prove` while the schema declares nothing, and then "
          "each of them passes and the observation still dies with the session: %r"
          % (_rf["schema"],),
          _rf["schema"] == [])

    with open(os.path.join(M.REPO_ROOT, M.PLUGIN_REL,
                           *M.RED_FIRST_SCHEMA.split("/")),
              "r", encoding="utf-8") as fh:
        _rf_schema = json.load(fh)
    _rf_defs = _rf_schema.get("$defs") or {}
    _rf_te = (((_rf_defs.get("testEvidence") or {}).get("properties") or {})
              .get("status") or {}).get("enum") or []
    check("rf3 `could-not-prove` is `could-not-run`'s SISTER and not a second "
          "vocabulary - the same prefix, the same doctrine (no verdict, for a "
          "reason that is not the work's; never rendered as a failure; never spends "
          "a retry), declared in the same document as the gate word it is modelled "
          "on. Two coined spellings for one idea is two words a reader has to learn "
          "apart, and they sit at different levels here rather than competing: "
          "%r" % ((M.RED_FIRST_CANNOT, sorted(_rf_te)),),
          "could-not-run" in _rf_te
          and M.RED_FIRST_CANNOT.startswith("could-not-")
          and M.RED_FIRST_CANNOT not in _rf_te)

    # `## Execute the task` moved into `reference/execute-task.md`, split off so a
    # command that never runs a task does not have to read it - this arm lives there.
    _rf_orch = _product_doc("reference/execute-task.md")
    check("rf5 ...and the orchestrator has an ARM for it rather than only the word. "
          "It records and carries on - no block, no retry - and it says out loud "
          "that nothing grades what it recorded, which is the half a rule addressed "
          "to an agent owes its reader when no mechanism stands behind it",
          M.RED_FIRST_POINTER in _rf_orch
          and "record it and carry on" in _rf_orch
          and "neither blocks nor retries" in _rf_orch
          and "no gate reads `task.redFirst` today" in _rf_orch)

    _tmp_rf = tempfile.mkdtemp(prefix="qg-rf-")
    try:
        _write(_tmp_rf, _FX_AGENTS + "quiet.md",
               "This agent reads the codebase and reports what it finds.\n")
        _write(_tmp_rf, _FX_AGENTS + "orders.md",
               "Write the test, confirm it fails red-first, then implement.\n")
        _d = M.red_first_drift(_tmp_rf)
        check("rf6 THE DENY CASE: a document that names a red-first proof and "
              "offers no word for one that could not be made is reported, by path: "
              "%r" % (_d["missing"],),
              _d["missing"] == ["agents/orders.md"])
        # THE ALLOW CASE, and it is the one that decides whether this check
        # survives contact with the repository. Drop the trigger and every brief,
        # reference and command document in the plugin is convicted for a rule it
        # has no part in - which is how a check gets routed around inside a day.
        check("rf7 THE ALLOW CASE: a document that never names a red-first proof "
              "owes nothing here and is not read for the word - checked=%d, and "
              "the quiet document is absent from %r"
              % (_d["checked"], _d["missing"]),
              _d["checked"] == 1 and "agents/quiet.md" not in _d["missing"])
        check("rf8 a schema the check cannot READ is a gap and not a skip: a scan "
              "that quietly stopped reading the document it names would report a "
              "clean sheet over the one thing it could no longer see, which is "
              "this repository's oldest defect: %r" % (_d["schema"],),
              len(_d["schema"]) == 1
              and _d["schema"][0].startswith("<unreadable:"))
        _write(_tmp_rf, _FX_AGENTS + "prose.md",
               "Confirm it fails red-first. If you could not prove it, say so.\n")
        _d2 = M.red_first_drift(_tmp_rf)
        check("rf9 the pointer is the WORD AS WRITTEN ON THE RECORD, never the "
              "English phrase. 'could not prove' in a sentence is a report about a "
              "session; `could-not-prove` in backticks is the value that goes into "
              "`task.redFirst`, and counting the first as the second is the "
              "mention-is-not-a-statement trap `vb4` was rewritten for: %r"
              % (sorted(_d2["missing"]),),
              _d2["checked"] == 2 and "agents/prose.md" in _d2["missing"])
    finally:
        shutil.rmtree(_tmp_rf, ignore_errors=True)

    # --- (rv) one red-first vocabulary across the reviewer and the schema --------
    # The schema declared `proved|could-not-prove|not-attempted`, and the reviewer
    # graded with `proved|not-proved|could-not-prove|not-applicable` - two words
    # the schema rejects, one of them standing in for `not-attempted`. Nothing
    # compared the two, so each read as consistent on its own.
    _rv = M.red_first_vocabulary_drift()
    check("rv1 the reviewer's return and the schema enum carry ONE red-first "
          "vocabulary: the reviewer offers the schema's words plus the grades "
          "declared reviewer-only and nothing else: %r" % (_rv["problems"],),
          _rv["problems"] == [] and _rv["schema"]
          and set(_rv["reviewer"]) - set(_rv["schema"])
          == set(M.RED_FIRST_REVIEWER_ONLY))
    check("rv2 ...and the schema is the one source: the lint reads the enum off "
          "`schema/audit-plan.schema.json` rather than a copy of its own, so a word "
          "added there is a word the reviewer owes the day it lands: %r"
          % (_rv["schema"],),
          sorted(_rv["schema"]) == sorted(
              json.loads(_product_doc(M.RED_FIRST_SCHEMA))["$defs"]
              [M.RED_FIRST_DEF]["properties"]["status"]["enum"]))

    _RV_SCHEMA = json.dumps({"$defs": {"redFirst": {"properties": {
        "status": {"enum": ["proved", "could-not-prove", "not-attempted"]},
        "basis": {"type": "string"}}}}})
    _RV_REV_OK = ('## Return format\n\n{"intent": {"redFirst": '
                  '"proved|not-proved|could-not-prove|not-attempted"}}\n')

    def _rv_tree(reviewer, schema=_RV_SCHEMA):
        tmp = tempfile.mkdtemp(prefix="qg-rv-")
        _write(tmp, M.PLUGIN_REL + "/" + M.RED_FIRST_REVIEWER_BRIEF, reviewer)
        if schema is not None:
            _write(tmp, M.PLUGIN_REL + "/" + M.RED_FIRST_SCHEMA, schema)
        return tmp

    _rv_cases = (
        ("allow", _RV_REV_OK, _RV_SCHEMA),
        ("rev-alien", _RV_REV_OK.replace("not-attempted", "not-applicable"),
         _RV_SCHEMA),
        ("stale-decl", _RV_REV_OK.replace("not-proved|", ""), _RV_SCHEMA),
        ("twice", _RV_REV_OK + _RV_REV_OK, _RV_SCHEMA),
        ("no-schema", _RV_REV_OK, None),
        ("prose-retired",
         _RV_REV_OK + "\nIn phase mode `redFirst` is `not-applicable`.\n",
         _RV_SCHEMA),
    )
    _rv_out = {}
    for _name, _re, _sc in _rv_cases:
        _tmp_rv = _rv_tree(_re, _sc)
        try:
            _rv_out[_name] = M.red_first_vocabulary_drift(_tmp_rv)
        finally:
            shutil.rmtree(_tmp_rv, ignore_errors=True)
    # THE ALLOW CASE: it is what fails when the lint is widened into refusing the
    # declared reviewer-only grade, which is the direction that gets it deleted.
    check("rv3 THE ALLOW CASE: a reviewer offering the schema's words plus the "
          "declared reviewer-only grade is quiet: %r" % (_rv_out["allow"]["problems"],),
          _rv_out["allow"]["problems"] == [])
    check("rv4 a reviewer grade the schema rejects and nothing declares "
          "reviewer-only is reported BY WORD - the shipped defect, "
          "`not-applicable` standing where `not-attempted` belongs: %r"
          % (_rv_out["rev-alien"]["problems"],),
          len(_rv_out["rev-alien"]["problems"]) == 3
          and any("'not-applicable'" in p
                  for p in _rv_out["rev-alien"]["problems"])
          and any("'not-attempted'" in p
                  for p in _rv_out["rev-alien"]["problems"]))
    check("rv6 a reviewer-only declaration the reviewer no longer uses is "
          "reported - a declaration nothing reads is an exemption waiting to "
          "admit the next alien word: %r" % (_rv_out["stale-decl"]["problems"],),
          len(_rv_out["stale-decl"]["problems"]) == 1
          and "'not-proved'" in _rv_out["stale-decl"]["problems"][0])
    check("rv7 two declared return shapes in one brief is reported rather than "
          "the first being read - counted, not found, because which one a reader "
          "honours is the question: %r" % (_rv_out["twice"]["problems"],),
          len(_rv_out["twice"]["problems"]) == 1
          and "2" in _rv_out["twice"]["problems"][0])
    check("rv8 a schema the lint cannot READ is a problem and not a skip: with no "
          "enum every brief would compare clean against nothing: %r"
          % (_rv_out["no-schema"]["problems"],),
          len(_rv_out["no-schema"]["problems"]) == 1
          and "unreadable" in _rv_out["no-schema"]["problems"][0])

    check("rv12 a RETIRED word in a brief's PROSE is reported too - the return "
          "shapes were the only thing read, so the phase-mode sentence could "
          "revert to `not-applicable` and nothing would fail: %r"
          % (_rv_out["prose-retired"]["problems"],),
          len(_rv_out["prose-retired"]["problems"]) == 1
          and "not-applicable" in _rv_out["prose-retired"]["problems"][0])
    check("rv13 ...and the lint's source states no measurement it cannot "
          "re-derive: the retired words are a named tuple, not a sentence about "
          "what a narrowing would have cost",
          "no narrowing measured over this tree" not in _tool_src_refs()
          and "not-applicable" in M.RED_FIRST_RETIRED)
    _rv_rev_text = _squash(_product_doc("agents/audit-reviewer.md"))
    check("rv14 the reviewer's echo rule for `proved` accepts the helper's own "
          "`--introduces` basis, which carries no assertion tally - a rule that "
          "demanded one refused the block the sanctioned helper prints",
          "`--introduces` basis" in _rv_rev_text
          and "a second run with the working tree's implementation" in _rv_rev_text)
    _rv_rev = _squash(_product_doc("agents/audit-reviewer.md"))
    _rv_ref = _squash(_product_doc("reference/execute-task.md"))
    _rv_ptr = dict((rel, ("stamp-verification.py red" in text,
                          "red_first_vocabulary_drift()" in text))
                   for rel, text in (("reviewer", _rv_rev),
                                     ("execute-task", _rv_ref)))
    check("rv9 both documents point at the sanctioned red-first helper and "
          "name the lint that holds the vocabulary, in the rule's own text rather "
          "than in a note beside it: %r" % (_rv_ptr,),
          all(a and b for a, b in _rv_ptr.values()))
    _rv_undo = [rel for rel, text in (("execute-task", _rv_ref),)
                if "undoing the fix for as long" in text
                or "temporarily undoes the fix" in text]
    check("rv10 no brief still describes proving red as undoing the fix in the "
          "shared tree - the instruction a host refused beside a sibling's "
          "uncommitted work: %r" % (_rv_undo,),
          _rv_undo == [])
    _rv_compile = [rel for rel, text in (("reviewer", _rv_rev),
                                         ("execute-task", _rv_ref))
                   if not re.search(r"zero tests collected.{0,160}"
                                    r"introduces the symbol", text)]
    check("rv11 every document that grades a red says a compile or collection "
          "error is not one unless the task introduces the symbol - in ONE "
          "sentence, because the executor brief also says `zero tests "
          "collected` about the gate, and a document-wide pair of substrings "
          "would pass on that alone: %r"
          % (_rv_compile,),
          _rv_compile == [])

    # --- (cv) a classifier no-verdict is `could-not-run`, never a fail --
    # Claude Code's auto-mode permission classifier can refuse a tool call with
    # text saying it reached no verdict ('auto mode cannot determine the safety'
    # or 'gave no verdict', the wording seen in 2.1.2xx transcripts). The
    # pipeline used to read that refusal as a failed attempt; this pins the arm
    # that reads it as `could-not-run` instead, in both documents the rule is
    # addressed to.
    _cv_ref = _squash(_product_doc("reference/execute-task.md"))
    _cv_anchor = "classifier gave no verdict"
    check("cv1 execute-task.md carries BOTH classifier fragments, the exact "
          "wording the transcripts showed, so a reader can match the refusal "
          "text verbatim rather than guess at a paraphrase",
          "auto mode cannot determine the safety" in _cv_ref
          and "gave no verdict" in _cv_ref
          and _cv_anchor in _cv_ref)
    _cv_at = _cv_ref.find(_cv_anchor)
    _cv_next = _cv_ref.find("5. Manual gate items", _cv_at)
    _cv_arm = _cv_ref[_cv_at:_cv_next if _cv_next >= 0 else len(_cv_ref)]
    check("cv2 ...and the ARM records `could-not-run`, reverts the attempts "
          "increment and raises NO human action item - a missing interpreter "
          "is fixed before the next run, while the same classifier meets the "
          "same step again, which is what tells this arm apart from the "
          "infrastructure arm beside it: %r" % (_cv_arm,),
          "could-not-run" in _cv_arm
          and "revert the `attempts` increment from step 2" in _cv_arm
          and "no human action item" in _cv_arm
          and "human action item" not in
          _cv_arm.replace("no human action item", ""))
    # THE ALLOW TWIN: the infrastructure arm right beside it still raises its OWN
    # human action item - proving the isolation above reads the NEW arm and not
    # the whole step, which would hide a copy-paste that merged the two arms.
    check("cv3 THE ALLOW TWIN: the infrastructure arm this sits beside still "
          "STOPS with its own human action item, unchanged",
          "STOP with a human action item" in _cv_ref)

    _cv_orch = _squash(_product_doc("reference/orchestrator.md"))
    check("cv5 orchestrator.md's progress output carries the matching line, so "
          "a long-running phase reports the classifier's unavailability the "
          "same way it reports every other arm rather than going silent on it",
          "[NO-VERDICT]" in _cv_orch and "classifier gave no verdict" in _cv_orch
          and "no retry spent" in _cv_orch)

    # --- (rl) the runners red reads, named where its reader looks ---------------
    # "A run whose output carries no tally the helper reads" told an operator the
    # answer and not which runners the helper reads, so somebody who had just
    # fixed their dependencies learned nothing about whether their runner was one.
    # The list sits in the document and is DERIVED from red's tally table.
    # The live case compares against the table as IMPORTED, while the check reads
    # it by AST - two readings from two places, so the comparison can fail.
    import _runner_output                          # noqa: E402
    _rl = M.runner_list_drift()
    _rl_table = [name for name, _reader in _runner_output.TALLY_READERS]
    check("rl1 THE ALLOW CASE, on the shipped tree: the document names exactly "
          "the runners red's tally table holds, and the list the check read off "
          "the source is the one the module really carries: %r" % (_rl,),
          _rl["problems"] == [] and _rl["runners"] == _rl_table
          and len(_rl_table) > 1)

    # The sentence the shipped document carries names the maestro runner and still
    # names the runner beside it that was always there, so the list is read as a
    # whole and not for the one word.
    _rl_shipped_text, _rl_shipped_problem = M._plugin_doc(M.REPO_ROOT,
                                                          M.RUNNER_LIST_READER)
    _rl_shipped = M._named_runners(_rl_shipped_text or "")[0] or []
    check("rl6 the shipped document's runner list names `maestro` and still names "
          "`vitest`: %r" % (_rl_shipped,),
          _rl_shipped_problem is None
          and "maestro" in _rl_shipped and "vitest" in _rl_shipped)

    _rl_src = M.PLUGIN_REL + "/" + "/".join(M.RUNNER_LIST_SOURCE)
    _rl_table_src = ('TALLY_READERS = (("house", _a), ("pytest", _b),\n'
                     '                 ("vitest", _c))\n')

    def _rl_doc(names):
        return ("Some rule before it. %s %s. Then a sentence naming `other`.\n"
                % (M.RUNNER_LIST_TRIGGER,
                   ", ".join("`%s`" % (n,) for n in names)))

    _tmp_rl = tempfile.mkdtemp(prefix="qg-rl-")
    try:
        _write(_tmp_rl, _rl_src, _rl_table_src)
        _write(_tmp_rl, _FX_REFERENCE + "execute-task.md",
               _rl_doc(["house", "pytest", "nose"]))
        _d = M.runner_list_drift(_tmp_rl)
        check("rl2 THE DENY CASE: a document naming a runner the table does not "
              "hold, and omitting one it holds, is reported BY DOCUMENT AND "
              "RUNNER: %r" % (_d,),
              _d["runners"] == ["house", "pytest", "vitest"]
              and _d["problems"] == [
                  "%s: names the runner 'nose', which red's tally table does "
                  "not hold" % (M.RUNNER_LIST_READER,),
                  "%s: omits the runner 'vitest', which red's tally table "
                  "holds" % (M.RUNNER_LIST_READER,)])
        _write(_tmp_rl, _FX_REFERENCE + "execute-task.md",
               _rl_doc(["vitest", "house", "pytest"]))
        _d = M.runner_list_drift(_tmp_rl)
        # The twin of rl2, there for the mutation that reports every document:
        # the same table, the same order-free list, and nothing to say. The word
        # after the sentence (`other`) is outside the list and must stay outside.
        check("rl3 THE ALLOW TWIN: the document naming exactly the table's "
              "runners, in any order, owes nothing, and a backticked word after "
              "the sentence ends is not read as a runner: %r" % (_d,),
              _d["problems"] == [])
        _write(_tmp_rl, _FX_REFERENCE + "execute-task.md",
               "The helper reads some runners.\n")
        _d = M.runner_list_drift(_tmp_rl)
        check("rl4 a document that names no runner list at all is a finding, "
              "never a clean sheet over a sentence that is not there: %r" % (_d,),
              len(_d["problems"]) == 1
              and _d["problems"][0].startswith(M.RUNNER_LIST_READER + ":"))
        _write(_tmp_rl, _rl_src, "TALLY_READERS = build_readers()\n")
        _write(_tmp_rl, _FX_REFERENCE + "execute-task.md",
               _rl_doc(["house", "pytest", "vitest"]))
        _d = M.runner_list_drift(_tmp_rl)
        check("rl5 a table the check cannot read as literals is a finding and "
              "the documents are not graded against an empty list: %r" % (_d,),
              _d["runners"] == [] and len(_d["problems"]) == 1
              and "TALLY_READERS" in _d["problems"][0])
    finally:
        shutil.rmtree(_tmp_rl, ignore_errors=True)

    # --- the phase verbs: two spellings, one writer ----------------------------
    # WHY HERE. `tools/affected.py` routes an edit under `plugins/audit/commands/`
    # to this suite and to `test__deps.py`, and to nothing else. A pin on a command
    # document parked beside its script's own suite would therefore not run on the
    # change that breaks it, and this suite already owns the README-versus-command
    # relation above.
    #
    # THE RULE THESE HOLD. A verb that mutates a PHASE is spelled under
    # `/audit:phase`. `/audit:task priority` and `/audit:task cancel <phaseId>`
    # still work and are documented as the legacy spellings - `commands/migrate.md`
    # is the shape being copied - and neither command file carries a second copy of
    # the other's procedure. The defect: `phase.priority` is the field the schema
    # has and `task.priority` is a field it does not, so a command named `task`
    # taking a phase id taught the command list the opposite of the truth.
    _PH = _product_doc("commands/phase.md")
    _TK = _product_doc("commands/task.md")
    _PRD = _product_doc("README.md")
    _SP_BASE = "set-priority.py"
    _AT_BASE = "audit-task.py"

    _ph_hint = _frontmatter(_PH, "argument-hint")
    _ph_alts = [a.strip() for a in _ph_hint.split("|")]
    _ph_verbs = sorted(set(a.split()[0] for a in _ph_alts[1:] if a.split()))
    check("pv1 /audit:phase's argument-hint still opens with the BARE run form: a "
          "first alternative beginning with a word would mean running a phase now "
          "needs a verb, which is the one thing adding subcommands must not "
          "change: %r" % (_ph_alts[:1],),
          len(_ph_alts) >= 2 and _ph_alts[0].startswith("<phaseId>")
          and "--dry-run" in _ph_alts[0])
    # The pair for pv1. A reserved token spelled `<something>` could not be told
    # from a phase id by any rule at all, which is the failure mode of dispatching
    # on a first token.
    check("pv1b ...and every later alternative opens with a literal lowercase "
          "word, never a placeholder: %r" % (_ph_verbs,),
          _ph_verbs != [] and all(re.match(r"^[a-z]+$", w) for w in _ph_verbs))

    _ph_dispatch = _md_section(_PH, "## 0.")
    check("pv2 the dispatch section names every reserved token the hint declares, "
          "and the set is DERIVED from the hint rather than typed a second time - "
          "two lists of reserved words is how one of them stops being reserved: "
          "%r" % (_ph_verbs,),
          _ph_verbs != []
          and all(("`%s`" % w) in _ph_dispatch for w in _ph_verbs))
    # COUNTED BOTH WAYS, which presence cannot do: a verb advertised in the hint
    # with no section is unreachable, and a section no hint declares is a verb
    # nobody can find. Duplicate headings are rejected too, since `set()` on the
    # left would otherwise hide a second copy of one on the right.
    _ph_subs = re.findall(r"^## Subcommand: `([a-z]+)", _PH, re.M)
    # The emptiness guard is not decoration: two empty lists compare equal, so a
    # document this stopped being able to read would satisfy the comparison while
    # checking nothing at all - and it did, on the first run of this block.
    check("pv3 one section per reserved token, counted from both documents' own "
          "words: hint %r vs headings %r" % (_ph_verbs, _ph_subs),
          _ph_subs != [] and _ph_verbs == sorted(_ph_subs)
          and len(_ph_subs) == len(set(_ph_subs)))

    check("pv4 the priority procedure sits in ONE command file - /audit:phase "
          "names the writer, /audit:task names it not at all (%d vs %d). Two "
          "command files with two copies of one invocation is what "
          "`commands/propose.md` states the rule against."
          % (_PH.count(_SP_BASE), _TK.count(_SP_BASE)),
          _PH.count(_SP_BASE) > 0 and _TK.count(_SP_BASE) == 0)

    # THE SAME ARGUMENTS, and read off the writer's own parser rather than a list
    # kept here. A flag documented on the command side only is the half that
    # silently does nothing, which is exactly what a second spelling risks.
    _sp_src = ""
    try:
        with open(os.path.join(M.REPO_ROOT,
                               M.PLUGIN_REL.replace("/", os.sep),
                               "scripts", "manifest", _SP_BASE),
                  "r", encoding="utf-8") as _fh:
            _sp_src = _fh.read()
    except (OSError, UnicodeDecodeError):
        _sp_src = ""
    _sp_flags = set(re.findall(r'add_argument\(\s*"(--[a-z][a-z-]*)"', _sp_src))
    _ph_pri = _md_section(_PH, "## Subcommand: `priority")
    _pri_flags = set(re.findall(r"--[a-z][a-z-]*", _ph_pri))
    _pri_unknown = sorted(_pri_flags - _sp_flags)
    check("pv5 every flag the new spelling documents is one the writer's parser "
          "declares - both spellings must reach the script with the same "
          "arguments: unknown %r, parser %r"
          % (_pri_unknown, sorted(_sp_flags)),
          _sp_flags != set() and _pri_flags != set() and _pri_unknown == [])

    _tk_pri = _md_section(_TK, "## Subcommand: `priority")
    check("pv6 the legacy spelling is documented AS legacy and hands the reader "
          "the new one: `commands/migrate.md`'s shape, applied to a subcommand",
          "legacy" in _tk_pri.lower()
          and _tk_pri.count("/audit:phase priority") > 0)
    # THE SECOND DIRECTION, and it looks vacuous on purpose. The wrong fix here is
    # not "the alias stops working" but "the alias nags": a warning on a spelling
    # that still works teaches people to skip warnings, which is how a real refusal
    # gets missed later. `commands/migrate.md` emits none either.
    check("pv7 ...and it does not nag - the alias runs, says the new name once and "
          "gets on with it",
          _tk_pri != ""
          and _tk_pri.lower().count("warn") == 0
          and _tk_pri.lower().count("deprecat") == 0)

    _ph_run = _md_section(_PH, "## Run a phase")
    _ph_steps = re.findall(r"^\d+\. ", _ph_run, re.M)
    check("pv8 the bare run form is untouched: its numbered steps, its dry-run "
          "branch, the branch resolver and the sign-off are all still in it "
          "(steps found: %r)" % (_ph_steps,),
          len(_ph_steps) == 5 and "--dry-run" in _ph_run
          and "resolve-branch.py" in _ph_run and "Phase sign-off" in _ph_run)
    # The pair for pv8, and the one that fails if a verb leaks downward: a run
    # procedure naming either writer would mean `/audit:phase P2` could mutate the
    # plan before executing anything in it.
    check("pv9 ...and the run procedure names neither writer",
          _ph_run != "" and _ph_run.count(_SP_BASE) == 0
          and _ph_run.count(_AT_BASE) == 0)

    _ph_cancel = _md_section(_PH, "## Subcommand: `cancel")
    _tk_cancel = _md_section(_TK, "## Subcommand: `cancel")
    check("pv10 cancellation is described once, in the file that owns its writer: "
          "the phase spelling routes to `commands/task.md` and restates nothing "
          "of what the script writes, which the task spelling still carries",
          _ph_cancel.count("commands/task.md") > 0
          and _ph_cancel.count("outcome.descriptive") == 0
          and _tk_cancel.count("outcome.descriptive") > 0)
    check("pv11 ...and the phase spelling REFUSES a task id, naming the spelling "
          "that takes one - a command called `phase` mutating a task is the same "
          "noun/verb mismatch this change removes. The needle is the TASK-ID form: "
          "the section names the other spelling twice, once for each id shape, so "
          "a bare `/audit:task cancel` cannot tell the narrowing from the legacy "
          "note beneath it",
          _ph_cancel.count("/audit:task cancel <taskId>") == 1
          and "refuse" in _ph_cancel.lower())

    # The args cell is read with `_CMD_ROW`, the module's own rule for where a cell
    # ends, rather than a second regex here - `cf3` is the case that exists because
    # the naive reading truncated half these cells at an escaped pipe.
    _prd_args = dict((m.group(1), m.group(2)) for m in M._CMD_ROW.finditer(_PRD))

    def _cell_verbs(cell):
        """The verbs a README args cell declares, parsed the way the command's own
        `argument-hint` is parsed - so the two are compared as SETS. Asking whether
        a word appears somewhere in the row instead passes on a row that merely
        mentions the verb while declaring something else."""
        alts = [a.strip().strip("`").strip() for a in cell.split("\\|")]
        return sorted(set(a.split()[0] for a in alts[1:] if a.split()))

    check("pv12 the README's `/audit:phase` row DECLARES the same verbs the command "
          "does - the command table is where a reader learns a PHASE is the thing "
          "with a priority, which is the reading the old spelling inverted: row %r "
          "vs hint %r" % (_cell_verbs(_prd_args.get("phase", "")), _ph_verbs),
          _ph_verbs != [] and _cell_verbs(_prd_args.get("phase", "")) == _ph_verbs)
    _PRI_POINTER = "`/audit:phase priority <phaseId> <tier\\|--clear>`"

    def _row_text(doc, command):
        """One command's README table row: its `| `/audit:<command>` |` line and
        the continuation lines up to the next table row, so a pointer elsewhere in
        the document is not read as the row's own."""
        out, taking = [], False
        for line in doc.split("\n"):
            if line.startswith("| `/audit:"):
                if taking:
                    break
                taking = line.startswith("| `/audit:%s` |" % command)
            if taking:
                out.append(line)
        return "\n".join(out)

    _tk_row = _row_text(_PRD, "task")
    check("pv13 ...and the `/audit:task` row sends new work to the phase spelling "
          "instead of teaching the old one - read over that row, not the whole "
          "README (row of %d chars)" % (len(_tk_row),),
          _tk_row != "" and _tk_row.count(_PRI_POINTER) > 0)
    # The mutation pv13 is there for, in both directions at once: the pointer is
    # taken out of the row and put back at the end of the document, where a count
    # over the whole README still finds it. The row-scoped read must go red, and
    # the unchanged document must stay green.
    _moved = (_PRD.replace(_tk_row, _tk_row.replace(_PRI_POINTER, "")) + "\n"
              + _PRI_POINTER + "\n")
    check("pv13b removing the pointer from the `/audit:task` row turns pv13 red even "
          "while the README still spells it elsewhere",
          _tk_row.count(_PRI_POINTER) > 0 and _moved.count(_PRI_POINTER) > 0
          and _row_text(_moved, "task").count(_PRI_POINTER) == 0)

    # --- the hint is the only view a caller gets of the interface --------
    # Measured live: an operator holding a whole task specification - files, gate,
    # risk, tests-mode, description - asked whether to paste it as the command,
    # because the hint advertised `--phase` and nothing else while the script took
    # eleven write flags for `add`. Five tasks were about to be created through
    # rounds of `AskUserQuestion` each, and every question that did not need
    # asking is another chance to PARAPHRASE a value the caller had already
    # decided - the same paraphrase risk fixed above for `--reason`.
    #
    # DERIVED FROM THE SCRIPT'S OWN USAGE BLOCK, never a list kept here - `pv5`'s
    # rule, applied per verb. The flags common to EVERY verb are the global ones
    # by construction, so nothing has to be declared global by hand and a new
    # global does not have to be added in two places.
    _at_src = ""
    _at_path = os.path.join(M.REPO_ROOT, M.PLUGIN_REL.replace("/", os.sep),
                            "scripts", "manifest", _AT_BASE)
    try:
        with open(_at_path, "r", encoding="utf-8") as _fh:
            _at_src = _fh.read()
    except (OSError, UnicodeDecodeError):
        _at_src = ""
    _at_parser = set(re.findall(r'add_argument\(\s*"(--[a-z][a-z-]*)"', _at_src))

    def _usage_flags(src):
        """`(per_verb, common)` off `audit-task.py`'s own `Usage:` block. A line
        opening with the script name and a WORD starts a verb; a continuation line
        keeps it; `--selftest` opens with neither and ends attribution, which is
        what keeps the prose under the block out of every verb's set."""
        block = src.split("Usage:", 1)[-1].split("Exit codes:", 1)[0]
        per, verb = {}, None
        for line in block.splitlines():
            head = line.strip().split()
            if head[:1] == [_AT_BASE]:
                verb = head[1] if len(head) > 1 and head[1][:1].isalpha() else None
            if verb:
                per.setdefault(verb, set()).update(
                    re.findall(r"--[a-z][a-z-]*", line))
        common = set.intersection(*per.values()) if per else set()
        return dict((v, f - common) for v, f in per.items()), common

    _at_usage, _at_common = _usage_flags(_at_src)
    _tk_hint = _frontmatter(_TK, "argument-hint")
    _tk_alts = [a.strip() for a in _tk_hint.split("|")]
    _tk_verbs = [a.split()[0] for a in _tk_alts if a.split()]
    _tk_flags = dict((a.split()[0], set(re.findall(r"--[a-z][a-z-]*", a)))
                     for a in _tk_alts if a.split())

    # THE HINTS OF BOTH DOCS, because the verb where this class recurred a
    # third time lives in the other one. `_tk_flags` is `commands/task.md`'s, and
    # `pf1` skipped any verb absent from it -- so `add-phase` was outside the check
    # that exists BECAUSE of `scope` and `add`. Measured: a row added
    # to `_AT_WRITERS` for it stayed green with the flag's read DELETED, which is a
    # check asserting nothing.
    #
    # `phase.md` spells the command verb `add` while the script spells it
    # `add-phase`, so the two names are mapped rather than assumed equal - and the
    # map is here, once, instead of a second table.
    # DERIVED FROM `_ph_alts`, which `pv1`/`pv1b` above already parsed and
    # guarded. The first draft re-read the frontmatter here, which is one
    # document parsed twice in one function -- two sources for one fact, and the
    # copy would have been the one to rot.
    _ph_flags = dict((a.split()[0], set(re.findall(r"--[a-z][a-z-]*", a)))
                     for a in _ph_alts if a.split())
    _SCRIPT_VERB = {"add-phase": ("phase", "add")}

    check("tk1 every alternative in /audit:task's hint opens with a literal "
          "lowercase verb - the parse below splits on the bar, so an enumerated "
          "VALUE written with one (`--tests-mode tdd|regression`) would turn half "
          "a flag list into a verb nobody can run and read as compliance: %r"
          % (_tk_verbs,),
          _tk_verbs != []
          and all(re.match(r"^[a-z]+(-[a-z]+)*$", v) for v in _tk_verbs))
    # BOTH COMMAND DOCS, because reading one of them was the defect twice.
    # `tk2` compared `commands/task.md` against the usage block and nothing
    # compared `commands/phase.md`, so that hint advertised three flags for `add`
    # against a usage block naming eight - the same class of drift surviving in
    # the document the earlier fix did not touch. `phase.md` spells the verb `add` while the
    # script spells it `add-phase`, so the two are MAPPED, in the same one place
    # `pf1` maps them.
    _tk_all = dict(_tk_flags)
    for _tkv in sorted(_SCRIPT_VERB):
        _tkcmd = _SCRIPT_VERB[_tkv][1]
        if _ph_flags.get(_tkcmd):
            _tk_all[_tkv] = _ph_flags[_tkcmd]
    _tk_shared = sorted(set(_tk_all) & set(_at_usage))
    _tk_off = dict((v, (sorted(_tk_all[v]), sorted(_at_usage[v])))
                   for v in _tk_shared if _tk_all[v] != _at_usage[v])
    check("tk2 for every verb both the hint and the writer's usage block name, "
          "the flags are the SAME SET - equality rather than a subset, because "
          "the fault ran in one direction (a hint advertising `--phase` against a "
          "verb taking eleven) and a flag the script later drops would rot in the "
          "other. Read over BOTH command docs, so a phase verb is not outside "
          "the check that exists for a task verb: %r" % (_tk_off,),
          _tk_shared != [] and _tk_off == {}
          # The vacuity half OF THE WIDENING, which the count below cannot give:
          # if the verb map stopped resolving, the loop above would silently
          # compare `task.md` alone and this line would read exactly as it does.
          and all(v in _tk_shared for v in _SCRIPT_VERB))
    # THE VACUITY GUARD, and it is not decoration: `_tk_off == {}` is also what an
    # intersection that had gone EMPTY returns, which is how a renamed verb on
    # either side would leave this line green over nothing.
    check("tk3 ...and the intersection is the script verbs the two docs name - "
          "`move` among them now that it is a script call rather than an Edit "
          "procedure - enumerated, so a rename on either side is a finding "
          "rather than a silent skip: %r"
          % ((_tk_shared, sorted(_tk_flags)),),
          _tk_shared == ["add", "add-phase", "amend", "area", "block", "build-command",
                         "cancel", "couple", "default-skills", "done", "hold", "move", "mute", "note",
                         "reindex", "release", "reopen", "scope", "set-model",
                         "start", "trail-since", "unblock", "uncouple",
                         "unmute"]
          and "move" in _tk_flags and "move" in _at_usage)
    # `_tk_all`, not `_tk_flags`: the latter has no row for a verb that came from
    # the other document, and indexing it here raised `KeyError` the first time
    # the widening ran - which is worth a comment because the traceback pointed
    # at this line and the cause was six lines up.
    _tk_unknown = sorted(set(f for v in _tk_shared for f in _tk_all[v])
                         - _at_parser)
    check("tk4 every flag the hint declares for a SCRIPT verb is one argparse "
          "defines - a hint is typed by hand, and a flag the parser does not "
          "know is a command the operator types and gets a usage error for: "
          "unknown %r" % (_tk_unknown,),
          _at_parser != set() and _tk_unknown == [])
    _tk_desc = _frontmatter(_TK, "description")
    check("tk5 the frontmatter no longer calls `add` interactive - the dialogue is "
          "the FALLBACK for arguments the caller did not supply, not the verb's "
          "nature, and a description that says otherwise is what stopped a caller "
          "from passing values it had already decided: %r" % (_tk_desc[:120],),
          _tk_desc != "" and "(interactive)" not in _tk_desc
          and "flag" in _tk_desc)
    # THE SECOND DIRECTION for tk5. The wrong over-correction is to delete the
    # dialogue: the command must still ask for what the caller left out, and a
    # document that dropped that would satisfy the line above.
    # THE SECOND DIRECTION for tk5, and it is looked for in the `add` SECTION
    # rather than in the file: the intro carries its own copy of the phrase, so a
    # document that deleted the instruction from the procedure would still satisfy
    # a presence check over the whole text. It did, on the first red-first run.
    _tk_add = _md_section(_TK, "## Subcommand: `add")
    check("tk6 ...and the PROCEDURE still says it asks only for what is missing - "
          "the wrong over-correction is to delete the dialogue rather than demote "
          "it, and a caller who supplies nothing must still be asked",
          "ask only for what's missing" in _tk_add
          and "the dialogue is the fallback" in _TK.lower())

    # --- a flag ADVERTISED for a verb the verb never reads --------
    # `tk4` above proves every advertised flag is one argparse defines, and that is
    # not the same question. Every flag on this parser is GLOBAL, so argparse
    # accepts `add --gate-clear` and `scope --gate-clear` alike whether or not the
    # verb's own writer looks at it - which is how the same defect shipped twice:
    # `scope --gate-clear` exited 0 and left the gate where it was, and
    # `add --gate-clear` reported success and wrote the phase's testGate.
    # Both were found by RUNNING the command, and nothing in the tree could see
    # them. A whole-file search for `args.gate_clear` would not have: the string was
    # in the file, in the other verb.
    #
    # WHICH FUNCTIONS WRITE FOR A VERB IS NOT STATED HERE, and it used to be.
    # A verb's flags are read across its door, the body under the lock and the
    # payload builders, and this file kept that map by hand - one tuple of
    # function names per verb. It cost twice, and both costs are the same cost:
    # one row was incomplete, so this check went quiet over the gap instead of
    # reporting one; another was added for a verb and stayed green with that
    # verb's read of the flag DELETED. A table maintained by hand asserts
    # whatever its last editor remembered.
    #
    # THE ANSWER IS THE SCRIPT'S OWN, AND IT IS DERIVED FROM THE DISPATCH.
    # `audit-task.py` publishes `VERB_FLAGS` / `UNIVERSAL_FLAGS` because its own
    # stray-flag refusal reads them, `readers_of()` is the accessor, and
    # `test_audit_task.py`'s `vf` group grades that table against the real
    # dispatch: it walks the module's call graph from `main`'s `doors` map and
    # requires EQUALITY, so a flag a verb stopped reading is red there and a
    # function renamed inside the closure is red there too. Asking the module is
    # therefore asking the dispatch, one proof away - and a verb added tomorrow
    # is inside this check by existing, which is the half a tuple of names could
    # never have.
    _at_mod = _loader.load_script(_AT_BASE, modname="audit_task_for_refs")

    def _at_dests(src):
        """`{flag: dest}` off the parser - argparse's own rule, plus the explicit
        `dest=` where the file spells one."""
        out = {}
        for flag, dest in re.findall(
                r'add_argument\(\s*"(--[a-z][a-z-]*)"(?:,\s*dest="([a-z_]+)")?',
                src):
            out[flag] = dest or flag[2:].replace("-", "_")
        return out

    _at_dest = _at_dests(_at_src)
    # Every (verb, flag) pair the two hints advertise, asked of the verb's own
    # read set. `_tk_all` is already both documents keyed by SCRIPT verb - `tk2`
    # built it - so the `add`/`add-phase` spelling is mapped in the one place it
    # was mapped before, and not a second time here.
    _pf_unread, _pf_pairs = [], []
    for _pfv in sorted(_at_mod.VERB_FLAGS):
        for _pff in sorted(_tk_all.get(_pfv) or ()):
            _pfd = _at_dest.get(_pff)
            if not _pfd:
                continue
            _pf_pairs.append((_pfv, _pff))
            if _pfv not in _at_mod.readers_of(_pfd):
                _pf_unread.append((_pfv, _pff))
    # WHAT IT CANNOT SEE, measured by mutation rather than reasoned about: a dest
    # named in the verb's REFUSAL and then never applied still satisfies this, and
    # deleting the write while leaving the guard was tried and left it green. It
    # catches the shape both faults actually had - a dest absent from the verb
    # entirely - and the cases in `test_audit_task.py` are what cover the other.
    check("pf1 every flag the hint advertises FOR A VERB is one that verb's own "
          "writer reads - the parser is global, so argparse accepts a flag the "
          "verb ignores and reports success without it, a defect that has shipped "
          "twice this way and is invisible to a whole-file search for the dest: "
          "unread %r" % (_pf_unread,),
          _pf_unread == [])
    # THE VACUITY GUARD, and it is the half that matters: an empty flag set, a
    # `dest` map that failed to parse, or a hint whose verbs stopped matching the
    # script's all make the loop above green over nothing.
    _pf_checked = sorted(set(f for _v, f in _pf_pairs))
    _pf_verbs = sorted(set(v for v, _f in _pf_pairs))
    # THE MODULE ASKED IS THE FILE PARSED. `_at_dest` comes off the text read at
    # the top of this group and the read set comes off an imported module, so a
    # second copy of `audit-task.py` anywhere under `scripts/` would let the two
    # halves answer about different files. `_loader.script_path` refuses a
    # duplicate basename outright; this is the same refusal held where the two
    # readings meet.
    _pf_same = ""
    try:
        with open(_at_mod.__file__, "r", encoding="utf-8") as _fh:
            _pf_same = _fh.read()
    except (OSError, UnicodeDecodeError, AttributeError, TypeError):
        _pf_same = ""
    # --- the plugin's own prescribed `tests.add` entries -------------------
    # THE RULE REACHED THIS PLUGIN'S OWN WORKFLOW AND THE CORPUS COULD NOT SEE IT.
    # `_manifest_phases` warns when a live `tdd` task's `tests.add` entry names no
    # file, and it was measured against the manifests this repository SHIPS - where
    # every entry it reaches is an exempt settled task. What it was not measured
    # against is the entries the COMMANDS generate: `commands/bug.md` prescribed the
    # literal `"repro test that FAILS on current code: <expected> vs <actual>"`, so
    # every `/audit:bug fix` task the plugin's own prose produced drew the warning.
    # `commands/init.md` and `agents/audit-explorer.md` had the same shape through
    # the explorer's free-prose `suggestedTests`. A rule measured only against a
    # corpus is measured against half of its input.
    #
    # THE LEADING TOKEN IS WHAT IS GRADED, not the whole template: a prescription is
    # a template, `<testFile>` is a placeholder the caller substitutes, and no
    # placeholder parses as a path. What CAN be graded is that the part before the
    # first `: ` is one token - a path or a placeholder standing in for one - rather
    # than the sentence that used to sit there.
    _ta_ex = re.compile(r'add: \[\s*"([^"]+)"')
    _ta_docs = ("commands/bug.md", "commands/init.md", "commands/task.md",
                "commands/phase.md", "commands/run.md", "commands/propose.md",
                "reference/manifest-conventions.md",
                "reference/orchestrator.md", "agents/audit-explorer.md")
    _ta_found, _ta_prose = [], []
    for _tarel in _ta_docs:
        for _taentry in _ta_ex.findall(_product_doc(_tarel)):
            _ta_found.append((_tarel, _taentry))
            _talead = _taentry.split(":", 1)[0]
            if ":" not in _taentry or " " in _talead.strip():
                _ta_prose.append((_tarel, _taentry[:60]))
    check("ta1 every `tests.add` entry the plugin's own docs PRESCRIBE leads with "
          "one token before the colon - a path, or a placeholder standing in for "
          "one - and never a sentence. `commands/bug.md` prescribed a whole clause "
          "there, so every fix task /audit:bug materialized drew the deprecation "
          "the plugin itself ships: %r" % (_ta_prose,),
          _ta_prose == [])
    check("ta1b ...over prescriptions it actually FOUND, since an empty sweep "
          "satisfies the line above while reading nothing - and `bug.md` is named "
          "because that is the one the review caught: %r" % (_ta_found,),
          _ta_found != []
          and any(rel == "commands/bug.md" for rel, _e in _ta_found))
    # AND THE INSTRUCTION, not only the example. The three docs that hand a model
    # `tests.add` values have to SAY the leading path is load-bearing, or the next
    # author writes prose again and the example alone will not stop them.
    _ta_told = dict(
        (rel, ("fileIndex" in _product_doc(rel)
               and ("<path>: <what it asserts>" in _product_doc(rel)
                    or "<testFile>: " in _product_doc(rel))))
        for rel in ("commands/bug.md", "commands/init.md",
                    "agents/audit-explorer.md"))
    check("ta2 ...and each of the three docs that hands a model `tests.add` values "
          "SAYS why the leading path matters, naming `fileIndex` - the example is "
          "what a careful reader copies and the reason is what stops the next one "
          "inventing prose: %r" % (_ta_told,),
          all(_ta_told.values()))

    check("pf2 ...over a flag set, a dest map and a set of VERBS that all really "
          "resolved, against the same file the usage block was parsed out of - a "
          "hint whose verb spellings drifted, an unparsed dest map or a second "
          "copy of the script would each leave pf1 green over nothing at all: %r"
          % ((_pf_verbs, _pf_checked),),
          _pf_checked != [] and "--gate-clear" in _pf_checked
          and _pf_verbs == ["add", "add-phase", "amend", "area", "block", "build-command",
                            "cancel", "couple", "default-skills", "done", "hold", "move", "mute",
                            "note", "release", "reopen", "scope", "set-model",
                            "start", "trail-since", "unblock", "uncouple",
                            "unmute"]
          and _pf_same != "" and _pf_same == _at_src
          and _at_dest.get("--gate-clear") == "gate_clear"
          and _at_dest.get("--blocked-by") == "blocked_by")
    # THE ALLOW CASE FOR pf1, and it is the direction a derivation fails in: pf1
    # reports a pair only when the verb is NOT among the flag's readers, so a
    # read set that over-claims - one that answered with every verb, or with the
    # parser as a whole - turns pf1 silent while leaving it green. This asks the
    # accessor for a flag one verb reads and its neighbour does not, for a
    # universal one that every verb really does read, and for a dest nothing
    # declares; widen `readers_of` and this goes red while pf1 says nothing.
    check("pf3 ALLOW: the read set is PER VERB - a flag `add` reads is not "
          "claimed for `add-phase`, a universal flag is claimed for all of them, "
          "and a dest no verb declares is claimed by none: %r"
          % ((_at_mod.readers_of("risk"), _at_mod.readers_of("as_json"),
              _at_mod.readers_of("nonesuch")),),
          _at_mod.readers_of("risk") == ["add", "amend", "scope"]
          and _at_mod.readers_of("outcome") == ["add-phase", "retarget"]
          and _at_mod.readers_of("as_json") == sorted(_at_mod.VERB_FLAGS)
          and _at_mod.readers_of("nonesuch") == []
          and sorted(_at_mod.VERB_FLAGS) != ["add", "scope"])
    # --- the intent check: the reviewer is handed the CLAIM -----------------------
    # WHAT WAS WRONG. The reviewer received the diff, the phase's `desiredOutcome` and
    # a skill name - never what the TASK asked for, never what the executor CLAIMED it
    # had done. So it could grade the code and could not grade the code AGAINST the
    # claim, which is the one question a phase-wide sign-off diff can never answer: a
    # phase diff has no way back to the task that produced any given line, so a claim
    # is bindable to its task only while that task is the unit being reviewed.
    #
    # THE PINS COME IN PAIRS on purpose. Each rule is asked of the document that must
    # carry it AND of a document that legitimately must not, because the cheap way to
    # write any of these - a substring over the whole file - passes on both and
    # therefore says nothing about either. `iq2` and `iq8` are those allow cases and
    # they are what goes red when a pin here is widened.
    _REV = _product_doc("agents/audit-reviewer.md")
    _EXP = _product_doc("agents/audit-explorer.md")
    _ORC = _product_doc("reference/orchestrator.md")
    # `## Execute the task` and `## Phase sign-off` moved into their own files,
    # split off so a command that never runs a task or never signs a phase off
    # does not have to read the section it will not use.
    _EXECDOC = _product_doc("reference/execute-task.md")
    _PSODOC = _product_doc("reference/phase-signoff.md")
    _iq_asked = _question_lines(_REV, "description", "outcome")
    check("iq1 the reviewer's brief ASKS the intent question - one question naming "
          "both halves, what was asked (the task's description) and what was "
          "claimed (the executor's outcome). A brief carrying one of the two asks "
          "the half sign-off already covers: %r" % (_iq_asked,),
          _iq_asked != [])
    _iq_elsewhere = dict((rel, _question_lines(_product_doc(rel),
                                               "description", "outcome"))
                         for rel in ("agents/audit-explorer.md",))
    check("iq2 ...and the briefs that legitimately do NOT ask it stay quiet. The "
          "executor is HANDED a description and WRITES an outcome - it names both "
          "in ordinary prose and grades neither - and the explorer never sees a "
          "task at all. THE ALLOW CASE: weaken iq1's test to a document-wide "
          "substring and both of these go red while iq1 stays green: %r"
          % (_iq_elsewhere,),
          all(v == [] for v in _iq_elsewhere.values()))
    _iq_inputs = dict((tok, tok in _REV)
                      for tok in ("`description`", "`outcome`", "`desiredOutcome`",
                                  "`testsAdded`", "`redFirst`", "`intent.missing`"))
    check("iq3 ...and the brief NAMES every input it is handed, which is what lets "
          "a reviewer report the one it did not get instead of reviewing around "
          "the hole: %r" % (_iq_inputs,),
          all(_iq_inputs.values()))
    check("iq4 ...and says what a missing input costs, in the rule's own sentence: "
          "`cannot-tell`, never `matches`. A reviewer that defaults to agreement "
          "on an input it never received reports a check it did not make, which is "
          "the one answer worse than no answer",
          "`cannot-tell`, never `matches`" in _squash(_REV))
    _iq_red = _question_lines(_REV, "RED")
    _iq_words = dict((w, w in _REV) for w in ("`proved`", "`not-proved`",
                                              "`could-not-prove`",
                                              "`not-attempted`"))
    check("iq5 the brief asks the question this register records more than any "
          "other - was the test ever seen RED - as a QUESTION, and carries the "
          "executor's three words plus its own reviewer-only grade, so a reviewer "
          "READS the executor's word instead of re-deriving it: %r"
          % ((_iq_red, _iq_words),),
          _iq_red != [] and all(_iq_words.values())
          and "green run alone is `not-proved`" in _squash(_REV))
    _iq_keys = _return_top_keys(_REV)
    check("iq6 `intent` is a TOP-LEVEL key of the reviewer's return, a sibling of "
          "`findings` and not a field inside one. A discrepancy filed as a finding "
          "becomes a fix run editing code to match a description nobody checked; "
          "one left out of the return is simply lost - so the shape is what keeps "
          "the two classes apart - and `tasks`, the phase review's per-task "
          "entries, is a top-level key of its own after them, never folded "
          "into `intent`: %r" % (_iq_keys,),
          _iq_keys == ["findings", "preExisting", "intent", "verdict", "tasks"])
    check("iq6b ...and the brief SAYS that, where the reviewer reads it - a key "
          "order nobody explains is a key order the next author collapses",
          "`intent` is not a finding" in _squash(_REV))
    _iq_exec = _md_section(_EXECDOC, "## Execute the task")
    _iq_signoff = _md_section(_PSODOC, "## Phase sign-off")
    _iq_passed = dict((tok, tok in _iq_exec)
                      for tok in ('"audit:audit-reviewer"', "`mode: task`",
                                  "`task.description`", "`outcome`",
                                  "`testsAdded`", "`redFirst`"))
    check("iq7 the PER-TASK reviewer spawn hands over what the check needs - the "
          "reviewer agent, the task mode, the task's own description, the "
          "executor's returned outcome and its test evidence - and it is read out "
          "of the task section, not off the whole document: %r" % (_iq_passed,),
          all(_iq_passed.values()))
    # The needle is the FIELD NAME, and the sign-off section is a spawn instruction -
    # so naming the field there reads as passing it, whatever the sentence around it
    # meant. That is a real cost and the repair is a sentence away: say "task
    # description" in words if the section has to discuss one.
    check("iq8 ...while the SIGN-OFF spawn passes none of it and is right not to: "
          "there is no single task at sign-off, which is the whole reason the "
          "intent check is per task. THE ALLOW CASE: point iq7's reads at the "
          "whole document instead of at the section and this goes red while iq7 "
          "stays green: %r" % (("task.description" in _iq_signoff,
                                "`mode: phase`" in _iq_signoff),),
          "task.description" not in _iq_signoff and "`mode: phase`" in _iq_signoff)
    _iq_run = _md_section(_REV, "## What you may run")
    check("iq9 the brief bounds what the reviewer may RUN, in its own section: it "
          "may re-run the single test the executor named and it may not run the "
          "gate. The orchestrator measures the gate once, on a quiet tree, and a "
          "reviewer that re-measures is a second gate with none of the first's "
          "bracketing: %r" % ((len(_iq_run), "Must not:" in _iq_run),),
          "run-test-gate.py" in _iq_run and "Must not:" in _iq_run
          and "`testsAdded`" in _iq_run)
    check("iq11 ...over documents that were actually READ and sections that "
          "actually resolved: `_product_doc` returns empty for an unreadable file "
          "and `_md_section` returns empty for a heading that moved, and either "
          "would leave iq8's `not in` half green over nothing: %r"
          % ((len(_REV), len(_EXP), len(_iq_exec), len(_iq_signoff),
              len(_iq_run)),),
          min(len(_REV), len(_EXP), len(_iq_exec), len(_iq_signoff),
              len(_iq_run)) > 400)
    # --- the inherited test: the question reaches a test the task did NOT write ----
    # WHAT WAS WRONG. "Can this test fail?" had one subject - the tests the executor
    # ADDED - and was answered from the executor's own red-first word. Every instance
    # the field reports named was a test the task INHERITED: already in the tree,
    # left passing by the change, and still passing if the behaviour it names were
    # deleted. Those went to `preExisting`, which nothing reads.
    #
    # WHY THE BOUND IS PINNED AND NOT JUST THE QUESTION. The question over a codebase
    # is affordable exactly once, after which the per-task call stops being made - so
    # a pin that only asked whether the brief poses it would be satisfied by the
    # version that gets the reviewer switched off. `ih3` is the bound and `ih5` is the
    # channel, and neither is optional decoration around `ih1`.
    #
    # THE PAIRS AGAIN, for iq2's reason: `ih2`, `ih7` and `ih9` are the allow cases -
    # each widening of a pin here lands on a document that legitimately does not carry
    # the sentence, and that is what goes red.
    _ih_sec = _md_section(_REV, "## Can this test fail?")
    _ih_toks = ("gate", "test")
    _ih_asked = _question_lines(_ih_sec, *_ih_toks)
    check("ih1 the brief asks the INHERITED-test question - a question, in the "
          "section that already asks whether a test can fail, naming the gate that "
          "bounds it and the deletion that answers it. A brief asking only about "
          "the tests the executor added asks nothing about the ones every field "
          "report actually named: %r" % (_ih_asked,),
          _ih_asked != [] and any("deleted" in q for q in _ih_asked))
    _ih_elsewhere = dict((rel, _question_lines(_product_doc(rel), *_ih_toks))
                         for rel in ("agents/audit-explorer.md",))
    _ih_weakenable = dict((rel, all(tok in _product_doc(rel) for tok in _ih_toks))
                          for rel in _ih_elsewhere)
    check("ih2 ...and the briefs that legitimately do not ask it stay quiet, while "
          "carrying every token of it as ordinary prose. THE ALLOW CASE: weaken "
          "ih1 to a substring over the document and it goes red, which the second "
          "half is what proves - a quiet that came from a token nobody writes "
          "would be a quiet this case never earned: %r"
          % ((_ih_elsewhere, _ih_weakenable),),
          all(v == [] for v in _ih_elsewhere.values())
          and all(_ih_weakenable.values()))
    _ih_sq = _squash(_ih_sec)
    _ih_bound = dict((tok, tok in _ih_sq)
                     for tok in ("The bound is `tests.gate`",
                                 "reach a test no command in `tests.gate` selects",
                                 "the answer is `not-asked`"))
    check("ih3 ...BOUNDED to the tests that task's own gate selects, with the "
          "unreached set named and a word for the gate that bounds nothing. The "
          "bound is what keeps the call cheap enough to go on being made, and a "
          "gap stated is a gap the next reader can close: %r" % (_ih_bound,),
          all(_ih_bound.values()))
    _ih_reading = dict((tok, tok in _ih_sq)
                       for tok in ("judgement from READING",
                                   "as though you had watched it not fail",
                                   "is not widened by this question"))
    check("ih4 ...and the brief says which KIND of claim the answer is. The "
          "reviewer has no edit tools and may not mutate the tree, so it cannot "
          "delete the behaviour and watch the test stay green - an answer written "
          "as though it had is the exact defect the question exists to catch, one "
          "level up: %r" % (_ih_reading,),
          all(_ih_reading.values()))
    _ih_route = dict((tok, tok in _ih_sq)
                     for tok in ("`findings`, not `preExisting`",
                                 "`preExisting` is read by nothing",
                                 "records `findings` in `phase.review.findings`",
                                 "Nothing enforces the routing"))
    check("ih5 ...and routes the answer to a channel something READS, naming the "
          "reader in the rule's own sentence and saying what is unenforced about "
          "it. A finding filed where nothing looks is the defect one level up - "
          "the same shape as a rule with no mechanism: %r" % (_ih_route,),
          all(_ih_route.values()))
    _ih_words = dict((tok, tok in _REV)
                     for tok in ("`intent.inheritedTests`",
                                 "`intent.inheritedTestsBasis`", "`none-found`",
                                 "`flagged`", "`not-asked`"))
    _ih_nested = _return_nested_keys(_REV, "intent")
    check("ih6 ...reported as a sibling of `redFirst` INSIDE `intent`, with a "
          "basis beside the word and no new top-level key: `intent` is where this "
          "brief already keeps an answer that is not a finding, and a top-level "
          "key beyond the phase review's `tasks` is how the return shape gets "
          "collapsed by the next author. BOTH SENTENCES, the prose and the TEMPLATE the reviewer "
          "copies - pinning the prose alone left the template free to rename the "
          "field under it, which is how this case was first written and how it "
          "survived its own mutation: %r"
          % ((_ih_words, _return_top_keys(_REV), _ih_nested),),
          all(_ih_words.values())
          and _return_top_keys(_REV) == ["findings", "preExisting", "intent",
                                         "verdict", "tasks"]
          and "redFirst" in _ih_nested
          and "inheritedTests" in _ih_nested
          and "inheritedTestsBasis" in _ih_nested)
    check("ih7 the PER-TASK routing in the orchestrator reference reads the word "
          "and says where its entries go, out of the task section - while the "
          "SIGN-OFF section names it nowhere, because the bound is a task's own "
          "gate and sign-off has no single task. THE ALLOW CASE for ih7's first "
          "half: point it at the whole document and the second half goes red: %r"
          % (("`inheritedTests`" in _iq_exec, "inheritedTests" in _iq_signoff),),
          "`inheritedTests`" in _iq_exec and "`findings`" in _iq_exec
          and "inheritedTests" not in _iq_signoff)
    _ih_handed = ("| `tests.gate` | task, and phase per owed task |" in _REV,
                  "`tests.gate` **commands themselves**" in _iq_exec)
    check("ih8 ...and the input the bound is made of is actually HANDED OVER: the "
          "brief lists `tests.gate` among what it is given and the spawn passes "
          "the commands, not only the recorded run. A question bounded by an "
          "input nobody passes is answered `not-asked` every time: %r"
          % (_ih_handed,),
          all(_ih_handed))
    check("ih9 ...and the brief's claim that nothing reads `preExisting` is TRUE "
          "of the document it names: the orchestrator reference mentions the key "
          "nowhere, while the channel it does route is named there. THE ALLOW "
          "CASE: give `preExisting` a reader in that reference and this goes red "
          "with the sentence in the brief, which is the point - the claim is "
          "wrong the moment the routing changes - which is why the brief names "
          "THIS case in the sentence that makes the claim, where its reader is: %r"
          % (("preExisting" in _EXECDOC, "phase.review.findings" in _EXECDOC,
              "`ih9`" in _REV),),
          "preExisting" not in _EXECDOC and "phase.review.findings" in _EXECDOC
          and "`ih9`" in _REV)
    check("ih10 ...over a section that actually resolved: `_md_section` returns "
          "empty for a heading that moved, and every `in` above would then be "
          "false while every `not in` stayed green over nothing at all: %r"
          % (len(_ih_sec),),
          len(_ih_sec) > 400)

    # --- the standing rules the card's size trims once removed -------------------------
    # The card sits just under its ceiling in `tools/measure-context.py`, so a trim
    # removes whatever is cheapest to lose; each case below pins a rule that a trim
    # took out, in the section a reviewer reads it in.
    _iq_hard = _md_section(_REV, "## Hard rules")
    check("iq12 the Hard rules say each finding names file:line and a concrete "
          "resolution - the return format shows a `file` key and a `resolution` key, "
          "but nothing there says the file carries a line or that the resolution is "
          "concrete, and a finding with neither cannot be routed to a fix run: %r"
          % (len(_iq_hard),),
          len(_iq_hard) > 300
          and "Each finding names file:line and a concrete resolution"
          in _squash(_iq_hard))
    _iq_blocks = [b for b in re.split(r"\n\s*\n", _REV)
                  if b.lstrip().startswith("The words:")]
    check("iq13 the card says never to infer `proved` from how a test looks, and "
          "'The words:' is a paragraph of its own - with no blank line before it "
          "Markdown reads it as a continuation of the `not-proved` list item above "
          "it: %r" % (len(_iq_blocks),),
          "Never infer `proved` from how a test looks" in _squash(_REV)
          and len(_iq_blocks) == 1)
    check("iq14 ...and the boundary rule carries its examples, and the ban on "
          "`git stash` says the guard refuses only that - a reviewer told only the "
          "ban reads a refusal of any other git write as the guard's doing",
          "(a column, a response field, a generated type): name both sides"
          in _squash(_iq_hard)
          and "`git stash` (the guard refuses only that)"
          in _squash(_md_section(_REV, "## What you may run")))

    # --- the sign-off order, and the reason that has to travel with it ------------
    # WHAT WAS WRONG, AND NOTHING WAS MISSING FROM THE PROCEDURE. The sign-off
    # section has stated the order - review, then the fix runs its findings become,
    # then the gate - for several releases. Operators on separate projects ran the
    # gate twice per phase anyway, and one of them proposed the correct order as if
    # it were new. Neither had reached the paragraph. What was missing was not a
    # step. It was the REASON, without which the order reads as arbitrary and gets
    # reordered by whoever is optimising something else; and a surface reached
    # BEFORE the run, since the reference is what the orchestrator reads mid-run
    # while the person deciding to run a phase opens `commands/phase.md`.
    #
    # ONE PREDICATE OVER FIVE DOCUMENTS, which is what makes the allow case real:
    # widen `_SO_TOKENS` towards ordinary gate prose and `so4` goes red on documents
    # that have no sign-off order to give a reason for, while so1 and so2 stay green.
    _SO_TOKENS = ("fix task", "invalidate", "gate")
    _SO_UNENFORCED = "Nothing measures whether you held the order"
    _SO_QUIET = ("commands/review.md", "commands/run.md")
    _so_signoff = _md_section(_PSODOC, "## Phase sign-off")
    _so_phase = _product_doc("commands/phase.md")
    _so_ref = _reason_blocks(_so_signoff, *_SO_TOKENS)
    check("so1 the sign-off section gives the REASON beside the order, in one block: "
          "a reviewer's findings become fix tasks, and a fix task's edits invalidate "
          "a gate taken before them. The order on its own had been stated for "
          "releases and was reordered anyway - an order with no reason is a "
          "preference, and the next reader optimising something else overrides it: %r"
          % (_so_ref,),
          _so_ref != [])
    _so_op = _reason_blocks(_so_phase, *_SO_TOKENS)
    check("so2 ...and the OPERATOR meets it before the run. `commands/phase.md` is "
          "what a person opens when about to run a phase; the reference is what the "
          "orchestrator reads once the run is under way, which is after the decision "
          "this reason is for: %r" % (_so_op,),
          _so_op != [])
    _so_unenforced = (_SO_UNENFORCED in _squash(_so_signoff),
                      _SO_UNENFORCED in _squash(_so_phase))
    check("so3 ...and both say, in the rule's own sentence, that NOTHING checks it. "
          "A phase that gated twice leaves a second phase-scope row in the evidence "
          "ledger and no reader counts the rows a phase left behind - "
          "`_evidence_io.latest_by_subject` keeps the newest per subject, so the "
          "earlier run is superseded silently. A rule that stayed quiet about that "
          "would read as enforced: %r" % (_so_unenforced,),
          all(_so_unenforced))
    _so_quiet = dict((rel, _reason_blocks(_product_doc(rel), *_SO_TOKENS))
                     for rel in _SO_QUIET)
    check("so4 ...while the documents with no sign-off order to explain stay quiet. "
          "`/audit:review` re-runs sign-off and is a POINTER at the section, which "
          "is where a second copy would land first; `/audit:run` executes one task "
          "and never signs off. THE ALLOW CASE: widen the predicate towards ordinary gate "
          "prose and these go red while so1 and so2 stay green: %r" % (_so_quiet,),
          all(v == [] for v in _so_quiet.values()))
    _so_steps = dict((tok, tok in _so_phase)
                     for tok in ("`reviewResolved`", "`testGateGreen`",
                                 "`invariantsChecked`", "`runtimeBootGreen`",
                                 "run-test-gate.py"))
    check("so5 ...and the operator surface POINTS at the procedure rather than "
          "restating it: it names the sign-off section and carries none of that "
          "section's step names nor its gate command. The order and its reason are "
          "what phase.md adds; a second set of steps would be one copy and one lie, "
          "which is the rule this document states about its own cancel verb: %r"
          % (_so_steps,),
          not any(_so_steps.values())
          and "**Phase sign-off** (orchestrator)" in _so_phase)
    check("so6 ...over documents and a section that actually resolved, and over a "
          "predicate that can still come back EMPTY: `_product_doc` returns empty "
          "for an unreadable file and `_md_section` for a heading that moved, and a "
          "`_reason_blocks` that matched everything would leave so4 green over "
          "nothing at all: %r"
          % ((len(_so_signoff), len(_so_phase),
              sorted((r, len(_product_doc(r))) for r in _SO_QUIET)),),
          min(len(_so_signoff), len(_so_phase)) > 400
          and min(len(_product_doc(r)) for r in _SO_QUIET) > 400
          and _reason_blocks(_so_phase, "no token any document carries") == [])

    # A step is a line of the numbered list under "## Run a phase", not prose
    # beside it; the drive's own chain line is the wording to agree with.
    _cn_run = _md_section(_so_phase, "## Run a phase")
    _cn_steps = [_squash(s.replace("`", "")) for s in
                 re.split(r"(?m)^(?=\d+\. )", _cn_run) if re.match(r"\d+\. ", s)]
    _cn_m = re.search(r'"chain: ([^"%]*?) %\(phase\)s',
                      _product_doc("scripts/governance/drive-phase.py"))
    _cn_drive = _cn_m.group(1) if _cn_m else ""
    _cn_hits = [s for s in _cn_steps
                if "/audit:phase <next id>" in s and _cn_drive and _cn_drive in s]
    check("commands/phase.md states as a step, not a tip, that the next phase starts "
          "in a fresh context - clear, then re-enter with /audit:phase and the next id"
          " (a numbered step of the run list, not a note beside it, carrying the "
          "wording of the drive's chain line; drive wording read %r from %d steps, "
          "%d carry it)" % (_cn_drive, len(_cn_steps), len(_cn_hits)),
          len(_cn_drive) > 20 and len(_cn_steps) >= 4 and len(_cn_hits) == 1)


    # --- executor.runsGate: two documents, one vocabulary (`gp*`) ---------------
    # The agent brief and the orchestrator reference each got their own paragraph
    # about this key rather than a shared one, which is exactly the shape that let
    # `exemptGlobs` and `tddReminder.testGlobs` disagree about what a test file
    # is before. Read fresh off hooks/_config.py's own tuple rather than typed out
    # a third time - a word added there is what should move this case, not a copy
    # of the words drifting on its own schedule.
    #
    # `## Execute the task` — where the executor spawn resolves this key — moved
    # into `reference/execute-task.md`, split off so a command that never runs a
    # task does not have to read it; that is the reference side these cases read.
    _gp_hooks = _loader.load_hooks_config(modname="audit__refs_gate_policy_cfg")
    _gp_words = tuple(_gp_hooks.RUNS_GATE_MODES)
    _gp_orch = _product_doc("reference/execute-task.md")
    check("gp1 hooks/_config.py still carries the three-word vocabulary this "
          "case reads - a word added or renamed there is what should move this "
          "check, not a hand-kept copy of it: %r" % (_gp_words,),
          len(_gp_words) == 3 and "own-tests" in _gp_words)
    check("gp2 the document that tells the writer how much of the gate to "
          "run names the config key itself, not only its effect",
          "executor.runsGate" in _gp_orch)
    _gp_missing = dict(
        (rel, [w for w in _gp_words if ("`" + w + "`") not in text])
        for rel, text in (("reference/execute-task.md", _gp_orch),))
    check("gp3 every word of the vocabulary is named, backticked, in the "
          "reference - a word dropped from it is a reading the orchestrator "
          "can no longer recognise: %r" % (_gp_missing,),
          all(v == [] for v in _gp_missing.values()))
    check("gp4 ...over documents that were actually read, so a rename or a "
          "missing file cannot pass this by returning empty text: %r"
          % ((len(_gp_orch),),), len(_gp_orch) > 400)


    _placeholder_cases(check)
    _shell_argv_cases(check)
    _lock_recipe_cases(check)
    _document_statement_cases(check)


# --- document statements pinned to the code they describe (`ds*`) ----------------
# Four sentences in the shipped documents once said the opposite of the code. Each
# predicate below takes TEXT, so a fixture can hold the wrong wording and the right
# wording, and the real documents are read through the same predicate.

def _bullet_block(text, head):
    """The list item whose first line starts with `head` (any indent), squashed."""
    hit = re.search(r"(?ms)^( *)- %s.*?(?=^\1- |\n\n|\Z)" % re.escape(head), text)
    return _squash(hit.group(0)) if hit else ""


def _table_rows(text, token):
    """Every table row that names `token`, squashed."""
    return [_squash(ln) for ln in text.splitlines()
            if ln.lstrip().startswith("|") and token in ln]


def _says_deny_tier_blocks(passage):
    """The passage says the deny tier blocks an authored non-source path."""
    return re.search(r"deny tier blocks an authored non-source path",
                     passage) is not None


def _timeout_figures(text):
    """Every `N-second timeout` / `timeout of N seconds` figure in a document."""
    return sorted(set(
        int(a or b) for a, b in re.findall(
            r"(\d+)-second timeout|timeout of (\d+) seconds", text)))


def _every_hook_figures(text):
    """Figures a sentence spells for EVERY hook (`every hook ... N-second`)."""
    return [int(m.group(1)) for m in re.finditer(
        r"(?is)every hook[^.]{0,80}?(\d+)-second", _squash(text))]


def _paragraph_with(text, anchor):
    """The blank-line paragraph holding `anchor`, squashed ("" when none does)."""
    for para in re.split(r"\n\s*\n", text):
        if anchor in para:
            return _squash(para)
    return ""


def _list_item(text, number):
    """The numbered list item `number.`, squashed, up to the next numbered item."""
    hit = re.search(r"(?ms)^ *%d\. .*?(?=^ *%d\. |\n\n|\Z)" % (number, number + 1),
                    text)
    return _squash(hit.group(0)) if hit else ""


_SKILL_LEVELS = (
    ("default", r"defaultSkills"),
    ("area", r"areas\[tag\]\.skills|area's `skills`|areas' `skills`"),
    ("fileroot", r"area whose `root` holds"),
    ("task", r"task\.skills"),
)


def _skill_order_in(passage):
    """The levels a passage names, in the order it names them; a level it does
    not name is absent from the answer, so a missing one cannot read as ordered."""
    at = [(m.start(), name) for name, rx in _SKILL_LEVELS
          for m in [re.search(rx, passage)] if m]
    return [name for _pos, name in sorted(at)]


def _document_statement_cases(check):
    import _areas
    hooks = _loader.load_hooks_config(modname="audit__refs_doc_statements_cfg")

    # --- 1. guard-bash-writes blocks in the deny tier -------------------------------
    gbw_src = _product_doc("hooks/guard-bash-writes.py")
    readme = _product_doc("README.md")
    gbw_bullet = _bullet_block(readme, "`guard-bash-writes.py`")
    gbw_rows = _table_rows(readme, "`guard-bash-writes.py`")
    check("ds1 the hook's verdict can be `block`, which is what the README must not "
          "contradict: the source returns it under the deny tier and the entry "
          "point prints a block decision",
          re.search(r'return \("block"', gbw_src) is not None
          and 'if plan_mode == "deny"' in gbw_src
          and '"decision": "block"' in gbw_src)
    check("ds2 the README states, in its hook description and in its hook-table "
          "row, that the deny tier blocks an authored non-source path - %d "
          "description, %d row(s) read" % (bool(gbw_bullet), len(gbw_rows)),
          bool(gbw_bullet) and len(gbw_rows) == 1
          and _says_deny_tier_blocks(gbw_bullet)
          and all(_says_deny_tier_blocks(r) for r in gbw_rows))
    check("ds3 THE ALLOW CASE and its twin: a passage that calls the hook "
          "non-blocking and says nothing of the deny tier is refused, and one that "
          "names the deny tier's block is accepted - so ds2 can fail",
          not _says_deny_tier_blocks("**non-blocking** git-status diff check")
          and _says_deny_tier_blocks(
              "non-blocking outside it; the deny tier blocks an authored "
              "non-source path"))

    # --- 2. the hook timeout is read from hooks.json ----------------------------------
    sec_path = os.path.join(M.REPO_ROOT, "SECURITY.md")
    with open(sec_path, "r", encoding="utf-8") as fh:
        security = fh.read()
    hooks_json = json.loads(_product_doc("hooks/hooks.json"))
    timeouts = sorted(set(
        h["timeout"] for groups in hooks_json["hooks"].values()
        for g in groups for h in g["hooks"] if "timeout" in h))
    stated = _timeout_figures(security)
    check("ds4 hooks.json carries the timeouts this case compares SECURITY.md to, "
          "and they are not all one figure (so no sentence may say every hook "
          "has one): %r" % (timeouts,), len(timeouts) >= 2)
    check("ds5 SECURITY.md names no timeout figure that no hooks.json hook has, "
          "and spells none as every hook's: stated %r, 'every hook' %r"
          % (stated, _every_hook_figures(security)),
          all(n in timeouts for n in stated)
          and not _every_hook_figures(security))
    fail_open = _paragraph_with(security, "Internal errors fail")
    check("ds6 the paragraph that says guards fail open points at hooks.json for "
          "each hook's timeout instead of stating one figure for all",
          bool(fail_open) and "hooks.json" in fail_open and "timeout" in fail_open)
    check("ds7 THE ALLOW CASE and its twin: the sentence that spells one figure "
          "for every hook is read as such, and the one that points at hooks.json "
          "is not - so ds5 can fail on the first and pass on the second",
          _every_hook_figures("Every hook has an explicit 10-second timeout.") == [10]
          and _every_hook_figures("Every hook carries an explicit timeout; "
                                  "hooks.json holds each figure.") == [])

    # --- 3. the armed bypass expires by BYPASS_TTL_SECONDS ----------------------------
    bypass = _list_item(security, 5)
    check("ds8 the code the bypass sentence describes: a TTL constant exists, a "
          "slot with no `armedAtEpoch` is honoured without it, and the state GC "
          "prefixes include the bypass slot",
          isinstance(hooks.BYPASS_TTL_SECONDS, int) and hooks.BYPASS_TTL_SECONDS > 0
          and "armedAtEpoch" in _product_doc("hooks/require-plan.py")
          and "plan-bypass-" in hooks.SESSION_STATE_PREFIXES)
    check("ds9 the bypass sentence names `_config.BYPASS_TTL_SECONDS` as what "
          "expires an armed bypass, says the state GC reaches only legacy slots, "
          "and no longer says the bypass expires with the GC",
          "_config.BYPASS_TTL_SECONDS" in bypass
          and re.search(r"GC[^.]*only[^.]*legacy|only[^.]*legacy[^.]*GC", bypass)
          is not None
          and re.search(r"expires with the \d+-day", bypass) is None,
          bypass[:200])

    # --- 4. defaultSkills is the first level of the executor skills ---------------
    labels = {"default": "d-skill", "area": "a-skill", "fileroot": "f-skill",
              "task": "t-skill"}
    plan = {"meta": {"defaultSkills": ["d-skill"],
                     "areas": {"x": {"root": "r", "skills": ["a-skill"]},
                               "y": {"root": "src", "skills": ["f-skill"]}}}}
    resolved = _areas.resolve_skills(plan, {"area": "x"},
                                     {"files": ["src/m.py"], "skills": ["t-skill"]})
    truth = [k for name in resolved for k, v in labels.items() if v == name]
    check("ds10 resolve_skills puts the plan default first, then the tagged area's, "
          "then the skills of an area whose root holds a declared file, then the "
          "task's: %r" % (resolved,),
          truth == ["default", "area", "fileroot", "task"])
    orch = _product_doc("reference/orchestrator.md")
    orch_item = _bullet_block(orch, "**Executor skills**")
    readme_item = _bullet_block(readme, "**Executor skills**")
    with open(os.path.join(M.REPO_ROOT, "PLUGIN-BUILD-GUIDE.md"), "r",
              encoding="utf-8") as fh:
        guide_para = _paragraph_with(fh.read(), "Registration stays optional")
    guide_at = [guide_para.find(t) for t in
                ("defaultSkills", "area skills", "task skills")]
    check("ds11 the orchestrator reference and the README each list all four "
          "executor skill levels in resolve_skills' order, plan default first: "
          "%r / %r"
          % (_skill_order_in(orch_item), _skill_order_in(readme_item)),
          _skill_order_in(orch_item) == truth
          and _skill_order_in(readme_item) == truth)
    check("ds11b the build guide's account of resolve_skills names the plan default "
          "before the area's skills and the task's: %r" % (guide_at,),
          -1 not in guide_at and guide_at == sorted(guide_at))
    check("ds12 THE ALLOW CASE and its twin: the order read off a passage is the "
          "order it names, a level it omits is absent, and the wrong-order and "
          "area-first wording are not the truth",
          _skill_order_in("`meta.defaultSkills` first, then each tag's "
                          "`meta.areas[tag].skills`, then `task.skills`")
          == ["default", "area", "task"]
          and _skill_order_in("the area's `skills` first, then `task.skills`")
          == ["area", "task"]
          and _skill_order_in("`task.skills`, then `meta.defaultSkills`")
          != truth)
    readme_wording = ("`meta.defaultSkills` first, then the phase's areas' `skills`, "
                      "then the `skills` of every area whose `root` holds one of "
                      "the task's declared files, then `task.skills`")
    check("ds13 the wording `the phase's areas' `skills`` is read as the area "
          "level, and a `skills` of every area whose `root` holds a declared file "
          "is read as the file-root level, not the area level: %r" % (_skill_order_in(readme_wording),),
          _skill_order_in(readme_wording) == truth
          and _skill_order_in("then the `skills` of every area whose `root` "
                              "holds a declared file, then `task.skills`")
          == ["fileroot", "task"])


# --- a placeholder the script answers itself -------------------------------------
# The placeholder is built rather than written, so this file never carries the
# shape the lint looks for on a line of its own.
_PH = "<" + "manifestPath" + ">"
_THIN = ("status.md", "usage.md", "report.md", "next.md")


def _placeholder_cases(check):
    live = M.manifest_placeholder_drift()
    check("mp1 THE LIVE CLAIM: no command hands the model a manifest "
          "placeholder for a script that resolves the manifest itself: %r"
          % (live,), live == [])
    resolving = M.self_resolving_scripts()
    check("mp2 the self-resolving set is DERIVED off the scripts and holds "
          "the three a first-contact command runs - an empty set would make "
          "mp1 vacuous: %r" % (resolving,),
          set(("audit-status.py", "render-report.py", "audit-usage.py"))
          <= set(resolving))
    named = {}
    for name in _THIN:
        text = _product_doc("commands/" + name)
        named[name] = sum(text.count(s) for s in resolving)
    check("mp3 ...and status, usage, report and next each run one of them, so "
          "their passing mp1 is about lines that exist: %r" % (named,),
          all(named[n] > 0 for n in _THIN))

    tmp = tempfile.mkdtemp()
    try:
        _write(tmp, _FX_SCRIPTS + "status/audit-status.py",
               "m = _mio.resolve_manifest(project, args.manifest)\n")
        _write(tmp, _FX_SCRIPTS + "governance/verify-invariants.py",
               "path = sys.argv[1]\n")
        _write(tmp, _FX_COMMANDS + "thin.md",
               "intro\n"
               "python3 \"scripts/status/audit-status.py\" %s $ARGUMENTS\n"
               "python3 \"scripts/governance/verify-invariants.py\" %s --all\n"
               "python3 \"scripts/status/audit-status.py\" --json\n"
               % (_PH, _PH))
        got = M.manifest_placeholder_drift(tmp, pending=())
        check("mp4 RED: a command line handing a self-resolving script the "
              "placeholder is reported by document, line and script: %r" % (got,),
              got == [("commands/thin.md", 2, "audit-status.py")])
        check("mp5 ALLOW: the same placeholder for a script that does NOT "
              "resolve the manifest, and the resolving script with no "
              "placeholder, are both left alone - only line 2 is named",
              [g[1] for g in got] == [2])

        _write(tmp, _FX_COMMANDS + "deep.md",
               "python3 \"scripts/status/audit-status.py\" %s --short\n" % (_PH,))
        _write(tmp, _FX_COMMANDS + "clean.md", "nothing to resolve here\n")
        pend = (("commands/deep.md", "reads the orchestration reference"),
                ("commands/clean.md", "row whose placeholder is already gone"))
        got2 = M.manifest_placeholder_drift(tmp, pending=pend)
        rels = sorted(g[0] for g in got2)
        check("mp6 a pending row EXCUSES its document's placeholder, and a "
              "pending row whose document carries none is reported stale so "
              "the table cannot outlive its debt: %r" % (got2,),
              rels == ["commands/clean.md", "commands/thin.md"]
              and [g for g in got2 if g[0] == "commands/clean.md"][0][1] == 0)

        # A command written over backslash-continued lines is one command: the
        # placeholder on the continuation is handed to the script on the line
        # above it.
        _write(tmp, _FX_COMMANDS + "wrapped.md",
               "intro\n"
               "python3 \"scripts/status/audit-status.py\" \\\n"
               "    %s --json\n"
               "python3 \"scripts/status/audit-status.py\"\n"
               "%s is the plan the next line reads\n"
               % (_PH, _PH))
        got3 = [g for g in M.manifest_placeholder_drift(tmp, pending=())
                if g[0] == "commands/wrapped.md"]
        check("mp7 RED: a placeholder on a backslash-continued line is reported "
              "against the line the command starts on: %r" % (got3,),
              got3 == [("commands/wrapped.md", 2, "audit-status.py")])
        check("mp8 ALLOW: without the backslash the next line is a separate "
              "line and is not joined to the script above it - only line 2 is "
              "named: %r" % (got3,),
              [g[1] for g in got3] == [2])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- the worktree lock recipe, run as written ----------------------------------
_RECIPE_SECTION = "## The lock worktree tooling shares"
_RECIPE_RUN = "<the run that must be alone>"
_RECIPE_DIR = "<worktreeDir>"
_RECIPE_WAIT = "--wait 30"
# How long a holder waits for its sentinel before giving up: 0.05 s a tick.
_HOLD_TICKS = 1200


def _lock_recipe():
    """The fenced shell block of worktree.md's lock section, verbatim."""
    text = _product_doc("commands/worktree.md")
    section = text.split(_RECIPE_SECTION, 1)[1].split("\n## ", 1)[0]
    match = re.search(r"```bash\n(.*?)```", section, re.S)
    return match.group(1) if match else None


def _shell_argv(shell, script):
    """`[<absolute path of shell>, "-c", script]`, or None when `shell` is not on PATH.

    RESOLVED HERE, NEVER HANDED OVER BARE. On windows a bare program name is looked
    up by CreateProcess, which searches System32 BEFORE PATH - and System32 holds
    the WSL `bash.exe` stub, which answers every script with a UTF-16 notice about
    installing a distribution. So a bare `bash` ran that stub instead of the Git Bash
    this case's own PATH lookup had found, and the case failed on output that was not
    a shell's at all. `shutil.which` searches PATH alone, the lookup the skip above
    it already answers by, so the program that runs is the one that was checked.
    """
    exe = shutil.which(shell)
    return None if exe is None else [exe, "-c", script]


def _run_recipe(shell, script, env, popen=subprocess.Popen):
    return popen(_shell_argv(shell, script), env=env,
                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def _msys_pid(shell, run=subprocess.run):
    """True when `shell`'s `$$` is an MSYS pid rather than an OS pid.

    Git for Windows' shells publish the Windows pid beside their own at
    `/proc/$$/winpid`; the recipe records `$$`, which the lock then probes as an
    OS pid, so there the recipe's liveness is not what it says.
    """
    done = run(_shell_argv(shell, "[ -r /proc/$$/winpid ]"),
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return done.returncode == 0


def _shell_argv_cases(check):
    """What the recipe launchers HAND OVER, captured rather than run.

    A POSIX machine cannot show the windows search order that made a bare name
    wrong, so the pin is on the argument itself: the program each launcher passes
    is the absolute path PATH resolves, never the name it was asked for. Reverting
    `_shell_argv` to the bare name turns lr0 red here, on any platform.
    """
    seen = []

    def fake(argv, **_kw):
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 1)

    name = next((s for s in ("sh", "bash", "zsh") if shutil.which(s)), None)
    if name is None:
        _harness.skip(check, "lr0", "no POSIX shell is on PATH", True)
        return
    _msys_pid(name, run=fake)
    _run_recipe(name, "true", {}, popen=fake)
    want = shutil.which(name)
    check("lr0 both recipe launchers hand over %s's RESOLVED absolute path as "
          "argv[0], never the bare name a windows CreateProcess would look up in "
          "System32 first: %r" % (name, [a[0] for a in seen]),
          len(seen) == 2 and all(a[0] == want and os.path.isabs(a[0])
                                 and a[0] != name for a in seen))


def _lock_recipe_cases(check):
    """THE RECIPE IS A PROGRAM, so it is run, under every POSIX shell a reader has.

    A document's shell block is read by a human who pastes it into whatever shell
    they are in - on macOS, and in Claude Code's Bash tool there, that is zsh -
    so a recipe that works only in bash is a recipe that does not work. Each shell
    missing here is a graded skip, never a silent one.
    """
    recipe = _lock_recipe()
    check("lr1 worktree.md's lock section carries one bash block with both "
          "placeholders a caller fills in",
          bool(recipe) and _RECIPE_RUN in recipe and _RECIPE_DIR in recipe
          and recipe.count(_RECIPE_WAIT) == 1)
    if not recipe:
        return
    if shutil.which("git") is None:
        _harness.skip(check, "lr2", "git is not on PATH", True)
        return
    tmp = tempfile.mkdtemp(prefix="lock-recipe-")
    holders = []
    try:
        main_tree = os.path.join(tmp, "main")
        linked = os.path.join(tmp, "linked")
        _harness.git(None, "init", "-q", main_tree, prefix=("git",))
        _harness.git(None, "-C", main_tree, "-c", "user.email=a@b", "-c",
                     "user.name=a", "-c", "commit.gpgsign=false", "commit",
                     "-q", "--allow-empty", "-m", "base", prefix=("git",))
        _harness.git(None, "-C", main_tree, "worktree", "add", "-q", "-b",
                     "wt", linked, prefix=("git",))
        common = _harness.git(None, "-C", main_tree, "rev-parse",
                              "--git-common-dir", prefix=("git",)).strip()
        lock_file = os.path.join(os.path.realpath(os.path.join(main_tree, common)),
                                 "audit-locks", "user-e2e.lock")
        # One shared identity for both runs: the case parallel subagents of one
        # Claude Code session are in, and the one the recipe must survive. No
        # startup file of the operator's may run: `zsh -c` reads $ZDOTDIR/.zshenv
        # and `bash -c` reads $BASH_ENV, and either can change which python runs.
        env = dict(os.environ, CLAUDE_PLUGIN_ROOT=str(_output.PLUGIN_ROOT),
                   CLAUDE_CODE_SESSION_ID="one-shared-session",
                   CLAUDE_PID=str(os.getpid()), ZDOTDIR=tmp)
        for name in ("BASH_ENV", "ENV"):
            env.pop(name, None)
        go = os.path.join(tmp, "go")
        # The holder waits on a SENTINEL, not a clock: it holds until this test
        # has seen the second run's answer, however long a loaded sweep takes.
        # BOUNDED, so a holder whose test died can never spin on after it: the
        # loop gives up by itself, and `finally` below also kills it.
        hold = ("i=0; while [ ! -e '%s' ] && [ \"$i\" -lt %d ]; do sleep 0.05; "
                "i=$((i+1)); done" % (go, _HOLD_TICKS))
        for shell in ("sh", "bash", "zsh"):
            label = "lr2 %s" % (shell,)
            if shutil.which(shell) is None:
                _harness.skip(check, label, "%s is not on PATH" % (shell,), True)
                continue
            if _msys_pid(shell):
                _harness.skip(check, label, "%s's $$ is an MSYS pid, not the OS "
                              "pid the lock probes - the recipe is POSIX-shell "
                              "only" % (shell,), True)
                continue
            if os.path.exists(go):
                os.unlink(go)
            first = recipe.replace(_RECIPE_DIR, "'%s'" % (main_tree,)).replace(
                _RECIPE_RUN, hold)
            # `--wait 0` for the second run only: the recipe's own wait would
            # outlast the holder and take the lock after it, which is correct and
            # would hide whether the refusal happens at all.
            second = recipe.replace(_RECIPE_DIR, "'%s'" % (linked,)).replace(
                _RECIPE_RUN, "true").replace(_RECIPE_WAIT, "--wait 0")
            holder = _run_recipe(shell, first, env)
            holders.append(holder)
            deadline = time.monotonic() + 30
            while not os.path.exists(lock_file) and holder.poll() is None \
                    and time.monotonic() < deadline:
                time.sleep(0.05)
            took = os.path.exists(lock_file)
            other = _run_recipe(shell, second, env)
            other_out = other.communicate(timeout=60)[0].decode("utf-8", "replace")
            with open(go, "w", encoding="utf-8") as fh:
                fh.write("go\n")
            held_out = holder.communicate(timeout=60)[0].decode("utf-8", "replace")
            check("%s: the recipe takes the lock, and a concurrent run from "
                  "another worktree under the SAME session is refused with exit "
                  "3: first=%r second=%r %r"
                  % (label, holder.returncode, other.returncode,
                     (held_out + other_out)[-200:]),
                  took and holder.returncode == 0 and other.returncode == 3)
            check("lr3 %s: the lock is gone once the holder finishes, so the "
                  "release ran" % (shell,), not os.path.exists(lock_file))
    finally:
        for holder in holders:
            if holder.poll() is None:
                holder.kill()
                holder.wait()
        # The main and the linked work tree live in here, and windows will not
        # unlink their read-only loose objects - the plain call left the whole
        # fixture behind there.
        _harness.remove_tree(tmp)


_PK_ENTRY = ('"tasks": [{"id": "<task id>",\n'
             '           "commit": "<sha>",\n'
             '           "answer": "<word>", "note": "n",\n'
             '           "missing": ["<input>", ...],\n'
             '           "redFirst": "<word>", "redFirstBasis": "b",\n'
             '           "inheritedTests": "<word>",\n'
             '           "inheritedTestsBasis": "b"}, ...]')
_PK_VERB = ('PHASE_ENTRY_KEYS = ("id", "commit", "answer", "note", "missing",\n'
            '                    "redFirst", "redFirstBasis", "inheritedTests",\n'
            '                    "inheritedTestsBasis")\n')


def _phase_key_cases(check):
    """The keys of a phase review's `tasks` entry are one tuple: the filing
    verb's `PHASE_ENTRY_KEYS`, and the return format the reviewer reads."""
    live = M.phase_return_key_drift()
    check("prk1 the reviewer's return format declares exactly the keys the "
          "filing verb reads off a `tasks` entry, `commit` among them: %r"
          % (live,),
          live["problems"] == [] and "commit" in live["brief"]
          and sorted(live["brief"]) == sorted(live["verb"]))
    check("prk2 `red_first_vocabulary_drift` stays green over the reviewer "
          "definition that carries the `tasks` entry - its `redFirst` names a "
          "list rather than restating one: %r"
          % (M.red_first_vocabulary_drift()["problems"],),
          M.red_first_vocabulary_drift()["problems"] == [])

    def tree(brief, verb):
        tmp = tempfile.mkdtemp(prefix="qg-prk-")
        _write(tmp, M.PLUGIN_REL + "/" + M.RED_FIRST_REVIEWER_BRIEF,
               "## Return format\n\n{\"findings\": [],\n " + brief + "}\n")
        _write(tmp, M.PLUGIN_REL + "/" + M.PHASE_RETURN_VERB, verb)
        return tmp

    out = {}
    for name, brief, verb in (
            ("allow", _PK_ENTRY, _PK_VERB),
            ("brief-drops-commit", _PK_ENTRY.replace('"commit": "<sha>",', ""),
             _PK_VERB),
            ("verb-gains", _PK_ENTRY, _PK_VERB.replace(
                '"inheritedTestsBasis")', '"inheritedTestsBasis", "extra")')),
            ("no-entry", '"verdict": "clean"', _PK_VERB),
            ("no-tuple", _PK_ENTRY, "KEYS = ()\n")):
        tmp = tree(brief, verb)
        try:
            out[name] = M.phase_return_key_drift(tmp)["problems"]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    # THE ALLOW CASE: the one a check widened into refusing every entry fails.
    check("prk3 THE ALLOW CASE: a brief and a verb naming the same keys are "
          "quiet: %r" % (out["allow"],), out["allow"] == [])
    check("prk4 the reviewer's return format dropping `commit` from the entry is "
          "reported by name: %r" % (out["brief-drops-commit"],),
          len(out["brief-drops-commit"]) == 1
          and "'commit'" in out["brief-drops-commit"][0])
    check("prk5 the filing verb's tuple gaining a key the format lacks is "
          "reported by name: %r" % (out["verb-gains"],),
          len(out["verb-gains"]) == 1 and "'extra'" in out["verb-gains"][0])
    check("prk6 a format with no `tasks` entry, and a verb with no tuple, are "
          "each a problem and never a clean comparison against nothing: %r"
          % ((out["no-entry"], out["no-tuple"]),),
          len(out["no-entry"]) == 1 and len(out["no-tuple"]) == 1)


# --- (fa) a followed rule names where the model meets it ------------------------
_FA_STEPS = ('STEPS = {\n'
             '    "decide-high-risk": {"line": "decide high-risk %(task)s",\n'
             '                         "rule": ("ask the human first",)},\n'
             '    "done": {"line": "done %(phase)s", "rule": ()},\n'
             '}\n')
_FA_AGENT = ("---\nname: audit-executor\n---\nHard rules:\n\n"
             "- **Test discipline** exactly as ordered.\n"
             "Prose naming **Mid sentence** in passing.\n")
_FA_HEAD = ("# x\n\n### Followed from the driver's steps and the agent prompts\n\n"
            "Intro.\n\n| Invariant | Stated in | What makes it checkable |\n"
            "|---|---|---|\n")
_FA_TAIL = "\n**How a row moves left.** Later prose.\n"
_FA_ROWS = ("| A high-risk task waits for a human | step `decide-high-risk` | nothing |\n"
            "| Tests follow the mode, `a \\| b` | `audit-executor.md` → **Test "
            "discipline** | partly |\n")


def _followed_anchor_cases(check):
    """`followed_anchor_drift`: every followed row's "Stated in" names a step the
    driver prints with its rule, or a section of an agent prompt - the two places
    the model meets a followed rule once no command makes it read reference
    prose."""
    lint = getattr(M, "followed_anchor_drift", None)
    if lint is None:
        for label in ("fa1", "fa2", "fa3", "fa4", "fa5", "fa6"):
            check("%s followed_anchor_drift exists" % (label,), False)
        return
    live = lint()
    check("fa1 every row of the README's followed table names a step text the "
          "driver prints or an agent prompt section, and every anchor resolves: %r"
          % (live,), live["problems"] == [] and live["rows"] > 0
          and live["anchors"] >= live["rows"])

    def tree(rows, steps=_FA_STEPS, agent=_FA_AGENT, readme=None):
        tmp = tempfile.mkdtemp(prefix="qg-fa-")
        _write(tmp, M.PLUGIN_REL + "/README.md",
               readme if readme is not None else _FA_HEAD + rows + _FA_TAIL)
        _write(tmp, M.PLUGIN_REL + "/" + M.FOLLOWED_STEP_SOURCE, steps)
        _write(tmp, M.PLUGIN_REL + "/agents/audit-executor.md", agent)
        return tmp

    out = {}
    for name, rows, extra in (
            ("allow", _FA_ROWS, {}),
            ("section", _FA_ROWS + "| Git confirmations | § Non-negotiable "
             "guardrails | nothing |\n", {}),
            ("empty-rule", "| Report it | step `done` | nothing |\n", {}),
            ("no-step", "| Report it | step `decide-nowhere` | nothing |\n", {}),
            ("no-lead", "| X | `audit-executor.md` → **Never here** | nothing |\n",
             {}),
            ("mid-lead", "| X | `audit-executor.md` → **Mid sentence** | nothing |\n",
             {}),
            ("no-table", "", {"readme": "# x\n\nNo table here.\n"}),
            ("no-rows", "", {})):
        tmp = tree(rows, **extra)
        try:
            out[name] = lint(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    # THE ALLOW CASE - the one a check widened into refusing every anchor fails,
    # including the escaped pipe inside a cell, which a split on every `|` reads
    # as a fourth column.
    check("fa2 THE ALLOW CASE: a table whose rows name a step that prints its rule "
          "and a bullet of an agent prompt is quiet, an escaped pipe in a cell "
          "included: %r" % (out["allow"],),
          out["allow"]["problems"] == [] and out["allow"]["rows"] == 2
          and out["allow"]["anchors"] == 2)
    check("fa3 a row still citing a reference section is reported by its row - no "
          "pipeline command reads that prose: %r" % (out["section"]["problems"],),
          len(out["section"]["problems"]) == 1
          and "Git confirmations" in out["section"]["problems"][0]
          and "§" in out["section"]["problems"][0])
    check("fa4 a step whose rule is empty, and a step the driver does not have, "
          "are each reported - a step that prints no rule states nothing: %r"
          % ((out["empty-rule"]["problems"], out["no-step"]["problems"]),),
          len(out["empty-rule"]["problems"]) == 1
          and "done" in out["empty-rule"]["problems"][0]
          and len(out["no-step"]["problems"]) == 1
          and "decide-nowhere" in out["no-step"]["problems"][0])
    check("fa5 an agent anchor whose lead no bullet of the prompt opens with is "
          "reported, a bold mention mid-prose included: %r"
          % ((out["no-lead"]["problems"], out["mid-lead"]["problems"]),),
          len(out["no-lead"]["problems"]) == 1
          and "Never here" in out["no-lead"]["problems"][0]
          and len(out["mid-lead"]["problems"]) == 1)
    check("fa6 a README with no followed table, or a table with no row, is a "
          "problem and never a clean answer about nothing: %r"
          % ((out["no-table"], out["no-rows"]),),
          len(out["no-table"]["problems"]) == 1 and out["no-table"]["rows"] == 0
          and len(out["no-rows"]["problems"]) == 1 and out["no-rows"]["rows"] == 0)


def _split_fixture(tmp, line):
    """A minimal tree whose one test file carries `line`, plus one real script."""
    _write(tmp, _FX_SCRIPTS + "real.py", "# a real file\n")
    _write(tmp, _FX_TESTS + "test_fx_split.py", "# a fixture suite\n" + line + "\n")
    return tmp


def _split_literal_cases(check):
    """A path is declared a fixture by one marker, and a path assembled from
    string literals is reported rather than hidden.

    Every fixture line below is BUILT: the joined path, the split between its
    two pieces and the marker are each a separate token here, so this file
    carries neither a split path nor a declared fixture of its own - which is
    what lets the tree-wide case run over it."""
    gone = _FX_SCRIPTS + "gone.py"
    fx_file = _FX_TESTS + "test_fx_split.py"
    # Two adjacent literals, the second on the line after the first: the
    # shape that hid a path from the per-line reference scan.
    split = 'GONE = ("' + _FX_SCRIPTS + '"\n        "gone.py")'
    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, split)
        res = M.split_literal_violations(tmp)
        check("a test file whose fixture path is assembled from two adjacent "
              "string literals is reported, naming the file, the line and the "
              "joined path",
              res["violations"] == [(fx_file, 2, gone)], repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The same path with a plus between its pieces: one rule for both ways of
    # assembling a literal, so neither is the spelling that still hides.
    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, 'GONE = "' + _FX_SCRIPTS + '" + "gone.py"')
        res = M.split_literal_violations(tmp)
        check("sl2 ...and so is the same path joined with a plus between two "
              "literals", res["violations"] == [(fx_file, 2, gone)], repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The anchor split on its own, the path then finished through a name: no
    # whole path is in the run, so only the anchor rule can see it.
    _a, _b = M.PLUGIN_REL.split("/")
    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, 'ROOT = "%s/" + "%s/"' % (_a, _b))
        res = M.split_literal_violations(tmp)
        check("sl2b ...and so is the anchor alone, split across two literals with "
              "no file name after it",
              res["violations"] == [(fx_file, 2, M.PLUGIN_REL + "/")], repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The allow half, there for the always-fires mutation. A run of literals
    # whose path sits whole inside one piece is ordinary wrapped prose and must
    # stay quiet, or every long message in the tree is reported.
    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, 'MSG = ("see ' + gone + ' for "\n       "the rest")')
        res = M.split_literal_violations(tmp)
        check("sl3 a wrapped literal whose path sits whole inside one piece is not "
              "a split, and the run is still counted as examined",
              res["violations"] == [] and res["checked"] == 1, repr(res))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, 'GONE = "%s"  %s' % (gone, M.FIXTURE_MARKER))
        res = M.split_literal_violations(tmp)
        missing = M.missing_references(tmp, tmp)
        check("the same fixture path carrying the declared fixture marker is "
              "accepted by the dangling-reference lint and by the split-literal "
              "lint",
              missing["missing"] == [] and res["violations"] == []
              and [h[3] for h in missing["fixtures"]] == [gone]
              and missing["staleFixtures"] == [],
              repr((missing, res)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The same line without the marker: proves the acceptance above is the
    # marker and not something about the fixture that would pass anyway.
    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, 'GONE = "%s"' % (gone,))
        missing = M.missing_references(tmp, tmp)
        check("sl5 ...and without the marker that same line is a missing reference",
              [h[3] for h in missing["missing"]] == [gone]
              and missing["fixtures"] == [], repr(missing))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The marker is not a blanket: on a line whose file IS there it would hide
    # a real reference from the day that file is deleted, so it is reported.
    tmp = tempfile.mkdtemp()
    try:
        _split_fixture(tmp, 'REAL = "%s"  %s'
                       % (_FX_SCRIPTS + "real.py", M.FIXTURE_MARKER))
        missing = M.missing_references(tmp, tmp)
        check("sl6 a fixture marker on a line naming a file that exists is "
              "reported as a stale declaration, not accepted",
              [h[3] for h in missing["staleFixtures"]] == [_FX_SCRIPTS + "real.py"]
              and missing["fixtures"] == [] and missing["missing"] == [],
              repr(missing))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    live = M.split_literal_violations()
    check("over this repository's tree the split-literal lint reports nothing",
          live["violations"] == [] and live["files"] >= 100 and live["checked"] > 0,
          "%r files=%d checked=%d"
          % (live["violations"], live["files"], live["checked"]))
    stale = M.missing_references()["staleFixtures"]
    check("sl8 no fixture marker in the real tree sits on a line naming a file "
          "that exists", stale == [], repr(stale))


# --- (ef) every shipped agent runs at effort high or above ----------------------
_EFFORT_RANK = {"low": 0, "medium": 1, "high": 2, "xhigh": 3, "max": 4}


def _effort_problems(agents_dir):
    """One line per agent file whose frontmatter `effort` is absent, unknown or
    below high. An empty directory is itself a problem: no agents read must not
    look like every agent passing."""
    names = sorted(n for n in os.listdir(agents_dir) if n.endswith(".md"))
    if not names:
        return ["%s: no agent files found" % agents_dir]
    problems = []
    for name in names:
        with open(os.path.join(agents_dir, name), "r", encoding="utf-8") as fh:
            text = fh.read()
        head = text.split("\n---", 1)[0] if text.startswith("---") else ""
        effort = _frontmatter(head, "effort")
        if effort == "":
            problems.append("%s: no effort declared" % name)
        elif effort not in _EFFORT_RANK:
            problems.append("%s: unknown effort %r" % (name, effort))
        elif _EFFORT_RANK[effort] < _EFFORT_RANK["high"]:
            problems.append("%s: effort %s is below high" % (name, effort))
    return problems


def _agent_effort_cases(check):
    live = _effort_problems(os.path.join(
        M.REPO_ROOT, M.PLUGIN_REL.replace("/", os.sep), "agents"))
    check("every agent under plugins/audit/agents declares effort high or above, "
          "and an agent declaring medium or none is reported by file (live: %r)"
          % (live,), live == [])

    def fixture(files):
        tmp = tempfile.mkdtemp(prefix="qg-ef-")
        for name, effort in files:
            line = "" if effort is None else "effort: %s\n" % effort
            _write(tmp, name, "---\nname: x\n%smodel: haiku\n---\nbody effort: low\n"
                   % line)
        return tmp

    out = {}
    for label, files in (
            ("allow", [("a.md", "high"), ("b.md", "xhigh"), ("c.md", "max")]),
            ("medium", [("a.md", "high"), ("m.md", "medium")]),
            ("low", [("l.md", "low")]),
            ("none", [("n.md", None)]),
            ("typo", [("t.md", "hgih")]),
            ("empty", [])):
        tmp = fixture(files)
        try:
            out[label] = _effort_problems(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    check("ef2 THE ALLOW CASE: high, xhigh and max are quiet, so the ranking "
         "is not a string compare: %r" % (out["allow"],), out["allow"] == [])
    check("ef3 medium, low and a missing effort are each reported once, by file: "
          "%r" % ((out["medium"], out["low"], out["none"]),),
          len(out["medium"]) == 1 and out["medium"][0].startswith("m.md")
          and len(out["low"]) == 1 and out["low"][0].startswith("l.md")
          and len(out["none"]) == 1 and out["none"][0].startswith("n.md"))
    check("ef4 an unknown effort word and an empty directory are problems, never "
          "a clean pass: %r" % ((out["typo"], out["empty"]),),
          len(out["typo"]) == 1 and len(out["empty"]) == 1)


# --- (ea) no agent or command names the retired executor agent ------------------
# The writer is a headless session (`run-agent-session.py --role writer`) and the
# reviewer a session started from its definition, so a command that says "an Agent
# per subject" for the writer, or a definition naming `audit-executor`, describes
# a dispatch the driver no longer prints. `audit-executor` is the one name whose
# `agents/` file is deleted: a surviving mention is a pointer at nothing.
_EA_NAMES = ("audit-executor", "an Agent per subject")


def _ea_hits(plugin_dir):
    """`(hits, files)` - every `(relative path, name)` where a markdown file under
    `agents/` or `commands/` of `plugin_dir` carries a retired name, and how many
    files were read. `files` rides beside the list because an empty list over a
    directory that was never read is a pass that asserted nothing."""
    hits, files = [], 0
    for sub in ("agents", "commands"):
        folder = os.path.join(plugin_dir, sub)
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
            if not name.endswith(".md"):
                continue
            with open(os.path.join(folder, name), "r", encoding="utf-8") as fh:
                text = fh.read()
            files += 1
            hits += [(sub + "/" + name, w) for w in _EA_NAMES if w in text]
    return hits, files


def _executor_agent_cases(check):
    live_dir = os.path.join(M.REPO_ROOT, M.PLUGIN_REL.replace("/", os.sep))
    live, live_files = _ea_hits(live_dir)
    check("ea1 no file under plugins/audit/agents or plugins/audit/commands names the "
          "executor agent or 'an Agent per subject' for the writer, over files that "
          "were read: %r" % (live,), live == [] and live_files > 0)
    check("ea2 the executor agent's definition is gone, and the reviewer's is not "
          "the one that went with it",
          not os.path.exists(os.path.join(live_dir, "agents", "audit-executor.md"))
          and os.path.exists(os.path.join(live_dir, "agents", "audit-reviewer.md")))
    tmp = tempfile.mkdtemp(prefix="qg-ea-")
    try:
        _write(tmp, "agents/audit-reviewer.md",
               "---\nname: audit-reviewer\n---\nfixes are separate writer sessions.\n")
        _write(tmp, "commands/run.md", "- `dispatch` -> the run: line, never an Agent.\n")
        allow = _ea_hits(tmp)
        _write(tmp, "commands/next.md", "- `dispatch` -> an Agent per subject.\n")
        _write(tmp, "agents/audit-reviewer.md", "fixes are separate audit-executor runs.\n")
        red = _ea_hits(tmp)
        empty = _ea_hits(os.path.join(tmp, "nowhere"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check("ea3 THE ALLOW CASE: a reviewer definition and a run line that say writer "
          "session, and 'never an Agent', are quiet over files that were read: %r"
          % (allow,), allow == ([], 2))
    check("ea4 either retired name is reported by file and name, one entry each: %r"
          % (red,), red == ([("agents/audit-reviewer.md", "audit-executor"),
                             ("commands/next.md", "an Agent per subject")], 3))
    check("ea5 a directory that does not exist reads no file, so the scan cannot "
          "answer clean over nothing: %r" % (empty,), empty == ([], 0))
    _executor_doc_cases(check, live_dir)


# The reference documents and the README describe the same writer the commands do: a
# session the drive starts, whose last message the drive files. What follows names the
# retired dispatch and the retired filing verb; `file-return` and `done --from-return`
# are NOT in it, because they are the drive's own steps and stay.
_ED_PATTERNS = (
    ("the executor agent", r"audit-executor|executor agent|an Agent per subject"),
    ("the executor brief", r"executor brief|brief[^\n]{0,80}--role executor"),
    ("the removed submit verb", r"drive-phase\.py\W+submit|`submit`|submit block|submit <"),
    ("writerModel as the headless condition",
     r"[Uu]nder `executor\.writerModel`|[Ww]ith `executor\.writerModel` set"),
)


def _ed_hits(plugin_dir):
    """`(hits, files)` - every `(relative path, label)` where `reference/*.md` or
    `README.md` of `plugin_dir` matches a retired description, and how many files
    were read (an empty list over files never read asserts nothing)."""
    paths = []
    folder = os.path.join(plugin_dir, "reference")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        if name.endswith(".md"):
            paths.append(("reference/" + name, os.path.join(folder, name)))
    paths.append(("README.md", os.path.join(plugin_dir, "README.md")))
    hits, files = [], 0
    for rel, path in paths:
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        files += 1
        hits += [(rel, label) for label, rx in _ED_PATTERNS if re.search(rx, text)]
    return hits, files


def _executor_doc_cases(check, live_dir):
    live, live_files = _ed_hits(live_dir)
    check("ed1 no reference/ document or README names the executor agent, the "
          "executor brief or drive-phase.py submit, over files that were read: %r"
          % (live,), live == [] and live_files > 1)
    tmp = tempfile.mkdtemp(prefix="qg-ed-")
    try:
        _write(tmp, "README.md", "The drive files the claim through `file-return`, "
               "and `done --from-return` closes on it.\n")
        _write(tmp, "reference/a.md", "The writer is a session on the task's own model.\n")
        allow = _ed_hits(tmp)
        _write(tmp, "reference/a.md", "Spawn the executor agent; hand it the executor brief.\n")
        _write(tmp, "reference/b.md", "run `drive-phase.py submit` after.\n")
        _write(tmp, "reference/c.md", "Under `executor.writerModel` the writer is headless.\n")
        red = _ed_hits(tmp)
        empty = _ed_hits(os.path.join(tmp, "nowhere"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check("ed2 THE ALLOW CASE: file-return and done --from-return named as the "
          "drive's steps are quiet over files that were read: %r" % (allow,),
          allow == ([], 2))
    check("ed3 each retired description is reported by file and label: %r" % (red,),
          red == ([("reference/a.md", "the executor agent"),
                   ("reference/a.md", "the executor brief"),
                   ("reference/b.md", "the removed submit verb"),
                   ("reference/c.md", "writerModel as the headless condition")], 4))
    check("ed4 a plugin directory that does not exist reads no file: %r" % (empty,),
          empty == ([], 0))
    tmp = tempfile.mkdtemp(prefix="qg-ed-")
    try:
        _write(tmp, "reference/m.md", "a task run on any other route is asked for no "
               "clause and checked against none.\n")
        quiet = _ed_hits(tmp)
        _write(tmp, "reference/m.md", "the executor\nsubagent filing through `submit` is "
               "asked for no clause and checked against none.\n")
        stale = _ed_hits(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    check("ed5 ed1 is the live guard over the shipped documents; this case only "
          "records why ed1 once went red, over two fixtures it writes itself: the "
          "Acceptance paragraph's retired sentence is reported as the removed "
          "submit verb, and its route-neutral rewrite is quiet: %r" % ((quiet, stale),),
          quiet == ([], 1)
          and stale == ([("reference/m.md", "the removed submit verb")], 1))


def _grep_hits(root, pattern, pathspecs):
    """`(exit code, [file, ...])` of `git grep -l` over `pathspecs` under `root`,
    untracked files included, so a file a task has not added yet is read too. Exit 1
    is git's "no match" and is the only clean answer; anything else is a failure to
    ask, which the caller reads as one."""
    proc = subprocess.run(["git", "-C", root, "grep", "--untracked", "-l", "-e", pattern,
                           "--"] + list(pathspecs),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return proc.returncode, sorted(proc.stdout.decode("utf-8", "replace").split())


def _executor_name_cases(check):
    """The tooling and the usage and policy docstrings name no executor agent.

    The pathspecs are the surfaces this line of work has emptied: every file under
    `tools/`, and the two scripts whose docstrings used the agent as their example.
    The rest of the plugin is emptied surface by surface, each widening this list.
    """
    name = "audit" + "-executor"
    specs = ("tools", M.PLUGIN_REL + "/scripts/usage",
             M.PLUGIN_REL + "/scripts/governance/_policy.py")
    code, hits = _grep_hits(M.REPO_ROOT, name, specs)
    check("nx1 no tool, usage script or policy docstring names the removed executor "
          "agent (git grep exit %d, hits %r)" % (code, hits), code == 1 and hits == [])
    # The control: the same pathspecs, asked for a word they certainly hold, answer
    # with a hit. Without it a mistyped pathspec reads as the clean sheet above.
    code, hits = _grep_hits(M.REPO_ROOT, "safe_stdio", specs)
    check("nx2 the pathspecs reach files at all: a word they hold is found "
          "(exit %d, %d file(s))" % (code, len(hits)), code == 0 and len(hits) >= 3)
    tmp = tempfile.mkdtemp(prefix="qg-nx-")
    try:
        _harness.git(None, "init", "-q", tmp, prefix=("git",))
        _write(tmp, "tools/x.py", "# agent: %s\n" % (name,))
        _write(tmp, "plugins/other.md", "%s\n" % (name,))
        code, hits = _grep_hits(tmp, name, ("tools",))
        check("nx3 THE RED TWIN: a file under a listed pathspec that names the agent "
              "is reported by path, and one outside the list is not: %r"
              % ((code, hits),), code == 0 and hits == ["tools/x.py"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _miss_module():
    """`tools/measure-affected-miss.py`, loaded by path: its name is not importable."""
    import importlib.util
    path = os.path.join(M.REPO_ROOT, "tools", "measure-affected-miss.py")
    spec = importlib.util.spec_from_file_location("measure_affected_miss_refs", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _affected_regression_cases(check):
    """(ar) The fixed regression set: every recorded (changed paths, red suite)
    pair is named by the selector in this checkout, and a selector that drops one
    pair's suite is refused for exactly that pair."""
    mam = _miss_module()
    set_path = os.path.join(M.REPO_ROOT, mam.REGRESSIONS_REL)
    pairs, error = mam.load_regressions(set_path)
    check("ar0 the committed regression set reads, and holds pairs: %r" % (error,),
          error is None and len(pairs) > 0)
    if error:
        return
    related = mam.current_related()
    seen = {}

    def real(paths):
        key = tuple(paths)
        if key not in seen:
            seen[key] = related(paths)
        return seen[key]

    out = io.StringIO()
    rc = mam.check_regressions(set_path, out, related=real)
    check("ar1 the regression set is green against today's selector: every pair's "
          "red suite is listed for its changed paths: %r" % (out.getvalue()[-600:],),
          rc == 0 and mam.regression_misses(pairs, real) == []
          and out.getvalue().count("MISS ") == 0)
    victim = pairs[len(pairs) // 2]

    def narrowed(paths):
        listed = real(paths)
        if list(paths) == list(victim["changed"]):
            return [p for p in listed if p != victim["red"]]
        return listed

    out = io.StringIO()
    rc = mam.check_regressions(set_path, out, related=narrowed)
    missed = mam.regression_misses(pairs, narrowed)
    expect = [p for p in pairs if p["changed"] == victim["changed"]
              and p["red"] == victim["red"]]
    check("ar2 THE RED TWIN: a selector stub that drops one recorded pair's suite is "
          "refused, naming that pair and no other: %r" % (missed,),
          rc == 1 and len(missed) == len(expect) >= 1
          and all(m["red"] == victim["red"] and m["changed"] == victim["changed"]
                  for m in missed)
          and out.getvalue().count("MISS ") == len(expect))
    absent = [(p.get("commit"), q) for p in pairs
              for q in list(p["changed"]) + [p["red"]]
              if not os.path.isfile(os.path.join(M.REPO_ROOT, q))]
    check("ar3 every pair in the set names changed paths and a red suite that exist "
          "in the tree: %r" % (absent[:5],), absent == [])
    tmp = tempfile.mkdtemp()
    try:
        fake = os.path.join(tmp, "set.json")
        with open(fake, "w", encoding="utf-8") as fh:
            json.dump({"pairs": [{"commit": "0000000deadbeef", "changed": ["tools/affected.py"],
                                  "red": "tests/test__affected_tests.py"}]}, fh)
        got, err = mam.load_regressions(fake)
        check("ar4 a pair whose commit resolves nowhere still reads: the commit is "
              "provenance, the paths and the suite are the data: %r" % (err,),
              err is None and len(got) == 1)
        with open(fake, "w", encoding="utf-8") as fh:
            json.dump({"pairs": [{"commit": "0000000deadbeef", "changed": ["tools/affected.py"]}]}, fh)
        got, err = mam.load_regressions(fake)
        check("ar5 ...and the twin: a pair naming no red suite is refused, by index, "
              "rather than read as selected: %r" % (err,),
              got is None and err is not None and "pair 0" in err)
        with open(fake, "w", encoding="utf-8") as fh:
            json.dump({"pairs": []}, fh)
        got, err = mam.load_regressions(fake)
        check("ar6 an emptied set is refused, never read as green: %r" % (err,),
              got is None and "holds no pair" in (err or ""))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest():
    def body(check):
        _cases(check)
        _harness.stage(check, "ef-block", _agent_effort_cases)
        _harness.stage(check, "prk-block", _phase_key_cases)
        _harness.stage(check, "fa-block", _followed_anchor_cases)
        _harness.stage(check, "sl-block", _split_literal_cases)
        _harness.stage(check, "ea-block", _executor_agent_cases)
        _harness.stage(check, "nx-block", _executor_name_cases)
        _harness.stage(check, "ar-block", _affected_regression_cases)
    return _harness.run(body)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__refs.py --selftest\n")
    raise SystemExit(2)
