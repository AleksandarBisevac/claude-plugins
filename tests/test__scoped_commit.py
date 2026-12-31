#!/usr/bin/env python3
"""
The cases for `_scoped_commit.py` — what the two scoped commits share.

WHAT THIS FILE IS ABOUT. `commit-task-work.py`'s task commit and its `--state`
commit each stage a fixed allow-list and refuse everything else, and the parts
that decide "refuse" - and how each path is staged, and how the index is put
back - are here rather than in that command. Its suite proves both commits end
to end; this one proves the shared parts in both directions, because a helper
that is only ever seen agreeing with its caller may be asserting nothing.

EVERY GIT CASE RUNS AGAINST A REAL REPOSITORY. The claims are claims about what
git prints — a rename's two names, an untracked directory that porcelain would
otherwise collapse, an error message that arrives on stderr and nowhere else —
and a fake would encode the assumption instead of the behaviour.

THE STDERR CASE IS THE ONE THAT SAYS WHY THIS RUNNER EXISTS. `_commit_trail._git`
sends stderr to `DEVNULL`, which is right for a read whose absence is an answer;
here a refusal's only readable form is that stream, so `sc1` asserts it comes
back non-empty rather than asserting merely that the call failed.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import io
import json
import os
import subprocess
import sys
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _scoped_commit as M                         # noqa: E402
import _journal_io                                 # noqa: E402
import _loader                                     # noqa: E402


def _git(repo, *args):
    """git in the fixture, or the reason it failed - a half-built repo is not one."""
    done = subprocess.run(["git", "-C", repo] + list(args),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if done.returncode != 0:
        raise RuntimeError("git %s failed in %s: %s"
                           % (" ".join(args), repo,
                              done.stdout.decode("utf-8", "replace")[:300]))
    return done.stdout.decode("utf-8", "replace")


def _write(path, text):
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _repo(tmp, name):
    """A repository with one commit: `keep/a.txt` tracked, nothing else.

    Small on purpose. The cases below each add exactly the one shape they are
    about, so a case that goes red names the shape rather than the fixture.
    """
    repo = os.path.join(tmp, name)
    os.makedirs(repo)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "fixture@example.com")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "config", "commit.gpgsign", "false")
    _write(os.path.join(repo, "keep", "a.txt"), "a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


# --- cases --------------------------------------------------------------------
def _cases(check):
    tmp = _harness.fixture_root("audit-scoped-commit-")
    repo = _repo(tmp, "repo")
    outside = os.path.join(tmp, "not-a-repo")
    os.makedirs(outside)

    ok_code, ok_out, ok_err = M.run_git(repo, ["rev-parse", "--git-dir"])
    bad_code, bad_out, bad_err = M.run_git(outside, ["diff", "--cached",
                                                     "--name-only"])
    check("sc1 the runner KEEPS stderr, which is the whole reason it is not "
          "`_commit_trail._git`: git explains a refusal there and nowhere else, "
          "so a runner that discarded it would turn every refusal into a bare "
          "exit code. The pair is over one function - a call that works returns "
          "output and no complaint, one that cannot returns the complaint: %r"
          % (bad_err.strip()[:80],),
          ok_code == 0 and ok_out.strip() and ok_err == ""
          and bad_code not in (0, None) and bad_err.strip())

    check("sc2 git's lines are forward-slashed and the blanks dropped - the "
          "allow-list is built from `os.path` joins, and two spellings of one "
          "path make the comparison answer 'not allowed' for a path that is: %r"
          % (M.lines("docs\\audit\\x.json\n\n  \nsrc/a.py\n"),),
          M.lines("docs\\audit\\x.json\n\n  \nsrc/a.py\n")
          == ["docs/audit/x.json", "src/a.py"]
          and M.lines("") == [] and M.lines(None) == [])

    check("sc3 the list form carries the separator and an empty list allows "
          "NOTHING: a sibling whose name merely starts the same way is outside, "
          "and an unresolved allow-list is the direction that cannot invent a "
          "pass. Asserted in both directions over one call, because 'it said no' "
          "also passes for a predicate that always says no",
          M.under_any("docs/audit/evidence/x.jsonl", ["docs/audit/evidence"])
          and M.under_any("docs/audit/evidence", ["docs/audit/evidence"])
          and not M.under_any("docs/audit/evidence-notes/x.jsonl",
                              ["docs/audit/evidence"])
          and not M.under_any("docs/audit/evidence/x.jsonl", [])
          and not M.under_any("docs/audit/evidence/x.jsonl", [""]))

    _write(os.path.join(repo, "keep", "b.txt"), "b\n")
    _write(os.path.join(repo, "stray.txt"), "stray\n")
    _git(repo, "add", "keep/b.txt", "stray.txt")
    seen, seen_why = M.foreign_staged(repo, ["keep"])
    check("sc4 what is staged OUTSIDE the allow-list comes back and what is "
          "inside it does not - the pair over one index, because a function that "
          "returned everything staged would also pass a case that only looked "
          "for the stray: %r" % (seen,),
          seen == ["stray.txt"] and seen_why == "")

    blind, blind_why = M.foreign_staged(outside, ["keep"])
    check("sc5 an index git will not describe yields a REASON and never an empty "
          "list. Read as 'nothing foreign', that answer is precisely what lets a "
          "staged source file into a commit nobody reviewed: %r"
          % (blind_why[:80],),
          blind == [] and blind_why and "would not list" in blind_why)

    _git(repo, "reset", "-q")
    _write(os.path.join(repo, "fresh", "deep", "n.txt"), "n\n")
    pending, pending_why = M.uncommitted(repo, ["fresh"])
    check("sc6 a file inside a WHOLLY untracked directory is named, not collapsed "
          "to the directory: without `--untracked-files=all` porcelain prints one "
          "`fresh/` entry, and a caller asking which paths would be carried gets a "
          "directory instead of an answer: %r" % (pending,),
          pending == ["fresh/deep/n.txt"] and pending_why == "")

    _git(repo, "mv", os.path.join("keep", "a.txt"), os.path.join("keep", "z.txt"))
    renamed, _why = M.uncommitted(repo, ["keep"])
    check("sc7 a RENAME is reported as the name that exists now. Porcelain writes "
          "`R  old -> new` and a slice off the front keeps the old one, which is a "
          "path no `git add` can stage: %r" % (renamed,),
          "keep/z.txt" in renamed
          and not any("->" in p for p in renamed))
    _git(repo, "reset", "-q", "--hard")

    nothing = M.answer([], quiet="there was nothing")
    empty = M.answer([], committed=True, commit="0" * 40, staged=[])
    check("sc8 'there was nothing to commit' and 'the commit carried nothing' are "
          "different claims, and `committed` is its own field so they cannot "
          "render the same. Read off a falsy `staged` list they would: %r / %r"
          % (nothing["committed"], empty["committed"]),
          nothing["committed"] is False and empty["committed"] is True
          and nothing["staged"] == [] and empty["staged"] == [])

    said = []
    M.render(M.answer(["a record went missing"], refused="the index holds work",
                      foreign=["src/a.py"], kind="foreign-staged"), "[a-verb]", out=said.append)
    check("sc9 a refusal prints the degraded lines, the verb's own name and every "
          "path it refused over - and stops there rather than falling through to "
          "the committed branch, which would print a SHA for a commit nobody "
          "made: %r" % (said,),
          said == ["  degraded: a record went missing",
                   "[a-verb] REFUSED: the index holds work",
                   "    already staged: src/a.py"])

    quiet_said, done_said = [], []
    M.render(M.answer([], quiet="nothing was uncommitted"), "[b-verb]",
             out=quiet_said.append)
    M.render(M.answer([], committed=True, commit="abcdef0123456789",
                      staged=["docs/audit/audit-plan.json"], journalled=False),
             "[b-verb]", out=done_said.append)
    check("sc10 the PREFIX is the only thing that differs between the two verbs "
          "using this renderer, and a commit whose journal row could not be "
          "written says so - the commit happened and nothing in the trail points "
          "at it, which is the one thing a reader cannot find out later: %r / %r"
          % (quiet_said, done_said),
          quiet_said == ["[b-verb] nothing was uncommitted"]
          and done_said[0] == "[b-verb] committed abcdef012345"
          and done_said[1] == "    docs/audit/audit-plan.json"
          and "journal row could NOT be written" in done_said[2])

    # --- the header a commitlint repository will take -------------------------
    # BOTH WRITERS OPEN WITH TEXT THEY OWN AND CLOSE WITH TEXT A CALLER GAVE
    # THEM, and every repair to the opening spent some of the one commitlint rule
    # nothing was measuring from inside the code. The caller's half had no bound
    # at all, so a long `--subject` produced a header a husky+commitlint repo
    # refuses AFTER the files are staged, leaving somebody to finish the commit
    # by hand - which is the failure the fixed opening exists to prevent,
    # reached from the other end.
    fixed = "chore(audit-index): phase P1 - "
    short = M.fitted_header(fixed, "carried alone")
    long_subject = "x" * (M.HEADER_MAX_CHARS * 2)
    cut = M.fitted_header(fixed, long_subject)
    check("sc11 a header with room to spare is returned untouched, so the "
          "overwhelming majority of commits read exactly as they did before "
          "anything was bounded: %r" % (short,),
          short == fixed + "carried alone"
          and M.SUBJECT_TRUNCATED not in short)
    check("sc12 ...and one that would overrun is cut IN THE SUBJECT: the "
          "opening the command owns survives whole, the header fits the bound, "
          "and the cut says so rather than leaving a short subject and a "
          "shortened one identical in `git log`: %r" % (cut,),
          cut.startswith(fixed) and len(cut) <= M.HEADER_MAX_CHARS
          and cut.endswith(M.SUBJECT_TRUNCATED)
          and len(cut) > len(fixed) + len(M.SUBJECT_TRUNCATED))
    # SECOND DIRECTION, and the one a clamp gets wrong by cutting the wrong end:
    # a command whose own opening has outgrown the bound has a defect this
    # function cannot repair, and writing the marker into a header that is still
    # too long would hide it behind a line that looks bounded.
    outgrown = "z" * (M.HEADER_MAX_CHARS + 10) + ": "
    check("sc13 ...and an opening with no room left for any of the subject "
          "comes back ALONE, marker included, because a cut that cannot be made "
          "in the caller's half is not a cut to make in the command's: %r"
          % (M.fitted_header(outgrown, "a subject nobody will read"),),
          M.fitted_header(outgrown, "a subject nobody will read") == outgrown)
    _row_cases(check, tmp)
    _staging_cases(check, tmp, outside)
    _close_evidence_cases(check, tmp)
    _declared_answer_cases(check, tmp)
    _header_fit_cases(check, tmp)
    _commit_argv_scan_cases(check)
    _earlier_attempt_cases(check, tmp)
    _undeclared_changes_cases(check, tmp, outside)
    _harness.stage(check, "sc-ss", lambda c: _start_record_cases(c, tmp))
    _readers_share_the_question_cases(check)
    _harness.stage(check, "sc-hd", lambda c: _head_memo_cases(c, tmp))
    _harness.stage(check, "sc-tb", lambda c: _tracking_batch_cases(c, tmp))
    _harness.stage(check, "sc-sh", _start_head_cases)
    _harness.stage(check, "sc-ct", lambda c: _commit_limit_cases(c, tmp))


# --- what a start leaves in the plan --------------------------------------------
# The plan is committed and pushed, so the record a start writes on the task is
# published: it may say when the start was and how much it saw, never which
# untracked files the tree held or anything computed from a file's bytes - a
# short digest of a low-entropy file is a guess away from its content. What the
# commit check compares stays in this clone, and survives the plugin's state
# directory being deleted, because the drive promises that deletion changes no
# outcome.
FUTURE = "2099-01-01T00:00:00Z"


def _digest_spellings(path):
    """Every spelling of `path`'s content digest a record could carry: the
    whole hex and each prefix of it from eight characters up."""
    full = (_journal_io.file_hash(path) or "").split(":", 1)[-1]
    return [full[:n] for n in range(8, len(full) + 1)]


def _record_of(repo, rels):
    """A start marker whose record, kept in `repo`'s clone as a start keeps
    it, holds exactly `rels` at their bytes now - a narrower record than a
    start would take of the whole tree, for a case about one path."""
    marker = {"attempt": 1, "startedAt": None, "dirtyPaths": len(rels),
              "record": "5a" * 16}
    where, why = M.start_record_path(repo, marker)
    assert where, why
    _write(where, json.dumps({"startedAt": None,
                              "paths": M.path_marks(repo, rels)}))
    return marker


def _start_record_cases(check, tmp):
    repo = _repo(tmp, "start-record")
    secret = os.path.join(repo, "notes", "private-plan.txt")
    _write(secret, "pin 4321\n")
    _write(os.path.join(repo, "keep", "a.txt"), "an edit from before\n")
    task = {"id": "P1.1", "attempts": 1, "startedAt": FUTURE}
    record, _said, why = M.take_start_snapshot(repo, task)
    text = json.dumps(record, sort_keys=True)
    leaked = [s for p in (secret, os.path.join(repo, "keep", "a.txt"))
              for s in _digest_spellings(p) if s in text]
    check("sc-ss1 the record a start writes on the task names no untracked "
          "path and carries no digest of any dirty path's bytes, at any "
          "prefix length: %r" % ((text[:300], leaked, why),),
          isinstance(record, dict) and why == ""
          and "private-plan" not in text and "notes/" not in text
          and leaked == [])

    held = M.start_paths(repo, record)[0] or {}
    adopted, awhy = M.adopt_start_paths(repo, record, ["keep/a.txt"])
    now = M.start_paths(repo, adopted)[0] if adopted else None
    check("sc-ad1 an adopted record drops the named path and keeps the rest, "
          "under a new record id with the same startedAt and attempt, and "
          "passes start_paths' consistency check: %r"
          % ((sorted(held), adopted, now, awhy),),
          "keep/a.txt" in held and isinstance(adopted, dict) and awhy == ""
          and adopted["record"] != record["record"]
          and adopted["startedAt"] == record["startedAt"]
          and adopted["attempt"] == record["attempt"]
          and now is not None and "keep/a.txt" not in now
          and sorted(now) == sorted(p for p in held if p != "keep/a.txt")
          and adopted["dirtyPaths"] == len(held) - 1)
    check("sc-ad2 the twin: the held record is left whole for the caller to "
          "drop once the plan carries the new marker: %r"
          % (M.start_paths(repo, record),),
          M.start_paths(repo, record)[0] == held)
    by_dir = M.adopt_start_paths(repo, record, ["keep/"])[0]
    by_prefix = M.adopt_start_paths(repo, record, ["kee"])[0]
    check("sc-ad3 an adopted directory drops every record path under it, and "
          "a sibling sharing only a prefix drops none: %r"
          % ((by_dir, by_prefix),),
          by_dir is not None and by_prefix is not None
          and "keep/a.txt" not in M.start_paths(repo, by_dir)[0]
          and M.start_paths(repo, by_prefix)[0] == held)

    many = _repo(tmp, "start-record-many")
    for n in range(40):
        _write(os.path.join(many, "scratch", "f%02d.txt" % (n,)), "%d\n" % (n,))
    wide, _s, _w = M.take_start_snapshot(many, dict(task))
    narrow = json.dumps(record, sort_keys=True)
    grown = json.dumps(wide, sort_keys=True)
    # The size of the published record is not the size of the dirt: forty
    # untracked files against two cost a few characters of a count at most.
    check("sc-ss2 the published record does not grow with the dirty tree - "
          "forty untracked files against two: %r" % ((len(narrow), len(grown)),),
          isinstance(wide, dict) and abs(len(grown) - len(narrow)) <= 4)

    # The commit check still tells older dirt from the attempt's own by the
    # record, after the plugin's whole state directory is deleted. `startedAt`
    # lies in the future, so an mtime fallback would call every path older
    # dirt: only the record can put the new and the changed paths in `during`.
    state = os.path.join(repo, ".claude", "state")
    _write(os.path.join(state, "attempts", "P1.1.json"), "{}\n")
    _write(os.path.join(repo, "keep", "a.txt"), "an edit from before\nand mine\n")
    _write(os.path.join(repo, "src", "made.txt"), "made during the attempt\n")
    _harness.remove_tree(state)
    paths = ["keep/a.txt", "notes/private-plan.txt", "src/made.txt"]
    told = M.attribute(repo, paths, record, FUTURE)
    check("sc-ss3 with the state directory deleted, the record still decides: "
          "the untouched untracked file predates the attempt, the new file and "
          "the edited one are during, and the edited one is mixed: %r" % (told,),
          told.get("basis") == M.BASIS_SNAPSHOT
          and told["predates"] == ["notes/private-plan.txt"]
          and told["during"] == ["keep/a.txt", "src/made.txt"]
          and told["mixed"] == ["keep/a.txt"])

    # The same published record read in a clone that never took it - what a
    # fresh clone, or another machine, holds - decides nothing by it: the
    # fallback dates by mtime and says the start's record is missing there.
    other = _repo(tmp, "start-record-elsewhere")
    _write(os.path.join(other, "notes", "private-plan.txt"), "pin 4321\n")
    there = M.attribute(other, ["notes/private-plan.txt"], record, FUTURE)
    check("sc-ss4 the record read in a clone that never took it falls back to "
          "the mtime and says the start's record is missing there: %r"
          % (there,),
          there.get("basis") != M.BASIS_SNAPSHOT
          and "mtime" in str(there.get("basis"))
          and "missing" in str(there.get("basis"))
          and there["predates"] == ["notes/private-plan.txt"])


# --- which paths an attempt changed that no task declares ----------------------
# Three readers ask it - the task commit, the close, the writer's set-aside - and
# each used to keep its own skip list, so a restore point the commit step named and
# left out was refused by the close. The function is one; these cases hold it, and
# hold the readers to calling it.
LONG_AGO = "2000-01-01T00:00:00Z"
RESTORE = ".claude/audit-backups/audit-plan.json.bak-20261022T155614Z"


def _undeclared_changes_cases(check, tmp, outside):
    repo = _repo(tmp, "undeclared")
    for rel in ("src/mine.py", "docs/book/journal.jsonl", RESTORE,
                ".claude/state/attempts/P1.1.json", ".claude/logs/gate.log",
                "stray.txt", ".claude/audit-backups-not/y"):
        _write(os.path.join(repo, *rel.split("/")), "x\n")
    asked = getattr(M, "undeclared_changes", None)
    got, why = (("missing", "missing") if asked is None else
                asked(repo, repo, {}, None, LONG_AGO, ["src"],
                      ["docs/book"]))
    shaped = isinstance(got, dict)
    during = got.get("during") if shaped else None
    check("sc-ua1 the one function answers which paths the attempt changed that "
          "no running task declares: what an owned entry covers is `covered`, the "
          "reader's bookkeeping and the plugin's state and log directories are "
          "gone, the plugin-owned restore point is named apart with its reason "
          "and is in NONE of during/predates/undated/strays, and a directory that "
          "only begins like a plugin-owned row stays a stray: %r" % ((got, why),),
          shaped and why == ""
          and sorted(during) == [".claude/audit-backups-not/y", "stray.txt"]
          and got["strays"] == during and got["undated"] == []
          and got["predates"] == [] and got["covered"] == ["src/mine.py"]
          and [p for p, _w in got["pluginOwned"]] == [RESTORE]
          and got["pluginOwned"][0][1].startswith("a restore point")
          and RESTORE not in during + got["strays"])

    # The other direction: the same tree with the restore point as the ONLY
    # change reports nothing to refuse and still names it - a function that
    # dropped plugin-owned state in silence passes the case above, since it
    # sees only what is missing from the strays.
    quiet = _repo(tmp, "undeclared-quiet")
    _write(os.path.join(quiet, *RESTORE.split("/")), "{}\n")
    only, _w = (("missing", "") if asked is None else
                asked(quiet, quiet, {}, None, LONG_AGO, [], []))
    check("sc-ua2 a restore point alone leaves nothing undeclared and is named: %r"
          % (only,),
          isinstance(only, dict) and only["strays"] == [] and only["during"] == []
          and [p for p, _w in only["pluginOwned"]] == [RESTORE])

    blind, blind_why = (("missing", "") if asked is None else
                        asked(outside, outside, {}, None, LONG_AGO, [], []))
    check("sc-ua3 a tree git will not list is a reason, never an empty answer: %r"
          % ((blind, blind_why[:60]),),
          blind is None and blind_why.startswith("git would not describe"))

    # A START SNAPSHOT DECIDES WHEN ONE EXISTS: the restore point's bytes at the
    # start do not matter - plugin-owned state is never attributed at all.
    record = _record_of(repo, ["stray.txt"])
    kept, _w = (("missing", "") if asked is None else
                asked(repo, repo, {}, record, LONG_AGO, ["src"], ["docs/book"]))
    check("sc-ua4 with a start snapshot, a path dirty at the same bytes predates "
          "the attempt and the plugin-owned one is still named, not attributed: %r"
          % (kept,),
          isinstance(kept, dict) and kept["predates"] == ["stray.txt"]
          and kept["during"] == [".claude/audit-backups-not/y"]
          and [p for p, _w in kept["pluginOwned"]] == [RESTORE])

    # THE CONFIGURATION FILE IS THE PLUGIN'S ONLY WHILE GIT DOES NOT TRACK IT.
    # One answer for the commit, the close and the set-aside, so the case asks
    # the function and the table placement they all read. Each shape
    # below separates a wrong implementation from the right one: a committed config
    # edited (a table that exempts it by name keeps it out of every list), an
    # untracked config (a guard that refuses all config over-fires), a
    # committed `.gitignore` the plugin's own writers appended to (that row
    # stays the plugin's - a task's own line in it is `_ignore_file_cases`'),
    # and a git that cannot answer (the loud side).
    config_rel = ".claude/audit.config.json"
    ignore_rel = ".claude/.gitignore"
    held = _repo(tmp, "undeclared-config-tracked")
    _write(os.path.join(held, *config_rel.split("/")), "{}\n")
    _write(os.path.join(held, *ignore_rel.split("/")), "x\n")
    _git(held, "add", "-A")
    _git(held, "commit", "-q", "-m", "the project commits its config")
    _write(os.path.join(held, *config_rel.split("/")), '{"edited": true}\n')
    _plugin_appends(os.path.join(held, ".claude"))
    edited, _w = (("missing", "") if asked is None else
                  asked(held, held, {}, None, LONG_AGO, [], []))
    fresh = _repo(tmp, "undeclared-config-untracked")
    _write(os.path.join(fresh, *config_rel.split("/")), "{}\n")
    created, _w = (("missing", "") if asked is None else
                   asked(fresh, fresh, {}, None, LONG_AGO, [], []))
    unknown_refuses = getattr(M, "UNKNOWN_REFUSES", "missing")
    unknown_protects = getattr(M, "UNKNOWN_PROTECTS", "missing")
    placed = M.plugin_owned_rels(held, held, unknown_refuses)
    set_aside = M.split_plugin_owned([config_rel, ignore_rel], placed)
    blind_rows = M.plugin_owned_rels(outside, outside, unknown_refuses)
    check("sc-ua9 a TRACKED configuration file that was edited is an undeclared "
          "change - in during and strays, in no plugin-owned list, and not in "
          "the rows the set-aside places - while the ignore file beside it, "
          "tracked and appended to by the plugin's own writers, stays "
          "plugin-owned; the same configuration file untracked is "
          "named and left out; and where git cannot say it is not exempted: %r"
          % ((edited, created, placed, blind_rows),),
          isinstance(edited, dict) and isinstance(created, dict)
          and edited["during"] == [config_rel] and edited["strays"] == [config_rel]
          and [p for p, _w in edited["pluginOwned"]] == [ignore_rel]
          and set_aside[0] == [config_rel]
          and [p for p, _w in set_aside[1]] == [ignore_rel]
          and created["strays"] == [] and created["during"] == []
          and [p for p, _w in created["pluginOwned"]] == [config_rel]
          and config_rel not in [rel for rel, _w in blind_rows])

    _tracking_unknown_cases(check, held, fresh, config_rel, ignore_rel,
                            unknown_refuses, unknown_protects)
    _ignore_file_cases(check, tmp, asked, ignore_rel)


def _plugin_appends(claude):
    """Run every writer of `<claude>/.gitignore` the plugin has, through the
    real writer and the real table, so a case that calls the result the
    plugin's own write is not one this suite typed. A tree without the
    table writes nothing, so the cases that read the result go red by
    assertion there rather than stopping the suite."""
    mio = M._mio
    if not hasattr(mio, "claude_ignore_rows"):
        return
    for writer in (mio.RESTORE_POINT_WRITER, mio.PANEL_WRITER):
        if not mio.ensure_claude_ignored(claude, mio.claude_ignore_rows(writer)):
            raise RuntimeError("the %s ignore lines could not be written in %s"
                               % (writer, claude))


def _ignore_file_cases(check, tmp, asked, ignore_rel):
    """A COMMITTED `.claude/.gitignore` IS THE PLUGIN'S ONLY WHILE ITS CHANGE
    ADDS NOTHING BUT LINES THE PLUGIN WRITES. Each foreign shape is one a
    by-name exemption waves through and a line-count or added-only reading
    each miss one of: a line of the task's own, the plugin's lines with one
    of the task's among them, a line taken away while the plugin's were
    added, and the file deleted. The allow side runs the plugin's real
    writers, so a reading that refuses every tracked ignore file goes red."""
    committed = "node_modules/\n"
    def edited(name, after):
        repo = _repo(tmp, "ignore-" + name)
        gi = os.path.join(repo, *ignore_rel.split("/"))
        _write(gi, committed)
        _git(repo, "add", "--", ignore_rel)
        _git(repo, "commit", "-q", "-m", "the project commits its ignore file")
        after(repo, gi)
        return repo

    def own_line(repo, gi):
        _write(gi, committed + "secrets.env\n")

    def mixed(repo, gi):
        _plugin_appends(os.path.dirname(gi))
        with io.open(gi, "a", encoding="utf-8") as fh:
            fh.write("secrets.env\n")

    def dropped(repo, gi):
        _write(gi, "")
        _plugin_appends(os.path.dirname(gi))

    def deleted(repo, gi):
        os.remove(gi)

    def plugin(repo, gi):
        _plugin_appends(os.path.dirname(gi))

    def answer(repo):
        got, why = (("missing", "") if asked is None else
                    asked(repo, repo, {}, None, LONG_AGO, [], []))
        if not isinstance(got, dict):
            return (got, why)
        return (got["during"] + got["undated"], got["strays"],
                [p for p, _w in got["pluginOwned"]])

    foreign = dict((name, answer(edited(name, how)))
                   for name, how in (("own-line", own_line), ("mixed", mixed),
                                     ("dropped", dropped),
                                     ("deleted", deleted)))
    check("sc-ua21 a committed ignore file whose change adds a line the plugin "
          "does not write - its own line alone, the plugin's lines with it, a "
          "line taken away beside the plugin's, the file deleted - is an "
          "undeclared change - in strays, and in during or (deleted, with no "
          "file to date) undated - and in no plugin-owned list: "
          "%r" % (foreign,),
          all(got == ([ignore_rel], [ignore_rel], [])
              for got in foreign.values()) and len(foreign) == 4)

    ours = edited("plugin", plugin)
    with io.open(os.path.join(ours, *ignore_rel.split("/")),
                 encoding="utf-8") as fh:
        appended = fh.read()
    fresh = _repo(tmp, "ignore-untracked")
    _plugin_appends(os.path.join(fresh, ".claude"))
    allowed = (answer(ours), answer(fresh))
    check("sc-ua22 ALLOW: the same committed file appended to by the plugin's "
          "own writers - every row of the one table, written by the real "
          "writer - is plugin-owned and refuses nothing, and so is the file "
          "those writers create where none was committed; this goes red under "
          "a reading that refuses every tracked ignore file: %r"
          % ((allowed, appended.count("\n")),),
          allowed[0] == ([], [], [ignore_rel])
          and allowed[1] == ([], [], [ignore_rel])
          and appended.startswith(committed)
          and appended.count("\n")
          == 1 + 2 * len(getattr(M._mio, "CLAUDE_IGNORE_LINES", ())))

    real_run_git = M.run_git

    def blind_to_head(git_root, args, *rest, **kwargs):
        # Only HEAD's copy of the ignore file: tracked-or-not and the status
        # listing are still answered.
        if list(args[:2]) == ["cat-file", "blob"]:
            return 128, "", "fatal: HEAD's copy could not be read (fixture)"
        return real_run_git(git_root, args, *rest, **kwargs)

    M.run_git = blind_to_head
    try:
        blind = dict((how, _placed(ours, how))
                     for how in (M.UNKNOWN_REFUSES, M.UNKNOWN_PROTECTS))
        blind_answer = answer(ours)
    finally:
        M.run_git = real_run_git
    check("sc-ua23 where HEAD's copy of a committed ignore file cannot be read, "
          "a reader that refuses does not place it, so the commit and the close "
          "count it among the strays, and a reader that protects does place "
          "it: %r" % ((blind, blind_answer),),
          ignore_rel not in blind[M.UNKNOWN_REFUSES]
          and ignore_rel in blind[M.UNKNOWN_PROTECTS]
          and blind_answer == ([ignore_rel], [ignore_rel], []))


def _rel_names(rows):
    return [rel for rel, _why in rows]


def _placed(project, when_unknown):
    """The rels `plugin_owned_rels` places under `project`, or the exception
    the call raised - a case about the argument must see a refusal as data."""
    try:
        return _rel_names(M.plugin_owned_rels(project, project, when_unknown))
    except Exception as exc:
        return "%s: %s" % (exc.__class__.__name__, exc)


def _tracking_unknown_cases(check, held, fresh, config_rel, ignore_rel,
                            unknown_refuses, unknown_protects):
    """Whether git tracks the configuration file has THREE answers, and the two
    kinds of reader want opposite things from the third. The commit and the
    close REFUSE what is not known to be the plugin's own; the set-aside
    REVERTS what is not protected, so for it an unknown must protect. Each case
    below is built to separate a direction chosen by the reader from one chosen
    by the function, and from an unknown that is read as tracked or untracked
    for everyone."""
    real_run_git = M.run_git

    def blind_to_tracking(git_root, args, *rest, **kwargs):
        # Only the tracked-or-not question: the status listing, which every
        # reader needs first, is still answered.
        if list(args[:3]) == ["ls-files", "-z", "--"]:
            return None, "", "git could not be run (fixture)"
        return real_run_git(git_root, args, *rest, **kwargs)

    known = [(_placed(held, how), _placed(fresh, how))
             for how in (unknown_refuses, unknown_protects)]
    check("sc-ua12 ALLOW: where git CAN answer, the direction argument changes "
          "nothing - a tracked configuration file is placed under neither, an "
          "untracked one under both, and the ignore file under both - so a "
          "function that applies the unknown rule to every answer goes red "
          "here: %r" % (known,),
          known[0] == known[1] and config_rel not in known[0][0]
          and ignore_rel in known[0][0] and config_rel in known[0][1])

    M.run_git = blind_to_tracking
    try:
        blind = dict((label, (_placed(held, how), _placed(fresh, how)))
                     for label, how in (("refuse", unknown_refuses),
                                        ("protect", unknown_protects)))
        refusal_commit = _commit_refusal(fresh, config_rel)
        refusal_close = _close_leftovers(fresh, config_rel)
    finally:
        M.run_git = real_run_git
    refusal_commit_known = _commit_refusal(fresh, config_rel)
    refusal_close_known = _close_leftovers(fresh, config_rel)
    check("sc-ua13 where git cannot say whether the configuration file is "
          "tracked, a reader that refuses does not place it and a reader that "
          "protects does - for an edited tracked file and an untracked one "
          "alike, and the committed ignore file, whose change is read only "
          "once git says it is tracked, goes the same way: %r" % (blind,),
          config_rel not in blind["refuse"][0] and config_rel not in blind["refuse"][1]
          and config_rel in blind["protect"][0] and config_rel in blind["protect"][1]
          and ignore_rel not in blind["refuse"][0]
          and ignore_rel in blind["protect"][0])

    check("sc-ua14 the direction is a required argument with two values, so no "
          "reader gets one by default or by a misspelling: %r"
          % ((_placed_without_direction(fresh), _placed(fresh, "protects")),),
          _placed_without_direction(fresh).startswith("TypeError")
          and _placed(fresh, "protects").startswith("ValueError")
          and unknown_refuses != unknown_protects)

    check("sc-ua15 the commit step, asked while git cannot say whether an "
          "untracked configuration file is tracked, refuses it as an undeclared "
          "change instead of leaving it out; asked while git can say, it leaves "
          "it out and refuses nothing: %r"
          % ((refusal_commit, refusal_commit_known),),
          config_rel in refusal_commit[0] and refusal_commit[1] == []
          and refusal_commit_known[0] == ""
          and refusal_commit_known[1] == [config_rel])

    check("sc-ua16 the close, asked the same, counts the file among what the "
          "task left behind instead of naming it plugin-owned; asked while git "
          "can say, it is named plugin-owned and left out of both lists: %r"
          % ((refusal_close, refusal_close_known),),
          refusal_close[0] == [config_rel] and refusal_close[1] == []
          and refusal_close_known[0] == []
          and refusal_close_known[1] == [config_rel])


def _placed_without_direction(project):
    try:
        M.plugin_owned_rels(project, project)
    except Exception as exc:
        return "%s: %s" % (exc.__class__.__name__, exc)
    return "answered"


def _commit_refusal(repo, config_rel):
    """`(refusal text, plugin-owned paths named)` of the commit step's
    `attempt_refusal` over `repo` with a task that declares no files."""
    task = {"id": "P1.1", "status": "in_progress", "files": [], "attempts": 1,
            "startedAt": LONG_AGO}
    manifest = {"phases": [{"id": "P1", "tasks": [task]}]}
    targets = {"paths": [], "declared": [], "records": []}
    refusal, _notes, attribution = CTW.attempt_refusal(
        manifest, task, repo, repo, {}, targets, [])
    return refusal, list((attribution or {}).get("pluginOwned") or [])


def _close_leftovers(repo, config_rel):
    """`(left, plugin-owned paths named)` of the close's
    `_uncommitted_leftovers` over `repo` with a task that declares no files."""
    task = {"id": "P1.1", "status": "in_progress", "files": [], "attempts": 1,
            "startedAt": LONG_AGO}
    plan = {"phases": [{"id": "P1", "tasks": [task]}]}
    mpath = os.path.join(repo, "docs", "audit", "audit-plan.json")
    left, during, _basis, named = AT._uncommitted_leftovers(
        repo, {}, mpath, {}, repo, plan, task)
    return left + during, [path for path, _why in named]


# --- every header git is handed is fitted --------------------------------------
def _built_header(tmp, name, header, delete):
    """`(committed, header git recorded)` of one scoped commit in a fresh repo:
    through `commit_from_index` when `delete` (a deletion only the index holds),
    else through `stage_and_commit`'s pathspec commit."""
    repo = _repo(tmp, name)
    if delete:
        os.remove(os.path.join(repo, "keep", "a.txt"))
    else:
        _write(os.path.join(repo, "keep", "a.txt"), "changed\n")
    rel = "keep/a.txt"
    kinds = M.classify(repo, [(rel, True)])
    done = M.stage_and_commit(repo, [rel], kinds,
                              [header, "a body line"], lambda found: "foreign")
    return done["committed"], _git(repo, "log", "-1", "--format=%B").split(
        "\n\n")[0]


def _header_fit_cases(check, tmp):
    lead = "feat(P1.1): audit - "
    long_subject = "a long subject\nover two lines " + "z" * 120 + "."
    for label, delete in (("pathspec", False), ("index", True)):
        made, header = _built_header(tmp, "fit-%s" % (label,),
                                     (lead, long_subject), delete)
        check("sc-hf1-%s fit - the header the %s commit hands git is at most "
              "HEADER_MAX_CHARS, one line, its `type(scope): ` lead intact and "
              "the cut marked: %r" % (label, label, header),
              made and len(header) <= M.HEADER_MAX_CHARS
              and header.startswith(lead) and "\n" not in header
              and header.endswith(M.SUBJECT_TRUNCATED)
              and header[len(lead):].startswith("a long subject over two"))
        made, header = _built_header(tmp, "quiet-%s" % (label,),
                                     (lead, "short work"), delete)
        check("sc-hf2-%s ...and a header with room passes through the %s "
              "commit unchanged: %r" % (label, label, header),
              made and header == lead + "short work")
    made, header = _built_header(tmp, "stop", (lead, "the work. "), False)
    check("sc-hf3 the subject's trailing full stop and whitespace are dropped "
          "before git sees it: %r" % (header,),
          made and header == lead + "the work")
    check("sc-hf4 header_line leaves an inner full stop and a bare string "
          "with no lead whole: %r"
          % ([M.header_line((lead, "v1.2 of it")), M.header_line("plain")],),
          M.header_line((lead, "v1.2 of it")) == lead + "v1.2 of it"
          and M.header_line("plain") == "plain")


# The only functions under scripts/ allowed to build a `git commit` argv, and
# the call each must pass its paragraphs through.
COMMIT_BUILDERS = {"stage_and_commit", "commit_from_index"}
FITTING_CALL = "git_paragraphs(paragraphs)"


def commit_argv_sites(root):
    """`[(rel, function)]` of every list literal opening with `"commit"` in a
    `.py` under `root`, with the function enclosing it."""
    import ast
    sites = []
    for base, _dirs, files in os.walk(root):
        for fname in sorted(files):
            if not fname.endswith(".py"):
                continue
            path = os.path.join(base, fname)
            with io.open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for fn in ast.walk(tree):
                if not isinstance(fn, ast.FunctionDef):
                    continue
                for node in ast.walk(fn):
                    if (isinstance(node, ast.List) and node.elts
                            and isinstance(node.elts[0], ast.Constant)
                            and node.elts[0].value == "commit"):
                        sites.append((os.path.relpath(path, root), fn.name))
    return sorted(set(sites))


def _commit_argv_scan_cases(check):
    import ast
    import _output
    sites = commit_argv_sites(_output.SCRIPTS_DIR)
    outside = [s for s in sites if os.path.basename(s[0]) != "_scoped_commit.py"
               or s[1] not in COMMIT_BUILDERS]
    check("sc-hf5 every `git commit` argv under scripts/ is built by "
          "_scoped_commit's two builders, so no caller reaches git around the "
          "fit: %r" % (sites,),
          not outside and set(s[1] for s in sites) == COMMIT_BUILDERS,
          repr(outside))
    with io.open(M.__file__, encoding="utf-8") as fh:
        source = fh.read()
    tree = ast.parse(source)
    unfitted = [fn.name for fn in ast.walk(tree)
                if isinstance(fn, ast.FunctionDef) and fn.name in COMMIT_BUILDERS
                and FITTING_CALL not in ast.get_source_segment(source, fn)]
    check("sc-hf6 ...and each builder hands git its paragraphs through "
          "`%s`: %r" % (FITTING_CALL, unfitted), unfitted == [])


# --- every reader asks it ------------------------------------------------------
# NOT A COMMENT, A SCAN. The defect is a reader computing the skip list itself,
# and a reader can do that in a way no one has written yet, so the check is on
# what the readers MAY NOT NAME rather than on the instance that was found.
READERS = (("governance", "commit-task-work.py"), ("manifest", "audit-task.py"),
           ("governance", "drive-phase.py"))
# The table of plugin-owned rows and the runtime directories are asked through
# `_scoped_commit` and nowhere else. `attempt_strays` is the retired door: a
# caller handing it a `skip` is exactly the reader-owned list.
ONLY_IN_THE_SHARED_FUNCTION = ("plugin_owned_under", "PLUGIN_OWNED_IN_CLAUDE",
                               "attempt_strays")
READER_NAMES = ("logs_dir",)
HOME_OF_THE_TABLE = ("_manifest_io.py", "_scoped_commit.py")


def _names_in(source):
    """Every identifier `source` reads or writes as a Name or an attribute -
    code only, so a comment or a docstring explaining the rule cannot trip it."""
    import ast
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Name):
            names.append(node.id)
        elif isinstance(node, ast.Attribute):
            names.append(node.attr)
    return names


def reader_violations(source, shared=ONLY_IN_THE_SHARED_FUNCTION):
    """The names in `source` a reader may not use, each as often as it appears."""
    names = _names_in(source)
    return sorted(n for n in names if n in shared + READER_NAMES)


def _calls_of(source, attr):
    import ast
    return len([n for n in ast.walk(ast.parse(source))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and n.func.attr == attr])


# The tracked-or-not question, under its private name and the public one it
# must not carry.
TRACKING_NAMES = ("_tracking", "tracking")


def _callers_of(source, names):
    """The function each call of one of `names` (a bare name or an attribute)
    sits in, in source order; `<module>` for a call outside every function."""
    import ast
    found = []

    def visit(node, where):
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(
                child, (ast.FunctionDef, ast.AsyncFunctionDef)) else where
            if isinstance(child, ast.Call):
                func = child.func
                called = func.attr if isinstance(func, ast.Attribute) else \
                    getattr(func, "id", None)
                if called in names:
                    found.append(where)
            visit(child, inner)
    visit(ast.parse(source), "<module>")
    return found


def _directions_of(source, name):
    """For each call of `name` (a bare name or an attribute), the last name of
    its third argument - `UNKNOWN_REFUSES` for `_scoped_commit.UNKNOWN_REFUSES`
    - or `-` when the call passes fewer than three arguments."""
    import ast
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.attr if isinstance(func, ast.Attribute) else \
            getattr(func, "id", None)
        if called != name:
            continue
        third = node.args[2] if len(node.args) >= 3 else None
        found.append(third.attr if isinstance(third, ast.Attribute) else
                     getattr(third, "id", "?") if third is not None else "-")
    return found


# WHAT A READER MAY DO WITH THE ANSWER. The names above catch the primitives
# that were found in a reader's own skip list, and nothing else: a reader that
# post-filters `changes["during"]` with a skip of its own names none of them.
# So the second half of the scan is on the SHAPE of the use. The answer is read
# by key only - `R["key"]`, or `R is None` - so `dict(R)`, `R.get`, iterating
# it or handing it on are named. A list read off it by a key in
# `UNDECLARED_KEYS` is followed: a name assigned from any expression holding
# such a read, or another followed name - through a call, a tuple, an `or` -
# is followed too. Such a list may be narrowed only by a membership test
# against a lower-case name the reader binds in the same function from
# something other than a literal (`p in recorded`), or a by-key read of one;
# any other condition on it - a prefix, a call, an attribute, a literal, an
# upper-case or module-level list - is a rule about which paths count, which
# is the shared function's alone. A followed list handed as an argument to a
# call is named unless the callee only presents it (`PRESENTATION_CALLS`) or
# is a function of the same file, which is then scanned with that parameter
# followed. A loop over one is named when it skips with `continue` or holds a
# branch, on any condition but that membership test, that uses the loop
# variable.
#
# WHAT IT CANNOT SEE: a followed list narrowed in place by its own methods
# (`during.remove(p)`) or by a slice, a helper reached through another
# module's attribute is named rather than followed, and anything a reader
# does by a route the AST does not show (`getattr`, `exec`). `covered` is
# outside the followed set on purpose: it is work in flight, and the close
# narrows it to its own task's files.
RESULT_KEYS = ("during", "predates", "undated", "strays", "covered", "mixed",
               "cleanAtStart", "pluginOwned", "basis")
UNDECLARED_KEYS = ("during", "predates", "undated", "strays", "mixed",
                   "cleanAtStart", "pluginOwned")
# Callees a followed list may be handed to: each counts, orders, copies or
# prints it, and none chooses which paths count.
PRESENTATION_CALLS = ("len", "sorted", "set", "list", "tuple", "str", "join")


def _key_of(node):
    """The constant string a Subscript indexes with, or None (3.8 wraps it in
    an `Index`; later versions do not)."""
    index = node.slice
    if index.__class__.__name__ == "Index":
        index = index.value
    import ast
    if isinstance(index, ast.Constant) and isinstance(index.value, str):
        return index.value
    return None


def _asks(node):
    import ast
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "undeclared_changes")


def _target_names(node):
    """The names an assignment target binds, through tuples and starred
    elements."""
    import ast
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [n for elt in node.elts for n in _target_names(elt)]
    if isinstance(node, ast.Starred):
        return _target_names(node.value)
    return []


def _assigned_values(fn, name):
    """Every value `name` is assigned from in `fn`."""
    import ast
    values = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and any(
                name in _target_names(t) for t in node.targets):
            values.append(node.value)
        elif isinstance(node, ast.AugAssign) and name in _target_names(node.target):
            values.append(node.value)
    return values


def _only_membership(cond, fn):
    """True for `x in y` / `x not in y` where `y` - or the name a by-key read
    `y[...]` is taken from - is a lower-case name `fn` binds, and never from a
    literal: a test against what the reader computed there, not against a
    list it wrote, a module's list or a call's answer."""
    import ast
    if not (isinstance(cond, ast.Compare) and len(cond.ops) == 1
            and isinstance(cond.ops[0], (ast.In, ast.NotIn))):
        return False
    root = cond.comparators[0]
    while isinstance(root, ast.Subscript) and _key_of(root) is not None:
        root = root.value
    if not (isinstance(root, ast.Name) and root.id == root.id.lower()):
        return False
    values = _assigned_values(fn, root.id)
    literals = (ast.Constant, ast.List, ast.Tuple, ast.Set, ast.Dict)
    return bool(values) and not any(isinstance(v, literals) for v in values)


def _callee(func):
    import ast
    if isinstance(func, ast.Attribute):
        return func.attr
    return func.id if isinstance(func, ast.Name) else None


def _scan_function(fn, names, seed, defs, seen):
    """The violations in `fn`, where `names` hold the answer itself and `seed`
    the names already followed as an undeclared list (a helper's parameter);
    each same-file helper handed a followed list is scanned once per
    parameter, through `seen`."""
    import ast
    found = set()

    def list_read(node, followed):
        if isinstance(node, ast.Subscript) \
                and isinstance(node.value, ast.Name) \
                and node.value.id in names \
                and _key_of(node) in UNDECLARED_KEYS:
            return True
        return isinstance(node, ast.Name) and node.id in followed

    def reads(expr, followed):
        return any(list_read(n, followed) for n in ast.walk(expr))

    def carries(arg, followed):
        """Whether an argument IS a followed list, not merely mentions one."""
        if list_read(arg, followed):
            return True
        if isinstance(arg, ast.Starred):
            return carries(arg.value, followed)
        if isinstance(arg, ast.BoolOp):
            return any(carries(v, followed) for v in arg.values)
        if isinstance(arg, ast.IfExp):
            return carries(arg.body, followed) or carries(arg.orelse, followed)
        return False

    followed = set(seed)
    grew = True
    while grew:
        grew = False
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AugAssign):
                targets = [node.target]
            else:
                continue
            if not reads(node.value, followed):
                continue
            for name in [n for t in targets for n in _target_names(t)]:
                if name not in followed:
                    followed.add(name)
                    grew = True

    parents = {}
    for node in ast.walk(fn):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and node.id in names \
                and isinstance(node.ctx, ast.Load):
            up = parents.get(node)
            by_key = (isinstance(up, ast.Subscript) and up.value is node
                      and _key_of(up) in RESULT_KEYS)
            is_none = (isinstance(up, ast.Compare) and up.left is node
                       and all(isinstance(o, (ast.Is, ast.IsNot))
                               for o in up.ops)
                       and all(isinstance(c, ast.Constant)
                               and c.value is None for c in up.comparators))
            if not (by_key or is_none):
                found.add("line %d: the answer `%s` is used other than by "
                          "key" % (node.lineno, node.id))
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp,
                             ast.DictComp)):
            for gen in node.generators:
                if reads(gen.iter, followed) and not all(
                        _only_membership(c, fn) for c in gen.ifs):
                    found.add("line %d: an undeclared list is narrowed by "
                              "a rule of the reader's own" % (node.lineno,))
        if isinstance(node, ast.For) and reads(node.iter, followed):
            loop_names = set(_target_names(node.target))
            body = [n for stmt in node.body for n in ast.walk(stmt)]
            if any(isinstance(n, ast.Continue) for n in body):
                found.add("line %d: an undeclared list is skipped through by "
                          "the reader" % (node.lineno,))
            if any(isinstance(n, ast.If) and not _only_membership(n.test, fn)
                   and any(isinstance(m, ast.Name) and m.id in loop_names
                           for branch in n.body + n.orelse
                           for m in ast.walk(branch))
                   for n in body):
                found.add("line %d: an undeclared list is filtered by a "
                          "branch in the reader's loop" % (node.lineno,))
        if isinstance(node, ast.Call) and not _asks(node):
            callee = _callee(node.func)
            handed = [(i, a) for i, a in enumerate(node.args)
                      if carries(a, followed)]
            handed += [(kw.arg, kw.value) for kw in node.keywords
                       if kw.arg is not None and carries(kw.value, followed)]
            if not handed or callee in PRESENTATION_CALLS:
                continue
            helper = defs.get(callee) if isinstance(node.func, ast.Name) else None
            if helper is None:
                found.add("line %d: an undeclared list is handed to `%s`, "
                          "which the scan does not follow"
                          % (node.lineno, callee))
                continue
            params = [a.arg for a in helper.args.args]
            for where, _arg in handed:
                param = params[where] if isinstance(where, int) \
                    and where < len(params) else where
                if param not in params:
                    found.add("line %d: an undeclared list is handed to `%s` "
                              "past its named parameters" % (node.lineno, callee))
                elif (callee, param) not in seen:
                    seen.add((callee, param))
                    found |= _scan_function(helper, set(), {param}, defs, seen)
    return found


def result_scan(source):
    """`{"bound": n, "violations": [...]}` over every function in `source` that
    asks `undeclared_changes`, and every same-file helper it hands an
    undeclared list to: `bound` is how many answers were taken into a name (so
    a scan that reached nothing reads as nothing, not as clean), and each
    violation names a use of the answer other than by key, an ask whose answer
    is not bound to a name, or a narrowing of an undeclared list by anything
    but a membership test against a value the function computed."""
    import ast
    tree = ast.parse(source)
    defs = dict((n.name, n) for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    bound, found, seen = 0, set(), set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        asked = [n for n in ast.walk(fn) if _asks(n)]
        if not asked:
            continue
        names, took = set(), []
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign) and _asks(node.value):
                took.append(node.value)
                target = node.targets[0]
                if isinstance(target, ast.Tuple) and target.elts:
                    target = target.elts[0]
                if isinstance(target, ast.Name):
                    names.add(target.id)
        bound += len(names)
        for node in asked:
            if not any(node is t for t in took):
                found.add("line %d: the answer is not bound to a name"
                          % (node.lineno,))
        found |= _scan_function(fn, names, set(), defs, seen)
    return {"bound": bound, "violations": sorted(found)}


# The scripts/ walk of the table's home: how much of the tree it must reach
# before a clean verdict means anything. Well above the three readers and the
# two home modules, and well below the tree - the floor exists to refuse a walk
# that reached a handful of files, not to count the tree.
SCAN_FLOOR = 60


def scan_gaps(scanned):
    """Why a walk that read the `.py` files named in `scanned` cannot vouch for
    the tree: it read none, read fewer than `SCAN_FLOOR`, or missed a module the
    question is about."""
    gaps = []
    if not scanned:
        gaps.append("it read no `.py` file at all")
    elif len(scanned) < SCAN_FLOOR:
        gaps.append("it read %d `.py` files, fewer than the floor of %d"
                    % (len(scanned), SCAN_FLOOR))
    gaps.extend("it never reached %s" % (name,)
                for name in HOME_OF_THE_TABLE + tuple(n for _f, n in READERS)
                if name not in scanned)
    return gaps


def _readers_share_the_question_cases(check):
    import _output
    sources = {}
    for folder, name in READERS:
        with io.open(os.path.join(_output.SCRIPTS_DIR, folder, name),
                     encoding="utf-8") as fh:
            sources[name] = fh.read()
    found = dict((name, reader_violations(src)) for name, src in sources.items())
    check("sc-ua5 none of the three readers - the task commit, the close, the "
          "set-aside - names the plugin-owned table, the runtime-directory "
          "lookup or the retired door that took a caller's skip list: %r"
          % (found,), all(v == [] for v in found.values()))
    asks = dict((name, _calls_of(sources[name], "undeclared_changes"))
                for name in ("commit-task-work.py", "audit-task.py"))
    places = _calls_of(sources["drive-phase.py"], "plugin_owned_rels")
    check("sc-ua6 the commit and the close each ask `undeclared_changes` exactly "
          "once - a second ask in one reader is a second answer - and the "
          "set-aside asks the shared table: %r" % ((asks, places),),
          asks == {"commit-task-work.py": 1, "audit-task.py": 1} and places == 1)

    # WHICH WAY AN UNKNOWN GOES IS NAMED AT EVERY CALL, tree-wide. The direction
    # is a required argument, but a reader could still pass the wrong constant;
    # the commit and the close reach the rows only through `undeclared_changes`
    # (refusing), the set-aside asks directly (protecting), and nobody else asks.
    directions = {}
    for dirpath, _dirs, files in os.walk(_output.SCRIPTS_DIR):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            with io.open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                asked_with = _directions_of(fh.read(), "plugin_owned_rels")
            if asked_with:
                directions[name] = asked_with
    flipped = sources["drive-phase.py"].replace("_scoped_commit.UNKNOWN_PROTECTS",
                                                "_scoped_commit.UNKNOWN_REFUSES")
    bare = sources["drive-phase.py"].replace(
        'ctx["gitRoot"], _scoped_commit.UNKNOWN_PROTECTS))', 'ctx["gitRoot"]))')
    check("sc-ua17 under scripts/, `plugin_owned_rels` is asked in two places and "
          "each names its direction: the shared function refuses on an unknown, "
          "the set-aside protects; the scan reads a flipped constant and a "
          "missing argument as such (mutations landed: %s): %r"
          % (flipped != sources["drive-phase.py"]
             and bare != sources["drive-phase.py"], directions),
          directions == {"_scoped_commit.py": ["UNKNOWN_REFUSES"],
                         "drive-phase.py": ["UNKNOWN_PROTECTS"]}
          and flipped != sources["drive-phase.py"]
          and _directions_of(flipped, "plugin_owned_rels") == ["UNKNOWN_REFUSES"]
          and bare != sources["drive-phase.py"]
          and _directions_of(bare, "plugin_owned_rels") == ["-"])

    # WHAT AN UNKNOWN MEANS IS DECIDED IN ONE PLACE. The tracked-or-not answer
    # carries no direction, so a reader asking it directly would pick a side by
    # omission - the shape the required argument above removed. It is private,
    # and asked only by `plugin_owned_rels`; the walk is shown to see a third
    # caller planted in a reader.
    asking = []
    for dirpath, _dirs, files in os.walk(_output.SCRIPTS_DIR):
        for name in sorted(files):
            if name.endswith(".py"):
                with io.open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                    asking.extend((name, fn) for fn in
                                  _callers_of(fh.read(), TRACKING_NAMES))
    planted = sources["drive-phase.py"] + (
        "\n\ndef _decides(root, rel):\n"
        "    return _scoped_commit._tracking(root, rel) == 'unknown'\n")
    check("sc-ua20 under scripts/, the tracked-or-not question is private to "
          "`_scoped_commit` and asked only by `plugin_owned_rels`; a third "
          "caller planted in a reader is seen: %r / %r"
          % (asking, _callers_of(planted, TRACKING_NAMES)),
          asking == [("_scoped_commit.py", "plugin_owned_rels")]
          and callable(getattr(M, "_tracking", None))
          and not hasattr(M, "tracking")
          and _callers_of(planted, TRACKING_NAMES) == ["_decides"])

    # THE SCAN MUST BE ABLE TO FAIL, in both directions: a reader that computes
    # the list itself is named, and the shared spelling is not.
    own = ("def f(project):\n    for p, w in _mio.plugin_owned_under(project):\n"
           "        pass\n    return hc.logs_dir(root, {})\n")
    shared_ok = ("def f():\n    return _scoped_commit.undeclared_changes(1)\n"
                 "# plugin_owned_under named in a comment is not code\n")
    check("sc-ua7 the scan names a reader's own skip list and passes the shared "
          "call: %r" % ((reader_violations(own), reader_violations(shared_ok)),),
          reader_violations(own) == ["logs_dir", "plugin_owned_under"]
          and reader_violations(shared_ok) == [])

    # THE TABLE'S HOME, tree-wide: whoever else reads the rows is a reader with a
    # list of its own, whichever file it sits in.
    scanned, outside = [], []
    for dirpath, _dirs, files in os.walk(_output.SCRIPTS_DIR):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            scanned.append(name)
            if name in HOME_OF_THE_TABLE:
                continue
            with io.open(os.path.join(dirpath, name), encoding="utf-8") as fh:
                if "plugin_owned_under" in _names_in(fh.read()):
                    outside.append(name)
    # A WALK THAT READ NOTHING FINDS NOTHING, and `outside == []` over an empty
    # walk is the same green as over the whole tree: the verdict also stands on
    # what was read, and `scan_gaps` is shown to refuse an empty walk and a
    # short one.
    gaps = scan_gaps(scanned)
    check("sc-ua8 under scripts/, only the table's own module and the shared "
          "function read `plugin_owned_under`, over a walk that read %d `.py` "
          "files, reached both home modules and every reader (gaps: %r): %r"
          % (len(scanned), gaps, outside),
          outside == [] and gaps == []
          and scan_gaps([]) != [] and scan_gaps(["a.py", "b.py", "c.py"]) != []
          and len(scan_gaps(scanned[:SCAN_FLOOR - 1])) >= 1)

    # THE SHAPE OF THE USE, over the two readers that take the answer. `bound`
    # must be one each: a scan that reached no ask would report no violation.
    taken = dict((name, result_scan(sources[name]))
                 for name in ("commit-task-work.py", "audit-task.py"))
    check("sc-ua10 the commit and the close each take the answer into one name "
          "and read it by key only - no rebuilding it, no condition of their "
          "own on an undeclared list: %r" % (taken,),
          all(t["bound"] == 1 and t["violations"] == [] for t in taken.values()))

    # THE SCAN MUST SEE WHAT THE NAME LIST CANNOT. Each mutation is made in the
    # real source of the commit step and shown to have landed; the first is the
    # post-filter of `during` with a skip of its own, which names none of the
    # retired primitives and so passed sc-ua5.
    real = sources["commit-task-work.py"]
    anchor = 'during = strays["during"]'
    own_skip = real.replace(
        anchor, 'during = [p for p in strays["during"] '
                'if not p.startswith(".claude/")]')
    rebuilt = real.replace(anchor, 'during = dict(strays)["during"]')
    listed = real.replace(anchor, 'during = [p for p in strays["during"] '
                                  'if p not in SKIP_LIST]')
    through = real.replace(anchor, 'during = list(filter(lambda p: p, '
                                   'strays["during"]))')
    allowed = real.replace(anchor, _BOUND_ELSEWHERE + 'during = [p for p in '
                                   'strays["during"] if p not in mine_elsewhere]')
    landed = real.count(anchor) == 1 and all(
        text != real for text in (own_skip, rebuilt, listed, through, allowed))
    old = reader_violations(own_skip)
    new = dict((label, result_scan(text)["violations"])
               for label, text in (("own_skip", own_skip), ("rebuilt", rebuilt),
                                   ("listed", listed), ("through", through),
                                   ("allowed", allowed)))
    check("sc-ua11 a reader post-filtering `strays[\"during\"]` with a skip of "
          "its own is named by the shape scan and was NOT by the name scan; so "
          "are rebuilding the answer, testing against an upper-case list and "
          "filter(); a membership test against a computed value is not "
          "(mutations landed: %s, name scan said %r): %r"
          % (landed, old, new),
          landed and old == []
          and all(len(new[k]) >= 1 for k in
                  ("own_skip", "rebuilt", "listed", "through"))
          and new["allowed"] == [])
    _scan_hole_cases(check, real, anchor)


# A set the reader computes in its own function, for the membership test the
# scan allows - the line it is bound on, then the indentation of the next.
_BOUND_ELSEWHERE = ("mine_elsewhere = set(owned_rels(manifest, project, "
                    "git_root, task))\n    ")
# A same-file helper a mutation hands the list to, appended to the module.
_NARROWING_HELPER = ("\n\ndef _keep_mine(paths):\n    return [p for p in paths "
                     "if not p.startswith(\".claude/\")]\n")
_PRESENTING_HELPER = ("\n\ndef _as_listed(paths):\n    return sorted(paths)\n")


def _scan_hole_cases(check, real, anchor):
    """Each route by which a reader could narrow an undeclared list with a rule
    of its own while naming no retired primitive and testing no literal: the
    list handed to a call (directly, or after a plain read), to a helper in
    the same file that narrows it, through a tuple or an `or`, filtered in a
    loop with an else branch, or tested against a list the reader did not
    compute in that function. The allow half keeps what a reader legitimately
    does - present the list, hand it to a helper that only presents it, test
    membership in a set it computed - so a scan that flags every call goes red
    there."""
    holes = {
        "call_wrapped": 'during = _drop_config(strays["during"])',
        "rewrapped": 'during = strays["during"]\n    during = _drop_config(during)',
        "helper": 'during = _keep_mine(strays["during"])',
        "attribute": ('during = [p for p in strays["during"] '
                      'if p not in _mio.SKIP]'),
        "called": ('during = [p for p in strays["during"] '
                   'if p not in _skiplist()]'),
        "unbound": ('during = [p for p in strays["during"] '
                    'if p not in skip_list]'),
        "else_append": ('during = []\n    for p in strays["during"]:\n'
                        '        if p.startswith(".claude/"):\n'
                        '            pass\n        else:\n'
                        '            during.append(p)'),
        "unpacked": ('during, _held = (strays["during"] or []), None\n'
                     '    during = [p for p in during '
                     'if not p.startswith(".claude/")]'),
    }
    allows = {
        "presented": 'during = sorted(strays["during"])',
        "helper_ok": 'during = _as_listed(strays["during"])',
        "bound": (_BOUND_ELSEWHERE + 'during = [p for p in strays["during"] '
                  'if p not in mine_elsewhere]'),
    }
    tails = {"helper": _NARROWING_HELPER, "helper_ok": _PRESENTING_HELPER}
    texts = dict((label, real.replace(anchor, line) + tails.get(label, ""))
                 for label, line in list(holes.items()) + list(allows.items()))
    landed = real.count(anchor) == 1 and all(t != real for t in texts.values())
    seen = dict((label, result_scan(text)["violations"])
                for label, text in texts.items())
    check("sc-ua18 the shape scan names every route a reader could narrow an "
          "undeclared list by - handed to a call, to a same-file helper that "
          "narrows it, through a tuple or an `or`, filtered in a loop's else "
          "branch, tested against an attribute, a call or a list not computed "
          "in the function (mutations landed: %s): %r" % (landed, seen),
          landed and all(len(seen[k]) >= 1 for k in holes)
          and any("narrowed" in v for v in seen["helper"]))
    check("sc-ua19 ALLOW: a list handed to a presentation builtin, to a "
          "same-file helper that only presents it, or tested against a set the "
          "reader computed in the function is no violation, so a scan that "
          "flags every call or every helper goes red here: %r"
          % (dict((k, seen[k]) for k in allows),),
          landed and all(seen[k] == [] for k in allows))


# --- the span an attempt's commits are read over -------------------------------
NOT_ANCESTOR_CLAUSE = ("a start head that is not an ancestor of HEAD claims no "
                       "earlier commit and says so")
# The callers are entry points, loaded once here: the cases below are about the
# span every one of them reads, so they drive each of them over one fixture.
AT = _loader.load_script("audit-task.py", "at_for_scoped_commit")
CTW = _loader.load_script("commit-task-work.py", "ctw_for_scoped_commit")


def _span(reader, *args, **kwargs):
    """`reader(*args)`, or `("missing", None)` when the module holds no such
    function - a case over a reader that is not there fails its assertion
    rather than ending the run."""
    if reader is None:
        return "missing", None
    return reader(*args, **kwargs)


def _earlier_attempt_cases(check, tmp):
    """`attempt_span` names a span only when the recorded start head is an
    ancestor of the span's end. An object git still holds after a rebase or a
    reset is not one, and `start..HEAD` over it lists commits that are not the
    attempt's."""
    repo = _repo(tmp, "earlier")
    start = _git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "keep", "a.txt"), "changed\n")
    _git(repo, "commit", "-q", "-am", "the attempt's work")
    work = _git(repo, "rev-parse", "HEAD").strip()
    # A commit git holds that no branch reaches: what a rebased-away head is.
    tree = _git(repo, "rev-parse", "HEAD^{tree}").strip()
    stray = _git(repo, "commit-tree", tree, "-p", start, "-m",
                 "left behind").strip()

    task = {"id": "P1.1", "attempts": 1, "files": ["keep/a.txt"]}
    plan = {"phases": [{"id": "P1", "tasks": [task]}]}
    reader = getattr(M, "attempt_span", None)

    honest = _span(reader, repo, repo, plan, task, ["keep/a.txt"], start)
    check("sc-ea1 ALLOW: a start head that IS an ancestor of HEAD still lists the "
          "commits since it that changed a declared file, and says nothing - the "
          "case that goes red if the ancestor test is made unconditional: %r"
          % (honest,),
          honest == ([("keep/a.txt", work)], ""))
    stale = _span(reader, repo, repo, plan, task, ["keep/a.txt"], stray)
    # `None`, not `[]`: an empty span is "the attempt committed nothing", which
    # a no-change close accepts; over a rebased-away start head the span is
    # unread, and reading it as empty let a close stand on work it never saw.
    check("sc-ea2 %s - as cannot-tell (None), never as an empty span: %r"
          % (NOT_ANCESTOR_CLAUSE, stale),
          stale[0] is None and "not an ancestor" in str(stale[1])
          and stray[:12] in str(stale[1]))
    gone = _span(reader, repo, repo, plan, task, ["keep/a.txt"], "0" * 40)
    check("sc-ea3 a start head git does not hold at all still claims nothing and "
          "says nothing, as before: %r" % (gone,), gone == ([], ""))
    other = dict(task, id="P1.2", commit=work)
    plan_other = {"phases": [{"id": "P1", "tasks": [task, other]}]}
    foreign = _span(reader, repo, repo, plan_other, task, ["keep/a.txt"], start)
    check("sc-ea4 a commit another task of the plan records as its own is left "
          "out of the span even when a start head bounds it - it is that task's "
          "work, whichever caller asks: %r" % (foreign,),
          foreign == ([], ""))
    _attempt_span_caller_cases(check, repo, start, work, stray)
    _declared_work_cases(check, tmp)
    _declared_change_cases(check, tmp)
    _span_twin_cases(check, tmp)


def _dc(repo, task, start, others=(), records=()):
    """`declared_change` over `repo` for `task` beside `others`, or "missing"."""
    reader = getattr(M, "declared_change", None)
    if reader is None:
        return {"state": "missing"}
    phase = {"id": "P1", "tasks": [task] + list(others)}
    return reader(repo, repo, {"phases": [phase]}, phase, task,
                  start_head=start, records=records)


def _declared_change_cases(check, tmp):
    """Each declared-work shape gets its own state from the one reading."""
    repo = _repo(tmp, "dchange")
    _write(os.path.join(repo, "keep", "b.txt"), "b\n")
    _write(os.path.join(repo, "keep", "c.txt"), "c\n")
    _write(os.path.join(repo, ".gitignore"), "gen.out\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "more")
    last = _git(repo, "rev-parse", "HEAD").strip()
    start = last
    owner = {"id": "P0.1", "commit": last, "files": ["keep/b.txt"]}

    def task(*files):
        return {"id": "P1.1", "attempts": 1, "files": list(files)}

    got = _dc(repo, task("keep/b.txt"), start, [owner])
    check("sc-dc1 an untouched declared file is `unchanged`, `before` naming the "
          "last commit touching it at the start head and the task recording it: "
          "%r" % (got,),
          got["state"] == "unchanged" and got.get("before") == {
              "keep/b.txt": {"commit": last, "taskId": "P0.1", "absent": False}})
    os.remove(os.path.join(repo, "keep", "b.txt"))
    got = _dc(repo, task("keep/b.txt"), start)
    check("sc-dc2 an uncommitted deletion of a declared file is `changed`, the "
          "path in `uncommitted`: %r" % (got,),
          got["state"] == "changed" and got["uncommitted"] == ["keep/b.txt"]
          and got["before"] is None)
    _git(repo, "commit", "-q", "-am", "delete b")
    deleted = _git(repo, "rev-parse", "HEAD").strip()
    got = _dc(repo, task("keep/b.txt"), start)
    check("sc-dc3 a deletion committed in the span is `changed`, the commit in "
          "`committed`: %r" % (got,),
          got["state"] == "changed"
          and got["committed"] == [("keep/b.txt", deleted)])
    _git(repo, "mv", "keep/c.txt", "keep/d.txt")
    _git(repo, "commit", "-q", "-m", "rename c")
    renamed = _git(repo, "rev-parse", "HEAD").strip()
    old, new = (_dc(repo, task("keep/c.txt"), deleted),
                _dc(repo, task("keep/d.txt"), deleted))
    check("sc-dc4 a committed rename is `changed` whether the old or the new "
          "name is declared: old %r new %r" % (old, new),
          old["state"] == "changed" and new["state"] == "changed"
          and old["committed"] == [("keep/c.txt", renamed)]
          and new["committed"] == [("keep/d.txt", renamed)])
    got = _dc(repo, task("keep/never.txt"), renamed)
    check("sc-dc5 a declared path absent at the start head and now is "
          "`unchanged`, `before` saying it was absent: %r" % (got,),
          got["state"] == "unchanged" and got["before"] == {
              "keep/never.txt": {"commit": None, "taskId": None,
                                 "absent": True}})
    _write(os.path.join(repo, "keep", "a.txt"), "theirs\n")
    _git(repo, "commit", "-q", "-am", "another task's work")
    theirs = _git(repo, "rev-parse", "HEAD").strip()
    lander = {"id": "P1.2", "commit": theirs, "files": ["keep/a.txt"]}
    got = _dc(repo, task("keep/a.txt"), renamed, [lander])
    alone = _dc(repo, task("keep/a.txt"), renamed)
    check("sc-dc6 a span commit another task of the plan records is "
          "`unchanged` with `landedByOthers` naming that task - and, its twin, "
          "the same commit nobody records is this task's `changed`: %r / %r"
          % (got, alone),
          got["state"] == "unchanged"
          and got["landedByOthers"] == [("keep/a.txt", theirs, "P1.2")]
          and got["committed"] == []
          and alone["state"] == "changed" and alone["landedByOthers"] == [])
    _write(os.path.join(repo, "gen.out"), "generated\n")
    got = _dc(repo, task("gen.out"), theirs)
    absent_ignored = _dc(repo, task("gen.missing"), theirs)
    check("sc-dc7 a declared file git ignores, with nothing else moved, is "
          "`cannot-tell` naming it - never `unchanged`; a declared path that is "
          "not on disk is not called ignored: %r / %r" % (got, absent_ignored),
          got["state"] == "cannot-tell" and got["ignored"] == ["gen.out"]
          and "gen.out" in got["why"] and got["before"] is None
          and absent_ignored["state"] == "unchanged"
          and absent_ignored["ignored"] == [])
    got = _dc(repo, task("docs/audit/phases/P1.json"), theirs,
              records=["docs/audit"])
    none = _dc(repo, task(), theirs)
    check("sc-dc8 a task declaring only records, or nothing, is "
          "`no-declared-work` - never an empty `unchanged`: %r / %r"
          % (got, none),
          got["state"] == "no-declared-work" and none["state"]
          == "no-declared-work" and got["why"] and got["before"] is None)
    tree = _git(repo, "rev-parse", "HEAD^{tree}").strip()
    stray = _git(repo, "commit-tree", tree, "-p", start, "-m",
                 "left behind").strip()
    got = _dc(repo, task("keep/a.txt"), stray, [lander])
    check("sc-dc9 a start head off HEAD's history is `cannot-tell` naming it, "
          "even where the span from an ancestor head reads unchanged: %r"
          % (got,),
          got["state"] == "cannot-tell" and stray[:12] in got["why"]
          and got["before"] is None)


def _span_twin_cases(check, tmp):
    """`attempt_span` keeps its answer while `span_reading` beside it also
    returns the commits it leaves out as another task's."""
    repo = _repo(tmp, "spantwin")
    start = _git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "keep", "a.txt"), "one\n")
    _git(repo, "commit", "-q", "-am", "mine")
    mine = _git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "keep", "a.txt"), "two\n")
    _git(repo, "commit", "-q", "-am", "theirs")
    theirs = _git(repo, "rev-parse", "HEAD").strip()
    task = {"id": "P1.1", "attempts": 1, "files": ["keep/a.txt"]}
    other = {"id": "P1.2", "commit": theirs}
    plan = {"phases": [{"id": "P1", "tasks": [task, other]}]}
    span = M.attempt_span(repo, repo, plan, task, ["keep/a.txt"], start)
    full = _span(getattr(M, "span_reading", None), repo, repo, plan, task,
                 ["keep/a.txt"], start)
    check("sc-st1 `attempt_span` answers its callers exactly the first two "
          "halves of the reading that also names the excluded commits: %r / %r"
          % (span, full),
          span == ([("keep/a.txt", mine)], "")
          and full == ([("keep/a.txt", mine)], "",
                       [("keep/a.txt", theirs, "P1.2")])
          and repr(span) == repr(full[:2]))


def _declared_work_cases(check, tmp):
    """`declared_work` is the one reading of which declared entries are work:
    the plan's spelling beside git's, a line suffix dropped, an entry outside
    the git root or under a record left out, each entry once, in plan order."""
    project = os.path.join(tmp, "dw-checkout", "app")
    os.makedirs(project)
    git_root = os.path.dirname(project)
    task = {"id": "P1.1", "files": [
        "src/b.py:10-20", "src/a.py", "src/b.py", "../../outside.txt",
        "docs/audit/phases/P1.json", "  "]}
    reader = getattr(M, "declared_work", None)
    got = _span(reader, task, project, git_root, ["app/docs/audit"])
    check("sc-dw1 the task's declared work is read once: plan spelling with its "
          "git-root path, the line suffix dropped, each entry once in plan "
          "order, an entry outside the git root and one under a record left "
          "out: %r" % (got,),
          got == [("src/b.py", "app/src/b.py"), ("src/a.py", "app/src/a.py")])
    # The readers it replaced, by name: a second copy left beside the one
    # reading is how the two came to differ in the first place.
    left = [name for mod, name in ((M, "_declared_names"),
                                   (CTW, "declared_names"),
                                   (AT, "_declared_work"),
                                   (M, "earlier_attempt_commits"),
                                   (CTW, "earlier_attempt"),
                                   (AT, "_attempt_commits_read"),
                                   (AT, "_attempt_commits"))
            if hasattr(mod, name)]
    check("sc-dw2 no second reader of the declared work or of the attempt span "
          "is left beside the one each caller now goes through: %r" % (left,),
          left == [])


def _attempt_span_caller_cases(check, repo, start, work, stray):
    """Every caller reading the span over one start head off HEAD's history.

    The task commit's and the `done --no-change` close's (both
    `declared_change`) and the `done --commit` close's
    (`audit-task._close_evidence_refusal`): each must answer cannot-tell -
    never an empty span - and carry the reason naming the start head, since
    each reads the one span."""
    _write(os.path.join(repo, "other.txt"), "no declared file\n")
    _git(repo, "add", "other.txt")
    _git(repo, "commit", "-q", "-m", "a commit touching nothing declared")
    end = _git(repo, "rev-parse", "HEAD").strip()
    task = {"id": "P1.1", "attempts": 1, "files": ["keep/a.txt"],
            "status": "in_progress"}
    phase = {"id": "P1", "tasks": [task]}
    plan = {"phases": [phase]}
    mpath = os.path.join(repo, "docs", "audit", "audit-plan.json")

    def close(head):
        return AT._close_evidence_refusal(
            repo, mpath, repo, task, end, True, [],
            attempt={"phase": phase, "plan": plan, "startHead": head,
                     "records": []})

    closed, closed_honest = close(stray), close(start)
    reading = M.declared_change(repo, repo, plan, phase, task, start_head=stray)
    committed = (reading["state"], reading["why"])
    # Each caller is asked for the CANNOT-TELL answer, not an empty one: the
    # commit caller hands back None (its caller refuses on it), the done
    # --commit close refuses naming the start head, and the no-change reader
    # hands back None with the start head in its note, which its caller turns
    # into a refusal. An empty list in either None slot is the defect this
    # case exists for - an unread span read as "the attempt committed nothing".
    check("sc-as1 a start head off HEAD's history makes the one attempt-span "
          "reader claim no commit and say why, for both the commit and the done "
          "--commit callers (and the no-change close beside them), as "
          "cannot-tell naming the start head: commit %r, done --commit %r, "
          "no-change %r" % (committed, closed[:300], reading),
          committed[0] == "cannot-tell" and "not an ancestor" in committed[1]
          and stray[:12] in committed[1]
          and "not an ancestor" in closed and stray[:12] in closed
          and reading["state"] == "cannot-tell"
          and "not an ancestor" in reading["why"] and stray[:12] in reading["why"])
    # SECOND-DIRECTION CASE, for a reader made to refuse every start head: an
    # ancestor start head whose span holds the work still closes, and still
    # hands the commit caller that work's commit.
    honest_reading = M.declared_change(repo, repo, plan, phase, task,
                                       start_head=start)
    honest = (honest_reading["state"], honest_reading["committed"])
    check("sc-as2 ALLOW: the same callers over an ancestor start head claim the "
          "work's commit and refuse nothing: commit %r, done --commit %r"
          % (honest, closed_honest[:300]),
          honest == ("changed", [("keep/a.txt", work)])
          and closed_honest == "")


# --- the reading an answer carries ---------------------------------------------
def _declared_answer_cases(check, tmp):
    """`answer`'s optional `declared`, and the refusal's remedy order that
    reads the same reading."""
    plain = {"committed": False, "commit": None, "staged": [],
             "skipped": ["s"], "refused": "", "foreign": [],
             "journalled": False, "quiet": "q", "nonce": "", "carried": False,
             "withdrawn": None}
    bare = M.answer(["s"], quiet="q")
    reading = {"state": "unchanged", "uncommitted": [], "committed": [],
               "landedByOthers": [("src/a.py", "c" * 40, "P1.2")],
               "ignored": [], "why": "",
               "before": {"src/a.py": {"commit": "b" * 40, "taskId": None,
                                       "absent": False},
                          "src/new.py": {"commit": None, "taskId": None,
                                         "absent": True}},
               "notes": []}
    field = M.declared_field(reading)
    carrying = M.answer(["s"], quiet="q", declared=field)
    check("sc-da1 an answer given no `declared` is today's shape, key for key "
          "and value for value - the do-nothing answers decided before the "
          "reading keep it: %r" % (bare,),
          bare == plain and "declared" not in bare)
    # The other direction: given one, the field is present and nothing else
    # moved.
    check("sc-da2 an answer given `declared` carries it, as the reading's state "
          "and lists as JSON lists, and every other key as before: %r"
          % (carrying,),
          carrying == dict(plain, declared=field)
          and field["state"] == "unchanged"
          and field["landedByOthers"] == [["src/a.py", "c" * 40, "P1.2"]]
          and "before" not in field and "notes" not in field
          and json.loads(json.dumps(carrying)) == carrying)

    project = os.path.join(tmp, "da-project")
    os.makedirs(project, exist_ok=True)
    task = {"id": "P1.1", "files": ["src/a.py"], "tests": {"add": []}}
    filed = {"redFirst": {"status": "could-not-prove", "basis": "b"},
             "outcome": {"descriptive": "d"}}

    def refusal(read):
        return M.close_evidence_refusal(task, project, filed, False,
                                        declared=["src/a.py"],
                                        any_red_first=True, reading=read)
    named = refusal(reading)
    order = [named.find(word) for word in
             ("done P1.1 --no-change", "/audit:task start", "/audit:task cancel")]
    check("sc-da3 an `unchanged` reading puts the no-change close FIRST, with "
          "each path's basis - the commit it is unchanged since, the path "
          "absent at the start, the commit another task landed: %r"
          % (named[-500:],),
          0 <= order[0] < order[1] < order[2]
          and "src/a.py is unchanged since %s" % ("b" * 12) in named
          and "src/new.py was absent at the start and still is" in named
          and "src/a.py was already landed by P1.2 in %s" % ("c" * 12) in named)
    # SECOND DIRECTION, for a no-change close put first whatever the reading
    # says: without a reading, or over one that cannot tell, the sentence keeps
    # its old order (restart first) and names no basis.
    blind = refusal(None)
    unsure = refusal(dict(reading, state="cannot-tell", before=None,
                          landedByOthers=[]))
    check("sc-da4 ALLOW: with no reading, or a `cannot-tell` one, the refusal "
          "keeps restart ahead of the no-change close and names no basis: %r"
          % ((blind[-300:], unsure[-300:]),),
          all(0 <= text.find("/audit:task start") < text.find("--no-change")
              and "unchanged since" not in text for text in (blind, unsure)))


# --- what a close stands on ----------------------------------------------------
def _close_evidence_cases(check, tmp):
    """`close_evidence_refusal`'s `declared`, `tree` and `any_red_first`, asked
    directly: each case pairs the parameter's refusal with the call it must
    leave quiet, so neither an inert parameter nor one that always refuses
    passes."""
    project = os.path.join(tmp, "ce-project")
    os.makedirs(project)
    task = {"id": "P1.1", "files": ["src/a.py:1-3", "src/a.py", "src/b.py"],
            "tests": {"add": []}}
    proved = {"redFirst": {"status": "could-not-prove", "basis": "b"},
              "outcome": {"descriptive": "left in another tree"}}
    skipped = {"redFirst": {"status": M.RED_FIRST_NOT_ATTEMPTED, "basis": "b"},
               "outcome": {"descriptive": "blocked"}}

    loud = M.close_evidence_refusal(task, project, proved, False,
                                    declared=["src/a.py"], tree=project,
                                    any_red_first=True)
    unfiled = M.close_evidence_refusal(task, project, None, False,
                                       any_red_first=True)
    check("sc-ce1 `any_red_first` refuses an unchanged declared set beside "
          "`could-not-prove` and with no return filed; the first names "
          "`declared` (not the task's whole list), `tree` with the kept-tree "
          "pointer, and the red-first word: %r" % ((loud[:400], unfiled[:300]),),
          loud.count("(src/a.py)") == 1 and "src/b.py" not in loud
          and loud.count(project) == 2
          and "only plan and record files" in loud
          and "kept task tree" in loud and "`could-not-prove`" in loud
          and "--no-change" in loud
          and unfiled and "red-first" not in unfiled and "--no-change" in unfiled)

    # SECOND DIRECTION, for `any_red_first` read as always on: without it the
    # same `could-not-prove` return is no refusal, and `not-attempted` still is.
    narrow = M.close_evidence_refusal(task, project, proved, False)
    narrow_na = M.close_evidence_refusal(task, project, skipped, False)
    check("sc-ce2 without `any_red_first` a `could-not-prove` return over an "
          "unchanged declared set closes, and `not-attempted` still refuses: %r"
          % ((narrow, narrow_na[:200]),),
          narrow == "" and "`not-attempted`" in narrow_na)

    # OVER-FIRE DIRECTION: a changed declared set, or one that could not be
    # read, never refuses whatever the flag says.
    changed = M.close_evidence_refusal(task, project, proved, True,
                                       declared=["src/a.py"], tree=project,
                                       any_red_first=True)
    unread = M.close_evidence_refusal(task, project, proved, None,
                                      any_red_first=True)
    check("sc-ce3 ALLOW: `any_red_first` over a changed declared set, or one "
          "whose change could not be read, refuses nothing: %r"
          % ((changed, unread),), changed == "" and unread == "")

    default = M.close_evidence_refusal(task, project, proved, False,
                                       any_red_first=True)
    empty = M.close_evidence_refusal(task, project, proved, False, declared=[],
                                     any_red_first=True)
    check("sc-ce4 `declared` omitted names the task's own files once each, "
          "line suffix dropped; an empty `declared` says so; no `tree` names "
          "no tree: %r" % ((default[:300], empty[:200]),),
          "(src/a.py, src/b.py)" in default and default.count("src/a.py") == 1
          and ":1-3" not in default
          and "none outside the plan's records" in empty
          and project not in default and "kept task tree" not in default)


# --- the row inside the commit -------------------------------------------------
def _trailers(repo, message):
    """What `git interpret-trailers --parse` reads out of `message`."""
    done = subprocess.run(["git", "-C", repo, "interpret-trailers", "--parse"],
                          input=message.encode("utf-8"), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    return done.stdout.decode("utf-8", "replace").splitlines()


def _refuse_commits(repo):
    hooks = os.path.join(repo, ".git", "hooks")
    _write(os.path.join(hooks, "pre-commit"), "#!/bin/sh\nexit 1\n")
    os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
    _git(repo, "config", "core.hooksPath", hooks)


def _row_cases(check, tmp):
    repo = _repo(tmp, "rows")
    coauthor = "Co-Authored-By: A Person <a@example.com>"
    both = M.with_row_trailer(["chore(x): phase P1 - a subject", coauthor], "n1")
    alone = M.with_row_trailer(["chore(x): phase P1 - a subject"], "n2")
    check("sc25 the row trailer joins the LAST paragraph, so git still reads the "
          "co-author line as a trailer beside it - a paragraph of its own after "
          "the co-author would stop that one being a trailer - and with only a "
          "subject it becomes that paragraph: %r / %r"
          % (_trailers(repo, "\n\n".join(both)),
             _trailers(repo, "\n\n".join(alone))),
          len(both) == 2
          and _trailers(repo, "\n\n".join(both)) == [coauthor,
                                                      M.row_trailer("n1")]
          and _trailers(repo, "\n\n".join(alone)) == [M.row_trailer("n2")])
    # A PROSE PARAGRAPH LAST - a task's filed `claims` block, with no co-author
    # line after it - must not take the row trailer: git reads trailers from the
    # final paragraph only, so the nonce joined onto prose is a nonce no reader
    # finds. The block is the one a commit carries verbatim, so its bytes are
    # asserted untouched too.
    claims = "claims:\n1 audit-task.py:4700 is the refusal\n2 n/a - no check"
    prose = M.with_row_trailer(["chore(x): a subject", claims], "n3")
    framed = M.with_row_trailer(["chore(x): a subject", claims, coauthor], "n4")
    check("sc25b the row trailer keeps a paragraph of trailers: after a prose "
          "paragraph it is a paragraph of its own and git reads it, the prose "
          "kept byte-identical; with a co-author line last it joins that line "
          "as before: %r / %r"
          % (_trailers(repo, "\n\n".join(prose)), prose),
          _trailers(repo, "\n\n".join(prose)) == [M.row_trailer("n3")]
          and prose[1] == claims and len(prose) == 3
          and _trailers(repo, "\n\n".join(framed)) == [coauthor,
                                                        M.row_trailer("n4")]
          and framed[1] == claims and len(framed) == 3)

    seen, withdrawn = [], []

    def rows(nonce):
        seen.append(nonce)
        path = os.path.join(repo, "trail", "r.jsonl")
        _write(path, '{"nonce": "%s"}\n' % (nonce,))
        return [path], ""

    _write(os.path.join(repo, "keep", "a.txt"), "a2\n")
    kinds = M.classify(repo, [("keep/a.txt", True)])
    done = M.commit_with_rows(repo, ["keep/a.txt"], kinds, ["chore: a"],
                              lambda paths: "foreign", rows,
                              lambda nonce, why: withdrawn.append(nonce) or "w")
    carried = _git(repo, "show", "--name-only", "--pretty=format:",
                   "HEAD").split()
    body = _git(repo, "log", "-1", "--format=%B")
    check("sc26 the row is written BEFORE the commit, its file is added to an "
          "allow-list that did not hold it, and the commit carries it with the "
          "nonce the row was keyed by as its trailer - `carried` is read back "
          "from what git staged: %r / %r / %r" % (done, carried, body),
          done["committed"] and done["carried"] and done["journalled"]
          and done["withdrawn"] is None and len(seen) == 1
          and done["nonce"] == seen[0]
          and sorted(carried) == ["keep/a.txt", "trail/r.jsonl"]
          and M.row_trailer(seen[0]) in body.splitlines() and withdrawn == [])

    _write(os.path.join(repo, "keep", "a.txt"), "a3\n")
    _refuse_commits(repo)
    head = _git(repo, "rev-parse", "HEAD").strip()
    found = _git(repo, "ls-files", "-s")
    done = M.commit_with_rows(repo, ["keep/a.txt"],
                              M.classify(repo, [("keep/a.txt", True)]),
                              ["chore: a"], lambda paths: "foreign", rows,
                              lambda nonce, why: withdrawn.append(nonce) or "w")
    check("sc27 a commit a hook REFUSES after the row was written withdraws "
          "that row's nonce, once, puts the index back and claims no carried "
          "row - the row stays where it was written, in the working tree, and "
          "cannot be read as a commit: %r / %r" % (done, withdrawn),
          not done["committed"] and done["refused"]
          and M.INDEX_RESTORED in done["refused"]
          and withdrawn == [seen[-1]] and done["withdrawn"] is True
          and not done["carried"] and done["refusedKind"] == "hook"
          and _git(repo, "rev-parse", "HEAD").strip() == head
          and _git(repo, "ls-files", "-s") == found)

    del withdrawn[:]
    done = M.commit_with_rows(
        repo, ["keep/a.txt"], M.classify(repo, [("keep/a.txt", True)]),
        ["chore: a"], lambda paths: "foreign",
        lambda nonce: (rows(nonce)[0], "a required row could not be written"),
        lambda nonce, why: withdrawn.append((nonce, why)) or "w")
    check("sc28 a row the commit REQUIRES that could not be written refuses "
          "before anything is staged, and withdraws the rows that did land: "
          "%r / %r" % (done, withdrawn),
          not done["committed"] and "Nothing was staged" in done["refused"]
          and withdrawn == [(seen[-1], "a required row could not be written")]
          and done["refusedKind"] == "journal-row"
          and _git(repo, "ls-files", "-s") == found)

    # A HOOK THAT OPENS WITH A PROGRESS PREAMBLE and names the failing check last,
    # as lint-staged does: a refusal reason cut at its head keeps the preamble and
    # loses the check, so the withdrawn row could not say what failed. The reason
    # is run through the journal's own details normaliser, because "the row keeps
    # it" is a claim about the stored block and not about the string handed to it.
    hooks = os.path.join(repo, ".git", "hooks")
    preamble = "".join("[STARTED] step %d of the staged-files pipeline\n" % (i,)
                       for i in range(40))
    verdict = "\u2716 prettier --check found issues in lib/store.ts"
    _write(os.path.join(hooks, "pre-commit"),
           "#!/bin/sh\ncat >&2 <<'EOF'\n%s%s\nEOF\nexit 1\n" % (preamble, verdict))
    os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
    del withdrawn[:]
    done = M.commit_with_rows(repo, ["keep/a.txt"],
                              M.classify(repo, [("keep/a.txt", True)]),
                              ["chore: a"], lambda paths: "foreign", rows,
                              lambda nonce, why: withdrawn.append(why) or "w")
    stored = _journal_io.normalise_details({"reason": withdrawn[0]}) if withdrawn \
        else {}
    check("sc30 a commit refused by a hook whose 2 KB output starts with a "
          "progress preamble and ends with the failing check records a "
          "withdrawn row whose details name lib/store.ts - the preamble does not "
          "crowd the check out, and the cut says how much it dropped: %r / %r"
          % (done["refused"][-300:], stored),
          len(preamble + verdict) > 1800 and not done["committed"]
          and len(withdrawn) == 1 and "lib/store.ts" in done["refused"]
          and "lib/store.ts" in (stored or {}).get("reason", "")
          and "chars elided" in done["refused"])

    said = {}
    for label, carried_flag in (("in", True), ("out", False)):
        lines = []
        M.render(M.answer([], committed=True, commit="abcdef0123456789",
                          staged=["keep/a.txt"], journalled=True,
                          done={"nonce": "n9", "carried": carried_flag}),
                 "[v]", out=lines.append)
        said[label] = lines[-1]
    check("sc29 the success line says the row is inside the commit only when "
          "git staged it, and says it is NOT otherwise - the pair over one "
          "flag, so neither sentence can become the default: %r" % (said,),
          said["in"] == "  " + M.ROW_CARRIED % ("Audit-Row", "n9")
          and said["out"] == "  " + M.ROW_NOT_CARRIED % ("Audit-Row", "n9"))


# --- how a path is staged, and putting the index back ------------------------
def _unborn(tmp, name):
    """A repository with no commit at all: HEAD names a branch that does not exist."""
    repo = os.path.join(tmp, name)
    os.makedirs(repo)
    _git(repo, "init", "-q")
    return repo


def _staging_cases(check, tmp, outside):
    unborn = _unborn(tmp, "unborn")
    check("sc14 in a repository with no commit yet, HEAD holds NOTHING - an "
          "answer, not an unknown: `ls-tree HEAD` fails there, and reading that "
          "failure as 'not established' would keep every absent declared path "
          "in a pathspec the first commit then refuses: %r"
          % (M.in_head(unborn, ["x.py"]),),
          M.in_head(unborn, ["x.py"]) == set())
    check("sc15 ...and a directory git will not describe at all is NOT "
          "established, which is the other answer and a different one: %r"
          % (M.in_head(outside, ["x.py"]),),
          M.in_head(outside, ["x.py"]) is None)

    snap, why = M.snapshot(outside, ["x.py"])
    check("sc16 an index this module cannot read is not snapshotted, and the "
          "refusal says nothing was staged - a staging it could not undo is not "
          "one it may start: %r" % (why,),
          snap is None and "nothing was staged" in why)
    said = M.restored(outside, {"entries": [], "ita": []}, ["x.py"], "boom")
    check("sc17 a restore that FAILS says so, names what is still staged and "
          "keeps the refusal it was restoring for - 'the index is as you left "
          "it' over an index that is not is the false clean sheet: %r" % (said,),
          said.startswith("boom - ") and "could NOT be put back" in said
          and "x.py" in said and M.INDEX_RESTORED not in said)

    # AN UNMERGED PATH AND AN INTENT-TO-ADD PATH, snapshotted and restored.
    repo = _repo(tmp, "conflict")
    _write(os.path.join(repo, "keep", "a.txt"), "stashed\n")
    _git(repo, "stash", "-q")
    _write(os.path.join(repo, "keep", "a.txt"), "other\n")
    _git(repo, "commit", "-q", "-am", "other")
    subprocess.run(["git", "-C", repo, "stash", "pop", "-q"],
                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    _write(os.path.join(repo, "keep", "ita.txt"), "intent\n")
    _git(repo, "add", "-N", "--", "keep/ita.txt")
    paths = ["keep/a.txt", "keep/ita.txt"]
    found = _git(repo, "ls-files", "-s", "--", *paths)
    found_status = _git(repo, "status", "--porcelain=v2", "--", "keep/ita.txt")
    snap, why = M.snapshot(repo, paths)
    _write(os.path.join(repo, "keep", "a.txt"), "resolved\n")
    staged = M.stage(repo, paths, {"keep/a.txt": M.IN_INDEX,
                                   "keep/ita.txt": M.IN_INDEX})
    moved = _git(repo, "ls-files", "-s", "--", *paths)
    why_back = M.restore(repo, snap, paths)
    check("sc18 an index holding a CONFLICT is snapshotted and put back stage by "
          "stage - `git write-tree` refuses an unmerged index outright, so a "
          "snapshot built on it would refuse every commit made mid-conflict: "
          "%r / %r" % (why, why_back),
          why == "" and staged == "" and moved != found and why_back == ""
          and _git(repo, "ls-files", "-s", "--", *paths) == found
          and found.count("keep/a.txt") == 3)
    check("sc19 ...and an INTENT-TO-ADD path comes back intent-to-add rather "
          "than as a staged empty file, which `ls-files -s` alone cannot tell "
          "apart: %r" % (_git(repo, "status", "--porcelain=v2", "--",
                              "keep/ita.txt"),),
          found_status.startswith("1 .A ")
          and _git(repo, "status", "--porcelain=v2", "--",
                   "keep/ita.txt") == found_status)
    _refusal_kind_cases(check, tmp)
    _non_ascii_name_cases(check, tmp)


def _non_ascii_name_cases(check, tmp):
    """A declared path git would quote in line output is committed under its
    own name, and an undeclared one is reported foreign under its own name."""
    rels = ["caf\u00e9.py", "locales/\u00fcber.json"]

    def declared(name):
        repo = _repo(tmp, name)
        for rel in rels:
            _write(os.path.join(repo, *rel.split("/")), "x\n")
        return repo, M.classify(repo, [(rel, True) for rel in rels])

    repo, kinds = declared("na-declared")
    done = M.stage_and_commit(repo, rels, kinds, ["x"], lambda f: "foreign")
    shown = _git(repo, "-c", "core.quotepath=off", "show", "--name-only",
                 "--format=", "HEAD").split()
    check("na1 a task declaring caf\u00e9.py and locales/\u00fcber.json commits "
          "both - nothing reads as foreign under a quoted name: %r %r"
          % (done, shown),
          done["committed"] and done["foreign"] == []
          and sorted(done["staged"]) == sorted(rels)
          and sorted(shown) == sorted(rels))

    repo, kinds = declared("na-foreign")
    _write(os.path.join(repo, "na\u00efve.py"), "y\n")
    _git(repo, "add", "--", "na\u00efve.py")
    done = M.stage_and_commit(repo, rels, kinds, ["x"], lambda f: "foreign")
    check("na2 ...and an undeclared na\u00efve.py staged beside them is "
          "refused as foreign under its real name: %r" % (done,),
          not done["committed"] and done["foreign"] == ["na\u00efve.py"])


def _refusal_kind_cases(check, tmp):
    """`stage_and_commit` names what refused: a hook by git's own exit status
    with a hook installed, any other failed commit apart from it, a staging
    git would not do apart again."""
    def edited(name):
        repo = _repo(tmp, name)
        _write(os.path.join(repo, "keep", "a.txt"), "edited\n")
        return repo, M.classify(repo, [("keep/a.txt", True)])

    def failing_signing(repo):
        _git(repo, "config", "commit.gpgsign", "true")
        _git(repo, "config", "gpg.program", os.path.join(tmp, "no-such-gpg"))

    repo, kinds = edited("rk-plain")
    failing_signing(repo)
    done = M.stage_and_commit(repo, ["keep/a.txt"], kinds, ["x"],
                              lambda f: "foreign")
    check("sc31 a commit git refuses with NO hook installed is `git-refused`: "
          "%r" % (done,),
          not done["committed"] and done["refusedKind"] == "git-refused")

    # THE TWIN: the same failure with a passing hook installed exits 128, not
    # the 1 a refusing hook exits with, so an installed hook alone does not
    # make it a hook's refusal.
    repo, kinds = edited("rk-hooked")
    failing_signing(repo)
    hooks = os.path.join(repo, ".git", "hooks")
    _write(os.path.join(hooks, "pre-commit"), "#!/bin/sh\nexit 0\n")
    os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
    done = M.stage_and_commit(repo, ["keep/a.txt"], kinds, ["x"],
                              lambda f: "foreign")
    check("sc32 ...and with a hook that PASSES installed it is still "
          "`git-refused`, never `hook`: %r" % (done,),
          not done["committed"] and done["refusedKind"] == "git-refused")

    repo, kinds = edited("rk-stage")
    real = M.stage
    M.stage = lambda git_root, paths, kinds: "boom"
    try:
        done = M.stage_and_commit(repo, ["keep/a.txt"], kinds, ["x"],
                                  lambda f: "foreign")
    finally:
        M.stage = real
    check("sc33 a staging git refuses is `stage`: %r" % (done,),
          not done["committed"] and done["refusedKind"] == "stage")

    repo, kinds = edited("rk-ok")
    done = M.stage_and_commit(repo, ["keep/a.txt"], kinds, ["x"],
                              lambda f: "foreign")
    check("sc34 THE TWIN: a commit that lands has an empty refusedKind: %r"
          % (done,), done["committed"] and done["refusedKind"] == "")
    _review2_cases(check, tmp)


def _review2_cases(check, tmp):
    # AN IGNORED DIRECTORY, DECLARED WHOLE, HOLDING A TRACKED FILE.
    repo = _repo(tmp, "ignored-dir")
    _write(os.path.join(repo, "gen", "a.txt"), "v1\n")
    _write(os.path.join(repo, ".gitignore"), "gen\n")
    _git(repo, "add", "--", ".gitignore")
    _git(repo, "add", "-f", "--", "gen/a.txt")
    _git(repo, "commit", "-q", "-m", "tracked under an ignored dir")
    _write(os.path.join(repo, "gen", "a.txt"), "v2\n")
    _write(os.path.join(repo, "gen", "new.txt"), "untracked\n")
    kinds = M.classify(repo, [("gen", True)])
    done = M.stage_and_commit(repo, ["gen"], kinds, ["x"], lambda f: "foreign")
    shown = _git(repo, "show", "--name-only", "--pretty=format:", "HEAD").split()
    check("sc20 a directory git ignores AS A WHOLE, holding a tracked edited "
          "file, stages that file - `check-ignore` does not report the "
          "directory and `git add -- gen` refuses it - and its untracked "
          "member stays out, never forced: %r / %r" % (kinds, done),
          kinds == {"gen": M.TRACKED_DIR}
          and done["committed"] and not done["refused"] and shown == ["gen/a.txt"]
          and _git(repo, "ls-files", "--", "gen/new.txt").strip() == "")

    # THE KEPT-DELETION COMMIT, BUILT IN A TEMPORARY INDEX.
    repo = _repo(tmp, "kept-deletion")
    _write(os.path.join(repo, "f.cfg"), "cfg\n")
    _git(repo, "add", "--", "f.cfg")
    _git(repo, "commit", "-q", "-m", "cfg")
    _git(repo, "rm", "-q", "--cached", "--", "f.cfg")
    head = _git(repo, "rev-parse", "HEAD").strip()
    # A path somebody else staged in the meantime, which nothing allows.
    _write(os.path.join(repo, "keep", "b.txt"), "sibling\n")
    _git(repo, "add", "--", "keep/b.txt")
    sha, why, _kind = M.commit_from_index(repo, ["f.cfg"], ["drop f.cfg"], head)
    shown = _git(repo, "show", "--name-status", "--pretty=format:",
                 "HEAD").split("\n")
    check("sc21 a commit made from the index for a kept deletion carries EXACTLY "
          "the allow-list - a path a sibling staged meanwhile does not ride "
          "along, and stays staged for its owner: %r / %r" % (why, shown),
          why == "" and sha and [ln for ln in shown if ln.strip()]
          == ["D\tf.cfg"]
          and "keep/b.txt" in _git(repo, "diff", "--cached", "--name-only"))
    # The sibling's own commit moves HEAD to a tree the stale one does not
    # hold, so a commit built on the stale HEAD would undo it.
    _git(repo, "commit", "-q", "-m", "sibling", "--", "keep/b.txt")
    moved = _git(repo, "rev-parse", "HEAD").strip()
    sha2, why2, _kind2 = M.commit_from_index(repo, ["f.cfg"], ["again"], head)
    check("sc22 ...and it refuses BEFORE committing when HEAD is no longer the "
          "HEAD it read - a commit built from the stale tree would undo the "
          "commits that moved it: %r" % (why2,),
          sha2 == "" and "before the commit" in why2
          and _kind2 == "head-moved"
          and _git(repo, "rev-parse", "HEAD").strip() == moved)

    # A COMMIT LANDING BETWEEN THE CHECK AND THE COMMIT. Simulated at the one
    # moment it can happen: the runner makes a sibling commit just before it
    # hands `git commit` on.
    repo = _repo(tmp, "moved-head")
    _write(os.path.join(repo, "f.cfg"), "cfg\n")
    _git(repo, "add", "--", "f.cfg")
    _git(repo, "commit", "-q", "-m", "cfg")
    _git(repo, "rm", "-q", "--cached", "--", "f.cfg")
    head = _git(repo, "rev-parse", "HEAD").strip()
    real_run = M.run_git_group
    sibling = {}

    def _racing(git_root, args, *rest, **kwargs):
        if list(args[:1]) == ["commit"] and not sibling:
            tree = _git(repo, "rev-parse", "HEAD^{tree}").strip()
            sibling["sha"] = _git(repo, "commit-tree", tree, "-p", head,
                                  "-m", "sibling").strip()
            _git(repo, "update-ref", "HEAD", sibling["sha"], head)
        return real_run(git_root, args, *rest, **kwargs)
    M.run_git_group = _racing
    try:
        sha, why, _kind = M.commit_from_index(repo, ["f.cfg"], ["drop f.cfg"], head)
    finally:
        M.run_git_group = real_run
    check("sc24 a commit made on a HEAD that moved after the check is REPORTED - "
          "its SHA, the HEAD it landed on and the HEAD read before staging all "
          "named - and nothing is reset: %r" % (why,),
          sha and why and sibling.get("sha") in why and head in why
          and sha in why and _kind == "committed-refused"
          and _git(repo, "rev-parse", "HEAD").strip() == sha)

    # A SHA-256 REPOSITORY.
    repo = os.path.join(tmp, "sha256")
    os.makedirs(repo)
    made = subprocess.run(["git", "-C", repo, "init", "-q",
                           "--object-format=sha256"],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if made.returncode != 0:
        _harness.skip(check, "sc23 an index restore in a SHA-256 repository",
                      "this git cannot create a sha256 repository",
                      made.returncode != 0)
        return
    _git(repo, "config", "user.email", "fixture@example.com")
    _git(repo, "config", "user.name", "Fixture")
    _write(os.path.join(repo, "a.txt"), "a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    found = _git(repo, "ls-files", "-s")
    snap, why = M.snapshot(repo, ["a.txt", "b.txt"])
    _write(os.path.join(repo, "a.txt"), "changed\n")
    _write(os.path.join(repo, "b.txt"), "new\n")
    _git(repo, "add", "--", "a.txt", "b.txt")
    why_back = M.restore(repo, snap, ["a.txt", "b.txt"])
    check("sc23 an index in a SHA-256 repository is put back too - the removal "
          "line's zero id is as long as the repository's object ids, and a "
          "sha1-length one is 'malformed index info' there: %r" % (why_back,),
          why == "" and why_back == "" and _git(repo, "ls-files", "-s") == found)


# --- HEAD, asked again only once a ref moved -----------------------------------
# Every case compares `head_sha` with git asked fresh, AFTER the move it is about,
# so a memo that never lets go of an answer goes red on the first move; `sc-hd1`
# is the other direction, a memo that is never used.
def _counted_asks():
    """`(asks, restore)` - every `rev-parse HEAD` `head_sha` sends to git from
    here on is appended to `asks`; `restore()` puts the real asker back."""
    real, asks = M._ask_head, []

    def counted(git_root):
        asks.append(git_root)
        return real(git_root)
    M._ask_head = counted

    def restore():
        M._ask_head = real
    return asks, restore


def _fresh_head(repo):
    return _git(repo, "rev-parse", "HEAD").strip()


def _commit_one(repo, name):
    _write(os.path.join(repo, "keep", name), name + "\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", name)


def _head_memo_cases(check, tmp):
    repo = _repo(tmp, "head-memo")
    M.forget_heads()
    asks, restore = _counted_asks()
    try:
        first = [M.head_sha(repo) for _ in range(3)]
        check("sc-hd1 asked three times with no ref moving, HEAD is git's answer "
              "every time and git is asked once: %r" % ((first, len(asks)),),
              first == [_fresh_head(repo)] * 3 and len(asks) == 1)
        _commit_one(repo, "b.txt")
        moved = M.head_sha(repo)
        check("sc-hd2 a commit on the branch between two asks - made by this "
              "process's own git - is seen, and git is asked again: %r"
              % ((moved, first[0], len(asks)),),
              moved == _fresh_head(repo) and moved != first[0] and len(asks) == 2)
        base = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
        _git(repo, "switch", "-q", "-c", "side", first[0])
        side = M.head_sha(repo)
        _git(repo, "switch", "-q", base)
        back = M.head_sha(repo)
        check("sc-hd3 switching to a branch at another commit, and back, moves "
              "the answer both times: %r" % ((side, back),),
              side == first[0] and back == moved == _fresh_head(repo))
        _git(repo, "checkout", "-q", "--detach", first[0])
        detached = M.head_sha(repo)
        _git(repo, "switch", "-q", base)
        check("sc-hd4 a detached HEAD names its own commit, and re-attaching "
              "names the branch's again: %r" % ((detached, M.head_sha(repo)),),
              detached == first[0] and M.head_sha(repo) == moved)
        _git(repo, "pack-refs", "--all")
        packed = M.head_sha(repo)
        _git(repo, "update-ref", "refs/heads/" + base, first[0])
        _git(repo, "pack-refs", "--all")
        loose_gone = not os.path.exists(os.path.join(repo, ".git", "refs",
                                                     "heads", base))
        repacked = M.head_sha(repo)
        _commit_one(repo, "d.txt")
        outranks = M.head_sha(repo)
        check("sc-hd5 with the branch only in packed-refs, a move written there "
              "and nowhere else is seen, and a commit after it - a loose file "
              "that outranks the packed line - is seen too: %r"
              % ((packed, repacked, loose_gone, outranks),),
              packed == moved and loose_gone and repacked == first[0]
              and outranks not in (first[0], moved)
              and outranks == _fresh_head(repo))
        tree = os.path.join(tmp, "head-memo-tree")
        _git(repo, "worktree", "add", "-q", "-b", "wt", tree, moved)
        _commit_one(tree, "c.txt")
        pair = (M.head_sha(tree), M.head_sha(repo))
        kept = [k for k in M._HEADS if k[0] == os.path.realpath(tree)]
        check("sc-hd6 a linked worktree's HEAD is its own: a commit there moves "
              "its answer and not the main tree's, and its answer is kept "
              "against its own git dir rather than the common one: %r"
              % ((pair, kept),),
              pair == (_fresh_head(tree), outranks) and pair[0] != moved
              and len(kept) == 1 and kept[0][1] != kept[0][2])
        unborn = _unborn(tmp, "head-memo-unborn")
        none_yet = M.head_sha(unborn)
        _git(unborn, "config", "user.email", "fixture@example.com")
        _git(unborn, "config", "user.name", "Fixture")
        _git(unborn, "config", "commit.gpgsign", "false")
        _commit_one(unborn, "first.txt")
        check("sc-hd7 an unborn branch is None, and its first commit is then the "
              "answer: %r" % ((none_yet, M.head_sha(unborn)),),
              none_yet is None and M.head_sha(unborn) == _fresh_head(unborn))
        _unborn_head_entry_cases(check, tmp)
        _submodule_head_cases(check, tmp, repo)
        _reftable_cases(check, tmp)
        _empty_loose_ref_cases(check, tmp, asks)
    finally:
        restore()
        M.forget_heads()


def _git_head_or_none(repo):
    """git's own answer for HEAD under `--verify -q`, or None when it refuses."""
    done = subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "-q",
                           "HEAD"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    sha = done.stdout.decode("utf-8", "replace").strip()
    return sha if done.returncode == 0 and sha else None


def _empty_loose_ref_cases(check, tmp, asks):
    """A branch whose packed-refs line names a commit and whose loose file is
    there but empty - what a power loss mid-write leaves. git calls that ref
    broken and names no commit; a reader that takes the empty file for "no
    loose file" answers the packed line instead, and once that answer was kept
    it is returned without git being asked at all."""
    repo = _repo(tmp, "head-memo-empty-loose")
    base = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    _git(repo, "pack-refs", "--all")
    loose = os.path.join(repo, ".git", "refs", "heads", *base.split("/"))
    packed_only = not os.path.exists(loose)
    kept = M.head_sha(repo)
    with io.open(loose, "wb"):
        pass
    before = len(asks)
    files = M._files_head(repo)
    got = M.head_sha(repo)
    git_says = _git_head_or_none(repo)
    check("sc-hd14 a zero-length loose ref beside a packed line is not the "
          "files' answer: the file reader gives none, git is asked, and the "
          "answer is git's, which names no commit - while the packed line "
          "alone had been read and kept: %r"
          % ((packed_only, kept, files, got, git_says, len(asks) - before),),
          packed_only and kept is not None and files is None
          and git_says is None and got is None and len(asks) - before == 1)


def _plain_rev_parse(repo):
    """`(exit code, stdout)` of `rev-parse HEAD` with no `--verify` - the
    spelling that falls back to reading its argument as a path."""
    done = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def _unborn_head_entry_cases(check, tmp):
    """An unborn branch whose work tree holds an entry git can read as the
    path `HEAD`: a `HEAD` directory on any filesystem, a `head` file on one
    that folds case. Plain `rev-parse HEAD` exits 0 there and echoes the word,
    so an answer taken on the exit code alone is a name that is not a commit."""
    named = _unborn(tmp, "head-memo-unborn-HEAD-dir")
    os.makedirs(os.path.join(named, "HEAD"))
    folded = _unborn(tmp, "head-memo-unborn-head-file")
    _write(os.path.join(folded, "head"), "not a ref\n")
    echoed = _plain_rev_parse(named)
    answers = (M.head_sha(named), M.head_sha(folded))
    kept = [k for k in M._HEADS
            if k[0] in (os.path.realpath(named), os.path.realpath(folded))]
    check("sc-hd10 an unborn branch whose tree holds a `HEAD` directory, or a "
          "`head` file, is still None - plain `rev-parse HEAD` exits 0 there "
          "and prints the word, which names no commit; the fixture is shown to "
          "echo it, and nothing is kept for either tree: %r"
          % ((echoed, answers, kept),),
          echoed == (0, "HEAD") and answers == (None, None) and kept == [])
    # The two halves of that answer, each alone: git asked so that it refuses
    # the path reading, and an asker's answer refused unless it is an object
    # name. Either half holds sc-hd10 by itself, so each has its own case.
    asked = M._ask_head(named)
    check("sc-hd11 git is asked so that it refuses rather than echoes: the "
          "asker answers None in the tree holding a `HEAD` directory: %r"
          % (asked,), asked is None)
    real = M._ask_head
    shaped = []
    try:
        for said in ("HEAD", "", "abc1234", "x" * 40):
            M._ask_head = lambda git_root, said=said: said
            shaped.append(M.head_sha(folded))
    finally:
        M._ask_head = real
    check("sc-hd12 an answer that is not a full object name - the word, an "
          "empty line, an abbreviation, forty letters that are not hex - is "
          "None, whatever the asker said: %r" % (shaped,),
          shaped == [None, None, None, None])
    # The other direction: a refusal keyed on the entry rather than on the
    # missing commit would make every such tree None once it has a commit.
    for key, value in (("user.email", "fixture@example.com"),
                       ("user.name", "Fixture"), ("commit.gpgsign", "false")):
        _git(named, "config", key, value)
    _commit_one(named, "first.txt")
    born = M.head_sha(named)
    check("sc-hd13 once that tree has a commit, the `HEAD` directory changes "
          "nothing: the answer is the commit: %r" % ((born, _fresh_head(named)),),
          born is not None and born == _fresh_head(named))


def _submodule_head_cases(check, tmp, repo):
    """A submodule's `.git` is a `gitdir:` file naming its own full git dir."""
    inner = _repo(tmp, "head-memo-inner")
    _git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q",
         inner, "sub")
    sub = os.path.join(repo, "sub")
    for key, value in (("user.email", "fixture@example.com"),
                       ("user.name", "Fixture"), ("commit.gpgsign", "false")):
        _git(sub, "config", key, value)
    was = M.head_sha(sub)
    _commit_one(sub, "inside.txt")
    now = M.head_sha(sub)
    kept = [k for k in M._HEADS if k[0] == os.path.realpath(sub)]
    check("sc-hd9 a submodule's HEAD follows a commit made inside it, and is "
          "kept against the git dir its `gitdir:` file names: %r"
          % ((was, now, kept),),
          was == _fresh_head(inner) and now == _fresh_head(sub) and now != was
          and len(kept) == 1 and kept[0][1] == kept[0][2]
          and kept[0][1] != os.path.realpath(os.path.join(sub, ".git")))


def _reftable_cases(check, tmp):
    """A ref store that is not files keeps nothing; skipped where this git
    cannot make one."""
    repo = os.path.join(tmp, "head-memo-reftable")
    made = subprocess.run(["git", "init", "-q", "--ref-format=reftable", repo],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if made.returncode != 0:
        _harness.skip(check, "sc-hd8 a reftable store's HEAD is asked every time",
                      "this git cannot make a reftable repository", True)
        return
    for key, value in (("user.email", "fixture@example.com"),
                       ("user.name", "Fixture"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    _commit_one(repo, "one.txt")
    one = M.head_sha(repo)
    _commit_one(repo, "two.txt")
    two = M.head_sha(repo)
    kept = [k for k in M._HEADS if k[0] == os.path.realpath(repo)]
    check("sc-hd8 a reftable store's HEAD follows each commit and nothing is "
          "kept for it: %r" % ((one, two, kept),),
          one != two and two == _fresh_head(repo) and kept == [])


# --- whether git tracks each plugin-owned row, in one listing ------------------
# The batched answer is compared with git asked once per path, by the test, so a
# matching rule that drifts from git's own pathspec reading goes red.
def _alone(repo, spec):
    done = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--", spec],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if done.returncode != 0:
        return M.UNKNOWN
    return M.TRACKED if done.stdout else M.UNTRACKED


def _tracking_batch_cases(check, tmp):
    repo = _repo(tmp, "tracking-batch")
    for rel in ("docs/x.txt", "docs-old/y.txt", ".claude/audit.config.json"):
        _write(os.path.join(repo, *rel.split("/")), "t\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "tracked")
    _write(os.path.join(repo, ".claude", ".gitignore"), "state/\n")
    rels = [".claude/audit.config.json", ".claude/.gitignore", "docs", "doc",
            "docs/", "keep/a.txt", "missing.txt", "keep/*.txt"]
    real, listings = M.run_git, []

    def counted(git_root, args, *rest, **kwargs):
        if list(args[:1]) == ["ls-files"]:
            listings.append(list(args))
        return real(git_root, args, *rest, **kwargs)
    M.run_git = counted
    try:
        got = M._tracking(repo, rels)
    finally:
        M.run_git = real
    want = dict((rel, _alone(repo, rel)) for rel in rels)
    check("sc-tb1 one listing answers each plain path as git asked about it "
          "alone does - a directory by what lies under it, a prefix that is "
          "not a directory as nothing - and a wildcard, or a spelling ending "
          "in a slash, is asked alone: %r"
          % ((got, want, listings),),
          got == want and len(listings) == 3
          and [listing[3:] for listing in listings[1:]]
          == [["docs/"], ["keep/*.txt"]] and len(listings[0]) > 4)
    # A listing git refuses, stood in by a runner that refuses every listing
    # naming one path, so the refusal lands on the shared listing and then on
    # that path's own.
    refused = "missing.txt"

    def refusing(git_root, args, *rest, **kwargs):
        if list(args[:1]) == ["ls-files"] and refused in args:
            return 128, "", "fatal: refused (fixture)"
        return real(git_root, args, *rest, **kwargs)
    mixed = [".claude/audit.config.json", refused, ".claude/.gitignore"]
    M.run_git = refusing
    try:
        got = M._tracking(repo, mixed)
    finally:
        M.run_git = real
    check("sc-tb2 a shared listing git refuses is asked path by path: the "
          "refused path is the one unknown and the others keep git's answers: %r"
          % (got,),
          got == {".claude/audit.config.json": M.TRACKED, refused: M.UNKNOWN,
                  ".claude/.gitignore": M.UNTRACKED})
    _tracking_shapes_cases(check, tmp, repo)


def _tracked_listings(repo, rels):
    """`(answers, listings)` - `_tracking`'s answers and every `ls-files` it
    sent, each as the pathspecs after `--`."""
    real, listings = M.run_git, []

    def counted(git_root, args, *rest, **kwargs):
        if list(args[:1]) == ["ls-files"]:
            listings.append(list(args[3:]))
        return real(git_root, args, *rest, **kwargs)
    M.run_git = counted
    try:
        return M._tracking(repo, rels), listings
    finally:
        M.run_git = real


def _tracking_shapes_cases(check, tmp, repo):
    """Two spellings git reads differently from the shared listing's matching
    rule: a trailing slash naming a gitlink, which git lists as the bare name,
    and any pathspec under GIT_ICASE_PATHSPECS, which git matches ignoring
    case. Each answer is compared with git asked about that path alone."""
    inner = _repo(tmp, "tracking-batch-inner")
    _git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q",
         inner, "sm")
    _git(repo, "commit", "-q", "-m", "gitlink")
    rels = ["sm/", "sm", ".claude/audit.config.json", "keep/a.txt"]
    got, listings = _tracked_listings(repo, rels)
    want = dict((rel, _alone(repo, rel)) for rel in rels)
    check("sc-tb3 `sm/` naming a submodule is tracked, as git asked about it "
          "alone answers, and is asked in a listing of its own: %r"
          % ((got, want, listings),),
          want["sm/"] == M.TRACKED and got == want and ["sm/"] in listings)
    rels = ["KEEP/a.txt", "Docs", ".claude/audit.config.json", "keep/a.txt"]
    was = os.environ.get("GIT_ICASE_PATHSPECS")
    os.environ["GIT_ICASE_PATHSPECS"] = "1"
    try:
        got, listings = _tracked_listings(repo, rels)
        want = dict((rel, _alone(repo, rel)) for rel in rels)
    finally:
        if was is None:
            os.environ.pop("GIT_ICASE_PATHSPECS", None)
        else:
            os.environ["GIT_ICASE_PATHSPECS"] = was
    check("sc-tb4 under GIT_ICASE_PATHSPECS every path is asked alone, so a "
          "spelling in another case is tracked as git answers it: %r"
          % ((got, want, listings),),
          want["KEEP/a.txt"] == M.TRACKED and want["Docs"] == M.TRACKED
          and got == want and sorted(listings) == sorted([r] for r in rels))
    # The other direction: with the variable absent the plain paths still share
    # one listing, so asking alone is not what every call now does.
    got, listings = _tracked_listings(repo, rels)
    check("sc-tb5 with GIT_ICASE_PATHSPECS unset the plain paths share one "
          "listing and a spelling in another case is untracked, as git says: %r"
          % ((got, listings),),
          len(listings) == 1 and got["KEEP/a.txt"] == M.UNTRACKED
          and got["keep/a.txt"] == M.TRACKED)


# --- the HEAD an attempt started at, read off the journal ----------------------
# `read_all` orders rows of one second across two journal files by file name,
# which records nothing about which was written first, so the newest second of
# the attempt's starts is read per writer and two writers naming two heads
# there are "cannot tell".
_SH_TS = "2026-10-30T12:00:00Z"
_SH_LATER = "2026-10-30T12:00:01Z"


def _sh_row(action, ts, writer, **details):
    return {"action": action, "ts": ts, "_file": "2026-10.%s.jsonl" % (writer,),
            "details": details}


def _sh_start(ts, writer, head, attempt=1):
    return _sh_row("task.start", ts, writer, taskId="P1.1", attempt=attempt,
                   commit=head)


def _start_head_cases(check):
    first, second = "a" * 40, "b" * 40
    task = {"id": "P1.1", "attempts": 1}
    # In read_all's order: one second, so writer `a`'s file sorts first and
    # writer `b`'s first start is the row read last.
    tied = [_sh_row("task.reopen", _SH_TS, "a", taskId="P1.1"),
            _sh_start(_SH_TS, "a", second),
            _sh_start(_SH_TS, "b", first)]
    check("sc-sh1 a start, a reopen and a restart of one task by two writers "
          "in one second name no head: which of the two came last is not "
          "recorded: %r" % (M.start_head_of(tied, task),),
          M.start_head_of(tied, task) is None)
    one_writer = [_sh_start(_SH_TS, "b", first),
                  _sh_row("task.reopen", _SH_TS, "b", taskId="P1.1"),
                  _sh_start(_SH_TS, "b", second)]
    later = tied + [_sh_start(_SH_LATER, "b", second)]
    agreed = [_sh_start(_SH_TS, "a", second), _sh_start(_SH_TS, "b", second)]
    got = [M.start_head_of(rows, task) for rows in (one_writer, later, agreed)]
    check("sc-sh2 the other direction: one writer's rows in one second keep "
          "their order, a later second settles it, and two writers naming one "
          "head name it: %r" % (got,),
          got == [second, second, second])


# --- a commit under a slow hook, run under the caller's limit -------------------
def _hooked(repo, body):
    """`repo` whose `pre-commit` hook runs the shell lines in `body`."""
    hooks = os.path.join(repo, ".git", "hooks")
    _write(os.path.join(hooks, "pre-commit"), "#!/bin/sh\n%s\n" % (body,))
    os.chmod(os.path.join(hooks, "pre-commit"), 0o755)
    _git(repo, "config", "core.hooksPath", hooks)


def _task_commit(repo, limit=None):
    """`(result, seconds)` of a task commit of `keep/a.txt` run under `limit`
    (None: the module's own built-in limit)."""
    _write(os.path.join(repo, "keep", "a.txt"), "changed\n")
    kinds = M.classify(repo, [("keep/a.txt", True)])
    started = time.time()
    if limit is None:
        done = M.stage_and_commit(repo, ["keep/a.txt"], kinds, ["task work"],
                                  lambda f: "foreign")
    else:
        done = M.stage_and_commit(repo, ["keep/a.txt"], kinds, ["task work"],
                                  lambda f: "foreign", commit_timeout=limit)
    return done, time.time() - started


def _commit_limit_cases(check, tmp):
    if not hasattr(os, "killpg"):
        _harness.skip(check, "sc-ct0 a commit under a slow hook is stopped as a "
                      "group", "this platform has no process groups to kill",
                      not hasattr(os, "killpg"))
        return
    built_in = M.COMMIT_SECONDS
    M.COMMIT_SECONDS = 1
    try:
        # A HOOK SLOWER THAN THE BUILT-IN LIMIT BUT INSIDE THE CALLER'S.
        repo = _repo(tmp, "slow-hook-allowed")
        _hooked(repo, "sleep 2")
        done, _took = _task_commit(repo, limit=5)
        check("sc-ct1 a pre-commit hook sleeping 2 s, under a caller limit of "
              "5 s and a built-in limit of 1 s, LANDS the commit - the caller's "
              "limit is the one in force, not the built-in one: %r" % (done,),
              done["committed"] and not done["refused"] and done["sha"]
              and done["sha"] == _git(repo, "rev-parse", "HEAD").strip())

        # THE OTHER DIRECTION: without a caller's limit the built-in one rules,
        # which is what makes the case above prove the caller's limit rather
        # than a limit that was never applied.
        repo = _repo(tmp, "slow-hook-built-in")
        _hooked(repo, "sleep 3")
        done, took = _task_commit(repo)
        check("sc-ct2 ...and with NO caller limit the same shape of hook is "
              "stopped at the built-in one, well before it would have finished "
              "(%.1f s): %r" % (took, done["refused"]),
              not done["committed"] and done["refused"] and took < 3.0)
    finally:
        M.COMMIT_SECONDS = built_in

    # A HOOK OVER THE LIMIT, WITH A CHILD OF ITS OWN.
    repo = _repo(tmp, "hook-over-limit")
    pidfile = os.path.join(tmp, "hook-over-limit.pid")
    _hooked(repo, "sleep 60 &\necho $! > '%s'\nwait" % (pidfile,))
    head = _git(repo, "rev-parse", "HEAD").strip()
    done, took = _task_commit(repo, limit=1)
    child = int(open(pidfile).read().strip()) if os.path.isfile(pidfile) else 0
    alive = True
    for _ in range(40):
        try:
            os.kill(child, 0)
        except OSError:
            alive = False
            break
        time.sleep(0.05)
    lock = os.path.join(repo, ".git", "index.lock")
    check("sc-ct3 a hook over the limit is stopped in the time the caller gave "
          "it (%.1f s), and the refusal names that limit: %r" % (took,
                                                              done["refused"]),
          not done["committed"] and took < 20 and "1 s" in done["refused"])
    check("sc-ct4 ...the hook's OWN child dies with it (a pid file the hook "
          "wrote names process %r) - killing only git would leave the hook's "
          "tree running against the repository: alive=%r" % (child, alive),
          child > 0 and not alive)
    check("sc-ct5 ...no .git/index.lock is left, HEAD has not moved, the "
          "staged change is back out of the index, and the refusal does NOT "
          "claim the index could not be put back - it says it was: %r"
          % (done["refused"],),
          not os.path.exists(lock)
          and _git(repo, "rev-parse", "HEAD").strip() == head
          and _git(repo, "diff", "--cached", "--name-only").strip() == ""
          and "could NOT be put back" not in done["refused"]
          and M.INDEX_RESTORED in done["refused"])

    # A KILL THAT LEAVES THE LOCK: the hook kills git itself, uncatchably, so
    # git cannot remove the lock it holds, then holds the commit open.
    repo = _repo(tmp, "lock-left")
    _hooked(repo, "kill -9 $PPID\nsleep 60")
    done, _took = _task_commit(repo, limit=1)
    lock = os.path.join(repo, ".git", "index.lock")
    check("sc-ct6 a lock the killed commit left is REPORTED BY NAME, and the "
          "message says the index could not be put back and that the change "
          "is still staged: lock present=%r, %r"
          % (os.path.exists(lock), done["refused"]),
          os.path.exists(lock) and not done["committed"]
          and ".git/index.lock" in done["refused"].replace("\\", "/")
          and "could NOT be put back" in done["refused"]
          and "keep/a.txt" in done["refused"])
    if os.path.exists(lock):
        os.remove(lock)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__scoped_commit.py --selftest\n")
    raise SystemExit(2)
