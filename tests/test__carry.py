#!/usr/bin/env python3
"""
The cases for `_carry.py` - the ref a filed task's work is carried in, and how
it is read, moved and dropped.

WHAT IS PINNED, and why each one is here rather than trusted:

- **The ref of an id with characters a ref may not hold** is spelled the one
  way the step driver always spelled it, and git accepts every spelling.
- **Read, move and drop run against a real scratch repository**, with no
  remote, with a bare remote and the key unset, and with the key true.
- **The remote is opt-in.** With `ci.pushCarry` unset - or set to a value the
  config rules refuse - nothing is pushed, fetched or deleted remotely, shown
  by the bare repository's own refs and by the git calls a recording runner saw;
  with it true the push, the fetch and the drop reach the remote. The twin of
  each case runs the other way, so a guard that always fires or never fires
  goes red in one of the two.
- **The caller's git runner reaches every call**: a runner handed in is the one
  that runs, which is how a case that replaces the drive's runner still reaches
  the carry functions.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""
import os
import sys

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402
import _carry as M                                 # noqa: E402

ON = {"ci": {"pushCarry": True}}
OFF = {}
UNREADABLE = {"ci": {"pushCarry": "yes"}}


def _fixture(root, name, remote=True):
    """A repository with one commit, and with `remote` a bare repository named
    `origin` that holds the same branch. -> (repo, bare, head)."""
    repo = os.path.join(root, name)
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    with open(os.path.join(repo, "a.txt"), "w") as handle:
        handle.write("work\n")
    _harness.git(repo, "add", "-A")
    _harness.git(repo, "commit", "-qm", "base")
    head = _harness.git(repo, "rev-parse", "HEAD").strip()
    bare = ""
    if remote:
        bare = os.path.join(root, name + ".git")
        _harness.git(None, "init", "-q", "--bare", bare)
        _harness.git(repo, "remote", "add", "origin", bare)
        _harness.git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    return repo, bare, head


def _accepted(repo, ref):
    """Whether git takes `ref` as a ref name."""
    try:
        _harness.git(repo, "check-ref-format", ref)
    except RuntimeError:
        return False
    return True


def _refs(repo):
    """The carry refs `repo` holds, as `{ref: sha}`."""
    out = _harness.git(repo, "for-each-ref", "--format=%(objectname) %(refname)",
                       "refs/audit/carry/")
    return dict((line.split(" ", 1)[1], line.split(" ", 1)[0])
                for line in out.splitlines() if line.strip())


def _recorder(sink, real=M.carry_git):
    """A git runner that notes the verbs it was asked for and runs them."""
    def run(where, argv, *rest, **kw):
        sink.append(list(argv))
        return real(where, argv, *rest, **kw)
    return run


def _remote_verbs(sink):
    return [a for a in sink if a[:1] in (["push"], ["fetch"], ["remote"])]


def _naming_cases(check, root):
    spelled = [(i, M.carry_ref(i)) for i in
               ("P1.1", "P12.3-b", "a b/c", "..x..", "-lead-", "", "///", 7,
                "T:1~2^3", "naïve")]
    expect = ["refs/audit/carry/P1.1", "refs/audit/carry/P12.3-b",
              "refs/audit/carry/a-b-c", "refs/audit/carry/x",
              "refs/audit/carry/lead", "refs/audit/carry/task",
              "refs/audit/carry/task", "refs/audit/carry/7",
              "refs/audit/carry/T-1-2-3", "refs/audit/carry/na-ve"]
    check("cr1 the carry ref of an id with characters a ref may not hold is the "
          "drive's spelling, each unfit character one `-` and the dots and "
          "dashes at the ends stripped: %r" % (spelled,),
          [r for _i, r in spelled] == expect)

    repo, _bare, _head = _fixture(root, "naming", remote=False)
    refused = [r for _i, r in spelled if not _accepted(repo, r)]
    check("cr2 git accepts every spelling it was given: %r" % (refused,),
          refused == [])
    check("cr3 the namespace is the one refs the drive has always used: %r"
          % (M.CARRY_NS,), M.CARRY_NS == "refs/audit/carry/")


def _local_cases(check, root):
    repo, _bare, head = _fixture(root, "local", remote=False)
    sink = []
    git = _recorder(sink)
    none = M.read_carry(repo, OFF, "P1.1", git=git)
    check("cr4 a repository with no carry and no remote reads None beside a "
          "reason naming the ref: %r" % (none,),
          none[0] is None and "refs/audit/carry/P1.1" in none[1])
    check("cr5 no carry read starts a git call that names a remote: %r"
          % (_remote_verbs(sink),), _remote_verbs(sink) == [])

    ref, why = M.move_carry(repo, "P1.1", head, git=git)
    check("cr6 a move points the ref at the commit and answers the ref: %r %r %r"
          % (ref, why, _refs(repo)),
          ref == "refs/audit/carry/P1.1" and why == ""
          and _refs(repo) == {ref: head})
    got = M.read_carry(repo, OFF, "P1.1", git=git)
    check("cr7 the carry just moved reads back as that commit, no reason: %r"
          % (got,), got == (head, ""))

    bad, err = M.move_carry(repo, "P1.2", "not-a-commit", git=git)
    check("cr8 a move git refuses answers None beside git's words and leaves no "
          "ref behind: %r %r %r" % (bad, err, _refs(repo)),
          bad is None and err and list(_refs(repo)) == ["refs/audit/carry/P1.1"])

    state = M.drop_carry(repo, OFF, "P1.1", git=git)
    check("cr9 a drop with no remote removes the ref here: %r %r"
          % (state, _refs(repo)), state == (M.DROPPED, "") and _refs(repo) == {})
    sink[:] = []
    again = M.drop_carry(repo, ON, "P1.1", git=git)
    check("cr10 a drop of a task that left no carry is ABSENT and runs nothing "
          "but the one question - not even a remote is asked, with the key on: "
          "%r %r" % (again, sink),
          again == (M.ABSENT, "") and [a[:1] for a in sink] == [["rev-parse"]])

    # The runner handed in is the runner that runs, for every function.
    calls = []

    def fake(where, argv, *rest, **kw):
        calls.append(list(argv))
        return 0, b"origin\n", ""
    M.read_carry(repo, ON, "P9", git=fake)
    M.move_carry(repo, "P9", head, git=fake)
    M.push_carry(repo, ON, "P9", git=fake)
    M.drop_carry(repo, ON, "P9", git=fake)
    verbs = [a[0] for a in calls]
    check("cr11 a runner handed in runs every call of read, move, push and drop, "
          "so replacing the drive's runner still reaches them: %r" % (verbs,),
          {"rev-parse", "remote", "update-ref", "push"} <= set(verbs)
          and _refs(repo) == {})

    code, _out, stderr = M.carry_git(repo, ["cat-file", "-p", "x" * 300])
    check("cr12 git's stderr is clipped to its width, an ellipsis at the end: "
          "%d bytes %r" % (len(stderr.encode()), stderr[-8:]),
          code != 0 and len(stderr.encode()) <= M.STDERR_WIDTH
          and stderr.endswith("..."))


def _remote_off_cases(check, root):
    """The key unset or unreadable: the bare repository is never touched."""
    repo, bare, head = _fixture(root, "off")
    _harness.git(repo, "update-ref", "refs/audit/carry/P1.1", head)
    _harness.git(repo, "push", "-q", "origin", "refs/audit/carry/P1.1")
    seen = _refs(bare)
    sink = []
    git = _recorder(sink)

    pushed = M.push_carry(repo, OFF, "P1.1", git=git)
    check("cr13 with ci.pushCarry unset nothing is pushed, and the state says it "
          "was not asked: %r" % (pushed,), pushed == (M.NOT_ASKED, ""))
    refused = M.push_carry(repo, UNREADABLE, "P1.1", git=git)
    check("cr14 an unreadable ci.pushCarry is not asked either, and carries the "
          "config rule's problem: %r" % (refused,),
          refused[0] == M.NOT_ASKED and "ci.pushCarry" in refused[1])
    check("cr15 neither setting reads as true: %r %r"
          % (M.carry_pushes(OFF), M.carry_pushes(UNREADABLE)),
          M.carry_pushes(OFF) is False and M.carry_pushes(UNREADABLE) is False)

    dropped = M.drop_carry(repo, OFF, "P1.1", git=git)
    check("cr16 with the key unset the drop removes the local ref and leaves the "
          "bare repository's carry: %r %r %r"
          % (dropped, _refs(repo), _refs(bare)),
          dropped == (M.DROPPED, "") and _refs(repo) == {} and _refs(bare) == seen
          and len(seen) == 1)

    got = M.read_carry(repo, OFF, "P1.1", git=git)
    check("cr17 with the key unset a carry only the remote holds is not fetched: "
          "%r %r" % (got, _refs(repo)), got[0] is None and _refs(repo) == {})
    check("cr18 across all of it no push, fetch or remote listing ran: %r"
          % (_remote_verbs(sink),), _remote_verbs(sink) == [])


def _remote_on_cases(check, root):
    """The key true: the push, the fetch and the drop reach the remote."""
    repo, bare, head = _fixture(root, "on")
    M.move_carry(repo, "P1.1", head)
    state = M.push_carry(repo, ON, "P1.1")
    check("cr19 with the key true the carry is pushed and the remote holds it: "
          "%r %r" % (state, _refs(bare)),
          state == (M.PUSHED, "") and _refs(bare) == {"refs/audit/carry/P1.1": head})

    clone = os.path.join(root, "on-clone")
    _harness.git(None, "clone", "-q", bare, clone)
    check("cr20 a clone holds no carry to begin with: %r" % (_refs(clone),),
          _refs(clone) == {})
    cold = M.read_carry(clone, OFF, "P1.1")
    got = M.read_carry(clone, ON, "P1.1")
    check("cr21 the carry a clone lacks is fetched under the key and not without "
          "it: off %r on %r, held %r" % (cold, got, _refs(clone)),
          cold[0] is None and got == (head, "")
          and _refs(clone) == {"refs/audit/carry/P1.1": head})

    dropped = M.drop_carry(repo, ON, "P1.1")
    check("cr22 with the key true the drop reaches the remote too: %r %r %r"
          % (dropped, _refs(repo), _refs(bare)),
          dropped == (M.DROPPED, "") and _refs(repo) == {} and _refs(bare) == {})

    missing = M.read_carry(clone, ON, "P7")
    check("cr23 a carry neither side holds is None beside the remote's answer: "
          "%r" % (missing,), missing[0] is None and "origin" in missing[1])


def _remote_broken_cases(check, root):
    repo, _bare, head = _fixture(root, "broken")
    M.move_carry(repo, "P1.1", head)
    _harness.git(repo, "remote", "set-url", "origin", os.path.join(root, "gone.git"))
    failed = M.push_carry(repo, ON, "P1.1")
    check("cr24 a push the remote refuses is PUSH_FAILED beside git's reason: %r"
          % (failed,), failed[0] == M.PUSH_FAILED and failed[1])
    here = M.drop_carry(repo, ON, "P1.1")
    check("cr25 a delete the remote refuses is DROPPED_HERE_ONLY beside git's "
          "reason, and the local ref is gone: %r %r" % (here, _refs(repo)),
          here[0] == M.DROPPED_HERE_ONLY and here[1] and _refs(repo) == {})

    solo, _none, sha = _fixture(root, "solo", remote=False)
    M.move_carry(solo, "P1.1", sha)
    pushed = M.push_carry(solo, ON, "P1.1")
    dropped = M.drop_carry(solo, ON, "P1.1")
    check("cr26 a repository with no origin under the key is NO_REMOTE, and its "
          "drop still removes the local ref: %r %r %r"
          % (pushed, dropped, _refs(solo)),
          pushed == (M.NO_REMOTE, "") and dropped == (M.DROPPED, "")
          and _refs(solo) == {})


def _cases(check):
    root = _harness.fixture_root("carry-")
    _naming_cases(check, root)
    _local_cases(check, root)
    _remote_off_cases(check, root)
    _remote_on_cases(check, root)
    _remote_broken_cases(check, root)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test__carry.py --selftest\n")
    raise SystemExit(2)
