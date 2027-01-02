#!/usr/bin/env python3
"""
The cases for `tools/quality/quality.py` - the entry point that runs the
scorer modules, compares the arms and checks the control set.

THE MODULE TABLE IS EXERCISED WITH FAKE MODULES in a directory of the suite's
own: a module that returns its metrics out of order, one that is absent, and
ones that return a criterion they were not given, the wrong kind, or the same
criterion twice. That is how the ordering, the skip line and the refusals are
shown without depending on which real modules exist yet.

THE COMPARISON IS EXERCISED ON HAND-BUILT SCORE RECORDS, so the expected
differences, means and the minimum detectable difference are computed here
from the same numbers by a second route rather than read back off the code.

Exit codes (as a command): 0 selftest pass - 1 selftest fail - 2 usage error.
"""

import io
import json
import math
import os
import random
import statistics
import sys
import tempfile

import _harness                                    # sets sys.path for scripts/ + hooks/
from _output import safe_stdio                     # noqa: E402

QUALITY_DIR = os.path.join(_harness.TOOLS_DIR, "quality")
sys.path.insert(0, QUALITY_DIR)
import _qcase                                      # noqa: E402
import quality as M                                # noqa: E402

CRITERIA = _qcase.load_criteria()

# A fake scorer module: S4 before S1, to prove the output is put in table order,
# and the tree's own path in a basis, to prove it is scrubbed.
_FAKE_A = '''import _qcase


def score(case, candidate, tree, criteria):
    return [_qcase.metric("S4", 1.5, "ratio", "read %s/src/a.py" % tree),
            _qcase.metric("S1", 1, "gate", "scope read")]
'''
_FAKE_UNDECLARED = '''import _qcase


def score(case, candidate, tree, criteria):
    return [_qcase.metric("Z9", 1, "gate", "b")]
'''
_FAKE_WRONG_KIND = '''import _qcase


def score(case, candidate, tree, criteria):
    return [_qcase.metric("S1", 1, "share", "b")]
'''
# A fake module naming, in its basis, the directory its tree's scratch root
# was made under: the one the entry point pinned.
_FAKE_WHERE = '''import os

import _qcase


def score(case, candidate, tree, criteria):
    return [_qcase.metric("S1", 1, "gate", "made under %s" % os.path.realpath(
        os.path.dirname(os.path.dirname(tree))))]
'''
_FAKE_TWICE = '''import _qcase


def score(case, candidate, tree, criteria):
    return [_qcase.metric("S1", 1, "gate", "b"), _qcase.metric("S1", 1, "gate", "b")]
'''


def _write(path, text):
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _write_json(path, record):
    _write(path, json.dumps(record, indent=2, sort_keys=True))


def _fixture(root):
    """A repository, a case whose reference adds one line, a candidate that
    applies, and one that does not."""
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    _harness.git(repo, "init", "-q")
    _harness.git(repo, "config", "user.name", "fixture")
    _harness.git(repo, "config", "user.email", "fixture@invalid")
    _harness.git(repo, "config", "core.autocrlf", "false")
    _write(os.path.join(repo, "src", "a.py"), "A = 1\n")
    _harness.git(repo, "add", "-A")
    _harness.git(repo, "commit", "-q", "--no-verify", "-m", "base")
    base = _harness.git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "src", "a.py"), "A = 1\nb = 2\n")
    _harness.git(repo, "add", "-A")
    patch = _harness.git(repo, "diff", "--cached", "--binary", base)
    _harness.git(repo, "commit", "-q", "--no-verify", "-m", "ref")
    ref = _harness.git(repo, "rev-parse", "HEAD").strip()
    case = os.path.join(root, "case")
    _write_json(os.path.join(case, "case.json"),
                {"id": "c1", "repo": repo, "base": base, "task": "task.md",
                 "files": ["src/a.py"], "reference": {"commit": ref}})
    _write(os.path.join(case, "task.md"), "add b\n")
    out = {"case": case, "repo": repo}
    plan = ("diff --git a/docs/audit/phases/P1.json b/docs/audit/phases/P1.json\n"
            "new file mode 100644\n--- /dev/null\n"
            "+++ b/docs/audit/phases/P1.json\n@@ -0,0 +1 @@\n+{}\n")
    for name, text in (("good", patch),
                       ("stale", patch.replace("A = 1", "A = 7")),
                       ("empty", ""),
                       ("planonly", plan),
                       ("withplan", patch + plan)):
        d = os.path.join(root, "cand-" + name)
        _write(os.path.join(d, "candidate.patch"), text)
        _write_json(os.path.join(d, "candidate.json"),
                    {"case": "c1", "arm": "plugin", "draw": 1,
                     "patch": "candidate.patch"})
        out[name] = d
    return out


def _fake_dir(root, name, modules, files):
    """A scorer directory holding `criteria.json` with `modules` as its table
    and the fake module files `files`."""
    here = os.path.join(root, name)
    os.makedirs(here)
    crit = dict(CRITERIA)
    crit["modules"] = modules
    _write_json(os.path.join(here, "criteria.json"), crit)
    for mod, text in files.items():
        _write(os.path.join(here, mod + ".py"), text)
    return here


def _score_cases(check, root, fx):
    here = _fake_dir(root, "fake", [
        {"module": "_q_fake_a", "criteria": ["S1", "S4"]},
        {"module": "_q_fake_gone", "criteria": ["D2"]}], {"_q_fake_a": _FAKE_A})
    log = io.StringIO()
    rec = M.score(fx["case"], fx["good"], here=here, log=log)
    check("qy1 metrics come out in the table's order, not the module's",
          [m["metric"] for m in rec["metrics"]] == ["S1", "S4", "D2"],
          [m["metric"] for m in rec["metrics"]])
    check("qy2 an absent module is skipped with a line naming it, and each of "
          "its criteria is reported as not computed",
          log.getvalue().startswith("skipped: _q_fake_gone ")
          and rec["metrics"][2]["value"] is None
          and rec["metrics"][2]["basis"]
          == "not computed: module _q_fake_gone is not present",
          (log.getvalue(), rec["metrics"][2]))
    check("qy3 the scratch tree's path never reaches the output: it reads as "
          "the tree token", rec["metrics"][1]["basis"] == "read <tree>/src/a.py",
          rec["metrics"][1]["basis"])
    check("qy4 the record names the case, the arm and draw, the scorer digest "
          "and a tree that built",
          rec["case"] == "c1" and rec["candidate"] == {"arm": "plugin", "draw": 1}
          and rec["scorer"] == M.scorer_digest(here) and rec["tree"] == "ok",
          {k: rec[k] for k in ("case", "candidate", "scorer", "tree")})
    stale = M.score(fx["case"], fx["stale"], here=here, log=io.StringIO())
    check("qy5 a patch that does not apply is the record's tree, and every "
          "criterion of a present module is not computed rather than scored",
          stale["tree"].startswith("apply-failed: ")
          and [m["value"] for m in stale["metrics"]] == [None, None, None]
          and stale["metrics"][0]["basis"]
          == "not computed: the fresh tree could not be built: apply-failed",
          stale)

    for name, text, want in (("undeclared", _FAKE_UNDECLARED, "Z9"),
                             ("wrong_kind", _FAKE_WRONG_KIND, "'share'"),
                             ("twice", _FAKE_TWICE, "twice")):
        bad = _fake_dir(root, "fake-" + name,
                        [{"module": "_q_fake_x", "criteria": ["S1"]}],
                        {"_q_fake_x": text})
        ok, err = _harness.attempt(M.score, fx["case"], fx["good"], here=bad,
                                   log=io.StringIO())
        check("qy6-%s a module returning a metric the table cannot place is "
              "refused, loudly" % (name,),
              not ok and err.startswith("CaseError") and want in err, err)

    for name in ("empty", "planonly"):
        rec = M.score(fx["case"], fx[name], here=here, log=io.StringIO())
        check("qy5b-%s a patch that changes nothing is the base, scored like any "
              "other candidate - the tree is ok, not apply-failed" % (name,),
              rec["tree"] == "ok" and rec["metrics"][0]["value"] == 1, rec)
    rec = M.score(fx["case"], fx["withplan"], here=here, log=io.StringIO())
    check("qy5c the record names the bookkeeping files left out of the patch",
          rec["bookkeeping_left_out"] == ["docs/audit/phases/P1.json"]
          and rec["tree"] == "ok", rec)

    d1 = M.scorer_digest(here)
    _write(os.path.join(here, "README.md"), "not scorer code\n")
    d2 = M.scorer_digest(here)
    _write(os.path.join(here, "_q_fake_a.py"), _FAKE_A + "\n")
    d3 = M.scorer_digest(here)
    check("qy7 the scorer digest covers the .py files and criteria.json, not "
          "the documents beside them", d1 == d2 and d2 != d3, (d1, d2, d3))
    scripts = os.path.join(root, "scripts-copy")
    _write(os.path.join(scripts, "_a.py"), "A = 1\n")
    _write(os.path.join(scripts, "sub", "_b.py"), "B = 1\n")
    s1 = M.scorer_digest(here, scripts)
    _write(os.path.join(scripts, "sub", "_b.py"), "B = 2\n")
    s2 = M.scorer_digest(here, scripts)
    _write(os.path.join(scripts, "sub", "notes.md"), "n\n")
    s3 = M.scorer_digest(here, scripts)
    check("qy7b the digest also covers every .py under the scripts directory "
          "the trail module imports, subdirectories included, and its default "
          "is this checkout's plugins/audit/scripts",
          s1 != s2 and s2 == s3 and M._scripts_dir(M.HERE) == os.path.join(
              os.path.dirname(_harness.TOOLS_DIR), "plugins", "audit", "scripts"),
          (s1, s2, s3, M._scripts_dir(M.HERE)))

    real_a = M.render(M.score(fx["case"], fx["good"], log=io.StringIO()))
    real_b = M.render(M.score(fx["case"], fx["good"], log=io.StringIO()))
    check("qy8 the real scorer over the same case and candidate is "
          "byte-identical twice", real_a == real_b, real_a[:200])
    present = [e["module"] for e in CRITERIA["modules"]
               if os.path.isfile(os.path.join(QUALITY_DIR, e["module"] + ".py"))]
    check("qy9 the real table runs every present module: the output has a "
          "metric for every criterion the table names, in its order",
          [m["metric"] for m in json.loads(real_a)["metrics"]]
          == M.declared_order(CRITERIA) and "_q_static" in present, present)


def _rec(case, arm, draw, values, tree="ok", c2=None):
    """A score record; `c2` is the `(basis, items)` its C2 metric carries."""
    rec = {"case": case, "candidate": {"arm": arm, "draw": draw}, "tree": tree,
           "scorer": "x",
           "metrics": [{"metric": k, "value": v,
                        "kind": CRITERIA["criteria"][k]["kind"], "basis": "b",
                        "items": []} for k, v in sorted(values.items())]}
    for m in rec["metrics"]:
        if m["metric"] == "C2" and c2:
            m["basis"], m["items"] = c2[0], list(c2[1])
    return rec


def _compare_cases(check):
    records = [
        _rec("a", "plugin", 1, {"R3": 1.0, "S1": 1, "S4": 2.0, "K1": 1}),
        _rec("a", "bare", 1, {"R3": 0.5, "S1": 1, "S4": 1.0, "K1": 0}),
        _rec("a", "plugin", 2, {"R3": 1.0, "S1": 1, "S4": 1.0}),
        _rec("a", "bare", 2, {"R3": 1.0, "S1": 1, "S4": 1.0}),
        _rec("b", "plugin", 1, {"R3": 0.5, "S1": 1, "S4": None}),
        _rec("b", "bare", 1, {"R3": 1.0, "S1": 1, "S4": 1.0}),
        _rec("c", "plugin", 1, {"R3": 1.0, "S1": 1}),
        _rec("c", "bare", 1, {"R3": 0.0, "S1": 1}),
        _rec("d", "plugin", 1, {"R3": 1.0, "S1": 0}),
        _rec("d", "bare", 1, {"R3": 0.0, "S1": 1}),
        _rec("e", "plugin", 1, {"R3": 1.0, "S1": 1}, tree="apply-failed: x"),
        _rec("e", "bare", 1, {"R3": 0.0, "S1": 1}),
        _rec("f", "plugin", 1, {"R3": 1.0}),
    ]
    out = M.compare(records, CRITERIA)
    rows = dict((r["metric"], r) for r in out["criteria"])
    r3 = rows["R3"]
    want = {"a": 0.25, "b": -0.5, "c": 1.0}
    check("qy10 a case's difference is the mean of its draws' plugin minus bare",
          r3["cases"] == want, r3["cases"])
    check("qy11 the mean is over cases, not pairs", r3["mean"] == round(
        sum(want.values()) / 3.0, 6) and r3["n_cases"] == 3, r3)
    check("qy12 a hard gate at 0 and a tree that did not build each leave the "
          "case out, with the reason",
          out["excluded"] == [{"case": "d", "reasons": ["plugin draw 1: S1 is 0"]},
                              {"case": "e", "reasons": [
                                  "plugin draw 1: tree apply-failed: x"]}],
          out["excluded"])
    check("qy13 a case with one arm only is listed as unpaired",
          out["unpaired"] == ["f draw 1: only plugin"] and out["pairs"] == 6, out)
    diffs = [want[c] for c in sorted(want)]
    dist = statistics.NormalDist()
    mdd = ((dist.inv_cdf(0.975) + dist.inv_cdf(0.8)) * statistics.stdev(diffs)
           / math.sqrt(3))
    check("qy14 the minimum detectable difference is the docstring's formula "
          "over the per-case differences", r3["mdd"] == round(mdd, 6),
          (r3["mdd"], mdd))
    again = M.compare(records, CRITERIA)
    check("qy15 the interval is seeded: the same scores give the same interval, "
          "and it holds the mean", again == out and r3["interval"][0]
          <= r3["mean"] <= r3["interval"][1], r3["interval"])
    check("qy16 a pair with a value not computed is left out of that criterion "
          "and counted in its basis", rows["S4"]["cases"] == {"a": 0.5}
          and "2 pair(s) left out" in rows["S4"]["basis"], rows["S4"])
    check("qy17 one case has no spread: no interval and no detectable "
          "difference, said rather than filled",
          rows["S4"]["interval"] is None and rows["S4"]["mdd"] is None
          and rows["S4"]["reading"] == "no reading: a ratio has no better "
                                       "direction", rows["S4"])
    check("qy18 only the families compared across arms are compared: no trail "
          "criterion appears", "K1" not in rows and set(r[:1] for r in rows)
          <= set(CRITERIA["compared_across_arms"]), sorted(rows))
    check("qy19 an interval spanning zero reads so for a share",
          r3["reading"] == "spans zero", r3["reading"])
    up = M.compare([_rec(c, arm, 1, {"R3": v}) for c, (p, b) in
                    (("a", (1.0, 0.0)), ("b", (1.0, 0.5)), ("c", (0.75, 0.5)))
                    for arm, v in (("plugin", p), ("bare", b))], CRITERIA)
    check("qy20 every case better: the interval lies wholly above zero",
          dict((r["metric"], r) for r in up["criteria"])["R3"]["reading"]
          == "wholly above zero", up["criteria"])
    spread = [0.9, -0.3, 0.45, 0.1, -0.7, 0.2, 0.65, -0.15]
    many = [_rec("k%d" % i, arm, 1, {"R3": v})
            for i, d in enumerate(spread)
            for arm, v in (("plugin", 0.5 + d / 2.0), ("bare", 0.5 - d / 2.0))]
    row = dict((r["metric"], r) for r in M.compare(many, CRITERIA)["criteria"])["R3"]
    t = CRITERIA["thresholds"]
    rng = random.Random(t["compare_bootstrap_seed"])
    vals = [row["cases"]["k%d" % i] for i in range(len(spread))]
    means = sorted(sum(vals[rng.randrange(len(vals))] for _ in vals) / len(vals)
                   for _ in range(t["compare_bootstrap_resamples"]))
    tail = (1.0 - t["compare_confidence"]) / 2.0
    lo = means[int(math.floor(tail * len(means)))]
    hi = means[int(math.ceil((1.0 - tail) * len(means))) - 1]
    # Recomputed here from the seed criteria.json names: an unseeded generator,
    # or a seed read from anywhere else, gives another interval over values
    # this spread out.
    check("qy15b the interval is the percentile bootstrap drawn from the seed "
          "criteria.json names", row["interval"] == [round(lo, 6), round(hi, 6)],
          (row["interval"], lo, hi))
    ok, err = _harness.attempt(M.compare, records + [records[0]], CRITERIA)
    check("qy21 two scores for one case, arm and draw are refused", not ok
          and "two scores" in err, err)
    _gate_and_admission_cases(check, out, rows)
    other = dict(records[1], scorer="y")
    ok, err = _harness.attempt(M.compare, [records[0], other], CRITERIA)
    check("qy32 scores from two scorers are refused, naming both digests", not ok
          and err.startswith("CaseError") and "x (first in a plugin draw 1)" in err
          and "y (first in a bare draw 1)" in err, err)


def _gate_and_admission_cases(check, out, rows):
    """Over `_compare_cases`' records: case d has the plugin arm at S1 0."""
    check("qy28 a hard gate is compared over every admitted paired case, its "
          "failures included, while the other rows leave that case out",
          rows["S1"]["cases"] == {"a": 0.0, "b": 0.0, "c": 0.0, "d": -1.0}
          and "d" not in rows["R3"]["cases"]
          and "every admitted paired case" in rows["S1"]["basis"], rows["S1"])
    check("qy29 the hard-gate failures are counted per arm, with the cases",
          out["hard_gate_failures"] == {
              "bare": {"cases": 0, "failures": []},
              "plugin": {"cases": 1, "failures": [
                  {"case": "d", "reasons": ["plugin draw 1: S1 is 0"]}]}},
          out["hard_gate_failures"])
    records = [
        _rec("a", "plugin", 1, {"C2": 1, "R3": 1.0, "S1": 1}),
        _rec("a", "bare", 1, {"C2": 1, "R3": 0.5, "S1": 1}),
        _rec("n", "plugin", 1, {"C2": 0, "R3": 1.0, "S1": 0},
             c2=("admission: hidden on the base: red", ["the case seeds no mutants"])),
        _rec("n", "bare", 1, {"C2": 0, "R3": 0.0, "S1": 1},
             c2=("admission: hidden on the base: red", ["the case seeds no mutants"])),
    ]
    got = M.compare(records, CRITERIA)
    byid = dict((r["metric"], r) for r in got["criteria"])
    check("qy30 a case scored C2 0 is not admitted: listed with the basis and "
          "problems its C2 records carry, each once, left out of every row "
          "including the hard gates, and C2 is no row of its own",
          got["not_admitted"] == [{"case": "n", "reasons": [
              "bare draw 1: C2 is 0", "plugin draw 1: C2 is 0"],
              "basis": ["admission: hidden on the base: red"],
              "problems": ["the case seeds no mutants"]}]
          and got["excluded"] == [] and "C2" not in byid
          and byid["S1"]["cases"] == {"a": 0.0} and byid["R3"]["cases"]
          == {"a": 0.5} and got["hard_gate_failures"]["plugin"]["cases"] == 0,
          got)
    draws = [
        _rec("a", "plugin", 1, {"R3": 1.0, "S1": 1, "S4": 1.0}),
        _rec("a", "bare", 1, {"R3": 1.0, "S1": 1, "S4": 1.0}),
        _rec("a", "plugin", 2, {"R3": 1.0, "S1": 1, "S4": 1.0}),
        _rec("a", "bare", 2, {"R3": 0.5, "S1": 1, "S4": 1.0}),
        _rec("b", "plugin", 1, {"R3": 1.0, "S1": 1}),
        _rec("b", "bare", 1, {"R3": 1.0, "S1": 1}),
        _rec("b", "plugin", 2, {"R3": 0.75, "S1": 1}),
        _rec("b", "bare", 2, {"R3": None, "S1": 1}),
    ]
    rows2 = dict((r["metric"], r) for r in M.compare(draws, CRITERIA)["criteria"])
    check("qy31 pass^k: the share of cases where every draw meets the criterion, "
          "per arm, with k; a case with a draw not computed is left out and "
          "counted; a ratio gets none",
          rows2["R3"]["pass_k"] == {
              "bare": {"cases": 1, "k": [2], "all_draws_meet": 0, "share": 0.0,
                       "left_out": 1},
              "plugin": {"cases": 2, "k": [2], "all_draws_meet": 1, "share": 0.5,
                         "left_out": 0}}
          and rows2["S1"]["pass_k"]["bare"]["share"] == 1.0
          and rows2["S4"]["pass_k"] is None, rows2["R3"]["pass_k"])


def _cli_cases(check, root, fx):
    out_file = os.path.join(root, "score.json")
    out, err = io.StringIO(), io.StringIO()
    rc = M.main(["score", fx["case"], fx["good"], "--out", out_file], out, err)
    with open(out_file, encoding="utf-8") as fh:
        written = fh.read()
    check("qy22 score --out writes the record to the file and nothing to stdout",
          rc == 0 and out.getvalue() == "" and json.loads(written)["case"] == "c1",
          (rc, out.getvalue(), err.getvalue()))
    for argv in ([], ["nope"], ["score", fx["case"]], ["score", "a", "b", "--out"],
                 ["score", "a", "b", "--tmp"], ["score", "a", "b", "--expect-scorer"],
                 ["compare"], ["control"], ["admit"], ["admit", "a", "b"]):
        rc = M.main(argv, io.StringIO(), io.StringIO())
        check("qy23 %r is a usage error, exit 2" % (argv,), rc == 2, rc)
    err = io.StringIO()
    rc = M.main(["score", fx["case"], os.path.join(root, "nowhere")],
                io.StringIO(), err)
    check("qy24 a candidate that cannot be read is exit 2, named on stderr",
          rc == 2 and "quality.py score:" in err.getvalue(), err.getvalue())
    err = io.StringIO()
    rc = M.main(["score", fx["case"], fx["stale"]], io.StringIO(), err)
    check("qy24b a patch that does not apply is the candidate's result: exit 0",
          rc == 0, (rc, err.getvalue()))
    broken = os.path.join(root, "case-broken")
    with open(os.path.join(fx["case"], "case.json"), encoding="utf-8") as fh:
        record = json.load(fh)
    record["base"] = "0" * 40
    _write_json(os.path.join(broken, "case.json"), record)
    _write(os.path.join(broken, "task.md"), "add b\n")
    out, err = io.StringIO(), io.StringIO()
    rc = M.main(["score", broken, fx["good"]], out, err)
    got = json.loads(out.getvalue()) if out.getvalue() else {}
    bases = set(m["basis"] for m in got.get("metrics", []))
    check("qy24c a case whose base cannot be checked out is exit 2 naming the "
          "checkout, and every metric's basis says which step failed",
          rc == 2 and "could not be built" in err.getvalue()
          and got.get("tree", "").startswith("checkout-failed")
          and bases == set(["not computed: the fresh tree could not be built: "
                            "checkout-failed"]),
          (rc, err.getvalue(), sorted(bases)))

    control = os.path.join(root, "control.json")
    got = json.loads(written)
    values = dict((m["metric"], m["value"]) for m in got["metrics"])
    entry = {"case": os.path.relpath(fx["case"], root),
             "candidate": os.path.relpath(fx["good"], root),
             "expected": {"S1": values["S1"], "S4": values["S4"]}}
    _write_json(control, [entry])
    out = io.StringIO()
    rc = M.main(["control", control], out, io.StringIO())
    check("qy25 a control set whose recorded values hold exits 0",
          rc == 0 and out.getvalue() == "control: 1 entry scored, 0 value(s) "
                                        "differ\n", out.getvalue())
    entry["expected"] = {"S1": 0, "S4": values["S4"], "Z9": 1}
    _write_json(control, [entry])
    out = io.StringIO()
    rc = M.main(["control", control], out, io.StringIO())
    lines = out.getvalue().splitlines()
    check("qy26 a moved canary exits 1 naming every differing criterion, and "
          "one the scorer no longer reports",
          rc == 1 and lines == [
              "DIFFERS case / cand-good S1: expected 0, got 1",
              "DIFFERS case / cand-good Z9: expected 1, not scored",
              "control: 1 entry scored, 2 value(s) differ"], lines)
    rc = M.main(["compare", out_file, out_file], io.StringIO(), io.StringIO())
    check("qy27 compare over the same score twice is refused as a duplicate, "
          "exit 2", rc == 2, rc)
    other = dict(got, scorer="0" * 64, candidate={"arm": "bare", "draw": 1})
    other_file = os.path.join(root, "score-other.json")
    _write_json(other_file, other)
    err = io.StringIO()
    rc = M.main(["compare", out_file, other_file], io.StringIO(), err)
    check("qy32b compare over scores from two scorers exits 2 naming both digests",
          rc == 2 and got["scorer"] in err.getvalue() and "0" * 64
          in err.getvalue(), (rc, err.getvalue()))

    entry["expected"] = {"S4": values["S4"] + 0.05}
    entry["band"] = {"S4": 0.1}
    _write_json(control, [entry])
    out = io.StringIO()
    rc = M.main(["control", control], out, io.StringIO())
    inside = (rc, out.getvalue())
    entry["expected"] = {"S4": values["S4"] + 0.5}
    _write_json(control, [entry])
    out = io.StringIO()
    rc = M.main(["control", control], out, io.StringIO())
    check("qy33 a value inside its recorded band is no difference; one outside "
          "it DIFFERS, the band printed beside the expected value",
          inside == (0, "control: 1 entry scored, 0 value(s) differ\n")
          and rc == 1 and out.getvalue().splitlines()[0]
          == "DIFFERS case / cand-good S4: expected %r +/- 0.1, got %r"
          % (values["S4"] + 0.5, values["S4"]), (inside, out.getvalue()))


def _pin_cases(check, root, fx):
    running = M.scorer_digest()
    out, err = io.StringIO(), io.StringIO()
    rc = M.main(["score", fx["case"], fx["good"], "--expect-scorer", "0" * 64],
                out, err)
    check("qy34 score --expect-scorer naming another digest refuses, exit 2, "
          "before scoring: nothing on stdout, both digests on stderr",
          rc == 2 and out.getvalue() == "" and running in err.getvalue()
          and "0" * 64 in err.getvalue(), (rc, err.getvalue()))
    out = io.StringIO()
    rc = M.main(["score", fx["case"], fx["good"], "--expect-scorer", running],
                out, io.StringIO())
    check("qy34b ...and naming this scorer's own digest scores as usual, the "
          "record carrying that digest",
          rc == 0 and json.loads(out.getvalue())["scorer"] == running, rc)


def _tmp_cases(check, root, fx):
    project = os.path.join(root, "a-checkout")
    inside = os.path.join(project, "tmp")
    os.makedirs(os.path.join(project, ".git"))
    os.makedirs(inside)
    held = tempfile.tempdir
    for sub in (["score", fx["case"], fx["good"]], ["admit", fx["case"]],
                ["control", os.path.join(root, "control.json")]):
        out, err = io.StringIO(), io.StringIO()
        rc = M.main(sub + ["--tmp", inside], out, err)
        check("qy35-%s a --tmp under a .git refuses, exit 2, naming the .git, "
              "and makes nothing there" % (sub[0],),
              rc == 2 and os.path.join(os.path.realpath(project), ".git")
              in err.getvalue() and os.listdir(inside) == []
              and tempfile.tempdir is held, (rc, err.getvalue(),
                                             os.listdir(inside)))
    clean = os.path.join(root, "clean-tmp")
    os.makedirs(clean)
    here = _fake_dir(root, "fake-where", [{"module": "_q_fake_where",
                                           "criteria": ["S1"]}],
                     {"_q_fake_where": _FAKE_WHERE})
    real_here = M.HERE
    M.HERE = here
    try:
        out = io.StringIO()
        rc = M.main(["score", fx["case"], fx["good"], "--tmp", clean], out,
                    io.StringIO())
    finally:
        M.HERE = real_here
    basis = json.loads(out.getvalue())["metrics"][0]["basis"] if rc == 0 else ""
    check("qy35b a --tmp with no project above it is where the tree is built, "
          "and the temp directory is put back after the command",
          rc == 0 and basis == "made under %s" % (os.path.realpath(clean),)
          and os.listdir(clean) == [] and tempfile.tempdir is held,
          (rc, basis, os.listdir(clean)))


def _admit_cases(check, root, fx):
    out = io.StringIO()
    rc = M.main(["admit", fx["case"]], out, io.StringIO())
    check("qy37 admit prints each problem that keeps a case out and exits 1",
          rc == 1 and out.getvalue().splitlines() == [
              "NOT ADMITTED the case names no hidden tests",
              "admit: case c1 not admitted, 1 problem(s)"], out.getvalue())
    repo = fx["repo"]
    ref = _harness.git(repo, "rev-parse", "HEAD").strip()
    _write(os.path.join(repo, "src", "a.py"), "A = 1\nb = 3\n")
    mutant = _harness.git(repo, "diff", "--binary")
    _harness.git(repo, "checkout", "-q", "--", "src/a.py")
    admitted = os.path.join(root, "case-admitted")
    with open(os.path.join(fx["case"], "case.json"), encoding="utf-8") as fh:
        record = json.load(fh)
    record["reference"] = {"commit": ref}
    record["hidden"] = {"files": [], "command": '"%s" -c "import sys; sys.exit('
                        "0 if open('src/a.py').read().endswith('b = 2\\n') "
                        'else 1)"' % (sys.executable,)}
    record["mutants"] = [{"id": "off-by-one", "kind": "variant",
                          "patch": "mutant.patch"}]
    _write_json(os.path.join(admitted, "case.json"), record)
    _write(os.path.join(admitted, "task.md"), "add b\n")
    _write(os.path.join(admitted, "mutant.patch"), mutant)
    out, err = io.StringIO(), io.StringIO()
    rc = M.main(["admit", admitted], out, err)
    check("qy37b a case red at the base, green on the reference and killing its "
          "mutant is admitted, exit 0", rc == 0
          and out.getvalue() == "admit: case c1 admitted\n",
          (rc, out.getvalue(), err.getvalue()))


def _cases(check):
    root = _harness.fixture_root("q-entry-")
    fx = _fixture(root)
    _harness.stage(check, "qy1 score", lambda c: _score_cases(c, root, fx))
    _harness.stage(check, "qy10 compare", _compare_cases)
    _harness.stage(check, "qy22 command line", lambda c: _cli_cases(c, root, fx))
    _harness.stage(check, "qy34 scorer pin", lambda c: _pin_cases(c, root, fx))
    _harness.stage(check, "qy35 scratch directory", lambda c: _tmp_cases(c, root, fx))
    _harness.stage(check, "qy37 admit", lambda c: _admit_cases(c, root, fx))
    _harness.remove_tree(os.path.join(root, "fake"))


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_quality.py --selftest\n")
    raise SystemExit(2)
