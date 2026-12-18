#!/usr/bin/env python3
"""
The identity of a tree at a moment, and whether a later tree is still that one.

WHY THIS IS A MODULE AND NOT A SECOND ANSWER. `run-test-gate.py` already had to
solve this for its own rows: a gate verdict is about a STATE, and `head` alone
cannot name that state because a task gate runs before the task commit. Its
answer is three fields - HEAD, a digest of the declared work, and a digest of
WHICH paths were dirty - each carried with the basis that bounds it. Those
functions are MOVED here unchanged rather than copied, so the fingerprint a gate
row records and the stamp an orchestrator carries in a report are the same
arithmetic over the same bytes. A second expression of "which tree was this"
would BE a second tree identity, and the first thing two of those do is disagree.

THE SECOND QUESTION IS: given a stamp taken earlier, is the tree still the one it
names? That is `compare()`, and its answer has THREE words and not two. `current`
and `stale` are the two a reader expects; `unestablished` is the one this tree's
vocabulary insists on - `porcelain()`'s None below, the doctor's
`running_plugin_verdict`, `_evidence_io`'s null check count are all the same
refusal, that a question which could not be asked must never be reported as the
comfortable answer. A stamp graded against a directory git will not describe is
not a stamp that matched.

AND THE THIRD IS THE ONE THE THREE FIELDS ABOVE CANNOT ANSWER: are the BYTES the
same? `content_digest()` is that question, and it exists because the fields above
were asked to carry a decision they cannot support - a verdict repeated instead
of re-measured. `DIRTY_LIMIT` below is why: a digest over which paths were dirty
says nothing about what is in them. So the content identity is built from a
different pair of git questions, and it reads file bytes rather than status words.

IT IS ALSO THE STAMP'S FOURTH FIELD, `content`. It was once kept out of the stamp
on the premise that it was expensive, and the premise did not survive being
measured: on 2026-10-06, twice a few minutes apart, `content_digest` took about
what the three older fields took together, on this repository with a handful of
dirty paths and on a clone with several hundred, so folding it in roughly doubles
a `take` that already costs a fraction of a second. `CONTENT_READ_LIMIT` bounds
the worst case with a refusal rather than a slow answer. What the field buys is
the case a shared tree produces all day: a sibling executor rewriting a file this
task does not declare, which the three older fields cannot see. The gate row
keeps its three fields - `tested_state` is unchanged - and the content field
lives in the stamp alone.

AND A STALE ANSWER NAMES THE FIELD THAT MOVED. "Stale" on its own sends a reader
back to re-run everything; HEAD having moved, the declared work having changed,
some path's dirty status having changed and some undeclared file's bytes having
changed are different repairs, and the comparison already knows which of them
happened - down to the path, for the last one, while the dirty set is small
enough for the stamp to list.

WHAT A STAMP DOES NOT ESTABLISH IS PRINTED BESIDE IT, in `FIELD_LIMIT` below.
`DIRTY_LIMIT` is inherited rather than softened: the dirty digest records WHICH
paths were dirty, never their contents, so a rewrite of an already-dirty file
outside the declared scope moves nothing in THAT field. The `content` field is
what moves, and a bounded per-path list beside it lets the comparison name the
path; `CONTENT_LIMIT` says what that field does not reach. A version-1 stamp has
no content field, and its comparison says so rather than reading as complete.

AND A COMMIT HAS THE SAME IDENTITY A CLEAN CHECKOUT OF IT HAS, which is
`commit_digest()`: the content question asked of a tree nobody checked out, so a
recorded run can be settled by content rather than by sha. It is the same payload
through the same arithmetic, which is why equality with `content_digest()` is the
case that guards it.

This module carries no `--selftest` of its own; its cases live in
`tests/test__tree_stamp.py`.
"""

import hashlib
import json
import os
import subprocess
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

import _journal_io  # noqa: E402  (the ONE canonical spelling and file digest)
import _loader  # noqa: E402  (load_hooks_config: the one door between git's path base and the plan's)
import _manifest_vocab as _vocab  # noqa: E402  (one reading of a `files` entry's line suffix)


# --- the tree as git describes it ---------------------------------------------
def porcelain(project):
    """`git status --porcelain -uall` as a set of lines, or None when git cannot answer.

    None is NOT an empty tree. A repository git refuses to describe is a basis
    this module does not have, and reporting that as "nothing changed" would be
    the false clean sheet the whole file exists to prevent.

    `-uall` IS THAT SAME REFUSAL, ONE CAUSE OVER. Git collapses a WHOLLY
    UNTRACKED directory to a single `?? dir/` entry, so without the flag a
    fix-in-place gate that CREATES a file inside one moves no line at all and the
    bracket answers `treeMutated == []` -- the value that means KNOWN CLEAN. That
    is not a corner: a subject tree nobody has committed yet, a first audit run,
    a brand-new source directory are all exactly it. Every other porcelain reader
    in this plugin already passes the flag and says why beside it
    (`_journal_io._git_status_sets`, `_scoped_commit.uncommitted`,
    `guard-bash-writes`);
    this was the reader that did not.

    AND IT DOES NOT MAKE THE BRACKET CONTENT-AWARE, which is the reading the flag
    invites and the one to refuse. Porcelain reports STATUS, never bytes: a file
    that was ALREADY untracked keeps its one `?? path` entry when a gate REWRITES
    it, with the flag exactly as without it. So a rewrite of an already-untracked
    file is invisible to this comparison either way -- `DIRTY_LIMIT` states the
    matching limit for an already-dirty TRACKED file further down -- and the
    limit is pinned by a case of its own, so nobody can read the flag as having
    repaired what it did not touch.

    EVERY PATH IS IN PLAN SPELLING. Git prints status from the checkout's top,
    and every reader of these lines compares them with the project's spelling -
    the declared files, the recorder's exclusions, a runner's own output. So
    each line's path is rebased once here through `_config.git_to_plan`, and a
    project that is its own checkout keeps git's lines unchanged.
    """
    try:
        out = subprocess.run(["git", "-C", project, "status", "--porcelain",
                              "-uall"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=60)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    lines = set(ln for ln in out.stdout.decode("utf-8", "replace").splitlines()
                if ln.strip())
    hc = _loader.load_hooks_config(modname="audit__config")
    top = hc.checkout_top(project)
    if top is None:
        return None
    if top == os.path.realpath(os.path.abspath(project)):
        return lines
    return set(_plan_line(hc, ln, top, project) for ln in lines)


def _plan_line(hc, line, top, project):
    """One porcelain line with each path it names rebased to plan spelling -
    a rename's two halves each, a quoted path inside its quotes."""
    def spelled(part):
        if len(part) > 1 and part.startswith('"') and part.endswith('"'):
            return '"%s"' % (hc.git_to_plan(part[1:-1], top, project),)
        return hc.git_to_plan(part, top, project)
    return line[:3] + " -> ".join(spelled(p) for p in line[3:].split(" -> "))


# --- what state was actually tested -------------------------------------------
# `head` cannot answer this and never could. A TASK gate runs BEFORE the task
# commit, so a run executes against HEAD plus staged edits plus unstaged ones plus
# untracked files: two failed retries at one HEAD were indistinguishable, which
# defeats the point of recording retries. So `head` is demoted to what it actually
# is and a digest of the DECLARED work is recorded beside it.
#
# NOT A SECOND HASHING SUBSYSTEM. `_journal_io.canonical` is the one spelling this
# tree hashes with and `_journal_io.file_hash` is the one file digest; both are
# reused verbatim. What is new here is only WHICH bytes get fed to them.
HEAD_BASIS = ("repository HEAD at execution time; it does not identify the "
              "tested state, because a task gate runs before the task commit")

# THE LIMIT EACH FIELD CARRIES, AS A CONSTANT AND NOT AS A DOCSTRING SENTENCE.
# These are PRINTED - beside the stamp when it is taken and beside the field when
# it moves - and a docstring nobody renders would be a second statement of the
# same limit, free to drift from the one a reader actually sees. So the functions
# below point here rather than restating it.
SCOPE_LIMIT = ("the declared files' contents, exactly and nothing wider: two "
               "stamps sharing this digest measured identical declared-file "
               "contents, and a differing one means the declared work changed")
DIRTY_LIMIT = ("WHICH paths were dirty, never their contents. Editing an "
               "already-dirty file outside the declared scope moves neither "
               "this nor the scope digest, so this is a retry discriminator "
               "and not a reproducible snapshot of the repository")


def _head(project):
    """The short HEAD sha, or None when git will not say.

    None rather than a placeholder, for `porcelain`'s reason: a repository git
    cannot describe has not got a HEAD this run can name, and inventing one would
    put a false anchor on a real row."""
    try:
        out = subprocess.run(["git", "-C", project, "rev-parse", "--short", "HEAD"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=60)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", "replace").strip() or None


def _digest(payload):
    """`sha256:<hex>` over one canonical spelling of `payload`, or None.

    The prefix is `file_hash`'s, so a reader meets one shape for every digest a
    row carries rather than having to know which field wears one."""
    try:
        return "sha256:" + hashlib.sha256(
            _journal_io.canonical(payload).encode("utf-8")).hexdigest()
    except Exception:
        return None


def _files_under(project, directory):
    """The files git lists under `directory` - tracked and untracked-not-ignored
    - project-relative, or None when git will not say.

    A declared DIRECTORY has no bytes of its own: `file_hash` reads it as
    missing, so hashing the entry would say nothing about any file inside it.
    Its members are what the work declares, and git is asked for them rather
    than a walk written here, for `content_digest`'s reason - a second answer
    to "which files count" is the thing this module exists to prevent. Tracked
    entries are listed even when deleted, so a deletion under the directory
    moves the digest as a missing file.
    """
    fields = _git_fields(project, ("ls-files", "-z", "--cached", "--others",
                                   "--exclude-standard", "--", directory))
    if fields is None:
        return None
    hc = _loader.load_hooks_config(modname="audit__config")
    return sorted(set(hc.git_to_plan(f, project, project, cwd=project)
                      .replace("\\", "/") for f in fields))


def scope_digest(project, owns, excluded=None):
    """`(digest, basis)` for the DECLARED work as it stands right now.

    EXACT FOR THE DECLARED SCOPE and nothing wider, which is the whole claim, and
    `SCOPE_LIMIT` is that sentence in the words the output prints.

    THE SCOPE IS `declared_scope(owns)`, the one normalisation, and a directory
    in it is expanded into the files git lists under it. `excluded` is the
    paths the caller's own recorder writes - `_evidence_io.recorded_paths`: the
    plan, the journal and the filed returns - and they are left out: a gate run
    is recorded AFTER this digest is taken and rewrites the manifest it is
    recorded in, so a task declaring that file would otherwise read as changed
    by its own recording, for ever.

    A MISSING FILE HASHES AS NULL RATHER THAN BEING DROPPED. Absent is itself
    evidence about the state under test, and skipping it would let a scope of
    three files and a scope of two share a digest. A file that IS on disk and
    still hashes as null is the opposite case: its bytes are unknown, and a null
    there would compare equal to the next null - so the digest is None, the
    comparison `unanswerable`, and the basis names the file.

    None when nothing is declared, the shape `coverage()` already uses one
    question over: a digest of an empty list is a real digest that would compare
    equal across every such run and read as agreement.
    """
    declared = declared_scope(owns)
    if not declared:
        return None, ("the work under test declares no files, so there is "
                      "nothing to fingerprint")
    drop = _outside(excluded)
    files, hollow, left_out = set(), set(), []
    for rel in declared:
        if drop(rel):
            left_out.append(rel)
            continue
        if os.path.isdir(os.path.join(project, rel)):
            members = _files_under(project, rel)
            if members is None:
                return None, ("git would not list the files under the declared "
                              "directory %s, so the declared work cannot be "
                              "fingerprinted" % (rel,))
            kept = [m for m in members if not drop(m)]
            # A DIRECTORY GIT LISTS NOTHING UNDER is a defined entry, `[dir,
            # []]`: its absence of files is the state under test, and a digest
            # over nothing would be None on both sides and never agree.
            if not kept:
                hollow.add(rel)
            files.update(kept)
            continue
        files.add(rel)
    entries, missing = [], 0
    for rel in sorted(files | hollow):
        if rel in hollow and rel not in files:
            entries.append([rel, []])
            continue
        absolute = os.path.join(project, rel)
        digest = _journal_io.file_hash(absolute)
        if digest is None and os.path.lexists(absolute):
            return None, ("%s is on disk and could not be read, so the declared "
                          "work cannot be fingerprinted" % (rel,))
        if digest is None:
            missing += 1
        entries.append([rel, digest])
    counted = len(entries) - len(hollow)
    basis = ("%d declared file(s); %d read, %d missing"
             % (counted, counted - missing, missing))
    if hollow:
        basis = ("%s; %d declared director(ies) git lists no file under, "
                 "hashed as empty: %s" % (basis, len(hollow),
                                          _output.some_of(sorted(hollow))))
    if left_out:
        basis = ("%s; %d declared path(s) this recorder writes itself were left "
                 "out: %s" % (basis, len(left_out), _output.some_of(left_out)))
    if not entries:
        return None, basis
    return _digest(entries), basis


def scope_list_digest(owns, excluded=None):
    """A digest of the declared LIST, or None when nothing is declared.

    Kept apart from `scope_digest` so a reader can tell a scope that was
    changed - an entry added or dropped - from files that were edited: both move
    the content digest, and they are different repairs to name.
    """
    drop = _outside(excluded)
    declared = [rel for rel in declared_scope(owns) if not drop(rel)]
    return _digest(declared) if declared else None


def _porcelain_paths(line):
    """The path(s) one `status --porcelain` line names: one, or a rename's two.

    A path git QUOTES is read without its quotes and with its escapes left in,
    so an escaped byte inside a recorder prefix keeps that line IN the digest -
    the direction that reads stale rather than inventing a match."""
    return [p.strip().strip('"') for p in line[3:].split(" -> ")]


def dirty_digest(before, excluded=None):
    """`(digest, basis)` over the porcelain lines taken BEFORE the run.

    Reuses the snapshot a caller already holds, so this costs no extra git call
    at all.

    `excluded` is the paths the caller's own recorder writes, matched by
    `_outside` - the one predicate the content field also leaves them out by -
    and a line is dropped only when EVERY path it names is under one of them, so
    a rename out of the recorder's directory still counts. A stamp passes it: a
    filed return or a recorded gate between a stamp and its comparison is the
    orchestrator's own bookkeeping, and left in it made every stamp stale. The
    basis names how many lines were left out, and a set with nothing excluded
    digests exactly as before.

    WHAT IT DOES AND DOES NOT SAY is `DIRTY_LIMIT` above, which is the sentence
    the stamp prints; the limit is pinned by a case rather than left for a reader
    to discover.
    """
    if before is None:
        return None, "git could not describe the tree, so it has no fingerprint"
    drop = _outside(excluded)
    kept = sorted(ln for ln in before
                  if not all(drop(p) for p in _porcelain_paths(ln)))
    basis = ("git described the tree before the run; %d dirty path(s)"
             % (len(kept),))
    if len(kept) != len(before):
        basis = ("%s; %d more the caller's recorder writes were left out"
                 % (basis, len(before) - len(kept)))
    return _digest(kept), basis


def tested_state(project, owns, before, excluded=None, dirty_excluded=None):
    """The three identity fields, each with the basis that bounds it, plus the
    digest of the declared list itself (`scope_list_digest`).

    `excluded` reaches `scope_digest` and nothing else; the gate runner passes
    the paths its recorder writes, and the committer that grades the row passes
    the same set. `dirty_excluded` reaches `dirty_digest` and is passed by
    `take` alone: a gate row's dirty digest was recorded over the whole status,
    and the committer grading it has to reach the same bytes."""
    scope, sbasis = scope_digest(project, owns, excluded=excluded)
    dirty, dbasis = dirty_digest(before, excluded=dirty_excluded)
    return {"head": _head(project), "headBasis": HEAD_BASIS,
            "scopeDigest": scope, "scopeBasis": sbasis,
            "scopeListDigest": scope_list_digest(owns, excluded=excluded),
            "dirtyDigest": dirty, "dirtyBasis": dbasis}


# --- the content identity: every byte git reports ------------------------------
# WHY NOT THE THREE FIELDS ABOVE. `DIRTY_LIMIT` says it in the words the stamp
# prints: that digest records WHICH paths were dirty and never their contents,
# and `SCOPE_LIMIT` is exact for the declared files and silent about everything
# else. Both are retry discriminators, which is all a gate row needed of them.
# A caller that skips work because "this tree was measured already" needs the
# other question, and answering it off those fields would skip a re-run after a
# real edit to any file the work does not declare.
#
# BUILT FROM WHAT GIT REPORTS, NEVER FROM A WALK WRITTEN HERE. A walk has to
# re-derive which files are ignored, and a second expression of "which files
# count" is the thing this module exists to prevent. Two questions, both of them
# git's own:
#
#   * `ls-files -s` is the INDEX - one entry per tracked path, carrying the blob
#     git already hashed. It covers a staged edit as well as a committed one,
#     which `rev-parse HEAD` cannot: a gate runs before the task commit, and on a
#     staged tree HEAD is not what the commands read.
#   * `ls-files --modified --deleted --others --exclude-standard` is everything
#     the worktree says differently from that index, with the ignore rules
#     applied by git. Those paths are the only ones whose BYTES are read, so the
#     cost is the size of the diff and not the size of the repository.
#
# THE TWO ARE ASKED AS ONE LISTING, `-t` telling them apart (`_LISTED`): git
# tags every line with the list it came from, and a cached entry keeps the very
# `ls-files -s` spelling behind its tag, so one process reads both halves at one
# moment. A tag this file does not know is a refusal, never a line skipped.
#
# AND BOTH ARE ASKED WITH `-z`. Git QUOTES a path it will not print raw - a
# control byte, a quote, and under the default `core.quotePath` every non-ASCII
# byte as an octal escape - so a reader of the unseparated output needs an
# unquoting rule, and a second such rule is a second answer about which file is
# which. NUL-separated output is printed verbatim and there is nothing to undo.
CONTENT_LIMIT = ("the bytes git reports from this directory: the index entry of "
                 "every tracked path, and the current content of every path git "
                 "names as differing from that index or as untracked and not "
                 "ignored. It does not reach a file git ignores, the inside of "
                 "a submodule, a package installed outside the tree, an "
                 "environment variable, the clock or the network")

# How many differing paths this identity will open before it refuses to answer.
# A REFUSAL RATHER THAN A SLOW ANSWER: the set is "everything git calls modified
# or untracked", which on a tree carrying an unignored dependency directory has
# no bound at all - and an identity that costs more than the measurement it saves
# is not one worth taking. Refusing leaves the caller measuring, which is the
# direction that cannot produce a wrong verdict.
CONTENT_READ_LIMIT = 4000

# One version in front of every identity this module mints. A later spelling of
# the payload would otherwise be free to collide with this one, and a collision
# here is a verdict repeated over a tree it was never taken on.
IDENTITY_VERSION = 1

# `ls-files -t`'s tags, by the half of `_content_reading` each line belongs to:
# the index (a cached entry, a skip-worktree one, a stage of an unmerged one)
# and what differs from it (modified, removed, untracked and not ignored).
_LISTED = {"H": "index", "S": "index", "M": "index",
           "C": "differing", "R": "differing", "?": "differing"}


def _git_fields(project, args):
    """git's NUL-separated output as a list of fields, or None when it will not
    answer.

    None for `porcelain`'s reason and with its force: an empty list is a real
    answer about a real tree, and handing one back for a directory git refused to
    describe is the false clean sheet this file is against.
    """
    try:
        out = subprocess.run(["git", "-C", project] + list(args),
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=120)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return [f for f in out.stdout.decode("utf-8", "replace").split("\0") if f]


def _outside(excluded):
    """A predicate: is this path under one of `excluded`?

    Prefix matching on a SEGMENT boundary, so `docs/audit` does not swallow
    `docs/audit-notes.md` - a silent widening here would drop real source out of
    the identity and is the direction that produces a wrong match.
    """
    prefixes = [p.strip("/") for p in (excluded or [])
                if isinstance(p, str) and p.strip()]

    def _drop(path):
        return any(path == pre or path.startswith(pre + "/") for pre in prefixes)
    return _drop


def _left_out(excluded):
    """The exclusion list as it travels inside a digest: sorted, deduplicated,
    blanks and non-strings gone - one spelling for both readings of a tree."""
    return sorted(set(p for p in (excluded or [])
                      if isinstance(p, str) and p.strip()))


def _plan_spelling(project):
    """A function turning one path git printed from `project` into the plan's spelling.

    The listing prints from its cwd, the project - said so to the pair.
    """
    hc = _loader.load_hooks_config(modname="audit__config")

    def spelled(path):
        return hc.git_to_plan(path, project, project, cwd=project)
    return spelled


def _tracked_entries(entries, spelled, drop):
    """`(tracked, problem)` - `ls-files -s` entries as sorted `[path, head]` pairs.

    The one place an index entry becomes a tracked pair, shared by the worktree
    reading and the commit reading so the two cannot come to spell it two ways.
    An entry with no tab is a refusal, never a skip.
    """
    tracked = []
    for entry in entries:
        head, sep, path = entry.partition("\t")
        if not sep:
            # REFUSED, NOT SKIPPED. Every `ls-files -s` entry carries a tab, so
            # one that does not means this output is not the output being read -
            # and dropping it would quietly narrow the identity to whatever git
            # happened to print.
            return None, ("git printed an index entry with no path in it (%r), "
                          "so this tree was not read whole" % (entry[:60],))
        path = spelled(path)
        if drop(path):
            continue
        tracked.append([path, head])
    return sorted(tracked), None


def _content_reading(project, excluded):
    """`(reading, problem)` - the entries `content_digest` hashes, read ONCE.

    `reading` is `{tracked, current, left_out}`; `problem` is the sentence when
    git would not answer or the differing set is over `CONTENT_READ_LIMIT`, and
    then `reading` is None. Split out so the stamp can keep a per-path list AND
    the digest off one reading of the tree: two readings could describe two
    moments, and a second hashing of the same files would be a second content
    identity.
    """
    drop = _outside(excluded)
    listed = _git_fields(project, ("ls-files", "-z", "-t", "-s", "--cached",
                                   "--modified", "--deleted", "--others",
                                   "--exclude-standard"))
    if listed is None:
        return None, ("git would not list this tree, so its content is not "
                      "established and nothing measured on it can be repeated")
    index, differing = [], []
    for line in listed:
        half = _LISTED.get(line[:1]) if line[1:2] == " " else None
        if half is None:
            return None, ("git printed a listing line with no tag this file "
                          "reads (%r), so this tree was not read whole"
                          % (line[:60],))
        if half == "index":
            index.append(line[2:])
            continue
        if line[:1] == "?":
            differing.append(line[2:])
            continue
        _stage, sep, path = line[2:].partition("\t")
        if not sep:
            return None, ("git printed a differing entry with no path in it "
                          "(%r), so this tree was not read whole" % (line[:60],))
        differing.append(path)
    spelled = _plan_spelling(project)
    differing = [spelled(p) for p in differing]
    tracked, problem = _tracked_entries(index, spelled, drop)
    if tracked is None:
        return None, problem
    paths = sorted(set(p for p in differing if not drop(p)))
    if len(paths) > CONTENT_READ_LIMIT:
        return None, ("%d path(s) differ from the index or are untracked, which "
                      "is more than this identity opens; the tree's content is "
                      "left unestablished rather than half-read"
                      % (len(paths),))
    current = [[p, _journal_io.file_hash(os.path.join(project, p))]
               for p in paths]
    return {"tracked": tracked, "current": current,
            "left_out": _left_out(excluded)}, None


def _digest_of(reading):
    """The one content arithmetic: a reading's three parts, hashed."""
    return _digest([reading["tracked"], reading["current"], reading["left_out"]])


def _with_left_out(basis, left_out):
    """`basis` with the sentence about what the caller left out, when anything was."""
    if not left_out:
        return basis
    return ("%s; %d path(s) the caller writes itself were left out: %s"
            % (basis, len(left_out), _output.some_of(left_out)))


def _content_answer(reading):
    """`(digest, basis)` for one `_content_reading` - the one content arithmetic."""
    basis = ("git listed %d tracked path(s) and read %d path(s) that differ "
             "from the index or are untracked"
             % (len(reading["tracked"]), len(reading["current"])))
    return _digest_of(reading), _with_left_out(basis, reading["left_out"])


def content_digest(project, excluded=None):
    """`(digest, basis)` - one digest over every byte git reports, or None and why.

    `excluded` is the paths the CALLER writes and must not be judged by, as
    project-relative prefixes; they travel INSIDE the digest, so two identities
    taken over different subjects cannot come out equal and read as agreement.

    WHAT IT ESTABLISHES AND WHAT IT DOES NOT is `CONTENT_LIMIT`, which is the
    sentence a caller prints rather than a docstring nobody renders.

    IT DISCRIMINATES MORE FINELY THAN CONTENT IN ONE PLACE, and that is worth
    knowing rather than discovering: the same bytes staged and unstaged are two
    entries of different shapes here - git's blob id on one side, this file's own
    file digest on the other - so `git add` alone moves the answer. A caller
    reads that as "not the same tree" and measures again, which costs time and
    can never cost a wrong verdict; the reverse error is the one that cannot be
    afforded, so this is the side to be wrong on.
    """
    reading, problem = _content_reading(project, excluded)
    if reading is None:
        return None, problem
    return _content_answer(reading)


def _commit_listing_entry(entry):
    """One `ls-tree -r` field as the `ls-files -s` entry it stands for, or None.

    `<mode> SP <type> SP <sha> TAB <path>` becomes `<mode> SP <sha> SP 0 TAB
    <path>`: the same three words the index prints, in the same order, with stage
    0 because a commit holds no unmerged entry. A gitlink arrives as
    `160000 commit <sha>` and leaves as `160000 <sha> 0`, which is the line a
    checkout's index prints for it - `ls-tree -r` does not descend into one, and
    neither does the index.
    """
    head, sep, path = entry.partition("\t")
    words = head.split(" ")
    if not sep or len(words) != 3:
        return None
    return "%s %s 0\t%s" % (words[0], words[2], path)


def commit_digest(project, commit, excluded=None):
    """`(digest, basis)` - the content identity of `commit`'s tree, or None and why.

    EQUAL TO `content_digest` OF A CLEAN CHECKOUT OF THAT COMMIT, because it hashes
    the same payload: the tracked entries in the index's own spelling, an empty
    list for the paths read off the worktree (a commit has none that differ), and
    the same left-out list. So a recorded full run taken on a head can be compared
    with a merge commit that was never checked out, by content rather than by sha.
    `excluded` travels inside the digest exactly as it does there.

    None with a sentence for a commit git does not know, for a name that could be
    read as an option, and for a listing it printed in a shape this file does not
    read - never a digest of an empty listing, which would compare equal to the
    next unanswerable commit and read as agreement.
    """
    if not isinstance(commit, str) or not commit.strip() or commit.startswith("-"):
        return None, ("%r is not a commit name this identity will look up, so "
                      "no content is established for it" % (commit,))
    resolved = _git_fields(project, ("rev-parse", "--verify", "--quiet",
                                     commit + "^{commit}"))
    # rev-parse ends its one line with a newline, which is not part of the id.
    sha = resolved[0].strip() if resolved else ""
    if not sha:
        return None, ("git would not resolve %r to a commit in this directory, "
                      "so its content is not established" % (commit,))
    listed = _git_fields(project, ("ls-tree", "-r", "-z", sha))
    if listed is None:
        return None, ("git would not list the tree of commit %s, so its content "
                      "is not established" % (sha[:12],))
    entries = [_commit_listing_entry(f) for f in listed]
    if None in entries:
        return None, ("git printed a tree entry in a shape this file does not "
                      "read for commit %s, so its tree was not read whole"
                      % (sha[:12],))
    tracked, problem = _tracked_entries(entries, _plan_spelling(project),
                                        _outside(excluded))
    if tracked is None:
        return None, problem
    reading = {"tracked": tracked, "current": [], "left_out": _left_out(excluded)}
    basis = ("git listed %d tracked path(s) in the tree of commit %s"
             % (len(tracked), sha[:12]))
    return _digest_of(reading), _with_left_out(basis, reading["left_out"])


def identity_of(parts):
    """`<version>:<digest>` over `parts`, or None when nothing could be hashed.

    ONE SPELLING FOR EVERY IDENTITY MINTED HERE, so two of them cannot be hashed
    two ways, and the version is in FRONT of the digest rather than only inside
    it: a reader comparing two of these by eye has to be able to see that they
    are answers to the same question before they read the hex.
    """
    packed = _digest(parts)
    return None if packed is None else "%d:%s" % (IDENTITY_VERSION, packed)


# --- the stamp a verification carries ------------------------------------------
# A STAMP IS THE IDENTITY FIELDS PLUS THE SCOPE THAT PRODUCED ONE OF THEM, and
# from version 2 the per-path dirty list and the manifest the recorder's excluded
# paths are derived from.
# The scope travels INSIDE the token rather than being re-typed at comparison
# time, and that is the difference between a check and a ceremony: a comparison
# handed a different file list silently answers about a different question, which
# is the exact failure - acting on a held model of state instead of a read of it -
# that this whole file is for.
STAMP_TOKEN = "audit-stamp:"

# The version this code WRITES, and every version it READS. A token from a
# spelling not in `READABLE_VERSIONS` is refused rather than guessed at: reading
# it optimistically is how "unestablished" quietly becomes "current". Version 1
# stays readable because a stamp already pasted into a commit message or a report
# cannot be re-taken after the fact; it is graded over the fields it carries, and
# the comparison says which field it could not grade.
STAMP_VERSION = 2
READABLE_VERSIONS = (1, 2)

# The verdicts, and the reason there are three of them rather than two.
CURRENT = "current"
STALE = "stale"
UNESTABLISHED = "unestablished"

# ...and the per-field words the verdict is assembled from.
AGREES = "agrees"
MOVED = "moved"
UNANSWERABLE = "unanswerable"
NOT_DECLARED = "not-declared"

# The identity fields, in the order they are printed: the stamp's key, the key
# `tested_state` files its BASIS under, and the LIMIT that bounds what the field
# can say. One table, because a field added to the stamp and forgotten in the
# comparison or in the output is exactly the silence this file is against - and
# the basis key is in it rather than derived by concatenation, which is what
# produced a `basis: None` on two of the three fields the first time this ran.
#
# `content` is `content_digest` over the same tree, with the recorder's own paths
# left out - the field `DIRTY_LIMIT` says the other three are not. Its basis is
# filed by `take` and not by `tested_state`: a gate row records the three older
# fields and no content field, and that row's shape is not this table's to move.
FIELD_LIMIT = (("head", "headBasis", HEAD_BASIS),
               ("scopeDigest", "scopeBasis", SCOPE_LIMIT),
               ("dirtyDigest", "dirtyBasis", DIRTY_LIMIT),
               ("content", "contentBasis", CONTENT_LIMIT))

IDENTITY_FIELDS = tuple(name for name, _key, _limit in FIELD_LIMIT)

# Which fields each readable version carries. A version-1 stamp has no content
# field, and grading one as if `content` were null would read as `unanswerable`
# on every v1 token - true, but it would make every one of them `unestablished`,
# which unreads a stamp the version list above promises to read.
FIELDS_OF_VERSION = {1: ("head", "scopeDigest", "dirtyDigest"),
                     2: IDENTITY_FIELDS}

# How many dirty paths a stamp names, each beside a prefix of the file digest
# `content_digest` already read for it. THE STAMP IS ONE LINE OF PROSE, so the
# list is bounded and the bound is a REFUSAL, not a truncation: over it the stamp
# keeps no list at all and its basis says so, because a list cut at the bound
# would name some moved paths and silently not others. The content digest still
# answers either way; only the naming is lost.
DIRTY_PATHS_LIMIT = 24

# How much of each per-path file digest the list keeps. A prefix of the digest
# `content_digest` computed, not a second hash: the list only has to tell one
# moment of a file from another, and the full content digest beside it is what
# decides the verdict.
PATH_DIGEST_CHARS = 16

VERDICT_HELP = {
    CURRENT: "every field git could answer still agrees with the stamp",
    STALE: "the tree has moved; the fields below say which part of it did",
    UNESTABLISHED: ("git could not answer for at least one field, so this stamp "
                    "could not be graded - which is NOT the same as unchanged"),
}


def declared_scope(owns):
    """The declared paths as a stamp stores them: non-blank strings with any
    `:line-range` suffix stripped, deduplicated, sorted.

    THE ONE NORMALISATION OF A DECLARED SCOPE, and every reader of one goes
    through it - `scope_digest` (so the gate row and the committer hash the same
    paths), the stamp's stored scope, and `field_state`'s "was anything
    declared". A suffix left on reaches `file_hash` as a path that does not
    exist and hashes as missing on BOTH sides of a comparison, which reads as
    agreement whatever happened to the file."""
    return sorted(set(_vocab._strip_line_suffix(f).strip()
                      for f in (owns or []) if isinstance(f, str) and f.strip()
                      and _vocab._strip_line_suffix(f).strip()))


def _dirty_paths(reading):
    """`(paths, basis)` - the bounded per-path list off one content reading.

    `paths` is `{path: digest prefix or null}` for every path the reading found
    differing from the index or untracked, or None over `DIRTY_PATHS_LIMIT`; a
    null value is a path git lists whose bytes are not there to read, which is
    itself a moment of that path."""
    current = reading["current"]
    if len(current) > DIRTY_PATHS_LIMIT:
        return None, ("%d dirty path(s), over the bound of %d this stamp names, "
                      "so no per-path list is kept and a moved path cannot be "
                      "named" % (len(current), DIRTY_PATHS_LIMIT))
    paths = dict((path, None if digest is None
                  else digest.split(":", 1)[-1][:PATH_DIGEST_CHARS])
                 for path, digest in current)
    return paths, "%d dirty path(s) named in the stamp" % (len(paths),)


def take(project, owns, excluded=None, manifest=None):
    """`(stamp, state)` for `project` right now - the token, and the full basis.

    The stamp is the machine half, small enough for a commit message; `state` is
    `tested_state`'s dict plus the content field's basis, which together carry
    the basis sentence for every field and are what the human rendering prints.

    `excluded` is the paths the caller's recorder writes, left out of the content
    field (`content_digest`'s argument of the same name) and of the dirty digest
    (`dirty_digest`'s), by the one predicate. `manifest` is stored in
    the stamp as given - the plan those paths were derived from - so a caller of
    `compare` can derive the same set again; the paths themselves are not stored,
    because a sharded plan carries one per phase and the stamp is one line.

    The content field and its path list come from ONE reading of the tree, so the
    digest that decides the verdict and the list that names the moved path cannot
    describe different moments."""
    before = porcelain(project)
    state = dict(tested_state(project, owns, before, dirty_excluded=excluded))
    reading, problem = _content_reading(project, excluded)
    if reading is None:
        content, cbasis, paths = None, problem, None
    else:
        content, cbasis = _content_answer(reading)
        paths, pbasis = _dirty_paths(reading)
        cbasis = "%s; %s" % (cbasis, pbasis)
    state["contentBasis"] = cbasis
    stamp = {"v": STAMP_VERSION, "scope": declared_scope(owns),
             "head": state["head"], "scopeDigest": state["scopeDigest"],
             "dirtyDigest": state["dirtyDigest"], "content": content,
             "dirtyPaths": paths, "manifest": manifest}
    return stamp, state


def format_stamp(stamp):
    """The one line a report, a commit message or an agent's reply carries.

    One line because that is what survives being pasted into prose: a
    pretty-printed block loses its indentation in a quoted reply and stops
    parsing, and this token has to come back out of text somebody else wrote."""
    return "%s %s" % (STAMP_TOKEN,
                      json.dumps(stamp, sort_keys=True, separators=(",", ":")))


def parse_stamp(text):
    """`(stamp, problem)` - exactly one of the two is None.

    READS A STAMP OUT OF ARBITRARY TEXT, because that is where stamps live: a
    commit message, a report paragraph, an agent's reply. The token anchors it and
    the rest of that line is the JSON.

    TWO STAMPS IN ONE TEXT IS A REFUSAL, NOT A CHOICE. Picking the first or the
    last would be this module guessing which verification the reader meant, and a
    wrong guess here grades a claim against a tree it was never taken on. The
    caller is told to say which.
    """
    if not isinstance(text, str) or STAMP_TOKEN not in text:
        return None, ("no %r token in the text given, so there is no stamp to "
                      "grade" % (STAMP_TOKEN,))
    hits = [line for line in text.splitlines() if STAMP_TOKEN in line]
    if len(hits) > 1:
        return None, ("%d lines carry a %r token; pass the one stamp this claim "
                      "was taken with rather than the whole document"
                      % (len(hits), STAMP_TOKEN))
    tail = hits[0].split(STAMP_TOKEN, 1)[1].strip()
    try:
        stamp = json.loads(tail)
    except ValueError as exc:
        return None, "the text after %r is not JSON: %s" % (STAMP_TOKEN, exc)
    if not isinstance(stamp, dict):
        return None, ("the text after %r is %s, not an object"
                      % (STAMP_TOKEN, type(stamp).__name__))
    version = stamp.get("v")
    if isinstance(version, bool) or version not in READABLE_VERSIONS:
        return None, ("this stamp is version %r and this code reads version(s) "
                      "%s; re-take the verification rather than grading it "
                      "against a spelling nothing here can read"
                      % (version, ", ".join(str(v) for v in READABLE_VERSIONS)))
    scope = stamp.get("scope")
    if not isinstance(scope, list) or any(not isinstance(f, str) for f in scope):
        return None, ("the stamp's `scope` is not a list of paths, so the scope "
                      "digest cannot be re-derived and no comparison would mean "
                      "anything")
    for name in FIELDS_OF_VERSION[version]:
        value = stamp.get(name)
        if value is not None and not isinstance(value, str):
            return None, ("the stamp's %r is %s; an identity field is a string or "
                          "null and nothing else" % (name, type(value).__name__))
    if version >= 2:
        problem = _v2_problem(stamp)
        if problem is not None:
            return None, problem
    return stamp, None


def _v2_problem(stamp):
    """The sentence refusing a version-2 stamp's extra keys, or None.

    `dirtyPaths` is `{path: digest prefix or null}` or null, and `manifest` is a
    path or null; anything else is a token this code would have to guess about."""
    paths = stamp.get("dirtyPaths")
    if paths is not None and (
            not isinstance(paths, dict)
            or any(not isinstance(k, str) for k in paths)
            or any(v is not None and not isinstance(v, str)
                   for v in paths.values())):
        return ("the stamp's `dirtyPaths` is not a map of path to digest, so no "
                "moved path could be named from it")
    manifest = stamp.get("manifest")
    if manifest is not None and not isinstance(manifest, str):
        return ("the stamp's `manifest` is %s; it is a path or null"
                % (type(manifest).__name__,))
    return None


def field_state(name, was, now, declared):
    """One field's word: it agrees, it moved, nothing could answer it, or nothing
    was ever declared for it to be about.

    NULL ON EITHER SIDE IS `unanswerable` AND NEVER `agrees`, which is the whole
    rule this function exists to hold. Two absent answers are two absences, not an
    agreement - the comparison `None == None` is True in Python and false in
    English, and reading it the Python way is how a tree git could not describe
    comes to be reported as a tree that had not changed.

    `not-declared` is separated from `unanswerable` because their causes differ
    and so do their repairs: a scope digest is null when the work declares no
    files, which is a thing the caller chose, and null when git could not read
    them, which is not."""
    if name == "scopeDigest" and not declared:
        return NOT_DECLARED
    if was is None or now is None:
        return UNANSWERABLE
    return AGREES if was == now else MOVED


def moved_paths(was, now):
    """`(paths, why)` - which dirty paths differ between two per-path lists.

    `paths` is the sorted list of every path present on one side only or with a
    different digest on each; None, with `why`, when either side kept no list. An
    EMPTY list is an answer: the content moved and no dirty path did, so what
    moved is the index or the set of paths the recorder left out."""
    if not isinstance(was, dict) or not isinstance(now, dict):
        return None, ("one side of this comparison kept no per-path list (over "
                      "the bound of %d dirty paths, or a tree git would not "
                      "list), so the moved path cannot be named"
                      % (DIRTY_PATHS_LIMIT,))
    absent = object()
    return sorted(p for p in set(was) | set(now)
                  if was.get(p, absent) != now.get(p, absent)), None


def compare(stamp, project, excluded=None):
    """Is `project` still the tree `stamp` names?
    `{verdict, version, fields, now, state}`.

    THE SCOPE COMES OUT OF THE STAMP and never from the caller, so the comparison
    is over the same file set the stamp was taken over by construction.
    `excluded` is the caller's re-derivation of the recorder's paths from the
    stamp's own `manifest`; it travels inside the content digest, so a set that
    differs from the one the stamp was taken with moves that field rather than
    agreeing by accident.

    A VERSION-1 STAMP IS GRADED OVER THE FIELDS IT CARRIES, and `version` in the
    result is what lets the render say the content field was never compared.

    MOVED OUTRANKS UNANSWERABLE. A tree with one field moved and another
    unreadable HAS moved - that much is established - and reporting it as
    ungradeable would hide a fact already in hand. The reverse ordering is the one
    with a hole in it, which is the same asymmetry `running_plugin_verdict` draws
    when it lets drift outrank a matching stamp."""
    version = stamp.get("v", STAMP_VERSION)
    carried = FIELDS_OF_VERSION.get(version, IDENTITY_FIELDS)
    now, state = take(project, stamp.get("scope") or [], excluded=excluded,
                      manifest=stamp.get("manifest"))
    declared = bool(stamp.get("scope"))
    fields = []
    for name, basis_key, limit in FIELD_LIMIT:
        if name not in carried:
            continue
        word = field_state(name, stamp.get(name), now.get(name), declared)
        # `paths` is None on every field but a moved `content`, where it is the
        # list of moved dirty paths - possibly empty, which is an answer - or
        # None with `pathsWhy` saying why no list could be compared.
        paths, why = (moved_paths(stamp.get("dirtyPaths"),
                                  now.get("dirtyPaths"))
                      if name == "content" and word == MOVED else (None, None))
        fields.append({"field": name, "was": stamp.get(name),
                       "now": now.get(name), "state": word,
                       "basis": state.get(basis_key), "limit": limit,
                       "paths": paths, "pathsWhy": why})
    words = [f["state"] for f in fields]
    if MOVED in words:
        verdict = STALE
    elif UNANSWERABLE in words:
        verdict = UNESTABLISHED
    else:
        verdict = CURRENT
    return {"verdict": verdict, "version": version, "fields": fields,
            "now": now, "state": state}


# --- rendering -----------------------------------------------------------------
def render_stamp(stamp, state):
    """The lines `take` prints: every field with its basis, then the token.

    THE BASIS IS ON EVERY FIELD, including the ones that answered. A reader who
    can see what makes a digest true can tell it from a field that was never
    filled in; one who is shown only the hex has to trust it."""
    lines = ["STAMP - the tree this verification was taken on"]
    width = max(len(name) for name in IDENTITY_FIELDS)
    for name, basis_key, limit in FIELD_LIMIT:
        value = stamp.get(name)
        basis = state.get(basis_key)
        lines.append("  %-*s  %s" % (width, name,
                                     value if value is not None
                                     else "(not knowable - see the basis)"))
        lines.append("      basis: %s" % (basis,))
        # HEAD's basis and HEAD's limit are ONE sentence - `HEAD_BASIS` is filed
        # as both - so it is printed once. Two identical lines under two
        # different labels read as two independent statements, which is a claim
        # this field cannot support twice.
        if limit != basis:
            lines.append("      says:  %s" % (limit,))
    lines.append("")
    lines.append("Carry this line with the claim - in the report, the commit "
                 "message, or the")
    lines.append("message back to the orchestrator:")
    lines.append("  %s" % (format_stamp(stamp),))
    return lines


def render_comparison(result):
    """The lines `compare` prints: the verdict, what each field said, the repair."""
    verdict = result["verdict"]
    lines = ["VERDICT: %s - %s" % (verdict, VERDICT_HELP[verdict])]
    width = max(len(name) for name in IDENTITY_FIELDS)
    for entry in result["fields"]:
        lines.append("  %-*s  %s" % (width, entry["field"], entry["state"]))
        if entry["state"] == MOVED:
            lines.append("      was:   %s" % (entry["was"],))
            lines.append("      now:   %s" % (entry["now"],))
        if entry.get("paths"):
            lines.append("      moved: %s" % (", ".join(entry["paths"]),))
        elif entry.get("paths") == []:
            lines.append("      moved: no dirty path's bytes - the index, or the "
                         "set of paths the recorder leaves out, is what changed")
        elif entry.get("pathsWhy"):
            lines.append("      moved: %s" % (entry["pathsWhy"],))
        lines.append("      says:  %s" % (entry["limit"],))
    if result.get("version") == 1:
        lines.append("  This is a version-1 stamp: it carries no content field, "
                     "so a rewrite of an")
        lines.append("  already-dirty file outside the declared scope was not "
                     "compared. Re-take it to")
        lines.append("  have that compared.")
    lines.append("")
    if verdict == STALE:
        lines.append("The claim this stamp was taken with is about a tree that no "
                     "longer exists.")
        lines.append("Re-take the verification on the tree as it is now. A stale "
                     "claim is re-taken,")
        lines.append("never argued with - the fields above say which part moved, "
                     "so the re-run")
        lines.append("need only be as wide as that.")
    elif verdict == UNESTABLISHED:
        lines.append("Nothing was established either way, and that is not a pass. "
                     "Fix what stopped")
        lines.append("git answering - a directory that is not a repository, a "
                     "worktree that has been")
        lines.append("removed - and compare again.")
    else:
        lines.append("Every field that could answer still agrees. The `says:` "
                     "lines above bound what")
        lines.append("that covers; nothing outside them was compared.")
    return lines
