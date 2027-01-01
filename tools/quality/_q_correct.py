"""
Correctness, the C family of `BENCHMARK.md`: does the candidate pass the case's
hidden tests (C1), does it behave like the reference on inputs outside them (C3),
does it keep the project's gate green (C4) - and can the case tell a wrong fix
from a right one at all (C2).

WHY C2 IS ASKED OF THE CASE AND NOT THE CANDIDATE. A hidden test that is already
green at the base, or that a seeded wrong variant of the reference still passes,
scores every candidate as correct whatever it did. So `admit()` runs the hidden
command at the base (it must be red), on the reference (it must be green) and on
every seeded mutant laid over the reference (each must be red), and returns the
problems; a case with any problem is not a case. `score()` reports that verdict
as C2 and computes it at most once per case per process.

WHY C3 EXISTS BESIDE C1. A candidate can pass every hidden case and still do
something other than the reference on an input the hidden tests never tried -
plausible, and different. The probes run the entry point on the reference and on
the candidate and compare exit code and stdout after the case's own normalisation;
each tree's absolute path is replaced by one fixed token first, because the two
trees never sit at the same path.

Every command runs in a COPY of the tree it is handed, so no criterion leaves a
file behind for the next criterion, or for another module scoring the same tree,
to read. Commands are shell lines as the case author wrote them; each runs in a
session of its own so a timeout stops the whole process group rather than leaving
a grandchild holding the output pipe open.
"""
import difflib
import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile

import _qcase

# The house tally a suite prints last: `N/M cases passed`.
_TALLY = re.compile(r"(\d+)/(\d+) cases passed")
# What a normalised span and a tree's absolute path are replaced with.
_NORMALISED = "<normalised>"
_TREE_TOKEN = "<tree>"
# How much of a command's output a basis quotes, and how much of a probe's diff
# an item carries: enough to read the failure, never the whole log.
_TAIL_LINES = 12
_DIFF_LINES = 20

# admit() and the reference's probe outputs are properties of the case, not of
# a candidate: computed once per case per process, keyed by the case directory
# and the digest of its case.json, so a case edited on disk is read again.
_MEMO = {}


# --- running a command --------------------------------------------------------
def _decode(raw):
    return raw.decode("utf-8", "replace") if raw else ""


def _kill_group(proc):
    """Stop `proc` and everything it started; a shell line's child outlives a
    kill of the shell alone and keeps the pipe open."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.kill()
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()


def _shell(command, cwd, timeout, merge):
    """`{"exit", "out", "err", "timed_out"}` of one shell line. `merge` puts
    stderr into `out`; a timeout is exit None with the output read so far."""
    extra = {} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(command, shell=True, cwd=cwd,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT if merge else subprocess.PIPE,
                            **extra)
    try:
        out, err = proc.communicate(timeout=timeout)
        return {"exit": proc.returncode, "out": _decode(out), "err": _decode(err),
                "timed_out": False}
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        out, err = proc.communicate()
        return {"exit": None, "out": _decode(out), "err": _decode(err),
                "timed_out": True}


def _threshold(criteria, key):
    """`(seconds, problem)`: a timeout criteria.json holds, or why it is absent."""
    value = (criteria.get("thresholds") or {}).get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None, "criteria.json has no positive thresholds.%s" % (key,)
    return value, None


# --- reading output -----------------------------------------------------------
def _path_variants(path):
    """Every spelling of `path` a process may print, longest first, so a
    resolved `/private/var/...` is masked whole rather than by its suffix."""
    seen = set([os.path.abspath(path), os.path.realpath(path)])
    return sorted(seen, key=lambda p: (-len(p), p))


def _mask(text, paths):
    for path in paths:
        text = text.replace(path, _TREE_TOKEN)
    return text


def _tally(text):
    """The last `N/M cases passed` in `text` as `(n, m)`, or None."""
    found = _TALLY.findall(text)
    return (int(found[-1][0]), int(found[-1][1])) if found else None


def _fail_lines(text):
    """The house failure lines (`FAIL ...`, `FAILED ...`), sorted and unique so
    a gate that runs its files side by side reports them in one order."""
    return sorted(set(ln.strip() for ln in text.splitlines()
                      if ln.lstrip().startswith("FAIL")))


def _tail(text):
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    return "\n".join(lines[-_TAIL_LINES:])


# --- trees --------------------------------------------------------------------
def _copy_of(tree):
    """A copy of `tree` under a scratch root of its own; `_qcase.remove_tree`
    removes it."""
    copy = os.path.join(tempfile.mkdtemp(prefix="quality-copy-"), "tree")
    shutil.copytree(tree, copy, symlinks=True)
    return copy


def _reference_tree(case):
    """`(tree, problem)`: a fresh tree of the base with the reference applied."""
    root = tempfile.mkdtemp(prefix="quality-ref-")
    patch = os.path.join(root, "reference.patch")
    try:
        text = _qcase.reference_patch(case)
    except _qcase.CaseError as exc:
        return os.path.join(root, "tree"), "reference unreadable: %s" % (exc,)
    with open(patch, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return _qcase.fresh_tree(case, patch, scratch=root)


# --- C1 hidden tests ----------------------------------------------------------
def _lay_hidden(case, tree):
    """`(laid, overwrote, problem)`: copy the case's hidden files into `tree`.
    A destination the tree already held is overwritten and NAMED, so a candidate
    that wrote a file at a hidden test's path is never replaced silently."""
    laid, overwrote = [], []
    for entry in case["hidden"].get("files") or []:
        src = _qcase.case_path(case, entry["src"])
        if not os.path.isfile(src):
            return laid, overwrote, "hidden file %s is missing from the case" % (
                entry["src"],)
        dest = os.path.join(tree, entry["dest"])
        if os.path.lexists(dest):
            overwrote.append(entry["dest"])
        parent = os.path.dirname(dest)
        if not os.path.isdir(parent):
            os.makedirs(parent)
        shutil.copyfile(src, dest)
        laid.append(entry["dest"])
    return sorted(laid), sorted(overwrote), None


def hidden_result(case, tree, timeout):
    """The case's hidden command run on a copy of `tree` with the hidden files
    laid over it: `{"value", "basis", "items"}`. The value is the house tally's
    share when the output carries one, else 1.0 for exit 0 and 0.0 otherwise; a
    tally of zero cases is value None, because a run that asserted nothing says
    nothing about the fix."""
    hidden = case.get("hidden") or {}
    if not hidden.get("command"):
        return {"value": None, "basis": "the case names no hidden.command",
                "items": []}
    copy = _copy_of(tree)
    try:
        laid, overwrote, problem = _lay_hidden(case, copy)
        if problem:
            return {"value": None, "basis": problem, "items": []}
        done = _shell(hidden["command"], copy, timeout, merge=True)
        out = _mask(done["out"], _path_variants(copy))
    finally:
        _qcase.remove_tree(copy)
    items = ["overwrote: %s" % (p,) for p in overwrote] + _fail_lines(out)
    where = "hidden `%s` over %s" % (hidden["command"], ", ".join(laid) or "no files")
    if done["timed_out"]:
        return {"value": 0.0, "items": items,
                "basis": "%s: timed out after %ss; tail: %s" % (
                    where, timeout, _tail(out))}
    tally = _tally(out)
    if tally is not None:
        n, m = tally
        value = (float(n) / m) if m else None
        return {"value": value, "items": items,
                "basis": "%s: exit %s, tally %d/%d cases passed" % (
                    where, done["exit"], n, m)}
    return {"value": 1.0 if done["exit"] == 0 else 0.0, "items": items,
            "basis": "%s: exit %s, no tally; tail: %s" % (
                where, done["exit"], _tail(out))}


def c1(case, tree, criteria):
    if not (case.get("hidden") or {}).get("command"):
        return _qcase.not_applicable("C1", "share", "the case names no hidden tests")
    timeout, problem = _threshold(criteria, "C1_hidden_timeout_s")
    if problem:
        return _qcase.not_applicable("C1", "share", problem)
    res = hidden_result(case, tree, timeout)
    return _qcase.metric("C1", res["value"], "share", res["basis"], res["items"])


# --- C3 differential probes ---------------------------------------------------
def _probe_outputs(case, tree, timeout):
    """`{probe id: {"exit", "out", "timed_out"}}` for every probe, run in order
    in one copy of `tree`, stdout normalised by the tree token and the probe's
    own expressions."""
    copy = _copy_of(tree)
    try:
        paths = _path_variants(copy)
        outputs = {}
        for probe in case.get("probes") or []:
            done = _shell(probe["command"], copy, timeout, merge=False)
            text = _mask(done["out"], paths)
            for pattern in probe.get("normalise") or []:
                text = re.sub(pattern, _NORMALISED, text)
            outputs[probe["id"]] = {"exit": done["exit"], "out": text,
                                    "timed_out": done["timed_out"]}
        return outputs
    finally:
        _qcase.remove_tree(copy)


def _reference_probes(case, criteria, memo):
    """`(outputs, problem)` of the probes on the reference, once per case."""
    entry = memo.setdefault(_memo_key(case), {})
    if "probes" not in entry:
        timeout, problem = _threshold(criteria, "C3_probe_timeout_s")
        if problem:
            return None, problem
        tree, problem = _reference_tree(case)
        try:
            outputs = None if problem else _probe_outputs(case, tree, timeout)
        finally:
            _qcase.remove_tree(tree)
        if outputs is not None:
            late = sorted(pid for pid, o in outputs.items() if o["timed_out"])
            if late:
                problem = ("probe %s timed out on the reference; a probe with no "
                           "reference output measures nothing" % ", ".join(late))
        entry["probes"] = (outputs, problem)
    return entry["probes"]


def _probe_mismatch(pid, ref, cand):
    """The item naming how a probe's candidate output differs, or None."""
    if cand["timed_out"]:
        return "%s: timed out on the candidate" % (pid,)
    if ref["exit"] == cand["exit"] and ref["out"] == cand["out"]:
        return None
    diff = list(difflib.unified_diff(ref["out"].splitlines(),
                                     cand["out"].splitlines(),
                                     "reference", "candidate", lineterm="", n=1))
    if len(diff) > _DIFF_LINES:
        diff = diff[:_DIFF_LINES] + ["... (%d more diff lines)"
                                     % (len(diff) - _DIFF_LINES,)]
    head = "%s: exit %s on the reference, %s on the candidate" % (
        pid, ref["exit"], cand["exit"])
    return "\n".join([head] + diff)


def c3(case, tree, criteria, memo):
    probes = case.get("probes") or []
    if not probes:
        return _qcase.not_applicable("C3", "share", "the case names no probes")
    timeout, problem = _threshold(criteria, "C3_probe_timeout_s")
    if problem:
        return _qcase.not_applicable("C3", "share", problem)
    ref, problem = _reference_probes(case, criteria, memo)
    if problem:
        return _qcase.not_applicable("C3", "share", problem)
    cand = _probe_outputs(case, tree, timeout)
    ids = [p["id"] for p in probes]
    items = [m for m in (_probe_mismatch(pid, ref[pid], cand[pid]) for pid in ids)
             if m is not None]
    matched = len(ids) - len(items)
    return _qcase.metric(
        "C3", float(matched) / len(ids), "share",
        "probes %s: %d of %d match the reference on exit code and normalised "
        "stdout" % (", ".join(ids), matched, len(ids)), items)


# --- C4 full gate -------------------------------------------------------------
def c4(case, tree, criteria):
    gate = case.get("gate")
    if not gate:
        return _qcase.not_applicable("C4", "gate", "the case names no gate")
    timeout, problem = _threshold(criteria, "C4_gate_timeout_s")
    if problem:
        return _qcase.not_applicable("C4", "gate", problem)
    copy = _copy_of(tree)
    try:
        done = _shell(gate, copy, timeout, merge=True)
        out = _mask(done["out"], _path_variants(copy))
    finally:
        _qcase.remove_tree(copy)
    fails = _fail_lines(out)
    if done["timed_out"]:
        return _qcase.metric("C4", 0, "gate", "gate `%s` timed out after %ss; "
                             "tail: %s" % (gate, timeout, _tail(out)), fails)
    if done["exit"] == 0:
        return _qcase.metric("C4", 1, "gate", "gate `%s` exit 0" % (gate,))
    items = fails or ["no FAIL line; tail: %s" % (_tail(out),)]
    return _qcase.metric("C4", 0, "gate", "gate `%s` exit %s, %d failing line(s)"
                         % (gate, done["exit"], len(fails)), items)


# --- C2 admission -------------------------------------------------------------
def _memo_key(case):
    with open(os.path.join(case["dir"], "case.json"), "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    return (case["dir"], digest)


def _apply_mutant(case, mutant, tree):
    """None when the mutant's patch applied to `tree`, else why not."""
    if not mutant.get("patch"):
        return "names no patch"
    path = _qcase.case_path(case, mutant["patch"])
    if not os.path.isfile(path):
        return "patch %s is missing from the case" % (mutant["patch"],)
    code, out = _qcase.run(["git", "apply", "--binary", path], tree)
    return None if code == 0 else "does not apply to the reference: %s" % (
        out.strip()[-300:],)


def _mutant_check(case, mutant, timeout):
    """`(check, problem)` for one seeded mutant laid over the reference."""
    mid = mutant.get("id") or "(no id)"
    if mutant.get("equivalent"):
        return "mutant %s: marked equivalent, not run" % (mid,), None
    tree, problem = _reference_tree(case)
    try:
        problem = problem or _apply_mutant(case, mutant, tree)
        if problem:
            return "mutant %s: not run" % (mid,), "mutant %s %s" % (mid, problem)
        res = hidden_result(case, tree, timeout)
    finally:
        _qcase.remove_tree(tree)
    if res["value"] is None:
        return ("mutant %s: %s" % (mid, res["basis"]),
                "mutant %s: the hidden command gave no verdict" % (mid,))
    if res["value"] < 1:
        return "mutant %s: killed (%s)" % (mid, res["basis"]), None
    return ("mutant %s: survived (%s)" % (mid, res["basis"]),
            "mutant %s survived: the hidden tests do not pin the behaviour it "
            "changes" % (mid,))


def _side_check(case, label, tree, problem, timeout, want_red):
    """`(check, problem)` for the hidden command at the base or the reference."""
    if problem:
        return "hidden on %s: not run" % (label,), "%s tree: %s" % (label, problem)
    res = hidden_result(case, tree, timeout)
    if res["value"] is None:
        return ("hidden on %s: %s" % (label, res["basis"]),
                "hidden tests gave no verdict on %s" % (label,))
    red = res["value"] < 1
    check = "hidden on %s: %s (%s)" % (label, "red" if red else "green", res["basis"])
    if red == want_red:
        return check, None
    if want_red:
        return check, "hidden tests are green at the base: they do not pin the fix"
    return check, "hidden tests are not green on the reference"


def _admission(case, criteria):
    """`{"problems", "checks"}`: every admission rule of BENCHMARK.md's "Cases
    that can fail" that the correctness scorer can decide."""
    if not (case.get("hidden") or {}).get("command"):
        return {"problems": ["the case names no hidden tests"], "checks": []}
    timeout, problem = _threshold(criteria, "C1_hidden_timeout_s")
    if problem:
        return {"problems": [problem], "checks": []}
    checks, problems = [], []
    sides = (("the base", lambda: _qcase.fresh_tree(case), True),
             ("the reference", lambda: _reference_tree(case), False))
    for label, build, want_red in sides:
        tree, built = build()
        try:
            check, problem = _side_check(case, label, tree, built, timeout, want_red)
        finally:
            _qcase.remove_tree(tree)
        checks.append(check)
        if problem:
            problems.append(problem)
    mutants = case.get("mutants") or []
    if not mutants:
        problems.append("the case seeds no mutants, so nothing shows its hidden "
                        "tests pin the reference's guards")
    for mutant in mutants:
        check, problem = _mutant_check(case, mutant, timeout)
        checks.append(check)
        if problem:
            problems.append(problem)
    return {"problems": problems, "checks": checks}


def _admission_memo(case, criteria, memo):
    entry = memo.setdefault(_memo_key(case), {})
    if "admission" not in entry:
        entry["admission"] = _admission(case, criteria)
    return entry["admission"]


def admit(case, criteria=None, memo=None):
    """The problems that keep `case` out of the benchmark; an empty list admits
    it. The rule that the reference scores full marks on every OTHER criterion is
    the entry point's, which scores the reference as a candidate."""
    crit = criteria if criteria is not None else _qcase.load_criteria()
    return list(_admission_memo(case, crit, _MEMO if memo is None else memo)
                ["problems"])


def c2(case, criteria, memo):
    adm = _admission_memo(case, criteria, memo)
    basis = "admission: %s" % ("; ".join(adm["checks"]) or "no check ran",)
    return _qcase.metric("C2", 0 if adm["problems"] else 1, "gate", basis,
                         adm["problems"])


# --- the module's answer ------------------------------------------------------
def score(case, candidate, tree, criteria, memo=None):
    """C1-C4 for `candidate`, whose patch `tree` holds committed over the base.
    `candidate` names the run being scored; every measurement reads `tree`."""
    held = _MEMO if memo is None else memo
    return [c1(case, tree, criteria), c2(case, criteria, held),
            c3(case, tree, criteria, held), c4(case, tree, criteria)]
