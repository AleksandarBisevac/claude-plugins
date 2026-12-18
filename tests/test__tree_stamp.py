#!/usr/bin/env python3
"""
The cases for `_tree_stamp.py` — the tree identity, and the three-word comparison.

The three identity fields themselves were `run-test-gate.py`'s before they were
this module's, and `test_run_test_gate.py` still drives them where they are
recorded: through a real gate run, against a real repository. What is asserted
here is what the MOVE and the new question added.

- **A null never compares equal to a null.** `field_state` is where the whole
  design lives or dies: `None == None` is True in Python and false in English,
  and reading it the Python way is exactly how a directory git could not describe
  comes back reported as a directory that had not changed. Both orders and the
  both-null case are separate cases, because a version that special-cased one
  side passes the other.
- **A stale answer names the field.** Three fields, three repairs. The cases
  change one thing at a time and assert both halves — the field that moved AND
  the fields that held — because asserting only the mover passes against a
  comparison that reports everything as moved.
- **The inherited limit is pinned, not described, and the field that closes it
  is pinned beside it.** `DIRTY_LIMIT` says the digest records which paths were
  dirty and never their contents, and `tsl3` rewrites an already-dirty file
  outside the declared scope: the three older fields agree, the stamp's `content`
  field moves, and the comparison names exactly that path. `tsv1` is the other
  direction — a version-1 token, which has no content field, still compares and
  says what it did not compare. `tsb1`/`tsb2` hold the bound on the per-path list.
- **Moved outranks unanswerable.** A tree with one field moved and another
  unreadable HAS moved, and reporting that as ungradeable would hide a fact
  already in hand.
- **The content identity is graded against the stamp, in one fixture.** `tsc2`
  makes the same edit twice and asks both questions, and both move: the stamp
  carries the content digest as a field. Asserting only the half that moves
  would pass against a digest that moves on everything, so `tsc1` is the quiet
  tree that has to agree with itself and `tsc3` is the commit that has to change
  nothing.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import errno
import os
import subprocess
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _tree_stamp as M                            # noqa: E402


def _git(repo, *args):
    """A git command that must succeed, with the identity a fresh runner lacks.

    `-c user.*` on every invocation rather than a `git config` pass: a CI runner
    has no global identity, and a fixture that depends on the operator having one
    is a fixture that is green here and red there."""
    return _harness.git(None, *args,
                        prefix=("git", "-C", repo,
                                "-c", "user.email=fixture@example.invalid",
                                "-c", "user.name=fixture",
                                "-c", "commit.gpgsign=false"))


def _write(path, text):
    with open(path, "w") as fh:
        fh.write(text)


def _seeded_repo(prefix):
    """A repository with one commit in it, so HEAD is a sha and not an unborn ref."""
    root = _harness.fixture_root(prefix)
    _harness.git(None, "init", "-q", root, prefix=("git",))
    os.makedirs(os.path.join(root, "src"))
    _write(os.path.join(root, "src", "mine.py"), "v = 1\n")
    _write(os.path.join(root, "src", "theirs.py"), "w = 1\n")
    _git(root, "add", "src/mine.py", "src/theirs.py")
    _git(root, "commit", "-q", "-m", "seed")
    return root


def _states(result):
    """`{field: word}` off a `compare()` result - the shape every case reads."""
    return dict((entry["field"], entry["state"]) for entry in result["fields"])


# --- the token: written, carried in prose, read back --------------------------
def _token_cases(check):
    check("tsk1 `declared_scope` drops the blanks and the non-strings, "
          "deduplicates and sorts - the SAME narrowing `scope_digest` applies, "
          "because a stamp whose stored scope and whose digest disagreed about "
          "which files were in play could not be re-derived: %r"
          % (M.declared_scope(["b.py", "a.py", "b.py", "  ", "", None, 7]),),
          M.declared_scope(["b.py", "a.py", "b.py", "  ", "", None, 7])
          == ["a.py", "b.py"])

    stamp = {"v": M.STAMP_VERSION, "scope": ["a.py"], "head": "abc1234",
             "scopeDigest": "sha256:aa", "dirtyDigest": "sha256:bb"}
    line = M.format_stamp(stamp)
    check("tsk2 the stamp is ONE line - a pretty-printed block loses its "
          "indentation in a quoted reply and stops parsing, and this token has "
          "to survive being pasted into text somebody else wrote: %r" % (line,),
          "\n" not in line and line.startswith(M.STAMP_TOKEN))
    back, problem = M.parse_stamp(
        "gates green, counts 219/219.\n%s\nsigned off." % (line,))
    check("tsk3 ...and it comes back out of the middle of a paragraph unchanged, "
          "which is the only place a stamp ever lives: %r / %r" % (back, problem),
          problem is None and back == stamp)

    none_stamp, none_problem = M.parse_stamp("gates green, nothing else.")
    check("tsk4 text carrying no token is a REFUSAL that names the token, not an "
          "empty stamp that would then grade as `current` against anything: %r"
          % (none_problem,),
          none_stamp is None and M.STAMP_TOKEN in (none_problem or ""))

    two_stamp, two_problem = M.parse_stamp("%s\nand later\n%s" % (line, line))
    check("tsk5 TWO tokens in one document is a refusal and not a choice. First "
          "or last would be this module guessing which verification the reader "
          "meant, and a wrong guess grades a claim against a tree it was never "
          "taken on: %r" % (two_problem,),
          two_stamp is None and "2 lines" in (two_problem or ""))

    future = dict(stamp)
    future["v"] = M.STAMP_VERSION + 1
    fut_stamp, fut_problem = M.parse_stamp(M.format_stamp(future))
    check("tsk6 a stamp from a spelling this code cannot read is refused rather "
          "than read optimistically - reading it hopefully is how "
          "`unestablished` quietly becomes `current`: %r" % (fut_problem,),
          fut_stamp is None and str(M.STAMP_VERSION) in (fut_problem or ""))

    bad_json = M.parse_stamp("%s not json at all" % (M.STAMP_TOKEN,))
    bad_root = M.parse_stamp("%s [1, 2]" % (M.STAMP_TOKEN,))
    no_scope = dict(stamp)
    no_scope["scope"] = "a.py"
    bad_scope = M.parse_stamp(M.format_stamp(no_scope))
    bad_field = dict(stamp)
    bad_field["head"] = 7
    bad_head = M.parse_stamp(M.format_stamp(bad_field))
    check("tsk7 every malformed shape is refused by its own sentence, because "
          "'this stamp is unreadable' and 'this stamp says the tree moved' are "
          "different instructions to the reader: %r"
          % ([p for _s, p in (bad_json, bad_root, bad_scope, bad_head)],),
          all(s is None and p for s, p in
              (bad_json, bad_root, bad_scope, bad_head)))


# --- a field's word, which is where the whole design lives --------------------
def _field_cases(check):
    check("tsf1 equal is `agrees` and differing is `moved` - the ordinary pair, "
          "asserted so the cases below are not the only thing keeping this "
          "function honest",
          M.field_state("head", "aaa", "aaa", True) == M.AGREES
          and M.field_state("head", "aaa", "bbb", True) == M.MOVED)

    was_null = M.field_state("head", None, "aaa", True)
    now_null = M.field_state("head", "aaa", None, True)
    both_null = M.field_state("head", None, None, True)
    check("tsf2 A NULL ON EITHER SIDE IS `unanswerable`, NEVER `agrees`, and all "
          "three orders are cases because a version special-casing one side "
          "passes the other. Two absent answers are two absences, not an "
          "agreement - `None == None` is True in Python and false in English: "
          "%r / %r / %r" % (was_null, now_null, both_null),
          (was_null, now_null, both_null)
          == (M.UNANSWERABLE, M.UNANSWERABLE, M.UNANSWERABLE))

    check("tsf3 a scope digest is `not-declared` when the work declares no "
          "files, which is a thing the CALLER chose - separated from "
          "`unanswerable`, which is git failing, because the two have different "
          "repairs",
          M.field_state("scopeDigest", None, None, False) == M.NOT_DECLARED
          and M.field_state("scopeDigest", None, None, True) == M.UNANSWERABLE)

    _stamp, state = M.take(os.getcwd(), [])
    missing = [key for _f, key, _limit in M.FIELD_LIMIT if key not in state]
    row = M.tested_state(os.getcwd(), [], None)
    check("tsf4 every field's BASIS KEY names a key `take` really files, read "
          "off the table rather than built by concatenation - the first run of "
          "this module printed `basis: None` under two fields for exactly that "
          "reason. And the content basis is `take`'s alone: `tested_state` is "
          "what a gate row records, and its shape does not grow with the "
          "stamp: %r / %r" % (missing, sorted(row)),
          missing == [] and "contentBasis" not in row
          and set(f for f in M.IDENTITY_FIELDS if f != "content") <= set(row))

    check("tsf5 the limit `dirty_digest` inherited is stated in the same words "
          "it was written in, because the stamp PRINTS it and a softened "
          "paraphrase would be the stamp overclaiming: %r" % (M.DIRTY_LIMIT,),
          "WHICH paths were dirty, never their contents" in M.DIRTY_LIMIT)

    check("tsf6 every verdict the module declares has a sentence to print beside "
          "it - derived from the words themselves, so a fourth verdict cannot be "
          "added and left rendering bare",
          set(M.VERDICT_HELP) == set((M.CURRENT, M.STALE, M.UNESTABLISHED)))


# --- the comparison, against a real repository --------------------------------
def _tree_cases(check):
    repo = _seeded_repo("tree-stamp-selftest-")
    mine = os.path.join(repo, "src", "mine.py")
    owns = ["src/mine.py"]

    stamp, state = M.take(repo, owns)
    check("tst1 a stamp on a real repository answers all three fields, and "
          "carries the basis for each beside it: %r"
          % ([stamp.get(f) is not None for f in M.IDENTITY_FIELDS],),
          all(stamp.get(f) is not None for f in M.IDENTITY_FIELDS)
          and all(state.get(key) for _f, key, _l in M.FIELD_LIMIT))

    quiet = M.compare(stamp, repo)
    check("tst2 THE ALLOW CASE: a tree nothing has touched grades `current`, and "
          "every field says so. A stamp that cried stale on a quiet tree would "
          "be ignored inside a day, so this is the case a widened comparison has "
          "to break: %r / %r" % (quiet["verdict"], _states(quiet)),
          quiet["verdict"] == M.CURRENT
          and set(_states(quiet).values()) == set((M.AGREES,)))

    check("tst3 ...and `current` rests on at least one field that AGREED, never "
          "on a comparison where nothing was asked. HEAD is always in play, so a "
          "`current` with no agreeing field would be silence reading as clean",
          M.AGREES in [e["state"] for e in quiet["fields"]])

    _write(mine, "v = 2\n")
    edited = M.compare(stamp, repo)
    check("tst4 editing a DECLARED file is `stale`, and the scope digest is what "
          "moved. Both halves asserted: a comparison that reported every field "
          "as moved would pass on the first half alone: %r / %r"
          % (edited["verdict"], _states(edited)),
          edited["verdict"] == M.STALE
          and _states(edited)["scopeDigest"] == M.MOVED
          and _states(edited)["head"] == M.AGREES)

    _write(mine, "v = 1\n")
    stamp2, _state2 = M.take(repo, owns)
    _write(os.path.join(repo, "stray.txt"), "a sibling made this\n")
    strayed = M.compare(stamp2, repo)
    check("tst5 a file appearing OUTSIDE the declared scope moves the dirty "
          "digest and leaves the scope digest alone - the two answer different "
          "questions, and the reader needs to know which one it was: %r / %r"
          % (strayed["verdict"], _states(strayed)),
          strayed["verdict"] == M.STALE
          and _states(strayed)["dirtyDigest"] == M.MOVED
          and _states(strayed)["scopeDigest"] == M.AGREES)

    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "second")
    stamp4, _state4 = M.take(repo, owns)
    _write(mine, "v = 9\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "third")
    moved_head = M.compare(stamp4, repo)
    check("tst6 a branch that MOVED is stale by its head, which is the failure "
          "that silently reverted a sibling's work: a patch taken against a tree "
          "that is no longer there: %r / %r"
          % (moved_head["verdict"], _states(moved_head)),
          moved_head["verdict"] == M.STALE
          and _states(moved_head)["head"] == M.MOVED)


# --- the tree git will not describe -------------------------------------------
def _unknowable_cases(check):
    plain = _harness.fixture_root("tree-stamp-nogit-")
    _write(os.path.join(plain, "a.txt"), "not a repository\n")

    check("tsu1 `porcelain` answers None for a directory that is not a "
          "repository - None is NOT an empty tree, and reporting it as one would "
          "be the false clean sheet this whole module is against",
          M.porcelain(plain) is None)

    stamp, state = M.take(plain, ["a.txt"])
    check("tsu2 a stamp taken where git cannot answer carries nulls and the "
          "sentence that says why, rather than a placeholder that would put a "
          "false anchor on a real claim: %r / %r"
          % (stamp.get("head"), state.get("dirtyBasis")),
          stamp.get("head") is None and stamp.get("dirtyDigest") is None
          and "git could not describe the tree" in (state.get("dirtyBasis") or ""))

    verdict = M.compare(stamp, plain)
    check("tsu3 THE THIRD ANSWER: grading that stamp against that same directory "
          "is `unestablished` and NOT `current`. Nothing changed and nothing "
          "could be asked are two different reports, and only one of them lets a "
          "reader go on citing the claim: %r / %r"
          % (verdict["verdict"], _states(verdict)),
          verdict["verdict"] == M.UNESTABLISHED
          and _states(verdict)["head"] == M.UNANSWERABLE)

    repo = _seeded_repo("tree-stamp-rank-")
    owns = ["src/mine.py"]
    real, _state = M.take(repo, owns)
    # One field unanswerable, one field genuinely moved. Built by blanking the
    # dirty digest on a stamp that is otherwise real, because the two conditions
    # do not co-occur naturally in one directory.
    mixed = dict(real)
    mixed["dirtyDigest"] = None
    _write(os.path.join(repo, "src", "mine.py"), "v = 42\n")
    ranked = M.compare(mixed, repo)
    check("tsu4 MOVED OUTRANKS UNANSWERABLE. A tree with one field moved and "
          "another unreadable HAS moved - that much is established - and "
          "reporting it as ungradeable would hide a fact already in hand: %r / %r"
          % (ranked["verdict"], _states(ranked)),
          ranked["verdict"] == M.STALE
          and _states(ranked)["dirtyDigest"] == M.UNANSWERABLE
          and _states(ranked)["scopeDigest"] == M.MOVED)


# --- the stamp's content field: the bytes the three fields above cannot see ---
def _content_entry(result):
    """The `content` field's entry off a `compare()` result, or `{}`."""
    return dict((e["field"], e) for e in result["fields"]).get("content") or {}


def _content_stamp_cases(check):
    repo = _seeded_repo("tree-stamp-content-stamp-")
    mine = os.path.join(repo, "src", "mine.py")
    theirs = os.path.join(repo, "src", "theirs.py")
    owns = ["src/mine.py"]

    # The shape a shared tree has while siblings work: BOTH files already dirty,
    # one declared and one a sibling's in-flight edit. Rewriting the sibling's
    # file changes no porcelain line and no declared byte, so the three older
    # fields agree whatever happens to it - the content field is the only one
    # that can see this edit.
    _write(mine, "v = 2\n")
    _write(theirs, "w = 2\n")
    stamp, _state = M.take(repo, owns)
    quiet = M.compare(stamp, repo)
    _write(theirs, "w = 3\n")
    moved = M.compare(stamp, repo)
    entry = _content_entry(moved)
    text = "\n".join(M.render_comparison(moved))
    check("tsl3 A REWRITE OF AN ALREADY-DIRTY FILE OUTSIDE THE DECLARED SCOPE "
          "IS STALE, and the comparison NAMES that path - exactly that one, "
          "counted rather than found, so a comparison naming every dirty path "
          "fails here. The quiet compare first is the allow half: a dirty "
          "undeclared file that nobody touched still grades `current`: "
          "quiet=%r moved=%r states=%r paths=%r"
          % (quiet["verdict"], moved["verdict"], _states(moved),
             entry.get("paths")),
          quiet["verdict"] == M.CURRENT
          and moved["verdict"] == M.STALE
          and _states(moved).get("content") == M.MOVED
          and _states(moved).get("dirtyDigest") == M.AGREES
          and _states(moved).get("scopeDigest") == M.AGREES
          and entry.get("paths") == ["src/theirs.py"]
          and text.count("src/theirs.py") == 1)

    repo1 = _seeded_repo("tree-stamp-v1-")
    mine1 = os.path.join(repo1, "src", "mine.py")
    whole, _s1 = M.take(repo1, owns)
    v1 = {"v": 1, "scope": whole.get("scope"), "head": whole.get("head"),
          "scopeDigest": whole.get("scopeDigest"),
          "dirtyDigest": whole.get("dirtyDigest")}
    back, problem = M.parse_stamp("signed off.\n%s\n" % (M.format_stamp(v1),))
    graded = M.compare(back, repo1) if back is not None else {"verdict": None,
                                                               "fields": []}
    v1_text = ("\n".join(M.render_comparison(graded))
               if back is not None else "")
    _write(mine1, "v = 5\n")
    edited = M.compare(back, repo1) if back is not None else {"verdict": None,
                                                               "fields": []}
    check("tsv1 A VERSION-1 TOKEN STILL COMPARES - a stamp already pasted into "
          "a commit message is not made unreadable by a new spelling. The quiet "
          "tree is `current` over the three fields v1 carries, the result says "
          "it is a v1 comparison and the render says the content field was not "
          "compared; and rewriting the DECLARED file is still `stale` by its "
          "scope digest: problem=%r quiet=%r version=%r fields=%r edited=%r"
          % (problem, graded["verdict"], graded.get("version"),
             [e["field"] for e in graded["fields"]], edited["verdict"]),
          problem is None
          and graded["verdict"] == M.CURRENT
          and graded.get("version") == 1
          and [e["field"] for e in graded["fields"]]
          == ["head", "scopeDigest", "dirtyDigest"]
          and "carries no content field" in v1_text
          and edited["verdict"] == M.STALE
          and _states(edited).get("scopeDigest") == M.MOVED)


def _bound_cases(check):
    repo = _seeded_repo("tree-stamp-bound-")
    owns = ["src/mine.py"]
    many = [os.path.join(repo, "src", "extra%03d.py" % (n,))
            for n in range(M.DIRTY_PATHS_LIMIT + 1)]
    for path in many:
        _write(path, "x = 1\n")
    stamp, state = M.take(repo, owns)
    _write(many[0], "x = 2\n")
    over = M.compare(stamp, repo)
    entry = _content_entry(over)
    check("tsb1 OVER THE BOUND THE STAMP KEEPS NO PATH LIST, and the comparison "
          "still answers `stale` by the content digest while saying it cannot "
          "name the path - rather than naming none and reading as 'nothing in "
          "particular moved': paths=%r why=%r basis=%r"
          % (entry.get("paths"), entry.get("pathsWhy"),
             state.get("contentBasis")),
          stamp.get("dirtyPaths") is None
          and over["verdict"] == M.STALE
          and entry.get("state") == M.MOVED
          and entry.get("paths") is None
          and "bound" in (entry.get("pathsWhy") or "")
          and "bound" in (state.get("contentBasis") or ""))

    for path in many[1:]:
        os.remove(path)
    under, _ustate = M.take(repo, owns)
    check("tsb2 ...and AT the bound it keeps one - the second direction, so a "
          "list that was never kept at all fails here: %r"
          % (sorted((under.get("dirtyPaths") or {}).keys()),),
          sorted((under.get("dirtyPaths") or {}).keys()) == ["src/extra000.py"])


# --- the content identity: every byte git reports -----------------------------
def _content_cases(check):
    repo = _seeded_repo("tree-stamp-content-")
    mine = os.path.join(repo, "src", "mine.py")
    theirs = os.path.join(repo, "src", "theirs.py")

    first, basis = M.content_digest(repo)
    again, _second_basis = M.content_digest(repo)
    check("tsc1 THE ALLOW CASE, AND IT IS THE ONE A WIDENED IDENTITY BREAKS: a "
          "tree nothing has touched hashes to the same value twice. An identity "
          "that moved on its own would refuse every repeat, which is a cache "
          "nobody keeps: %r" % (basis,),
          first is not None and first == again
          and "tracked path(s)" in (basis or ""))

    # THE STAMP AND THE CONTENT DIGEST, asserted as a PAIR in one fixture: the
    # same edit, graded by both questions, now answering alike - the stamp
    # carries this digest as its `content` field, so a stamp that still said
    # `current` here would be the two content questions disagreeing.
    _write(theirs, "w = 2\n")
    dirty_once, _once = M.content_digest(repo)
    stamp, _state = M.take(repo, ["src/mine.py"])
    _write(theirs, "w = 3\n")
    dirty_twice, _twice = M.content_digest(repo)
    graded = M.compare(stamp, repo)
    check("tsc2 A REWRITE OF AN ALREADY-DIRTY FILE OUTSIDE THE DECLARED SCOPE "
          "MOVES THIS, and the stamp over the same edit is `stale` by its "
          "content field - the three older fields still agree, which is "
          "`DIRTY_LIMIT`, and the content field is what a caller skipping work "
          "on the stamp's word now reads: content moved=%r stamp=%r states=%r"
          % (dirty_once != dirty_twice, graded["verdict"], _states(graded)),
          dirty_once is not None and dirty_twice is not None
          and dirty_once != dirty_twice
          and graded["verdict"] == M.STALE
          and _states(graded).get("content") == M.MOVED
          and _states(graded).get("dirtyDigest") == M.AGREES)

    _git(repo, "add", "-A")
    staged, _sb = M.content_digest(repo)
    _git(repo, "commit", "-q", "-m", "the same bytes, now committed")
    committed, _cb = M.content_digest(repo)
    check("tsc3 COMMITTING CHANGES NOTHING, because nothing in the tree changed: "
          "the index entries a commit writes are the ones that were already "
          "there. A caller whose identity moved every time the orchestrator "
          "committed a task would never get a second run to match: %r"
          % ((staged == committed),),
          staged is not None and staged == committed)

    _write(mine, "v = 900\n")
    edited, _eb = M.content_digest(repo)
    check("tsc4 ...and editing a TRACKED file moves it, which is the direction "
          "the case above could pass without: an identity that never moved at "
          "all would agree with itself across every tree there is",
          edited is not None and edited != committed)

    _git(repo, "checkout", "--", "src/mine.py")
    with open(os.path.join(repo, ".gitignore"), "w") as fh:
        fh.write("ignored/\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "ignore rules")
    os.makedirs(os.path.join(repo, "ignored"))
    before_ignored, _ib = M.content_digest(repo)
    _write(os.path.join(repo, "ignored", "build.log"), "output nobody tracks\n")
    after_ignored, _ab = M.content_digest(repo)
    check("tsc5 THE BOUND, EXERCISED RATHER THAN DESCRIBED: a file git IGNORES "
          "moves nothing here. The ignore rules are git's and this asks git for "
          "them rather than re-deriving them, so what falls outside is exactly "
          "what falls outside for every other reader - and `CONTENT_LIMIT` is "
          "where that is said to whoever prints it: %r"
          % ((before_ignored == after_ignored),),
          before_ignored is not None and before_ignored == after_ignored
          and "a file git ignores" in M.CONTENT_LIMIT)

    untracked = os.path.join(repo, "src", "arrived.py")
    _write(untracked, "somebody added this\n")
    appeared, _pb = M.content_digest(repo)
    _write(untracked, "...and then rewrote it\n")
    rewritten, _rb = M.content_digest(repo)
    check("tsc6 an UNTRACKED file that is not ignored is inside the identity, "
          "and so is a rewrite of one. Porcelain reports STATUS, so an "
          "already-untracked file being rewritten moves no status line at all - "
          "this reads the bytes instead: %r"
          % ((appeared != after_ignored, rewritten != appeared),),
          appeared != after_ignored and rewritten != appeared)
    os.remove(untracked)

    _write(mine, "v = 77\n")
    unstaged, _ub = M.content_digest(repo)
    _git(repo, "add", "src/mine.py")
    staged, _sb = M.content_digest(repo)
    check("tsc14 ...and the SAME BYTES STAGED are not the same entry as those "
          "bytes unstaged, which is this discriminating MORE finely than content "
          "does. The cost is a repeat refused where one would have been sound - "
          "time, never a wrong verdict - and it is pinned here so the sentence "
          "saying so is a checked one rather than a hope: %r"
          % ((unstaged != staged),),
          unstaged is not None and staged is not None and unstaged != staged)
    _git(repo, "reset", "-q", "--", "src/mine.py")
    _git(repo, "checkout", "--", "src/mine.py")

    # THE INDEX HALF, ON ITS OWN. Every case above leaves the changed file DIRTY,
    # so the bytes read off the worktree carry them and the entries `ls-files -s`
    # returns are never the only thing separating two trees. Two CLEAN trees are
    # what asks whether those entries are in the digest at all - and a checkout
    # between two gate runs is exactly this shape.
    _write(mine, "v = 100\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "one committed content")
    clean_one, one_basis = M.content_digest(repo)
    _write(mine, "v = 200\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "another committed content")
    clean_two, two_basis = M.content_digest(repo)
    check("tsc15 TWO CLEAN TREES WITH DIFFERENT COMMITTED CONTENT DIFFER, and "
          "the basis says both were clean - nothing differed from the index on "
          "either side, so the tracked entries are the ONLY thing telling them "
          "apart. Drop those and every clean tree in the world hashes alike: %r"
          % ((one_basis, two_basis),),
          clean_one is not None and clean_one != clean_two
          and "read 0 path(s)" in (one_basis or "")
          and "read 0 path(s)" in (two_basis or ""))


def _commit_fixture(prefix):
    """`(repo, gitlink_sha, linked)` - a committed tree holding every entry shape the
    index spells differently from a tree listing: an executable file, a symlink
    (`linked` False where the platform will not make one), a gitlink, and a
    directory a caller would exclude."""
    repo = _seeded_repo(prefix)
    _write(os.path.join(repo, "run.sh"), "#!/bin/sh\n")
    os.makedirs(os.path.join(repo, "records"))
    _write(os.path.join(repo, "records", "runs.jsonl"), "one row\n")
    linked = True
    try:
        os.symlink("src/mine.py", os.path.join(repo, "link.py"))
    except (OSError, NotImplementedError, AttributeError):
        linked = False
    _git(repo, "add", "-A")
    _git(repo, "update-index", "--chmod=+x", "run.sh")
    sha = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "update-index", "--add", "--cacheinfo",
         "160000,%s,vendor/sub" % (sha,))
    _git(repo, "commit", "-q", "-m", "every entry shape")
    return repo, sha, linked


def _clean_checkout(repo, prefix):
    """A clone of `repo`: the clean checkout a commit's identity must equal. NOT the
    fixture itself - a gitlink with no directory behind it reads as a deleted
    path there, which is a dirty tree, and a clone is where git makes the empty
    directory a clean one has."""
    root = _harness.fixture_root(prefix)
    _harness.git(None, "clone", "-q", repo, root, prefix=("git",))
    return root


# --- a commit's tree has the identity a clean checkout of it has ----------------
def _commit_cases(check):
    repo, sha, linked = _commit_fixture("tree-stamp-commit-")
    clone = _clean_checkout(repo, "tree-stamp-commit-clone-")
    listing = _git(clone, "ls-files", "-s")
    modes = sorted(set(line.split(" ")[0] for line in listing.splitlines()))
    want_modes = ["100644", "100755", "160000"] + (["120000"] if linked else [])
    cut, cut_basis = M.commit_digest(repo, "HEAD")
    worktree, _wb = M.content_digest(clone)
    check("tsm1 THE COMMIT'S DIGEST EQUALS THE CLEAN CHECKOUT'S, over a tree holding "
          "an executable bit, a symlink and a gitlink: the only way a recorded "
          "run is settled by content for a commit nobody checked out. modes in "
          "the checkout=%r basis=%r" % (modes, cut_basis),
          modes == sorted(want_modes) and cut is not None
          and cut == worktree and "commit" in (cut_basis or ""))

    entry = [e for e in M._content_reading(clone, None)[0]["tracked"]
             if e[0] == "vendor/sub"]
    check("tsm2 A GITLINK IS THE SAME ENTRY ON BOTH SIDES: the checkout's index "
          "spells it `160000 <sha> 0`, and the commit side reads the listing's "
          "`160000 commit <sha>` into that spelling rather than dropping it or "
          "keeping the word `commit`: %r" % (entry,),
          entry == [["vendor/sub", "160000 %s 0" % (sha,)]]
          and M.commit_digest(clone, "HEAD")[0] == cut)

    ledger = os.path.join(repo, "records", "runs.jsonl")
    _write(ledger, "one row\nand another\n")
    # By path: `commit -a` would stage the gitlink's missing directory as deleted.
    _git(repo, "add", "records/runs.jsonl")
    _git(repo, "commit", "-q", "-m", "a plan-only change")
    moved, _mb = M.commit_digest(repo, "HEAD")
    kept, _kb = M.commit_digest(repo, "HEAD", excluded=["records"])
    before, _bb = M.commit_digest(repo, "HEAD~1", excluded=["records"])
    check("tsm3 A CHANGE UNDER AN EXCLUDED PATH MOVES NOTHING, and the same "
          "change without the exclusion moves it - the second half is the one a "
          "digest that ignored `excluded` entirely would fail: whole=%r "
          "excluded=%r" % ((moved != cut), (kept == before)),
          moved is not None and moved != cut
          and kept is not None and kept == before)

    other_clone = _clean_checkout(repo, "tree-stamp-commit-clone2-")
    check("tsm4 ...and an exclusion list agrees with the clean checkout's own: the "
          "identity is the same arithmetic over the same left-out list, not a "
          "second one that merely looks alike",
          kept == M.content_digest(other_clone, excluded=["records"])[0])

    again, _ab = M.commit_digest(repo, "HEAD", excluded=["records"])
    other, _ob = M.commit_digest(repo, "HEAD", excluded=["records", "src"])
    check("tsm5 THE EXCLUSION LIST TRAVELS INSIDE THE DIGEST: the same commit read "
          "with a different list does not come out equal, because 'everything "
          "but records' and 'everything but records and src' are different "
          "claims. The allow half - the same list twice agrees - is what a list "
          "that changed on its own would fail",
          again == kept and other is not None and other != kept)

    _write(os.path.join(repo, "src", "mine.py"), "v = 2\n")
    _git(repo, "add", "src/mine.py")
    _git(repo, "commit", "-q", "-m", "one byte")
    one_byte, _ib = M.commit_digest(repo, "HEAD")
    check("tsm6 ONE BYTE CHANGED IN THE COMMIT MOVES THE DIGEST, and it still "
          "equals a fresh clean checkout of that commit - an identity that never "
          "moved would agree with every tree there is: %r" % (one_byte != moved,),
          one_byte is not None and one_byte != moved
          and one_byte == M.content_digest(
              _clean_checkout(repo, "tree-stamp-commit-clone3-"))[0])

    absent, absent_basis = M.commit_digest(repo, "f" * 40)
    named, named_basis = M.commit_digest(repo, "no-such-branch")
    option, option_basis = M.commit_digest(repo, "--all")
    check("tsm7 A COMMIT GIT DOES NOT KNOW HAS NO DIGEST AND SAYS SO: None and a "
          "sentence, never the digest of an empty listing - which would compare "
          "equal to the next unanswerable commit and read as agreement. A name "
          "that would be read as an option is refused the same way: %r"
          % ((absent_basis, named_basis, option_basis),),
          absent is None and named is None and option is None
          and "would not resolve" in (absent_basis or "")
          and "no-such-branch" in (named_basis or "")
          and "not a commit name" in (option_basis or ""))

    nogit = _harness.fixture_root("tree-stamp-commit-nogit-")
    dead, dead_basis = M.commit_digest(nogit, "HEAD")
    check("tsm8 a directory git will not describe is no commit's home either: "
          "None and a sentence: %r" % (dead_basis,),
          dead is None and bool(dead_basis))

    # THE MUTATION THE EQUALITY EXISTS TO CATCH, kept as a case so the claim "this
    # would go red" is checked on every run: a reading that keeps `ls-tree`'s own
    # spelling puts the word `commit` or `blob` where the index has a stage, and
    # no tree then hashes like a checkout of itself.
    real = M._commit_listing_entry

    def raw(entry):
        head, sep, path = entry.partition("\t")
        return None if not sep else "%s\t%s" % (head, path)
    M._commit_listing_entry = raw
    try:
        unreshaped, _rb = M.commit_digest(repo, "HEAD")
    finally:
        M._commit_listing_entry = real
    clean_now = M.content_digest(_clean_checkout(repo, "tree-stamp-commit-clone4-"))[0]
    check("tsm9 MUTATION - the reshape dropped, entries keeping the `ls-tree` "
          "spelling: the equality of tsm1 goes red, while the real reading "
          "still agrees with the checkout (the allow half)",
          unreshaped != clean_now and M.commit_digest(repo, "HEAD")[0] == clean_now)


def _excluded_cases(check):
    repo = _seeded_repo("tree-stamp-excluded-")
    os.makedirs(os.path.join(repo, "records"))
    ledger = os.path.join(repo, "records", "runs.jsonl")
    _write(ledger, "one row\n")

    kept, _kb = M.content_digest(repo)
    dropped, dbasis = M.content_digest(repo, excluded=["records"])
    _write(ledger, "one row\nand another\n")
    dropped_again, _db2 = M.content_digest(repo, excluded=["records"])
    check("tsc7 A PATH THE CALLER EXCLUDES IS OUT, AND STAYS OUT WHEN IT MOVES. "
          "A caller that writes its own records into the tree it is judging "
          "would otherwise never see two identities agree - the first write "
          "changes the tree the second run is measured against: same=%r"
          % ((dropped == dropped_again),),
          dropped is not None and dropped == dropped_again and dropped != kept
          and "left out" in (dbasis or ""))

    other, _ob = M.content_digest(repo, excluded=["src"])
    check("tsc8 ...and the exclusion travels INSIDE the digest, so two "
          "identities taken over DIFFERENT subjects cannot come out equal and "
          "read as agreement. Without it, 'everything but the ledger' and "
          "'everything but the source' would be the same claim whenever what "
          "was left happened to match",
          other is not None and other != dropped)

    os.makedirs(os.path.join(repo, "records-archive"))
    sibling = os.path.join(repo, "records-archive", "old.jsonl")
    before_sibling, _sb = M.content_digest(repo, excluded=["records"])
    _write(sibling, "a directory whose name STARTS with the excluded one\n")
    after_sibling, _ab = M.content_digest(repo, excluded=["records"])
    check("tsc9 THE PREFIX MATCHES ON A SEGMENT BOUNDARY. `records` must not "
          "swallow `records-archive`: a widened match here drops real source out "
          "of the identity in silence, and silence is the direction that "
          "produces a repeat over a tree nobody compared: %r"
          % ((before_sibling != after_sibling),),
          before_sibling != after_sibling)

    # Taken NOW rather than reusing `kept`, which was read before the two writes
    # above: a case comparing against a stale digest would be asserting that the
    # tree had not changed, which is a different claim and a false one.
    whole, _wb = M.content_digest(repo)
    blanks, _bb = M.content_digest(repo, excluded=["", "   ", None, 7])
    check("tsc10 ...and a blank or non-string exclusion is not one, so a caller "
          "handing this a list with a hole in it excludes nothing rather than "
          "excluding everything: %r" % ((blanks == whole),),
          blanks is not None and blanks == whole)


def _identity_cases(check):
    plain = _harness.fixture_root("tree-stamp-content-nogit-")
    _write(os.path.join(plain, "a.txt"), "not a repository\n")
    nothing, nbasis = M.content_digest(plain)
    check("tsc11 a directory git will not list has NO content identity, and the "
          "basis says so. None rather than a digest of an empty listing, which "
          "is a real value that would compare equal to the next unanswerable "
          "tree and read as agreement: %r" % (nbasis,),
          nothing is None and "git would not list this tree" in (nbasis or ""))

    one = M.identity_of(["a", ["b"], []])
    same = M.identity_of(["a", ["b"], []])
    other = M.identity_of(["a", ["b"], ["c"]])
    check("tsc12 `identity_of` is a function of its parts and of nothing else, "
          "and differing parts differ. Both halves, because an identity that "
          "answered the same thing every time would match every tree there is: "
          "%r" % (one,),
          one is not None and one == same and one != other)

    check("tsc13 ...and it carries its VERSION in front of the digest, so a "
          "later spelling of the payload cannot quietly compare equal to this "
          "one - a collision here is a verdict repeated over a tree it was "
          "never taken on: %r" % (one,),
          one.startswith("%d:" % (M.IDENTITY_VERSION,)))


# --- what the reader is shown -------------------------------------------------
def _render_cases(check):
    repo = _seeded_repo("tree-stamp-render-")
    owns = ["src/mine.py"]
    stamp, state = M.take(repo, owns)
    lines = M.render_stamp(stamp, state)
    text = "\n".join(lines)
    check("tsr1 the stamp print carries the BASIS for every field, not only the "
          "hex. A reader who can see what makes a digest true can tell it from a "
          "field nobody wired up; one shown only the value has to trust it: %r"
          % (text.count("basis:"),),
          text.count("basis:") == len(M.IDENTITY_FIELDS)
          and M.format_stamp(stamp) in text)

    check("tsr2 ...and HEAD's basis is printed ONCE. It is filed as both the "
          "basis and the limit, and two identical lines under two labels read as "
          "two independent statements - a claim this field cannot support twice",
          text.count(M.HEAD_BASIS) == 1)

    _write(os.path.join(repo, "src", "mine.py"), "v = 5\n")
    stale_text = "\n".join(M.render_comparison(M.compare(stamp, repo)))
    check("tsr3 a stale render names the field, shows what it WAS and what it IS "
          "now, and says the repair. 'Stale' with no cause sends the reader to "
          "re-run everything: %r" % (stale_text.splitlines()[:1],),
          "scopeDigest" in stale_text and "was:" in stale_text
          and "now:" in stale_text and "re-taken" in stale_text)

    plain = _harness.fixture_root("tree-stamp-render-nogit-")
    dead, dead_state = M.take(plain, [])
    dead_text = "\n".join(M.render_comparison(M.compare(dead, plain)))
    check("tsr4 ...and the unestablished render says in words that it is not a "
          "pass, because the one thing a reader must not take from it is "
          "permission to go on citing the claim: %r"
          % (dead_text.splitlines()[:1],),
          "not a pass" in dead_text
          and M.UNESTABLISHED in dead_text
          and "(not knowable" in "\n".join(M.render_stamp(dead, dead_state)))


def _cases(check):
    _harness.stage(check, "tsk", _token_cases)
    _harness.stage(check, "tsf", _field_cases)
    _harness.stage(check, "tst", _tree_cases)
    _harness.stage(check, "tsu", _unknowable_cases)
    _harness.stage(check, "tsv", _content_stamp_cases)
    _harness.stage(check, "tsb", _bound_cases)
    _harness.stage(check, "tsc", _content_cases)
    _harness.stage(check, "tsc-excluded", _excluded_cases)
    _harness.stage(check, "tsc-identity", _identity_cases)
    _harness.stage(check, "tsm", _commit_cases)
    _harness.stage(check, "tsr", _render_cases)
    _harness.stage(check, "tss", _scope_cases)
    _harness.stage(check, "tsd", _recorder_dirty_cases)
    _harness.stage(check, "tsn", _nested_recorder_cases)
    _harness.stage(check, "tso", _one_listing_cases)


NESTED_RECORDER_CLAUSE = ("nested project - recorder rows leave dirty_digest "
                          "unchanged")


def _nested_recorder_cases(check):
    """The project at `member/` of a real checkout: `git status` prints the
    checkout's paths and the recorder's exclusions are the project's."""
    root = os.path.realpath(_harness.fixture_root("tree-stamp-member-"))
    _harness.git(None, "init", "-q", root, prefix=("git",))
    proj = os.path.join(root, "member")
    os.makedirs(os.path.join(proj, "src"))
    os.makedirs(os.path.join(proj, "records"))
    _write(os.path.join(proj, "src", "mine.py"), "v = 1\n")
    _write(os.path.join(proj, "records", "runs.jsonl"), "one row\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "seed")
    owns, excluded = ["src/mine.py"], ["records"]

    stamp, _state = M.take(proj, owns, excluded=excluded)
    _write(os.path.join(proj, "records", "runs.jsonl"), "one row\ntwo\n")
    _write(os.path.join(proj, "records", "x.executor.json"), "{}\n")
    quiet = M.compare(stamp, proj, excluded=excluded)
    check("tsn1 %s (a ledger row appended and a return filed under the "
          "member's recorder prefix move no field: %r / %r)"
          % (NESTED_RECORDER_CLAUSE, quiet["verdict"], _states(quiet)),
          quiet["verdict"] == M.CURRENT
          and _states(quiet)["dirtyDigest"] == M.AGREES)

    # The over-fire twin: an exclusion that swallowed the member's every line
    # would pass tsn1 and must fail here.
    stamp2, _s2 = M.take(proj, owns, excluded=excluded)
    _write(os.path.join(proj, "src", "theirs.py"), "w = 1\n")
    moved = M.compare(stamp2, proj, excluded=excluded)
    check("tsn2 %s (...while a real write outside the recorder still moves the "
          "dirty digest: %r / %r)"
          % (NESTED_RECORDER_CLAUSE, moved["verdict"], _states(moved)),
          moved["verdict"] == M.STALE
          and _states(moved)["dirtyDigest"] == M.MOVED)


def _recorder_dirty_cases(check):
    """The dirty digest a STAMP carries leaves the caller's recorder out, by the
    same `excluded` the content field takes - so the orchestrator's own writes
    between a stamp and its comparison do not read as a moved tree, and every
    other write still does."""
    repo = _seeded_repo("tree-stamp-dirty-recorder-")
    os.makedirs(os.path.join(repo, "records"))
    _write(os.path.join(repo, "records", "runs.jsonl"), "one row\n")
    _git(repo, "add", "records/runs.jsonl")
    _git(repo, "commit", "-q", "-m", "ledger")
    owns, excluded = ["src/mine.py"], ["records"]

    stamp, _state = M.take(repo, owns, excluded=excluded)
    _write(os.path.join(repo, "records", "runs.jsonl"), "one row\ntwo\n")
    os.makedirs(os.path.join(repo, "records", "returns", "P1.1"))
    _write(os.path.join(repo, "records", "returns", "P1.1", "x.executor.json"),
           "{}\n")
    quiet = M.compare(stamp, repo, excluded=excluded)
    check("tsd1 THE RECORDER'S OWN WRITES ALONE LEAVE THE STAMP CURRENT: a row "
          "appended to a tracked ledger and a new file filed under it, both "
          "inside the excluded prefix, move no field. Left in, every stamp taken "
          "before a recorded gate came back stale on dirtyDigest, which made "
          "stale the normal state rather than a signal: %r / %r"
          % (quiet["verdict"], _states(quiet)),
          quiet["verdict"] == M.CURRENT
          and _states(quiet)["dirtyDigest"] == M.AGREES)

    stamp2, state2 = M.take(repo, owns, excluded=excluded)
    check("tsd2 ...and the dirty basis SAYS what it left out, so a digest "
          "narrowed by the recorder cannot pass for one over the whole status: "
          "%r" % (state2.get("dirtyBasis"),),
          "0 dirty path(s); 2 more the caller's recorder writes were left "
          "out" in (state2.get("dirtyBasis") or ""))

    # The second direction: an exclusion that swallowed every dirty line would
    # pass tsd1 and must fail here.
    _write(os.path.join(repo, "src", "theirs.py"), "w = 2  # a real edit\n")
    edited = M.compare(stamp2, repo, excluded=excluded)
    check("tsd3 A REAL EDIT OUTSIDE THE RECORDER'S PATHS STILL READS STALE, on "
          "the dirty digest itself and not only on the content field: %r / %r"
          % (edited["verdict"], _states(edited)),
          edited["verdict"] == M.STALE
          and _states(edited)["dirtyDigest"] == M.MOVED)

    stamp3, _s3 = M.take(repo, owns, excluded=excluded)
    os.makedirs(os.path.join(repo, "records-archive"))
    _write(os.path.join(repo, "records-archive", "runs.jsonl"), "lookalike\n")
    twin = M.compare(stamp3, repo, excluded=excluded)
    check("tsd4 THE OVER-FIRE TWIN: a file merely NAMED like the recorder's "
          "directory - `records-archive` beside `records` - is outside it and "
          "moves the dirty digest. A prefix match without the segment boundary "
          "would read it as the recorder's and keep the stamp current: %r / %r"
          % (twin["verdict"], _states(twin)),
          twin["verdict"] == M.STALE
          and _states(twin)["dirtyDigest"] == M.MOVED)

    check("tsd5 a RENAME line is the recorder's only when BOTH of its sides are, "
          "and a quoted path is read without its quotes",
          M.dirty_digest(set(["R  records/a -> src/a"]), excluded=excluded)[0]
          != M.dirty_digest(set(), excluded=excluded)[0]
          and M.dirty_digest(set(['R  records/a -> records/b',
                                  ' M "records/a b"']),
                             excluded=excluded)[0]
          == M.dirty_digest(set(), excluded=excluded)[0])

    gate_row = M.tested_state(repo, owns, set(["?? records/new.json"]),
                              excluded=excluded)
    bare = M.tested_state(repo, owns, set(), excluded=excluded)
    check("tsd6 THE GATE ROW'S DIRTY DIGEST IS UNCHANGED: `tested_state` leaves "
          "the recorder in unless its caller asks, because a row already "
          "recorded was digested over the whole status and a committer grading "
          "it must reach the same bytes",
          gate_row["dirtyDigest"] != bare["dirtyDigest"])


def _scope_cases(check):
    """The ONE normalisation of a declared scope, which both the gate row and the
    committer hash through."""
    repo = _seeded_repo("tree-stamp-scope-")
    plain, _pb = M.scope_digest(repo, ["src/mine.py"])
    suffixed, sbasis = M.scope_digest(repo, ["src/mine.py:1-2"])
    check("tss1 a `:line-range` entry hashes as the FILE it names - left on, it "
          "reached `file_hash` as a path that does not exist and read as missing "
          "on both sides of every comparison: %r" % (sbasis,),
          plain is not None and suffixed == plain and "0 missing" in sbasis)
    as_dir, dbasis = M.scope_digest(repo, ["src"])
    _write(os.path.join(repo, "src", "mine.py"), "v = 2\n")
    as_dir_after, _da = M.scope_digest(repo, ["src"])
    check("tss2 a DIRECTORY entry hashes as the files git lists under it, so an "
          "edit to one of them moves the digest: %r" % (dbasis,),
          as_dir is not None and as_dir_after is not None
          and as_dir != as_dir_after and "2 declared file(s)" in dbasis)
    kept, _kb = M.scope_digest(repo, ["src/mine.py", "src/theirs.py"])
    left, lbasis = M.scope_digest(repo, ["src/mine.py", "src/theirs.py"],
                                  excluded=["src/theirs.py"])
    _write(os.path.join(repo, "src", "theirs.py"), "w = 2  # the recorder\n")
    left_after, _la = M.scope_digest(repo, ["src/mine.py", "src/theirs.py"],
                                     excluded=["src/theirs.py"])
    check("tss3 a path the CALLER's recorder writes is left out of the scope "
          "digest and the basis names it, so a write after the digest is taken "
          "does not read as a change to the work: %r" % (lbasis,),
          left == left_after and left != kept and "left out" in lbasis)
    check("tss4 the LIST digest is a digest of the declared list alone: it moves "
          "when an entry is added and not when a file's bytes do, which is what "
          "lets a reader tell a changed scope from edited files",
          M.scope_list_digest(["src/mine.py"]) == M.scope_list_digest(
              ["src/mine.py:3"])
          and M.scope_list_digest(["src/mine.py"]) != M.scope_list_digest(
              ["src/mine.py", "src/theirs.py"])
          and M.scope_list_digest([]) is None)
    os.makedirs(os.path.join(repo, "hollow"))
    hollow, hbasis = M.scope_digest(repo, ["hollow"])
    _write(os.path.join(repo, "hollow", "now.py"), "n = 1\n")
    filled, _fb = M.scope_digest(repo, ["hollow"])
    check("tss6 a declared directory git lists NO file under is a defined entry "
          "- the digest exists, and it moves once a file appears there. A None "
          "on both sides would grade `unanswerable` on every comparison: %r"
          % (hbasis,),
          hollow is not None and filled is not None and hollow != filled)
    # A PATH ON DISK WHOSE BYTES CANNOT BE READ: a dangling symlink is one that
    # every platform with `os.symlink` can make without privileges.
    dangling = os.path.join(repo, "src", "gone.py")
    made = False
    try:
        os.symlink(os.path.join(repo, "nowhere"), dangling)
        made = True
    except (AttributeError, NotImplementedError, OSError):
        made = False
    if made:
        none, nbasis = M.scope_digest(repo, ["src/mine.py", "src/gone.py"])
        check("tss5 a declared path that IS on disk and cannot be read gives NO "
              "digest, and the basis names it - a null hash there would compare "
              "equal to the next null and read as agreement: %r" % (nbasis,),
              none is None and "src/gone.py" in nbasis)
    else:
        _harness.skip(check, "tss5 a path on disk whose bytes cannot be read",
                      "os.symlink is not usable here", not made)


# --- both halves of the content reading come from one listing -----------------
def _two_listings(root):
    """The index and the differing paths as two separate `ls-files` calls read
    them - the reading `_content_reading` gives, asked the long way by the test."""
    def fields(*args):
        out = _harness.git(root, *args, prefix=("git",))
        return [f for f in out.split("\0") if f]
    tracked = sorted([path, head] for head, _sep, path in
                     (e.partition("\t") for e in fields("ls-files", "-s", "-z")))
    differing = sorted(set(fields("ls-files", "-z", "--modified", "--deleted",
                                  "--others", "--exclude-standard")))
    return tracked, differing


# A name holding a tab is the one shape that tells a split at the FIRST tab of a
# listing entry from a split at any later one. NTFS refuses the byte in a file
# name, so that fixture exists only where the filesystem accepts it.
TAB_NAME = "tab\there.txt"
SHAPE_NAMES = ("del.txt", "skip.txt", "assumed.txt", TAB_NAME, "n\u00e4me.txt",
               "conflict.txt")


# What `open()` raises for a name the filesystem's own name rule forbids: on
# Windows the invalid-name refusal reaches Python as EINVAL. A tab name failing
# with any other errno failed for some other reason - a permission, a full disk -
# and a skip claiming the filesystem cannot hold the name would be false.
TAB_REFUSAL_ERRNOS = (errno.EINVAL,)
# The tab-name case's label, one string for the case and for the cases that
# read the skip it takes where the name is refused.
TAB_LABEL = "tso3 a name holding a tab is read whole in both halves"


def _write_shapes(root, write):
    """Write every shape's base file through `write`; return `(name, error)`
    for each name the filesystem refused, the error being the one it raised.

    Only the tab name may be refused. Any other refusal raises, because a shape
    missing from the fixture would let `tso1` agree with itself over a narrower
    tree than its label names. The error is kept so the skip that follows can
    print it and be graded on it, rather than on the bare fact of a refusal."""
    refused = []
    for name in SHAPE_NAMES:
        try:
            write(os.path.join(root, name), "base\n")
        except OSError as exc:
            if name != TAB_NAME:
                raise
            refused.append((name, exc))
    return refused


def _refusal_text(exc):
    """The error in `[Errno N] <strerror>` form, without the path: the skip's
    sentence already names the file, and the errno is what tells one cause of a
    refusal from another."""
    return "[Errno %s] %s" % (exc.errno, exc.strerror)


def _skip_tab_case(check, label, refusal):
    """Record the tab-name case as skipped, carrying the error that caused it.

    `absent` is the refusal's errno read against `TAB_REFUSAL_ERRNOS`, so it is
    false - and the skip a failure - when the tab name failed for any reason
    other than the filesystem refusing the name."""
    name, exc = refusal
    _harness.skip(check, label,
                  "this filesystem refused to create a file named %r: %s"
                  % (name, _refusal_text(exc)),
                  exc.errno in TAB_REFUSAL_ERRNOS)


def _refusing(refused_name, exc=None):
    """A writer standing in for a filesystem that will not hold `refused_name`,
    raising `exc` - by default what Windows raises for the tab name."""
    def write(path, text):
        if os.path.basename(path) == refused_name:
            raise (exc if exc is not None
                   else OSError(errno.EINVAL, "Invalid argument", path))
        _write(path, text)
    return write


def _recording():
    """A `check` that keeps every call instead of printing it, so a case can
    read the exact line a skip would print and whether that line would pass."""
    calls = []

    def check(label, cond, detail=""):
        calls.append((label, bool(cond)))
    return check, calls


def _shape_writer_cases(check):
    """The fixture builder itself, on every platform: a refused tab name leaves
    the rest of the block running, and no other refusal is absorbed."""
    tabless = _harness.fixture_root("tree-stamp-shapes-tabless-")
    raised = OSError(errno.EINVAL, "Invalid argument",
                     os.path.join(tabless, TAB_NAME))
    skipped = _write_shapes(tabless, _refusing(TAB_NAME, raised))
    built = sorted(n for n in SHAPE_NAMES
                   if os.path.isfile(os.path.join(tabless, n)))
    check("tso4 a filesystem refusing the tab name leaves every other shape "
          "built and names the one it refused beside the very error it raised, "
          "so the block's other cases still run there: %r" % ((skipped, built),),
          skipped == [(TAB_NAME, raised)]
          and built == sorted(n for n in SHAPE_NAMES if n != TAB_NAME))
    # The skip the block takes on such a filesystem, read off a recording check
    # so its line and its verdict are both visible on every platform.
    label = TAB_LABEL
    rec, calls = _recording()
    _skip_tab_case(rec, label, (TAB_NAME, raised))
    carries = ": [Errno %d] Invalid argument" % (errno.EINVAL,)
    check("tso6 the tab-name skip prints the error that caused it, errno and "
          "strerror, and passes when that errno is the filesystem's refusal of "
          "the name: %r" % (calls,),
          len(calls) == 1 and calls[0][1]
          and calls[0][0].startswith(label + " SKIPPED HERE")
          and calls[0][0].endswith(carries))
    # The other direction, which tso6 cannot see: a skip whose evidence is the
    # bare fact of a refusal passes tso6 and fails here. A tab name refused for
    # a permission, or by an error carrying no errno at all, is not a filesystem
    # that cannot hold the name, so the skip's claim is false and must fail.
    denied = OSError(errno.EACCES, "Permission denied",
                     os.path.join(tabless, TAB_NAME))
    verdicts = []
    for exc in (denied, OSError("no errno")):
        rec, calls = _recording()
        _skip_tab_case(rec, label, (TAB_NAME, exc))
        verdicts.append(calls)
    check("tso7 a tab-name refusal with any other errno fails the skip rather "
          "than reading as a filesystem that cannot hold the name: %r"
          % (verdicts,),
          [len(v) for v in verdicts] == [1, 1]
          and [v[0][1] for v in verdicts] == [False, False]
          and verdicts[0][0][0].endswith(
              ": [Errno %d] Permission denied" % (errno.EACCES,)))
    # The over-fire twin: a builder that swallowed every OSError passes tso4 and
    # must fail here.
    other = _harness.fixture_root("tree-stamp-shapes-other-")
    try:
        absorbed = _write_shapes(other, _refusing("n\u00e4me.txt"))
    except OSError as exc:
        absorbed = exc
    check("tso5 a refusal of any OTHER shape name raises rather than narrowing "
          "the fixture: %r" % (absorbed,), isinstance(absorbed, OSError))


def _one_listing_cases(check):
    """Every shape the two halves tell apart: modified, deleted, staged then
    edited again, untracked, ignored, skip-worktree with its file gone,
    assume-unchanged with its file edited, intent-to-add, the three stages of a
    conflict, a name with a non-ASCII letter in it, and - where the filesystem
    accepts one - a name with a tab in it, edited so it sits in both halves."""
    _shape_writer_cases(check)
    root = _seeded_repo("tree-stamp-one-listing-")
    _write(os.path.join(root, ".gitignore"), "ign*\n")
    tab_refused = _write_shapes(root, _write)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "shapes")
    base = subprocess.run(["git", "-C", root, "rev-parse", "--abbrev-ref", "HEAD"],
                          stdout=subprocess.PIPE).stdout.decode().strip()
    _git(root, "switch", "-q", "-c", "other")
    _write(os.path.join(root, "conflict.txt"), "other\n")
    _git(root, "commit", "-q", "-am", "other")
    _git(root, "switch", "-q", base)
    _write(os.path.join(root, "conflict.txt"), "mine\n")
    _git(root, "commit", "-q", "-am", "mine")
    subprocess.run(["git", "-C", root, "-c", "user.email=f@example.invalid",
                    "-c", "user.name=f", "merge", "-q", "other"],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    _write(os.path.join(root, "src", "mine.py"), "v = 2\n")
    _write(os.path.join(root, "src", "theirs.py"), "w = 2\n")
    _git(root, "add", "src/theirs.py")
    _write(os.path.join(root, "src", "theirs.py"), "w = 3\n")
    os.remove(os.path.join(root, "del.txt"))
    _write(os.path.join(root, "new.txt"), "new\n")
    _write(os.path.join(root, "ign1"), "ignored\n")
    _git(root, "update-index", "--skip-worktree", "skip.txt")
    os.remove(os.path.join(root, "skip.txt"))
    _git(root, "update-index", "--assume-unchanged", "assumed.txt")
    _write(os.path.join(root, "assumed.txt"), "edited\n")
    _write(os.path.join(root, "ita.txt"), "intent\n")
    _git(root, "add", "-N", "ita.txt")
    if not tab_refused:
        _write(os.path.join(root, TAB_NAME), "edited\n")
    reading, problem = M._content_reading(root, None)
    tracked, differing = _two_listings(root)
    got = (sorted(reading["tracked"]) if reading else None,
           [p for p, _d in reading["current"]] if reading else None)
    stages = len([t for t in tracked if t[0] == "conflict.txt"])
    check("tso1 one tagged listing reads the index and the differing paths "
          "exactly as the two listings asked apart do, across every shape "
          "(%d tracked entries, %d differing, %d conflict stages): %r"
          % (len(tracked), len(differing), stages, (problem, got, differing)),
          problem is None and got == (tracked, differing) and stages == 3
          and "new.txt" in differing and "ign1" not in differing
          and "skip.txt" not in differing and "assumed.txt" not in differing)
    tab_label = TAB_LABEL
    if tab_refused:
        _skip_tab_case(check, tab_label, tab_refused[0])
    else:
        got_tracked = [p for p, _h in got[0]] if got[0] is not None else []
        got_current = got[1] or []
        check("%s - its index entry and its differing line are each split at "
              "the entry's first tab, so the path keeps its own: %r"
              % (tab_label, (got_tracked, got_current)),
              got_tracked.count(TAB_NAME) == 1
              and got_current.count(TAB_NAME) == 1)
    real = M._git_fields

    def untagged(project, args):
        lines = real(project, args)
        return None if lines is None else lines + ["K killed.txt"]
    M._git_fields = untagged
    try:
        refused = M._content_reading(root, None)
    finally:
        M._git_fields = real
    check("tso2 a listing line under a tag this file does not read refuses the "
          "reading rather than dropping the line: %r" % (refused,),
          refused[0] is None and "K killed.txt" in (refused[1] or ""))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__tree_stamp.py --selftest\n")
    raise SystemExit(2)
