#!/usr/bin/env python3
"""
The cases for `close-phase.py` — sign-off 5c–5e, and the four ways it can end.

WHAT IS PINNED, and why each one is here rather than trusted:

- **`meta.merge.auto: false` exits 0.** It is a switch, not a failure: the phase is
  reviewed, gated and committed, and the merge is somebody else's to make. An exit
  code that called it a failure would make the human-in-the-loop path indistinguishable
  from a refusal, and every wrapper would learn to ignore both.
- **...and that path writes NOTHING.** `mergedAt` on a phase that did not merge is
  worse than silence, because every later reader treats it as landed. The case counts
  the git calls, not just the exit code.
- **Not-a-fast-forward is exit 3 and could-not-be-asked is exit 4.** Two sentinels,
  because a caller acts differently on each and folding either into 1 makes it
  indistinguishable from "the tree was dirty".
- **The verification asks a DIFFERENT question than the write.** A fake runner whose
  merge succeeds but whose ancestry still answers `not-contained` must NOT be reported
  as merged — otherwise the check is the merge command grading its own homework.
- **Cleanup stops at the first refusal**, because the steps are ordered and git
  enforces the order: continuing would attempt the thing that cannot work and report
  a second error for the first one's reason.
- **`git switch` never appears in any recorded argv, in any mode.** The single
  assertion that keeps the whole design honest.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import _harness                                    # sets sys.path for scripts/ + hooks/
import _output                                     # noqa: E402  (TESTS_DIR, for the race children)
from _output import safe_stdio                     # noqa: E402
import _loader                                     # noqa: E402
import _locks                                      # noqa: E402  (the wait a held-lock case shortens)
import _manifest_io as _mio                        # noqa: E402  (the layout the stamp writes)
import _proposals                                  # noqa: E402  (the rule sign-off reports)
import _worktrees as W                             # noqa: E402

M = _loader.load_script("close-phase.py")

MAIN = ("worktree /repo\nHEAD aaa\nbranch refs/heads/dev\n\n"
        "worktree /wt-p2\nHEAD bbb\nbranch refs/heads/feature/p2\n")
TREES = W.parse_list(MAIN)
NOWT = W.parse_list("worktree /repo\nHEAD aaa\nbranch refs/heads/dev\n")
# The parent checked out NOWHERE: the main worktree sits on an unrelated branch and
# the phase has its own tree. This is the shape the no-checkout merge is for, and the
# only shape in which `ref_exists` is even asked.
ORPHAN = W.parse_list("worktree /repo\nHEAD aaa\nbranch refs/heads/other\n\n"
                      "worktree /wt-p2\nHEAD bbb\nbranch refs/heads/feature/p2\n")


def _fake(script):
    """A recording git. `script` maps the first two argv words to (code, out, err);
    `calls` is what the run actually attempted, which is what several cases COUNT
    rather than merely inspect."""
    calls = []

    def key_of(args):
        # A LEADING `-C <path>` IS ADDRESSING, NOT THE VERB. The in-parent-worktree
        # merge runs as `-C <that tree> merge --ff-only <branch>`, so keying on the
        # first two words alone matched nothing and every such call fell through to
        # the catch-all success. Several cases passed for that reason rather than
        # for their own, which is the failure a fixture is least able to announce.
        rest = args[2:] if len(args) > 2 and args[0] == "-C" else args
        return " ".join(rest[:2])

    def run(git_root, args, timeout=None):
        calls.append(list(args))
        return script.get(key_of(args), script.get("*", (0, "", "")))
    return run, calls


OWNED_OK = {"ok": True, "why": "fixture: the plugin created this worktree"}
SETTLED_OK = {"ok": True, "why": "fixture: signed off, no open task, merge verified"}


def _obs(contained, trees=None, parent_dirty=False, phase_dirty=False,
         parent_exists=True, owned=None, settled=None):
    """An observation, assembled by hand so a case can drive a state a fixture
    cannot reach — a parent ref that does not resolve, a tree git will not describe."""
    trees = TREES if trees is None else trees
    return {
        "trees": trees,
        "contained": {"answer": contained, "basis": "fake", "detail": ""},
        "parentExists": {"exists": parent_exists, "sha": "x", "basis": "fake"},
        "parentTree": W.holder_of(trees, "dev")["tree"],
        "phaseTree": W.holder_of(trees, "feature/p2")["tree"],
        "parentDirty": {"dirty": parent_dirty, "lines": [], "basis": "fake"},
        "phaseDirty": {"dirty": phase_dirty, "lines": [], "basis": "fake"},
        # Supplied, because `cleanup_plan` fails CLOSED without them: a case that
        # omitted these would refuse every cleanup and pass its assertions for a
        # reason that has nothing to do with what it claims to measure. `standingIn`
        # joined that list in 2.1.1 - it used to be None, which the plan read
        # as "nowhere" and now reads as "never asked".
        "standingIn": W.CWD_OUTSIDE,
        "owned": owned if owned is not None else OWNED_OK,
        "settled": settled if settled is not None else SETTLED_OK,
        "why": "",
    }


ALL_ON = {"auto": True, "removeWorktree": True, "deleteBranch": True}
NO_AUTO = {"auto": False, "removeWorktree": True, "deleteBranch": True}


def _cases(check):
    # --- resolve: names, each with the key that produced it -------------------
    meta = {"developmentBranch": "dev"}
    r = M.resolve({"meta": meta}, {"id": "P2", "branch": "feature/p2"})
    check("r1 a recorded phase.branch is used as-is and says so - composing a name "
          "for a phase that already has one is how a run ends up on a second branch",
          r["branch"] == "feature/p2" and r["branchBasis"] == "phase.branch",
          "%s / %s" % (r["branch"], r["branchBasis"]))
    check("r2 the parent comes from the manifest chain and carries ITS key",
          r["parent"] == "dev" and r["parentBasis"] == "meta.developmentBranch",
          "%s / %s" % (r["parent"], r["parentBasis"]))
    ro = M.resolve({"meta": meta}, {"id": "P2", "branch": "feature/p2"},
                   parent_arg="release/1.2")
    check("r3 an override reports basis `argument`, NOT the manifest key it "
          "replaced - a claim the manifest does not support must not wear the "
          "manifest's name",
          ro["parent"] == "release/1.2" and "argument" in ro["parentBasis"],
          ro["parentBasis"])
    import _branch
    _ini_meta = {"developmentBranch": "dev",
                 "branch": {"template": "{type}/{initials}-{phase}-{slug}"}}
    _unrec = {"id": "BUG-3", "title": "Crash"}
    rc = M.resolve({"meta": _ini_meta}, _unrec, initials="Ann Bee")
    _want_c = _branch.phase_answer(_ini_meta, _unrec, "Ann Bee")["branch"]
    check("r3b a phase whose copy of the plan never recorded its branch is found by "
          "the name that CUT it - git user.name's initials and a bug phase's type "
          "included, through the one answer start and worktree add compose: %r vs %r"
          % (rc["branch"], _want_c),
          rc["branch"] == _want_c and "/ab-" in _want_c
          and _want_c.startswith("bugfix/"))
    check("r4 the policy travels with the names, so one read of meta decides both "
          "where this goes and what happens after",
          r["policy"]["auto"] is True, repr(r["policy"]["auto"]))
    _self = M.resolve({"meta": meta}, {"id": "P2", "branch": "dev"})
    _self_arg = M.resolve({"meta": meta}, {"id": "P2", "branch": "feature/p2"},
                          branch_arg="dev")
    check("r5 a branch that IS the resolved parent is refused, recorded or passed - "
          "landing it would plan deleting the parent: %r / %r"
          % (_self.get("refusal"), _self_arg.get("refusal")),
          bool(_self.get("refusal")) and "its own parent" in _self["refusal"]
          and bool(_self_arg.get("refusal")))
    check("r6 SECOND DIRECTION: a branch other than the parent carries no refusal",
          r.get("refusal") is None, repr(r.get("refusal")))

    # --- auto: false, the human-in-the-loop exit ------------------------------
    run, calls = _fake({})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", NO_AUTO)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("a1 meta.merge.auto false exits 0 - it is a SWITCH, not a failure. A "
          "phase reviewed, gated and committed but deliberately unmerged is a real "
          "state, and an exit code calling it a failure makes every wrapper learn "
          "to ignore both it and a genuine refusal",
          code == M.E_OK and ans["pending"] is True,
          "exit=%d pending=%r" % (code, ans["pending"]))
    check("a2 ...and it ran NO git command at all - COUNTED, because 'did not "
          "merge' and 'merged and did not say so' produce the same exit code and "
          "only one of them leaves the branch where the operator expects it",
          calls == [], repr(calls))
    check("a3 ...and it hands over the exact command, so the human is not left to "
          "reconstruct it from the mode name",
          ans["command"].startswith("git "), ans["command"])
    # `auto` used to be read BEFORE the merge plan's own refusal, so a run
    # that could not merge for a real reason - a `parentBranch` this clone does not
    # have, a dirty parent worktree - came back exit 0 saying "the human will do
    # this deliberately". `orchestrator.md` maps that exact shape to "signed off and
    # deliberately unlanded", so a typo'd branch travelled up the chain as a plan.
    run, calls = _fake({})
    _bad = M.plan(_obs(W.NOT_CONTAINED, parent_exists=False),
                  "feature/p2", "develp", NO_AUTO)
    code, ans = M.close("/repo", _bad, "feature/p2", "develp", run=run,
                        settled_now=SETTLED_OK)
    check("a4 a merge the plan REFUSES is a failure even under auto:false - the "
          "switch says 'a human will merge this', and a parent that does not "
          "resolve is not something a human can merge either. Two different "
          "answers must not share exit 0",
          code == M.E_FAIL and ans["pending"] is False,
          "exit=%d pending=%r mode=%r" % (code, ans["pending"], ans["mode"]))
    check("a5 ...and the reason is REPORTED. The pending path used to return "
          "before the refusal block, so the one line a reader got named the "
          "switch and not the branch that does not exist",
          ans["refusal"] and "develp" in str(ans["refusal"].get("why")),
          repr(ans["refusal"]))
    check("a6 ...and it still ran no git command, because a refusal is decided "
          "before anything is attempted",
          calls == [], repr(calls))

    # --- already contained: zero writes ---------------------------------------
    run, calls = _fake({})
    p = M.plan(_obs(W.CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("b1 an ALREADY CONTAINED branch makes no merge call - the fetch path "
          "cannot see this state and would report `! [rejected] "
          "(non-fast-forward)` exit 1 for a phase that had already landed",
          not any(c[:1] == ["fetch"] or "merge" in c for c in calls),
          repr(calls))
    check("b2 ...and it still exits 0: the parent contains the branch, which is "
          "the question this command answers",
          code == M.E_OK, "exit=%d" % (code,))
    # `main()` stamped `mergedAt` on `answer["merged"]`, which is "THIS RUN
    # performed a merge" - and this path performs none, while its cleanup runs on
    # the VERIFIED containment. So the idempotent re-run the design advertises, and
    # the re-run `orchestrator.md` tells a human to make after merging by hand,
    # removed the worktree and deleted the branch and wrote no `mergedAt`. The
    # phase is then unsettled for ever and no later sweep can reap anything.
    check("b3 ...and it reports the containment it VERIFIED, which is the fact the "
          "stamp is written from. 'this run merged' and 'the parent contains it' "
          "are two different claims and only the second is what mergedAt records",
          ans["verified"]["answer"] == W.CONTAINED
          and ans["merged"] is False,
          "verified=%r merged=%r" % (ans["verified"]["answer"], ans["merged"]))
    # --- the preview previews the CLEANUP, not just the merge --------------------
    # The plan is built with `settled` read off disk, where `mergedAt` is null by
    # construction before sign-off — so the preview blocked both cleanup halves and
    # printed a merge and nothing else, while the same command without --dry-run
    # removed the worktree and deleted the branch. `commands/phase.md` promises the
    # opposite. There were no dry-run cases here at all, which is how it survived.
    run, calls = _fake({})
    _dp = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, dry = M.close("/repo", _dp, "feature/p2", "dev", run=run, dry_run=True,
                        settled_now=SETTLED_OK)
    check("y1 --dry-run exits 0 and writes nothing at all - COUNTED, because a "
          "preview that ran a command is not a preview",
          code == M.E_OK and calls == [], "exit=%d calls=%r" % (code, calls))
    check("y2 ...and it shows the CLEANUP it will perform, not the merge alone. "
          "The preview is computed against what the merge is about to make true, "
          "which is the only version of it that describes the same run",
          # The merge argv carries `-C <tree>` in front, so the verb is read by
          # membership rather than by position - a positional read would pass or
          # fail on which worktree held the parent, which is not what is asked here.
          [next(a for a in c if not a.startswith("-") and a != "/repo")
           for c in dry["plannedSteps"]] == ["merge", "worktree", "branch"],
          repr(dry["plannedSteps"]))
    check("y3 ...and it SAYS the preview is conditional on the merge landing, "
          "because a cleanup shown as fact about a repository that has not merged "
          "yet is a different claim from the one being made",
          "the merge lands" in str(dry.get("previewAssumes")),
          repr(dry.get("previewAssumes")))

    # --- --no-ff is honoured or refused, never dropped ---------------------------
    # `git fetch . <b>:<p>` cannot make a merge commit, so on the no-checkout path
    # the flag used to be silently ignored: the run fast-forwarded, reported
    # success, and produced a different history than the one asked for. It matters
    # twice over because `orchestrator.md` makes --no-ff the documented remedy for
    # exit 3, and in this topology that remedy could never have worked.
    _nf_trees = [{"path": "/repo", "branch": "main", "isMain": True},
                 {"path": "/wt-p2", "branch": "feature/p2"}]
    _nf = M.plan(_obs(W.NOT_CONTAINED, trees=_nf_trees), "feature/p2", "dev",
                 ALL_ON, no_ff=True)
    check("n1 --no-ff with the parent checked out NOWHERE is refused, not "
          "silently fast-forwarded - a merge commit and a fast-forward are two "
          "histories, and the caller asked for the one a fetch cannot make",
          _nf["merge"]["mode"] == "refuse" and not _nf["merge"]["argv"],
          "mode=%r argv=%r" % (_nf["merge"]["mode"], _nf["merge"]["argv"]))
    check("n2 ...and the refusal names the parent and offers both ways out, "
          "because the operator can either check it out or accept the "
          "fast-forward and both are legitimate",
          "--no-ff" in str(_nf["merge"]["refusal"].get("why"))
          and "dev" in str(_nf["merge"]["refusal"].get("remedy")),
          repr(_nf["merge"]["refusal"]))
    _nf_ok = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON,
                    no_ff=True)
    check("n3 ...while with the parent checked out somewhere it is HONOURED - "
          "the allow case, without which n1 is a rule that refuses every --no-ff "
          "and proves nothing about the topology",
          "--no-ff" in _nf_ok["merge"]["argv"]
          and "--ff-only" not in _nf_ok["merge"]["argv"],
          repr(_nf_ok["merge"]["argv"]))
    # --- the remedy was reachable and then blocked one step later ---------------
    # The parent is checked out nowhere BECAUSE every worktree holds an audit
    # branch, so a reader does what n2's remedy says and adds one - and a worktree
    # git has just added holds no installed dependencies, so the commit hook that
    # bootstraps from one cannot find its own bootstrap file and aborts the merge
    # commit. `--no-verify` was what finished it. The refusal is where a reader
    # meets this, so the whole path belongs there: START AND FINISH, and the
    # finish needs the BRANCH as well as the parent, because it merges
    # `feature/p2` into `dev` and a remedy naming only one of the two cannot be
    # typed. That is the half the old wording was missing, which is why the
    # fixture's two names differ.
    _rem = str(_nf["merge"]["refusal"].get("remedy"))
    check("n4 ...and the remedy names the path that WORKS rather than only its "
          "first step: the worktree to add, the hooks that will stop the merge "
          "commit inside it, and the --no-ff --no-verify finish naming the "
          "branch. Advice that is reachable and then blocked by something it "
          "does not mention is advice a reader abandons",
          "git worktree add" in _rem and "hook" in _rem
          and "--no-ff --no-verify" in _rem and "feature/p2" in _rem,
          repr(_rem))
    check("n5 ...and the second direction, which looks vacuous and is the only "
          "case that fails if the advice becomes unconditional: a --no-ff this "
          "command HONOURS says nothing about --no-verify anywhere in its plan. "
          "A hook skip has to stay a thing somebody chose once",
          "--no-verify" not in repr(_nf_ok),
          repr(_nf_ok["merge"]))

    check("b4 ...and `stampable` is the field main() gates the write on, set from "
          "the verified containment rather than from whether this run merged. The "
          "cleanup half already read the verified answer; the recording half read "
          "the other one, so the two disagreed about the same phase",
          ans["stampable"] is True,
          "stampable=%r merged=%r" % (ans.get("stampable"), ans["merged"]))

    # --- the merge itself -----------------------------------------------------
    run, calls = _fake({"merge --ff-only": (0, "Fast-forward\n", ""),
                        "merge-base --is-ancestor": (0, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("c1 a parent held by another worktree is merged THERE, with -C naming "
          "that path - `git switch dev` from inside the phase worktree fails with "
          "`fatal: 'dev' is already used by worktree at '/repo'`",
          calls[0][:2] == ["-C", "/repo"] and "--ff-only" in calls[0],
          repr(calls[0]))
    check("c2 ...and the run VERIFIES by asking the ancestry again, which is a "
          "different question from the one the merge answered. A check that read "
          "the merge's own output back would be the command grading itself",
          any(c[:1] == ["merge-base"] for c in calls[1:]),
          repr([c[0] for c in calls]))
    check("c3 a successful merge and a verified containment exit 0 and report "
          "merged",
          code == M.E_OK and ans["merged"] is True,
          "exit=%d merged=%r" % (code, ans["merged"]))

    # --- the merge SUCCEEDED and the ancestry still says no -------------------
    run, calls = _fake({"merge --ff-only": (0, "Fast-forward\n", ""),
                        "merge-base --is-ancestor": (1, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("c4 a merge that reported success while the parent still does NOT "
          "contain the branch is a failure - this is the case that proves the "
          "verification is real rather than decorative, and it cannot be reached "
          "by a check that reads the merge's exit code twice",
          code == M.E_FAIL and ans["merged"] is True
          and not ans.get("cleanupDone"),
          "exit=%d cleanup=%r" % (code, ans.get("cleanupDone")))

    # --- not a fast-forward: its own sentinel ---------------------------------
    run, calls = _fake({"merge --ff-only":
                        (128, "", "fatal: Not possible to fast-forward\n"),
                        "merge-base --is-ancestor": (1, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("d1 a refused merge whose branch is still not contained exits 3, not 1 "
          "- the parent moved while the phase ran, which is the normal case on a "
          "team repo and has a human question attached. Folded into 1 it reads as "
          "'the tree was dirty', which is a different conversation",
          code == M.E_NOT_FF, "exit=%d" % (code,))
    check("d2 ...and NOTHING was cleaned up on that path: an unmerged branch keeps "
          "its worktree and its name",
          not ans.get("cleanupDone"), repr(ans.get("cleanupDone")))

    # --- could not be asked ---------------------------------------------------
    run, calls = _fake({"merge --ff-only": (None, "", "git is not on PATH")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("e1 a git that could not be RUN exits 4, not 1 - 'git refused' and 'git "
          "could not be asked' are different states of the world, and a caller "
          "that cannot tell them apart retries the wrong one",
          code == M.E_NO_BASIS, "exit=%d" % (code,))
    run, calls = _fake({"merge --ff-only": (0, "", ""),
                        "merge-base --is-ancestor": (128, "", "fatal: bad ref\n")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("e2 ...and an UNVERIFIABLE result is 4 as well, never 0: a merge nobody "
          "could confirm must not stamp the plan",
          code == M.E_NO_BASIS, "exit=%d" % (code,))

    # --- refusals decided before any write ------------------------------------
    run, calls = _fake({})
    p = M.plan(_obs(W.UNKNOWN), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("f1 an UNKNOWN containment refuses BEFORE writing - a could-not-ask is "
          "never a merge, and the repository is left exactly as it was found",
          code == M.E_FAIL and calls == [], "exit=%d calls=%r" % (code, calls))
    run, calls = _fake({})
    # The parent must be checked out NOWHERE for this case to reach the ref-exists
    # question at all: a worktree holding the branch IS proof the branch exists, so
    # the in-parent-worktree path never asks. Getting that wrong was the first
    # version of this case, and it passed against a correct implementation.
    p = M.plan(_obs(W.NOT_CONTAINED, parent_exists=False, trees=ORPHAN),
               "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("f2 an absent parent ref refuses and runs nothing - measured, `git fetch "
          ". <b>:<p>` would CREATE the branch, print `* [new branch]` and exit 0, "
          "so the phase would report as merged into a branch it had invented",
          code == M.E_FAIL and calls == [], "exit=%d calls=%r" % (code, calls))
    run, calls = _fake({"fetch .": (0, "", ""),
                        "merge-base --is-ancestor": (0, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED, trees=ORPHAN), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("f3 ...and the ALLOW case for f2: a parent that DOES exist and is held "
          "nowhere is fast-forwarded without a checkout, and the refspec carries "
          "no leading '+'",
          code == M.E_OK and calls[0][:2] == ["fetch", "."]
          and not calls[0][2].startswith("+"),
          repr(calls[0]))

    # --- cleanup --------------------------------------------------------------
    run, calls = _fake({"merge --ff-only": (0, "", ""),
                        "merge-base --is-ancestor": (0, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("g1 cleanup runs worktree removal BEFORE branch deletion - asserted as "
          "an index comparison over the recorded calls, because 'both happened' "
          "passes on exactly the order git rejects",
          ans["cleanupDone"] == ["worktree-remove", "branch-delete"],
          repr(ans["cleanupDone"]))
    check("g2 ...and prune runs only after something was actually removed, so a "
          "no-op run does not look like it did work",
          any(c[:2] == ["worktree", "prune"] for c in calls), repr(calls[-1]))
    run, calls = _fake({"merge --ff-only": (0, "", ""),
                        "merge-base --is-ancestor": (0, "", ""),
                        "worktree remove": (128, "", "fatal: contains modified "
                                            "or untracked files\n")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("g3 a refused worktree removal STOPS the cleanup - continuing would "
          "attempt `git branch -d` on a branch whose worktree still stands, which "
          "git refuses for the first refusal's own reason",
          code == M.E_FAIL and ans["cleanupDone"] == []
          and not any(c[:2] == ["branch", "-d"] for c in calls),
          "exit=%d done=%r" % (code, ans["cleanupDone"]))
    run, calls = _fake({"merge --ff-only": (0, "", ""),
                        "merge-base --is-ancestor": (0, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON,
               want_worktree=False, want_branch=False)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                            settled_now=SETTLED_OK)
    check("g4 a merge with cleanup switched off merges and cleans nothing - the "
          "allow case for every refusal above, and the proof that cleanup is never "
          "implied by a successful merge",
          code == M.E_OK and ans["cleanupDone"] == []
          and any("--ff-only" in c for c in calls),
          "exit=%d done=%r" % (code, ans["cleanupDone"]))

    # --- the invariant that keeps the design honest ---------------------------
    # `--no-ff` IS ONE OF THE DIMENSIONS NOW, but it used to be absent from
    # every combination here, so the merge these assertions
    # swept was always the `--ff-only` one and the branch that composes the
    # `--no-ff` argv was outside all three of them. Measured: putting
    # `--no-verify` into that branch turned n5 red and left h3 green, which is a
    # sweep that cannot see the argv it is a sweep about.
    every = []
    for policy in (ALL_ON, NO_AUTO):
        for state in (W.CONTAINED, W.NOT_CONTAINED, W.UNKNOWN):
            for trees in (TREES, NOWT):
                for no_ff in (False, True):
                    run, calls = _fake({"merge --ff-only": (0, "", ""),
                                        "merge --no-ff": (0, "", ""),
                                        "fetch .": (0, "", ""),
                                        "merge-base --is-ancestor": (0, "", "")})
                    pl = M.plan(_obs(state, trees=trees), "feature/p2", "dev",
                                policy, no_ff=no_ff)
                    M.close("/repo", pl, "feature/p2", "dev", run=run)
                    every.extend(calls)
    # EVERY ASSERTION BELOW IS A NEGATIVE OVER `every`, so all three are
    # true of an empty corpus - a `close()` that stopped issuing calls, a `plan`
    # that started refusing every combination, or a rename inside `_fake` would
    # make them the calmest lines in the file while sweeping nothing. Each one
    # therefore requires the corpus rather than inheriting it from the case above:
    # a case whose precondition is another case's assertion goes vacuous the day
    # that case is reordered or deleted, and this one has already been the case
    # that could not see the argv it was a sweep about.
    check("h0 THE CORPUS THE THREE NEGATIVES BELOW SWEEP: `close()` really "
          "issued calls over every combination, and both merge spellings are "
          "among them. `--no-ff` composes its own argv, and no combination here "
          "used to take that branch - so a sweep that cannot say "
          "which merges it saw is a sweep that proves nothing about the one it "
          "missed",
          every and any("--ff-only" in c for c in every)
          and any("--no-ff" in c for c in every),
          "%d call(s) recorded; ff-only=%r no-ff=%r"
          % (len(every), any("--ff-only" in c for c in every),
             any("--no-ff" in c for c in every)))
    check("h1 NO run over this corpus issues `git switch`: the only switch a landing "
          "makes is the landing switch of a clean MAIN worktree standing on the "
          "merged branch (pure cases ls1-ls5 and the mt cases), and no combination "
          "here builds that tree. COUNTED over every combination rather than "
          "checked on the happy path",
          every and not any("switch" in c for c in every),
          "%d call(s) recorded, none a switch" % (len(every),))
    main_on = W.parse_list("worktree /repo\nHEAD aaa\nbranch refs/heads/feature/p2\n")
    sw = W.landing_switch(main_on, "feature/p2", "dev", "no-checkout", "/repo", False)
    check("ls1 a clean main worktree on the branch, the parent held nowhere, after a "
          "no-checkout merge: `git switch dev`, planned in that worktree: %r" % (sw,),
          sw["argv"] == ["switch", "dev"] and sw["path"] == "/repo")
    check("ls2 a dirty or unreadable tree is not switched, and says why: %r / %r"
          % (W.landing_switch(main_on, "feature/p2", "dev", "no-checkout", "/repo",
                              True)["why"],
             W.landing_switch(main_on, "feature/p2", "dev", "no-checkout", "/repo",
                              None)["why"]),
          W.landing_switch(main_on, "feature/p2", "dev", "no-checkout", "/repo",
                           True)["argv"] is None
          and W.landing_switch(main_on, "feature/p2", "dev", "no-checkout", "/repo",
                               None)["argv"] is None)
    check("ls3 a LINKED worktree holding the branch is never switched",
          W.landing_switch(ORPHAN, "feature/p2", "dev", "no-checkout", "/wt-p2",
                           False)["argv"] is None)
    check("ls4 a landing run in a tree other than the one holding the branch, or a "
          "merge that was not a no-checkout one, switches nothing",
          W.landing_switch(main_on, "feature/p2", "dev", "no-checkout", "/elsewhere",
                           False)["argv"] is None
          and W.landing_switch(main_on, "feature/p2", "dev", "in-parent-worktree",
                               "/repo", False)["argv"] is None)
    check("ls5 trees_after_switch moves only the named worktree onto the parent",
          [t["branch"] for t in W.trees_after_switch(ORPHAN, "/repo", "dev")]
          == ["dev", "feature/p2"])
    check("h2 ...and no run ever forces: no `+` refspec, no `branch -D`, no "
          "`--force` anywhere",
          every and not any(a.startswith("+") or a in ("-D", "--force")
                            for c in every for a in c),
          "%d call(s) recorded, no forcing argument in any of them"
          % (len(every),))
    # This guard protects the FIX rather than the bug. The tempting
    # repair once a linked worktree's missing hook bootstrap has aborted a merge
    # commit is to put `--no-verify` in this command's own argv, which would skip
    # hooks on every merge it ever makes and skip them silently. The flag is
    # named in one refusal's remedy and belongs in the operator's shell, on one
    # commit they typed - so it must appear in no call this command issues.
    check("h3 ...and no run ever skips a hook: `--no-verify` is advice in one "
          "refusal and appears in no argv, over the same combinations. "
          "Putting it here instead would trade one blocked merge for a hook "
          "that stops running and says nothing",
          every and not any("--no-verify" in a for c in every for a in c),
          "%d call(s) recorded, none skipping a hook" % (len(every),))

    # --- whose worktree, and are we finished ----------------------------------
    run, calls = _fake({"merge --ff-only": (0, "", ""),
                        "merge-base --is-ancestor": (0, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED,
                    owned={"ok": False,
                           "why": "no marker in its admin directory"}),
               "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                        settled_now=SETTLED_OK)
    check("k1 sign-off in a worktree the plugin did NOT create still merges, and "
          "removes nothing - the merge is the phase's work landing, the worktree "
          "is somebody's directory, and only the second needs permission",
          code == M.E_OK and ans["merged"] is True
          and not any(c[:2] == ["worktree", "remove"] for c in calls),
          "exit=%d merged=%r cleanup=%r"
          % (code, ans["merged"], ans["cleanupDone"]))
    check("k2 ...and the run SAYS so rather than finishing quietly - a cleanup "
          "that silently did not happen is one nobody goes looking for",
          any("did not create" in b["remedy"]
              or "only removes worktrees it started" in b["remedy"]
              for b in ans["blocked"]),
          ans["blocked"][0]["why"][:70])
    run, calls = _fake({"merge --ff-only": (0, "", ""),
                        "merge-base --is-ancestor": (0, "", "")})
    p = M.plan(_obs(W.NOT_CONTAINED), "feature/p2", "dev", ALL_ON)
    code, ans = M.close("/repo", p, "feature/p2", "dev", run=run,
                        settled_now={"ok": False,
                                     "why": "phase P2 still has unfinished "
                                            "task(s): P2.3"})
    check("k3 a phase with a task still open merges and is not cleaned up - the "
          "commits being safe is not the same as the plugin being finished, and "
          "the refusal names the task",
          code == M.E_OK and ans["cleanupDone"] == []
          and any("P2.3" in b["why"] for b in ans["blocked"]),
          repr(ans["cleanupDone"]))

    # `settlement()` is where `mergedAt` is supplied by the run rather than read
    # from a field this command has not written yet.
    phase = {"id": "P2", "status": "done", "mergedAt": None,
             "tasks": [{"id": "P2.1", "status": "done"}]}
    check("k4 a phase whose merge THIS RUN just verified is settled even though "
          "mergedAt is still null - the orchestrator writes that field after this "
          "command returns, so reading the stale null would refuse every cleanup "
          "the command exists to perform. A deadlock, not a safeguard",
          M.settlement(phase, merged=True)["ok"] is True
          and M.settlement(phase, merged=False)["ok"] is False,
          "merged=%r unmerged=%r" % (M.settlement(phase, merged=True)["ok"],
                                     M.settlement(phase, merged=False)["ok"]))
    signed = {"id": "P2", "status": "in_progress", "branch": "audit/p2",
              "review": {"status": "passed"}, "mergedAt": None,
              "tasks": [{"id": "P2.1", "status": "done"}]}
    check("k4s a phase signed off by the signoff verb (stored status untouched) is "
          "settled once THIS run verified its merge - close-phase cleans up after "
          "the sign-off it no longer finds as a hand-written `done`",
          M.settlement(signed, merged=True)["ok"] is True,
          M.settlement(signed, merged=True)["why"])
    check("k4u ...and without a recorded verdict it is not, merged or not",
          M.settlement(dict(signed, review={"status": "pending"}), merged=True)["ok"]
          is False)
    check("k5 ...and `merged=True` is NOT a shortcut past the other two marks: a "
          "phase that has not signed off stays unsettled however verified its "
          "merge is",
          M.settlement(dict(phase, status="in_progress"),
                       merged=True)["ok"] is False,
          M.settlement(dict(phase, status="in_progress"), merged=True)["why"][:60])

    # --- which copy of the plan survives --------------------------------------
    root = _harness.fixture_root("closephase")
    try:
        here = os.path.join(root, "wt-p2")
        there = os.path.join(root, "repo")
        for d in (here, there):
            os.makedirs(os.path.join(d, "docs", "audit"))
            with open(os.path.join(d, "docs", "audit", "plan.json"), "w") as fh:
                json.dump({"phases": [{"id": "P2", "mergedAt": None}]}, fh)
        obs = {"parentTree": {"path": there}}
        pl = {"merge": {"mode": "in-parent-worktree"}}
        mine = os.path.join(here, "docs", "audit", "plan.json")
        target, proj, _why = M.surviving_copy(mine, here, here, obs, pl)
        check("v1 a merge that landed in ANOTHER worktree stamps the plan THERE, "
              "not in the tree this process is standing in - measured live, the "
              "phase worktree is removed moments later, so a stamp written here "
              "records the moment a phase landed in a directory that ceases to "
              "exist while the surviving copy still reads null",
              target == os.path.join(there, "docs", "audit", "plan.json")
              and proj == there,
              repr(target))
        # The PROJECT and the GIT ROOT are different directories whenever
        # `meta.gitRoot` names a subdirectory, and this case is built that way on
        # purpose: with them equal, dropping the same-tree short-circuit computes
        # the identical path and the mutation is invisible. The journal is written
        # under the PROJECT, so an unconditional redirect files the row against the
        # git root instead - a real misplacement that only this shape can see.
        proj_dir = os.path.join(root, "proj")
        sub = os.path.join(proj_dir, "sub")
        os.makedirs(os.path.join(sub, "docs", "audit"))
        # INSIDE the git root, so the relative path resolves and the later
        # `..`-escape branch cannot answer for this one. With the manifest outside,
        # that branch returns the same tuple and the mutation is invisible again -
        # which is how the first version of this case passed against the break.
        inside = os.path.join(sub, "docs", "audit", "plan.json")
        with open(inside, "w") as fh:
            json.dump({"phases": [{"id": "P2", "mergedAt": None}]}, fh)
        target2, proj2, _w2 = M.surviving_copy(
            inside, proj_dir, sub, {"parentTree": {"path": sub}}, pl)
        mine = inside
        check("v2 ...and when the merge landed in the tree we are ALREADY in, the "
              "caller's own path AND its project directory are used unchanged - "
              "the allow case, which goes red if the redirect becomes "
              "unconditional and files the journal row against the git root "
              "instead of the project",
              target2 == mine and proj2 == proj_dir,
              "%r / %r" % (target2, proj2))
        target3, _p3, _w3 = M.surviving_copy(
            mine, here, here, obs, {"merge": {"mode": "no-checkout"}})
        check("v3 a no-checkout merge redirects nothing: no other worktree was "
              "written to, so there is no other copy to prefer",
              target3 == mine, repr(target3))
        target4, _p4, _w4 = M.surviving_copy(
            os.path.join(root, "outside.json"), here, here, obs, pl)
        check("v4 a manifest OUTSIDE the repository is left where the caller put "
              "it rather than having a path invented for it inside another tree",
              target4 == os.path.join(root, "outside.json"), repr(target4))
    finally:
        _harness.remove_tree(root)

    # --- the stamp, against a real file ---------------------------------------
    root = _harness.fixture_root("closephase")
    try:
        shard = os.path.join(root, "P2.json")
        with open(shard, "w") as fh:
            json.dump({"id": "P2", "mergedAt": None}, fh)
        path, stamp = M.stamp_merged(shard, "P2", when="2026-01-02T03:04:05Z")[:2]
        with open(shard) as fh:
            body = json.load(fh)
        check("s1 the stamp lands in the phase's own file and is the moment it was "
              "given, not a wall-clock read a case cannot pin",
              path == shard and body["mergedAt"] == "2026-01-02T03:04:05Z",
              repr(body.get("mergedAt")))
        missing = os.path.join(root, "nope.json")
        path2, why = M.stamp_merged(missing, "P2")[:2]
        check("s2 a file that cannot be read returns a REASON rather than raising "
              "- a merge that happened must not be reported as not having happened "
              "because the plan could not be updated",
              path2 == "" and why != "", repr(why))
        with open(shard, "w") as fh:
            json.dump({"id": "P9"}, fh)
        path3, why3 = M.stamp_merged(shard, "P2")[:2]
        check("s3 ...and a file holding a DIFFERENT phase is refused by name "
              "rather than stamped anyway",
              path3 == "" and "P2" in why3, repr(why3))
        with open(shard, "w") as fh:
            json.dump({"id": "P2", "mergedAt": "2026-01-02T03:04:05Z"}, fh)
        path4, stamp4 = M.stamp_merged(shard, "P2", when="2026-09-09T09:09:09Z")[:2]
        with open(shard) as fh:
            body4 = json.load(fh)
        check("s4 a phase that already records its merge KEEPS that moment - an "
              "idempotent re-run records a merge, it does not move one: %r"
              % (body4.get("mergedAt"),),
              path4 == shard and stamp4 == "2026-01-02T03:04:05Z"
              and body4["mergedAt"] == "2026-01-02T03:04:05Z")

        # THE MERGE IS AN INPUT OF THE DERIVED STATUS. A branch phase signed off
        # with every task terminal reads done once `mergedAt` lands, so the stamp
        # stores that status beside it - on the shard, and mirrored on the index
        # stub, which is what a reader of the index alone is answered from.
        signed = {"id": "P2", "title": "Two", "status": "in_progress",
                  "branch": "feature/p2", "mergedAt": None,
                  "review": {"status": "passed"},
                  "tasks": [{"id": "P2.1", "title": "t", "status": "done"}]}
        mpath = os.path.join(root, "audit-plan.json")
        _mio.save_sharded(mpath, {"meta": {"version": 2}, "phases": [signed],
                                  "bugs": [], "fileIndex": {}})
        stub_of = lambda: [s for s in _mio.read_json(mpath)["phases"]  # noqa: E731
                           if s.get("id") == "P2"][0]
        spath = os.path.join(root, stub_of()["shard"])
        path5, _st5 = M.stamp_merged(mpath, "P2", when="2026-01-02T03:04:05Z")[:2]
        body5 = _mio.read_json(spath)
        check("s5 the stamp stores the status the merge now derives - done, for a "
              "signed-off phase with every task terminal - in the same write as "
              "mergedAt: %r" % (body5.get("status"),),
              path5 == spath and body5.get("status") == "done"
              and body5.get("mergedAt") == "2026-01-02T03:04:05Z")
        mirrored, why = M.mirror_stub(mpath, "P2", root)[:2]
        check("s6 ...and the index stub is re-mirrored from that shard, so the index "
              "alone reads done too: stub=%r (%s)" % (stub_of().get("status"), why),
              mirrored == mpath and stub_of().get("status") == "done")
        with open(mpath, "rb") as fh:
            before = fh.read()
        again, why2 = M.mirror_stub(mpath, "P2", root)[:2]
        with open(mpath, "rb") as fh:
            after = fh.read()
        check("s7 ...and a stub that already agrees is not rewritten - the index "
              "is written on a phase's own transitions, not on every run: %r"
              % (why2,), again == "" and before == after)
        unsigned = dict(signed, review={"status": "pending"})
        _mio.save_sharded(mpath, {"meta": {"version": 2}, "phases": [unsigned],
                                  "bugs": [], "fileIndex": {}})
        M.stamp_merged(mpath, "P2", when="2026-01-02T03:04:05Z")
        body8 = _mio.read_json(os.path.join(root, stub_of()["shard"]))
        check("s8 SECOND DIRECTION: a merge of a phase whose sign-off is NOT "
              "recorded stamps mergedAt and stores no done - the derivation does not "
              "answer done there, and the case goes red when the stamp writes done "
              "unconditionally: %r" % (body8.get("status"),),
              body8.get("mergedAt") == "2026-01-02T03:04:05Z"
              and body8.get("status") == "in_progress")

        # THE MIRROR FAILS AS A SENTENCE, NEVER AS A RAISE. It runs after the merge
        # has landed, so a lock held elsewhere, or a lock that cannot even be asked
        # for, must leave the index as it was and say which command catches it up.
        _mio.save_sharded(mpath, {"meta": {"version": 2}, "phases": [signed],
                                  "bugs": [], "fileIndex": {}})
        M.stamp_merged(mpath, "P2", when="2026-01-02T03:04:05Z")
        with open(mpath, "rb") as fh:
            held_before = fh.read()
        claim = mpath + ".lock"                  # another run's claim on the index
        with open(claim, "w") as fh:
            fh.write("held elsewhere")
        try:
            got9, why9 = M.mirror_stub(mpath, "P2", root)[:2]
        finally:
            os.remove(claim)
        with open(mpath, "rb") as fh:
            held_after = fh.read()
        check("s9 with the index lock held elsewhere the mirror writes nothing and "
              "answers with a sentence naming settle: %r" % (why9,),
              got9 == "" and "settle" in why9 and "not taken" in why9
              and held_before == held_after and stub_of().get("status") != "done")
        real_read = M._panel_write.read_config

        def _boom(_project):
            raise RuntimeError("config unreadable")
        M._panel_write.read_config = _boom
        try:
            try:
                got10, why10 = M.mirror_stub(mpath, "P2", root)[:2]
                raised10 = None
            except Exception as exc:
                got10, why10, raised10 = "", "", exc
        finally:
            M._panel_write.read_config = real_read
        check("s10 ...and a lock that cannot even be ASKED for is a sentence too, not "
              "an exception out of a merge that already landed: %r / %r"
              % (why10, raised10),
              raised10 is None and got10 == "" and "config unreadable" in why10
              and "settle" in why10)
        # REVALIDATED, and only the write's own findings refuse it: a write making
        # the plan invalid has its prior bytes restored, while a plan that was
        # already carrying a finding is not this write's to refuse (s1 stamps a
        # file that is no plan at all, and lands).
        broken = _mio.read_json(mpath)
        broken["fileIndex"] = {"src/x.py": ["P9.9"]}   # names no task
        with open(mpath, "rb") as fh:
            rv_before = fh.read()
        new11 = M._revalidated_write(mpath, mpath, broken)
        with open(mpath, "rb") as fh:
            rv_after = fh.read()
        check("s11 a write that introduces a finding is rolled back byte for byte and "
              "the finding is returned: %r" % (new11,),
              new11 != [] and rv_before == rv_after)
        fine = _mio.read_json(mpath)
        fine["meta"]["title"] = "Renamed"
        new12 = M._revalidated_write(mpath, mpath, fine)
        check("s12 SECOND DIRECTION: a write that validates stands - the case that "
              "goes red when every write is rolled back: %r" % (new12,),
              new12 == [] and _mio.read_json(mpath)["meta"]["title"] == "Renamed")
    finally:
        _harness.remove_tree(root)


def _redact_journal_cases(check):
    """A sign-off write that scrubs a machine path out of the plan says so in
    the journal, naming where and never what; a clean one says nothing."""
    import _journal_io
    root = _harness.fixture_root("closephase-redact")
    try:
        subprocess.call(["git", "init", "-q", root])
        mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        plan = {"meta": {"version": 2, "title": "t"},
                "phases": [{"id": "P1", "title": "t", "status": "pending",
                            "tasks": [{"id": "P1.1", "title": "a",
                                       "status": "pending"}]}],
                "fileIndex": {}, "bugs": []}
        _mio.raw_atomic_write_json(mpath, plan)

        def redact_rows():
            return [r for r in _journal_io.read_all(root)
                    if r.get("action") == "plan.redact"]
        home = "/".join(("", "Users", "someone", "notes", "probe.md"))
        dirty = json.loads(json.dumps(plan))
        dirty["meta"]["title"] = "read %s first" % (home,)
        new1 = M._revalidated_write(mpath, mpath, dirty)
        rows = redact_rows()
        said = " ".join(str(r.get("summary") or "") for r in rows)
        with open(mpath, encoding="utf-8") as fh:
            text = fh.read()
        check("rj1 a sign-off write whose plan names a home directory writes it "
              "without one AND one `plan.redact` row naming the pointer it "
              "rewrote, never the value: %r" % ((new1, said),),
              new1 == [] and "someone" not in text and len(rows) == 1
              and "/meta/title" in said and "someone" not in said)
        clean = json.loads(json.dumps(plan))
        clean["meta"]["title"] = "plain words"
        new2 = M._revalidated_write(mpath, mpath, clean)
        check("rj2 ALLOW twin: a clean write adds no row - a writer that "
              "journaled every save would fail here: %r"
              % ((new2, len(redact_rows())),),
              new2 == [] and len(redact_rows()) == 1)
    finally:
        _harness.remove_tree(root)


def _parked_cases(check):
    """What sign-off says about the work a phase branch parked for later."""
    manifest = {"meta": {}, "phases": [], "proposals": [
        {"id": "PROP-1-k7m", "status": "proposed", "branch": "feature/p2",
         "name": "Idea", "payload": {"phase": {"id": "P5", "title": "Idea"}}},
        {"id": "PROP-2", "status": "proposed", "branch": "feature/other",
         "payload": {"phase": {"id": "P6", "title": "Elsewhere"}}},
        {"id": "PROP-3-k7m", "status": "materialized", "branch": "feature/p2",
         "payload": {"phase": {"id": "P7", "title": "Done already"}}}]}
    rows = _proposals.parked_on_branch(manifest, "feature/p2")
    check("pp1 the proposals parked on the merged branch are the still-proposed ones "
          "whose branch it is - not another branch's, not one already materialized",
          [r["id"] for r in rows] == ["PROP-1-k7m"] and rows[0]["reserves"] == "P5", rows)
    lines = []
    M.render({"branch": "feature/p2", "parent": "dev", "mode": "fast-forward",
              "steps": [], "stamped": "x.json", "stampedAt": "t",
              "parkedOnBranch": rows}, out=lines.append)
    text = "\n".join(lines)
    check("pp2 once the branch has landed, sign-off names each parked proposal and the "
          "materialize command to run on the parent branch - the step is printed, "
          "not left to memory: %s" % (text,),
          "PROP-1-k7m" in text and "on dev" in text
          and "/audit:propose materialize PROP-1-k7m" in text)
    lines = []
    M.render({"branch": "feature/p2", "parent": "dev", "mode": "fast-forward",
              "steps": [], "stamped": "x.json", "stampedAt": "t",
              "parkedOnBranch": []}, out=lines.append)
    check("pp3 SECOND DIRECTION: with nothing parked there, sign-off says nothing about "
          "proposals", not any("materialize" in ln for ln in lines), lines)


def _landed_cases(check):
    """The "landed and its branch is gone" answer trusts a RECORDED branch only.

    Against a real repository: a composed name is a prediction, and with another
    identity at the keyboard it names a branch that never existed - while the one
    that did may still hold work."""
    import _branch
    root = _harness.fixture_root("closephase-landed")
    try:
        git = _fixture_git(root)
        _init_fixture_repo(git)
        git("config", "user.name", "Zed Quill")
        meta = {"developmentBranch": "main",
                "branch": {"template": "{type}/{initials}-{phase}-{slug}"}}
        phase = {"id": "P9", "title": "Nine", "status": "done",
                 "review": {"status": "passed"}, "mergedAt": "2026-01-01T00:00:00Z",
                 "tasks": [{"id": "P9.1", "title": "t", "status": "done"}]}
        mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
        os.makedirs(os.path.dirname(mpath))
        with open(mpath, "w") as fh:
            json.dump({"meta": meta, "phases": [phase]}, fh)
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        real = _branch.phase_answer(meta, phase, "Ann Bee")["branch"]
        git("branch", real)
        lines = []
        code = M.main([mpath, "P9", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("lg1 a phase recording a merge but NO branch is not declared landed and "
              "gone on a COMPOSED name - another identity composes a name that never "
              "existed while the real branch (%s) is still there; it says the name was "
              "composed and asks for --branch: exit %r, %r" % (real, code, text[:200]),
              code == M.E_NO_BASIS and "nothing left to do" not in text
              and "composed" in text and "--branch" in text)
        lines = []
        code = M.main([mpath, "P9", "--project", root, "--branch", "gone/branch"],
                      out=lines.append)
        check("lg2 SECOND DIRECTION: with the branch NAMED (an argument, as a recorded "
              "phase.branch would be) and absent, it is landed and gone, exit 0: %r"
              % ("\n".join(lines)[:160],),
              code == M.E_OK and "landed at" in "\n".join(lines)
              and "is gone" in "\n".join(lines))
    finally:
        _harness.remove_tree(root)


def _fixture_git(root):
    """`git -C root ...` with a fixed identity, returning the CompletedProcess."""
    import subprocess
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def git(*a):
        return subprocess.run(["git", "-C", root] + list(a), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return git


def _init_fixture_repo(git):
    """`git init` on `main`, then a REPO-LOCAL identity.

    The environment `_fixture_git` sets reaches only the fixture's own git calls;
    close-phase runs its merge with the process's environment, and a `--no-ff`
    merge needs a committer. Where git cannot guess one from the host (a CI
    runner, a container) that merge fails, so the identity lives in the repo's
    config, where every git process run inside it finds it."""
    git("init", "-q", "-b", "main")
    git("config", "user.name", "t")
    git("config", "user.email", "t@t")


def _signed_phase(pid, branch):
    return {"id": pid, "title": "One", "status": "in_progress",
            "branch": branch, "baseRef": None, "mergedAt": None,
            "parentBranch": "main" if branch else None,
            "review": {"status": "passed"},
            "tasks": [{"id": pid + ".1", "title": "t", "status": "done"}]}


def _write_plan(root, meta, phases):
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    if not os.path.isdir(os.path.dirname(mpath)):
        os.makedirs(os.path.dirname(mpath))
    with open(mpath, "w") as fh:
        json.dump({"meta": meta, "phases": phases}, fh)
    return mpath


def _has_ref(git, name):
    """Whether the branch `name` resolves in the fixture repository."""
    return git("rev-parse", "--verify", "-q", "refs/heads/%s" % (name,)
               ).returncode == 0


def _main_tree_cases(check):
    """Signed off from the MAIN worktree while it stands on the phase branch.

    Against a real repository, because the defect was in the order two real
    refusals were asked in: the merge lands, and the cleanup then has to hand the
    operator the switch it will not make itself."""
    root = _harness.fixture_root("closephase-maintree")
    try:
        git = _fixture_git(root)
        _init_fixture_repo(git)
        meta = {"developmentBranch": "main"}
        mpath = _write_plan(root, meta, [_signed_phase("P1", "audit/p1-demo")])
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        git("checkout", "-q", "-b", "audit/p1-demo")
        with open(os.path.join(root, "work.txt"), "w") as fh:
            fh.write("work\n")
        git("add", "-A")
        git("commit", "-q", "-m", "work")
        work_sha = git("rev-parse", "HEAD").stdout.decode().strip()
        lines = []
        M.main([mpath, "P1", "--project", root, "--delete-branch", "--dry-run"],
               out=lines.append)
        preview = "\n".join(lines)
        check("mt0 --dry-run previews the landing switch as a step the run WILL take - "
              "`git switch main` - and the branch deletion after it, and prints no "
              "hand-over for a cleanup that needs none: %r" % (preview[-300:],),
              "would run: git switch main" in preview
              and "would run: git update-ref -d refs/heads/audit/p1-demo" in preview
              and "cleanup will need" not in preview
              and "cleanup is not finished" not in preview
              and git("branch", "--show-current").stdout.decode().strip()
              == "audit/p1-demo")
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--delete-branch"],
                      out=lines.append)
        text = "\n".join(lines)
        head = git("branch", "--show-current").stdout.decode().strip()
        landed = git("merge-base", "--is-ancestor", work_sha, "main").returncode == 0
        subject = git("log", "-1", "--format=%s", "main").stdout.decode()
        recorded = git("show", "main:docs/audit/audit-plan.json").stdout.decode()
        check("mt1 close-phase from a CLEAN main worktree standing on the phase "
              "branch, the parent checked out nowhere, lands it and leaves HEAD on the "
              "parent with the stamp committed there and the branch deleted: exit %r, "
              "head %r, subject %r, branch kept %r, %r"
              % (code, head, subject, _has_ref(git, "audit/p1-demo"), text[-400:]),
              code == M.E_OK and landed and head == "main"
              and subject.startswith("chore(audit-state): phase P1 - landed on")
              and "mergedAt" in recorded and not _has_ref(git, "audit/p1-demo")
              and git("status", "--porcelain").stdout.decode().strip() == "")
        check("mt2 ...and never tells the operator to remove the main tree, nor "
              "that a worktree must go first, nor to switch a checkout it already "
              "switched: %r" % (text[-400:],),
              "git worktree remove" not in text and "must go first" not in text
              and "cleanup is not finished" not in text)
    finally:
        _harness.remove_tree(root)
    # A TREE WITH UNCOMMITTED WORK IS SWITCHED ONCE IT STANDS AT THE PARENT'S
    # COMMIT: the landing fast-forwarded the parent to the branch, so the switch
    # moves no file and carries the work over the commit it was made on. The
    # refusal this case used to pin left HEAD on the merged branch under a line
    # saying the phase had landed (`_head_on_target_cases` holds the rest).
    for name, extra in (("keep", ["--keep-branch"]),
                        ("delete", ["--delete-branch"])):
        root = _harness.fixture_root("closephase-maintree-dirty-%s" % (name,))
        try:
            git = _fixture_git(root)
            _init_fixture_repo(git)
            mpath = _write_plan(root, {"developmentBranch": "main"},
                                [_signed_phase("P1", "audit/p1-demo")])
            git("add", "-A")
            git("commit", "-q", "-m", "base")
            git("checkout", "-q", "-b", "audit/p1-demo")
            with open(os.path.join(root, "work.txt"), "w") as fh:
                fh.write("work\n")
            git("add", "-A")
            git("commit", "-q", "-m", "work")
            with open(os.path.join(root, "work.txt"), "w") as fh:
                fh.write("work, then more\n")
            lines = []
            code = M.main([mpath, "P1", "--project", root] + extra, out=lines.append)
            text = "\n".join(lines)
            head = git("branch", "--show-current").stdout.decode().strip()
            # Asked of `main`, which holds the work either way: the branch is gone
            # once the landing deletes it.
            landed = git("cat-file", "-e", "main:work.txt").returncode == 0
            with open(os.path.join(root, "work.txt")) as fh:
                kept = fh.read() == "work, then more\n"
            check("mt3-%s a main worktree with uncommitted work, standing at the "
                  "parent's commit once the branch landed, is switched to the "
                  "parent with the work untouched, and %s: exit %r, head %r, %r"
                  % (name, "the branch kept" if name == "keep"
                     else "the branch deleted", code, head, text[-500:]),
                  code == M.E_OK and landed and head == "main" and kept
                  and "is still on" not in text
                  and _has_ref(git, "audit/p1-demo") == (name == "keep"))
        finally:
            _harness.remove_tree(root)


_RA_ANSWERED = {"answer": "matches", "redFirst": "proved",
                "redFirstBasis": "t.py exit 1", "inheritedTests": "not-asked",
                "inheritedTestsBasis": "the gate runs the whole suite"}


def _review_answer_fixture(name, task_fields):
    """`(root, mpath, git, sha)` - a signed-off P1 on `audit/p1-demo` whose one
    task records the work commit, with `task_fields` laid over it. `{sha}` in a
    string value is replaced with that commit."""
    root = _harness.fixture_root("closephase-%s" % (name,))
    git = _fixture_git(root)
    _init_fixture_repo(git)
    mpath = _write_plan(root, {"developmentBranch": "main"},
                        [_signed_phase("P1", "audit/p1-demo")])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "work.txt")
    git("commit", "-q", "-m", "work")
    sha = git("rev-parse", "HEAD").stdout.decode().strip()
    _set_review_record(mpath, sha, task_fields)
    git("add", "-A")
    git("commit", "-q", "-m", "plan")
    return root, mpath, git, sha


def _set_review_record(mpath, sha, task_fields):
    with open(mpath, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    task = plan["phases"][0]["tasks"][0]
    task["commit"] = sha
    for key, value in task_fields.items():
        task[key] = json.loads(json.dumps(value).replace("{sha}", sha))
    if "phaseReview" in task:
        plan["phases"][0]["review"] = task.pop("phaseReview")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)


def _review_answer_cases(check):
    """`review.perTask: phase` asked at the plugin's own merge: the property
    sign-off asks, read off the record as it stands, so a record changed after
    sign-off is refused here too."""
    answered = dict(_RA_ANSWERED, commit="{sha}")
    cases = (
        ("ra1", "deferred",
         {"reviewPerTask": "phase",
          "intentCheck": {"answer": "deferred", "commit": "{sha}"}}, False),
        ("ra2", "answered", {"reviewPerTask": "phase", "intentCheck": answered},
         True),
        ("ra3", "commit-moved",
         {"reviewPerTask": "phase", "intentCheck": answered,
          "commit": "0000000000000000000000000000000000000000"}, False),
        ("ra4", "answer-moved",
         {"reviewPerTask": "phase",
          "intentCheck": dict(answered,
                              commit="0000000000000000000000000000000000000000")},
         False),
        ("ra5", "fix-relinked",
         {"reviewPerTask": "phase", "fixes": ["P1-R1"],
          "intentCheck": {"answer": "not-asked", "basis": "fix task",
                          "commit": "{sha}"},
          "phaseReview": {"status": "passed", "findings": [
              {"id": "P1-R1", "severity": "low", "file": "work.txt",
               "issue": "i", "resolution": "r", "fixTask": "P1.9"}]}}, False),
        ("ra6", "fix-linked",
         {"reviewPerTask": "phase", "fixes": ["P1-R1"],
          "intentCheck": {"answer": "not-asked", "basis": "fix task",
                          "commit": "{sha}"},
          "phaseReview": {"status": "passed", "findings": [
              {"id": "P1-R1", "severity": "low", "file": "work.txt",
               "issue": "i", "resolution": "r", "fixTask": "P1.1"}]}}, True),
        # The second direction: where G1 is off nothing is asked.
        ("ra7", "always", {"reviewPerTask": "always"}, True),
    )
    labels = {
        "ra1": "a task closed `deferred` whose answers no sign-off wrote is "
               "refused at the merge",
        "ra2": "ALLOW: the same task with its three answers bound to its commit "
               "merges",
        "ra3": "a task whose `commit` was changed by hand after sign-off is "
               "refused - the property reads the record, not which verbs ran",
        "ra4": "...and so is one whose `intentCheck.commit` was",
        "ra5": "a fix task closed not-asked whose finding was pointed at another "
               "task is refused",
        "ra6": "ALLOW: the same fix task, its finding still naming it, merges",
        "ra7": "ALLOW: a task whose key reads `always` merges with no phase "
               "answers - a merge refusing every task would fail here",
    }
    for cid, name, fields, lands in cases:
        root = None
        try:
            root, mpath, git, _sha = _review_answer_fixture(name, fields)
            code, text = _close(mpath, root)
            ok = (code == 0 and _landed(git)) if lands else (
                code == 1 and not _landed(git) and "review.perTask" in text
                and "P1.1" in text)
            check("%s %s: exit %r, %r" % (cid, labels[cid], code, text[-240:]), ok)
        finally:
            if root:
                _harness.remove_tree(root)


def _post_verdict_remedy_cases(check):
    """The remedy a `review.perTask: phase` refusal prints names a step that is
    open: over a recorded verdict neither filing a phase return nor signing off
    again is - both verbs refuse a signed-off phase."""
    for cid, fields, signed, label in (
            ("ra16", {"reviewPerTask": "phase",
                      "intentCheck": dict(_RA_ANSWERED, commit="{sha}"),
                      "commit": "0000000000000000000000000000000000000000"},
             True,
             "a copy carrying a verdict, its task's commit changed after it, is "
             "refused with a way out that exists - restoring the record, or the "
             "branch left unmerged and the work reported - and never with "
             "filing and signing off again"),
            ("ra17", {"reviewPerTask": "phase",
                      "intentCheck": {"answer": "deferred", "commit": "{sha}"},
                      "phaseReview": {}}, False,
             "THE TWIN: with no verdict on the copy, the same refusal keeps "
             "the remedy of filing the phase review and signing off - a remedy "
             "switched for every refusal would fail here")):
        root = None
        try:
            root, mpath, git, _sha = _review_answer_fixture(cid, fields)
            code, text = _close(mpath, root)
            if signed:
                ok = (code == 1 and not _landed(git) and "review.perTask" in text
                      and "not re-decided" in text and "/audit:bug add" in text
                      and "sign off again" not in text)
            else:
                ok = (code == 1 and not _landed(git)
                      and "file it and sign off again" in text
                      and "not re-decided" not in text)
            check("%s %s: exit %r, %r" % (cid, label, code, text[-420:]), ok)
        finally:
            if root:
                _harness.remove_tree(root)


def _review_answer_parent_cases(check):
    """The landing asked FROM THE PARENT'S CHECKOUT, which is where it is usually
    run: the parent's copy of the plan still shows the phase as it was at the fork
    - no task records a commit - so a property read off that copy alone asks
    nothing. The copy the merge brings in is the branch tip's, and it is asked
    too."""
    answered = dict(_RA_ANSWERED, commit="{sha}")
    cases = (
        ("ra8", "parent-deferred",
         {"reviewPerTask": "phase",
          "intentCheck": {"answer": "deferred", "commit": "{sha}"}}, False,
         "a task closed `deferred` on the branch alone is refused at the merge "
         "run from the parent's checkout, whose copy records no commit"),
        ("ra9", "parent-answered",
         {"reviewPerTask": "phase", "intentCheck": answered}, True,
         "ALLOW: the same landing with the answers bound to the commit on the "
         "branch merges from the parent's checkout - a refusal of every "
         "parent-side landing would fail here"),
    )
    for cid, name, fields, lands, label in cases:
        root = None
        try:
            root, mpath, git, sha = _review_answer_fixture(name, fields)
            git("checkout", "-q", "main")
            code, text = _close(mpath, root)
            merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
            ok = (code == 0 and merged) if lands else (
                code == 1 and not merged and "review.perTask" in text
                and "P1.1" in text and "audit/p1-demo" in text)
            check("%s %s: exit %r, %r" % (cid, label, code, text[-300:]), ok)
        finally:
            if root:
                _harness.remove_tree(root)


def _human_answer_fixture(name, intent, signed, raw=None):
    """`(root, mpath, git, sha)` - P1 on `audit/p1-demo`, its one task closed
    under `review.perTask: always`, and a phase return filed and committed on
    the branch whose phase intent answers `intent` (`raw` is the file's bytes
    instead, for one that will not parse). `signed` keeps the sign-off verdict
    on the plan; without it the phase records none."""
    import _filed_returns as _fr
    root = _harness.fixture_root("closephase-human-%s" % (name,))
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    if not signed:
        phase.pop("review")
    mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
    # The config's key too, so the parent's copy - whose task records no key
    # - reads `always` rather than a default, and only a filed return can ask.
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json",
                   "review": {"perTask": "always"}}, fh)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "work.txt")
    git("commit", "-q", "-m", "work")
    sha = git("rev-parse", "HEAD").stdout.decode().strip()
    _set_review_record(mpath, sha, {"reviewPerTask": "always"})
    rel = _fr.phase_return_rel("P1", sha)
    path = os.path.join(root, "docs", "audit", "evidence", *rel.split("/"))
    os.makedirs(os.path.dirname(path))
    body = {"findings": [], "verdict": "clean", "tasks": [],
            "intent": {"answer": intent, "note": "the phase as asked"}}
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(raw if raw is not None else json.dumps(body))
    git("add", "-A")
    git("commit", "-q", "-m", "plan and review")
    return root, mpath, git, sha


def _human_answer_landing_cases(check):
    """Under every review key, a filed phase return holding an answer only a
    human settles lands only beside a sign-off verdict: the verb that writes
    one refuses while such an answer is unsettled, so the verdict is the
    evidence a human was asked. Under `always` nothing else asked for it."""
    cases = (
        ("hl1", "diverges", True, False, None, False,
         "an `always` phase whose filed review answers the phase intent "
         "`diverges`, with no sign-off verdict, is refused and merges nothing"),
        ("hl2", "diverges", True, True, None, True,
         "ALLOW: the same phase, signed off - the verb settled the answer - "
         "lands"),
        ("hl3", "matches", True, False, None, True,
         "ALLOW: an `always` phase whose filed review holds no answer for a "
         "human lands with no verdict, as before - a landing refusing every "
         "unsigned `always` phase would fail here"),
        ("hl4", "cannot-tell", False, False, None, False,
         "run from the parent's checkout, where the return is committed on the "
         "branch alone, the tip's return is read and the landing refused"),
        ("hl5", "matches", True, False, "{not json", False,
         "a filed return that will not parse could hold such an answer, and "
         "is refused the same way, never read as none filed"),
    )
    for cid, intent, on_branch, signed, raw, lands, label in cases:
        root = None
        try:
            root, mpath, git, sha = _human_answer_fixture(cid, intent, signed,
                                                          raw)
            if not on_branch:
                git("checkout", "-q", "main")
            code, text = _close(mpath, root)
            merged = git("merge-base", "--is-ancestor", sha,
                         "main").returncode == 0
            ok = (code == 0 and merged) if lands else (
                code == 1 and not merged and "only a human settles" in text
                and "sign-off verdict" in text and "review.perTask" not in text
                and ((intent in text) if raw is None else "cannot be read" in text))
            check("%s %s: exit %r, %r" % (cid, label, code, text[-360:]), ok)
        finally:
            if root:
                _harness.remove_tree(root)


# --- what a recorded verdict could have read ------------------------------------
# Plan state has three copies - the parent's checkout, the worktree holding the
# branch, the branch tip - and a phase return can sit in any of their evidence
# directories. The verdict settles only the returns its own checkout's sign-off
# read, so each place a return can sit is pinned against each place a verdict
# can sit, through real git and the real filing verb.
_REACH_BODY = {"findings": [], "preExisting": [], "verdict": "clean",
               "tasks": [], "intent": {"answer": "diverges", "missing": [],
                                       "note": "the phase missed its outcome"}}


# The plan these fixtures write is one the filing verb may write into: a
# reviewer's return is recorded in the plan's shard now, through the plan's
# own validated write, so the plan must carry the version that write asks for.
_REACH_META = {"version": 2, "developmentBranch": "main"}


def _reach_fixture(name, shared=False, versioned=True, outside=False):
    """`(root, wt, mpath, wpath, git, wgit, sha)` - P1 forked onto
    `audit/p1-demo` in a linked worktree `wt`, its one task closed under
    `review.perTask: always` there and committed; no verdict yet anywhere.
    `shared` points `evidence.dir` at one directory outside both checkouts.
    Not `versioned`: the plan directory is excluded, so git carries no copy
    of it and each checkout's file on disk is its own record. `outside`
    stores the plan in a directory beside the repository - one file both
    checkouts read, `mpath` and `wpath` alike - with `evidence.dir` inside
    the repository, so each checkout keeps its own evidence."""
    root = _harness.fixture_root("closephase-reach-%s" % (name,))
    git = _fixture_git(root)
    _init_fixture_repo(git)
    config = {"manifestPath": "docs/audit/audit-plan.json",
              "review": {"perTask": "always"}}
    if shared:
        config["evidence"] = {"dir": root + "-ev"}
    if outside:
        phase = _signed_phase("P1", "audit/p1-demo")
        phase.pop("review")
        mpath = _write_plan(root + "-plan", _REACH_META,
                            [phase])
        config = dict(config, manifestPath=mpath,
                      evidence={"dir": "docs/audit/evidence"})
        os.makedirs(os.path.join(root, ".claude"))
        with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
            json.dump(config, fh)
        with open(os.path.join(root, "seed.txt"), "w") as fh:
            fh.write("seed\n")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        wt = root + "-wt"
        git("worktree", "add", "-q", "-b", "audit/p1-demo", wt)
        wgit = _fixture_git(wt)
        with open(os.path.join(wt, "work.txt"), "w") as fh:
            fh.write("work\n")
        wgit("add", "-A")
        wgit("commit", "-q", "-m", "work")
        sha = wgit("rev-parse", "HEAD").stdout.decode().strip()
        return root, wt, mpath, mpath, git, wgit, sha
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump(config, fh)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase.pop("review")
    if not versioned:
        with open(os.path.join(root, ".git", "info", "exclude"), "a") as fh:
            fh.write("docs/\n")
    mpath = _write_plan(root, _REACH_META, [phase])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    wt = root + "-wt"
    git("worktree", "add", "-q", "-b", "audit/p1-demo", wt)
    wgit = _fixture_git(wt)
    wpath = os.path.join(wt, "docs", "audit", "audit-plan.json")
    if not versioned:
        os.makedirs(os.path.dirname(wpath))
        shutil.copyfile(mpath, wpath)
    with open(os.path.join(wt, "work.txt"), "w") as fh:
        fh.write("work\n")
    wgit("add", "-A")
    wgit("commit", "-q", "-m", "work")
    sha = wgit("rev-parse", "HEAD").stdout.decode().strip()
    return root, wt, mpath, wpath, git, wgit, sha


def _reach_sign(wpath, wgit, commit):
    """The sign-off verdict written onto the worktree's copy, committed on the
    branch when `commit`."""
    with open(wpath, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    plan["phases"][0]["review"] = {"status": "passed"}
    with open(wpath, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    if commit:
        wgit("add", "-A")
        wgit("commit", "-q", "-m", "sign-off")


def _reach_put(tree, sha, body=None, shared_dir=None):
    """A phase return for P1 at `sha` written into `tree`'s evidence directory
    (or `shared_dir`), as the filing verb lays it out; its rel."""
    import _filed_returns as _fr
    rel = _fr.phase_return_rel("P1", sha)
    base = shared_dir or os.path.join(tree, "docs", "audit", "evidence")
    path = os.path.join(base, *rel.split("/"))
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body if body is not None else _REACH_BODY, fh)
    return rel


def _reach_file(tree, mpath, sha, body=None):
    """`(exit, text)` of the real filing verb run in `tree` against its own
    copy of the plan, as an operator in that checkout runs it."""
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")
    done = subprocess.run(
        [sys.executable, _loader.script_path("audit-task.py"), "file-return",
         "P1", "--role", "reviewer", mpath, "--project-dir", tree, "--head", sha],
        cwd=tree, env=env, input=json.dumps(body if body is not None
                                            else _REACH_BODY),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _reach_settle(tree, keys, body=None, by_name_only=False):
    """The driver's settlement on P1's sign-off record in the plan `tree`
    reads - its own copy, else the one its config names outside it - naming
    `keys` - phase keys - as answers a human settled, each bound to the
    signature of the return holding `body` (the shared body by default) under
    its name, as the triage's accept records it; `by_name_only` writes the
    record of a driver older than the signatures."""
    import _filed_returns as _fr
    path = os.path.join(tree, "docs", "audit", "audit-plan.json")
    if not os.path.isfile(path):
        with open(os.path.join(tree, ".claude", "audit.config.json"),
                  encoding="utf-8") as fh:
            path = json.load(fh)["manifestPath"]
    held = body if body is not None else _REACH_BODY
    answers = [a for key in keys for a in _fr.needs_human(
        [(key.rsplit("#", 1)[0], json.loads(json.dumps(held)), "")])
        if a["key"] == key]
    block = _fr.settlement_after({}, answers, "the owner: it stands")
    block["keys"] = list(keys)
    if by_name_only:
        block.pop(_fr.SIGNATURES_FIELD, None)
    with open(path, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    phase = [p for p in plan["phases"] if p.get("id") == "P1"][0]
    drive = phase.setdefault(_fr.DRIVE_KEY, {})
    drive[_fr.SIGNOFF_FIELD] = dict(drive.get(_fr.SIGNOFF_FIELD) or {},
                                    **{_fr.SETTLED_FIELD: block})
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)


def _reach_settle_parent(root, keys):
    """`_reach_settle` in the parent's checkout: the settlement on the sign-off
    record of the plan the parent reads."""
    _reach_settle(root, keys)


def _reach_outcome(git, sha, code, text, lands):
    """Whether one landing ended as the case says: merged with exit 0, or
    refused with nothing merged and the human answer named."""
    merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
    if lands:
        return code == 0 and merged
    return (code == 1 and not merged and "only a human settles" in text
            and "intent diverges" in text)


def _reach_commit(git):
    """Commit what the parent's checkout holds on `main`: an uncommitted file
    there refuses any landing on its own, which is not the refusal asked of."""
    git("add", "-A")
    git("commit", "-q", "-m", "parent-side return")


# A shared `evidence.dir` outside the repository is a ledger no tip carries, so
# the gate verdict refuses it unread; the landing over that is journaled and is
# what lets the question of the returns be asked at all.
_REACH_OVERRIDE = ("--override-verdict", "the ledger lives outside the repository")


def _reach_close(mpath, root, *extra):
    """`(exit, text)` of a landing that merges with a merge commit - the parent
    may hold a commit of its own since the fork."""
    return _close(mpath, root, "--no-ff", *extra)


def _verdict_reach_cases(check):
    """The reviewer's sequence first - sign-off on the branch in its worktree,
    then a `diverges` return filed from the parent's checkout, then the merge
    from there - and then every other placement a landing can meet."""
    roots = []

    def fixture(name, **kw):
        made = _reach_fixture(name, **kw)
        roots.append(made[0])
        return made

    try:
        root, wt, mpath, wpath, git, wgit, sha = fixture("parent-after")
        _reach_sign(wpath, wgit, commit=True)
        filed = _reach_file(root, mpath, sha)
        _reach_commit(git)
        code, text = _reach_close(mpath, root)
        check("vr1 THE REVIEWER'S SEQUENCE: signed off on the branch in its "
              "worktree, then a `diverges` phase return filed from the parent's "
              "checkout - which the filing verb accepts there, its copy showing "
              "the phase as at the fork - then close-phase from the parent: "
              "refused, nothing merged, and the remedy names a way out that is "
              "open after a verdict: file %r, exit %r, %r"
              % (filed, code, text[-420:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text
              and "sign off again" not in text and "Sign the phase off" not in text
              and "/audit:bug add" in text)

        root, wt, mpath, wpath, git, wgit, sha = fixture("worktree-before")
        filed = _reach_file(wt, wpath, sha)
        _reach_sign(wpath, wgit, commit=True)
        code, text = _reach_close(mpath, root)
        check("vr2 THE TWIN: the same `diverges` return filed before the verdict, "
              "in the worktree whose sign-off read it, lands from the parent's "
              "checkout - a refusal of every return after a verdict would stop "
              "here: file %r, exit %r, %r" % (filed[0], code, text[-300:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("parent-before")
        _reach_put(root, sha)
        _reach_commit(git)
        _reach_sign(wpath, wgit, commit=True)
        code, text = _reach_close(mpath, root)
        check("vr3 a return in the parent's evidence alone, written BEFORE the "
              "verdict, is refused the same way: the sign-off in the worktree "
              "read its own evidence, so what settles a return is where it sits, "
              "never when: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, False))

        root, wt, mpath, wpath, git, wgit, sha = fixture("tip-only")
        _reach_put(wt, sha)
        _reach_sign(wpath, wgit, commit=True)
        git("worktree", "remove", "--force", wt)
        code, text = _reach_close(mpath, root)
        check("vr4 ALLOW: a return committed at the tip beside the verdict, the "
              "worktree gone, lands - the tip is a copy the verdict read: "
              "exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("parent-no-wt")
        _reach_sign(wpath, wgit, commit=True)
        git("worktree", "remove", "--force", wt)
        _reach_put(root, sha)
        _reach_commit(git)
        code, text = _reach_close(mpath, root)
        check("vr5 ...and with the worktree gone, a return in the parent's "
              "evidence alone is still refused under the tip's verdict: "
              "exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, False))

        root, wt, mpath, wpath, git, wgit, sha = fixture("both-same")
        _reach_put(wt, sha)
        _reach_put(root, sha)
        _reach_commit(git)
        _reach_sign(wpath, wgit, commit=True)
        code, text = _reach_close(mpath, root)
        check("vr6 ALLOW: the parent holding a byte-for-byte copy of a return "
              "the worktree holds lands - the copy the verdict read is the same "
              "answer: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("both-same-wt")
        _reach_sign(wpath, wgit, commit=True)
        _reach_put(wt, sha)
        _reach_put(root, sha)
        _reach_commit(git)
        code, text = _reach_close(mpath, root)
        check("vr6b ALLOW: ...and so does one whose twin the worktree holds "
              "uncommitted, the tip holding none - the worktree's evidence is "
              "what the sign-off there read, so a landing crediting the tip "
              "alone would refuse here: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("both-differ")
        _reach_put(wt, sha, dict(_REACH_BODY, intent={
            "answer": "matches", "missing": [], "note": "as asked"}))
        _reach_put(root, sha)
        _reach_commit(git)
        _reach_sign(wpath, wgit, commit=True)
        code, text = _reach_close(mpath, root)
        check("vr7 a return in the parent under the name the worktree's carries, "
              "answering differently, is refused - a name read in one place is "
              "not the answer held in another: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, False))

        root, wt, mpath, wpath, git, wgit, sha = fixture("verdict-uncommitted")
        _reach_put(wt, sha)
        _reach_sign(wpath, wgit, commit=False)
        code, text = _reach_close(mpath, root)
        check("vr8 a verdict in the worktree's copy, uncommitted, does not reach "
              "the tip: refused, and the remedy says to commit the plan on the "
              "branch - never to sign off again, which the verb refuses over a "
              "verdict on record: exit %r, %r" % (code, text[-360:]),
              code == 1 and not _landed(git) and "Commit the plan" in text
              and "Sign the phase off" not in text)
        wgit("add", "-A")
        wgit("commit", "-q", "-m", "sign-off")
        code, text = _reach_close(mpath, root)
        check("vr8b ...and once that verdict is committed, the same landing "
              "lands: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("unsigned")
        _reach_put(wt, sha)
        code, text = _reach_close(mpath, root)
        check("vr8c THE TWIN: with no verdict on any copy the same refusal says "
              "to sign the phase off - a remedy saying to commit a verdict that "
              "is nowhere would fail here: exit %r, %r" % (code, text[-300:]),
              code == 1 and not _landed(git)
              and "Sign the phase off on audit/p1-demo" in text
              and "Commit the plan" not in text)

        root, wt, mpath, wpath, git, wgit, sha = fixture("shared-after",
                                                          shared=True)
        _reach_sign(wpath, wgit, commit=True)
        filed = _reach_file(root, mpath, sha)
        code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
        check("vr9 a shared `evidence.dir` outside both checkouts: the return "
              "filed from the parent after the verdict sits in the directory the "
              "worktree reads too, so its place says nothing - with no "
              "settlement naming it, refused: file %r, exit %r, %r"
              % (filed[0], code, text[-360:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, False))

        root, wt, mpath, wpath, git, wgit, sha = fixture("shared-settled",
                                                          shared=True)
        rel = _reach_put(None, sha, shared_dir=root + "-ev")
        _reach_settle(wt, [rel + "#phase"])
        _reach_sign(wpath, wgit, commit=True)
        code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
        check("vr10 THE TWIN: the same shared directory, its return settled by a "
              "human in the worktree's settlement record - which the sign-off "
              "verb requires before it writes a verdict over such an answer - "
              "lands: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))
        with open(mpath, "r", encoding="utf-8") as fh:
            landed = [p for p in json.load(fh)["phases"]
                      if p.get("id") == "P1"][0]
        dirty = git("status", "--porcelain", "--", "docs").stdout.decode()
        check("vr10s ...and the stamp spends the sign-off record the merge "
              "brought in - the settlement the landing read included - in the "
              "commit that stamps it, so no later sign-off cycle starts from "
              "it and the plan holds nothing uncommitted: %r"
              % ((landed.get("drive"), landed.get("mergedAt"), dirty),),
              bool(landed.get("mergedAt"))
              and "signOff" not in (landed.get("drive") or {}) and dirty == "")

        root, wt, mpath, wpath, git, wgit, sha = fixture("unversioned-parent",
                                                          versioned=False)
        _reach_put(root, sha)
        _reach_sign(wpath, wgit, commit=False)
        code, text = _reach_close(mpath, root)
        check("vr11 a plan git never versions, the verdict on the worktree's "
              "own copy: a return in the parent's evidence alone is refused - "
              "that sign-off read the worktree's: exit %r, %r"
              % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, False))

        root, wt, mpath, wpath, git, wgit, sha = fixture("unversioned-wt",
                                                          versioned=False)
        _reach_put(wt, sha)
        _reach_sign(wpath, wgit, commit=False)
        code, text = _reach_close(mpath, root)
        check("vr12 ALLOW: ...and the same return in the worktree's evidence "
              "lands: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("unversioned-own",
                                                          versioned=False)
        os.remove(wpath)
        _reach_put(root, sha)
        _reach_sign(mpath, git, commit=False)
        code, text = _reach_close(mpath, root)
        check("vr13 ALLOW: a plan git never versions, the worktree holding no "
              "copy of it, the verdict on the parent's own copy: a return in "
              "the parent's evidence is what that sign-off read, and lands: "
              "exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("unversioned-own-wt",
                                                          versioned=False)
        os.remove(wpath)
        _reach_put(wt, sha)
        _reach_sign(mpath, git, commit=False)
        code, text = _reach_close(mpath, root)
        check("vr14 ...and the same verdict with the return only in the "
              "worktree's evidence, which that sign-off never read, is refused: "
              "exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text)

        _verdict_reach_layout_cases(check, fixture)
    finally:
        for root in roots:
            for path in (root, root + "-wt", root + "-ev", root + "-plan",
                         root + "-main"):
                if os.path.isdir(path):
                    _harness.remove_tree(path)


def _verdict_reach_layout_cases(check, fixture):
    """The layouts where the copy of the plan cannot say which checkout
    signed - one plan file outside the repository that both checkouts read -
    and the verdict-and-return cells the main table leaves to name."""
    root, wt, mpath, wpath, git, wgit, sha = fixture("outside-parent",
                                                      outside=True)
    _reach_put(root, sha)
    _reach_commit(git)
    _reach_sign(mpath, wgit, commit=False)
    code, text = _reach_close(mpath, root)
    check("vr15 a plan outside the repository, one file both checkouts read, "
          "its evidence inside: a `diverges` return in the parent's evidence, "
          "then a verdict written on that shared file - by the worktree, whose "
          "sign-off never read the parent's - is refused, with no settlement "
          "anywhere naming it: the file cannot say which checkout signed, so "
          "the parent's evidence is never assumed read: exit %r, %r"
          % (code, text[-360:]),
          _reach_outcome(git, sha, code, text, False)
          and "could not have read" in text)

    root, wt, mpath, wpath, git, wgit, sha = fixture("outside-wt-settled",
                                                      outside=True)
    rel = _reach_put(wt, sha)
    _reach_settle(wt, [rel + "#phase"])
    _reach_sign(mpath, wgit, commit=False)
    code, text = _reach_close(mpath, root)
    check("vr16 THE TWIN: the same layout, the return in the worktree's "
          "evidence and settled in the worktree's settlement record - which "
          "the sign-off verb there requires before its verdict - lands; a "
          "landing that assumed the parent signed refuses it: exit %r, %r"
          % (code, text[-300:]),
          _reach_outcome(git, sha, code, text, True))

    root, wt, mpath, wpath, git, wgit, sha = fixture("outside-parent-settled",
                                                      outside=True)
    rel = _reach_put(root, sha)
    _reach_commit(git)
    _reach_settle_parent(root, [rel + "#phase"])
    _reach_sign(mpath, wgit, commit=False)
    code, text = _reach_close(mpath, root)
    check("vr16b ALLOW: ...and a return in the parent's evidence settled in "
          "the parent's own record lands too - either checkout may have "
          "signed, so either one's settlement is a human's word; a landing "
          "reading the worktree's record alone refuses it: exit %r, %r"
          % (code, text[-300:]),
          _reach_outcome(git, sha, code, text, True))

    # THE SAME, THE REVIEW RECORDED BY THE REAL VERB FROM THE WORKTREE: it sits
    # in the one plan file, not in either checkout's evidence, so it is every
    # checkout's - the settlement where it was filed is a human's word on it.
    import _filed_returns as _fr
    for cid, where in (("vr16r", "wt"), ("vr16rb", "root")):
        root, wt, mpath, wpath, git, wgit, sha = fixture(
            "outside-record-%s" % (where,), outside=True)
        filed = _reach_file(wt, wpath, sha)
        key = [_fr.phase_return_rel("P1", sha) + "#phase"]
        if where == "wt":
            _reach_settle(wt, key)
        else:
            _reach_settle_parent(root, key)
        _reach_sign(mpath, wgit, commit=False)
        code, text = _reach_close(mpath, root)
        check("%s a plan outside the repository and a `diverges` review the "
              "real verb recorded in it from the worktree, settled in the %s's "
              "record: it lands - the record is in the one file every checkout "
              "reads, never in the parent's evidence, so any checkout's "
              "settlement settles it: file %r, exit %r, %r"
              % (cid, "worktree" if where == "wt" else "parent", filed[0], code,
                 text[-360:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, True))

    root, wt, mpath, wpath, git, wgit, sha = fixture("outside-record-unsettled",
                                                      outside=True)
    filed = _reach_file(wt, wpath, sha)
    _reach_sign(mpath, wgit, commit=False)
    code, text = _reach_close(mpath, root)
    check("vr16rc THE TWIN: ...and with no settlement anywhere it is refused, "
          "the remedy true for a record - settle it, never move it out of an "
          "evidence directory it does not sit in: file %r, exit %r, %r"
          % (filed[0], code, text[-500:]),
          filed[0] == 0 and _reach_outcome(git, sha, code, text, False)
          and "recorded in the plan at" in text
          and "move it out of" not in text
          # the remedy is the accept answer that records the settlement in the
          # plan, and no longer reads a driver's state file
          and "--answer accept" in text
          and "drive.signOff.answersAccepted" in text
          and "state file" not in text and "state-file" not in text)

    # An unreadable handed-in plan is a problem entry, never nothing settled.
    bad = tempfile.mkdtemp()
    try:
        broken = os.path.join(bad, "audit-plan.json")
        with open(broken, "w", encoding="utf-8") as fh:
            fh.write("{ not json")
        found = M._settlements_in(bad, broken, [bad], "P1")
        check("vr16rd an unreadable handed-in plan yields one settlement "
              "entry carrying a problem, not an empty one: %r" % (found,),
              len(found) == 1 and bool(found[0].get("problem"))
              and "could not be read" in found[0]["problem"]
              and found[0]["keys"] == set())
    finally:
        shutil.rmtree(bad, ignore_errors=True)

    root, wt, mpath, wpath, git, wgit, sha = fixture("parent-signed-versioned")
    _reach_put(wt, sha)
    _reach_sign(mpath, git, commit=False)
    _reach_commit(git)
    code, text = _reach_close(mpath, root)
    check("vr20 a versioned plan whose verdict sits only on the parent's "
          "copy - signed off in the parent while the branch stands in a "
          "linked worktree - is refused, the remedy being to sign the phase "
          "off on the branch: exit %r, %r" % (code, text[-300:]),
          code == 1 and not _landed(git)
          and "Sign the phase off on audit/p1-demo" in text
          and "Commit the plan" not in text)

    root, wt, mpath, wpath, git, wgit, sha = fixture("unsigned-parent-only")
    _reach_put(root, sha)
    _reach_commit(git)
    code, text = _reach_close(mpath, root)
    check("vr21 no verdict anywhere, a separate worktree, the return only in "
          "the parent's evidence: refused, the remedy to sign the phase off: "
          "exit %r, %r" % (code, text[-300:]),
          _reach_outcome(git, sha, code, text, False)
          and "Sign the phase off on audit/p1-demo" in text)

    root, wt, mpath, wpath, git, wgit, sha = fixture("shared-parent-verdict",
                                                      shared=True,
                                                      versioned=False)
    os.remove(wpath)
    _reach_put(None, sha, shared_dir=root + "-ev")
    _reach_sign(mpath, git, commit=False)
    code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
    check("vr23 a shared `evidence.dir`, the verdict on the parent's own copy "
          "of a plan git never versions: the shared directory says nothing of "
          "which checkout filed its return, so with no settlement naming it "
          "the landing is refused: exit %r, %r" % (code, text[-360:]),
          _reach_outcome(git, sha, code, text, False))

    root, wt, mpath, wpath, git, wgit, sha = fixture("shared-parent-settled",
                                                      shared=True,
                                                      versioned=False)
    os.remove(wpath)
    rel = _reach_put(None, sha, shared_dir=root + "-ev")
    _reach_settle_parent(root, [rel + "#phase"])
    _reach_sign(mpath, git, commit=False)
    code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
    check("vr23b THE TWIN: ...and the same return settled in the parent's own "
          "record, the signing checkout's, lands: exit %r, %r"
          % (code, text[-300:]),
          _reach_outcome(git, sha, code, text, True))

    # A REVIEW IS A RECORD IN THE PLAN OF THE CHECKOUT THAT FILED IT NOW, not a
    # file in the shared directory: a landing reading each evidence directory
    # once - the worktree collapsed into the parent's entry - read the shared
    # directory and never the worktree's plan, and merged over this answer.
    root, wt, mpath, wpath, git, wgit, sha = fixture("shared-record-worktree",
                                                      shared=True,
                                                      versioned=False)
    filed = _reach_file(wt, wpath, sha)
    with open(wpath, "r", encoding="utf-8") as fh:
        held = (json.load(fh)["phases"][0].get("reviewerRecords") or [])
    _reach_sign(mpath, git, commit=False)
    code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
    check("vr23r a shared `evidence.dir` and the `diverges` review recorded by "
          "the real verb in the WORKTREE's own plan copy, the verdict on the "
          "parent's: the worktree's records are read though its evidence "
          "directory is the parent's, and with no settlement naming it the "
          "landing is refused: file %r, records %r, exit %r, %r"
          % (filed[0], len(held), code, text[-360:]),
          filed[0] == 0 and len(held) == 1
          and _reach_outcome(git, sha, code, text, False))

    root, wt, mpath, wpath, git, wgit, sha = fixture("shared-record-settled",
                                                      shared=True,
                                                      versioned=False)
    filed = _reach_file(wt, wpath, sha)
    import _filed_returns as _fr
    # Signed where the review was recorded - the worktree holding the
    # branch, whose copy on disk is the record - and settled there.
    _reach_settle(wt, [_fr.phase_return_rel("P1", sha) + "#phase"])
    with open(os.path.join(root, ".git", "info", "exclude"), "a") as fh:
        fh.write(".claude/state/\n")
    _reach_sign(wpath, wgit, commit=False)
    code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
    check("vr23rb THE TWIN: ...and the same recorded review, signed and "
          "settled in the worktree that recorded it, lands - a reading that "
          "refused every record in a checkout sharing the directory would stop "
          "here: file %r, exit %r, %r" % (filed[0], code, text[-300:]),
          filed[0] == 0 and _reach_outcome(git, sha, code, text, True))

    root, wt, mpath, wpath, git, wgit, sha = fixture("shared-copy-broken",
                                                      shared=True,
                                                      versioned=False)
    with open(wpath, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    _reach_sign(mpath, git, commit=False)
    code, text = _reach_close(mpath, root, *_REACH_OVERRIDE)
    check("vr23c a worktree's plan copy that will not parse is a problem the "
          "landing names - never read as a copy recording no review: exit %r, "
          "%r" % (code, text[-360:]),
          code != 0 and not _landed(git) and "could not be read" in text)


def _same_root(name):
    """`(root, git, mpath, sha)` - P1 on `audit/p1-demo` in the repository's
    own checkout, its work committed; no verdict and no return yet. The config
    is committed on `main` before the fork, so every checkout of either branch
    reads it."""
    root = _harness.fixture_root("closephase-same-%s" % (name,))
    git = _fixture_git(root)
    _init_fixture_repo(git)
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": "docs/audit/audit-plan.json",
                   "review": {"perTask": "always"}}, fh)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase.pop("review")
    mpath = _write_plan(root, _REACH_META, [phase])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    return root, git, mpath, git("rev-parse", "HEAD").stdout.decode().strip()


def _fail_closed_verdict_cases(check):
    """`verdict_returns` answers "late" for every return the tip commits when it
    cannot establish what the verdict's commit held - the verdict naming no
    commit, git refusing the merge listing, a merged side git will not list -
    and names the reason. Each is driven by one real or faked git answer, and
    the twin where all of it is readable names the commit and counts nothing
    late, so a branch that always answered "late" would stop here."""
    import _filed_returns as _fr
    root, git, mpath, sha = _same_root("fail-closed")
    try:
        rel = _reach_put(root, sha)
        entry = (rel, json.loads(json.dumps(_REACH_BODY)), "")
        places = {"tip": [entry], "branch": "audit/p1-demo",
                  "returnsRel": posixpath_dir(rel)}
        real_text, real_ref = M._git_text, _fr.ref_phase_returns

        def refuse(verb):
            def text(git_root, args):
                if args and args[0] == verb:
                    return 128, ""
                return real_text(git_root, args)
            return text

        def ask():
            return M.verdict_returns(root, mpath, places, "P1")

        got = ask()
        check("fc1 A VERDICT THE TIP HOLDS ON NO COMMIT: with the verdict never "
              "committed on the branch, no commit can be named, every return "
              "the tip commits is late and the reason says so: %r"
              % (got.get("signedWhy"),),
              got["late"] == [entry] and got["signedAt"] is None
              and "no commit on audit/p1-demo" in got["signedWhy"]
              and got["signedWhy"] in M._late_words(got))
        _reach_sign(mpath, git, commit=True)
        got = ask()
        check("fc1b THE TWIN: the verdict committed names its commit and no "
              "return is late: %r" % (got,),
              got["late"] == [] and got["signedAt"] == git(
                  "rev-parse", "HEAD").stdout.decode().strip()
              and got["signedWhy"] == "")
        try:
            M._git_text = refuse("log")
            got = ask()
        finally:
            M._git_text = real_text
        check("fc2 GIT WILL NOT LIST THE COMMITS THAT TOUCHED THE PLAN: late, "
              "naming the listing: %r" % (got.get("signedWhy"),),
              got["late"] == [entry] and got["signedAt"] is None
              and "would not list the commits on audit/p1-demo"
              in got["signedWhy"])
        try:
            M._git_text = refuse("rev-list")
            got = ask()
        finally:
            M._git_text = real_text
        check("fc3 REV-LIST FAILING: late, naming the merges git would not "
              "list: %r" % (got.get("signedWhy"),),
              got["late"] == [entry] and got["signedAt"] is None
              and "would not list the merges into audit/p1-demo"
              in got["signedWhy"])
        name = "%s:%s" % (places["branch"], places["returnsRel"])

        def unread(git_root, ref, rel_, phase_id, commit=None):
            return [(name, None, "git would not list %s at %s"
                     % (rel_, commit[:12]))]
        try:
            _fr.ref_phase_returns = unread
            got = ask()
        finally:
            _fr.ref_phase_returns = real_ref
        check("fc4 A COMMIT WHOSE RETURNS GIT WILL NOT LIST: late, with git's "
              "own sentence as the reason: %r" % (got.get("signedWhy"),),
              got["late"] == [entry] and got["signedAt"] is None
              and "git would not list" in got["signedWhy"]
              and "merges" not in got["signedWhy"])
    finally:
        M._git_text = real_text
        _fr.ref_phase_returns = real_ref
        _harness.remove_tree(root)


def posixpath_dir(rel):
    return rel.rsplit("/", 1)[0]


def _same_checkout_reach_cases(check):
    """THE LANDING RUN FROM THE BRANCH'S OWN CHECKOUT. There the project's
    evidence is the branch's, so a return filed where the target branch is
    checked out - and committed there - sits in no place the branch's
    checkout reads: the target's committed tree and the worktree holding it
    are read as well."""
    made = []
    try:
        root, git, mpath, sha = _same_root("target-after")
        made.append(root)
        _reach_sign(mpath, git, commit=True)
        git("worktree", "add", "-q", root + "-main", "main")
        mgit = _fixture_git(root + "-main")
        _reach_put(root + "-main", sha)
        _reach_commit(mgit)
        code, text = _reach_close(mpath, root)
        check("vr17 run from the branch's own checkout, the target branch "
              "checked out in a linked worktree: a `diverges` return filed and "
              "committed there after the tip's verdict is refused - run from the "
              "target's worktree the same state already was: exit %r, %r"
              % (code, text[-360:]),
              _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text)

        root, git, mpath, sha = _same_root("target-wt-uncommitted")
        made.append(root)
        _reach_sign(mpath, git, commit=True)
        with open(os.path.join(root, ".git", "info", "exclude"), "a") as fh:
            fh.write("docs/audit/evidence/\n")
        git("worktree", "add", "-q", root + "-main", "main")
        _reach_put(root + "-main", sha)
        code, text = _reach_close(mpath, root)
        check("vr17b ...and a return filed in that worktree and never "
              "committed - the evidence directory ignored there, so the "
              "target's committed tree does not hold it - is read off the "
              "worktree holding the target and refused: exit %r, %r"
              % (code, text[-360:]),
              _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text)

        root, git, mpath, sha = _same_root("target-same")
        made.append(root)
        _reach_put(root, sha)
        _reach_sign(mpath, git, commit=True)
        git("worktree", "add", "-q", root + "-main", "main")
        mgit = _fixture_git(root + "-main")
        _reach_put(root + "-main", sha)
        _reach_commit(mgit)
        code, text = _reach_close(mpath, root)
        check("vr18 THE TWIN: the same layout, the target holding a "
              "byte-for-byte copy of the return the tip commits beside its "
              "verdict, lands - a landing refusing every return the target "
              "holds would stop here: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, git, mpath, sha = _same_root("target-ref-only")
        made.append(root)
        _reach_sign(mpath, git, commit=True)
        git("checkout", "-q", "main")
        _reach_put(root, sha)
        _reach_commit(git)
        git("checkout", "-q", "audit/p1-demo")
        code, text = _close(mpath, root)
        check("vr19 ...and with the target checked out nowhere, the return "
              "committed on it alone is read off its committed tree and refused "
              "for the answer, never reported only as a merge that cannot "
              "fast-forward: exit %r, %r" % (code, text[-360:]),
              _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text)

        root, git, mpath, sha = _same_root("target-merged-after")
        made.append(root)
        _reach_sign(mpath, git, commit=True)
        git("worktree", "add", "-q", root + "-main", "main")
        mgit = _fixture_git(root + "-main")
        _reach_put(root + "-main", sha)
        _reach_commit(mgit)
        git("merge", "-q", "--no-edit", "main")
        code, text = _reach_close(mpath, root)
        check("vr24 THE TARGET MERGED IN AFTER THE VERDICT: the vr17 return, "
              "committed on the target after the tip's verdict and then merged "
              "into the branch, sits at the tip and in the signing checkout's "
              "evidence - neither of which the verdict's own commit held - and "
              "is refused, naming it as committed after that commit: "
              "exit %r, %r" % (code, text[-420:]),
              _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text
              and "after the commit that wrote the verdict" in text)

        root, git, mpath, sha = _same_root("target-merged-held")
        made.append(root)
        _reach_put(root, sha)
        _reach_sign(mpath, git, commit=True)
        git("worktree", "add", "-q", root + "-main", "main")
        mgit = _fixture_git(root + "-main")
        _reach_put(root + "-main", sha)
        _reach_commit(mgit)
        git("merge", "-q", "--no-edit", "main")
        code, text = _reach_close(mpath, root)
        check("vr24b THE TWIN: the same merge after the verdict bringing in a "
              "byte-for-byte copy of a return the verdict's own commit already "
              "held lands - a landing refusing every return a merge brought "
              "to the tip would stop here: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))
    finally:
        for root in made:
            for path in (root, root + "-main"):
                if os.path.isdir(path):
                    _harness.remove_tree(path)


# --- a verdict bound to what it read ---------------------------------------------
# A verdict written by this sign-off records the signatures of the returns it
# read (`_filed_returns.READ_RETURNS_FIELD`). The landing then asks every place
# it can reach - every worktree git lists, the tip, the target branch - and
# refuses a return needing a human whose signature is not in that set, so where
# a return sits stops deciding. A verdict recording no read set keeps the
# per-place reading above.

def _rs_sign(path, git, commit, read_from):
    """The sign-off verdict written onto the plan at `path` with the read set
    a sign-off reading the evidence directories `read_from` records - the
    plan file alone committed when `commit`, so a return beside it stays as
    it was."""
    import _filed_returns as _fr
    with open(path, "r", encoding="utf-8") as fh:
        plan = json.load(fh)
    # What a sign-off over this plan reads: the reviews its copy records in
    # the shard, once, and the return FILES each evidence directory holds -
    # the history half a landing still reads.
    read = _fr.phase_record_returns(plan["phases"][0]) + [
        r for d in read_from for r in _fr.phase_returns(d, "P1", None)]
    plan["phases"][0]["review"] = {"status": "passed",
                                   _fr.READ_RETURNS_FIELD: _fr.read_record(read)}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh)
    if commit:
        git("add", "--", path)
        git("commit", "-q", "-m", "sign-off")


def _ev(tree):
    return os.path.join(tree, "docs", "audit", "evidence")


def _rs_outside_root(name):
    """`(root, git, mpath, sha)` - one checkout, P1 on `audit/p1-demo` there
    with its work committed, the plan stored in a directory beside the
    repository and the evidence inside it; no verdict and no return yet."""
    root = _harness.fixture_root("closephase-rs-%s" % (name,))
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase.pop("review")
    mpath = _write_plan(root + "-plan", _REACH_META, [phase])
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"manifestPath": mpath, "review": {"perTask": "always"},
                   "evidence": {"dir": "docs/audit/evidence"}}, fh)
    with open(os.path.join(root, ".git", "info", "exclude"), "a") as fh:
        fh.write(".claude/state/\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    return root, git, mpath, git("rev-parse", "HEAD").stdout.decode().strip()


def _read_set_reach_cases(check):
    """Each place a later return can be filed - a sibling worktree, the
    signing checkout after it switched away and back, the tip after a merge
    of the target - against a verdict that records what it read; each with
    the twin that lands."""
    made = []

    def fixture(name, **kw):
        got = _reach_fixture("rs-" + name, **kw)
        made.append(got[0])
        return got

    def same(name):
        got = _same_root("rs-" + name)
        made.append(got[0])
        return got

    try:
        root, wt, mpath, wpath, git, wgit, sha = fixture("sibling")
        _rs_sign(wpath, wgit, True, [_ev(wt)])
        sib = root + "-sib"
        git("worktree", "add", "-q", "-b", "other", sib, "main")
        filed = _reach_file(sib, os.path.join(sib, "docs", "audit",
                                              "audit-plan.json"), sha)
        code, text = _reach_close(mpath, root)
        check("rs1 a `diverges` return filed by the real verb in a SIBLING "
              "worktree after the tip's verdict - a checkout none of the "
              "branch's, the parent's or the target's - is refused: its "
              "signature is not in what the verdict read: file %r, exit %r, %r"
              % (filed[0], code, text[-360:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text)

        root, wt, mpath, wpath, git, wgit, sha = fixture("sibling-copy")
        _reach_put(wt, sha)
        _rs_sign(wpath, wgit, False, [_ev(wt)])
        wgit("add", "-A")
        wgit("commit", "-q", "-m", "sign-off and return")
        sib = root + "-sib"
        git("worktree", "add", "-q", "-b", "other", sib, "main")
        _reach_put(sib, sha)
        code, text = _reach_close(mpath, root)
        check("rs2 THE TWIN: a byte-for-byte copy of a return the verdict read, "
              "sitting in a sibling worktree, lands - the same answer is "
              "covered wherever it sits: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, git, mpath, sha = same("switch")
        _rs_sign(mpath, git, True, [_ev(root)])
        git("checkout", "-q", "main")
        filed = _reach_file(root, mpath, sha)
        git("checkout", "-q", "audit/p1-demo")
        code, text = _close(mpath, root)
        check("rs3 THE SIGNING CHECKOUT, switched to the target, files a "
              "`diverges` return there - its copy shows no verdict - and "
              "switches back, the untracked return following it: the landing "
              "from that checkout is refused, though the return now sits in "
              "the evidence the verdict was signed over: file %r, exit %r, %r"
              % (filed[0], code, text[-360:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, False)
              and "could not have read" in text)

        root, git, mpath, sha = same("switch-before")
        filed = _reach_file(root, mpath, sha)
        _rs_sign(mpath, git, True, [_ev(root)])
        git("checkout", "-q", "main")
        git("checkout", "-q", "audit/p1-demo")
        code, text = _close(mpath, root)
        check("rs4 THE TWIN: the same return filed in that checkout BEFORE the "
              "verdict, which read it, lands after the same switch away and "
              "back: file %r, exit %r, %r" % (filed[0], code, text[-300:]),
              filed[0] == 0 and _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("gone-copy")
        _reach_put(wt, sha)
        _rs_sign(wpath, wgit, True, [_ev(wt)])
        git("worktree", "remove", "--force", wt)
        _reach_put(root, sha)
        _reach_commit(git)
        code, text = _reach_close(mpath, root)
        check("rs5 ALLOW: the verdict read a return in the worktree, never "
              "committed; the worktree is removed and the parent holds a "
              "byte-for-byte copy - the answer the verdict read, so it lands, "
              "where reading by place refuses it: exit %r, %r"
              % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, wt, mpath, wpath, git, wgit, sha = fixture("gone-copy-legacy")
        _reach_put(wt, sha)
        _reach_sign(wpath, wgit, commit=False)
        wgit("add", "--", wpath)
        wgit("commit", "-q", "-m", "sign-off")
        git("worktree", "remove", "--force", wt)
        _reach_put(root, sha)
        _reach_commit(git)
        code, text = _reach_close(mpath, root)
        check("rs5b A VERDICT RECORDING NO READ SET - written before the field "
              "- keeps the per-place reading: the same layout is refused, the "
              "parent's evidence being no place a tip's verdict read: "
              "exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, False))

        root, git, mpath, sha = _rs_outside_root("outside-settled")
        made.append(root)
        _rs_sign(mpath, git, False, [_ev(root)])
        rel = _reach_put(root, sha)
        git("add", "-A")
        git("commit", "-q", "-m", "a return after the verdict")
        git("checkout", "-q", "main")
        _reach_settle(root, [rel + "#phase"])
        code, text = _close(mpath, root, "--no-ff")
        check("rs6 a plan outside the repository and one checkout: a return "
              "committed at the tip after the verdict, settled by the signer "
              "in its own record once the checkout left the branch, lands - "
              "a settlement read only through the checkout holding the branch "
              "refuses it, there being none: exit %r, %r"
              % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        root, git, mpath, sha = _rs_outside_root("outside-unsettled")
        made.append(root)
        _rs_sign(mpath, git, False, [_ev(root)])
        _reach_put(root, sha)
        git("add", "-A")
        git("commit", "-q", "-m", "a return after the verdict")
        git("checkout", "-q", "main")
        code, text = _close(mpath, root, "--no-ff")
        check("rs6b THE TWIN: ...and the same return that no record names is "
              "refused: exit %r, %r" % (code, text[-360:]),
              _reach_outcome(git, sha, code, text, False))

        root, git, mpath, sha = _rs_outside_root("outside-legacy")
        made.append(root)
        _reach_sign(mpath, git, commit=False)
        rel = _reach_put(root, sha)
        git("add", "-A")
        git("commit", "-q", "-m", "a return after the verdict")
        git("checkout", "-q", "main")
        _reach_settle(root, [rel + "#phase"])
        code, text = _close(mpath, root, "--no-ff")
        check("rs6c ...and under a verdict recording no read set, the per-place "
              "reading settles the tip's return through every known "
              "checkout's record too - the checkout holding the branch is "
              "gone, and its record was never the only one a human could have "
              "written: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))

        _bound_settlement_cases(check, fixture)

        root, wt, mpath, wpath, git, wgit, sha = fixture("merged-target")
        _rs_sign(wpath, wgit, True, [_ev(wt)])
        _reach_put(root, sha)
        _reach_commit(git)
        wgit("merge", "-q", "--no-edit", "main")
        code, text = _reach_close(mpath, root)
        check("rs7 THE TARGET MERGED INTO THE BRANCH AFTER THE VERDICT brings "
              "in a `diverges` return the verdict never read; the tip now "
              "commits it, and it is refused - a tip read as wholly read would "
              "land it: exit %r, %r" % (code, text[-360:]),
              _reach_outcome(git, sha, code, text, False))

        root, wt, mpath, wpath, git, wgit, sha = fixture("merged-matches")
        _rs_sign(wpath, wgit, True, [_ev(wt)])
        _reach_put(root, sha, dict(_REACH_BODY, intent={
            "answer": "matches", "missing": [], "note": "as asked"}))
        _reach_commit(git)
        wgit("merge", "-q", "--no-edit", "main")
        code, text = _reach_close(mpath, root)
        check("rs7b THE TWIN: ...and the same merge bringing in a return no "
              "human need settle lands - a refusal of every unread return "
              "would stop here: exit %r, %r" % (code, text[-300:]),
              _reach_outcome(git, sha, code, text, True))
    finally:
        for root in made:
            for path in (root, root + "-wt", root + "-ev", root + "-plan",
                         root + "-main", root + "-sib"):
                if os.path.isdir(path):
                    _harness.remove_tree(path)


# A diverging phase return with another note: another answer under a name.
_REACH_OTHER = dict(_REACH_BODY, intent={"answer": "diverges", "missing": [],
                                         "note": "another reading entirely"})


def _bound_settlement_cases(check, fixture):
    """A human's settlement binds to the answer it settled - the return's
    content - and a name another answer is filed under later inherits none
    of it; each case beside the twin that lands."""
    made = []
    try:
        for cid, body in (("rs8", _REACH_OTHER), ("rs8b", None)):
            root, wt, mpath, wpath, git, wgit, sha = fixture("bound-" + cid)
            rel = _reach_put(wt, sha)
            _rs_sign(wpath, wgit, False, [_ev(wt)])
            wgit("add", "-A")
            wgit("commit", "-q", "-m", "sign-off and return")
            _reach_settle(wt, [rel + "#phase"])
            sib = root + "-sib"
            git("worktree", "add", "-q", "-b", "other", sib, "main")
            filed = _reach_file(sib, os.path.join(sib, "docs", "audit",
                                                  "audit-plan.json"), sha,
                                body=body)
            code, text = _reach_close(mpath, root)
            if cid == "rs8":
                check("rs8 A SIBLING AT THE SAME HEAD files another `diverges` "
                      "answer under the name of the return the verdict read, "
                      "whose settlement names that name: refused - the "
                      "settlement binds the answer the human saw, and a name "
                      "the verdict read with another answer is refused "
                      "whatever any record says: file %r, exit %r, %r"
                      % (filed[0], code, text[-420:]),
                      filed[0] == 0 and _reach_outcome(git, sha, code, text,
                                                       False)
                      and "under a name the verdict read" in text)
            else:
                check("rs8b THE TWIN: ...and the sibling filing a byte-identical "
                      "copy of the settled answer lands: file %r, exit %r, %r"
                      % (filed[0], code, text[-300:]),
                      filed[0] == 0 and _reach_outcome(git, sha, code, text,
                                                       True))

        for cid, how in (("rs9", "other"), ("rs10", "name"), ("rs10b", "bound")):
            root, git, mpath, sha = _rs_outside_root("bound-" + cid)
            made.append(root)
            _rs_sign(mpath, git, False, [_ev(root)])
            rel = _reach_put(root, sha)
            git("add", "-A")
            git("commit", "-q", "-m", "a return after the verdict")
            git("checkout", "-q", "main")
            _reach_settle(root, [rel + "#phase"],
                          body=_REACH_OTHER if how == "other" else None,
                          by_name_only=how == "name")
            code, text = _close(mpath, root, "--no-ff")
            if cid == "rs9":
                check("rs9 a settlement recorded with one answer's signature "
                      "does not cover another answer under the same name - "
                      "the tip's return, never read, is refused: exit %r, %r"
                      % (code, text[-360:]),
                      _reach_outcome(git, sha, code, text, False))
            elif cid == "rs10":
                check("rs10 a settlement recorded by name alone is not honoured "
                      "under a verdict recording what it read, and the refusal "
                      "says the record binds no answer and how a settlement "
                      "records one: exit %r, %r" % (code, text[-520:]),
                      _reach_outcome(git, sha, code, text, False)
                      and "by name only" in text and "signature" in text)
            else:
                check("rs10b THE TWIN: ...and the same settlement bound to the "
                      "answer's signature lands: exit %r, %r"
                      % (code, text[-300:]),
                      _reach_outcome(git, sha, code, text, True))
    finally:
        for root in made:
            for path in (root, root + "-plan"):
                if os.path.isdir(path):
                    _harness.remove_tree(path)


def _tipless_tracked_cases(check):
    """A plan git versions - committed at the parent - whose copy at the branch
    tip cannot be read: the parent's copy records the phase as it stood at the
    fork, so it never stands in for the copy the merge brings in."""
    for cid, key, lands, label in (
            ("ra10", "phase", False,
             "a branch whose tip holds no copy of a plan the parent tracks is "
             "refused where the property could apply - the parent's copy never "
             "stands in for it"),
            ("ra11", "always", True,
             "ALLOW: the same unreadable tip merges when the task's key reads "
             "`always`, where the property asks nothing - the gate's own "
             "refusal of a tip whose records cannot be read (ra11b) "
             "overridden, as a person can")):
        root = None
        try:
            root = _harness.fixture_root("closephase-tipless-%s" % (cid,))
            git = _fixture_git(root)
            _init_fixture_repo(git)
            phase = _signed_phase("P1", "audit/p1-demo")
            phase["tasks"][0]["reviewPerTask"] = key
            mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
            git("add", "-A")
            git("commit", "-q", "-m", "base")
            git("checkout", "-q", "-b", "audit/p1-demo")
            git("rm", "-q", "--cached", "-r", "docs")
            with open(os.path.join(root, "work.txt"), "w") as fh:
                fh.write("work\n")
            git("add", "work.txt")
            git("commit", "-q", "-m", "work")
            sha = git("rev-parse", "HEAD").stdout.decode().strip()
            git("checkout", "-q", "-f", "main")
            if lands:
                # THE TIP'S RECORDS UNREAD REFUSE THE GATE, whatever the
                # property asks: the plan at the tip is named as the file
                # that holds the phase's record, and nothing merges.
                code, text = _close(mpath, root)
                merged = git("merge-base", "--is-ancestor", sha,
                             "main").returncode == 0
                check("ra11b RED-FIRST: a branch whose tip holds no copy of "
                      "the plan the parent tracks is refused by the gate - "
                      "its records cannot be read there - while the property "
                      "asks nothing of `always`: exit %r, %r"
                      % (code, text[text.find("REFUSED"):][:700]),
                      code == 1 and not merged
                      and "audit/p1-demo:docs/audit/audit-plan.json" in text
                      and "which holds P1's record" in text
                      and "The parent's copy does not stand in" not in text)
                code, text = _close(mpath, root, "--override-verdict",
                                    "the tip drops the plan on purpose")
            else:
                code, text = _close(mpath, root)
            merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
            ok = merged if lands else (
                code == 1 and not merged and "audit/p1-demo" in text
                and "could not be read" in text)
            check("%s %s: exit %r, %r" % (cid, label, code, text[-300:]), ok)
        finally:
            if root:
                _harness.remove_tree(root)


def _unversioned_plan_cases(check):
    """A plan git never versions - here an excluded plan directory - is in no
    commit, so its copy on disk is the record and the tip holds none to read.
    The property is asked of that record, and the tip's absence is not itself a
    refusal: otherwise such a project could land no phase under `phase`."""
    answered = dict(_RA_ANSWERED, commit="{sha}")
    for cid, fields, review, lands, label in (
            ("ra13", {"reviewPerTask": "phase", "intentCheck": answered},
             {"status": "passed"}, True,
             "ALLOW: an excluded plan whose task's answers are bound to its "
             "commit lands from the same checkout - the tip holding no copy is "
             "not a refusal when the plan is never committed"),
            ("ra14", {"reviewPerTask": "phase",
                      "intentCheck": {"answer": "deferred", "commit": "{sha}"}},
             {"status": "passed"}, False,
             "...and the same excluded plan with the task still `deferred` is "
             "refused, read off the copy on disk"),
            ("ra15", {"reviewPerTask": "phase", "intentCheck": answered},
             None, False,
             "...and so is one whose copy on disk records no sign-off verdict")):
        root = None
        try:
            root = _harness.fixture_root("closephase-unversioned-%s" % (cid,))
            git = _fixture_git(root)
            _init_fixture_repo(git)
            with open(os.path.join(root, "seed.txt"), "w") as fh:
                fh.write("seed\n")
            git("add", "seed.txt")
            git("commit", "-q", "-m", "base")
            with open(os.path.join(root, ".git", "info", "exclude"), "a") as fh:
                fh.write("docs/\n")
            phase = _signed_phase("P1", "audit/p1-demo")
            if review is None:
                phase.pop("review")
            mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
            git("checkout", "-q", "-b", "audit/p1-demo")
            with open(os.path.join(root, "work.txt"), "w") as fh:
                fh.write("work\n")
            git("add", "work.txt")
            git("commit", "-q", "-m", "work")
            sha = git("rev-parse", "HEAD").stdout.decode().strip()
            _set_review_record(mpath, sha, fields)
            git("checkout", "-q", "main")
            code, text = _close(mpath, root)
            merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
            ok = (code == 0 and merged) if lands else (
                code == 1 and not merged and "review.perTask" in text)
            check("%s %s: exit %r, %r" % (cid, label, code, text[-300:]), ok)
        finally:
            if root:
                _harness.remove_tree(root)


def _worktree_close_cases(check):
    """THE DRIVER'S OWN SHAPE: the phase branch checked out in a linked worktree,
    the last task closed `deferred` there with the plan change still uncommitted
    - the task commit staged the plan before the close wrote it - and the merge
    run from the parent's checkout. The parent's copy shows the task pending and
    the tip's shows it with no commit, so neither has a task to ask about. The
    landing is refused off the worktree's copy while it stands, off the tip's
    missing sign-off verdict once it is gone, and lands once the sign-off is
    committed on the branch."""
    root = None
    try:
        root = _harness.fixture_root("closephase-wt-signoff")
        git = _fixture_git(root)
        _init_fixture_repo(git)
        phase = _signed_phase("P1", "audit/p1-demo")
        phase.pop("review")
        phase["tasks"][0]["status"] = "pending"
        phase["testGate"] = ["test"]
        mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        wt = root + "-wt"
        git("worktree", "add", "-q", "-b", "audit/p1-demo", wt)
        wgit = _fixture_git(wt)
        wpath = os.path.join(wt, "docs", "audit", "audit-plan.json")
        with open(wpath, "r", encoding="utf-8") as fh:
            plan = json.load(fh)
        plan["phases"][0]["tasks"][0]["status"] = "in_progress"
        with open(wpath, "w", encoding="utf-8") as fh:
            json.dump(plan, fh)
        with open(os.path.join(wt, "work.txt"), "w") as fh:
            fh.write("work\n")
        wgit("add", "-A")
        wgit("commit", "-q", "-m", "work")
        sha = wgit("rev-parse", "HEAD").stdout.decode().strip()
        _set_review_record(wpath, sha, {
            "reviewPerTask": "phase", "status": "done",
            "intentCheck": {"answer": "deferred", "commit": "{sha}"}})
        # A green phase-gate row recorded in the worktree and not committed: the
        # gate reading unions it in, so the gate is not what stops this landing.
        _write_rows(wt, ["passed"])
        code, text = _close(mpath, root)
        merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
        check("ra12 a phase whose last task was closed `deferred` in its worktree, "
              "the plan change uncommitted, is refused at the merge run from the "
              "parent's checkout, and the work commit stays out of main: "
              "exit %r, %r" % (code, text[-300:]),
              code == 1 and not merged and "review.perTask" in text
              and "in the worktree holding audit/p1-demo" in text)
        # The worktree removed, its uncommitted close with it: the tip's copy
        # is all that is left, and it is what the refusal now rests on.
        git("worktree", "remove", "--force", wt)
        code, text = _close(mpath, root)
        merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
        check("ra12c ...and with that worktree removed, the tip's copy - the task "
              "showing no commit - is refused because it records no sign-off "
              "verdict: exit %r, %r" % (code, text[-300:]),
              code == 1 and not merged and "no sign-off verdict" in text
              and "audit/p1-demo" in text)
        git("worktree", "add", "-q", wt, "audit/p1-demo")
        _set_review_record(wpath, sha, {
            "reviewPerTask": "phase", "status": "done",
            "intentCheck": dict(_RA_ANSWERED, commit="{sha}"),
            "phaseReview": {"status": "passed"}})
        wgit("add", "-A")
        wgit("commit", "-q", "-m", "sign-off")
        code, text = _close(mpath, root)
        merged = git("merge-base", "--is-ancestor", sha, "main").returncode == 0
        check("ra12b ALLOW: the same phase once its sign-off is committed on the "
              "branch lands from the parent's checkout - a refusal of every "
              "worktree landing would fail here: exit %r, %r"
              % (code, text[-300:]),
              code == 0 and merged)
    finally:
        if root:
            _harness.remove_tree(root)
            _harness.remove_tree(root + "-wt")


# The trail's action name for a close made over its verdict's refusal, spelled
# out: it is what a reader greps the journal for, so the suite pins the literal.
_OVERRIDE_ACTION = "audit.verdict.close-overridden"


def _red_fixture(name, statuses, gate=("test",), member=False):
    """`(root, mpath, git)` - a signed-off P1 on `audit/p1-demo`, standing in the
    main tree, whose ledger holds one phase row per `statuses` entry, oldest
    first and an hour apart, as `cr-0`, `cr-1`... The rows ride the branch's
    last commit, so the tree is clean and only the verdict differs.

    `member` adds P2 on the same branch, signed off in a group with P1 as the
    carrier: P2's `testEvidence` points at P1's run with `gradedBy`, and the
    ledger holds no row of P2's own - group sign-off's shape."""
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase["testGate"] = list(gate)
    phases = [phase]
    if member:
        other = _signed_phase("P2", "audit/p1-demo")
        other["testGate"] = list(gate)
        other["testEvidence"] = {"runId": "cr-0", "status": "passed",
                                 "gradedBy": "P1"}
        phases.append(other)
    mpath = _write_plan(root, {"developmentBranch": "main"}, phases)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    _write_rows(root, statuses, gate)
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    return root, mpath, git


def _write_rows(root, statuses, gate=("test",), name="2026-09.cr.jsonl",
                first=0):
    """P1's ledger rows, `cr-<first>` onward, an hour apart from `first`."""
    import _evidence_io as E
    ev = E.evidence_dir(root)
    os.makedirs(ev, exist_ok=True)
    with open(os.path.join(ev, name), "a") as fh:
        for i, status in enumerate(statuses, first):
            fh.write(json.dumps({
                "runId": "cr-%d" % i, "ts": "2026-09-01T0%d:00:00Z" % i,
                "scope": "phase", "phaseId": "P1", "status": status,
                "gateSource": "phase", "steps": [{"name": n} for n in gate],
                "testedState": {}}) + "\n")


def _landing_fixture(name, rows, files=(), reason=None, verdict_hour=None,
                     change_after=False):
    """`(root, mpath, git)` - P1 on `audit/p1-demo` declaring `files`, with
    everything committed on the branch: the work, P1's ledger rows - `rows` is
    `[(hour, status)]`, each `passed` row carrying the declared files' digest as
    the branch first held them - and, with `verdict_hour`, the sign-off's
    `phase.verdict` journal row. `reason` records the sign-off with
    `--no-evidence-reason`; `change_after` rewrites the declared files in a
    later commit, so a green measured before it no longer binds."""
    import _evidence_io as E
    import _journal_io as J
    import _tree_stamp as T
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase["testGate"] = ["test"]
    phase["tasks"][0]["files"] = list(files)
    if reason:
        phase["review"]["noEvidenceReason"] = reason
    mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    for rel in ("work.txt",) + tuple(files):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write("work\n")
    digest = T.scope_digest(root, list(files))[0] if files else None
    ev = E.evidence_dir(root)
    os.makedirs(ev, exist_ok=True)
    with open(os.path.join(ev, "2026-09.cr.jsonl"), "w") as fh:
        for hour, status in rows:
            fh.write(json.dumps({
                "runId": "cr-%d" % hour, "ts": "2026-09-01T0%d:00:00Z" % hour,
                "scope": "phase", "phaseId": "P1", "status": status,
                "gateSource": "phase", "steps": [{"name": "test"}],
                "testedState": {"scopeDigest": digest}}) + "\n")
    if verdict_hour is not None:
        jd = J.journal_dir(root)
        os.makedirs(jd, exist_ok=True)
        with open(os.path.join(jd, "2026-09.cr.jsonl"), "w") as fh:
            fh.write(json.dumps({
                "action": "phase.verdict", "target": "P1",
                "ts": "2026-09-01T0%d:00:00Z" % verdict_hour,
                "summary": "P1 signed off (passed)",
                "details": {"phaseId": "P1"}}) + "\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    if change_after:
        for rel in files:
            with open(os.path.join(root, rel), "w") as fh:
                fh.write("changed after the gate measured it\n")
        git("add", "-A")
        git("commit", "-q", "-m", "more work")
    return root, mpath, git


def _record_landing_fixture(name, rows, files=(), sharded=True):
    """`_landing_fixture`'s branch with NO ledger: P1's newest run of `rows` is
    the record the branch's plan holds (`run_record` over that run's row), in
    the phase's shard when `sharded`, else on the phase in the one file - the
    branch commits the record and no evidence directory at all."""
    import _evidence_io as E
    import _tree_stamp as T
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase["testGate"] = ["test"]
    phase["tasks"][0]["files"] = list(files)
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    shard = os.path.join(root, "docs", "audit", "phases", "P1.json")

    def write(body):
        os.makedirs(os.path.dirname(shard), exist_ok=True)
        if sharded:
            with open(shard, "w") as fh:
                json.dump(body, fh)
            with open(mpath, "w") as fh:
                json.dump({"meta": {"developmentBranch": "main"}, "phases": [
                    {"id": "P1", "title": "One", "shard": "phases/P1.json"}]},
                    fh)
        else:
            with open(mpath, "w") as fh:
                json.dump({"meta": {"developmentBranch": "main"},
                           "phases": [body]}, fh)
    write(phase)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    for rel in ("work.txt",) + tuple(files):
        with open(os.path.join(root, rel), "w") as fh:
            fh.write("work\n")
    digest = T.scope_digest(root, list(files))[0] if files else None
    hour, status = rows[-1]
    phase[E.RECORD_KEY] = E.run_record({
        "runId": "cr-%d" % hour, "ts": "2026-09-01T0%d:00:00Z" % hour,
        "scope": "phase", "phaseId": "P1", "status": status,
        "gateSource": "phase", "steps": [{"name": "test"}],
        "testedState": {"scopeDigest": digest}})
    phase[E.POINTER_KEY] = E.pointer_from_record(phase[E.RECORD_KEY])
    write(phase)
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    return root, mpath, git


def _commit_bound_fixture(name, commit_seconds, hook_body):
    """A sharded plan whose shard carries an uncommitted landing stamp, a
    `pre-commit` hook running `hook_body`, and `executor.commitSeconds` set."""
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    mpath = os.path.join(root, "docs", "audit", "audit-plan.json")
    shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
    os.makedirs(os.path.dirname(shard))
    with open(mpath, "w") as fh:
        json.dump({"meta": {"developmentBranch": "main"}, "phases": [
            {"id": "P1", "title": "One", "shard": "phases/P1.json"}]}, fh)
    with open(shard, "w") as fh:
        json.dump(phase, fh)
    os.makedirs(os.path.join(root, ".claude"))
    with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
        json.dump({"executor": {"commitSeconds": commit_seconds}}, fh)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    phase["mergedAt"] = "2026-09-01T00:00:00Z"
    with open(shard, "w") as fh:
        json.dump(phase, fh)
    hook = os.path.join(root, ".git", "hooks", "pre-commit")
    with open(hook, "w") as fh:
        fh.write("#!/bin/sh\n" + hook_body)
    os.chmod(hook, 0o755)
    return root, mpath


def _alive(pid):
    """Whether a POSIX process exists. `os.kill` on Windows terminates its
    target for any signal but the two console ones, so no probe is made there."""
    if os.name == "nt":
        raise RuntimeError("_alive probes with os.kill, which kills on Windows")
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _beat_count(root):
    """Lines in the hook's heartbeat file, 0 while it has written none."""
    try:
        with open(os.path.join(root, "hook.beat")) as fh:
            return len(fh.read().split())
    except OSError:
        return 0


def _commit_bound_cases(check):
    """(cb1-cb3) A landing's state commit is bounded by `executor.commitSeconds`,
    enforced on git and its hook by the verb, inside close-phase's backstop."""
    import time
    import _proc_group
    root = None
    commit_seconds, backstop = M.commit_bounds({"executor": {"commitSeconds": 2}})
    hook_seconds = 60
    ceiling = commit_seconds + 2 * _proc_group.GRACE_SECONDS
    windows = os.name == "nt"
    half = ("the portable half only (Windows has no SIGTERM, so the hook's TERM "
            "trap never runs and its pid is no Windows pid: teardown by TERM is "
            "checked on POSIX alone)" if windows
            else "the full half (TERM teardown included)")
    try:
        root, mpath = _commit_bound_fixture(
            "closephase-commit-bound-stop", commit_seconds,
            "echo $$ > \"$PWD/hook.pid\"\n"
            "trap 'echo term > \"$PWD/hook.term\"; exit 1' TERM\n"
            "i=0\n"
            "while [ $i -lt %d ]; do\n"
            "  i=$((i+1)); echo $i >> \"$PWD/hook.beat\"\n"
            "  sleep 1 & wait $!\n"
            "done\n"
            "echo end > \"$PWD/hook.end\"\n" % hook_seconds)
        git = _fixture_git(root)
        head_before = git("rev-parse", "HEAD").stdout
        started = time.time()
        answer, why = M._commit_verb("commit-task-work.py", mpath, "P1", root,
                                     "landed on main")
        took = time.time() - started
        time.sleep(0.5)
        head_unchanged = git("rev-parse", "HEAD").stdout == head_before
        # The hook beats once a second for as long as it runs, far past the
        # verb's return, so a count that still grows after the verb returned is
        # a hook nobody stopped - on every platform, TERM trap or not.
        beats = _beat_count(root)
        time.sleep(1.5)
        stopped = beats > 0 and _beat_count(root) == beats
        portable = (answer is None and why is not None
                    and "refused" in why and "backstop" not in why
                    and ceiling < min(backstop, hook_seconds)
                    and took < ceiling
                    and head_unchanged
                    and stopped
                    and not os.path.exists(os.path.join(root, "hook.end"))
                    and not os.path.exists(
                        os.path.join(root, ".git", "index.lock")))
        torn_down = windows or (
            os.path.exists(os.path.join(root, "hook.term"))
            and not _alive(int(open(os.path.join(root, "hook.pid")).read().strip())))
        check("cb1 RED-FIRST: executor.commitSeconds %g stops the landing's commit "
              "through the verb's own bound - its refusal, not the backstop - "
              "inside the bound plus two teardown graces (%gs), well short of "
              "both the backstop (%gs) and the hook's own %ds, HEAD unchanged, "
              "the hook's heartbeat stopped growing once the verb returned, its end "
              "marker never written and no index.lock left; "
              "this run proves %s: answer %r, why %r, took %.1fs" % (
                  commit_seconds, ceiling, backstop, hook_seconds, half,
                  answer, why, took),
              portable and torn_down)
    finally:
        if root:
            _harness.remove_tree(root)
    root = None
    try:
        root, mpath = _commit_bound_fixture(
            "closephase-commit-bound-pass", 8, "sleep 3\n")
        answer, why = M._commit_verb("commit-task-work.py", mpath, "P1", root,
                                     "landed on main")
        check("cb2 ALLOW: executor.commitSeconds 8 lets a hook sleeping 3s "
              "finish and the landing's commit is made: answer %r, why %r" % (
                  answer, why),
              why is None and answer is not None and answer.get("committed"))
    finally:
        if root:
            _harness.remove_tree(root)
    bounds = getattr(M, "commit_bounds", None)
    got = bounds({"executor": {"commitSeconds": 8}}) if bounds else None
    check("cb3 close-phase's backstop on the verb is derived from "
          "executor.commitSeconds - at least the bound plus two teardown "
          "graces - and outlasts it: %r" % (got,),
          got is not None and got[0] == 8
          and got[1] >= 8 + 2 * _proc_group.GRACE_SECONDS)
    unset = bounds({}) if bounds else None
    check("cb4 an unset key falls to the built-in bound, and the backstop "
          "follows it: %r" % (unset,),
          unset is not None and unset[0] == M._scoped_commit.COMMIT_SECONDS
          and unset[1] >= unset[0] + 2 * _proc_group.GRACE_SECONDS)


def _record_landing_cases(check):
    """(cr33) A branch's runs are read from the branch's shards as they were
    from its ledger texts: run from the parent's tree, whose plan holds no
    record and whose tree holds no ledger, a landing reads the record the
    branch tip commits - a red refuses naming it, a green binds to it."""
    for name, rows, files, sharded, refused in (
            ("closephase-record-red", [(0, "passed"), (1, "failed")], (), True,
             True),
            ("closephase-record-green", [(0, "failed"), (1, "passed")],
             ("src.txt",), False, False)):
        root = None
        try:
            root, mpath, git = _record_landing_fixture(name, rows, files=files,
                                                       sharded=sharded)
            git("checkout", "-q", "main")
            code, text = _close(mpath, root, "--keep-branch")
            if refused:
                check("cr33 RED-FIRST: a branch whose SHARD records a red as its "
                      "newest run, with no ledger anywhere, refuses from the "
                      "parent's tree naming that run, and lands nothing: exit %r, "
                      "landed %r, %r" % (code, _landed(git), text[:400]),
                      code == 1 and not _landed(git) and "cr-1" in text)
            else:
                check("cr34 ALLOW: a branch whose one-file plan records a green "
                      "as its newest run, with no ledger anywhere, lands BOUND to "
                      "it from the parent's tree - the digest over the tip's "
                      "declared files: exit %r, landed %r, %r"
                      % (code, _landed(git), text[:400]),
                      code == 0 and _landed(git)
                      and "gate: bound to run cr-1" in text)
        finally:
            if root:
                _harness.remove_tree(root)


def _malformed_record_landing_cases(check):
    """(mr) A landing whose branch's newest record of the phase is not the
    record's shape refuses naming the plan file and the field, and never binds
    the older green the branch's ledger still holds in its place; the way on
    is the gate recorded again, whose fresh record replaces the malformed one
    and lands bound to it."""
    import _evidence_io as E
    root = None
    try:
        root, mpath, git = _record_landing_fixture(
            "closephase-malformed", [(0, "passed"), (1, "passed")],
            files=("src.txt",), sharded=True)
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        with open(shard) as fh:
            body = json.load(fh)
        older = dict(E.record_row(body[E.RECORD_KEY], "phase", "P1", "P1"),
                     runId="cr-0", ts="2026-09-01T00:00:00Z", v=E.ROW_VERSION)
        E.append_row(root, older, writer="mr-fixture")
        body[E.RECORD_KEY] = dict(body[E.RECORD_KEY], steps=5)
        with open(shard, "w") as fh:
            json.dump(body, fh)
        # The index row the declared file owes, which the landing's stamp
        # commit refuses a plan without.
        with open(mpath) as fh:
            index = json.load(fh)
        index["fileIndex"] = {"src.txt": ["P1.1"]}
        with open(mpath, "w") as fh:
            json.dump(index, fh)
        git("add", "-A")
        git("commit", "-q", "-m", "a malformed newest record")
        git("checkout", "-q", "main")
        try:
            code, text = _close(mpath, root, "--keep-branch")
        except Exception as exc:                               # noqa: BLE001
            code, text = "raised", "%s: %s" % (type(exc).__name__, exc)
        check("mr1 RED-FIRST: the branch's newest record of the phase "
              "malformed, an older green row of it in the branch's ledger: "
              "the landing refuses naming the plan file and the field, binds "
              "neither run, and lands nothing: exit %r, landed %r, %r"
              % (code, _landed(git), text[:600]),
              code == 1 and not _landed(git)
              and "docs/audit/phases/P1.json" in text
              and "%s.steps" % (E.RECORD_KEY,) in text
              and "bound to run cr-0" not in text)
        git("checkout", "-q", "audit/p1-demo")
        fresh = E.run_record({
            "runId": "cr-2", "ts": "2026-09-01T02:00:00Z", "scope": "phase",
            "phaseId": "P1", "status": "passed", "gateSource": "phase",
            "steps": [{"name": "test"}],
            "testedState": {"scopeDigest": older["testedState"].get(
                "scopeDigest")}})
        wrote = E.write_record(root, mpath, "phase", {"phaseId": "P1"}, fresh)
        git("add", "-A")
        git("commit", "-q", "-m", "the gate recorded again")
        git("checkout", "-q", "main")
        code, text = _close(mpath, root, "--keep-branch")
        check("mr2 THE WAY ON: the gate's record written again replaces the "
              "malformed one through the record writer, and the landing then "
              "binds to the fresh run: written %r, exit %r, %r"
              % (wrote.get("written"), code, text[-900:]),
              wrote.get("written") is True and code == 0 and _landed(git)
              and "gate: bound to run cr-2" in text)
    finally:
        if root:
            _harness.remove_tree(root)


def _ci_signoff_cases(check):
    """(cci) The phase's CI run, recorded on the branch by the one verb that
    writes it (`full-gate.py --ci-run`, its seam to GitHub answered here), is in
    the phase's shard at the sign-off commit - the state commit the drive's
    `commit_signoff` and sign-off step b make - and the landing carries that
    record to the parent as the commit holds it. A run CI has not concluded is
    recorded the same way, as not reported and with its basis."""
    FG = _loader.load_script("full-gate.py", "full_gate_cci", cache=False)
    shard_rel = "docs/audit/phases/P1.json"
    for label, status, conclusion in (("cci1", "completed", "success"),
                                      ("cci2", "in_progress", "")):
        root = None
        try:
            root, mpath, git = _record_landing_fixture(
                "closephase-%s" % (label,), [(0, "failed"), (1, "passed")],
                files=("src.txt",), sharded=True)
            # The index row the declared file owes, which the state commit
            # refuses a plan without; committed on the branch with the work.
            with open(mpath) as fh:
                index = json.load(fh)
            index["fileIndex"] = {"src.txt": ["P1.1"]}
            with open(mpath, "w") as fh:
                json.dump(index, fh)
            git("commit", "-q", "-am", "index")
            tip = git("rev-parse", "HEAD").stdout.decode().strip()
            run = json.dumps({"databaseId": 777, "headSha": tip,
                              "headBranch": "ci/p1", "status": status,
                              "conclusion": conclusion, "jobs": [],
                              "url": "https://example.invalid/r/777"})
            said = []
            FG.ci_view = lambda run_id, cwd, fields=None: (0, run, "")
            recorded = FG.main([mpath, "--project-dir", root, "--ci-run",
                                "777", "--phase", "P1"], out=said.append)
            done = subprocess.run(
                [sys.executable, _loader.script_path("commit-task-work.py"),
                 mpath, "P1", "--state", "--project", root, "--subject",
                 "sign-off", "--json"], cwd=root, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE)
            signoff = git("rev-parse", "HEAD").stdout.decode().strip()
            shown = git("show", "%s:%s" % (signoff, shard_rel)).stdout.decode()
            at_signoff = (json.loads(shown) if shown else {}).get("ci") or {}
            git("checkout", "-q", "main")
            code, text = _close(mpath, root, "--keep-branch")
            parent = git("show", "main:%s" % (shard_rel,)).stdout.decode()
            landed = (json.loads(parent) if parent else {}).get("ci")
            facts = (recorded, said[-1:], done.returncode, signoff != tip,
                     at_signoff, code, landed == at_signoff, text[-300:])
            if label == "cci1":
                check("cci1 RED-FIRST: a signed-off phase's shard carries ci "
                      "with the run's id, the head it graded and its conclusion "
                      "in the sign-off commit, and the landing carries the same "
                      "record to the parent: %r" % (facts,),
                      recorded == 0 and done.returncode == 0 and signoff != tip
                      and at_signoff.get("runId") == "777"
                      and at_signoff.get("sha") == tip
                      and at_signoff.get("conclusion") == "success"
                      and at_signoff.get("at")
                      and code == 0 and landed == at_signoff)
            else:
                check("cci2 RED-FIRST: a run CI has not concluded by sign-off is "
                      "in the sign-off commit as not reported - no conclusion, "
                      "the basis naming the status it was read in - never "
                      "left out and never given a conclusion: %r" % (facts,),
                      recorded == 0 and done.returncode == 0 and signoff != tip
                      and at_signoff.get("runId") == "777"
                      and at_signoff.get("sha") == tip
                      and "conclusion" not in at_signoff
                      and "in_progress" in (at_signoff.get("basis") or "")
                      and code == 0 and landed == at_signoff)
        finally:
            if root:
                _harness.remove_tree(root)


def _pw_calls(module_path, function):
    """`(calls, shard_reads)` in `function`'s body in the file at
    `module_path`: the names it calls (attribute or bare), and how many
    times it reads a `shard` key itself - a walk of its own over the plan's
    files, which the one walker exists to replace."""
    import ast
    with open(module_path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    fn = [n for n in tree.body
          if isinstance(n, ast.FunctionDef) and n.name == function]
    if not fn:
        return None, None
    calls, shard_reads = set(), 0
    for node in ast.walk(fn[0]):
        if isinstance(node, ast.Call):
            target = node.func
            calls.add(target.attr if isinstance(target, ast.Attribute)
                      else getattr(target, "id", None))
            if isinstance(target, ast.Attribute) and target.attr == "get" \
                    and node.args and isinstance(node.args[0], ast.Constant) \
                    and node.args[0].value == "shard":
                shard_reads += 1
        if isinstance(node, ast.Subscript):
            index = node.slice
            if type(index).__name__ == "Index":       # the 3.8 wrapper
                index = index.value
            if isinstance(index, ast.Constant) and index.value == "shard":
                shard_reads += 1
    return calls, shard_reads


def _plan_walker_cases(check):
    """(pw) One walk over a plan's files, with one rule for a file that will
    not read - `_evidence_io.walk_plan` - used by the disk's `plan_bodies`,
    by `subject_records` through it, and by the branch tip's `tip_bodies`;
    and a tip shard that will not read is reported with its file, never
    skipped as a plan that holds no record."""
    import _evidence_io as E
    ev_path = E.__file__
    cp_path = M.__file__
    shapes = dict((name, _pw_calls(path, name)) for name, path in (
        ("plan_bodies", ev_path), ("subject_records", ev_path),
        ("tip_bodies", cp_path)))
    walker = _pw_calls(ev_path, "walk_plan")
    check("pw1 ONE WALKER: `plan_bodies` and `tip_bodies` call `walk_plan`, "
          "`subject_records` reads through `plan_bodies`, and none of the "
          "three reads a `shard` key itself - the walk and its rule for a "
          "file that will not read live in `walk_plan` alone: %r"
          % (dict((k, (sorted(c for c in (v[0] or ()) if c), v[1]))
                  for k, v in shapes.items()),),
          walker[0] is not None
          and "walk_plan" in (shapes["plan_bodies"][0] or ())
          and "walk_plan" in (shapes["tip_bodies"][0] or ())
          and "plan_bodies" in (shapes["subject_records"][0] or ())
          and all(v[1] == 0 for v in shapes.values()))
    root = None
    try:
        root, mpath, git = _record_landing_fixture(
            "closephase-walker", [(0, "passed")], (), sharded=True)
        clean = M.branch_records(root, root, "audit/p1-demo", None, mpath)
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        with open(shard, "w") as fh:
            fh.write('{"id": "P1", "tasks": [')
        git("add", "-A")
        git("commit", "-q", "-m", "a shard that will not read")
        torn = M.branch_records(root, root, "audit/p1-demo", None, mpath)
        check("pw2 SECOND DIRECTION: a readable tip shard is read - its record "
              "is there - and no plan file is reported lost: %r"
              % ((len(clean[0]), clean[1:]),),
              len(clean) == 3 and len(clean[0]) == 1 and clean[2] == []
              and clean[1] == [])
        check("pw3 A TIP SHARD THAT WILL NOT READ is reported with its file - "
              "`<branch>:<path>` - in the landing's notes and in what was "
              "lost, and no record of it is read: %r" % ((torn,),),
              len(torn) == 3 and torn[0] == []
              and torn[2] == ["audit/p1-demo:docs/audit/phases/P1.json"]
              and any("audit/p1-demo:docs/audit/phases/P1.json" in n
                      and "could not be read" in n for n in torn[1]))
        git("checkout", "-q", "main")
        code, text = _close(mpath, root, "--keep-branch")
        check("pw4 ...and the landing of the phase that shard holds is refused "
              "naming it - the record that read lost may be its newest run - "
              "and nothing lands: exit %r, landed %r, %r"
              % (code, _landed(git), text[:500]),
              code == 1 and not _landed(git)
              and "audit/p1-demo:docs/audit/phases/P1.json" in text)
    finally:
        if root:
            _harness.remove_tree(root)
    _spelled_plan_cases(check)
    _unresolved_ref_cases(check)


def _pw_spelled(name, status, malformed=False, drop_index=False):
    """`(exit, text)` of close-phase, dry, run as its own process from a
    symlinked spelling of the project with the plan named relative to it.
    The branch commits an older green in the ledger - the declared files'
    digest beside it, so it would bind - and P1's newer run, `status`, as
    the record its shard holds (not the record's shape when `malformed`);
    `drop_index` takes the plan's index out of the tip, the disk keeping it."""
    import tempfile
    import _evidence_io as E
    import _tree_stamp as T
    root = link_dir = None
    try:
        root, mpath, git = _record_landing_fixture(name, [(1, status)],
                                                   ("src.txt",))
        digest = T.scope_digest(root, ["src.txt"])[0]
        ev = E.evidence_dir(root)
        os.makedirs(ev, exist_ok=True)
        with open(os.path.join(ev, "2026-09.pw.jsonl"), "w") as fh:
            fh.write(json.dumps({
                "runId": "cr-0", "ts": "2026-09-01T00:00:00Z",
                "scope": "phase", "phaseId": "P1", "status": "passed",
                "gateSource": "phase", "steps": [{"name": "test"}],
                "testedState": {"scopeDigest": digest}}) + "\n")
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        if malformed:
            with open(shard) as fh:
                body = json.load(fh)
            body[E.RECORD_KEY]["steps"] = 5
            with open(shard, "w") as fh:
                json.dump(body, fh)
        git("add", "-A")
        git("commit", "-q", "-m", "runs")
        if drop_index:
            # The tip holds none of the index; the parent's checkout does.
            git("rm", "-q", "docs/audit/audit-plan.json")
            git("commit", "-q", "-m", "the index out of the tip")
        moved = git("checkout", "-q", "main")
        if moved.returncode != 0 or not os.path.isfile(mpath):
            raise RuntimeError("the fixture did not reach main with the plan "
                               "on disk: %r" % (moved.stderr,))
        link_dir = tempfile.mkdtemp(prefix="closephase-spelled-")
        spelled = os.path.join(link_dir, "project")
        os.symlink(root, spelled)
        env = dict((k, v) for k, v in os.environ.items()
                   if k != "CLAUDE_PROJECT_DIR")
        done = subprocess.run(
            [sys.executable, M.__file__, "docs/audit/audit-plan.json", "P1",
             "--project", spelled, "--dry-run", "--keep-branch"],
            cwd=spelled, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT)
        return done.returncode, done.stdout.decode("utf-8", "replace")
    finally:
        for path in (link_dir, root):
            if path:
                _harness.remove_tree(path)


def _spelled_plan_cases(check):
    """(pw5-pw8) The plan's place in the repository is asked of real paths:
    a project named through a symlink, with the plan named relative to it,
    reads the records the tip commits - and a tip whose plan cannot be read
    refuses rather than binding on the ledger alone."""
    refusal = _symlink_refusal()
    labels = ("pw5", "pw6", "pw7", "pw8")
    if refusal is not None:
        for label in labels:
            _harness.skip(check, label, "os.symlink cannot make a link here "
                          "(%s)" % (refusal,), True)
        return
    red = _pw_spelled("closephase-spelled-red", "failed")
    check("pw5 RED-FIRST: through a symlinked spelling with a relative plan, "
          "the tip's newer red record refuses the landing naming it, never "
          "the older green the ledger holds: exit %r, %r"
          % (red[0], red[1][-500:]),
          red[0] == 1 and "cr-1" in red[1] and "`failed`" in red[1]
          and "bound to run" not in red[1])
    lost = _pw_spelled("closephase-spelled-lost", "failed", malformed=True)
    check("pw6 RED-FIRST: ...and the tip's record that will not read refuses "
          "naming the record, never binding on the older green: exit %r, %r"
          % (lost[0], lost[1][-500:]),
          lost[0] == 1 and "could not be read" in lost[1]
          and "bound to run" not in lost[1])
    green = _pw_spelled("closephase-spelled-green", "passed")
    check("pw7 ALLOW: ...and a newer green record there lands, bound to that "
          "record's run, so the refusals above are about the red and the "
          "unreadable record: exit %r, %r" % (green[0], green[1][-500:]),
          green[0] == 0 and "bound to run cr-1" in green[1])
    gone = _pw_spelled("closephase-spelled-noindex", "failed", drop_index=True)
    check("pw8 RED-FIRST: a tip that holds none of the plan's index - the "
          "disk still holding it - refuses naming the file, never binding on "
          "the ledger's green the tip's records were not read beside: exit "
          "%r, %r" % (gone[0], gone[1][-500:]),
          gone[0] == 1 and "audit/p1-demo:docs/audit/audit-plan.json"
          in gone[1] and "bound to run" not in gone[1])


def _unresolved_ref_cases(check):
    """(pw9) A ref git cannot resolve says nothing about whether the plan is
    versioned: `plan_versioned` answers None, never False - and the tip's
    unreadable records are then refused, never read off the disk's copy."""
    root = None
    try:
        root, mpath, git = _record_landing_fixture(
            "closephase-unresolved-ref", [(1, "failed")], ("src.txt",))
        # The TIP's shard will not parse; the disk's copy, uncommitted, does.
        shard = os.path.join(root, "docs", "audit", "phases", "P1.json")
        with open(shard) as fh:
            good = fh.read()
        with open(shard, "w") as fh:
            fh.write("{ not json")
        git("add", "-A")
        git("commit", "-q", "-m", "a shard that will not parse at the tip")
        with open(shard, "w") as fh:
            fh.write(good)
        unknown = M.plan_versioned(root, mpath, ("no-such-parent",))
        known = M.plan_versioned(root, mpath, ("audit/p1-demo",))
        mixed = M.plan_versioned(root, mpath, ("no-such-parent",
                                               "audit/p1-demo"))
        rows, _notes, lost = M.branch_records(
            root, root, "audit/p1-demo", None, mpath,
            refs=("no-such-parent",))
        check("pw9 RED-FIRST: a parent ref git cannot resolve leaves whether "
              "the plan is versioned unanswered (None, never False), so a "
              "tip whose shard will not parse is refused, naming the tip's "
              "file, rather than read off the disk's copy: unknown %r, known "
              "%r, mixed %r, rows %r, lost %r"
              % (unknown, known[0], mixed[0],
                 [r.get("runId") for r, _l in rows], lost[:2]),
              unknown[0] is None and "no-such-parent" in unknown[1]
              and known[0] is True and mixed[0] is True
              and any(str(e).startswith("audit/p1-demo:") for e in lost)
              and "cr-1" not in [r.get("runId") for r, _l in rows])
    except Exception as exc:                                   # noqa: BLE001
        check("pw9 the unresolved-ref case ran to its end (%s: %s)"
              % (type(exc).__name__, exc), False)
    finally:
        if root:
            _harness.remove_tree(root)


def _landing_cases(check):
    """THE HEAD IT WOULD MERGE, not the tree `--project` names; and a sign-off
    that chose to stand on no run, honoured for the green it set aside and not
    for a red recorded after it."""
    def run_case(name, build, act):
        root = None
        try:
            root, mpath, git = build()
            act(root, mpath, git)
        finally:
            if root:
                _harness.remove_tree(root)

    def from_parent(rows, files, label, expect_refused):
        def build():
            return _landing_fixture(label, rows, files=files)

        def act(root, mpath, git):
            # The main tree goes back to the parent: --project is now a tree
            # holding none of the branch's rows and none of its files.
            git("checkout", "-q", "main")
            # --keep-branch: with no worktree holding the branch the default
            # deletes it once landed, and the ancestry asked below needs it.
            code, text = _close(mpath, root, "--keep-branch")
            if expect_refused:
                check("cr11 RED-FIRST: run from the PARENT's tree, a phase whose "
                      "branch carries a red after its green refuses, naming the "
                      "red read at the branch tip, and lands nothing: exit %r, "
                      "landed %r, %r" % (code, _landed(git), text[:300]),
                      code == 1 and not _landed(git) and "cr-1" in text)
            else:
                check("cr12 ALLOW: run from the parent's tree, a green newest "
                      "verdict at the branch tip lands, BOUND - the digest taken "
                      "over the tip's declared files, not the parent's: exit %r, "
                      "landed %r, %r" % (code, _landed(git), text[:400]),
                      code == 0 and _landed(git)
                      and "gate: bound to run cr-1" in text)
        run_case(label, build, act)

    from_parent([(0, "passed"), (1, "failed")], (), "closephase-tip-red", True)
    from_parent([(0, "failed"), (1, "passed")], ("src.txt",),
                "closephase-tip-green", False)

    def uncommitted(root, mpath, git):
        _write_rows(root, ["failed"], first=1)
        code, text = _close(mpath, root)
        check("cr13 RED-FIRST: a red recorded in the tree holding the branch and "
              "NOT committed still counts - the union of the tip and that tree: "
              "exit %r, landed %r, %r" % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-1" in text)
    run_case("closephase-uncommitted-red",
             lambda: _landing_fixture("closephase-uncommitted-red",
                                      [(0, "passed")]), uncommitted)

    def honoured(root, mpath, git):
        code, text = _close(mpath, root)
        check("cr14 RED-FIRST: a sign-off recorded with --no-evidence-reason over "
              "an older green whose files changed since lands - the stale green "
              "is not the verdict it stood on - and says so: exit %r, landed %r, "
              "%r" % (code, _landed(git), text[:400]),
              code == 0 and _landed(git) and "--no-evidence-reason" in text
              and "have changed since it was measured" in text)
    run_case("closephase-noevidence-stale",
             lambda: _landing_fixture("closephase-noevidence-stale",
                                      [(0, "passed")], files=("src.txt",),
                                      reason="graded by hand", verdict_hour=5,
                                      change_after=True), honoured)

    def red_after(root, mpath, git):
        code, text = _close(mpath, root)
        check("cr15 SECOND DIRECTION: a red recorded AFTER that sign-off still "
              "refuses - newer evidence it never saw: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-6" in text)
    run_case("closephase-noevidence-red-after",
             lambda: _landing_fixture("closephase-noevidence-red-after",
                                      [(0, "passed"), (6, "failed")],
                                      files=("src.txt",), reason="graded by hand",
                                      verdict_hour=5), red_after)

    def red_before(root, mpath, git):
        code, text = _close(mpath, root)
        check("cr16 ...and a red the sign-off came AFTER, it chose to stand over: "
              "it lands: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 0 and _landed(git))
    run_case("closephase-noevidence-red-before",
             lambda: _landing_fixture("closephase-noevidence-red-before",
                                      [(0, "passed"), (1, "failed")],
                                      files=("src.txt",), reason="graded by hand",
                                      verdict_hour=5), red_before)

    def no_moment(root, mpath, git):
        code, text = _close(mpath, root)
        check("cr17 a no-evidence sign-off whose journal row cannot be found "
              "refuses on any red - with no moment, the side that cannot land "
              "over an unanswered red: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-1" in text)
    run_case("closephase-noevidence-no-moment",
             lambda: _landing_fixture("closephase-noevidence-no-moment",
                                      [(0, "passed"), (1, "failed")],
                                      files=("src.txt",), reason="graded by hand"),
             no_moment)

    import _evidence_io as EV
    import _tree_stamp as TS

    def _row(root, run_id, hour, status, phase_id="P1", files=()):
        """One ledger row appended in the tree holding the branch, uncommitted,
        carrying the declared files' digest as they stand on disk."""
        with open(os.path.join(EV.evidence_dir(root), "2026-09.cr.jsonl"),
                  "a") as fh:
            fh.write(json.dumps({
                "runId": run_id, "ts": "2026-09-01T0%d:00:00Z" % hour,
                "scope": "phase", "phaseId": phase_id, "status": status,
                "gateSource": "phase", "steps": [{"name": "test"}],
                "testedState": {"scopeDigest": TS.scope_digest(
                    root, list(files))[0] if files else None}}) + "\n")

    def green_over_dirty(root, mpath, git):
        with open(os.path.join(root, "src.txt"), "w") as fh:
            fh.write("uncommitted - never at the tip\n")
        _row(root, "cr-1", 1, "passed", files=("src.txt",))
        code, text = _close(mpath, root)
        check("cr19 RED-FIRST: a green recorded over an UNCOMMITTED declared "
              "change refuses - the tip that would land is not what it measured: "
              "exit %r, landed %r, %r" % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-1" in text
              and "have changed since it was measured" in text)
        check("cr19b ...and the refusal names the uncommitted declared file and "
              "says to commit or revert it before recording - recording again "
              "over the same dirt measures what the tip still lacks, so the "
              "bare remedy loops: %r" % (text[-500:],),
              "src.txt hold uncommitted" in text and "commit or revert" in text)
    run_case("closephase-green-over-dirty",
             lambda: _landing_fixture("closephase-green-over-dirty",
                                      [(0, "passed")], files=("src.txt",)),
             green_over_dirty)

    def dirty_after_green(root, mpath, git):
        with open(os.path.join(root, "src.txt"), "w") as fh:
            fh.write("an edit after the green, not committed\n")
        code, text = _close(mpath, root)
        check("cr20 SECOND DIRECTION: a green at the tip with a dirty declared "
              "edit after it lands - the dirt does not land, so it does not "
              "decide: exit %r, landed %r, %r" % (code, _landed(git), text[:300]),
              code == 0 and _landed(git) and "gate: bound to run cr-0" in text)
    def committed_after_green(root, mpath, git):
        code, text = _close(mpath, root)
        check("cr19c THE TWIN: a green over files changed since in a COMMIT - "
              "nothing uncommitted - refuses with the plain remedy and names no "
              "uncommitted file: a clause written into every moved digest would "
              "send the operator to commit what is already committed: exit %r, %r"
              % (code, text[-400:]),
              code == 1 and not _landed(git)
              and "have changed since it was measured" in text
              and "commit or revert" not in text and "uncommitted" not in text)
    run_case("closephase-committed-after-green",
             lambda: _landing_fixture("closephase-committed-after-green",
                                      [(0, "passed")], files=("src.txt",),
                                      change_after=True),
             committed_after_green)

    run_case("closephase-dirty-after-green",
             lambda: _landing_fixture("closephase-dirty-after-green",
                                      [(0, "passed")], files=("src.txt",)),
             dirty_after_green)

    def member_own_red(root, mpath, git):
        _row(root, "cr-m", 3, "failed", phase_id="P2")
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("cr7b RED-FIRST: a red recorded on a group MEMBER alone, after the "
              "carrier's green that grades the group, refuses that member's "
              "landing and merges nothing: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-m" in text)
    run_case("closephase-member-own-red",
             lambda: _red_fixture("closephase-member-own-red", ["passed"],
                                  member=True), member_own_red)

    def member_old_red(root, mpath, git):
        _row(root, "cr-m", 0, "failed", phase_id="P2")
        _write_rows(root, ["passed"], first=1)
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        check("cr7c SECOND DIRECTION: a member's red OLDER than the carrier's "
              "green that grades the group does not refuse: exit %r, landed %r"
              % (code, _landed(git)), code == 0 and _landed(git))
    run_case("closephase-member-old-red",
             lambda: _red_fixture("closephase-member-old-red", [],
                                  member=True), member_old_red)

    # LAST: it calls helpers that exist only with the fix, so on code without
    # it this is where the run stops, after every case above has been graded.
    import _verdict_binding as VB
    nowhere = _harness.fixture_root("closephase-nowhere")
    try:
        texts, _notes = M.branch_texts(nowhere, nowhere, "audit/p1-demo", None,
                                       os.path.join(nowhere, "docs", "audit",
                                                    "evidence"))
        bound = VB.binding(nowhere, {"phaseId": "P1"}, ["test"], "phase", [],
                           os.path.join(nowhere, "docs", "audit",
                                        "audit-plan.json"),
                           "run the gate", "no gate", texts=texts)
        check("cr18 RED-FIRST: a branch tip git cannot read and no worktree "
              "holding the branch is UNREADABLE, never no run - it refuses a "
              "close: texts %r, arm %r" % (texts, bound.get("arm")),
              texts and all(t is None for _l, t in texts)
              and bound.get("arm") == VB.ARM_UNREADABLE
              and VB.close_refusal(bound) == bound.get("sentence"))
        # The worktree holding the branch exists, but its evidence directory
        # does not: it lists nothing, which is no reading at all.
        texts, _notes = M.branch_texts(nowhere, nowhere, "audit/p1-demo",
                                       {"path": nowhere},
                                       os.path.join(nowhere, "docs", "audit",
                                                    "evidence"))
        check("cr21 RED-FIRST: a tip git cannot read and a holding worktree "
              "whose evidence directory lists nothing is UNREADABLE too, never "
              "no run: %r" % (texts,),
              texts and all(t is None for _l, t in texts))
    finally:
        _harness.remove_tree(nowhere)
    _scratch_cases(check)


def _tip_temps():
    import tempfile
    return set(n for n in os.listdir(tempfile.gettempdir())
               if n.startswith("close-phase-tip-"))


def _scratch_cases(check):
    """`tip_scope`'s scratch repository: it never outlives a failure, and the
    operator's git config never decides what it holds."""
    root = None
    try:
        root, mpath, git = _landing_fixture("closephase-tip-scratch",
                                            [(0, "passed")], files=("src.txt",))
        before = _tip_temps()

        def refuse_to_write(*_a, **_k):
            raise IOError("a write the disk refused")
        M.open = refuse_to_write
        try:
            raised, got = None, None
            try:
                got = M.tip_scope(root, root, "audit/p1-demo", ["src.txt"])
            except Exception as exc:
                raised = exc
        finally:
            del M.open
        check("cr22 RED-FIRST: a write that raises inside tip_scope answers None, "
              "raises nothing and leaves no scratch directory behind: got %r, "
              "raised %r, left %r" % (got, raised, sorted(_tip_temps() - before)),
              got is None and raised is None and not (_tip_temps() - before))

        # A declared DIRECTORY whose file matches the operator's global
        # excludes: without isolation the scratch `add` skips it, and the digest
        # reads the directory as holding nothing.
        os.makedirs(os.path.join(root, "lib"))
        with open(os.path.join(root, "lib", "x.txt"), "w") as fh:
            fh.write("tracked, and matched by a global exclude\n")
        git("add", "-A")
        git("commit", "-q", "-m", "lib")
        home = os.path.join(root, ".fake-global")
        os.makedirs(home)
        with open(os.path.join(home, "ignore"), "w") as fh:
            fh.write("*.txt\n")
        with open(os.path.join(home, "config"), "w") as fh:
            fh.write("[core]\n\texcludesFile = %s\n"
                     % (os.path.join(home, "ignore").replace(os.sep, "/"),))
        saved = os.environ.get("GIT_CONFIG_GLOBAL")
        os.environ["GIT_CONFIG_GLOBAL"] = os.path.join(home, "config")
        try:
            scratch = M.tip_scope(root, root, "audit/p1-demo", ["lib"])
        finally:
            if saved is None:
                os.environ.pop("GIT_CONFIG_GLOBAL", None)
            else:
                os.environ["GIT_CONFIG_GLOBAL"] = saved
        try:
            listed = (_fixture_git(scratch)("ls-files").stdout.decode()
                      if scratch else "")
        finally:
            if scratch:
                _harness.remove_tree(scratch)
        check("cr23 RED-FIRST: a tracked file matching the operator's global "
              "excludes is still in the scratch repository the digest reads: "
              "%r" % (listed,), "lib/x.txt" in listed)
    finally:
        if root:
            _harness.remove_tree(root)


def _checked_out_fixture(name, attributes, declared, change_after=False):
    """`(root, mpath, git, working)` - P1 on `audit/p1-demo` declaring `declared`,
    whose green was recorded over `src.txt` AS CHECKED OUT: the file is removed
    and checked out again under the branch's `.gitattributes` (`attributes`, or
    none) before the digest is taken, so the bytes the recorder hashed are the
    checkout's, not the blob's. `working` is those bytes. `change_after` commits
    a different `src.txt` after the green, so it no longer binds."""
    import _evidence_io as E
    import _tree_stamp as T
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    phase["testGate"] = ["test"]
    phase["tasks"][0]["files"] = list(declared)
    mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    if attributes:
        with open(os.path.join(root, ".gitattributes"), "w") as fh:
            fh.write(attributes)
    src = os.path.join(root, "src.txt")
    with open(src, "wb") as fh:
        fh.write(b"line one\nline two\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    os.remove(src)
    git("checkout", "--", "src.txt")
    with open(src, "rb") as fh:
        working = fh.read()
    digest = T.scope_digest(root, list(declared))[0]
    ev = E.evidence_dir(root)
    os.makedirs(ev, exist_ok=True)
    with open(os.path.join(ev, "2026-09.cr.jsonl"), "w") as fh:
        fh.write(json.dumps({
            "runId": "cr-0", "ts": "2026-09-01T00:00:00Z", "scope": "phase",
            "phaseId": "P1", "status": "passed", "gateSource": "phase",
            "steps": [{"name": "test"}],
            "testedState": {"scopeDigest": digest}}) + "\n")
    git("add", "-A")
    git("commit", "-q", "-m", "gate")
    if change_after:
        with open(src, "wb") as fh:
            fh.write(b"line one\nchanged after the gate measured it\n")
        git("add", "-A")
        git("commit", "-q", "-m", "more work")
    return root, mpath, git, working


def _checked_out_cases(check):
    """THE TIP IS DIGESTED AS A CHECKOUT WRITES IT, and a declared entry as the
    recorder's digest reads it. Each allow case has a twin whose declared file
    changed after the green, so a reading that made every digest agree - both
    sides missing, say - goes red there instead of passing here."""
    def run(name, attributes, declared, change_after):
        root = None
        try:
            root, mpath, git, working = _checked_out_fixture(
                name, attributes, declared, change_after)
            git("checkout", "-q", "main")
            code, text = _close(mpath, root, "--keep-branch")
            return code, text, _landed(git), working
        finally:
            if root:
                _harness.remove_tree(root)

    crlf = "* text eol=crlf\n"
    code, text, landed, working = run("closephase-crlf", crlf, ["src.txt"], False)
    check("cr24 RED-FIRST: a branch whose .gitattributes says eol=crlf over LF "
          "blobs, with its green recorded over the checked-out (CRLF) file, "
          "lands BOUND - the tip is digested as a checkout writes it, not as "
          "the blob holds it: working %r, exit %r, landed %r, %r"
          % (working, code, landed, text[:400]),
          working == b"line one\r\nline two\r\n" and code == 0 and landed
          and "gate: bound to run cr-0" in text)
    code, text, landed, _w = run("closephase-crlf-moved", crlf, ["src.txt"], True)
    check("cr25 SECOND DIRECTION: the same eol=crlf branch whose declared file "
          "changed after the green still refuses as moved: exit %r, landed %r, "
          "%r" % (code, landed, text[:300]),
          code == 1 and not landed
          and "have changed since it was measured" in text)

    code, text, landed, _w = run("closephase-suffix", None, ["src.txt:1-2"],
                                 False)
    check("cr26 RED-FIRST: a phase declaring 'src.txt:1-2' whose file did not "
          "change lands BOUND - the line-range suffix is stripped before the "
          "tip is listed, as the recorder's digest strips it: exit %r, landed "
          "%r, %r" % (code, landed, text[:400]),
          code == 0 and landed and "gate: bound to run cr-0" in text)
    code, text, landed, _w = run("closephase-suffix-moved", None,
                                 ["src.txt:1-2"], True)
    check("cr27 SECOND DIRECTION: the same suffixed declaration whose file "
          "changed after the green refuses as moved - the suffix is not read "
          "as a file missing on both sides: exit %r, landed %r, %r"
          % (code, landed, text[:300]),
          code == 1 and not landed
          and "have changed since it was measured" in text)


def _symlink_refusal():
    """Why `os.symlink` cannot make a link here, or None when it can."""
    import tempfile
    probe = tempfile.mkdtemp(prefix="closephase-symlink-probe-")
    try:
        os.symlink("target", os.path.join(probe, "link"))
        return None
    except (OSError, NotImplementedError, AttributeError) as exc:
        return "%s: %s" % (type(exc).__name__, exc)
    finally:
        _harness.remove_tree(probe)


def _symlink_fixture(name, change_after, plain_links=False, declared="link"):
    """`(root, mpath, git)` - P1 declaring `declared`, a committed symbolic link
    to `t.txt`, with its green recorded over the working tree: the recorder's
    digest follows the link and hashes `t.txt`'s bytes. `change_after` commits
    a different `t.txt` after the green. `plain_links` sets the repository's
    `core.symlinks` to false, the default of git on Windows, under which a
    checkout writes a link as a plain file holding its target's path."""
    import _evidence_io as E
    import _tree_stamp as T
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    if plain_links:
        git("config", "core.symlinks", "false")
    phase = _signed_phase("P1", "audit/p1-demo")
    phase["testGate"] = ["test"]
    phase["tasks"][0]["files"] = [declared]
    mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "t.txt"), "wb") as fh:
        fh.write(b"the bytes the link leads to\n")
    os.symlink("t.txt", os.path.join(root, declared))
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    digest = T.scope_digest(root, [declared])[0]
    ev = E.evidence_dir(root)
    os.makedirs(ev, exist_ok=True)
    with open(os.path.join(ev, "2026-09.cr.jsonl"), "w") as fh:
        fh.write(json.dumps({
            "runId": "cr-0", "ts": "2026-09-01T00:00:00Z", "scope": "phase",
            "phaseId": "P1", "status": "passed", "gateSource": "phase",
            "steps": [{"name": "test"}],
            "testedState": {"scopeDigest": digest}}) + "\n")
    git("add", "-A")
    git("commit", "-q", "-m", "gate")
    if change_after:
        with open(os.path.join(root, "t.txt"), "wb") as fh:
            fh.write(b"changed after the gate measured it\n")
        git("add", "-A")
        git("commit", "-q", "-m", "more work")
    return root, mpath, git


def _symlink_cases(check):
    """A DECLARED LINK IS DIGESTED THROUGH IT, as the recorder's file hash
    follows it: the tip must hand the digest the target's bytes, not the
    link's target text."""
    refused = _symlink_refusal()
    if refused is not None:
        for label in ("cr28", "cr29", "cr30", "cr31"):
            _harness.skip(check, label, "os.symlink is refused here (%s)"
                          % (refused,), True)
        return

    def run(name, change_after, plain_links=False, declared="link"):
        root = None
        try:
            root, mpath, git = _symlink_fixture(name, change_after, plain_links,
                                                declared)
            git("checkout", "-q", "main")
            code, text = _close(mpath, root, "--keep-branch")
            return code, text, _landed(git)
        finally:
            if root:
                _harness.remove_tree(root)

    code, text, landed = run("closephase-symlink", False)
    check("cr28 RED-FIRST: a declared symbolic link to a file that did not "
          "change lands BOUND - the tip hands the digest the bytes following "
          "the link reads: exit %r, landed %r, %r" % (code, landed, text[:400]),
          code == 0 and landed and "gate: bound to run cr-0" in text)
    code, text, landed = run("closephase-symlink-moved", True)
    check("cr29 SECOND DIRECTION: the same link whose TARGET changed after the "
          "green refuses as moved: exit %r, landed %r, %r"
          % (code, landed, text[:300]),
          code == 1 and not landed
          and "have changed since it was measured" in text)
    # The same pair under `core.symlinks=false`: the tip's checkout writes the
    # link as a plain file holding `t.txt`, so a tip that asked the file system
    # whether `link` is a link hashed that path text and refused every green.
    code, text, landed = run("closephase-symlink-plain", False, True)
    check("cr30 a declared symbolic link lands BOUND where git checks links "
          "out as plain files - the link is read from the tree's mode, not "
          "from what the checkout wrote: exit %r, landed %r, %r"
          % (code, landed, text[:400]),
          code == 0 and landed and "gate: bound to run cr-0" in text)
    code, text, landed = run("closephase-symlink-plain-moved", True, True)
    check("cr31 SECOND DIRECTION: under the same setting, a link whose TARGET "
          "changed after the green still refuses as moved: exit %r, landed "
          "%r, %r" % (code, landed, text[:300]),
          code == 1 and not landed
          and "have changed since it was measured" in text)
    # A declared name beginning with `:` is git's pathspec-magic prefix: read as
    # a pathspec, `:colon-link` names `colon-link`, the link is not found at the
    # tip and its digest is the link's text rather than the bytes it leads to.
    refused = _colon_name_refusal()
    if refused is not None:
        _harness.skip(check, "cr32", "a file name beginning with ':' cannot be "
                      "made here (%s)" % (refused,), True)
        return
    code, text, landed = run("closephase-symlink-colon", False, False,
                             ":colon-link")
    check("cr32 a declared link whose name begins with ':' lands BOUND - every "
          "path is handed to git literally, never as pathspec magic: exit %r, "
          "landed %r, %r" % (code, landed, text[:400]),
          code == 0 and landed and "gate: bound to run cr-0" in text)


def _colon_name_refusal():
    """Why a file named with a leading `:` cannot be made here, or None."""
    import tempfile
    probe = tempfile.mkdtemp(prefix="closephase-colon-probe-")
    try:
        open(os.path.join(probe, ":probe"), "w").close()
        return None
    except OSError as exc:
        return "%s: %s" % (type(exc).__name__, exc)
    finally:
        _harness.remove_tree(probe)


def _override_rows(project):
    """The rows a close over its verdict left, whole - their details are the
    claim."""
    import _journal_io
    return [r for r in _journal_io.read_all(project)
            if r.get("action") == _OVERRIDE_ACTION]


def _close(mpath, root, *extra):
    """`(exit, text)` of one close-phase run."""
    lines = []
    code = M.main([mpath, "P1", "--project", root] + list(extra),
                  out=lines.append)
    return code, "\n".join(lines)


def _landed(git):
    """Whether the phase's work is on `main`. A landing that switched the main
    worktree to the parent also deletes the branch, so with the branch gone the
    work is read off `main`'s own history: the fixtures commit it as `work`."""
    if _has_ref(git, "audit/p1-demo"):
        return git("merge-base", "--is-ancestor", "audit/p1-demo",
                   "main").returncode == 0
    return "work" in git("log", "--format=%s", "main").stdout.decode().split("\n")


def _override_cases(check):
    """THE PROBE SEQUENCE: a green the sign-off was bound to, a red recorded after
    it, then the close. The newer red is newer evidence about the work being
    landed, and the merge used to go ahead over it."""
    root = None
    try:
        root, mpath, git = _red_fixture("closephase-over-red",
                                        ["passed", "failed"])
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("cr1 RED-FIRST: a red phase-gate run recorded after the green the "
              "sign-off was bound to makes close-phase refuse, name the row, and "
              "land nothing: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-1" in text
              and "`failed`" in text and "--override-verdict" in text
              and not _merged_at(mpath))
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--override-verdict",
                       "the red was a runner outage", "--keep-branch"],
                      out=lines.append)
        rows = _override_rows(root)
        check("cr2 RED-FIRST: an explicit --override-verdict lands it and journals "
              "the exception - ONE row naming the phase, the red run and the "
              "reason: exit %r, landed %r, rows %r"
              % (code, _landed(git), rows),
              code == 0 and _landed(git) and len(rows) == 1
              and (rows[0].get("details") or {}).get("runId") == "cr-1"
              and (rows[0].get("details") or {}).get("phaseId") == "P1"
              and (rows[0].get("details") or {}).get("reason")
              == "the red was a runner outage")
        # ALREADY LANDED: the branch is kept and the parent holds it, a later
        # red is recorded, and the re-runs that stamp or clean up must finish.
        _write_rows(root, ["failed"], first=2)
        code, text = _close(mpath, root, "--override-verdict", "again",
                            "--keep-branch")
        check("cr5 a re-run over a landed branch with the override writes NO "
              "second row - one row per actual merge: exit %r, rows %d, %r"
              % (code, len(_override_rows(root)), text[:300]),
              code == 0 and len(_override_rows(root)) == 1)
        code, text = _close(mpath, root)
        check("cr6 RED-FIRST: a re-run over a landed branch with a red recorded "
              "after is not refused - the landing happened, and the cleanup it "
              "prints could otherwise never finish; the verdict is said: exit "
              "%r, %r" % (code, text[:300]),
              code == 0 and "REFUSED" not in text and "already landed" in text
              and "`failed`" in text and "run cr-" in text and len(_override_rows(root)) == 1)
    finally:
        if root:
            _harness.remove_tree(root)
    root = None
    try:
        root, mpath, git = _red_fixture("closephase-group-member",
                                        ["passed", "failed"], member=True)
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("cr7 RED-FIRST: a group member whose carrier holds a red after its "
              "green refuses, naming the carrier's run, and lands nothing - its "
              "own ledger holds no row, and reading that as no verdict merged "
              "the whole branch: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "cr-1" in text)
    finally:
        if root:
            _harness.remove_tree(root)
    root = None
    try:
        root, mpath, git = _red_fixture("closephase-dry-override",
                                        ["passed", "failed"])
        code, text = _close(mpath, root, "--dry-run", "--override-verdict", "x")
        check("cr8 --dry-run with the override merges nothing and writes no "
              "row, saying so: exit %r, landed %r, rows %d, %r"
              % (code, _landed(git), len(_override_rows(root)), text[:300]),
              code == 0 and not _landed(git) and not _override_rows(root)
              and "a dry run writes nothing" in text)
        os.makedirs(os.path.join(root, ".claude"), exist_ok=True)
        with open(os.path.join(root, ".claude", "audit.config.json"), "w") as fh:
            json.dump({"manifestPath": "docs/audit/audit-plan.json",
                       "journal": {"enabled": False}}, fh)
        code, text = _close(mpath, root, "--override-verdict", "x")
        check("cr9 RED-FIRST: journal.enabled false with the override exits 1 "
              "and lands nothing - an override recorded nowhere is a gate "
              "quietly removed: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 1 and not _landed(git) and "journal.enabled" in text
              and not _merged_at(mpath))
    finally:
        if root:
            _harness.remove_tree(root)
    root = None
    try:
        root, mpath, git = _red_fixture("closephase-journal-unwritable",
                                        ["passed", "failed"])
        import _journal_io
        jdir = _journal_io.journal_dir(root)
        if os.path.isdir(jdir):
            _harness.remove_tree(jdir)
        with open(jdir, "w") as fh:
            fh.write("a file where the journal directory goes\n")
        code, text = _close(mpath, root, "--override-verdict", "x")
        check("cr10 RED-FIRST: a journal the row cannot be written to, with the "
              "override, exits 1, lands nothing and stamps nothing: exit %r, "
              "landed %r, mergedAt %r, %r"
              % (code, _landed(git), _merged_at(mpath), text[:300]),
              code == 1 and not _landed(git) and not _merged_at(mpath)
              and "could NOT be written" in text)
    finally:
        if root:
            _harness.remove_tree(root)
    root = None
    try:
        root, mpath, git = _red_fixture("closephase-green-newest",
                                        ["failed", "passed"])
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("cr3 ALLOW: a green newest verdict closes with no flag, says the "
              "run it is bound to, and journals no exception: exit %r, landed "
              "%r, %r" % (code, _landed(git), text[:300]),
              code == 0 and _landed(git) and "gate: bound to run cr-1" in text
              and not _override_rows(root))
    finally:
        if root:
            _harness.remove_tree(root)
    root = None
    try:
        root, mpath, git = _red_fixture("closephase-no-gate", [], gate=())
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("cr4 ALLOW: a phase no gate measures closes, in the no-gate arm's "
              "own sentence: exit %r, landed %r, %r"
              % (code, _landed(git), text[:300]),
              code == 0 and _landed(git)
              and "gate: phase P1 declares no gate" in text)
    finally:
        if root:
            _harness.remove_tree(root)


def _composed_cases(check):
    """A phase with no recorded branch: the name close-phase asks git about was
    composed, and a composed name that is not a branch is a question for the
    operator, not an unanswerable ancestry."""
    import _branch
    root = _harness.fixture_root("closephase-composed")
    try:
        git = _fixture_git(root)
        _init_fixture_repo(git)
        git("config", "user.name", "Zed Quill")
        meta = {"developmentBranch": "main"}
        phase = _signed_phase("P1", None)
        mpath = _write_plan(root, meta, [phase])
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        composed = _branch.phase_answer(meta, phase, "Zed Quill")["branch"]
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("cn1 a phase recording NO branch, whose composed name %r is not a "
              "branch here, is refused with the reason - the name was composed "
              "because none is recorded - and asked for --branch, instead of an "
              "ancestry that 'could not be established': exit %r, %r"
              % (composed, code, text[:300]),
              code == M.E_FAIL and "no branch is recorded" in text
              and composed in text and "--branch" in text
              and "could not be established" not in text)
        git("checkout", "-q", "-b", composed)
        with open(os.path.join(root, "work.txt"), "w") as fh:
            fh.write("work\n")
        git("add", "-A")
        git("commit", "-q", "-m", "work")
        git("checkout", "-q", "main")
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--keep-branch",
                       "--keep-worktree"], out=lines.append)
        text = "\n".join(lines)
        check("cn2 SECOND DIRECTION: when the composed name IS a branch, the phase "
              "lands on it as before - the refusal is for a name nothing holds, not "
              "for every composed one: exit %r, %r" % (code, text[:300]),
              code == M.E_OK and "no branch is recorded" not in text
              and git("merge-base", "--is-ancestor", composed,
                      "main").returncode == 0)
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--branch", "main"],
                      out=lines.append)
        text = "\n".join(lines)
        check("cn3 --branch naming the parent itself is refused with exit 1 and "
              "leaves the parent branch where it was: exit %r, %r"
              % (code, text[:300]),
              code == M.E_FAIL and "its own parent" in text
              and git("rev-parse", "--verify", "--quiet",
                      "refs/heads/main").returncode == 0)
    finally:
        _harness.remove_tree(root)


def _worktree_fixture(root, meta_extra=None, nested=False):
    """(main manifest, worktree dir, worktree manifest, git) - main on `main`, the
    phase on `audit/p1-demo` in a linked worktree the plugin created (its marker
    written), signed off, one commit ahead. `nested` puts the worktree under
    `<root>/.claude/worktrees/p1`, the layout Claude Code makes."""
    git = _fixture_git(root)
    _init_fixture_repo(git)
    meta = dict({"developmentBranch": "main"}, **(meta_extra or {}))
    mpath = _write_plan(root, meta, [_signed_phase("P1", "audit/p1-demo")])
    if nested:
        with open(os.path.join(root, ".gitignore"), "w") as fh:
            fh.write(".claude/worktrees/\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    wt = (os.path.join(root, ".claude", "worktrees", "p1") if nested
          else root + "-wt")
    git("worktree", "add", "-q", "-b", "audit/p1-demo", wt)
    wgit = _fixture_git(wt)
    with open(os.path.join(wt, "work.txt"), "w") as fh:
        fh.write("work\n")
    wgit("add", "-A")
    wgit("commit", "-q", "-m", "work")
    admin = wgit("rev-parse", "--git-dir").stdout.decode().strip()
    admin = admin if os.path.isabs(admin) else os.path.join(wt, admin)
    with open(os.path.join(admin, W.PROVENANCE_FILE), "w") as fh:
        json.dump({"createdBy": W.PROVENANCE_MARK, "phaseId": "P1",
                   "branch": "audit/p1-demo"}, fh)
    return mpath, wt, os.path.join(wt, "docs", "audit", "audit-plan.json"), git


def _merged_at(path):
    with open(path) as fh:
        return [p.get("mergedAt") for p in json.load(fh)["phases"]
                if p.get("id") == "P1"][0]


def _from_dirs(text):
    """Every directory a `From <dir>, run:` line in close-phase's output names."""
    return re.findall(r"\bFrom (.+?), run:", text)


def _same_dir(printed, want):
    """True when `printed` and `want` name one directory, however each is spelled.

    The printed directory is GIT'S spelling - on windows `C:/Users/...`, forward
    slashes, long names - while a fixture path is Python's, backslashes and
    possibly the 8.3 short form a runner's temp directory carries. Comparing the
    text asked whether the two programs spell alike, which is not the question;
    `realpath` resolves both to the one real spelling and `normcase` folds the
    case a windows path does not distinguish.
    """
    return (os.path.normcase(os.path.realpath(printed))
            == os.path.normcase(os.path.realpath(want)))


def _same_dir_cases(check):
    """The comparison sv3 relies on, pinned without a fixture.

    POSIX has neither 8.3 names nor a second separator, so the windows spelling
    that made a text comparison fail cannot be produced here. What can be is the
    same CLASS: one directory written two ways. Reverting `_same_dir` to a string
    comparison turns sv3b red on any platform.
    """
    base = os.path.abspath("closephase-same-dir")
    text = "  cleanup is not finished. From %s, run:" % (base + os.sep + ".",)
    froms = _from_dirs(text)
    check("sv3b a `From <dir>, run:` line naming the fixture in another spelling "
          "is read as that directory, while a sibling directory is not: %r"
          % (froms,),
          froms == [base + os.sep + "."] and _same_dir(froms[0], base)
          and not _same_dir(froms[0], base + "-other"))


def _surviving_copy_cases(check):
    """The landing stamp goes to the manifest of the tree the merge lands in, never
    to the copy inside the phase's own worktree - whichever path was passed."""
    for label, use_wt in (("worktree", True), ("main", False)):
        root = _harness.fixture_root("closephase-survivor-%s" % (label,))
        wt = None
        try:
            mpath, wt, wt_mpath, git = _worktree_fixture(root)
            lines = []
            code = M.main([wt_mpath if use_wt else mpath, "P1", "--project", root],
                          out=lines.append)
            text = "\n".join(lines)
            removed = not os.path.isdir(wt)
            if label == "worktree":
                check("sv1 given the WORKTREE's manifest from the main checkout, the "
                      "stamp lands in main's copy and nothing is written under the "
                      "worktree, so its removal succeeds: exit %r, main mergedAt %r, "
                      "worktree removed %r, %s"
                      % (code, _merged_at(mpath), removed, text[-400:]),
                      code == M.E_OK and bool(_merged_at(mpath)) and removed)
            else:
                check("sv2 SECOND DIRECTION: given main's own manifest the landing is "
                      "unchanged - main's copy stamped, the worktree removed: exit %r, "
                      "main mergedAt %r, worktree removed %r"
                      % (code, _merged_at(mpath), removed),
                      code == M.E_OK and bool(_merged_at(mpath)) and removed)
        finally:
            _harness.remove_tree(root)
            if wt and os.path.isdir(wt):
                _harness.remove_tree(wt)
    root = _harness.fixture_root("closephase-survivor-followup")
    wt = None
    here = os.getcwd()
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        lines = []
        os.chdir(wt)
        try:
            M.main([wt_mpath, "P1", "--project", wt, "--dry-run"], out=lines.append)
        finally:
            os.chdir(here)
        text = "\n".join(lines)
        follow = [ln.strip() for ln in lines if "close-phase.py" in ln]
        froms = _from_dirs(text)
        check("sv3 a dry-run standing inside the worktree prints a follow-up naming the "
              "SURVIVING manifest - main's - never the worktree's copy, from the main "
              "checkout: %r from %r" % (follow, froms),
              len(follow) == 1 and "docs/audit/audit-plan.json" in follow[0]
              and os.path.realpath(wt) not in follow[0] and wt not in follow[0]
              and len(froms) == 1 and _same_dir(froms[0], root))
        check("sv4 ...and the preview wrote nothing anywhere: %r"
              % (_merged_at(mpath),), _merged_at(mpath) is None
              and _merged_at(wt_mpath) is None)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)


def _head_merged_at(git, rel="docs/audit/audit-plan.json"):
    """`mergedAt` of P1 as the checkout's HEAD commits the plan, or None."""
    done = git("show", "HEAD:%s" % (rel,))
    if done.returncode != 0:
        return None
    return [p.get("mergedAt") for p in json.loads(done.stdout.decode())["phases"]
            if p.get("id") == "P1"][0]


def _crlf_trail_pending(name, committed, appended):
    """What `pending_beyond_stamp` says of a journal committed as `committed`
    bytes, the working copy then holding `appended` bytes after it - with the
    plan itself committed and unchanged, so the journal is all it can name."""
    root = _harness.fixture_root(name)
    try:
        git = _fixture_git(root)
        _init_fixture_repo(git)
        mpath = _write_plan(root, {"developmentBranch": "main"},
                            [_signed_phase("P1", "audit/p1-demo")])
        jdir = os.path.join(root, "docs", "audit", "journal")
        os.makedirs(jdir)
        jpath = os.path.join(jdir, "2026-10.s1.jsonl")
        with open(jpath, "wb") as fh:
            fh.write(committed)
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        with open(jpath, "wb") as fh:
            fh.write(appended)
        return M.pending_beyond_stamp(mpath, "P1", root, root)
    finally:
        _harness.remove_tree(root)


def _crlf_trail_cases(check):
    """A journal whose committed rows end in CRLF - a plugin on Windows wrote
    it through a text-mode handle - and the LF row this landing appends after
    them: still read as an extension of HEAD, so the stamp is committed."""
    def row(phase):
        return json.dumps({"action": "phase.landed",
                           "details": {"phaseId": phase}}).encode("utf-8")
    earlier = row("P0") + b"\r\n" + row("P0") + b"\r\n"
    found = _crlf_trail_pending("closephase-crlf-trail", earlier,
                                earlier + row("P1") + b"\n")
    check("cl1 a journal committed with CRLF rows, extended by one LF row about "
          "this phase, is nothing beyond the stamp: %r" % (found,), found == [])
    found = _crlf_trail_pending("closephase-crlf-foreign", earlier,
                                earlier + row("P2") + b"\n")
    check("cl2 THE OVER-FIRE TWIN: over the same CRLF trail, a row about another "
          "phase is still named - folding line endings swallows no row: %r"
          % (found,),
          len(found) == 1 and "other than phase P1" in found[0])
    lf = row("P0") + b"\n"
    found = _crlf_trail_pending("closephase-crlf-checkout", lf,
                                row("P0") + b"\r\n" + row("P1") + b"\r\n")
    check("cl3 a checkout holding CRLF over an LF blob, as `core.autocrlf` "
          "leaves one, extended by a row about this phase, is nothing beyond "
          "the stamp either: %r" % (found,), found == [])


def _landing_commit_cases(check):
    """The landing commits the stamp it writes into the parent's tree: the
    phase's `mergedAt` and its stored `done` are in the parent's HEAD, not left
    as edits in its working tree, and a re-run makes no second commit."""
    root = _harness.fixture_root("closephase-landcommit")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        dirty = git("status", "--porcelain", "--",
                    "docs/audit/audit-plan.json").stdout.decode().strip()
        subject = git("log", "-1", "--format=%s").stdout.decode().strip()
        check("lt1 the stamp is committed in the parent's tree: main's HEAD holds "
              "the mergedAt written, the plan is clean there, and the commit is an "
              "audit-state commit: exit %r, HEAD mergedAt %r, dirty %r, %r, %s"
              % (code, _head_merged_at(git), dirty, subject, text[-300:]),
              code == M.E_OK and _merged_at(mpath)
              and _head_merged_at(git) == _merged_at(mpath) and dirty == ""
              and subject.startswith("chore(audit-state): phase P1")
              and "landed on main" in subject)
        head = git("rev-parse", "HEAD").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        again = git("rev-parse", "HEAD").stdout.decode().strip()
        check("lt2 a re-run over the committed stamp makes no second commit: "
              "exit %r, HEAD %s -> %s" % (code, head[:8], again[:8]),
              code == M.E_OK and head == again)
        # The state an earlier landing left: the stamp in the tree, the plan
        # committed without it.
        with open(mpath) as fh:
            stamped = fh.read()
        body = json.loads(stamped)
        for ph in body["phases"]:
            ph["mergedAt"], ph["status"] = None, "in_progress"
        with open(mpath, "w") as fh:
            json.dump(body, fh)
        git("commit", "-q", "-am", "the plan without its stamp")
        with open(mpath, "w") as fh:
            fh.write(stamped)
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        dirty = git("status", "--porcelain", "--",
                    "docs/audit/audit-plan.json").stdout.decode().strip()
        check("lt4 a re-run over a landing whose stamp was left uncommitted, its "
              "branch gone, commits it: exit %r, HEAD mergedAt %r, dirty %r, %s"
              % (code, _head_merged_at(git), dirty, "\n".join(lines)[-200:]),
              code == M.E_OK and _head_merged_at(git) == _merged_at(mpath)
              and dirty == "")
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)
    root = _harness.fixture_root("closephase-landcommit-main")
    try:
        git = _fixture_git(root)
        _init_fixture_repo(git)
        mpath = _write_plan(root, {"developmentBranch": "main"},
                            [_signed_phase("P1", "audit/p1-demo")])
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        git("checkout", "-q", "-b", "audit/p1-demo")
        with open(os.path.join(root, "work.txt"), "w") as fh:
            fh.write("work\n")
        git("add", "-A")
        git("commit", "-q", "-m", "work")
        tip = git("rev-parse", "audit/p1-demo").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        head = git("branch", "--show-current").stdout.decode().strip()
        first = git("rev-parse", "main^").stdout.decode().strip()
        dirty = git("status", "--porcelain", "--",
                    "docs/audit/audit-plan.json").stdout.decode().strip()
        check("lt3 the parent checked out nowhere and a clean main tree on the phase "
              "branch: the tree is switched to the parent first, so the stamp is "
              "committed ON the parent, one commit after the work, with HEAD there "
              "and the tree clean: exit %r, head %r, %s"
              % (code, head, text[-300:]),
              code == M.E_OK and head == "main" and first == tip
              and _head_merged_at(git) == _merged_at(mpath) and dirty == "")
    finally:
        _harness.remove_tree(root)
    root = _harness.fixture_root("closephase-landcommit-other")
    try:
        git = _fixture_git(root)
        _init_fixture_repo(git)
        mpath = _write_plan(root, {"developmentBranch": "main"},
                            [_signed_phase("P1", "audit/p1-demo")])
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        git("branch", "audit/p1-demo")
        git("checkout", "-q", "-b", "other")
        tip = git("rev-parse", "other").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        after = git("rev-parse", "other").stdout.decode().strip()
        check("lt5 THE OTHER DIRECTION: a stamp written into a tree that holds "
              "neither the parent nor the branch that landed is not committed "
              "there - that branch does not move - and the output says the stamp "
              "is left uncommitted and why: exit %r, moved %r, %s"
              % (code, tip != after, text[-300:]),
              code == M.E_OK and tip == after and bool(_merged_at(mpath))
              and "not committed here" in text and "other" in text)
    finally:
        _harness.remove_tree(root)
    _ignored_evidence_cases(check)
    _foreign_pending_cases(check)


def _ignored_evidence_repo(root, exclude, returns=True):
    """The parent checked out nowhere and a clean tree on the phase branch, with
    an evidence directory on disk holding a ledger file and, when `returns`, a
    filed return - excluded through `.git/info/exclude` when `exclude` - and
    the git object for the parent read before the run."""
    git = _fixture_git(root)
    _init_fixture_repo(git)
    mpath = _write_plan(root, {"developmentBranch": "main"},
                        [_signed_phase("P1", "audit/p1-demo")])
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    evidence = os.path.join(root, "docs", "audit", "evidence")
    os.makedirs(evidence)
    with open(os.path.join(evidence, "run.jsonl"), "w") as fh:
        fh.write("{}\n")
    if returns:
        filed = os.path.join(evidence, "returns", "P1.1")
        os.makedirs(filed)
        with open(os.path.join(filed, "20260101T000000Z.executor.json"),
                  "w") as fh:
            fh.write("{}\n")
    if exclude:
        with open(os.path.join(root, ".git", "info", "exclude"), "a") as fh:
            fh.write("docs/audit/evidence\n")
    return git, mpath


def _ignored_evidence_cases(check):
    """A record directory git ignores refuses the landing BEFORE the merge, so
    the refusal never follows a merge; the same landing with the directory not
    ignored lands."""
    root = _harness.fixture_root("closephase-ignored-evidence")
    try:
        git, mpath = _ignored_evidence_repo(root, True)
        parent = git("rev-parse", "main").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        after = git("rev-parse", "main").stdout.decode().strip()
        check("ie1 an evidence directory in .git/info/exclude, holding a filed "
              "return, refuses the landing before the merge - its returns' "
              "folder is a record the stamp commit must carry: exit 1, main "
              "unmoved, the branch still there, nothing stamped, the remedy "
              "named: exit %r, moved %r, %s"
              % (code, parent != after, text[-300:]),
              code == M.E_FAIL and parent == after and "REFUSED" in text
              and "docs/audit/evidence/returns" in text
              and "Nothing was merged" in text
              and git("rev-parse", "--verify", "-q",
                      "audit/p1-demo").returncode == 0
              and not _merged_at(mpath))
    finally:
        _harness.remove_tree(root)
    root = _harness.fixture_root("closephase-ignored-ledger")
    try:
        git, mpath = _ignored_evidence_repo(root, True, returns=False)
        parent = git("rev-parse", "main").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        after = git("rev-parse", "main").stdout.decode().strip()
        check("ie1b ...while the same excluded directory holding only a ledger "
              "file refuses nothing and lands: no run writes there and the stamp "
              "commit does not stage it, so a rule refusing the whole directory "
              "would be refusing for a record nobody carries: exit %r, moved %r, "
              "%s" % (code, parent != after, "\n".join(lines)[-200:]),
              code == M.E_OK and parent != after and bool(_merged_at(mpath)))
    finally:
        _harness.remove_tree(root)
    root = _harness.fixture_root("closephase-notignored-evidence")
    try:
        git, mpath = _ignored_evidence_repo(root, False)
        parent = git("rev-parse", "main").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        after = git("rev-parse", "main").stdout.decode().strip()
        check("ie2 THE ALLOW TWIN: the same landing with the evidence directory "
              "not ignored lands as before: exit %r, moved %r, %s"
              % (code, parent != after, "\n".join(lines)[-200:]),
              code == M.E_OK and parent != after and bool(_merged_at(mpath)))
    finally:
        _harness.remove_tree(root)


def _foreign_pending_cases(check):
    """A SHARED PARENT CHECKOUT: another session's uncommitted plan or journal
    change sits in the tree a landing's stamp is committed in. The merge itself
    refuses a dirty parent, so the shape is the re-run that commits a stamp an
    earlier landing left uncommitted. The audit-state commit stages the whole
    manifest file and the whole journal directory, so committing the stamp
    there would carry that other work under a subject saying the phase landed;
    it is left for that tree's own work, and the skip is said."""
    import _journal_io
    cases = (("lt6", "plan", "another session's uncommitted edit to the plan's "
                             "meta is not committed under the landing's subject"),
             ("lt7", "journal", "another session's uncommitted journal row about "
                                "another phase is not committed under it either"),
             ("lt8", None, "ALLOW: the same re-run with nothing else pending "
                           "commits its stamp - a skip on every re-run would "
                           "fail here"),
             ("lt9", "returns", "another session's uncommitted filed return is "
                                "not committed under it either - the state "
                                "commit carries the returns' folder whole"),
             ("lt9b", "ledger", "ALLOW: an uncommitted file elsewhere under the "
                                "evidence directory does not hold the stamp "
                                "back - the state commit does not stage it, so "
                                "it cannot ride into the landing"))
    for cid, foreign, label in cases:
        root = _harness.fixture_root("closephase-foreign-%s" % (cid,))
        wt = None
        try:
            mpath, wt, _wt_mpath, git = _worktree_fixture(root)
            M.main([mpath, "P1", "--project", root], out=lambda _line: None)
            with open(mpath) as fh:
                stamped = fh.read()
            body = json.loads(stamped)
            for ph in body["phases"]:
                ph["mergedAt"], ph["status"] = None, "in_progress"
                ph.pop("mergedHead", None)
            with open(mpath, "w") as fh:
                json.dump(body, fh)
            git("commit", "-q", "-am", "the plan without its stamp")
            body = json.loads(stamped)
            if foreign == "plan":
                body["meta"]["note"] = "another session's edit"
            with open(mpath, "w") as fh:
                json.dump(body, fh)
            if foreign == "journal":
                jdir = _journal_io.journal_dir(root, _journal_io.load_config(root))
                if not os.path.isdir(jdir):
                    os.makedirs(jdir)
                with open(os.path.join(jdir, "2026-01.other.jsonl"), "w") as fh:
                    fh.write(json.dumps({"action": "task.note", "details": {
                        "phaseId": "P9", "taskId": "P9.1"}}) + "\n")
            if foreign in ("returns", "ledger"):
                evdir = os.path.join(root, "docs", "audit", "evidence")
                where = (os.path.join(evdir, "returns", "P9.1")
                         if foreign == "returns" else evdir)
                if not os.path.isdir(where):
                    os.makedirs(where)
                name = ("20260101T000000Z.executor.json"
                        if foreign == "returns" else "2026-01.other.jsonl")
                with open(os.path.join(where, name), "w") as fh:
                    fh.write("{}\n")
            lines = []
            code = M.main([mpath, "P1", "--project", root], out=lines.append)
            text = "\n".join(lines)
            named = {"journal": "other.jsonl",
                     "returns": "20260101T000000Z.executor.json"}
            if foreign in ("plan", "journal", "returns"):
                ok = (_head_merged_at(git) is None and bool(_merged_at(mpath))
                      and "not committed here" in text
                      and named.get(foreign, "audit-plan.json") in text)
            else:
                ok = (code == M.E_OK
                      and _head_merged_at(git) == _merged_at(mpath))
            check("%s %s: exit %r, HEAD mergedAt %r, %s"
                  % (cid, label, code, _head_merged_at(git), text[-400:]), ok)
        finally:
            _harness.remove_tree(root)
            if wt and os.path.isdir(wt):
                _harness.remove_tree(wt)


def _no_survivor_cases(check):
    """The parent checked out in NO worktree, and the manifest inside the phase's own
    worktree: the landing has no surviving copy to stamp, so close-phase stops
    before the ref-only fast-forward - the ref and the stamp cannot disagree."""
    root = _harness.fixture_root("closephase-no-survivor")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        git("checkout", "-q", "-b", "other")
        before = git("rev-parse", "refs/heads/main").stdout.decode().strip()
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        after = git("rev-parse", "refs/heads/main").stdout.decode().strip()
        check("ns1 with `main` checked out nowhere and the manifest inside the phase's "
              "worktree, close-phase refuses BEFORE merging - exit 2, `main` unmoved, "
              "no stamp in the worktree copy, the worktree kept - naming the branch "
              "and the step that fixes it: exit %r, main moved %r, %s"
              % (code, before != after, text[:400]),
              code == M.E_USAGE and before == after
              and _merged_at(wt_mpath) is None and os.path.isdir(wt)
              and "no surviving copy" in text
              and "check out main in a worktree" in text)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)


def _landed_survivor_cases(check):
    """The ALREADY-LANDED mode stamps the surviving copy too - a branch a human
    merged by hand, or a re-run - and the remaining arms of the no-survivor rule."""
    here = os.getcwd()

    def fresh(name, **kw):
        root = _harness.fixture_root("closephase-%s" % (name,))
        mpath, wt, wt_mpath, git = _worktree_fixture(root, **kw)
        return root, mpath, wt, wt_mpath, git

    def done(root, wt):
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)
    root, mpath, wt, wt_mpath, git = fresh("landed-main")
    try:
        git("merge", "-q", "--ff-only", "audit/p1-demo")
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        check("sv5 a branch merged BY HAND, closed from main with the worktree's "
              "manifest: main's copy is stamped, the worktree copy is not, and the "
              "worktree is removed: exit %r, main %r, removed %r, %s"
              % (code, _merged_at(mpath), not os.path.isdir(wt),
                 "\n".join(lines)[-300:]),
              code == M.E_OK and bool(_merged_at(mpath))
              and not os.path.isdir(wt))
    finally:
        done(root, wt)
    root, mpath, wt, wt_mpath, git = fresh("landed-inside")
    try:
        git("merge", "-q", "--ff-only", "audit/p1-demo")
        lines = []
        os.chdir(wt)
        try:
            M.main([wt_mpath, "P1", "--project", wt], out=lines.append)
        finally:
            os.chdir(here)
        follow = [ln.strip() for ln in lines if "close-phase.py" in ln]
        check("sv6 ...and closed from INSIDE the worktree, the stamp is in main's copy "
              "and not the worktree's, and the follow-up names main's manifest: main "
              "%r, worktree %r, follow-up %r"
              % (_merged_at(mpath), _merged_at(wt_mpath), follow),
              bool(_merged_at(mpath)) and _merged_at(wt_mpath) is None
              and len(follow) == 1 and wt not in follow[0]
              and os.path.realpath(wt) not in follow[0])
    finally:
        done(root, wt)
    root, mpath, wt, wt_mpath, git = fresh("pending",
                                           meta_extra={"merge": {"auto": False}})
    try:
        git("checkout", "-q", "-b", "other")
        before = git("rev-parse", "refs/heads/main").stdout.decode().strip()
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        after = git("rev-parse", "refs/heads/main").stdout.decode().strip()
        check("ns2 with merge.auto false the run writes nothing, so it is not refused "
              "for having no survivor: exit 0, NOT MERGED and the command to run, the "
              "ref unmoved: exit %r, %s" % (code, text[:300]),
              code == M.E_OK and "NOT MERGED" in text and before == after
              and "no surviving copy" not in text)
    finally:
        done(root, wt)
    root, mpath, wt, wt_mpath, git = fresh("pr-landed",
                                           meta_extra={"merge": {"auto": False}})
    try:
        # A pull request landed the branch: main holds it and is checked out
        # nowhere, and the only manifest in reach is the worktree's.
        git("checkout", "-q", "-b", "other")
        git("branch", "-f", "main", "audit/p1-demo")
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        check("ns4 with merge.auto false and the branch ALREADY in main by a pull "
              "request, main checked out nowhere, the worktree's manifest is the "
              "copy removal would delete - refused, and neither copy stamped: "
              "exit %r, main %r, worktree %r, %s"
              % (code, _merged_at(mpath), _merged_at(wt_mpath), text[:300]),
              code == M.E_USAGE and "no surviving copy" in text
              and _merged_at(mpath) is None and _merged_at(wt_mpath) is None)
    finally:
        done(root, wt)
    root, mpath, wt, wt_mpath, git = fresh("nocheckout-main")
    try:
        git("checkout", "-q", "-b", "other")
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--keep-branch",
                       "--keep-worktree"], out=lines.append)
        text = "\n".join(lines)
        landed = git("merge-base", "--is-ancestor", "audit/p1-demo",
                     "main").returncode == 0
        check("ns3 SECOND DIRECTION: the ordinary no-checkout landing, given main's "
              "own manifest, lands and is not refused: exit %r, landed %r, %s"
              % (code, landed, text[:300]),
              code == M.E_OK and landed and "no surviving copy" not in text)
    finally:
        done(root, wt)
    root, mpath, wt, wt_mpath, git = fresh("nested", nested=True)
    try:
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        check("sv7 a worktree NESTED in the main tree (.claude/worktrees/p1), closed "
              "from main with its manifest: the deepest holder is the worktree, so "
              "main's copy is stamped and the worktree removed: exit %r, main %r, "
              "removed %r, %s" % (code, _merged_at(mpath), not os.path.isdir(wt),
                                  "\n".join(lines)[-300:]),
              code == M.E_OK and bool(_merged_at(mpath)) and not os.path.isdir(wt))
    finally:
        done(root, wt)


def _merged_head(path):
    with open(path) as fh:
        return [p.get("mergedHead") for p in json.load(fh)["phases"]
                if p.get("id") == "P1"][0]


def _landed_head(git):
    """The parent's head right after the merge: `main` itself, or its first
    parent when the newest commit there is the landing's own stamp commit,
    which comes after the merge and is never the merged head."""
    subject = git("log", "-1", "--format=%s", "refs/heads/main").stdout.decode()
    ref = ("refs/heads/main^" if subject.startswith(
        "chore(audit-state): phase P1 - landed on") else "refs/heads/main")
    return git("rev-parse", ref).stdout.decode().strip()


def _merged_head_cases(check):
    """`phase.mergedHead` is the PARENT's commit right after the merge, stamped in
    the same write as `mergedAt` - never a second write, the branch tip only for a
    fast-forward, and a recorded `mergedHead` is never replaced. A merge recorded WITHOUT one is
    `_backfill_cases`' subject."""
    # --- THE REPRO: a fast-forward landing carries mergedAt and no mergedHead ----
    root = _harness.fixture_root("closephase-mergedhead-ff")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        head = _landed_head(git)
        merged_head = _merged_head(mpath)
        check("mh1 a phase closed into its parent carries mergedAt and its derived "
              "status but ALSO mergedHead, equal to the parent's HEAD right after "
              "the merge - a full 40-hex SHA, never a guess: exit %r, mergedAt %r, "
              "mergedHead %r, parent head %r"
              % (code, _merged_at(mpath), merged_head, head),
              code == M.E_OK and bool(_merged_at(mpath))
              and merged_head == head and len(merged_head or "") == 40
              and "mergedHeadAt" not in open(mpath).read())
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)

    # --- THE PARENT'S HEAD, NOT THE BRANCH TIP: a --no-ff merge makes them differ -
    root = _harness.fixture_root("closephase-mergedhead-noff")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        tip = git("rev-parse", "refs/heads/audit/p1-demo").stdout.decode().strip()
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root, "--no-ff",
                       "--keep-branch"], out=lines.append)
        head = _landed_head(git)
        merged_head = _merged_head(mpath)
        check("mh2 --no-ff: mergedHead is the parent's post-merge commit, not the "
              "branch's own tip - a merge commit has a parent the branch tip is not: "
              "exit %r, tip %r, parent head %r, mergedHead %r"
              % (code, tip, head, merged_head),
              code == M.E_OK and merged_head == head and merged_head != tip
              and len(merged_head or "") == 40)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)

    # --- A RECORDED MERGE IS KEPT: a re-run does not move mergedHead -------------
    # `--keep-branch` so the branch survives the first run: with it gone, `main()`'s
    # own "landed and gone" short-circuit answers before `close-phase` ever reaches
    # `_stamp`, which would make this case pass for a reason that has nothing to do
    # with the one it is pinning - the RE-RUN going through `close()` and its
    # `recorded_merge` guard, on an already-contained branch that still resolves.
    root = _harness.fixture_root("closephase-mergedhead-rerun")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root, meta_extra={
            "merge": {"deleteBranch": False}})
        M.main([wt_mpath, "P1", "--project", root], out=(lambda line: None))
        first_head = _merged_head(mpath)
        with open(os.path.join(root, "extra.txt"), "w") as fh:
            fh.write("more\n")
        git("add", "-A")
        git("commit", "-q", "-m", "more")
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        text = "\n".join(lines)
        second_head = _merged_head(mpath)
        check("mh3 a phase whose merge is already recorded is not re-stamped with a "
              "different head, even though the parent has since moved on: exit %r, "
              "first %r, second %r, mode %r"
              % (code, first_head, second_head,
                 [ln for ln in lines if ln.startswith("[close-phase]")][:1]),
              code == M.E_OK and second_head == first_head and bool(first_head)
              and "is gone" not in text)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)


# The journal action a backfilled head is recorded under. Spelled here rather than
# read off the module: it is what a reader of the trail filters on, so a rename is
# a change to the trail's vocabulary and should turn this suite red.
BACKFILL_ACTION = "phase.mergedHead.recorded"


def _drop_merged_head(path):
    """Rewrite the plan at `path` as a merge recorded before `mergedHead` existed:
    `mergedAt` kept, the head key absent."""
    with open(path) as fh:
        body = json.load(fh)
    for ph in body["phases"]:
        if ph.get("id") == "P1":
            ph.pop("mergedHead", None)
    with open(path, "w") as fh:
        json.dump(body, fh, indent=2)


def _journal_actions(project, action):
    """How many journal rows under `project` carry `action` - counted, so a second
    row for one backfill is as visible as a missing one."""
    import _journal_io
    return len([r for r in _journal_io.read_all(project)
                if r.get("action") == action])


def _commit_on_main(root, git, name):
    """Move the parent past the merge, so its current head is a different commit
    than the one the first stamp recorded - the value that tells an overwrite from
    a keep."""
    with open(os.path.join(root, name), "w") as fh:
        fh.write("more\n")
    git("add", "-A")
    git("commit", "-q", "-m", name)
    return git("rev-parse", "refs/heads/main").stdout.decode().strip()


def _set_task_commit(path, sha):
    """Record `sha` as P1.1's commit in the plan at `path` - the evidence a
    branch-gone backfill asks git about."""
    with open(path) as fh:
        body = json.load(fh)
    for ph in body["phases"]:
        if ph.get("id") == "P1":
            for t in ph.get("tasks") or []:
                if t.get("id") == "P1.1":
                    t["commit"] = sha
    with open(path, "w") as fh:
        json.dump(body, fh, indent=2)


def _merged_head_at(path):
    with open(path) as fh:
        phase = [p for p in json.load(fh)["phases"] if p.get("id") == "P1"][0]
    return phase.get("mergedHeadAt", "<absent>")


def _backfill_rows(project):
    import _journal_io
    return [r for r in _journal_io.read_all(project)
            if r.get("action") == BACKFILL_ACTION]


def _recovery_cases(check):
    """`merge_commit` recovers the commit a merge produced from the parent's
    first-parent history - both spellings, against real git: the tip itself for a
    fast-forward, the oldest first-parent descendant of the tip for a true merge
    commit, and either one unchanged once the parent has moved on."""
    root = _harness.fixture_root("closephase-recovery")
    try:
        git = _fixture_git(root)

        def commit(name):
            with open(os.path.join(root, name), "w") as fh:
                fh.write(name + "\n")
            git("add", "-A")
            git("commit", "-q", "-m", name)
            return git("rev-parse", "HEAD").stdout.decode().strip()

        def head(ref):
            return git("rev-parse", "refs/heads/" + ref).stdout.decode().strip()
        _init_fixture_repo(git)
        commit("base")
        git("checkout", "-q", "-b", "ff")
        tip = commit("f1")
        git("checkout", "-q", "main")
        git("merge", "-q", "--ff-only", "ff")
        got = M.merge_commit(root, "ff", "main")
        check("rc1 a FAST-FORWARD the parent has not moved past: the merge commit is "
              "the tip, which is also the parent's head: %r (tip %r)" % (got, tip),
              got["sha"] == tip == head("main"))
        moved = commit("m1")
        got = M.merge_commit(root, "ff", "main")
        check("rc2 ...and after the parent MOVED ON it is still the tip, never the "
              "parent's current head: %r (tip %r, parent now %r)"
              % (got, tip, moved),
              got["sha"] == tip and got["sha"] != moved)
        git("checkout", "-q", "-b", "true")
        branch_tip = commit("t1")
        git("checkout", "-q", "main")
        commit("m2")
        git("merge", "-q", "--no-ff", "-m", "merge true", "true")
        merge = head("main")
        got = M.merge_commit(root, "true", "main")
        check("rc3 a TRUE MERGE COMMIT over a parent that had diverged: the merge "
              "commit, not the branch tip: %r (merge %r, tip %r)"
              % (got, merge, branch_tip),
              got["sha"] == merge and merge != branch_tip)
        moved = commit("m3")
        got = M.merge_commit(root, "true", "main")
        check("rc4 ...and after the parent moved on, still the merge commit and not "
              "the parent's current head: %r (merge %r, parent now %r)"
              % (got, merge, moved),
              got["sha"] == merge and got["sha"] != moved)
        git("checkout", "-q", "-b", "open")
        commit("o1")
        git("checkout", "-q", "main")
        got = M.merge_commit(root, "open", "main")
        check("rc5 a branch the parent does NOT hold recovers nothing, and says "
              "why - never a guess: %r" % (got,),
              got["sha"] == "" and bool(got["basis"]))

        # --- NESTED: merged --no-ff into an intermediate branch, that one into main
        git("checkout", "-q", "-b", "nested")
        commit("n1")
        git("checkout", "-q", "main")
        git("checkout", "-q", "-b", "integration")
        commit("i0")
        git("merge", "-q", "--no-ff", "-m", "nested into integration", "nested")
        git("checkout", "-q", "main")
        commit("m4")
        git("merge", "-q", "--no-ff", "-m", "integration into main", "integration")
        outer = head("main")
        moved = commit("m5")
        held = git("merge-base", "--is-ancestor", "refs/heads/nested",
                   "refs/heads/main").returncode == 0
        got = M.merge_commit(root, "nested", "main")
        check("rc6 a tip the parent holds through a NESTED merge (into an "
              "intermediate branch, that one into the parent), the parent moved on: "
              "the parent's own merge of the intermediate branch - the first-parent "
              "walk alone never meets the inner merge, so it must not come back "
              "empty: %r (held %r, outer merge %r, parent now %r)"
              % (got, held, outer, moved),
              held and got["sha"] == outer and got["sha"] != moved)

        # --- THE PARENT MERGED INTO THE BRANCH, then fast-forwarded and moved on --
        git("checkout", "-q", "-b", "synced")
        commit("s1")
        git("checkout", "-q", "main")
        commit("m6")
        git("checkout", "-q", "synced")
        git("merge", "-q", "--no-ff", "-m", "main into synced", "main")
        tip = head("synced")
        git("checkout", "-q", "main")
        git("merge", "-q", "--ff-only", "synced")
        moved = commit("m7")
        got = M.merge_commit(root, "synced", "main")
        check("rc7 the parent merged INTO the branch, then fast-forwarded to it and "
              "moved on: the tip, which that fast-forward put on the parent's "
              "first-parent chain: %r (tip %r, parent now %r)" % (got, tip, moved),
              got["sha"] == tip and got["sha"] != moved)

        # --- MERGED TWICE: the second merge is the one that brought the tip in ----
        git("checkout", "-q", "-b", "twice")
        commit("w1")
        git("checkout", "-q", "main")
        git("merge", "-q", "--no-ff", "-m", "twice, first", "twice")
        first = head("main")
        git("checkout", "-q", "twice")
        commit("w2")
        git("checkout", "-q", "main")
        git("merge", "-q", "--no-ff", "-m", "twice, second", "twice")
        second = head("main")
        moved = commit("m8")
        got = M.merge_commit(root, "twice", "main")
        check("rc8 a branch merged TWICE: the second merge, which brought the tip "
              "in - not the first, which holds only an older commit of it: %r "
              "(first %r, second %r, parent now %r)" % (got, first, second, moved),
              got["sha"] == second and second != first and got["sha"] != moved)
    finally:
        _harness.remove_tree(root)


def _backfill_cases(check):
    """A merge recorded before `mergedHead` existed gets one on a re-run, once, and
    `mergedAt` never moves; a recorded head is never replaced. With the branch
    still there the head is recovered from the parent's first-parent chain - in
    these fixtures, fast-forwards, the tip itself; with
    it gone it is
    the parent's head, written only over evidence the plan holds - every recorded
    task commit contained - and marked `mergedHeadAt`."""
    # --- BACKFILL THROUGH close(): the branch survives, the merge is recorded -----
    root = _harness.fixture_root("closephase-backfill-kept")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root, meta_extra={
            "merge": {"deleteBranch": False}})
        M.main([wt_mpath, "P1", "--project", root], out=(lambda line: None))
        stamped = _merged_head(mpath)
        _drop_merged_head(mpath)
        merged_at = _merged_at(mpath)
        now = _commit_on_main(root, git, "later.txt")
        rows_before = len(_backfill_rows(root))
        with open(mpath, "rb") as fh:
            before = fh.read()
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--dry-run"],
                      out=lines.append)
        with open(mpath, "rb") as fh:
            after = fh.read()
        check("bf0 --dry-run with the branch KEPT (the re-run goes through close()) "
              "names the merge commit it would record and writes nothing: exit %r, "
              "bytes unchanged %r, rows %r, %r"
              % (code, before == after, len(_backfill_rows(root)), lines[-4:]),
              code == M.E_OK and before == after
              and "  would write mergedHead = %s (the merge is recorded without "
                  "one)" % (stamped,) in lines
              and len(_backfill_rows(root)) == rows_before)
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        check("bf1 a recorded merge with NO mergedHead, re-run with its branch kept, "
              "gets the merge's OWN commit - not the parent's current head - with "
              "mergedAt unchanged, no mergedHeadAt, and one journal row: exit %r, "
              "mergedAt %r -> %r, mergedHead %r (merge %r, parent now %r), "
              "mergedHeadAt %r, rows %r -> %r"
              % (code, merged_at, _merged_at(mpath), _merged_head(mpath), stamped,
                 now, _merged_head_at(mpath), rows_before,
                 len(_backfill_rows(root))),
              code == M.E_OK and bool(merged_at) and stamped != now
              and _merged_at(mpath) == merged_at
              and _merged_head(mpath) == stamped
              and _merged_head_at(mpath) == "<absent>"
              and len(_backfill_rows(root)) == rows_before + 1)
        # READ BACK OUT OF THE TRAIL, not off the dict the writer built: the journal
        # keeps only allow-listed detail keys and drops the rest in silence.
        rows = _backfill_rows(root)
        det = (rows[-1].get("details") or {}) if rows else {}
        check("bf1b the backfill row, as the trail holds it, names the field, the "
              "head written, the untouched mergedAt, the parent whose chain it came "
              "from and that it was recovered: %r" % (det,),
              det.get("field") == "mergedHead" and det.get("to") == stamped
              and det.get("mergedAt") == merged_at and det.get("phaseId") == "P1"
              and det.get("parent") == "main"
              and "recovered" in (det.get("reason") or ""))
        again = _commit_on_main(root, git, "later2.txt")
        code = M.main([mpath, "P1", "--project", root], out=(lambda line: None))
        check("bf2 ALLOW: once backfilled, a further re-run keeps the head it has "
              "and writes no second row: exit %r, mergedHead %r (parent now %r), "
              "rows %r" % (code, _merged_head(mpath), again,
                           len(_backfill_rows(root))),
              code == M.E_OK and _merged_head(mpath) == stamped
              and _merged_at(mpath) == merged_at
              and len(_backfill_rows(root)) == rows_before + 1)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)

    # --- BRANCH KEPT BUT ITS REF MOVED BACK: the recovery must not trust it -------
    # `git branch -f` onto an older commit the parent's chain holds makes the moved
    # tip look like a fast-forward, and recovering from it records a commit that
    # predates the phase's own work - a head a run could contain without that work.
    root = _harness.fixture_root("closephase-backfill-moved")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root, meta_extra={
            "merge": {"deleteBranch": False, "removeWorktree": False}})
        base = git("rev-parse", "refs/heads/main").stdout.decode().strip()
        tip = git("rev-parse", "refs/heads/audit/p1-demo").stdout.decode().strip()
        M.main([wt_mpath, "P1", "--project", root], out=(lambda line: None))
        _drop_merged_head(mpath)
        _set_task_commit(mpath, tip)
        _commit_on_main(root, git, "later.txt")
        if os.path.isdir(wt):
            git("worktree", "remove", "--force", wt)
        git("branch", "-f", "audit/p1-demo", base)
        with open(mpath, "rb") as fh:
            before = fh.read()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        with open(mpath, "rb") as fh:
            after = fh.read()
        text = "\n".join(lines)
        check("bk1 the branch ref MOVED BACK onto an older commit of the parent "
              "(`git branch -f`): the recovered commit does not hold the recorded "
              "task commit, so no head is written and the reason says which: exit "
              "%r, mergedHead %r (moved-to %r, task commit %r), bytes unchanged %r, "
              "rows %r, %r"
              % (code, _merged_head(mpath), base, tip, before == after,
                 len(_backfill_rows(root)), text[-300:]),
              _merged_head(mpath) is None and before == after
              and not _backfill_rows(root)
              and "mergedHead NOT recorded: " in text and tip in text)
        git("branch", "-f", "audit/p1-demo", tip)
        code = M.main([mpath, "P1", "--project", root], out=(lambda line: None))
        check("bk2 ALLOW: with the ref back on the phase's tip, the recorded task "
              "commit is held and the recovered commit is written: exit %r, "
              "mergedHead %r, tip %r" % (code, _merged_head(mpath), tip),
              code == M.E_OK and _merged_head(mpath) == tip
              and len(_backfill_rows(root)) == 1)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)

    # --- THE DEFAULT RE-RUN, BRANCH GONE, NO EVIDENCE: refused -------------------
    root = _harness.fixture_root("closephase-backfill-noevidence")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        M.main([wt_mpath, "P1", "--project", root], out=(lambda line: None))
        _drop_merged_head(mpath)
        _commit_on_main(root, git, "later.txt")
        with open(mpath, "rb") as fh:
            before = fh.read()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        with open(mpath, "rb") as fh:
            after = fh.read()
        text = "\n".join(lines)
        check("bg1 branch gone and NO task commit recorded: the backfill is refused "
              "with the reason printed, nothing written, no row - the phase stays "
              "unknown: exit %r, bytes unchanged %r, rows %r, %r"
              % (code, before == after, len(_backfill_rows(root)), text[-300:]),
              code == M.E_OK and before == after and not _backfill_rows(root)
              and "mergedHead NOT recorded: " in text
              and "no task commit" in text)
        _set_task_commit(mpath, _fixture_git(root)(
            "commit-tree", "HEAD^{tree}", "-m", "elsewhere").stdout.decode().strip())
        with open(mpath, "rb") as fh:
            before = fh.read()
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        with open(mpath, "rb") as fh:
            after = fh.read()
        text = "\n".join(lines)
        check("bg2 branch gone and a recorded task commit the parent does NOT "
              "contain (a wrong parent, a rewound one, a squash): refused, nothing "
              "written: exit %r, bytes unchanged %r, rows %r, %r"
              % (code, before == after, len(_backfill_rows(root)), text[-300:]),
              code == M.E_OK and before == after and not _backfill_rows(root)
              and "mergedHead NOT recorded: " in text
              and "not-contained" in text)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)

    # --- THE DEFAULT RE-RUN, BRANCH GONE, EVERY TASK COMMIT CONTAINED ------------
    root = _harness.fixture_root("closephase-backfill-gone")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        tip = git("rev-parse", "refs/heads/audit/p1-demo").stdout.decode().strip()
        M.main([wt_mpath, "P1", "--project", root], out=(lambda line: None))
        gone = git("rev-parse", "--verify", "--quiet",
                   "refs/heads/audit/p1-demo").returncode != 0
        _drop_merged_head(mpath)
        _set_task_commit(mpath, tip)
        merged_at = _merged_at(mpath)
        now = _commit_on_main(root, git, "later.txt")
        with open(mpath, "rb") as fh:
            before = fh.read()
        lines = []
        code = M.main([mpath, "P1", "--project", root, "--dry-run"],
                      out=lines.append)
        with open(mpath, "rb") as fh:
            after = fh.read()
        check("bf3 --dry-run on the default re-run says it would record the head "
              "and writes nothing: exit %r, bytes unchanged %r, %r"
              % (code, before == after, "\n".join(lines)[-300:]),
              code == M.E_OK and before == after
              and "  would write mergedHead = %s (the merge is recorded without "
                  "one)" % (now,) in lines
              and "nothing left to do" not in "\n".join(lines))
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        check("bf4 ALLOW: the DEFAULT re-run (branch deleted), every recorded task "
              "commit contained, backfills the parent's current head AND stamps "
              "mergedHeadAt, mergedAt unchanged: branch gone %r, exit %r, mergedAt "
              "%r -> %r, mergedHead %r, parent %r, mergedHeadAt %r, %r"
              % (gone, code, merged_at, _merged_at(mpath), _merged_head(mpath), now,
                 _merged_head_at(mpath), "\n".join(lines)[-300:]),
              gone and code == M.E_OK and _merged_at(mpath) == merged_at
              and _merged_head(mpath) == now
              and _merged_head_at(mpath) not in ("<absent>", None)
              and _merged_head_at(mpath) >= merged_at
              and "nothing left to do" not in "\n".join(lines)
              and "nothing left to merge or clean up" in "\n".join(lines)
              and any(ln.startswith("  mergedHead = %s written to" % (now,))
                      for ln in lines)
              and len(_backfill_rows(root)) == 1)
        det = _backfill_rows(root)[-1].get("details") or {}
        check("bf4b ...and its row carries the head and the evidence it rests on - "
              "the task commits, not a re-verified merge: %r" % (det,),
              det.get("to") == now and "task commit" in (det.get("reason") or ""))
        _commit_on_main(root, git, "later2.txt")
        with open(mpath, "rb") as fh:
            before = fh.read()
        rows = len(_backfill_rows(root))
        lines = []
        code = M.main([mpath, "P1", "--project", root], out=lines.append)
        with open(mpath, "rb") as fh:
            after = fh.read()
        check("bf5 ALLOW: the default re-run with BOTH fields present, the parent "
              "moved on, writes nothing - the plan's bytes and the row count are "
              "unchanged: exit %r, bytes unchanged %r, rows %r -> %r"
              % (code, before == after, rows, len(_backfill_rows(root))),
              code == M.E_OK and before == after
              and len(_backfill_rows(root)) == rows
              and "nothing left to do" in "\n".join(lines)
              and M.MERGED_HEAD_FIELD not in "\n".join(lines))
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)

    # --- A FIRST STAMP AFTER A HAND MERGE: the already-contained mode ------------
    root = _harness.fixture_root("closephase-backfill-hand")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        git("merge", "-q", "--ff-only", "audit/p1-demo")
        merge = git("rev-parse", "refs/heads/main").stdout.decode().strip()
        now = _commit_on_main(root, git, "after-hand-merge.txt")
        lines = []
        code = M.main([wt_mpath, "P1", "--project", root], out=lines.append)
        check("bf6 a branch merged BY HAND, the parent moved on, then closed "
              "(already-contained): the first write stamps mergedAt AND the merge's "
              "OWN commit, not the parent's current head, and no mergedHeadAt: exit "
              "%r, mergedAt %r, mergedHead %r (merge %r, parent now %r), "
              "mergedHeadAt %r, backfill rows %r"
              % (code, _merged_at(mpath), _merged_head(mpath), merge, now,
                 _merged_head_at(mpath), len(_backfill_rows(root))),
              code == M.E_OK and bool(_merged_at(mpath)) and merge != now
              and _merged_head(mpath) == merge
              and _merged_head_at(mpath) == "<absent>"
              and not _backfill_rows(root))
        # The merge row as the trail HOLDS it - read back through the journal, never
        # the dict the writer handed over. The allow-list drops a key it does not
        # hold in silence, so the handover and the trail can disagree and only a
        # read-back sees it: the parent was handed over and dropped for as long as
        # this case pinned the two-key shape.
        import _journal_io
        merged = [r for r in _journal_io.read_all(root)
                  if r.get("action") == M.ACTION_PHASE_MERGED]
        check("bf6b ...and exactly one merge row, whose details are the phase, the "
              "branch AND the parent it reached, read back from the trail: %r"
              % ([(r.get("details"), r.get("summary")) for r in merged],),
              len(merged) == 1
              and merged[0].get("details") == {"phaseId": "P1",
                                               "branch": "audit/p1-demo",
                                               "parent": "main"}
              and merged[0].get("summary") == "audit/p1-demo reached main")
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)


def _full_row(run_id, head):
    """One scope-full ledger row that bears whole on every rule but ancestry: green,
    measured, timed, counted with a basis, clean, and running the one declared
    command - so the only question `full_status` has left to ask is git's."""
    import _evidence_io as E
    return {"v": E.ROW_VERSION, "runId": run_id, "ts": "2026-01-02T00:00:00Z",
            "scope": E.FULL_SCOPE, "status": "passed",
            "steps": [{"name": "gate", "command": "echo x", "exit": 0,
                       "durationMs": 1000}],
            "testedState": {"head": head},
            "observations": {"ranTotal": 3, "countsBasis": "three checks",
                             "dirtyOutside": []}}


def _backfill_direction_cases(check):
    """A backfilled head sits AT OR AFTER the merge, and every reader asks whether
    `mergedHead` is an ancestor of a run's head - so it is STRICTER than the merge's
    own commit, never more generous. A full run on the merge commit reads WHOLE
    against the stamped head and PROVISIONAL against a later backfilled one: a
    false provisional, the fail-safe direction."""
    import _evidence_io as E
    import _manifest_vocab as V
    root = _harness.fixture_root("closephase-backfill-direction")
    wt = None
    try:
        mpath, wt, wt_mpath, git = _worktree_fixture(root)
        tip = git("rev-parse", "refs/heads/audit/p1-demo").stdout.decode().strip()
        M.main([wt_mpath, "P1", "--project", root], out=(lambda line: None))
        stamped = _merged_head(mpath)
        _drop_merged_head(mpath)
        _set_task_commit(mpath, tip)
        later = _commit_on_main(root, git, "later.txt")
        M.main([mpath, "P1", "--project", root], out=(lambda line: None))
        backfilled = _merged_head(mpath)
        row = _full_row("run-at-merge", stamped)
        against_stamp = E.full_status([row], {"id": "P1", "mergedHead": stamped},
                                      root, ["echo x"])
        against_backfill = E.full_status(
            [row], {"id": "P1", "mergedHead": backfilled}, root, ["echo x"])
        check("bd1 SECOND DIRECTION: a full run on the merge commit reads WHOLE "
              "against the head the merge stamped: %r" % (against_stamp,),
              bool(stamped) and against_stamp["answer"] == V.FULL_STATUS_WHOLE)
        check("bd2 ...and PROVISIONAL against the later head a backfill records - "
              "stricter than the merge commit, never more generous: stamped %r, "
              "backfilled %r (parent then %r), %r"
              % (stamped, backfilled, later, against_backfill),
              backfilled == later and backfilled != stamped
              and against_backfill["answer"] == V.FULL_STATUS_PROVISIONAL)
    finally:
        _harness.remove_tree(root)
        if wt and os.path.isdir(wt):
            _harness.remove_tree(wt)


# --- the stamp under the index lock ------------------------------------------------
# Every other plan writer takes the index lock around its read-modify-write, so a
# stamp that did not was one side of a race the other side believed it had closed:
# two closes, or a close and a panel save, each read the plan, each wrote it whole,
# and the one written second carried the other's copy - both answering ok.

# How many times each race is run. Two closes released together lose on the
# unlocked code often, not on every trial, so the deterministic held-lock and inode
# cases are the ones that prove the fix; the races say the lock holds when real
# processes collide.
_RACE_TRIALS = 4

# One racing writer: imports first, then says it is ready, then waits for the shared
# release so both writers start their read-modify-write in the same instant.
#
# A `-hold` writer is HELD BETWEEN ITS READ AND ITS WRITE: it signals, then pauses
# before writing. An `-after` writer starts once that signal is up, so it runs inside
# the other's window on every trial. Released together and nothing more, a stamp -
# whose own window is a millisecond - almost never met a panel save in the middle
# of one, and the unlocked code passed that race by luck.
_RACER = r'''
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
import _harness, _loader, _panel_write
M = _loader.load_script("close-phase.py")
role, root, mpath, pid, value, ready, go, signal = sys.argv[2:10]


def held_open(real):
    def wrapped(*a, **k):
        open(signal, "w").close()
        time.sleep(0.3)
        return real(*a, **k)
    return wrapped


if role == "stamp-hold":
    M._revalidated_write = held_open(M._revalidated_write)
elif role == "panel-hold":
    _panel_write._write_back = held_open(_panel_write._write_back)
open(ready, "w").close()
deadline = time.time() + 60
while not os.path.exists(go) and time.time() < deadline:
    time.sleep(0.001)
while role.endswith("-after") and not os.path.exists(signal) \
        and time.time() < deadline:
    time.sleep(0.001)
role = role.split("-")[0]
if role == "stamp":
    path, why = M.stamp_merged(mpath, pid, when=value)[:2]
    print(json.dumps({"ok": bool(path), "why": why}))
else:
    res = _panel_write.apply_composition(
        root, {"phases": {pid: {"reviewModel": value}}})
    print(json.dumps({"ok": bool(res.get("ok")), "why": res.get("findings")}))
'''

# Another run holding the index lock: it takes the lock, says so, and gives it back
# once its stdin closes.
_HOLDER = r'''
import sys
sys.path.insert(0, sys.argv[1])
import _harness, _locks
code = _locks.acquire(sys.argv[2], "index", note="fixture holder",
                      out=lambda *a, **k: None)
sys.stdout.write("held %d\n" % code)
sys.stdout.flush()
sys.stdin.read()
_locks.release(sys.argv[2], "index", out=lambda *a, **k: None)
'''


def _child_env():
    """The environment a fixture child runs under: no lock token this process
    carries, so the child is another run rather than a re-entry of this one."""
    env = dict(os.environ)
    env.pop(_locks.TOKEN_ENV, None)
    return env


def _race_plan(root, merged=()):
    """A git repository holding a single-file plan of two signed-off phases -
    git, so the lock taken is the shared one that waits for its holder."""
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phases = []
    for pid in ("P1", "P2"):
        ph = _signed_phase(pid, "audit/%s" % (pid.lower(),))
        ph["review"]["model"] = "sonnet"
        if pid in merged:
            ph["mergedAt"] = "2026-01-01T00:00:00Z"
        phases.append(ph)
    return _write_plan(root, {"version": 2, "developmentBranch": "main"}, phases)


def _race(root, mpath, racers):
    """Run `racers` - (role, phaseId, value) - released together. Returns each
    racer's parsed answer, or {"ok": False, "why": <what it printed>}."""
    procs = []
    go = os.path.join(root, ".go")
    signal = os.path.join(root, ".held")
    for n, (role, pid, value) in enumerate(racers):
        ready = os.path.join(root, ".ready%d" % (n,))
        procs.append((ready, subprocess.Popen(
            [sys.executable, "-c", _RACER, _output.TESTS_DIR, role, root, mpath,
             pid, value, ready, go, signal], cwd=root, env=_child_env(),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)))
    deadline = time.time() + 60
    while not all(os.path.exists(r) for r, _p in procs) and time.time() < deadline:
        time.sleep(0.005)
    open(go, "w").close()
    answers = []
    for _ready, proc in procs:
        try:
            out = proc.communicate(timeout=90)[0].decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            proc.kill()
            out = proc.communicate()[0].decode("utf-8", "replace")
        try:
            answers.append(json.loads(out.strip().splitlines()[-1]))
        except Exception:
            answers.append({"ok": False, "why": out[-400:]})
    return answers


def _plan_phase(mpath, pid):
    return [p for p in _mio.read_json(mpath)["phases"] if p.get("id") == pid][0]


def _lock_cases(check):
    """The stamp and the head backfill write under the index lock, and a rollback
    restores the prior bytes atomically."""
    root = _harness.fixture_root("closephase-held")
    holder = None
    real_wait = _locks.WAIT_SECONDS
    try:
        mpath = _race_plan(root, merged=("P1",))
        with open(mpath, "rb") as fh:
            before = fh.read()
        holder = subprocess.Popen(
            [sys.executable, "-c", _HOLDER, _output.TESTS_DIR, root], cwd=root,
            env=_child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT)
        said = holder.stdout.readline().decode("utf-8", "replace").strip()
        # The holder is live for the whole window, so the default wait would only
        # make the case slower: it is shortened, never removed.
        _locks.WAIT_SECONDS = 0.2
        path1, why1 = M.stamp_merged(mpath, "P2", when="2026-02-02T02:02:02Z")[:2]
        path2, head2, why2 = M.record_merged_head(mpath, "P1", "a" * 40)[:3]
        with open(mpath, "rb") as fh:
            after = fh.read()
        check("lk1 with another run holding the index lock the stamp writes nothing, "
              "says the lock was not taken and names the re-run that stamps it "
              "(holder %r): %r" % (said, why1),
              said == "held 0" and path1 == "" and "not taken" in why1
              and "run close-phase again for P2" in why1 and after == before)
        check("lk2 ...and so does the head backfill, leaving the plan's bytes as "
              "they were: %r" % (why2,),
              path2 == "" and head2 == "" and "not taken" in why2
              and "run close-phase again for P1" in why2 and after == before)
        holder.stdin.close()
        holder.wait(timeout=30)
        holder = None
        path3, stamp3 = M.stamp_merged(mpath, "P2", when="2026-02-02T02:02:02Z")[:2]
        path4, head4, why4 = M.record_merged_head(mpath, "P1", "a" * 40)[:3]
        check("lk3 SECOND DIRECTION: with the lock free both write - the case that "
              "goes red when the lock is refused unconditionally: %r / %r"
              % (stamp3, why4),
              path3 == mpath and stamp3 == "2026-02-02T02:02:02Z"
              and _plan_phase(mpath, "P2").get("mergedAt") == stamp3
              and head4 == "a" * 40
              and _plan_phase(mpath, "P1").get("mergedHead") == "a" * 40)
    finally:
        _locks.WAIT_SECONDS = real_wait
        if holder is not None:
            holder.stdin.close()
            holder.wait(timeout=30)
        _harness.remove_tree(root)

    # THE ROLLBACK IS AN ATOMIC REPLACE. The write itself replaced the file, so the
    # file's inode right after it is the one an in-place rollback would keep; a
    # restore through temp-plus-replace leaves a different one, with the bytes back.
    root = _harness.fixture_root("closephase-inode")
    real_write, real_findings = M._mio.atomic_write_json, M._findings_of
    try:
        mpath = _write_plan(root, {"version": 2, "developmentBranch": "main"},
                            [_signed_phase("P1", "audit/p1")])
        with open(mpath, "rb") as fh:
            before = fh.read()
        written = []

        def recording_write(path, obj, **kw):
            real_write(path, obj, **kw)
            written.append(os.stat(path).st_ino)

        def stamped_is_a_finding(manifest_path):
            body = _mio.read_json(manifest_path)
            if any(p.get("mergedAt") for p in body.get("phases") or []):
                return set(["fixture: a stamped phase is a finding here"])
            return set()
        M._mio.atomic_write_json = recording_write
        M._findings_of = stamped_is_a_finding
        path5, why5 = M.stamp_merged(mpath, "P1", when="2026-03-03T03:03:03Z")[:2]
        with open(mpath, "rb") as fh:
            after = fh.read()
        final = os.stat(mpath).st_ino
        check("lk4 a stamp whose write introduces a finding restores the prior bytes "
              "through an atomic replace: the bytes match and the inode is not the "
              "one the write left, which an in-place rewrite keeps (written %r, "
              "now %r): %r" % (written, final, why5),
              path5 == "" and "restored" in why5 and after == before
              and len(written) == 1 and final != written[0])
        M._findings_of = lambda _m: set()
        path6, stamp6 = M.stamp_merged(mpath, "P1", when="2026-03-03T03:03:03Z")[:2]
        check("lk5 SECOND DIRECTION: a stamp introducing no finding stands - the case "
              "that goes red when every stamp is rolled back: %r" % (stamp6,),
              path6 == mpath
              and _plan_phase(mpath, "P1").get("mergedAt") == stamp6)
    finally:
        M._mio.atomic_write_json, M._findings_of = real_write, real_findings
        _harness.remove_tree(root)

    # THE RACES, between real processes released together.
    lost, unanswered = [], []
    for trial in range(_RACE_TRIALS):
        root = _harness.fixture_root("closephase-race")
        try:
            mpath = _race_plan(root)
            answers = _race(root, mpath, [("stamp", "P1", "2026-04-04T04:04:0%dZ" % trial),
                                          ("stamp", "P2", "2026-04-04T04:04:1%dZ" % trial)])
            unanswered += [a["why"] for a in answers if not a.get("ok")]
            lost += ["trial %d %s" % (trial, pid) for pid in ("P1", "P2")
                     if not _plan_phase(mpath, pid).get("mergedAt")]
        finally:
            _harness.remove_tree(root)
    check("lk6 two processes stamping different phases of one single-file plan, "
          "released together over %d trials, both answer ok and lose no mergedAt: "
          "lost %r, unanswered %r" % (_RACE_TRIALS, lost, unanswered),
          lost == [] and unanswered == [])

    # Alternating which writer is caught mid-write: an even trial holds the panel
    # save open while a stamp runs, an odd one holds the stamp open while a save runs.
    lost, unanswered = [], []
    for trial in range(_RACE_TRIALS):
        root = _harness.fixture_root("closephase-panel")
        try:
            mpath = _race_plan(root)
            when = "2026-05-05T05:05:0%dZ" % (trial,)
            roles = ("stamp-after", "panel-hold") if trial % 2 == 0 \
                else ("stamp-hold", "panel-after")
            answers = _race(root, mpath, [(roles[0], "P1", when),
                                          (roles[1], "P2", "opus")])
            unanswered += [a["why"] for a in answers if not a.get("ok")]
            if answers[0].get("ok") and _plan_phase(mpath, "P1").get("mergedAt") != when:
                lost.append("trial %d stamp" % (trial,))
            if answers[1].get("ok") and (_plan_phase(mpath, "P2").get("review")
                                         or {}).get("model") != "opus":
                lost.append("trial %d save" % (trial,))
        finally:
            _harness.remove_tree(root)
    check("lk7 stamps racing panel composition saves over %d trials, each writer "
          "in turn caught between its read and its write while the other runs, "
          "lose neither a stamp nor a save that answered ok: lost %r, "
          "unanswered %r" % (_RACE_TRIALS, lost, unanswered),
          lost == [] and unanswered == [])


# What the lock module says when it refuses to hand back a claim another session
# has taken over: built from parts, so it is one value the cases can count.
_TAKEN_OVER = "the index lock is held by %s now; this run's release was declined" \
    % ("another session",)


def _declining(real, said):
    """`release_index_lock` that gives the lock back as the real one does and then
    answers as a release the lock DECLINED - the claim having been taken over."""
    def release(lock, out=None):
        real(lock, out=out)
        if out is not None:
            out(said)
        return said
    return release


def _close_run(root, wt_mpath, *extra):
    """`(exit, text, answer)` of one close-phase run over `_worktree_fixture`, the
    answer read from the same run's `--json`."""
    lines = []
    code = M.main([wt_mpath, "P1", "--project", root, "--json"] + list(extra),
                  out=lines.append)
    text = "\n".join(lines)
    try:
        answer = json.loads(text)
    except ValueError:
        answer = {}
    return code, text, answer


def _stamped_is_a_finding(manifest_path):
    """A validator under which a stamped phase is the write's own finding, so every
    stamp is refused and its rollback is what runs."""
    body = _mio.read_json(manifest_path)
    if any(p.get("mergedAt") for p in body.get("phases") or []):
        return set(["fixture: a stamped phase is a finding here"])
    return set()


def _takeover_cases(check):
    """A stamp written under a lock another session took over, and a refused write
    whose rollback itself failed: neither may read as the ordinary outcome."""
    real_release = M._panel_write.release_index_lock
    real_restore, real_findings = M._panel_write.restore, M._findings_of

    # --- the release, at the function a close calls ---------------------------
    root = _harness.fixture_root("closephase-takeover-unit")
    try:
        mpath = _write_plan(root, {"version": 2, "developmentBranch": "main"},
                            [_signed_phase("P1", "audit/p1")])
        M._panel_write.release_index_lock = _declining(real_release, _TAKEN_OVER)
        try:
            got = M.stamp_merged(mpath, "P1", when="2026-06-06T06:06:06Z")
        finally:
            M._panel_write.release_index_lock = real_release
        notes = got[2] if len(got) > 2 else {}
        check("to1 a stamp whose index-lock release is DECLINED hands the release's "
              "sentence back beside the path it wrote, rather than dropping it: %r"
              % (got,),
              got[0] == mpath and notes.get("released") == _TAKEN_OVER)
        mpath2 = _write_plan(root, {"version": 2, "developmentBranch": "main"},
                             [_signed_phase("P1", "audit/p1")])
        got2 = M.stamp_merged(mpath2, "P1", when="2026-06-06T06:06:06Z")
        notes2 = got2[2] if len(got2) > 2 else None
        check("to2 SECOND DIRECTION: an ordinary release hands back no sentence - the "
              "case that goes red when every release is reported as taken over: %r"
              % (got2,),
              got2[0] == mpath2 and notes2 == {"released": "", "unrestored": False})
    finally:
        M._panel_write.release_index_lock = real_release
        _harness.remove_tree(root)

    # --- the release, in the close answer -------------------------------------
    for declined in (True, False):
        root = _harness.fixture_root("closephase-takeover")
        wt = None
        try:
            mpath, wt, wt_mpath, _git = _worktree_fixture(root)
            if declined:
                M._panel_write.release_index_lock = _declining(real_release,
                                                               _TAKEN_OVER)
            try:
                code, text, answer = _close_run(root, wt_mpath, "--keep-worktree",
                                                "--keep-branch")
            finally:
                M._panel_write.release_index_lock = real_release
            lines = []
            if answer:
                M.render(answer, out=lines.append)
            rendered = "\n".join(lines)
            if declined:
                check("to3 a close whose stamp was written under a lock taken over "
                      "carries the release sentence in its answer, and its rendered "
                      "text says it once, on a warning line: exit %r, warnings %r, "
                      "%r" % (code, answer.get("lockWarnings"), rendered[-400:]),
                      bool(_merged_at(mpath))
                      and answer.get("lockWarnings") == [_TAKEN_OVER]
                      and rendered.count(_TAKEN_OVER) == 1
                      and "WARNING" in [ln for ln in lines
                                        if _TAKEN_OVER in ln][0])
            else:
                check("to4 SECOND DIRECTION: a close whose release is ordinary adds "
                      "no warning to its answer or its text - the case that goes "
                      "red when a warning is written unconditionally: exit %r, "
                      "%r / %r" % (code, answer.get("lockWarnings"),
                                   rendered[-300:]),
                      code == M.E_OK and bool(_merged_at(mpath)) and bool(answer)
                      and not answer.get("lockWarnings")
                      and "WARNING" not in rendered)
        finally:
            M._panel_write.release_index_lock = real_release
            _harness.remove_tree(root)
            if wt and os.path.isdir(wt):
                _harness.remove_tree(wt)

    # --- a rollback that itself fails -----------------------------------------
    def _no_restore(_snap):
        raise OSError("No space left on device")
    root = _harness.fixture_root("closephase-unrestored-unit")
    try:
        for broken in (True, False):
            mpath = _write_plan(root, {"version": 2, "developmentBranch": "main"},
                                [_signed_phase("P1", "audit/p1")])
            M._findings_of = _stamped_is_a_finding
            if broken:
                M._panel_write.restore = _no_restore
            try:
                got = M.stamp_merged(mpath, "P1", when="2026-07-07T07:07:07Z")
            finally:
                M._panel_write.restore = real_restore
                M._findings_of = real_findings
            why = got[1]
            notes = got[2] if len(got) > 2 else {}
            if broken:
                check("to5 a refused stamp whose restore RAISES says the write landed "
                      "and was not rolled back, names the finding and the error, and "
                      "never says the file could not be written: %r" % (why,),
                      got[0] == "" and "was written and introduced" in why
                      and "fixture: a stamped phase is a finding here" in why
                      and "restoring its prior bytes failed" in why
                      and "No space left on device" in why
                      and "the plan holds the refused write" in why
                      and "could not be written" not in why
                      and notes.get("unrestored") is True
                      and bool(_merged_at(mpath)))
            else:
                check("to6 SECOND DIRECTION: a refused stamp whose restore works says "
                      "the prior bytes were restored and claims no stranded write - "
                      "the case that goes red when every rollback is reported as "
                      "failed: %r / %r" % (why, notes),
                      got[0] == "" and "restored" in why
                      and "holds the refused write" not in why
                      and notes.get("unrestored") is False
                      and not _merged_at(mpath))
    finally:
        M._panel_write.restore = real_restore
        M._findings_of = real_findings
        _harness.remove_tree(root)

    for broken in (True, False):
        root = _harness.fixture_root("closephase-unrestored")
        wt = None
        try:
            mpath, wt, wt_mpath, _git = _worktree_fixture(root)
            M._findings_of = _stamped_is_a_finding
            if broken:
                M._panel_write.restore = _no_restore
            try:
                code, text, answer = _close_run(root, wt_mpath)
            finally:
                M._panel_write.restore = real_restore
                M._findings_of = real_findings
            lines = []
            if answer:
                M.render(answer, out=lines.append)
            rendered = "\n".join(lines)
            if broken:
                check("to7 a close whose refused stamp could not be rolled back exits "
                      "as a failure, says the plan holds the refused write, keeps "
                      "the worktree, and never says mergedAt could not be written: "
                      "exit %r, %r" % (code, rendered[-500:]),
                      code not in (M.E_OK,) and bool(answer)
                      and "the plan holds the refused write" in rendered
                      and "could not be written" not in rendered
                      and "NOT written" not in rendered
                      and os.path.isdir(wt))
            else:
                check("to8 SECOND DIRECTION: a refused stamp that WAS rolled back is "
                      "a failing exit that says so and claims no stranded write - "
                      "the case that goes red when the stranded-write sentence is "
                      "printed for every refusal: exit %r, %r"
                      % (code, rendered[-400:]),
                      code not in (M.E_OK,) and bool(answer)
                      and "restored" in rendered
                      and "holds the refused write" not in rendered
                      and not _merged_at(mpath))
        finally:
            M._panel_write.restore = real_restore
            M._findings_of = real_findings
            _harness.remove_tree(root)
            if wt and os.path.isdir(wt):
                _harness.remove_tree(wt)


def _cli(mpath, root, *extra):
    """`(exit, stdout)` of this command run as the main loop runs it: a process,
    with the session's own variables dropped."""
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("CLAUDE") and k != "AUDIT_LOCK_TOKENS")
    done = subprocess.run(
        [sys.executable, _loader.script_path("close-phase.py"), mpath, "P1",
         "--project", root] + list(extra),
        cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8")
    return done.returncode, done.stdout


def _sl_repo(root, dirty=False):
    """A signed-off phase branch one commit ahead of `main`, standing on main -
    with, when `dirty`, an uncommitted edit there that refuses the landing."""
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phase = _signed_phase("P1", "audit/p1-demo")
    mpath = _write_plan(root, {"developmentBranch": "main"}, [phase])
    with open(os.path.join(root, "tracked.txt"), "w") as fh:
        fh.write("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p1-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    git("checkout", "-q", "main")
    if dirty:
        with open(os.path.join(root, "tracked.txt"), "a") as fh:
            fh.write("uncommitted\n")
    return git, mpath


NESTED_DIRTY_CLAUSE = ("nested project - uncommitted_declared names the "
                       "declared file in plan spelling")


def _nested_uncommitted_cases(check):
    """Both topologies, each a real checkout with a linked worktree holding the
    phase branch: a member project at `member/`, and `meta.gitRoot` below the
    project at `test/`."""
    root = os.path.realpath(_harness.fixture_root("closephase-nested-"))
    ident = ("git", "-c", "user.email=fixture@example.com", "-c",
             "user.name=Fixture", "-c", "commit.gpgsign=false")

    def world(top, rel, branch):
        os.makedirs(os.path.join(top, os.path.dirname(rel)))
        with open(os.path.join(top, rel), "w") as fh:
            fh.write("v1\n")
        _harness.git(None, "init", "-q", top, prefix=ident)
        for argv in (("add", "-A"), ("commit", "-qm", "base"),
                     ("branch", branch)):
            _harness.git(top, *argv, prefix=ident)
        tree = top + "-wt"
        _harness.git(top, "worktree", "add", "-q", tree, branch, prefix=ident)
        with open(os.path.join(tree, rel), "w") as fh:
            fh.write("v2 in the phase tree\n")
        return tree

    repo = os.path.join(root, "repo")
    member_tree = world(repo, "member/src/a.py", "audit/p1-member")
    got_member = M.uncommitted_declared(repo, os.path.join(repo, "member"),
                                        {"path": member_tree},
                                        ["src/a.py", "src/b.py"])
    check("nu1 %s (a member project: %r)" % (NESTED_DIRTY_CLAUSE, got_member),
          got_member == ["src/a.py"])

    outer = os.path.join(root, "outer")
    below = os.path.join(outer, "test")
    os.makedirs(outer)
    below_tree = world(below, "src/a.py", "audit/p1-below")
    got_below = M.uncommitted_declared(below, outer, {"path": below_tree},
                                       ["test/src/a.py"])
    check("nu2 %s (meta.gitRoot below the project: the file carries the test/ "
          "prefix the plan spells: %r)" % (NESTED_DIRTY_CLAUSE, got_below),
          got_below == ["test/src/a.py"])

    _harness.git(below_tree, "commit", "-qam", "tip", prefix=ident)
    scratch = M.tip_scope(below, outer, "audit/p1-below", ["test/src/a.py"])
    try:
        text = None
        if scratch:
            with open(os.path.join(scratch, "test", "src", "a.py")) as fh:
                text = fh.read()
    finally:
        if scratch:
            _output.remove_tree(scratch)
    check("nu3 %s (the tip writer lays the branch tip's declared file out in "
          "plan spelling too: %r)" % (NESTED_DIRTY_CLAUSE, text),
          text == "v2 in the phase tree\n")


def _sl_on_main(git):
    """Whether the phase's work reached `main` - asked of `main` itself, since a
    landing deletes the branch it merged."""
    return git("cat-file", "-e", "main:work.txt").returncode == 0


def _success_line_cases(check):
    """A landing, said in one line naming the merge and the record it wrote; a
    preview, a refusal and `--verbose`, in full."""
    root = _harness.fixture_root("closephase-sl-")
    git, mpath = _sl_repo(root)
    code, short = _cli(mpath, root)
    lines = short.splitlines()
    check("sl1 a landing prints ONE line within the byte bound, naming the "
          "branch, its parent, the merged head and the file the merge was "
          "recorded in: %r" % (short,),
          code == 0 and len(lines) == 1 and _sl_on_main(git)
          and len(lines[0].encode("utf-8")) <= 200
          and lines[0].startswith("[close-phase] audit/p1-demo -> main")
          and "written to docs/audit/audit-plan.json" in lines[0]
          and "mergedHead = " in lines[0])
    vroot = _harness.fixture_root("closephase-sl-verbose-")
    vgit, vmpath = _sl_repo(vroot)
    vcode, verbose = _cli(vmpath, vroot, "--verbose")
    check("sl2 ...and `--verbose` prints what a landing always printed: every "
          "git step with its exit, and the fields written: %r"
          % (verbose[-200:],),
          vcode == 0 and _sl_on_main(vgit) and len(verbose.splitlines()) > 3
          and any(ln.startswith("  git ") for ln in verbose.splitlines())
          and any(ln.startswith("  mergedAt = ")
                  for ln in verbose.splitlines()))
    proot = _harness.fixture_root("closephase-sl-preview-")
    _pgit, pmpath = _sl_repo(proot)
    preview = _cli(pmpath, proot, "--dry-run")
    check("sl3 a preview is a success that still owes the reader its plan, so "
          "it prints in full: %r" % (preview[1][-200:],),
          preview[0] == 0 and "would run: git " in preview[1]
          and len(preview[1].splitlines()) > 1)
    rroot = _harness.fixture_root("closephase-sl-refused-")
    _rgit, rmpath = _sl_repo(rroot, dirty=True)
    refused = _cli(rmpath, rroot)
    check("sl4 a refusal prints in full, `--verbose` or not - the deny twin of "
          "sl1: %r" % (refused[1][-200:],),
          refused[0] != 0 and "REFUSED: " in refused[1]
          and len(refused[1].splitlines()) > 1
          and refused == _cli(rmpath, rroot, "--verbose"))


# --- where a landing leaves the checkout and its record ---------------------------
# A landing's postcondition is read off the repository once it has finished, not
# off the steps it took: HEAD of the checkout that ran it is the parent, and no
# landing record - this phase's own or an earlier landing's - is left uncommitted.
# Both states below were observed after a real landing printed "landed".
_HO_STAMP = "2026-01-01T00:00:00Z"


def _ho_repo(name, leftover=False, foreign_meta=False, dirty_tracked=False):
    """`(root, mpath, git)` - a main checkout standing on `audit/p2-demo`, one
    commit ahead of `main`, signed off and ready to land. With `leftover`, an
    EARLIER landing's stamp for P1 sits in the working copy of the plan and in no
    commit; with `foreign_meta`, so does an edit to the plan's meta that no
    landing wrote; with `dirty_tracked`, an unrelated tracked file is edited."""
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    phases = [_signed_phase("P1", "audit/p1-demo"),
              _signed_phase("P2", "audit/p2-demo")]
    mpath = _write_plan(root, {"developmentBranch": "main"}, phases)
    with open(os.path.join(root, "tracked.txt"), "w") as fh:
        fh.write("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p2-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    body = json.loads(open(mpath).read())
    if leftover:
        body["phases"][0].update(status="done", mergedAt=_HO_STAMP,
                                 mergedHead="a" * 40)
    if foreign_meta:
        body["meta"]["note"] = "somebody else's edit"
    with open(mpath, "w") as fh:
        json.dump(body, fh)
    if dirty_tracked:
        with open(os.path.join(root, "tracked.txt"), "a") as fh:
            fh.write("uncommitted work\n")
    return root, mpath, git


def _ho_head_plan(git):
    """The plan as `main` commits it, parsed."""
    return json.loads(git("show", "main:docs/audit/audit-plan.json"
                          ).stdout.decode())


def _ho_stamped(git, pid):
    """`mergedAt` the plan on `main` records for `pid`, or None."""
    return [p.get("mergedAt") for p in _ho_head_plan(git)["phases"]
            if p.get("id") == pid][0]


def _ho_status(git, *paths):
    return git("status", "--porcelain", "--", *paths).stdout.decode().strip()


def _ho_sharded_repo(name):
    """`_ho_repo`'s state B in a sharded plan: the index and one shard per phase,
    P1's stamp (its shard, and the status its index stub mirrors) in the working
    copy only. `(root, mpath, git)`."""
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    base = os.path.join(root, "docs", "audit")
    os.makedirs(os.path.join(base, "phases"))
    phases = [_signed_phase("P1", "audit/p1-demo"),
              _signed_phase("P2", "audit/p2-demo")]

    def write(stamped):
        for ph in phases:
            body = dict(ph)
            if stamped and ph["id"] == "P1":
                body.update(status="done", mergedAt=_HO_STAMP,
                            mergedHead="a" * 40)
            with open(os.path.join(base, "phases", ph["id"] + ".json"),
                      "w") as fh:
                json.dump(body, fh)
        with open(os.path.join(base, "audit-plan.json"), "w") as fh:
            json.dump({"meta": {"developmentBranch": "main"}, "phases": [
                {"id": ph["id"], "title": ph["title"],
                 "status": "done" if stamped and ph["id"] == "P1"
                 else ph["status"], "shard": "phases/%s.json" % (ph["id"],)}
                for ph in phases]}, fh)
    write(False)
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "audit/p2-demo")
    with open(os.path.join(root, "work.txt"), "w") as fh:
        fh.write("work\n")
    git("add", "-A")
    git("commit", "-q", "-m", "work")
    write(True)
    return root, os.path.join(base, "audit-plan.json"), git


def _head_on_target_cases(check):
    """The checkout a landing ran in ends on the parent, at the landed commit,
    and an earlier landing's uncommitted record is committed with this one -
    or the output says why it could not be."""
    # THE STATE A: the main checkout holds unrelated uncommitted work, so the
    # switch decided at the start is refused, and the merge fast-forwards the
    # parent past a HEAD that stays on the branch.
    for tag, extra, branch_kept in (("keep", ["--keep-branch"], True),
                                    ("delete", ["--delete-branch"], False)):
        root, mpath, git = _ho_repo("closephase-ho-dirty-%s" % (tag,),
                                    dirty_tracked=True)
        try:
            lines = []
            code = M.main([mpath, "P2", "--project", root] + extra,
                          out=lines.append)
            text = "\n".join(lines)
            head = git("branch", "--show-current").stdout.decode().strip()
            main_sha = git("rev-parse", "main").stdout.decode().strip()
            head_sha = git("rev-parse", "HEAD").stdout.decode().strip()
            with open(os.path.join(root, "tracked.txt")) as fh:
                work_kept = fh.read() == "base\nuncommitted work\n"
            check("ho1-%s the main checkout holding unrelated uncommitted work "
                  "still ends ON the parent at the landed commit, the work "
                  "untouched, this landing's record committed, and the branch "
                  "%s: exit %r, head %r, %r, kept work %r, %s"
                  % (tag, "kept" if branch_kept else "deleted", code, head,
                     head_sha[:8] == main_sha[:8], work_kept, text[-400:]),
                  code == M.E_OK and head == "main" and head_sha == main_sha
                  and work_kept and bool(_ho_stamped(git, "P2"))
                  and _ho_status(git, "docs/audit/audit-plan.json") == ""
                  and _has_ref(git, "audit/p2-demo") == branch_kept)
        finally:
            _harness.remove_tree(root)
    # THE STATE B: an earlier landing's stamp was left in the working copy, so
    # this checkout is dirty too, and the stamp commit refused to carry it.
    root, mpath, git = _ho_repo("closephase-ho-leftover", leftover=True)
    try:
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        text = "\n".join(lines)
        head = git("branch", "--show-current").stdout.decode().strip()
        check("ho2 an EARLIER landing's uncommitted record is committed by the "
              "next landing, and HEAD ends on the parent: exit %r, head %r, P1 "
              "%r, P2 %r, plan %r, %s"
              % (code, head, _ho_stamped(git, "P1"), _ho_stamped(git, "P2"),
                 _ho_status(git, "docs/audit/audit-plan.json"), text[-400:]),
              code == M.E_OK and head == "main"
              and _ho_stamped(git, "P1") == _HO_STAMP
              and bool(_ho_stamped(git, "P2"))
              and _ho_status(git, "docs/audit/audit-plan.json") == "")
    finally:
        _harness.remove_tree(root)
    # THE OVER-FIRE TWIN: the same leftover beside an edit nobody's landing
    # wrote. Committing the plan would carry that edit under a landing subject,
    # so nothing is committed - and the output says the landing is not settled
    # rather than printing it as done. HEAD is still moved: that repair never
    # carries a byte.
    root, mpath, git = _ho_repo("closephase-ho-foreign", leftover=True,
                                foreign_meta=True)
    try:
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        text = "\n".join(lines)
        head = git("branch", "--show-current").stdout.decode().strip()
        check("ho3 THE OVER-FIRE TWIN: a leftover stamp beside an edit no "
              "landing wrote commits NOTHING of the plan, the landing is NOT "
              "settled - said with the file and the reason, and a non-zero "
              "exit - while HEAD still ends on the parent: exit %r, head %r, "
              "P1 %r, P2 %r, %s"
              % (code, head, _ho_stamped(git, "P1"), _ho_stamped(git, "P2"),
                 text[-500:]),
              code != M.E_OK and head == "main"
              and _ho_stamped(git, "P1") is None
              and _ho_stamped(git, "P2") is None
              and "NOT settled" in text and "audit-plan.json" in text
              and "somebody else" not in git("show", "main:docs/audit/"
                                             "audit-plan.json"
                                             ).stdout.decode())
    finally:
        _harness.remove_tree(root)
    # THE SAME STATE WITH NO EARLIER STAMP: this phase's own stamp is the one
    # left uncommitted, beside an edit no landing wrote. The landing's record is
    # in no commit, so it is NOT settled and the exit says so - the over-fire
    # twin above held only when an earlier stamp was also in the way.
    root, mpath, git = _ho_repo("closephase-ho-own", foreign_meta=True)
    try:
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        text = "\n".join(lines)
        head = git("branch", "--show-current").stdout.decode().strip()
        check("ho8 this phase's OWN stamp left uncommitted beside an edit no "
              "landing wrote is NOT settled - said with the phase and the file, "
              "a non-zero exit, nothing of the plan committed: exit %r, head "
              "%r, P2 %r, %s"
              % (code, head, _ho_stamped(git, "P2"), text[-500:]),
              code != M.E_OK and head == "main"
              and _ho_stamped(git, "P2") is None
              and "landing NOT settled: the stamp of P2 is not committed" in text
              and "audit-plan.json" in text)
    finally:
        _harness.remove_tree(root)
    # THE ALLOW CASE for the switch: a clean checkout is switched at the start
    # as it always was (mt1), and an uncommitted edit to a phase this landing
    # does not own is no leftover - a phase edit that is no stamp stays put.
    root, mpath, git = _ho_repo("closephase-ho-notstamp")
    try:
        body = json.loads(open(mpath).read())
        body["phases"][0]["title"] = "retitled by hand"
        with open(mpath, "w") as fh:
            json.dump(body, fh)
        lines = []
        M.main([mpath, "P2", "--project", root], out=lines.append)
        check("ho4 an uncommitted edit to another phase that is NOT a landing "
              "stamp is not committed as one: P1's title on main is %r and its "
              "stamp %r"
              % (_ho_head_plan(git)["phases"][0].get("title"),
                 _ho_stamped(git, "P1")),
              _ho_head_plan(git)["phases"][0].get("title") == "One"
              and _ho_stamped(git, "P1") is None)
    finally:
        _harness.remove_tree(root)
    # THE SAME STATE B IN A SHARDED PLAN, where the earlier stamp is a file of
    # its own: it is committed by its own state commit, not folded into this
    # phase's, and nothing of the landing is left in the tree.
    root, mpath, git = _ho_sharded_repo("closephase-ho-shards")
    try:
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        head = git("branch", "--show-current").stdout.decode().strip()
        shard = json.loads(git("show", "main:docs/audit/phases/P1.json"
                               ).stdout.decode())
        mine = json.loads(git("show", "main:docs/audit/phases/P2.json"
                              ).stdout.decode())
        left = _ho_status(git, "docs/audit")
        subjects = git("log", "--format=%s", "-4", "main").stdout.decode()
        check("ho6 in a sharded plan an earlier landing's stamp is committed in a "
              "commit of its own by the next landing - both shards stamped on the "
              "parent, nothing under docs/audit left uncommitted, HEAD on the "
              "parent: exit %r, head %r, P1 %r, P2 %r, left %r, %r, %s"
              % (code, head, shard.get("mergedAt"), mine.get("mergedAt"), left,
                 subjects, "\n".join(lines)[-300:]),
              code == M.E_OK and head == "main"
              and shard.get("mergedAt") == _HO_STAMP
              and bool(mine.get("mergedAt")) and left == ""
              and subjects.count("phase P1 - landed on main") == 1
              and subjects.count("phase P2 - landed on main") == 1)
    finally:
        _harness.remove_tree(root)
    # SAID PLAINLY, NOT FORCED: a checkout behind the parent holding uncommitted
    # work is not switched - that would carry the work onto a commit it never saw -
    # and the landing says it is not settled and exits non-zero.
    root, mpath, git = _ho_repo("closephase-ho-behind", dirty_tracked=True)
    try:
        M.main([mpath, "P2", "--project", root, "--keep-branch"],
               out=lambda _line: None)
        with open(os.path.join(root, "later.txt"), "w") as fh:
            fh.write("a later commit on the parent\n")
        git("add", "later.txt")
        git("commit", "-q", "-m", "later")
        git("checkout", "-q", "audit/p2-demo")
        lines = []
        code = M.main([mpath, "P2", "--project", root, "--keep-branch"],
                      out=lines.append)
        text = "\n".join(lines)
        head = git("branch", "--show-current").stdout.decode().strip()
        with open(os.path.join(root, "tracked.txt")) as fh:
            work_kept = fh.read() == "base\nuncommitted work\n"
        check("ho7 a checkout BEHIND the parent holding uncommitted work stays on "
              "the branch, the work untouched, and the landing says it is NOT "
              "settled and why - exit %r, head %r, kept work %r, %s"
              % (code, head, work_kept, text[-400:]),
              code != M.E_OK and head == "audit/p2-demo" and work_kept
              and "NOT settled" in text and "never saw" in text)
    finally:
        _harness.remove_tree(root)
    # A RE-RUN REPAIRS THE HEAD: the branch kept and contained, the checkout
    # put back on it by hand - the state a landing that did not switch left,
    # the record already on the branch the parent was carried to.
    root, mpath, git = _ho_repo("closephase-ho-rerun", dirty_tracked=True)
    try:
        M.main([mpath, "P2", "--project", root, "--keep-branch"],
               out=lambda _line: None)
        git("checkout", "-q", "audit/p2-demo")
        lines = []
        code = M.main([mpath, "P2", "--project", root, "--keep-branch"],
                      out=lines.append)
        head = git("branch", "--show-current").stdout.decode().strip()
        check("ho5 a re-run over a contained branch whose checkout still stands "
              "on it puts the checkout on the parent: exit %r, head %r, %s"
              % (code, head, "\n".join(lines)[-300:]),
              code == M.E_OK and head == "main")
    finally:
        _harness.remove_tree(root)


# --- two landings in a row into one main worktree ---------------------------------
# After a landing exits, the session's hook in the checkout holding the parent
# appends the sign-off rows that landing caused, and nothing commits them. The
# next landing has to commit that record and land, not refuse over it - and
# still refuse, committing nothing, when anything else is uncommitted there.
_TR_SHARD = "docs/audit/journal/2026-12.s1.jsonl"
_TR_ROW = json.dumps({"action": "phase.status", "summary": "P1 signed off",
                      "via": "hook", "details": {"phaseId": "P1",
                                                 "from": "in_progress",
                                                 "to": "done"}})


def _tr_phase_tree(root, git, pid, branch, name):
    """A linked worktree on `branch`, off main's HEAD, the plugin's marker in
    it, one commit ahead - the tree a phase ran in. Its path."""
    wt = root + "-" + pid.lower()
    git("worktree", "add", "-q", "-b", branch, wt)
    wgit = _fixture_git(wt)
    with open(os.path.join(wt, name), "w") as fh:
        fh.write("work of %s\n" % (pid,))
    wgit("add", "-A")
    wgit("commit", "-q", "-m", "work of %s" % (pid,))
    admin = wgit("rev-parse", "--git-dir").stdout.decode().strip()
    admin = admin if os.path.isabs(admin) else os.path.join(wt, admin)
    with open(os.path.join(admin, W.PROVENANCE_FILE), "w") as fh:
        json.dump({"createdBy": W.PROVENANCE_MARK, "phaseId": pid,
                   "branch": branch}, fh)
    return wt


def _tr_after_first(name):
    """`(root, mpath, git, clean_after_first, code_first)` - P1 landed from its
    own worktree into the main worktree on `main`, the hook's row for that
    landing then appended to a committed journal shard there, and P2's
    worktree made off main's HEAD after it."""
    root = _harness.fixture_root(name)
    git = _fixture_git(root)
    _init_fixture_repo(git)
    mpath = _write_plan(root, {"developmentBranch": "main"},
                        [_signed_phase("P1", "audit/p1-demo"),
                         _signed_phase("P2", "audit/p2-demo")])
    os.makedirs(os.path.join(root, "docs", "audit", "journal"))
    with open(os.path.join(root, *_TR_SHARD.split("/")), "w") as fh:
        fh.write(json.dumps({"action": "phase.add",
                             "details": {"phaseId": "P0"}}) + "\n")
    with open(os.path.join(root, "tracked.txt"), "w") as fh:
        fh.write("base\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    _tr_phase_tree(root, git, "P1", "audit/p1-demo", "p1.txt")
    code = M.main([mpath, "P1", "--project", root], out=lambda line: None)
    clean = git("status", "--porcelain").stdout.decode().strip()
    with open(os.path.join(root, *_TR_SHARD.split("/")), "a") as fh:
        fh.write(_TR_ROW + "\n")
    _tr_phase_tree(root, git, "P2", "audit/p2-demo", "p2.txt")
    return root, mpath, git, clean, code


def _tr_rows_at_main(git):
    """How many times main's commit of the shard holds the hook's row."""
    done = git("show", "main:%s" % (_TR_SHARD,))
    return done.stdout.decode().count(_TR_ROW) if done.returncode == 0 else -1


def _tr_remove(root):
    for path in (root, root + "-p1", root + "-p2"):
        if os.path.isdir(path):
            _harness.remove_tree(path)


def _two_landings_cases(check):
    """The second of two landings into one main worktree is not refused over
    the trail the first one's hook left, and that trail ends up committed; the
    same trail beside any other change still refuses, committing nothing."""
    root = None
    try:
        root, mpath, git, clean, first = _tr_after_first("closephase-tr-two")
        lines = []
        code = M.main([mpath, "P2", "--project", root], out=lines.append)
        text = "\n".join(lines)
        subjects = git("log", "--format=%s", "main").stdout.decode()
        check("tr1 two phases landed in a row into one main worktree: the "
              "second landing is not refused over the rows the first one's "
              "hook left, those rows are committed on main exactly once, in a "
              "record commit of their own, P2 is stamped there and the "
              "worktree ends clean: first exit %r, clean after it %r, exit %r, "
              "rows at main %r, status %r, %s"
              % (first, clean, code, _tr_rows_at_main(git),
                 _ho_status(git), text[-500:]),
              first == M.E_OK and clean == "" and code == M.E_OK
              and _tr_rows_at_main(git) == 1 and _ho_status(git) == ""
              and bool(_ho_stamped(git, "P2"))
              and subjects.count("record left uncommitted on main") == 1
              and _has_ref(git, "audit/p2-demo") is False)
    finally:
        if root:
            _tr_remove(root)
    # THE OVER-FIRE TWIN: the same trail beside an edit to a tracked file. The
    # landing refuses as it always did, main does not move, and the trail is not
    # committed either - a record commit is no way to carry somebody's work.
    for tag, spoil in (("tracked", "tracked"), ("rewritten", "rewritten"),
                       ("collides", "collides")):
        root = None
        try:
            root, mpath, git, clean, first = _tr_after_first(
                "closephase-tr-%s" % (tag,))
            if spoil == "tracked":
                with open(os.path.join(root, "tracked.txt"), "a") as fh:
                    fh.write("uncommitted work\n")
                said = "tracked.txt is not an audit-state record"
            elif spoil == "collides":
                # The branch writes the same shard, so git's merge would stop
                # over the uncommitted rows and a commit of them would collide.
                wt = root + "-p2"
                with open(os.path.join(wt, *_TR_SHARD.split("/")), "a") as fh:
                    fh.write(json.dumps({"action": "x",
                                         "details": {"phaseId": "P2"}}) + "\n")
                _fixture_git(wt)("commit", "-q", "-am", "a row on the branch")
                said = "changed by audit/p2-demo as well"
            else:
                # Not an append: the committed row itself is rewritten.
                with open(os.path.join(root, *_TR_SHARD.split("/")), "w") as fh:
                    fh.write(_TR_ROW + "\n")
                said = "no longer begins with what HEAD holds"
            before = git("rev-parse", "main").stdout.decode().strip()
            lines = []
            code = M.main([mpath, "P2", "--project", root], out=lines.append)
            text = "\n".join(lines)
            after = git("rev-parse", "main").stdout.decode().strip()
            check("tr2-%s the trail beside a change that is not a trail row "
                  "still refuses the landing, main does not move, and nothing "
                  "is committed - the output says why the trail was not: exit "
                  "%r, moved %r, rows at main %r, %s"
                  % (tag, code, before != after, _tr_rows_at_main(git),
                     text[-500:]),
                  code == M.E_FAIL and before == after
                  and _tr_rows_at_main(git) == 0 and "REFUSED" in text
                  and said in text)
        finally:
            if root:
                _tr_remove(root)
    root = None
    try:
        root, mpath, git, clean, first = _tr_after_first("closephase-tr-dry")
        before = git("rev-parse", "main").stdout.decode().strip()
        lines = []
        code = M.main([mpath, "P2", "--project", root, "--dry-run"],
                      out=lines.append)
        text = "\n".join(lines)
        after = git("rev-parse", "main").stdout.decode().strip()
        check("tr3 a preview over the same trail is no refusal: it says the "
              "record would be committed once the merge lands, and commits "
              "nothing: exit %r, moved %r, rows at main %r, %s"
              % (code, before != after, _tr_rows_at_main(git), text[-400:]),
              code == M.E_OK and before == after
              and _tr_rows_at_main(git) == 0 and "REFUSED" not in text
              and "would commit, once the merge lands" in text
              and _TR_SHARD in text)
    finally:
        if root:
            _tr_remove(root)


# --- the stages, each in a process of its own ----------------------------------
# A full run lasts as long as its longest block, at best, and the time goes to
# process starts - every close is a fresh interpreter, every fixture a run of
# `git` calls. The review-answer chain was one block that called the next at
# its end; it is cut at each of those calls, where no later block reads a name
# an earlier one bound, and every half is a row of its own placed right after
# its caller's, so the replayed case order is the one a run in one process
# gives. `_harness.stage_faults` reads that each block runs in exactly one row.
def _conflict_fixture(name):
    """`(root, git, wt)`: `main` checked out in `root`, `feature/p1` in the
    linked worktree `wt`, each with its own commit rewriting `a.txt`, so the
    two lines of history really conflict on that one path."""
    base = tempfile.mkdtemp(prefix="close-phase-%s-" % (name,))
    root = os.path.join(base, "repo")
    os.makedirs(root)
    git = _fixture_git(root)
    _init_fixture_repo(git)

    def put(where, text):
        with open(os.path.join(where, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write(text)
    put(root, "base\n")
    git("add", "a.txt")
    git("commit", "-q", "-m", "base")
    wt = os.path.join(base, "wt")
    git("worktree", "add", "-q", "-b", "feature/p1", wt)
    put(wt, "the phase's line\n")
    _fixture_git(wt)("commit", "-q", "-am", "phase")
    put(root, "the parent's line\n")
    git("commit", "-q", "-am", "parent")
    return base, root, git


def _conflict_land(root, no_ff, the_plan=None):
    """`(exit, answer, plan)` of a real landing of feature/p1 into main."""
    pl = the_plan or M.plan(M.observe(root, "feature/p1", "main", cwd=root),
                            "feature/p1", "main", ALL_ON, no_ff=no_ff)
    code, ans = M.close(root, pl, "feature/p1", "main",
                        settled_now=SETTLED_OK)
    return code, ans, pl


def _parent_state(git, root):
    """What the parent checkout holds after a landing: MERGE_HEAD, HEAD, the
    porcelain status and whether `a.txt` carries a conflict marker."""
    with open(os.path.join(root, "a.txt"), encoding="utf-8") as fh:
        text = fh.read()
    return {"mergeHead": git("rev-parse", "-q", "--verify",
                             "MERGE_HEAD").returncode == 0,
            "head": git("rev-parse", "HEAD").stdout.decode().strip(),
            "status": git("status", "--porcelain").stdout.decode().strip(),
            "markers": text.count("<<<<<<<")}


def _conflict_cases(check):
    """A `--no-ff` landing that conflicts in the parent's checkout is aborted
    and named, against real repositories, because the conflict state is git's
    and a fake runner would only encode what the code assumes of it."""
    made = []
    try:
        base, root, git = _conflict_fixture("cf1")
        made.append(base)
        head = git("rev-parse", "HEAD").stdout.decode().strip()
        code, ans, pl = _conflict_land(root, True)
        st = _parent_state(git, root)
        why = (ans.get("refusal") or {}).get("why", "")
        remedy = (ans.get("refusal") or {}).get("remedy", "")
        check("cf1 a --no-ff landing whose merge conflicts exits E_FAIL, not "
              "the not-a-fast-forward exit whose answer is --no-ff again, and "
              "the refusal names the conflicting path: exit %r mode %r %r"
              % (code, pl["merge"]["mode"], why),
              pl["merge"]["mode"] == "in-parent-worktree"
              and code == M.E_FAIL and ans.get("conflicted") == ["a.txt"]
              and "a.txt" in why and "aborted" in why and head in why)
        check("cf2 ...and the parent checkout is left as it was found: no "
              "MERGE_HEAD, no conflict marker, a clean status, HEAD unchanged: "
              "%r (HEAD before %s)" % (st, head),
              st == {"mergeHead": False, "head": head, "status": "",
                     "markers": 0})
        check("cf3 ...and the remedy resolves on the phase's side and never "
              "rebases: %r" % (remedy,),
              "phase's checkout" in remedy and "never rebase" in remedy)

        base, root, git = _conflict_fixture("cf4")
        made.append(base)
        head = git("rev-parse", "HEAD").stdout.decode().strip()
        code, ans, pl = _conflict_land(root, False)
        st = _parent_state(git, root)
        check("cf4 THE TWIN: the same diverged history without --no-ff is a "
              "plain not-a-fast-forward - exit E_NOT_FF, no abort issued, the "
              "parent untouched: exit %r steps %r %r"
              % (code, [s["argv"] for s in ans["steps"]], st),
              code == M.E_NOT_FF and "conflicted" not in ans
              and not any("--abort" in s["argv"] for s in ans["steps"])
              and st == {"mergeHead": False, "head": head, "status": "",
                         "markers": 0})

        base, root, git = _conflict_fixture("cf5")
        made.append(base)
        pl = M.plan(M.observe(root, "feature/p1", "main", cwd=root),
                    "feature/p1", "main", ALL_ON, no_ff=True)
        git("checkout", "-q", "-b", "other", "HEAD~1")
        with open(os.path.join(root, "b.txt"), "w", encoding="utf-8") as fh:
            fh.write("other\n")
        git("add", "b.txt")
        git("commit", "-q", "-m", "other")
        other = git("rev-parse", "HEAD").stdout.decode().strip()
        git("checkout", "-q", "main")
        git("merge", "-q", "--no-ff", "--no-commit", "other")
        held = git("rev-parse", "-q", "--verify",
                   "MERGE_HEAD").stdout.decode().strip()
        code, ans, _pl = _conflict_land(root, True, the_plan=pl)
        after = git("rev-parse", "-q", "--verify",
                    "MERGE_HEAD").stdout.decode().strip()
        check("cf5 a merge the parent checkout already had in progress before "
              "the run is never the one aborted: MERGE_HEAD still names the "
              "other branch, and no abort was issued: held %r after %r exit %r "
              "steps %r" % (held, after, code,
                            [s["argv"] for s in ans["steps"]]),
              held == other and after == other and "conflicted" not in ans
              and not any("--abort" in s["argv"] for s in ans["steps"])
              and code != M.E_OK)
    finally:
        for base in made:
            _harness.remove_tree(base)


def _landed_refused_stamp_cases(check):
    """A state commit the verb made and then refused (a commit on a HEAD that
    moved) is the landing commit, its refusal a warning beside it; a refusal
    that committed nothing stays `landingCommitWhy`."""
    sha = "0123456789abcdef0123456789abcdef01234567"

    class _Proc(object):
        def __init__(self, answer, code):
            self.returncode, self._out = code, json.dumps(answer).encode("utf-8")

        def communicate(self, timeout=None):
            return self._out, b""

    real = M.subprocess.Popen
    try:
        M.subprocess.Popen = lambda *a, **k: _Proc(
            {"committed": True, "commit": sha, "refused": "HEAD moved during "
             "the commit", "indexLeft": []}, 1)
        landed = M._commit_stamp("plan.json", "P1", os.getcwd(), "main")
        M.subprocess.Popen = lambda *a, **k: _Proc(
            {"committed": False, "commit": None, "refused": "HEAD moved "
             "during the commit"}, 1)
        refused = M._commit_stamp("plan.json", "P1", os.getcwd(), "main")
    finally:
        M.subprocess.Popen = real
    lines = []
    M._render_left(landed, lines.append)
    check("lcr1 a landing-mark commit made on a moved HEAD (committed, then "
          "refused) is recorded as the landing commit, the refusal a warning "
          "line beside it and not landingCommitWhy: %r" % ((landed, lines),),
          landed.get("landingCommits") == [sha]
          and landed.get("landingCommitWhy") == ""
          and landed.get("landingCommitWarning") == "HEAD moved during the commit"
          and lines == ["  warning: the landing commit was made and then "
                        "refused: HEAD moved during the commit"])
    check("lcr2 THE TWIN: a refusal that committed nothing is still the "
          "landingCommitWhy, with no landing commit: %r" % (refused,),
          refused.get("landingCommits") == []
          and "HEAD moved during the commit" in refused.get("landingCommitWhy", ""))


STAGES = (("tk-block", "_takeover_cases"), ("lk-block", "_lock_cases"),
          ("ns-block", "_no_survivor_cases"),
          ("ls-block", "_landed_survivor_cases"), ("cp-block", "_cases"),
          ("pk-block", "_parked_cases"), ("ld-block", "_landed_cases"),
          ("rj-block", "_redact_journal_cases"),
          ("mt-block", "_main_tree_cases"),
          ("ra-block", "_review_answer_cases"),
          ("pv-block", "_post_verdict_remedy_cases"),
          ("rp-block", "_review_answer_parent_cases"),
          ("tt-block", "_tipless_tracked_cases"),
          ("uv-block", "_unversioned_plan_cases"),
          ("wc-block", "_worktree_close_cases"),
          ("hl-block", "_human_answer_landing_cases"),
          ("vr-block", "_verdict_reach_cases"),
          ("sc-block", "_same_checkout_reach_cases"),
          ("fc-block", "_fail_closed_verdict_cases"),
          ("rs-block", "_read_set_reach_cases"), ("ov-block", "_override_cases"),
          ("la-block", "_landing_cases"),
          ("lr-block", "_record_landing_cases"),
          ("cb-block", "_commit_bound_cases"),
          ("mr-block", "_malformed_record_landing_cases"),
          ("cci-block", "_ci_signoff_cases"),
          ("pw-block", "_plan_walker_cases"),
          ("co-block", "_checked_out_cases"),
          ("sy-block", "_symlink_cases"), ("cm-block", "_composed_cases"),
          ("sd-block", "_same_dir_cases"),
          ("sv-block", "_surviving_copy_cases"),
          ("mh-block", "_merged_head_cases"), ("bf-block", "_backfill_cases"),
          ("bd-block", "_backfill_direction_cases"),
          ("rc-block", "_recovery_cases"),
          ("lt-block", "_landing_commit_cases"),
          ("cl-block", "_crlf_trail_cases"), ("sl-block", "_success_line_cases"),
          ("nu-block", "_nested_uncommitted_cases"),
          ("ho-block", "_head_on_target_cases"),
          ("tr-block", "_two_landings_cases"),
          ("cf-block", "_conflict_cases"),
          ("lcr-block", "_landed_refused_stamp_cases"))


if __name__ == "__main__":
    safe_stdio()
    raise SystemExit(_harness.staged_main(sys.argv[1:], STAGES, globals(),
                                          "close-phase-stages-"))
