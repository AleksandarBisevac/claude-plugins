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
import shutil
import statistics
import sys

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
    for name, text in (("good", patch),
                       ("stale", patch.replace("A = 1", "A = 7"))):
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

    d1 = M.scorer_digest(here)
    _write(os.path.join(here, "README.md"), "not scorer code\n")
    d2 = M.scorer_digest(here)
    _write(os.path.join(here, "_q_fake_a.py"), _FAKE_A + "\n")
    d3 = M.scorer_digest(here)
    check("qy7 the scorer digest covers the .py files and criteria.json, not "
          "the documents beside them", d1 == d2 and d2 != d3, (d1, d2, d3))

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


def _rec(case, arm, draw, values, tree="ok"):
    return {"case": case, "candidate": {"arm": arm, "draw": draw}, "tree": tree,
            "scorer": "x",
            "metrics": [{"metric": k, "value": v,
                         "kind": CRITERIA["criteria"][k]["kind"], "basis": "b",
                         "items": []} for k, v in sorted(values.items())]}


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
                 ["compare"], ["control"]):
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


def _cases(check):
    root = _harness.fixture_root("q-entry-")
    fx = _fixture(root)
    _harness.stage(check, "qy1 score", lambda c: _score_cases(c, root, fx))
    _harness.stage(check, "qy10 compare", _compare_cases)
    _harness.stage(check, "qy22 command line", lambda c: _cli_cases(c, root, fx))
    shutil.rmtree(os.path.join(root, "fake"), ignore_errors=True)


def _selftest():
    return _harness.run(_cases)


if __name__ == "__main__":
    safe_stdio()
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(_selftest())
    sys.stderr.write("usage: test_quality.py --selftest\n")
    raise SystemExit(2)
