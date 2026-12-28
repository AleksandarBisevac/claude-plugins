"""Record which repository files each suite actually reads, and name the reads the
reach graph (`tools/affected.py`) does not know about.

    python3 tools/suite-reads.py [--out FILE] [--jobs N] [--timeout S] [SUITE ...]
    python3 tools/suite-reads.py --records EARLIER.json [--out FILE]
    python3 tools/suite-reads.py --selftest

With no SUITE it runs every `tests/test_*.py`, and every `tools/*.py` and
`.claude/hooks/*.py` naming `--selftest`, each as `--selftest`, one suite per
process, BESIDE the sweep rather than through it:
`tools/sweep-selftests.py` filters each child's environment, and a launcher passed
through `PYTHONPATH` could be dropped there. Each suite starts with `PYTHONPATH`
opening on a scratch directory holding a `sitecustomize` module that installs a
`sys.addaudithook` hook. The hook writes one JSON line per event to a log under a
second scratch directory from `tempfile.mkdtemp()` - outside the checkout, so
outside the sweep's scratch cwd, its HOME and the checkout's `.claude/` - and each
suite runs with its own scratch cwd and HOME, removed afterwards.

What is recorded: `open` (a file read or written), `os.listdir` and `os.scandir`
(a directory listed, recorded with a trailing `/` and read as "reads the tree
under it" - `os.walk` and `glob` list through `os.scandir`), and
`subprocess.Popen` (counted, to estimate unseen children). Paths are kept only
when they resolve inside the checkout; `__pycache__` entries and the suite's own
file are dropped. An event is recorded before the call it announces, so a
path the suite tried and found missing is recorded too - creating it would change
what the suite sees.

The comparison asks `affected.select()` about what a commit could change: a file
read is asked about as itself, and a tree read (`dir/`, or `.` for the checkout
root) as each file `git ls-files` tracks under it - never as the directory path,
which no commit changes and which the graph answers differently from a file
inside it. A read whose change would NOT select the suite that read it is an
under-approximation of the graph. File reads and tree reads are reported apart:
`unknown.files` maps a suite to the files, `unknown.trees` maps a suite to each
tree with `unselected` (how many of its tracked files would not select the
suite), `of` (how many it tracks) and a `sample` of those files by name. A tree
holding no tracked file has nothing a commit changes yet and is not reported.

Output is one JSON object: `suites` maps each suite to `reads`, `status`,
`exit`, `pythonSpawns` and `processesSeen`, and `unknown` holds the two maps
above. `--out FILE` writes it there instead of stdout; `--records FILE` takes the
`suites` of an earlier output instead of running anything, and only compares.

BLIND SPOTS - what this cannot see, so an empty answer is not "reads nothing":
  * Child processes that are not Python (git, node, sh) raise no Python audit
    event; what they read is invisible. So is anything a C extension reads
    through its own calls rather than through Python's I/O.
  * Existence probes are invisible: `os.stat`, `os.path.exists`, `os.path.isdir`
    and friends raise no audit event, so a suite that only branches on whether a
    file exists records nothing for it.
  * A Python child sees the hook only if it inherits `PYTHONPATH` and the log
    variable: a child started with `-I`, `-E` or `-S`, or with an environment the
    suite filtered, runs unhooked. Such children are not identified one by one;
    the record says how many Python processes the suite spawned
    (`pythonSpawns`) against how many hooked processes wrote a log
    (`processesSeen`), and `status` reads `children unseen` when the spawns
    outnumber the hooked children.
  * A suite whose own process wrote no log at all has status `hook not seen` -
    the hook never ran there, which says nothing about what it read.
  * The launcher's `sitecustomize` module shadows any other `sitecustomize` on the
    interpreter's path for the suites it runs.
  * Only events that happened are recorded: a branch the run did not take, or a
    case a suite skipped, reads nothing here.
"""
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile

_here = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(_here)

LOG_ENV = "SUITE_READS_LOG"
SITE_MODULE = "sitecustomize"
TREE_MARK = "/"
HOOK_NOT_SEEN = "hook not seen"
CHILDREN_UNSEEN = "children unseen"
SEEN = "seen"
TIMED_OUT = "timeout"
TREE_SAMPLE = 5
DROPPED_ENV_PREFIXES = ("CLAUDE", "AUDIT_")

# The hook runs inside every suite process, so it must import nothing a suite
# might shadow and must never raise into the suite's own I/O.
SITECUSTOMIZE = r'''
import os as _sr_os
import sys as _sr_sys


def _sr_install():
    base = _sr_os.environ.get("%(env)s")
    if not base:
        return
    import json as _sr_json
    out = open("%%s.%%d" %% (base, _sr_os.getpid()), "a")
    out.write(_sr_json.dumps({"pid": _sr_os.getpid(), "ppid": _sr_os.getppid(),
                              "argv0": _sr_sys.argv[0] if _sr_sys.argv else ""}) + "\n")
    out.flush()
    busy = []

    def _path(value):
        if isinstance(value, bytes):
            value = _sr_os.fsdecode(value)
        if not isinstance(value, str):
            return None
        return _sr_os.path.abspath(value)

    def hook(event, args):
        if busy:
            return
        if event == "open":
            row = {"r": _path(args[0])}
        elif event in ("os.listdir", "os.scandir"):
            row = {"d": _path(args[0] if args and args[0] is not None else ".")}
        elif event == "subprocess.Popen":
            exe = args[0]
            argv = args[1]
            if exe is None and isinstance(argv, (list, tuple)) and argv:
                exe = argv[0]
            elif exe is None and isinstance(argv, (str, bytes)):
                exe = argv.split()[0] if argv.split() else ""
            row = {"x": _sr_os.fsdecode(exe) if isinstance(exe, (str, bytes)) else ""}
        else:
            return
        if not any(row.values()) and "x" not in row:
            return
        busy.append(1)
        try:
            out.write(_sr_json.dumps(row) + "\n")
            out.flush()
        except Exception:
            pass
        finally:
            busy.pop()

    _sr_sys.addaudithook(hook)


_sr_install()
''' % {"env": LOG_ENV}


# --- recording ----------------------------------------------------------------
def write_launcher(directory):
    """Write the hooking `sitecustomize` module into `directory`; returns its path."""
    path = os.path.join(directory, SITE_MODULE + ".py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(SITECUSTOMIZE)
    return path


def suite_argv(suite_path):
    """The command every suite here answers by, a `tests/` suite included."""
    return [sys.executable, suite_path, "--selftest"]


def child_env(launcher_dir, log_base, scratch):
    """The suite's environment: the caller's, minus the session's own variables,
    with HOME and TMPDIR on scratch and the launcher first on `PYTHONPATH`."""
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith(DROPPED_ENV_PREFIXES))
    env["HOME"] = scratch
    env["TMPDIR"] = scratch
    if launcher_dir:
        rest = env.get("PYTHONPATH")
        env["PYTHONPATH"] = launcher_dir + (os.pathsep + rest if rest else "")
        env[LOG_ENV] = log_base
    return env


def _is_python(exe):
    return "python" in os.path.basename(exe or "").lower()


def _relative(path, root):
    """`path` relative to `root` in posix spelling, or None outside it."""
    if not path:
        return None
    real = os.path.realpath(path)
    if real != root and not real.startswith(root + os.sep):
        return None
    rel = os.path.relpath(real, root).replace(os.sep, "/")
    return "." if rel == "." else rel


def parse_logs(log_files, root, own_rel):
    """Fold one suite's per-process logs into its record. Pure over the files'
    lines: `reads` sorted, `pythonSpawns`, `processesSeen`, and `status`."""
    reads = set()
    spawns = 0
    pids = []
    for name in log_files:
        with open(name, encoding="utf-8", errors="replace") as fh:
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if "pid" in row:
                pids.append(row["pid"])
            elif "x" in row:
                spawns += 1 if _is_python(row["x"]) else 0
            else:
                tree = "d" in row
                rel = _relative(row.get("d") if tree else row.get("r"), root)
                if rel is None or "__pycache__" in rel.split("/") or rel == own_rel:
                    continue
                reads.add(rel + TREE_MARK if tree and rel != "." else rel)
    status = SEEN
    if not pids:
        status = HOOK_NOT_SEEN
    elif spawns > len(pids) - 1:
        status = CHILDREN_UNSEEN
    return {"reads": sorted(reads), "pythonSpawns": spawns,
            "processesSeen": len(pids), "status": status}


def record_suite(suite_path, root, timeout=1800, launcher=True):
    """Run one suite under the hook and return its record (`parse_logs()`'s shape
    plus `exit`). `launcher` False runs it unhooked, which must read as
    `hook not seen` rather than as a suite that reads nothing."""
    root = os.path.realpath(root)
    work = tempfile.mkdtemp(prefix="suite-reads-")
    try:
        launcher_dir = os.path.join(work, "launcher")
        logs = os.path.join(work, "logs")
        scratch = os.path.join(work, "scratch")
        for d in (launcher_dir, logs, scratch):
            os.mkdir(d)
        write_launcher(launcher_dir)
        log_base = os.path.join(logs, "log")
        env = child_env(launcher_dir if launcher else None, log_base, scratch)
        try:
            proc = subprocess.run(suite_argv(suite_path), cwd=scratch, env=env,
                                  stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=timeout)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            code = None
        files = sorted(os.path.join(logs, n) for n in os.listdir(logs))
        got = parse_logs(files, root, _relative(suite_path, root))
        got["exit"] = code
        if code is None:
            got["status"] = TIMED_OUT
        return got
    finally:
        shutil.rmtree(work, ignore_errors=True)


def tree_suites(root):
    """Every suite the sweep answers for here: `tests/test_*.py`, and each
    `tools/*.py` and `.claude/hooks/*.py` whose source names `--selftest` and whose suite is not
    a `tests/` one already listed (this file excepted)."""
    tests = os.path.join(root, "tests")
    found = ["tests/" + n for n in sorted(os.listdir(tests))
             if n.startswith("test_") and n.endswith(".py")]
    for rel in ("tools", ".claude/hooks"):
        folder = os.path.join(root, rel)
        names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        for n in names:
            suite = "test_" + n.replace("-", "_")
            if (not n.endswith(".py") or n == os.path.basename(__file__)
                    or os.path.exists(os.path.join(tests, suite))):
                continue
            with open(os.path.join(folder, n), encoding="utf-8", errors="replace") as fh:
                if "--selftest" in fh.read():
                    found.append(rel + "/" + n)
    return found


# --- comparison ---------------------------------------------------------------
def affected_selector(root=REPO):
    """`select(path) -> (runnable paths, full)` over `affected.select()`, building
    the reach graph once. Runnable paths are `tests/...` suites and the tools a
    `python3 tools/<tool> --selftest` gate names."""
    if _here not in sys.path:
        sys.path.insert(0, _here)
    import affected
    graph = affected.reach_graph()

    def select(path):
        suites, gates, _reasons, full = affected.select([path], graph)
        runnable = set(affected.TESTS + "/" + s for s in suites)
        for g in gates:
            words = g.split()
            if len(words) == 3 and words[2] == "--selftest":
                runnable.add(words[1])
        return runnable, bool(full)
    return select


def is_tree(read):
    """Whether a recorded read is a listed directory rather than a file."""
    return read == "." or read.endswith(TREE_MARK)


def tree_members(tree, tracked):
    """The tracked files under the listed directory `tree`, sorted."""
    if tree == ".":
        return sorted(tracked)
    return sorted(p for p in tracked if p.startswith(tree))


def git_tracked(root):
    """Every path git tracks in `root`, posix-spelled, or None when git cannot say."""
    try:
        out = subprocess.run(["git", "-C", root, "ls-files", "-z"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    if out.returncode != 0:
        return None
    return [p for p in os.fsdecode(out.stdout).split("\0") if p]


def unknown_reads(suites, select, tracked):
    """`{"files": {suite: [path]}, "trees": {suite: {tree: miss}}}`: the reads a
    suite made whose change `select` says would not run that suite. A tree read
    is judged by the tracked files under it, one `select` per file, and `miss`
    counts and samples the files that would not select the suite. Each distinct
    path is asked once."""
    asked = {}
    members = {}

    def misses(suite, paths):
        for path in paths:
            if path not in asked:
                asked[path] = select(path)
        return [p for p in paths if not asked[p][1] and suite not in asked[p][0]]

    files = {}
    trees = {}
    for suite in sorted(suites):
        for read in suites[suite]:
            if not is_tree(read):
                if misses(suite, [read]):
                    files.setdefault(suite, []).append(read)
                continue
            if read not in members:
                members[read] = tree_members(read, tracked)
            missed = misses(suite, members[read])
            if missed:
                trees.setdefault(suite, {})[read] = {
                    "unselected": len(missed), "of": len(members[read]),
                    "sample": missed[:TREE_SAMPLE]}
    return {"files": files, "trees": trees}


def report(records, select, tracked):
    """The JSON object this tool prints: the records and the graph's misses."""
    reads = dict((s, r["reads"]) for s, r in records.items())
    return {"suites": records, "unknown": unknown_reads(reads, select, tracked)}


# --- selftest -----------------------------------------------------------------
_FIXTURE_READS = (
    "import os\n"
    "here = os.path.dirname(os.path.abspath(__file__))\n"
    "open(os.path.join(here, 'data.txt')).read()\n"
    "os.listdir(os.path.join(here, 'sub'))\n")
_FIXTURE_IDLE = "x = 1\n"


def _cases(check):
    root = os.path.realpath(tempfile.mkdtemp(prefix="suite-reads-fixture-"))
    try:
        os.mkdir(os.path.join(root, "sub"))
        for name, body in (("data.txt", "d\n"), ("other.txt", "o\n"),
                           ("reads", _FIXTURE_READS), ("idle", _FIXTURE_IDLE)):
            with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
                fh.write(body)
        busy = record_suite(os.path.join(root, "reads"), root, timeout=120)
        check("sr1 a suite that opens a file and lists a directory records exactly "
              "both, the directory as a tree: %r" % (busy,),
              busy["reads"] == ["data.txt", "sub/"] and busy["status"] == SEEN
              and busy["exit"] == 0)
        idle = record_suite(os.path.join(root, "idle"), root, timeout=120)
        check("sr2 a suite that reads nothing records nothing, with the hook seen: "
              "%r" % (idle,),
              idle["reads"] == [] and idle["status"] == SEEN
              and idle["processesSeen"] == 1)
        bare = record_suite(os.path.join(root, "reads"), root, timeout=120,
                            launcher=False)
        check("sr3 a suite run without the launcher reads as `hook not seen`, not as "
              "a suite that reads nothing: %r" % (bare,),
              bare["status"] == HOOK_NOT_SEEN and bare["reads"] == [])
    finally:
        shutil.rmtree(root, ignore_errors=True)

    stub = {"a.txt": (set(["tests/test_x"]), False),
            "b.txt": (set(["tests/test_y"]), False),
            "wide.txt": (set(), True)}

    def select(path):
        return stub.get(path, (set(), False))
    got = unknown_reads({"tests/test_x": ["a.txt", "b.txt", "wide.txt"]},
                        select, [])
    check("sr4 reads whose change would not select the suite in a stub graph are "
          "reported by name, and a read the graph selects for, or one that widens "
          "to the full set, is not: %r" % (got,),
          got == {"files": {"tests/test_x": ["b.txt"]}, "trees": {}})
    quiet = unknown_reads({"tests/test_x": ["a.txt", "wide.txt"]}, select, [])
    check("sr5 a suite whose every read selects it reports nothing: %r" % (quiet,),
          quiet == {"files": {}, "trees": {}})

    # The directory path and the files under it answer apart on purpose, so a
    # comparison that asked about the directory itself gets each case backwards.
    tree_stub = {"d": (set(), True), "d/": (set(), True),
                 "d/f.txt": (set(["tests/test_y"]), False),
                 "d/g.txt": (set(["tests/test_x"]), False),
                 "e": (set(["tests/test_x"]), False),
                 "e/": (set(["tests/test_x"]), False),
                 "e/h.txt": (set(["tests/test_x"]), False)}

    def tree_select(path):
        return tree_stub.get(path, (set(), False))
    tracked = ["d/f.txt", "d/g.txt", "e/h.txt", "other.txt"]
    wide = unknown_reads({"tests/test_x": ["d/"]}, tree_select, tracked)
    check("sr9 a tree read is judged by the tracked files under it: the directory "
          "widens to the full set, yet `d/f.txt` would not select the suite, so the "
          "tree is reported with that file by name: %r" % (wide,),
          wide == {"files": {}, "trees": {"tests/test_x": {
              "d/": {"unselected": 1, "of": 2, "sample": ["d/f.txt"]}}}})
    held = unknown_reads({"tests/test_x": ["e/", "empty/"]}, tree_select, tracked)
    check("sr10 a tree whose every tracked file selects the suite, and a tree "
          "tracking no file, report nothing, though `e/` is not in the stub as a "
          "file: %r" % (held,),
          held == {"files": {}, "trees": {}})

    spawned = parse_logs([], "/nonexistent-root", None)
    check("sr6 no log at all is `hook not seen`: %r" % (spawned,),
          spawned["status"] == HOOK_NOT_SEEN and spawned["processesSeen"] == 0)
    work = tempfile.mkdtemp(prefix="suite-reads-logs-")
    try:
        log = os.path.join(work, "log.1")
        with open(log, "w", encoding="utf-8") as fh:
            fh.write('{"pid": 1, "ppid": 0, "argv0": "s"}\n'
                     '{"x": "/usr/bin/python3"}\n{"x": "/usr/bin/git"}\n')
        lone = parse_logs([log], work, None)
        check("sr7 a Python child spawned with no hooked log of its own is "
              "`children unseen`, and the git spawn is not counted: %r" % (lone,),
              lone["status"] == CHILDREN_UNSEEN and lone["pythonSpawns"] == 1)
        with open(os.path.join(work, "log.2"), "w", encoding="utf-8") as fh:
            fh.write('{"pid": 2, "ppid": 1, "argv0": "c"}\n')
        both = parse_logs([log, os.path.join(work, "log.2")], work, None)
        check("sr8 the same spawn with the child's own log is `seen`: %r" % (both,),
              both["status"] == SEEN and both["processesSeen"] == 2)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _selftest():
    from _suite import run
    return run(_cases)


# --- entry --------------------------------------------------------------------
def _option(argv, name, default):
    if name in argv:
        i = argv.index(name)
        value = argv[i + 1]
        del argv[i:i + 2]
        return value
    return default


def main(argv):
    argv = list(argv)
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    out = _option(argv, "--out", None)
    prior = _option(argv, "--records", None)
    jobs = int(_option(argv, "--jobs", str(max(1, (os.cpu_count() or 3) - 2))))
    timeout = int(_option(argv, "--timeout", "1800"))
    root = os.path.realpath(REPO)
    tracked = git_tracked(root)
    if tracked is None:
        print("suite-reads: git could not list the tracked files of %s, so no tree "
              "read can be compared" % (root,), file=sys.stderr)
        return 2
    if prior:
        with open(prior, encoding="utf-8") as fh:
            records = json.load(fh)["suites"]
    else:
        suites = [_relative(os.path.abspath(a), root) for a in argv] or tree_suites(root)
        if None in suites:
            print("suite-reads: a suite outside the checkout: %r" % (argv,),
                  file=sys.stderr)
            return 2
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = dict((s, pool.submit(record_suite, os.path.join(root, s), root,
                                           timeout)) for s in suites)
            records = dict((s, f.result()) for s, f in futures.items())
    got = report(records, affected_selector(root), tracked)
    text = json.dumps(got, indent=1, sort_keys=True)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    blind = sorted(s for s, r in records.items() if r["status"] != SEEN)
    print("suite-reads: %d suite(s) recorded, %d with a status other than seen, "
          "%d with file reads and %d with tree reads the graph does not know"
          % (len(records), len(blind), len(got["unknown"]["files"]),
             len(got["unknown"]["trees"])), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(REPO, "plugins", "audit", "scripts"))
    from _output import safe_stdio
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    sys.exit(main(sys.argv[1:]))
