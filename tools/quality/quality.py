#!/usr/bin/env python3
"""
The entry point of the mechanical quality scorer: `score` one candidate,
`compare` the two arms over many scores, and `control` the scorer against its
recorded canaries. `BENCHMARK.md` is the contract; `tools/quality/README.md`
documents the formats and the module interface.

    quality.py score <case dir> <candidate dir> [--out FILE]
                     [--expect-scorer DIGEST] [--tmp DIR]
    quality.py compare <score.json> ...
    quality.py control <control.json> [--tmp DIR]
    quality.py admit <case dir> [--tmp DIR]

SCORE builds the fresh tree once and hands it to every scorer module that
`criteria.json`'s `modules` table names, in that table's order. A module is a
file `tools/quality/<name>.py` exposing `score(case, candidate, tree, criteria)`
that returns a list of `_qcase.metric` records, one per criterion the table
gives it. A module whose file is absent is skipped, with a line on stderr
naming it, and each of its criteria is reported as not computed; so is every
criterion when the candidate's patch does not apply. The output is
byte-identical for the same inputs: keys sorted, metrics in table order, and
the tree's path replaced by `<tree>` and its scratch directory's by
`<scratch>`.

COMPARE pairs plugin and bare scores by case and draw. For every criterion of a
family `compared_across_arms` names, a pair's difference is plugin minus bare;
a case's difference is the mean of its pairs'; the mean difference is the mean
over cases, so a case run for more draws does not weigh more. The interval is a
percentile bootstrap that resamples CASES with replacement - clustered by case,
because the draws of one case are not independent - with the seed and the
resample count read from `criteria.json`, so the same scores give the same
interval. The minimum detectable difference is

    MDD = (z(1 - alpha/2) + z(power)) * s / sqrt(n)

with n the cases compared, s the sample standard deviation of their
differences, alpha one minus `compare_confidence` and power `compare_power`:
the smallest true mean difference this many cases would detect at that power,
so a "no difference" is read against what the run could have seen.

Which cases a row pools depends on the row. A case any record scores C2 at 0
was never admitted: it is listed under `not_admitted` and left out of every
row, and C2 itself is not a compared row, since it is a property of the case
rather than of either arm. The hard-gate rows (`hard_gates`: C4, S1) are
compared over every other paired case whose trees built, so a hard-gate failure is a difference
the comparison shows rather than one it hides; `hard_gate_failures` then
counts, per arm, the cases where that arm failed a hard gate, naming each. A
case where either arm failed a hard gate, or whose tree did not build, is
listed under `excluded` and left out of every other row.

PASS^K is printed per row, per arm, for a gate or a share: the share of cases
where every draw of that arm meets the criterion - value 1 for a gate, value
1.0 for a share - with k the number of draws the arm has on those cases. A case
with a draw not computed is left out of that figure and counted. A ratio, flag
or count meets nothing and gets no pass^k.

Score records made by different scorers (their `scorer` digests differ) are
refused, naming each digest: a difference between them would be partly a
difference between scorers. `score --expect-scorer DIGEST` refuses before
scoring when this scorer's digest is another, so a batch that passes the
digest its first score printed stops at the first score a changed checkout
would have made, rather than at the compare hours later.

Every scratch tree is made under one directory: `--tmp DIR`, else
`$QUALITY_TMP`, else the system temp directory. `score`, `control` and `admit`
refuse, exit 2, when a `.git` or a `.claude` directory lies at or above it,
naming it: a candidate's suite walking upward for its project from a tree
built there would find that one.

ADMIT runs `_q_correct.admit` on a case and prints each problem that keeps it
out, exiting 1 when there is any; `compare` lists a case not admitted with the
basis and problems its C2 records carry.

CONTROL scores each entry of a control file - a JSON list of
`{"case": dir, "candidate": dir, "expected": {criterion: value},
"band": {criterion: tolerance}}`, paths relative to the file, `band` optional -
and exits 1 naming every criterion whose value differs from the recorded one.
A criterion with a band is a difference only when its value lies more than the
tolerance away from the recorded one: the band is the noise the recorded
draws showed for that case, so a value inside it is not a regression.

Exit codes: 0 done (and, for control, every value matched; for admit, the case
is admitted) - 1 a control value differed, or the case is not admitted - 2
usage error, a record that cannot be scored, scores from different scorers, a
scorer other than the expected one, or a scratch directory under a project.
"""
import hashlib
import importlib.util
import io
import json
import math
import os
import random
import statistics
import sys
import tempfile

import _qcase

HERE = os.path.dirname(os.path.abspath(__file__))
TREE_TOKEN = "<tree>"
SCRATCH_TOKEN = "<scratch>"
USAGE = ("usage: quality.py score <case dir> <candidate dir> [--out FILE] "
         "[--expect-scorer DIGEST] [--tmp DIR]\n"
         "       quality.py compare <score.json> ...\n"
         "       quality.py control <control.json> [--tmp DIR]\n"
         "       quality.py admit <case dir> [--tmp DIR]\n")
SUBCOMMANDS = ("score", "compare", "control", "admit")


# --- the scorer's own identity ------------------------------------------------
def _scripts_dir(here):
    """This checkout's `plugins/audit/scripts`: the trail module imports the
    plugin's own readers from it, so they are part of the scorer."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(here))),
                        "plugins", "audit", "scripts")


def _scripts_files(scripts):
    """`[(name, path)]` of every `.py` under `scripts`, by sorted name, each
    name spelled `scripts/<relative path>` with forward slashes."""
    out = []
    for root, dirs, files in os.walk(scripts):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if name.endswith(".py"):
                path = os.path.join(root, name)
                rel = os.path.relpath(path, scripts).replace(os.sep, "/")
                out.append(("scripts/" + rel, path))
    return sorted(out)


def scorer_digest(here=None, scripts=None):
    """sha256 over every `.py` in this directory and `criteria.json`, then
    every `.py` under this checkout's `plugins/audit/scripts`, by sorted name,
    each as name, NUL, bytes, NUL: a score names the scorer that made it. A
    scripts directory that is absent is hashed as that fact, so it is never
    silently the same digest as one that holds files."""
    here = here or HERE
    scripts = scripts or _scripts_dir(HERE)
    names = sorted(n for n in os.listdir(here)
                   if n.endswith(".py") or n == "criteria.json")
    entries = [(n, os.path.join(here, n)) for n in names]
    digest = hashlib.sha256()
    for name, path in entries + _scripts_files(scripts):
        with open(path, "rb") as fh:
            data = fh.read()
        digest.update(name.encode("utf-8") + b"\0" + data + b"\0")
    if not os.path.isdir(scripts):
        digest.update(b"scripts/\0absent\0")
    return digest.hexdigest()


# --- score --------------------------------------------------------------------
def declared_order(criteria):
    """Every criterion the modules table names, in table order."""
    return [cid for entry in criteria["modules"] for cid in entry["criteria"]]


def _module_present(name, here):
    return os.path.isfile(os.path.join(here, name + ".py"))


def _load_module(name, here):
    """The scorer module `here/<name>.py`, loaded from that file: the
    directory the table is read against is the one its modules come from."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(here,
                                                                     name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _checked(metrics, entry, criteria):
    """`metrics` as a module returned them, refused loudly when one names a
    criterion `criteria.json` does not define, carries another kind than the
    one it declares, or repeats."""
    seen = set()
    for m in metrics:
        cid = m.get("metric")
        if cid not in criteria["criteria"]:
            raise _qcase.CaseError("module %s returned %r, which criteria.json "
                                   "does not define" % (entry["module"], cid))
        if m.get("kind") != criteria["criteria"][cid]["kind"]:
            raise _qcase.CaseError("module %s returned %s as %r; criteria.json "
                                   "declares %r" % (entry["module"], cid,
                                                    m.get("kind"),
                                                    criteria["criteria"][cid]["kind"]))
        if cid in seen:
            raise _qcase.CaseError("module %s returned %s twice"
                                   % (entry["module"], cid))
        seen.add(cid)
    return list(metrics)


def _absent_metrics(entry, criteria, why):
    return [_qcase.not_applicable(cid, criteria["criteria"][cid]["kind"], why)
            for cid in entry["criteria"]]


def _ordered(metrics, criteria):
    order = declared_order(criteria)
    rank = dict((cid, i) for i, cid in enumerate(order))
    return sorted(metrics, key=lambda m: (rank.get(m["metric"], len(order)),
                                          m["metric"]))


def _scrub(text, tokens):
    """`text` with every spelling of each path of `tokens` (`{path: token}`)
    replaced by its token, longest spelling first, so no scratch location
    reaches the output and a path inside another keeps its own token."""
    spellings = {}
    for path, token in tokens.items():
        for p in (path, os.path.realpath(path)):
            for s in (p, p.replace("\\", "/"), p.replace("\\", "\\\\")):
                spellings[s] = token
    for s in sorted(spellings, key=lambda k: (-len(k), k)):
        if s:
            text = text.replace(s, spellings[s])
    return text


def score(case_dir, candidate_dir, criteria=None, here=None, log=None):
    """The score record for one candidate, as a dict; `log` receives one line
    per skipped module."""
    here = here or HERE
    log = log if log is not None else sys.stderr
    criteria = criteria or _qcase.load_criteria(os.path.join(here, "criteria.json"))
    case = _qcase.load_case(case_dir)
    candidate = _qcase.load_candidate(candidate_dir)
    if candidate["case"] != case["id"]:
        raise _qcase.CaseError("candidate %s is for case %r, not %r"
                               % (candidate["dir"], candidate["case"], case["id"]))
    tree, problem = _qcase.fresh_tree(
        case, _qcase.case_path(candidate, candidate["patch"]))
    try:
        metrics = []
        for entry in criteria["modules"]:
            name = entry["module"]
            if not _module_present(name, here):
                log.write("skipped: %s (no %s in %s)\n" % (name, name + ".py", here))
                metrics.extend(_absent_metrics(entry, criteria,
                                               "module %s is not present" % (name,)))
            elif problem:
                metrics.extend(_absent_metrics(
                    entry, criteria, "the fresh tree could not be built: %s"
                    % (problem.split(":", 1)[0],)))
            else:
                mod = _load_module(name, here)
                metrics.extend(_checked(mod.score(case, candidate, tree, criteria),
                                        entry, criteria))
    finally:
        _qcase.remove_tree(tree)
    record = {"case": case["id"],
              "candidate": {"arm": candidate["arm"], "draw": candidate["draw"]},
              "scorer": scorer_digest(here),
              "bookkeeping_left_out": _qcase.candidate_bookkeeping(candidate),
              "tree": problem or "ok",
              "metrics": _ordered(metrics, criteria)}
    return json.loads(_scrub(json.dumps(record),
                             {tree: TREE_TOKEN,
                              os.path.dirname(tree): SCRATCH_TOKEN}))


def case_fault(record):
    """The reason a record says nothing about its candidate, or None.

    A patch that does not apply is the candidate's result and `compare` lists
    it; a clone or checkout that fails is the case's fault, and a record built
    over it must not read as a scored candidate."""
    tree = record.get("tree", "ok")
    if tree == "ok" or tree.startswith("apply-failed"):
        return None
    return tree


def render(record):
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


# --- compare ------------------------------------------------------------------
def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value is not None)


def _values(record):
    return dict((m["metric"], m["value"]) for m in record["metrics"])


def pair_scores(records):
    """`(pairs, unpaired)`: `pairs` maps (case, draw) to {arm: record}; a
    duplicate (case, arm, draw) is refused."""
    slots = {}
    for rec in records:
        key = (rec["case"], rec["candidate"]["draw"])
        arm = rec["candidate"]["arm"]
        if arm in slots.get(key, {}):
            raise _qcase.CaseError("two scores for case %r arm %r draw %r"
                                   % (key[0], arm, key[1]))
        slots.setdefault(key, {})[arm] = rec
    pairs = dict((k, v) for k, v in slots.items()
                 if "plugin" in v and "bare" in v)
    unpaired = sorted("%s draw %s: only %s" % (k[0], k[1], ", ".join(sorted(v)))
                      for k, v in slots.items() if k not in pairs)
    return pairs, unpaired


def _metric_of(record, cid):
    for m in record["metrics"]:
        if m["metric"] == cid:
            return m
    return None


def not_admitted(pairs):
    """{case: {"reasons", "basis", "problems"}} for every case a record scores
    C2 (case admission) at 0: such a case says nothing about either arm. The
    basis and problems are those the C2 records carry, each once, so the list
    says why as well as which."""
    out = {}
    for (case, draw), arms in sorted(pairs.items()):
        for arm in sorted(arms):
            c2 = _metric_of(arms[arm], "C2")
            if c2 is None or c2["value"] != 0:
                continue
            entry = out.setdefault(case, {"reasons": [], "basis": set(),
                                          "problems": set()})
            entry["reasons"].append("%s draw %s: C2 is 0" % (arm, draw))
            entry["basis"].add(c2.get("basis", ""))
            entry["problems"].update(c2.get("items") or [])
    for entry in out.values():
        entry["basis"] = sorted(b for b in entry["basis"] if b)
        entry["problems"] = sorted(entry["problems"])
    return out


def _gate_reasons(rec, arm, draw, criteria):
    values = _values(rec)
    return ["%s draw %s: %s is 0" % (arm, draw, g)
            for g in criteria["hard_gates"] if values.get(g) == 0]


def hard_gate_failures(pairs, criteria, skip=()):
    """{case: [reasons]} for every case not in `skip` where either arm's tree
    did not build or a hard gate is 0 in any draw."""
    out = {}
    for (case, draw), arms in sorted(pairs.items()):
        if case in skip:
            continue
        for arm in sorted(arms):
            rec = arms[arm]
            reasons = (["%s draw %s: tree %s" % (arm, draw, rec["tree"])]
                       if rec["tree"] != "ok" else [])
            reasons += _gate_reasons(rec, arm, draw, criteria)
            if reasons:
                out.setdefault(case, []).extend(reasons)
    return out


def gate_failures_by_arm(pairs, criteria, skip=()):
    """{arm: {"cases": n, "failures": [{"case", "reasons"}]}}: per arm, the
    cases not in `skip` where that arm scored a hard gate at 0 in a draw."""
    out = {}
    for arm in ("bare", "plugin"):
        by_case = {}
        for (case, draw), arms in sorted(pairs.items()):
            if case in skip:
                continue
            reasons = _gate_reasons(arms[arm], arm, draw, criteria)
            if reasons:
                by_case.setdefault(case, []).extend(reasons)
        out[arm] = {"cases": len(by_case),
                    "failures": [{"case": c, "reasons": by_case[c]}
                                 for c in sorted(by_case)]}
    return out


def _meets(kind, value):
    """Whether one draw meets its criterion; None when the kind has no such
    reading or the value was not computed."""
    if kind == "gate" and _number(value):
        return value == 1
    if kind == "share" and _number(value):
        return value == 1.0
    return None


def pass_k(cid, pairs, skip, criteria):
    """{arm: {...}} for a gate or share: the share of cases not in `skip` where
    every draw of that arm meets `cid`; None for any other kind."""
    kind = criteria["criteria"][cid]["kind"]
    if kind not in ("gate", "share"):
        return None
    out = {}
    for arm in ("bare", "plugin"):
        draws = {}
        for (case, _draw), arms in sorted(pairs.items()):
            if case not in skip:
                draws.setdefault(case, []).append(
                    _meets(kind, _values(arms[arm]).get(cid)))
        judged = dict((c, d) for c, d in draws.items() if None not in d)
        met = sorted(c for c, d in judged.items() if all(d))
        out[arm] = {"k": sorted(set(len(d) for d in judged.values())),
                    "cases": len(judged), "all_draws_meet": len(met),
                    "share": (_r(float(len(met)) / len(judged)) if judged
                              else None),
                    "left_out": len(draws) - len(judged)}
    return out


def bootstrap_interval(values, resamples, seed, confidence):
    """The percentile interval of the mean of `values` resampled with
    replacement `resamples` times from a generator seeded with `seed`."""
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / float(n)
                   for _ in range(resamples))
    tail = (1.0 - confidence) / 2.0
    lo = means[int(math.floor(tail * resamples))]
    hi = means[min(resamples - 1, int(math.ceil((1.0 - tail) * resamples)) - 1)]
    return lo, hi


def minimum_detectable(values, confidence, power):
    """The module docstring's MDD over per-case differences; None below two
    cases, where there is no spread to estimate."""
    if len(values) < 2:
        return None
    dist = statistics.NormalDist()
    z = dist.inv_cdf(1.0 - (1.0 - confidence) / 2.0) + dist.inv_cdf(power)
    return z * statistics.stdev(values) / math.sqrt(len(values))


def _reading(kind, interval):
    """What the interval says, for a kind where higher is better; a count,
    ratio or flag has no better direction and gets no reading."""
    if kind not in ("share", "gate"):
        return "no reading: a %s has no better direction" % (kind,)
    if interval is None:
        return "no interval"
    if interval[1] < 0:
        return "wholly below zero"
    if interval[0] > 0:
        return "wholly above zero"
    return "spans zero"


def _r(x):
    return None if x is None else round(x, 6)


def compare_criterion(cid, pairs, excluded, criteria, scope="the cases that "
                      "passed every hard gate"):
    """One criterion's comparison over the pairs whose case is not excluded;
    `scope` names which cases those are, for the basis."""
    t = criteria["thresholds"]
    by_case = {}
    skipped = 0
    for (case, _draw), arms in sorted(pairs.items()):
        if case in excluded:
            continue
        a, b = _values(arms["plugin"]).get(cid), _values(arms["bare"]).get(cid)
        if _number(a) and _number(b):
            by_case.setdefault(case, []).append(a - b)
        else:
            skipped += 1
    cases = dict((c, sum(d) / float(len(d))) for c, d in by_case.items())
    diffs = [cases[c] for c in sorted(cases)]
    kind = criteria["criteria"][cid]["kind"]
    row = {"metric": cid, "kind": kind,
           "cases": dict((c, _r(v)) for c, v in cases.items()),
           "n_cases": len(diffs),
           "pass_k": pass_k(cid, pairs, excluded, criteria),
           "basis": "%d case(s) compared, over %s; %d pair(s) left out because a "
                    "value was not computed" % (len(diffs), scope, skipped)}
    if not diffs:
        row.update({"mean": None, "interval": None, "mdd": None,
                    "reading": "no case compared"})
        return row
    interval = (bootstrap_interval(diffs, t["compare_bootstrap_resamples"],
                                   t["compare_bootstrap_seed"],
                                   t["compare_confidence"])
                if len(diffs) >= 2 else None)
    row.update({"mean": _r(sum(diffs) / len(diffs)),
                "interval": None if interval is None else [_r(interval[0]),
                                                           _r(interval[1])],
                "mdd": _r(minimum_detectable(diffs, t["compare_confidence"],
                                             t["compare_power"])),
                "reading": _reading(kind, interval)})
    return row


def _one_scorer(records):
    """Refuse records made by more than one scorer, naming each digest with
    the first record that carries it."""
    first = {}
    for rec in records:
        first.setdefault(rec.get("scorer"), "%s %s draw %s" % (
            rec["case"], rec["candidate"]["arm"], rec["candidate"]["draw"]))
    if len(first) > 1:
        raise _qcase.CaseError("scores from different scorers cannot be compared: "
                               + "; ".join("%s (first in %s)" % (d, first[d])
                                           for d in sorted(first, key=str)))


def compare(records, criteria):
    """The comparison record for a list of score records."""
    _one_scorer(records)
    pairs, unpaired = pair_scores(records)
    unadmitted = not_admitted(pairs)
    excluded = hard_gate_failures(pairs, criteria, skip=unadmitted)
    pooled_out = set(unadmitted) | set(excluded)
    unbuilt = set(case for (case, _draw), arms in pairs.items()
                  if any(rec["tree"] != "ok" for rec in arms.values()))
    families = set(criteria["compared_across_arms"])
    gates = set(criteria["hard_gates"])
    ids = [c for c in declared_order(criteria)
           if c[:1] in families and c != "C2"]
    t = criteria["thresholds"]
    rows = []
    for cid in ids:
        if cid in gates:
            rows.append(compare_criterion(cid, pairs, set(unadmitted) | unbuilt,
                                          criteria, "every admitted paired case "
                                          "whose trees built"))
        else:
            rows.append(compare_criterion(cid, pairs, pooled_out, criteria))
    return {"pairs": len(pairs), "unpaired": unpaired,
            "not_admitted": [dict(unadmitted[c], case=c)
                             for c in sorted(unadmitted)],
            "excluded": [{"case": c, "reasons": excluded[c]}
                         for c in sorted(excluded)],
            "hard_gate_failures": gate_failures_by_arm(pairs, criteria,
                                                       skip=unadmitted),
            "method": {"interval": "percentile bootstrap over cases",
                       "resamples": t["compare_bootstrap_resamples"],
                       "seed": t["compare_bootstrap_seed"],
                       "confidence": t["compare_confidence"],
                       "power": t["compare_power"]},
            "criteria": rows}


# --- control ------------------------------------------------------------------
def _within(got, want, tolerance):
    """Whether `got` counts as the recorded `want`: equal, or - with a band -
    both numbers and no further apart than `tolerance`."""
    if tolerance is None:
        return got == want
    return _number(got) and _number(want) and abs(got - want) <= tolerance


def control(path, criteria=None, here=None, log=None):
    """`(differences, entries)`: one line per criterion whose score differs
    from the value the control file records for it, outside its band when the
    entry records one."""
    base = os.path.dirname(os.path.abspath(path))
    with io.open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    out = []
    for entry in entries:
        case_dir = os.path.join(base, entry["case"])
        cand_dir = os.path.join(base, entry["candidate"])
        got = _values(score(case_dir, cand_dir, criteria, here, log))
        bands = entry.get("band", {})
        for cid in sorted(entry["expected"]):
            want = entry["expected"][cid]
            band = bands.get(cid)
            shown = "%r" % (want,) if band is None else "%r +/- %r" % (want, band)
            if cid not in got:
                out.append("%s / %s %s: expected %s, not scored"
                           % (entry["case"], entry["candidate"], cid, shown))
            elif not _within(got[cid], want, band):
                out.append("%s / %s %s: expected %s, got %r"
                           % (entry["case"], entry["candidate"], cid, shown,
                              got[cid]))
    return out, len(entries)


# --- admit --------------------------------------------------------------------
def admit(case_dir, criteria=None, here=None):
    """`(case id, problems)`: what `_q_correct.admit` says keeps the case out
    of the benchmark; an empty list admits it."""
    here = here or HERE
    criteria = criteria or _qcase.load_criteria(os.path.join(here, "criteria.json"))
    if not _module_present("_q_correct", here):
        raise _qcase.CaseError("no _q_correct.py in %s, so no admission can run"
                               % (here,))
    case = _qcase.load_case(case_dir)
    return case["id"], _load_module("_q_correct", here).admit(case, criteria)


# --- command line -------------------------------------------------------------
class UsageError(Exception):
    """A command line the usage text does not allow."""


def _take(rest, flag):
    """`(value, rest)`: the value after `flag` in `rest` and `rest` without
    the pair; value None when `flag` is absent. A flag with no value after it
    is a usage error."""
    if flag not in rest:
        return None, rest
    at = rest.index(flag)
    if at + 1 >= len(rest):
        raise UsageError("%s needs a value" % (flag,))
    return rest[at + 1], rest[:at] + rest[at + 2:]


def _score_main(rest, out, err):
    dest, rest = _take(rest, "--out")
    expected, rest = _take(rest, "--expect-scorer")
    if len(rest) != 2:
        err.write(USAGE)
        return 2
    if expected is not None:
        running = scorer_digest()
        if expected != running:
            err.write("quality.py score: this scorer's digest is %s, not the "
                      "expected %s: a batch's scores must all come from one "
                      "scorer, so nothing was scored\n" % (running, expected))
            return 2
    record = score(rest[0], rest[1], log=err)
    text = render(record)
    if dest:
        with io.open(dest, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        out.write(text)
    fault = case_fault(record)
    if fault:
        err.write("quality.py score: the case could not be built, so "
                  "nothing was scored: %s\n" % (fault,))
        return 2
    return 0


def _compare_main(rest, out, err):
    if not rest:
        err.write(USAGE)
        return 2
    records = []
    for path in rest:
        with io.open(path, encoding="utf-8") as fh:
            records.append(json.load(fh))
    out.write(render(compare(records, _qcase.load_criteria())))
    return 0


def _control_main(rest, out, err):
    if len(rest) != 1:
        err.write(USAGE)
        return 2
    differences, total = control(rest[0], log=err)
    for line in differences:
        out.write("DIFFERS %s\n" % (line,))
    out.write("control: %d entr%s scored, %d value(s) differ\n"
              % (total, "y" if total == 1 else "ies", len(differences)))
    return 1 if differences else 0


def _admit_main(rest, out, err):
    if len(rest) != 1:
        err.write(USAGE)
        return 2
    cid, problems = admit(rest[0])
    for line in problems:
        out.write("NOT ADMITTED %s\n" % (line,))
    out.write("admit: case %s %s\n" % (
        cid, "admitted" if not problems else
        "not admitted, %d problem(s)" % (len(problems),)))
    return 1 if problems else 0


_RUNNERS = {"score": _score_main, "compare": _compare_main,
            "control": _control_main, "admit": _admit_main}


def main(argv, out=None, err=None):
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    if not argv or argv[0] not in SUBCOMMANDS:
        err.write(USAGE)
        return 2
    sub, rest = argv[0], list(argv[1:])
    held = tempfile.tempdir
    try:
        if sub != "compare":
            tmp, rest = _take(rest, "--tmp")
            # Every tree a module builds is a `tempfile.mkdtemp()`, so pinning
            # the temp directory here puts all of them under the one checked.
            tempfile.tempdir = _qcase.scratch_parent(tmp)
        return _RUNNERS[sub](rest, out, err)
    except UsageError:
        err.write(USAGE)
        return 2
    except (_qcase.CaseError, OSError, ValueError, KeyError) as exc:
        err.write("quality.py %s: %s: %s\n" % (sub, type(exc).__name__, exc))
        return 2
    finally:
        tempfile.tempdir = held


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
