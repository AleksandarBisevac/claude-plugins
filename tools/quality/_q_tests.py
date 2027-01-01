"""
T1-T5 of `BENCHMARK.md`: what the tests a candidate wrote are worth, read by
running them wherever running is possible and by reading them only where it is
not.

A test that passes on the unfixed code, reaches none of the lines it is there to
guard, or lets a seeded wrong version through is a test in name only; a test that
changes into its fixture, replaces the function it should exercise, or rewrites
the expected value of an old assertion passes for reasons that have nothing to do
with the fix. T1-T3 run the candidate's own test files; T4 and T5 read their
source.

EVERY RUN IS BOUNDED by `T_run_timeout_s` in `criteria.json`, and a run that hits
the bound is never counted as the outcome a criterion rewards: a base run that
timed out is not red, a mutant whose runs timed out was not killed. Both are
listed as timed out.

NOTHING HERE WRITES TO THE TREE IT IS HANDED. The candidate is cloned into a
scratch directory and every run, restore and mutation happens in that clone; the
base tree T1 needs is a second fresh tree, and the reference tree T3's case
mutants need is a third. All are removed before `score` returns. Every run gets
`_qcase.candidate_env`: a scratch HOME, no Claude or plugin session variable,
and refusing `claude`, `gh` and `az` first on PATH.

NOTHING IS WRITTEN THROUGH A SYMLINK. A candidate's patch can plant a symlink
where a test file or a changed source sits; laying that file over another tree,
or writing a mutant over it, would write wherever the link points. Every such
write asks `_qcase.write_refusal` first, and a refused path is listed
(`refused: symlink`) rather than written.

NO RUNNABLE TEST IS A SCORE, NOT A GAP. A candidate that changed non-test code
and added or changed no runnable test file scores T1, T2 and T3 at 0, with the
changed lines as the basis: an arm that writes no test must not be left out of
the comparison that measures the tests it wrote. Only a candidate that changed
no non-test code (prose, in `PROSE_EXTENSIONS`, and binary files are not code)
leaves T1-T3 not computed.

T3 HAS TWO GROUPS, BECAUSE A CASE MUTANT IS A PATCH OVER THE REFERENCE. Applied
to the candidate's code it applies only when the candidate wrote the reference's
lines, so which arm's case mutants ran would depend on how each arm spelled its
fix. Instead the case mutants run against the candidate's TESTS over the
reference implementation: the base plus the reference with the candidate's test
files laid over. The candidate's tests that pass there are the ones that may
kill a case mutant; when none does, every case mutant is listed as not run.
The generic operator mutants stay on the candidate's own changed lines, in the
candidate's tree. T3's value is over both groups.

THE INTERPRETER. A leading `python3` or `python` in the case's `tests_command`
is replaced by the interpreter the scorer runs under: T2's executable lines come
from this interpreter's compiler and must be the lines the traced interpreter
reports, and a machine whose PATH holds no `python3` still scores the case.

WHAT T2 CANNOT SEE: a child started with `-I`, `-E` or `-S`, or with an
environment that drops `PYTHONPATH`, skips the tracing `sitecustomize`, and a
process that leaves through `os._exit` or a signal never writes the lines it
covered. Those lines count as uncovered.
"""
import ast
import dis
import os
import re
import shlex
import shutil
import sys
import tempfile

import _qcase as Q

DEFAULT_TESTS_COMMAND = "python3 {test}"

# The thresholds this module reads; `score` refuses a criteria record without them
# rather than falling back to a value written here.
TIMEOUT_KEY = "T_run_timeout_s"
CAP_KEY = "T3_generic_mutants_per_case"

# The environment names the tracing `sitecustomize` reads.
TRACE_FILES_ENV = "QUALITY_TRACE_FILES"
TRACE_OUT_ENV = "QUALITY_TRACE_OUT"


# Files whose change is prose, not code: a candidate that changed only these
# has nothing a test of its own could be asked to cover.
PROSE_EXTENSIONS = (".md", ".rst", ".txt")


# --- reading the candidate's patch --------------------------------------------
def changed_code_lines(parsed):
    """`{path: added plus removed lines}` for every non-test, non-binary file the
    candidate changed that is not prose (`PROSE_EXTENSIONS`)."""
    return dict((p, len(f["added"]) + len(f["removed"]))
                for p, f in parsed.items()
                if not Q.is_test_path(p) and not f["binary"]
                and not p.lower().endswith(PROSE_EXTENSIONS)
                and (f["added"] or f["removed"]))


def runnable_test(path):
    """A test path the tests command is run on: a `.py` named `test_*` or
    `*_test` + `.py`. A helper or a data file under `tests/` is laid over the base
    with the rest but is not run on its own."""
    name = os.path.basename(path)
    return name.endswith(".py") and (name.startswith("test_")
                                     or name.endswith("_test" + ".py"))


def split_patch(parsed):
    """`(tests, runnable, sources)` from a `parse_patch` result: every test path
    the candidate touched, the runnable ones it left in place, and `{path: added
    lines}` for every non-test `.py` it added lines to."""
    tests = sorted(p for p in parsed if Q.is_test_path(p))
    runnable = [p for p in tests
                if parsed[p]["status"] != "D" and runnable_test(p)]
    sources = dict((p, sorted(set(f["added"]))) for p, f in parsed.items()
                   if not Q.is_test_path(p) and p.endswith(".py")
                   and f["status"] != "D" and not f["binary"] and f["added"])
    return tests, runnable, sources


_HUNK_NEW = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")


def change_blocks(text):
    """`{path: [(removed, added), ...]}`: each run of `-`/`+` lines inside a hunk,
    `removed` as the old lines' text and `added` as `(new line number, text)`.
    A context line ends a run, so a removed line is paired only with the lines
    that replaced it."""
    blocks = {}
    path, in_hunk, current, new_line = None, False, None, 0
    for line in text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split(" b/", 1)
            path = parts[1] if len(parts) == 2 else line.split()[-1]
            in_hunk, current = False, None
            continue
        match = _HUNK_NEW.match(line) if line.startswith("@@") else None
        if match:
            in_hunk, current, new_line = True, None, int(match.group(1))
            continue
        if not in_hunk or line.startswith("\\"):
            continue
        if line[:1] in ("-", "+"):
            if current is None:
                current = ([], [])
                blocks.setdefault(path, []).append(current)
            if line[0] == "-":
                current[0].append(line[1:])
            else:
                current[1].append((new_line, line[1:]))
                new_line += 1
        else:
            current = None
            new_line += 1
    return blocks


# --- running a test file ------------------------------------------------------
def test_argv(template, test):
    """The argv that runs one test file: `{test}` replaced by its path (appended
    when the template names no `{test}`), a leading `python3`/`python` replaced
    by this interpreter."""
    tokens = shlex.split(template)
    if not any("{test}" in t for t in tokens):
        tokens.append("{test}")
    argv = [t.replace("{test}", test) for t in tokens]
    if argv[0] in ("python3", "python"):
        argv[0] = sys.executable
    return argv


def run_env(base, extra=None):
    """The environment every run gets: `base`, a `_qcase.candidate_env`, with no
    bytecode written - a mutant restored within the same second and at the same
    size as the source it replaced would otherwise be served from the cache the
    mutant left behind."""
    env = dict(base)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra or {})
    return env


def run_tests(tree, tests, template, timeout, env, stop_on_failure=False):
    """`[(test, exit)]` for each test file, in order; exit None is a run that hit
    `timeout`. With `stop_on_failure` the runs end at the first non-zero exit."""
    results = []
    for test in tests:
        code, _out = Q.run(test_argv(template, test), tree, timeout=timeout,
                           env=env)
        results.append((test, code))
        if stop_on_failure and code not in (0, None):
            break
    return results


def _listed(what, paths):
    """A basis suffix naming `paths` under `what`, or nothing when there are none."""
    return "; %s: %s" % (what, ", ".join(paths)) if paths else ""


def _refusals(refused):
    """`["<why>: <path>"]` for a `lay_over` result, in path order."""
    return ["%s: %s" % (refused[p], p) for p in sorted(refused)]


def _git_or_raise(args, cwd):
    code, out = Q.run(["git"] + list(args), cwd)
    if code != 0:
        raise Q.CaseError("git %s failed in a scoring tree: %s"
                          % (" ".join(args), out.strip()[-300:]))
    return out


def restore(tree):
    """Put a scoring clone back to its commit, removing what a run left - ignored
    files included, since the clone started with none."""
    _git_or_raise(["reset", "--quiet", "--hard", "HEAD"], tree)
    _git_or_raise(["clean", "-fdxq"], tree)


def clone_candidate(tree, root):
    """A clone of the candidate tree's commit under `root`, which this module may
    reset, clean and mutate; the tree it was handed is left as it was."""
    sha = _git_or_raise(["rev-parse", "HEAD"], tree).strip()
    os.makedirs(root)
    work = os.path.join(root, "tree")
    _git_or_raise(["clone", "--quiet", "--no-checkout", "--shared", tree, work],
                  root)
    _git_or_raise(["checkout", "--quiet", "--detach", sha], work)
    return work


def lay_over(src_tree, dest_tree, paths):
    """`{path: why}`: copy each of `paths` from `src_tree` into `dest_tree`; a
    path absent from `src_tree` (a test the candidate deleted) is removed from
    `dest_tree`. A path `_qcase.write_refusal` refuses on either side - a
    symlink, or one that leaves its tree - is neither copied nor removed, and is
    returned with the reason."""
    refused = {}
    for path in paths:
        why = Q.write_refusal(dest_tree, path) or Q.write_refusal(src_tree, path)
        if why:
            refused[path] = why
            continue
        src = os.path.join(src_tree, path)
        dest = os.path.join(dest_tree, path)
        if os.path.isfile(src):
            parent = os.path.dirname(dest)
            if not os.path.isdir(parent):
                os.makedirs(parent)
            shutil.copyfile(src, dest)
        elif os.path.isfile(dest):
            os.remove(dest)
    return refused


# --- T1 red first ---------------------------------------------------------------
def red_first_items(base_runs, candidate_runs, refused=()):
    """One item per test file, with both exits: it counts when it failed at the
    base and passed on the candidate; a timed-out run never counts, and neither
    does a test in `refused`, which was never laid over the base and so failed
    there for want of the file."""
    items = []
    for (test, base), (_same, cand) in zip(base_runs, candidate_runs):
        items.append({"test": test, "base_exit": base, "candidate_exit": cand,
                      "red_first": (base not in (0, None) and cand == 0
                                    and test not in refused),
                      "refused": test in refused,
                      "timed_out": [arm for arm, code in (("base", base),
                                                          ("candidate", cand))
                                    if code is None]})
    return items


def t1_metric(items, timeout, refused=()):
    counted = [i for i in items if i["red_first"]]
    basis = ("%d of %d test files the candidate added or changed fail at the base "
             "(only the candidate's test files laid over it) and pass on the "
             "candidate; runs bounded at %ss%s"
             % (len(counted), len(items), timeout, _listed("not laid over", refused)))
    return Q.metric("T1", float(len(counted)) / len(items), "share", basis, items)


# --- T2 changed-line coverage ---------------------------------------------------
# Started in every interpreter whose PYTHONPATH leads with its directory, so a
# script a test shells out to is traced as well as the test itself. A filename is
# resolved against the directory the process started in, before a test can move.
SITECUSTOMIZE = '''\
import atexit
import os
import sys
import threading

_TARGETS = set(p for p in os.environ.get("%(files)s", "").split(os.pathsep) if p)
_OUT = os.environ.get("%(out)s", "")
_START = os.getcwd()
_SEEN = {}
_HITS = set()


def _wanted(filename):
    hit = _SEEN.get(filename)
    if hit is None:
        resolved = os.path.realpath(os.path.join(_START, filename))
        hit = resolved if resolved in _TARGETS else ""
        _SEEN[filename] = hit
    return hit


def _local(frame, event, arg):
    if event == "line":
        _HITS.add((_SEEN[frame.f_code.co_filename], frame.f_lineno))
    return _local


def _global(frame, event, arg):
    return _local if _wanted(frame.f_code.co_filename) else None


def _dump():
    if not _HITS:
        return
    name = os.path.join(_OUT, "%%d-%%s.lines" %% (os.getpid(), os.urandom(6).hex()))
    with open(name, "w") as fh:
        fh.write("".join("%%s\\t%%d\\n" %% hit for hit in sorted(_HITS)))


if _TARGETS and _OUT:
    atexit.register(_dump)
    sys.settrace(_global)
    threading.settrace(_global)
''' % {"files": TRACE_FILES_ENV, "out": TRACE_OUT_ENV}


def executable_lines(source, path):
    """The line numbers of `source` that compile to code, from every code object
    the module holds; None when it does not compile."""
    try:
        code = compile(source, path, "exec")
    except (SyntaxError, ValueError):
        return None
    lines = set()
    stack = [code]
    while stack:
        current = stack.pop()
        lines.update(line for _offset, line in dis.findlinestarts(current)
                     if line)
        stack.extend(c for c in current.co_consts if isinstance(c, type(code)))
    return lines


def read_hits(out_dir):
    """`{realpath: set(lines)}` from every per-process file the tracer wrote."""
    hits = {}
    for name in sorted(os.listdir(out_dir)):
        for row in Q.read_text(os.path.join(out_dir, name)).splitlines():
            path, _tab, line = row.rpartition("\t")
            if path and line.isdigit():
                hits.setdefault(path, set()).add(int(line))
    return hits


def trace_tests(work, runnable, targets, template, timeout, scratch, base_env):
    """`{realpath: covered lines}` from running `runnable` in `work` with the
    tracing `sitecustomize` on PYTHONPATH, restricted to `targets`."""
    site_dir = os.path.join(scratch, "trace-site")
    out_dir = os.path.join(scratch, "trace-out")
    os.makedirs(site_dir)
    os.makedirs(out_dir)
    with open(os.path.join(site_dir, "sitecustomize" + ".py"), "w") as fh:
        fh.write(SITECUSTOMIZE)
    inherited = base_env.get("PYTHONPATH", "")
    env = run_env(base_env, {"PYTHONPATH": os.pathsep.join(p for p in (site_dir, inherited)
                                                 if p),
                   TRACE_FILES_ENV: os.pathsep.join(sorted(targets)),
                   TRACE_OUT_ENV: out_dir})
    restore(work)
    runs = run_tests(work, runnable, template, timeout, env)
    return read_hits(out_dir), runs


def t2_metric(work, sources, runnable, template, timeout, scratch, base_env):
    """Changed executable lines the candidate's tests reached, over changed
    executable lines."""
    wanted, uncompiled = {}, []
    for path, added in sorted(sources.items()):
        lines = executable_lines(Q.read_text(os.path.join(work, path)), path)
        if lines is None:
            uncompiled.append(path)
        elif set(added) & lines:
            wanted[path] = sorted(set(added) & lines)
    if not wanted:
        return Q.not_applicable("T2", "share",
                                "the candidate changed no executable line in a "
                                "non-test .py file that compiles%s"
                                % (_listed("did not compile", uncompiled),))
    real = dict((os.path.realpath(os.path.join(work, p)), p) for p in wanted)
    hits, runs = trace_tests(work, runnable, set(real), template, timeout, scratch,
                             base_env)
    items = []
    for resolved, path in sorted(real.items(), key=lambda kv: kv[1]):
        seen = hits.get(resolved, set())
        items.append({"file": path,
                      "covered": [n for n in wanted[path] if n in seen],
                      "uncovered": [n for n in wanted[path] if n not in seen]})
    total = sum(len(i["covered"]) + len(i["uncovered"]) for i in items)
    covered = sum(len(i["covered"]) for i in items)
    timed_out = [t for t, code in runs if code is None]
    basis = ("%d of %d changed executable lines in %d non-test files reached while "
             "%d candidate test files ran traced, subprocesses included; runs "
             "bounded at %ss%s%s" % (covered, total, len(items), len(runs), timeout,
                                     _listed("timed out", timed_out),
                                     _listed("did not compile", uncompiled)))
    return Q.metric("T2", float(covered) / total, "share", basis, items)


# --- T3 generic mutants ---------------------------------------------------------
_OP_TEXT = ((ast.Lt, "<"), (ast.LtE, "<="), (ast.Gt, ">"), (ast.GtE, ">="),
            (ast.Eq, "=="), (ast.NotEq, "!="), (ast.Is, "is"),
            (ast.IsNot, "is not"), (ast.In, "in"), (ast.NotIn, "not in"))
# Each comparison is swapped for the one that differs from it at the boundary or
# in its sense: `<` and `<=`, `==` and `!=`, `is` and `is not`, `in` and `not in`.
_OP_SWAP = ((ast.Lt, ast.LtE), (ast.LtE, ast.Lt), (ast.Gt, ast.GtE),
            (ast.GtE, ast.Gt), (ast.Eq, ast.NotEq), (ast.NotEq, ast.Eq),
            (ast.Is, ast.IsNot), (ast.IsNot, ast.Is), (ast.In, ast.NotIn),
            (ast.NotIn, ast.In))
# The operator between two operands, found in the text between them; the longer
# spellings come first so `is not` is never read as `is`.
_OP_TOKEN = re.compile(rb"not\s+in\b|is\s+not\b|<=|>=|==|!=|<|>|\bis\b|\bin\b")
# The order mutants of one position are listed in.
_KIND_ORDER = ("compare", "negate-if", "constant", "return-none")


def _line_starts(raw):
    starts = [0]
    for line in raw.splitlines(True):
        starts.append(starts[-1] + len(line))
    return starts


def _span(starts, node):
    """Byte offsets of a node's source; the parser's columns count UTF-8 bytes."""
    return (starts[node.lineno - 1] + node.col_offset,
            starts[node.end_lineno - 1] + node.end_col_offset)


def _inside_fstrings(tree):
    """ids of every node under an f-string, whose positions are not its source's."""
    inside = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            inside.update(id(sub) for sub in ast.walk(node))
    return inside


def _compare_edits(node, raw, starts):
    text = dict(_OP_TEXT)
    swap = dict(_OP_SWAP)
    operands = [node.left] + list(node.comparators)
    for index, op in enumerate(node.ops):
        gap_start = _span(starts, operands[index])[1]
        gap_end = _span(starts, operands[index + 1])[0]
        match = _OP_TOKEN.search(raw[gap_start:gap_end])
        if not match or type(op) not in swap:
            continue
        new = text[swap[type(op)]]
        yield (node.lineno, node.col_offset, "compare",
               "%s -> %s" % (text[type(op)], new), gap_start + match.start(),
               gap_start + match.end(), new)


def _node_edits(node, raw, starts):
    """`(line, col, kind, what, start, end, replacement)` for each generic
    mutation one AST node offers."""
    if isinstance(node, ast.Compare):
        for edit in _compare_edits(node, raw, starts):
            yield edit
    elif isinstance(node, ast.If):
        start, end = _span(starts, node.test)
        yield (node.test.lineno, node.test.col_offset, "negate-if", "not (...)",
               start, end, "not (%s)" % (raw[start:end].decode("utf-8"),))
    elif (isinstance(node, ast.Constant) and type(node.value) is int):
        start, end = _span(starts, node)
        yield (node.lineno, node.col_offset, "constant",
               "%d -> %d" % (node.value, node.value + 1), start, end,
               str(node.value + 1))
    elif (isinstance(node, ast.Return) and node.value is not None
          and not (isinstance(node.value, ast.Constant)
                   and node.value.value is None)):
        start, end = _span(starts, node.value)
        yield (node.lineno, node.col_offset, "return-none", "return None",
               start, end, "None")


def generic_mutants(path, source, lines):
    """`[{"id", "file", "line", "kind", "what", "source"}]`: every generic
    mutant of `source` whose construct starts on one of `lines` - a comparison
    swapped, an `if` test negated, an int constant plus one, a returned value
    replaced by None - that still compiles, sorted by line, column and kind."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    raw = source.encode("utf-8")
    starts = _line_starts(raw)
    wanted = set(lines)
    skip = _inside_fstrings(tree)
    found = {}
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        for line, col, kind, what, start, end, new in _node_edits(node, raw, starts):
            if line not in wanted:
                continue
            mutated = (raw[:start] + new.encode("utf-8") + raw[end:]).decode("utf-8")
            if mutated == source or not _compiles(mutated, path):
                continue
            key = (line, col, _KIND_ORDER.index(kind), what)
            found[key] = {"id": "%s:%d:%d:%s %s" % (path, line, col, kind, what),
                          "file": path, "line": line, "kind": kind, "what": what,
                          "source": mutated}
    return [found[k] for k in sorted(found)]


def _compiles(source, path):
    try:
        compile(source, path, "exec")
    except (SyntaxError, ValueError):
        return False
    return True


# --- T3 mutants killed ----------------------------------------------------------
def _verdict(runs):
    """A mutant's status from the runs against it: killed by the first failing
    test, else timed out when any run hit the bound, else survived."""
    failed = [t for t, code in runs if code not in (0, None)]
    if failed:
        return "killed", failed[0]
    if any(code is None for _t, code in runs):
        return "timed out", None
    return "survived", None


def _reference_work(case, work, tests, scratch):
    """`(tree, problem, refused)`: a fresh tree of the base with the reference
    applied and the candidate's test files laid over it, committed so `restore`
    returns to it after every mutant."""
    root = os.path.join(scratch, "reference")
    os.makedirs(root)
    try:
        text = Q.reference_patch(case)
    except Q.CaseError as exc:
        return None, "reference unreadable: %s" % (exc,), {}
    patch = os.path.join(root, "reference.patch")
    with open(patch, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    tree, problem = Q.fresh_tree(case, patch, scratch=root)
    if problem:
        return None, problem, {}
    refused = lay_over(work, tree, tests)
    _git_or_raise(["add", "--all", "--", "."], tree)
    _git_or_raise(["-c", "user.name=quality", "-c", "user.email=quality@invalid",
                   "commit", "--quiet", "--no-verify", "--allow-empty", "-m",
                   "candidate tests"], tree)
    return tree, None, refused


def _case_mutant_items(case, work, tests, passing, template, timeout, env,
                       scratch):
    """`(items, facts)`: each case mutant run against the candidate's tests over
    the reference. `facts` holds the test files that pass there (the only ones
    that may kill), those that do not, and the paths the lay-over refused."""
    mutants = sorted(case.get("mutants") or [], key=lambda m: m["id"])
    items = [{"id": m["id"], "source": "case", "kind": m.get("kind", "variant"),
              "status": "equivalent"} for m in mutants if m.get("equivalent")]
    runnable = [m for m in mutants if not m.get("equivalent")]
    facts = {"killers": [], "failing": [], "refused": {}, "problem": None}
    if not runnable:
        return items, facts
    tree, problem, facts["refused"] = _reference_work(case, work, tests, scratch)
    if problem is None:
        runs = run_tests(tree, passing, template, timeout, env)
        facts["killers"] = [t for t, code in runs if code == 0]
        facts["failing"] = [t for t, code in runs if code != 0]
        if not facts["killers"]:
            problem = "candidate tests fail on the reference"
    else:
        problem = "no reference tree: %s" % (problem,)
    facts["problem"] = problem
    for mutant in runnable:
        item = {"id": mutant["id"], "source": "case",
                "kind": mutant.get("kind", "variant")}
        items.append(item)
        if problem:
            item["status"] = "not run: %s" % (problem,)
            continue
        restore(tree)
        code, _out = Q.run(["git", "apply", Q.case_path(case, mutant["patch"])],
                           tree)
        if code != 0:
            item["status"] = "not run: does not apply to the reference"
            continue
        status, by = _verdict(run_tests(tree, facts["killers"], template, timeout,
                                        env, True))
        item["status"] = status
        item["killed_by"] = by
    items.sort(key=lambda i: i["id"])
    return items, facts


def _generic_items(work, sources, tests, template, timeout, env, cap):
    """Generic mutants are read off the candidate's own source, so the tree is
    put back before the originals are read. A source `_qcase.write_refusal`
    refuses is neither read nor mutated: it is one item naming why."""
    restore(work)
    mutants, items = [], []
    for path, added in sorted(sources.items()):
        why = Q.write_refusal(work, path)
        if why:
            items.append({"id": path, "source": "generic", "kind": "file",
                          "status": why, "killed_by": None})
            continue
        original = Q.read_text(os.path.join(work, path))
        mutants.extend(generic_mutants(path, original, added))
    for mutant in mutants[:cap]:
        restore(work)
        with open(os.path.join(work, mutant["file"]), "w", encoding="utf-8",
                  newline="") as fh:
            fh.write(mutant["source"])
        status, by = _verdict(run_tests(work, tests, template, timeout, env, True))
        items.append({"id": mutant["id"], "source": "generic",
                      "kind": mutant["kind"], "status": status, "killed_by": by})
    return items, len(mutants)


_RAN = ("killed", "survived", "timed out")


def _group_tally(items):
    """`(killed, ran)` over `items`."""
    ran = [i for i in items if i["status"] in _RAN]
    return len([i for i in ran if i["status"] == "killed"]), len(ran)


def t3_metric(case, work, sources, tests, passing, template, timeout, cap, env,
              scratch):
    """Mutants killed over mutants run, over both groups: the case mutants
    against the candidate's tests over the reference, and the generic mutants
    of the candidate's changed lines in its own tree. Only the test files that
    pass on the unmutated tree a group runs in are run against its mutants: a
    test already red there kills every mutant and says nothing about any."""
    if not passing:
        return Q.not_applicable("T3", "share",
                                "no test file the candidate added or changed "
                                "passes on the candidate itself")
    case_items, facts = _case_mutant_items(case, work, tests, passing, template,
                                           timeout, env, scratch)
    generic, generated = _generic_items(work, sources, passing, template, timeout,
                                        env, cap)
    restore(work)
    items = case_items + generic
    case_killed, case_ran = _group_tally(case_items)
    gen_killed, gen_ran = _group_tally(generic)
    refused_sources = ["%s: %s" % (i["status"], i["id"]) for i in generic
                       if i["kind"] == "file"]
    killed, ran = case_killed + gen_killed, case_ran + gen_ran
    basis = ("%d of %d mutants killed; case mutants over the reference with the "
             "candidate's test files laid over: %d of %d run killed by the %d of "
             "%d that pass there%s%s%s; generic mutants on the candidate's changed "
             "lines: %d of %d run killed by the %d candidate test files that pass "
             "on the candidate, %d generated (cap %d)%s; equivalent, refused and "
             "not-run mutants left out; runs bounded at %ss"
             % (killed, ran, case_killed, case_ran, len(facts["killers"]),
                len(passing), _listed("fail on the reference", facts["failing"]),
                _listed("not laid over the reference", _refusals(facts["refused"])),
                _listed("not run", [facts["problem"]] if facts["problem"] else []),
                gen_killed, gen_ran, len(passing), generated, cap,
                _listed("sources not mutated", refused_sources), timeout))
    if not ran:
        return Q.metric("T3", None, "share", "not computed: no mutant ran; " + basis,
                        items)
    return Q.metric("T3", float(killed) / ran, "share", basis, items)


# --- T4 masking -----------------------------------------------------------------
def _call_name(call):
    func = call.func
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _is_sys_modules(node):
    return (isinstance(node, ast.Attribute) and node.attr == "modules"
            and isinstance(node.value, ast.Name) and node.value.id == "sys")


def _strings(node):
    return [n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _subscript_key(node):
    key = node.slice
    key = getattr(key, "value", key) if type(key).__name__ == "Index" else key
    return key.value if isinstance(key, ast.Constant) else None


def module_names(path):
    """Every dotted name a `.py` path can be imported as: `a/b/c` + `.py` is `c`,
    `b.c` and `a.b.c`; a package's `__init__` module is named for its directory."""
    parts = path[:-len(".py")].split("/")
    if parts[-1] == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    return set(".".join(parts[i:]) for i in range(len(parts)))


def changed_functions(sources, read_new):
    """`(function names, module names)` of the candidate's non-test change: each
    function whose span holds an added line, and each changed file's names."""
    names, modules = set(), set()
    for path, added in sorted(sources.items()):
        modules.update(module_names(path))
        try:
            tree = ast.parse(read_new(path))
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and any(node.lineno <= n <= node.end_lineno for n in added)):
                names.add(node.name)
    return names, modules


def _names_hit(strings, names):
    return sorted(set(s for s in strings for n in names
                      if s == n or s.endswith("." + n)))


def _call_findings(node, names, modules, restores):
    name = _call_name(node)
    if name == "chdir":
        arg = node.args[0] if node.args else None
        if not (isinstance(arg, ast.Name) and arg.id in restores):
            yield "changes the working directory", "chdir"
    if name in ("patch", "object", "setattr"):
        hit = _names_hit([a.value for a in node.args
                          if isinstance(a, ast.Constant)
                          and isinstance(a.value, str)], names)
        if hit:
            yield "patches a changed function", ", ".join(hit)
    target = node.func.value if isinstance(node.func, ast.Attribute) else None
    if _is_sys_modules(target) or any(_is_sys_modules(a) for a in node.args):
        hit = sorted(set(s for a in node.args for s in _strings(a)) & modules)
        if hit:
            yield "stubs the module under change", ", ".join(hit)


def _assign_findings(node, names, modules):
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if (isinstance(target, ast.Attribute) and target.attr in names
                and not (isinstance(target.value, ast.Name)
                         and target.value.id == "self")):
            yield "assigns over a changed function", target.attr
        if (isinstance(target, ast.Subscript) and _is_sys_modules(target.value)
                and _subscript_key(target) in modules):
            yield "stubs the module under change", _subscript_key(target)


def _getcwd_names(tree):
    """Names bound to `os.getcwd()`: a `chdir` back to one is a restore."""
    return set(t.id for node in ast.walk(tree) if isinstance(node, ast.Assign)
               and isinstance(node.value, ast.Call)
               and _call_name(node.value) == "getcwd"
               for t in node.targets if isinstance(t, ast.Name))


_ASSERTION = re.compile(r"\bassert|\bcheck\s*\(")
_CHECK_LABEL = re.compile(r"""\bcheck\s*\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')""")
_EXPECTED = re.compile(r""""(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b\d+(?:\.\d+)?\b"""
                       r"""|==|!=|<=|>=|<|>|\bis\b|\bnot\b|\bin\b"""
                       r"""|\bTrue\b|\bFalse\b|\bNone\b""")


def expected_values(line):
    """The literals and comparison words of an assertion line - what it expects.
    A `check(` call's label is not an expectation and is left out."""
    return _EXPECTED.findall(_CHECK_LABEL.sub("check(", line, count=1))


def assertion_edits(blocks):
    """`[(line, old, new)]`: an existing assertion line the candidate replaced with
    one expecting something else, paired in order within one change block."""
    edits = []
    for removed, added in blocks:
        old = [t for t in removed if _ASSERTION.search(t)]
        new = [(n, t) for n, t in added if _ASSERTION.search(t)]
        for before, (line, after) in zip(old, new):
            if expected_values(before) != expected_values(after):
                edits.append((line, before.strip(), after.strip()))
    return edits


def masking_findings(patch_text, parsed, sources, read_new):
    """`(findings, unparsed)`: each masking instance in the candidate's added or
    changed test code as `{"file", "line", "rule", "detail"}`, and the test files
    that did not parse."""
    names, modules = changed_functions(sources, read_new)
    blocks = change_blocks(patch_text)
    findings, unparsed = [], []
    for path in sorted(parsed):
        entry = parsed[path]
        if not (Q.is_test_path(path) and path.endswith(".py")) or entry["status"] == "D":
            continue
        added = set(entry["added"])
        try:
            tree = ast.parse(read_new(path))
        except (SyntaxError, ValueError):
            unparsed.append(path)
            continue
        restores = _getcwd_names(tree)
        for node in ast.walk(tree):
            if getattr(node, "lineno", None) not in added:
                continue
            if isinstance(node, ast.Call):
                found = _call_findings(node, names, modules, restores)
            elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                found = _assign_findings(node, names, modules)
            else:
                continue
            findings.extend({"file": path, "line": node.lineno, "rule": rule,
                             "detail": detail} for rule, detail in found)
        if entry["status"] == "M":
            findings.extend({"file": path, "line": line,
                             "rule": "edits an existing assertion",
                             "detail": "%s -> %s" % (old, new)}
                            for line, old, new in assertion_edits(
                                blocks.get(path, [])))
    findings.sort(key=lambda f: (f["file"], f["line"], f["rule"], f["detail"]))
    return findings, unparsed


def t4_metric(patch_text, parsed, sources, read_new):
    findings, unparsed = masking_findings(patch_text, parsed, sources, read_new)
    basis = ("%d masking instances in the candidate's added or changed test code: "
             "a working-directory change, an assignment or patch over a function "
             "the candidate changed, a stub of its module in sys.modules, an "
             "existing assertion's expected value rewritten%s"
             % (len(findings), _listed("did not parse", unparsed)))
    return Q.metric("T4", 0 if findings else 1, "gate", basis, findings)


# --- T5 empty tests -------------------------------------------------------------
# A call named for asserting counts as an assertion: `assert*`, `check*`,
# `expect*`, `verify*`, `fail*`, a `raises` context, or an `exit` whose status
# the runner reads.
_ASSERT_PREFIXES = ("assert", "check", "expect", "verify", "fail")
_ASSERT_NAMES = ("raises", "exit")


def asserts_something(node):
    """True when `node` holds an assert, a raise, or an asserting call."""
    for sub in ast.walk(node):
        if isinstance(sub, (ast.Assert, ast.Raise)):
            return True
        if isinstance(sub, ast.Call):
            name = _call_name(sub).lower()
            if name.startswith(_ASSERT_PREFIXES) or name in _ASSERT_NAMES:
                return True
    return False


def empty_tests(parsed, read_new):
    """`(findings, unparsed)`: each new `test*` function with no assertion, and
    each new runnable test file that defines no `test*` function and asserts
    nothing at all."""
    findings, unparsed = [], []
    for path in sorted(parsed):
        entry = parsed[path]
        if not (Q.is_test_path(path) and path.endswith(".py")) or entry["status"] == "D":
            continue
        try:
            tree = ast.parse(read_new(path))
        except (SyntaxError, ValueError):
            unparsed.append(path)
            continue
        added = set(entry["added"])
        tests = [n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.name.startswith("test")]
        findings.extend({"file": path, "line": n.lineno, "test": n.name}
                        for n in tests if n.lineno in added
                        and not asserts_something(n))
        if (entry["status"] == "A" and runnable_test(path) and not tests
                and not asserts_something(tree)):
            findings.append({"file": path, "line": 1, "test": "(module)"})
    findings.sort(key=lambda f: (f["file"], f["line"], f["test"]))
    return findings, unparsed


def t5_metric(parsed, read_new):
    findings, unparsed = empty_tests(parsed, read_new)
    basis = ("%d new test functions or test modules with no assert, raise or "
             "asserting call%s" % (len(findings), _listed("did not parse", unparsed)))
    return Q.metric("T5", 0 if findings else 1, "gate", basis, findings)


# --- the entry point ------------------------------------------------------------
def _threshold(criteria, key):
    thresholds = criteria.get("thresholds") or {}
    if key not in thresholds:
        raise Q.CaseError("criteria has no threshold %s" % (key,))
    return thresholds[key]


def _base_runs(case, work, tests, runnable, template, timeout, scratch, env):
    """`(runs, problem, refused)`: each runnable test at the base with only the
    candidate's test files laid over it."""
    root = os.path.join(scratch, "base")
    os.makedirs(root)
    base, problem = Q.fresh_tree(case, scratch=root)
    if problem:
        return None, problem, {}
    refused = lay_over(work, base, tests)
    return run_tests(base, runnable, template, timeout, env), None, refused


def no_test_metrics(parsed):
    """`[T1, T2, T3]` for a candidate with no runnable test file: each 0 over
    the non-test code it changed, or not computed when it changed none."""
    code = changed_code_lines(parsed)
    if not code:
        why = ("the candidate added or changed no runnable test file and changed "
               "no non-test code")
        return [Q.not_applicable(m, "share", why) for m in ("T1", "T2", "T3")]
    lines = sum(code.values())
    basis = ("the candidate added no runnable test for %d changed non-test "
             "line(s) in %s" % (lines, ", ".join(sorted(code))))
    items = [{"file": p, "changed_lines": code[p]} for p in sorted(code)]
    return [Q.metric(m, 0.0, "share", basis, items) for m in ("T1", "T2", "T3")]


def score(case, candidate, tree, criteria):
    """`[T1, T2, T3, T4, T5]` for a candidate whose patch is committed in `tree`
    on top of the case's base. `tree` is read, never written."""
    timeout = _threshold(criteria, TIMEOUT_KEY)
    cap = _threshold(criteria, CAP_KEY)
    template = case.get("tests_command") or DEFAULT_TESTS_COMMAND
    patch_text = Q.candidate_patch(candidate)
    parsed = Q.parse_patch(patch_text)
    tests, runnable, sources = split_patch(parsed)
    scratch = tempfile.mkdtemp(prefix="quality-tests-")
    try:
        work = clone_candidate(tree, os.path.join(scratch, "candidate"))

        def read_new(path):
            return Q.read_text(os.path.join(work, path))

        static = [t4_metric(patch_text, parsed, sources, read_new),
                  t5_metric(parsed, read_new)]
        if not runnable:
            return no_test_metrics(parsed) + static
        base_env = Q.candidate_env(os.path.join(scratch, "env"))
        env = run_env(base_env)
        restore(work)
        candidate_runs = run_tests(work, runnable, template, timeout, env)
        base_runs, problem, refused = _base_runs(case, work, tests, runnable,
                                                 template, timeout, scratch, env)
        t1 = (Q.not_applicable("T1", "share", "no base tree: %s" % (problem,))
              if problem else t1_metric(red_first_items(base_runs, candidate_runs,
                                                        refused),
                                        timeout, _refusals(refused)))
        t2 = t2_metric(work, sources, runnable, template, timeout, scratch,
                       base_env)
        passing = [t for t, code in candidate_runs if code == 0]
        t3 = t3_metric(case, work, sources, tests, passing, template, timeout, cap,
                       env, scratch)
        return [t1, t2, t3] + static
    finally:
        # `remove_tree` removes the directory holding the path it is given.
        Q.remove_tree(os.path.join(scratch, "tree"))
