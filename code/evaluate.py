"""Score an output CSV against the worked samples (dataset/sample_output.csv), by case_id.

Headline (my decision, S05): DECISION EXACT on dev = allocations and unallocated budget
both exactly right. Everything else is a diagnostic that explains a headline miss.

Usage (from the repo root):
    .venv/bin/python code/evaluate.py --output scratch/dev_run.csv          # dev only
    .venv/bin/python code/evaluate.py --output X.csv --split all --show-fails
The holdout split is printed only when asked (--split holdout|all), so it is looked at
once, after dev is frozen (plan.md §5, B8).
"""
import argparse
import csv
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))

# plan.md §5. The one place the split lives.
SPLIT = {
    "dev": ("case_01", "case_02", "case_03", "case_04", "case_05", "case_06", "case_07",
            "case_09", "case_10", "case_11", "case_12", "case_13", "case_15", "case_17",
            "case_18", "case_19", "case_20", "case_22", "case_23", "case_24", "case_25",
            "case_26", "case_28", "case_30", "case_31", "case_33", "case_34", "case_636"),
    "holdout": ("case_08", "case_14", "case_16", "case_21", "case_27", "case_29", "case_32",
                "case_35", "case_637"),
}

USD_TOL = 0.005    # half a cent, same as validate.py
VALUE_TOL = 0.01   # samples round metric values to 2 decimals
JSON_COLUMNS = ("allocations_json", "decision_metrics_json", "comparisons_json",
                "evidence_refs_json")
FITS_KEYS = ("fits_budget", "fits_deadline")


# ---------- small helpers ----------

def _num_eq(a, b, tol):
    """null and 0 are different: a pending result written as 0 is wrong (plan.md §1)."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def _parse_row(row):
    # type: (Optional[Dict]) -> Tuple[Optional[Dict], Optional[str]]
    """Parse the JSON cells and the unallocated number. Returns (parsed, error)."""
    if row is None:
        return None, "missing row"
    parsed = {}
    for col in JSON_COLUMNS:
        try:
            value = json.loads(row.get(col) or "")
        except ValueError:
            return None, "%s: invalid JSON" % col
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            return None, "%s: not an array of objects" % col
        parsed[col] = value
    try:
        parsed["unallocated"] = float(row.get("unallocated_budget_usd"))
    except (TypeError, ValueError):
        return None, "unallocated_budget_usd: not a number"
    return parsed, None


def _key(item):
    scope = item.get("scope") if isinstance(item.get("scope"), dict) else {}
    return (item.get("ad_variant_id"), scope.get("scope_id"))


def _alloc_map(items):
    # type: (List[Dict]) -> Tuple[Dict, bool]
    """(ad, scope) -> USD. Second value is True when a pair appears twice."""
    out, dup = {}, False
    for item in items:
        k = _key(item)
        dup = dup or k in out
        out[k] = out.get(k, 0.0) + float(item.get("allocation_usd") or 0)
    return out, dup


def _comparison_keys(items):
    """Analyzed -> its comparison_id; proposed -> ('proposed', n), n-th proposed in order."""
    keyed, n = {}, 0
    for item in items:
        if item.get("status") == "proposed":
            n += 1
            keyed[("proposed", n)] = item
        else:
            keyed[("analyzed", item.get("comparison_id"))] = item
    return keyed


def _comparison_match(exp, act):
    if act is None or act.get("status") != exp.get("status"):
        return False
    if exp.get("status") == "analyzed" and sorted(act.get("arms") or []) != sorted(exp.get("arms") or []):
        return False
    return all(act.get(k) == exp.get(k) for k in FITS_KEYS if k in exp)


# ---------- the function to trace ----------

def score_case(expected_row, actual_row):
    # type: (Dict, Optional[Dict]) -> Dict
    """Compare one case. Returns the per-case result that summarize() adds up.

    A missing or unparsable actual row scores 0 on everything (never crashes the run).
    """
    exp, _ = _parse_row(expected_row)
    act, error = _parse_row(actual_row)
    if exp is None:
        raise ValueError("expected row for %s does not parse" % expected_row.get("case_id"))
    if act is None:
        act = {c: [] for c in JSON_COLUMNS}
        act["unallocated"] = None

    # 1. allocations: (ad, scope) -> USD, order-free, 75 == 75.0
    e_map, _ = _alloc_map(exp["allocations_json"])
    a_map, a_dup = _alloc_map(act["allocations_json"])
    alloc_exact = (error is None and not a_dup and set(e_map) == set(a_map)
                   and all(_num_eq(e_map[k], a_map[k], USD_TOL) for k in e_map))
    unalloc_exact = error is None and _num_eq(exp["unallocated"], act["unallocated"], USD_TOL)
    pairs_tp = len(set(e_map) & set(a_map))

    # 2. decision metrics, joined on (ad, scope); a missing row fails every field
    a_rows = {_key(r): r for r in act["decision_metrics_json"]}
    fields = {"primary_status": 0, "primary_value": 0, "secondary_status": 0,
              "secondary_value": 0, "meets_limit": 0}
    for e in exp["decision_metrics_json"]:
        a = a_rows.get(_key(e))
        if a is None:
            continue
        ep, ap = e.get("primary") or {}, a.get("primary") or {}
        es, as_ = e.get("secondary") or {}, a.get("secondary") or {}
        fields["primary_status"] += ep.get("status") == ap.get("status")
        fields["primary_value"] += _num_eq(ep.get("value"), ap.get("value"), VALUE_TOL)
        fields["secondary_status"] += es.get("status") == as_.get("status")
        fields["secondary_value"] += _num_eq(es.get("value"), as_.get("value"), VALUE_TOL)
        # meets_limit: true/false/null must match exactly (null is not false)
        fields["meets_limit"] += ("meets_limit" in as_) and es.get("meets_limit") is as_.get("meets_limit")

    # 3. comparisons: ID, status, arms (analyzed) and fits fields
    e_cmp = _comparison_keys(exp["comparisons_json"])
    a_cmp = _comparison_keys(act["comparisons_json"])
    cmp_ok = sum(_comparison_match(e, a_cmp.get(k)) for k, e in e_cmp.items())

    # 4. evidence-ref recall over source_ids
    e_ids = {r.get("source_id") for r in exp["evidence_refs_json"]}
    a_ids = {r.get("source_id") for r in act["evidence_refs_json"]}

    return {
        "case_id": expected_row["case_id"],
        "error": error,
        "decision_exact": alloc_exact and unalloc_exact,   # the headline
        "alloc_exact": alloc_exact,
        "unalloc_exact": unalloc_exact,
        "pairs": (pairs_tp, len(a_map), len(e_map)),       # (true pos, predicted, expected)
        "metric_fields": fields,
        "metric_rows": len(exp["decision_metrics_json"]),
        "comparisons": (cmp_ok, len(e_cmp), len(a_cmp)),
        "evidence": (len(e_ids & a_ids), len(e_ids)),
        "diff": None if alloc_exact and unalloc_exact else {
            "expected": sorted(e_map.items()), "actual": sorted(a_map.items()),
            "unallocated": (exp["unallocated"], act["unallocated"])},
    }


# ---------- adding up ----------

def _pct(num, den):
    return None if den == 0 else 100.0 * num / den


def summarize(results):
    # type: (List[Dict]) -> Dict[str, Tuple[int, int]]
    """Metric name -> (numerator, denominator)."""
    s = {}

    def add(name, num, den):
        n0, d0 = s.get(name, (0, 0))
        s[name] = (n0 + num, d0 + den)

    for r in results:
        add("decision_exact", int(r["decision_exact"]), 1)
        add("alloc_exact", int(r["alloc_exact"]), 1)
        add("unalloc_exact", int(r["unalloc_exact"]), 1)
        tp, pred, want = r["pairs"]
        add("alloc_pair_precision", tp, pred)
        add("alloc_pair_recall", tp, want)
        for name, ok in r["metric_fields"].items():
            add("metric_" + name, ok, r["metric_rows"])
        ok, want_c, _ = r["comparisons"]
        add("comparisons", ok, want_c)
        hit, want_e = r["evidence"]
        add("evidence_recall", hit, want_e)
    return s


def read_csv(path):
    # type: (str) -> Dict[str, Dict]
    with open(path, newline="", encoding="utf-8") as fh:
        return {row["case_id"]: row for row in csv.DictReader(fh)}


def score_file(output_path, expected_path, split_names, cases=None):
    """cases: optional subset of case IDs inside the split (e.g. the 5 B7 dev cases)."""
    expected, actual = read_csv(expected_path), read_csv(output_path)
    all_split = set(SPLIT["dev"]) | set(SPLIT["holdout"])
    if all_split != set(expected):
        raise ValueError("SPLIT does not cover the samples exactly: %s"
                         % sorted(all_split ^ set(expected)))
    out = {}
    for name in split_names:
        out[name] = [score_case(expected[c], actual.get(c)) for c in SPLIT[name]
                     if cases is None or c in cases]
    return out


def report(scored, show_fails):
    lines = []
    for name, results in scored.items():
        s = summarize(results)
        lines.append("== %s (%d cases) ==" % (name, len(results)))
        for metric, (num, den) in s.items():
            pct = _pct(num, den)
            mark = "  <- HEADLINE" if metric == "decision_exact" else ""
            lines.append("  %-26s %7s  (%d/%d)%s" % (
                metric, "n/a" if pct is None else "%.1f%%" % pct, num, den, mark))
        if show_fails:
            for r in results:
                if r["decision_exact"]:
                    continue
                d = r["diff"]
                lines.append("  FAIL %s%s" % (r["case_id"], " (%s)" % r["error"] if r["error"] else ""))
                lines.append("    expected %s unalloc %s" % (d["expected"], d["unallocated"][0]))
                lines.append("    actual   %s unalloc %s" % (d["actual"], d["unallocated"][1]))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Score an output CSV against the samples.")
    parser.add_argument("--output", required=True, help="output CSV to score")
    parser.add_argument("--expected", default=os.path.join(ROOT, "dataset", "sample_output.csv"))
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    parser.add_argument("--cases", default="",
                        help="comma-separated subset of the split's case IDs (default: all)")
    parser.add_argument("--show-fails", action="store_true",
                        help="print the allocation diff of each case that misses the headline")
    args = parser.parse_args(argv)
    for path in (args.output, args.expected):
        if not os.path.isfile(path):
            print("error: file not found: %s" % path, file=sys.stderr)
            return 2
    names = ("dev", "holdout") if args.split == "all" else (args.split,)
    cases = set(c.strip() for c in args.cases.split(",") if c.strip()) or None
    print(report(score_file(args.output, args.expected, names, cases), args.show_fails))
    return 0


if __name__ == "__main__":
    sys.exit(main())
