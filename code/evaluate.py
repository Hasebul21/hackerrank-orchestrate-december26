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
import collections
import csv
import json
import os
import re
import sqlite3
import sys
from fractions import Fraction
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


# ======================================================================================
# B8 review of every scored case (no answer key). Decision D15 (S11): FAIL only for a
# broken hard rule; fallback, verifier retries and soft findings are WARN.
#
# The review opens the kickoff sqlite files itself and runs its own queries. It never
# calls data.py, metrics.py, allocate.py or tools.py, so a bug there cannot hide itself.
# ======================================================================================

FAIL, WARN, OK = "fail", "warn", "ok"
DBS = ("case_scopes", "ad_limits", "delivery_report", "outcome_reports", "secondary_reports",
       "ab_tests", "video_segment_metrics", "ads")
CITED_ID = re.compile(r"\b(?:case|campaign|scope|ad|delivery|outcome-report|secondary-report|ad-limit|"
                      r"ab-test|video-segment)_\d+\b")
DELIVERY_IN_TEXT = re.compile(r"\bdelivery_\d+\b")
CHANGE_WORDS = re.compile(r"\b(?:would|could|might|can)\s+change\b|\brevisit\b|\bswitch only if\b|"
                          r"\bfund it only if\b|\bonce\b.{0,80}\b(?:settles?|lands?|arrives?|reports?)\b",
                          re.I)


class Raw(object):
    """Read-only, case-scoped view of the kickoff records, with the evaluator's own SQL."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self._c = {}
        for name in DBS:
            conn = sqlite3.connect("file:%s?mode=ro" % os.path.join(self.root, name + ".sqlite"),
                                   uri=True)
            conn.row_factory = sqlite3.Row
            self._c[name] = conn

    def close(self):
        for c in self._c.values():
            c.close()

    def q(self, db, sql, params=()):
        return [dict(r) for r in self._c[db].execute(sql, tuple(params)).fetchall()]

    def _in(self, db, sql, ids):
        ids = sorted(set(ids))
        if not ids:
            return []
        return self.q(db, sql % ",".join("?" * len(ids)), ids)

    def case(self, req):
        """Everything the case may see, and everything it may not see yet."""
        cid, as_of = req["case_id"], req["as_of"]
        scopes = {s["scope_id"]: s for s in self.q("case_scopes",
                                                   "SELECT * FROM case_scopes WHERE case_id = ?", [cid])}
        ads = {a["ad_id"]: a for a in self.q("ads", "SELECT ad_id, ad_source, ad_copy, cta, media_path "
                                                    "FROM ads WHERE campaign_id = ?", [req["campaign_id"]])}
        own = self._in("delivery_report", "SELECT * FROM delivery_report WHERE scope_id IN (%s)",
                       scopes)
        peer = self._in("delivery_report", "SELECT * FROM delivery_report WHERE ad_id IN (%s)",
                        [a for a, x in ads.items() if x["ad_source"] == "peer"])
        named = self._in("delivery_report", "SELECT * FROM delivery_report WHERE delivery_id IN (%s)",
                         DELIVERY_IN_TEXT.findall(req.get("question") or ""))
        deliveries = {d["delivery_id"]: d for d in own + peer + named}
        other_scopes = {d["scope_id"] for d in deliveries.values()} - set(scopes)
        scope_rows = dict(scopes)
        for s in self._in("case_scopes", "SELECT * FROM case_scopes WHERE scope_id IN (%s)",
                          other_scopes):
            scope_rows[s["scope_id"]] = s
        dids = list(deliveries)
        outcomes = self._in("outcome_reports", "SELECT * FROM outcome_reports WHERE delivery_id IN (%s)",
                            dids)
        seconds = self._in("secondary_reports",
                           "SELECT * FROM secondary_reports WHERE delivery_id IN (%s)", dids)
        tests = self._in("ab_tests", "SELECT * FROM ab_tests WHERE delivery_id IN (%s)", dids)
        segs = self._in("video_segment_metrics",
                        "SELECT * FROM video_segment_metrics WHERE delivery_id IN (%s)", dids)
        limits = self._in("ad_limits", "SELECT * FROM ad_limits WHERE scope_id IN (%s)", scopes)
        visible, future = {cid, req["campaign_id"]}, set()  # the case and its brief
        visible |= set(scope_rows) | set(ads) | set(deliveries)
        for rows, key in ((outcomes, "report_id"), (seconds, "report_id"), (tests, "comparison_id"),
                          (segs, "segment_report_id"), (limits, "limit_id")):
            for r in rows:
                (visible if r["reported_on"] <= as_of else future).add(r[key])
        future -= visible  # an ab-test with one arm visible stays visible
        return {"req": req, "scopes": scopes, "ads": ads, "deliveries": deliveries,
                "outcomes": outcomes, "seconds": seconds, "limits": limits,
                "segments": [s for s in segs if s["reported_on"] <= as_of],
                "visible": visible, "future": future}

    def arms(self, comparison_id, as_of):
        """D20 R5: each arm of a completed comparison, pooled over all its assigned deliveries,
        from the raw ab_tests, delivery, outcome and secondary rows."""
        rows = self.q("ab_tests", "SELECT * FROM ab_tests WHERE comparison_id = ?", [comparison_id])
        dids = [r["delivery_id"] for r in rows]
        c = {"deliveries": {d["delivery_id"]: d for d in self._in(
                 "delivery_report", "SELECT * FROM delivery_report WHERE delivery_id IN (%s)", dids)},
             "outcomes": self._in("outcome_reports",
                                  "SELECT * FROM outcome_reports WHERE delivery_id IN (%s)", dids),
             "seconds": self._in("secondary_reports",
                                 "SELECT * FROM secondary_reports WHERE delivery_id IN (%s)", dids)}
        return rows, c


def _latest(rows, as_of):
    rows = [r for r in rows if r["reported_on"] <= as_of]
    return max(rows, key=lambda r: r["reported_on"]) if rows else None


def raw_pair(c, ad_id, scope_id):
    """One ad in one scope, from the raw rows: pooled spend, outcomes and secondary counts.
    status is final, pending or missing; any pending part makes the pool pending."""
    req, as_of = c["req"], c["req"]["as_of"]
    ds = [d for d in c["deliveries"].values() if d["ad_id"] == ad_id and d["scope_id"] == scope_id]
    out = {"deliveries": sorted(d["delivery_id"] for d in ds),
           "spend": sum(d["spend_usd"] for d in ds), "count": 0, "num": 0, "den": 0,
           "primary": "final" if ds else "missing", "secondary": "final" if ds else "missing",
           "report_ids": []}
    for d in ds:
        o = _latest([r for r in c["outcomes"] if r["delivery_id"] == d["delivery_id"]
                     and r["stage"] == "outcome" and r["event"] == req["success_event"]], as_of)
        s = _latest([r for r in c["seconds"] if r["delivery_id"] == d["delivery_id"]
                     and r["metric"] == req["secondary_metric"]], as_of)
        for item, side, val in ((o, "primary", "count"), (s, "secondary", "numerator")):
            if item is None:
                out[side] = "missing"
            else:
                out["report_ids"].append(item["report_id"])
                if item[val] is None and out[side] != "missing":
                    out[side] = "pending"
        if o is not None and o["count"] is not None:
            out["count"] += o["count"]
        if s is not None and s["numerator"] is not None:
            out["num"] += s["numerator"]
            out["den"] += s["denominator"] or 0
    return out


def _meets(num, den, op, limit):
    """Integer compare (N6): num/den*100 vs limit, both sides exact."""
    if not den:
        return None
    lhs, rhs = Fraction(num * 100, den), Fraction(str(limit))
    return lhs <= rhs if op == "<=" else lhs >= rhs


def limit_in_force(c, ad_id, scope_id):
    """N1 / D10, re-derived: reported and effective by as_of; latest effective_on wins."""
    as_of = c["req"]["as_of"]
    rows = [l for l in c["limits"] if l["ad_id"] == ad_id and l["scope_id"] == scope_id
            and l["reported_on"] <= as_of and l["effective_on"] <= as_of]
    return max(rows, key=lambda l: (l["effective_on"], l["reported_on"])) if rows else None


def _num(x):
    return "%d" % x if float(x).is_integer() else "%.2f" % x


# ---- D20: soft re-checks of creative claims, analyzed findings and test feasibility -----
QUOTED = re.compile(u"[\"\u201c\u2018']([^\"\u201d\u2019']{4,})[\"\u201d\u2019']")
COPY_ELEMENT = re.compile(r"\b(?:copy|line|caption|sentence|cta|button|body)\b", re.I)  # not headline
DESCRIPTIVE = re.compile(r"\bad_\d+|media/|\bframe\b|\bimage\b|\bvideo\b|\d:\d\d|\bQuestion:|:\s", re.I)
TIME = re.compile(r"(?<![\d.$])(?:(\d{1,2}):(\d{2}(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(ms|s)\b)")
RANGE = re.compile(r"(?:\d{1,2}:\d{2}(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:ms|s)?)\s*(?:to|until|[-\u2013\u2014])\s*"
                   r"(?:\d{1,2}:\d{2}(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:ms|s)\b)")
WINDOW_Q = re.compile(r"playback window|portion|which (?:part|seconds)|actually (?:ran|shown|played)|"
                      r"viewers saw|footage|\bplayed\b|segment", re.I)
PRICE_TEXT = re.compile(r"\$\s?\d[^.]{0,60}\b(?:per arm|each arm|both arms|once|one-time|setup|total)\b|"
                        r"\b(?:per arm|each arm|setup|readout setup)\b[^.]{0,40}\$\s?\d|"
                        r"\bcosts? \$\s?\d", re.I)
NOT_A_TEST_PRICE = re.compile(r"indivisible|not a per-arm test fee", re.I)
MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
RESULT_DATE_Q = re.compile(r"\b(?:readout|result|results)\b[^.]{0,60}\b(?:by|before)\s+(?:the\s+)?"
                           r"(?:" + MONTHS + r"\s+\d|\d{4}-\d\d-\d\d|\d{1,2}\s+" + MONTHS + r")", re.I)
NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
TOL_MS = 50


def _norm(s):
    s = (s or "").lower()
    for a, b in ((u"\u2019", "'"), (u"\u2018", "'"), (u"\u201c", '"'), (u"\u201d", '"'),
                 (u"\u2013", "-"), (u"\u2014", "-"), (u"\u00a0", " ")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip(" .,;:!?\"'")


def copy_lines(rec):
    """The copy a creative recommendation quotes: quoted spans in `reference`, or the whole
    reference when the element is copy and the reference is not a description."""
    ref = rec.get("reference") or ""
    if not ref or not COPY_ELEMENT.search(rec.get("element") or "") or DESCRIPTIVE.search(ref):
        return []  # an image, frame or video description is not a copy quote
    return QUOTED.findall(ref) or [ref]


def cited_ms(text):
    """Every time in a reference, in ms: 00:01.7, 1.7 s, 1700 ms."""
    out = []
    for mm, ss, n, unit in TIME.findall(text or ""):
        if mm:
            out.append(int(round((int(mm) * 60 + float(ss)) * 1000)))
        else:
            out.append(int(round(float(n) * (1 if unit == "ms" else 1000))))
    return out


def arm_result(c, req, dids):
    """One arm pooled over its deliveries: spend, outcomes, secondary counts, status."""
    as_of = req["as_of"]
    out = {"spend": 0.0, "count": 0, "num": 0, "den": 0, "primary": "final", "secondary": "final"}
    for d in dids:
        row = c["deliveries"].get(d)
        if row is None:
            out["primary"] = out["secondary"] = "missing"
            continue
        out["spend"] += row["spend_usd"]
        o = _latest([r for r in c["outcomes"] if r["delivery_id"] == d and r["stage"] == "outcome"
                     and r["event"] == req["success_event"]], as_of)
        s = _latest([r for r in c["seconds"] if r["delivery_id"] == d
                     and r["metric"] == req["secondary_metric"]], as_of)
        for item, side, val in ((o, "primary", "count"), (s, "secondary", "numerator")):
            if item is None:
                out[side] = "missing"
            elif item[val] is None and out[side] == "final":
                out[side] = "pending"
        if o is not None and o["count"] is not None:
            out["count"] += o["count"]
        if s is not None and s["numerator"] is not None:
            out["num"] += s["numerator"]
            out["den"] += s["denominator"] or 0
    return out


def finding_misses(arm_id, p, numbers, text):
    """What an analyzed finding leaves out for one arm, against the raw rows."""
    def has(x, tol=VALUE_TOL):
        return any(abs(n - x) <= tol for n in numbers)
    miss = []
    if p["primary"] == "final" and p["count"]:
        if not (has(p["count"], 0) or has(round(p["spend"] / p["count"], 2))):
            miss.append("%s outcomes %d / $%s per outcome not in finding" % (
                arm_id, p["count"], _num(round(p["spend"] / p["count"], 2))))
    elif p["primary"] == "pending" and "pending" not in text:
        miss.append("%s primary is pending but finding does not say so" % arm_id)
    if p["secondary"] == "final" and p["den"]:
        rate = round(100.0 * p["num"] / p["den"], 2)
        if not (has(rate) or (has(p["num"], 0) and has(p["den"], 0))):
            miss.append("%s secondary %s%% (%d/%d) not in finding" % (arm_id, _num(rate), p["num"], p["den"]))
    elif p["secondary"] == "pending" and "pending" not in text:
        miss.append("%s secondary is pending but finding does not say so" % arm_id)
    return miss


def priced_by(c, request, facts):
    """Prices for a test: a recorded test_price fact, the question, or a visible ad-limit record."""
    if any(f.get("kind") == "test_price" for f in facts):
        return "a recorded test_price fact"
    if PRICE_TEXT.search(request.get("question") or ""):
        return "the question"
    for l in c["limits"]:
        reason = l.get("reason") or ""
        if l["reported_on"] <= request["as_of"] and PRICE_TEXT.search(reason) \
                and not NOT_A_TEST_PRICE.search(reason):
            return l["limit_id"]
    return None


def review_case(raw, request, row, trace=None):
    # type: (Raw, Dict, Optional[Dict], Optional[Dict]) -> Dict
    """One verdict for one scored case: evidence, reasoning, decision (problem_statement.md).

    Returns {"case_id", "verdict" (PASS/WARN/FAIL), "reason", "evidence" (record IDs the
    review checked), "checks": [(check ID, level, ok, detail)]}. FAIL = a hard rule broke
    (D15); WARN = a soft finding, a verifier retry or a code fallback.
    """
    cid = request["case_id"]
    checks = []

    def add(check_id, level, ok, detail):
        checks.append((check_id, level, bool(ok), detail))

    parsed, error = _parse_row(row)
    if parsed is not None:  # _parse_row skips the creative column (the samples score none)
        try:
            creative = json.loads(row.get("creative_recommendations_json") or "")
        except ValueError:
            creative = None
        if not isinstance(creative, list) or not all(isinstance(x, dict) for x in creative):
            error, parsed = "creative_recommendations_json: not an array of objects", None
        else:
            parsed["creative_recommendations_json"] = creative
    add("C1 row parses", FAIL, error is None, error or "every _json cell is an array of objects")
    if parsed is None:
        return _verdict(cid, checks, [], "no usable row")
    c = raw.case(request)
    allocs, metrics_rows = parsed["allocations_json"], parsed["decision_metrics_json"]
    budget, unalloc = float(request["budget_usd"]), parsed["unallocated"]
    op, lim = request["secondary_operator"], request["secondary_limit_pct"]
    seen_ids = []

    # ---- evidence ----------------------------------------------------------------
    cited = set()
    for col in ("evidence_refs_json", "creative_recommendations_json"):
        cited |= {r.get("source_id") for r in parsed[col] if r.get("source_id")}
    cited |= {r.get("comparison_id") for r in parsed["comparisons_json"] if r.get("comparison_id")}
    text = json.dumps([parsed[k] for k in JSON_COLUMNS + ("creative_recommendations_json",)],
                      ensure_ascii=False) + (row.get("rationale") or "")
    cited |= set(CITED_ID.findall(text))
    future = sorted(i for i in cited if i in c["future"])
    unknown = sorted(i for i in cited if i not in c["visible"] and i not in c["future"])
    add("E1 no record from after as_of", FAIL, not future,
        "cites %s, reported after as_of %s" % (", ".join(future[:4]), request["as_of"]) if future
        else "%d cited IDs, all reported by %s" % (len(cited), request["as_of"]))
    add("E2 records belong to this case", FAIL, not unknown,
        "not records of %s: %s" % (cid, ", ".join(unknown[:4])) if unknown
        else "every cited ID is in the case's scopes, campaign or question")
    if trace is not None:
        called = {t.get("name") for t in trace.get("tool_calls", [])}
        need = {"get_brief", "get_scopes", "get_performance", "get_limits", "compute_plan"}
        missing = sorted(need - called)
        add("E3 brief and records retrieved", WARN, not missing,
            "not called: %s" % ", ".join(missing) if missing else "brief, scopes, performance, "
            "limits and compute_plan called")
    else:
        add("E3 brief and records retrieved", WARN, False, "no agent trace")

    # ---- decision ----------------------------------------------------------------
    total = sum(float(a.get("allocation_usd") or 0) for a in allocs)
    add("D1 budget balance", FAIL, abs(total + unalloc - budget) <= USD_TOL and unalloc >= -USD_TOL
        and all(float(a.get("allocation_usd") or 0) > 0 for a in allocs),
        "$%s booked + $%s unallocated = $%s budget" % (_num(total), _num(unalloc), _num(budget)))
    per_scope, bad = {}, []
    for a in allocs:
        ad, scope = _key(a)
        usd = float(a.get("allocation_usd") or 0)
        per_scope[scope] = per_scope.get(scope, 0.0) + usd
        s = c["scopes"].get(scope)
        if s is None or not s["eligible"]:
            bad.append(("D2", "%s is %s" % (scope, "not a scope of this case" if s is None
                                              else "not eligible")))
        adrow = c["ads"].get(ad)
        if adrow is None or adrow["ad_source"] != "campaign":
            bad.append(("D2", "%s is not a client ad of %s" % (ad, request["campaign_id"])))
        lim_row = limit_in_force(c, ad, scope)
        if lim_row is not None:
            seen_ids.append(lim_row["limit_id"])
            if lim_row["max_spend_usd"] == 0 or lim_row["remaining_capacity"] == 0:
                bad.append(("D4", "%s blocks %s in %s" % (lim_row["limit_id"], ad, scope)))
            elif lim_row["max_spend_usd"] is not None and usd > lim_row["max_spend_usd"] + USD_TOL:
                bad.append(("D4", "%s in %s gets $%s over %s $%s" % (
                    ad, scope, _num(usd), lim_row["limit_id"], _num(lim_row["max_spend_usd"]))))
            elif ("indivisible" in (lim_row.get("reason") or "").lower()
                  and abs(usd - lim_row["max_spend_usd"]) > USD_TOL):  # D19: all or nothing
                bad.append(("D4", "%s in %s gets $%s, part of the indivisible %s $%s" % (
                    ad, scope, _num(usd), lim_row["limit_id"], _num(lim_row["max_spend_usd"]))))
        p = raw_pair(c, ad, scope)
        seen_ids += p["report_ids"]
        mrow = next((m for m in metrics_rows if _key(m) == (ad, scope)), {})
        sec = mrow.get("secondary") or {}
        if p["primary"] != "final":
            bad.append(("D5", "%s in %s is funded but its primary result is %s" % (ad, scope, p["primary"])))
        if p["secondary"] == "final":
            if not _meets(p["num"], p["den"], op, lim):
                bad.append(("D5", "%s in %s is funded but fails %s/%s against %s %s%%" % (
                    ad, scope, p["num"], p["den"], op, lim)))
        elif not (sec.get("status") == "projected" and sec.get("meets_limit") is True):
            bad.append(("D5", "%s in %s is funded but its secondary result is %s" % (
                ad, scope, p["secondary"])))
    for scope, usd in per_scope.items():
        cap = (c["scopes"].get(scope) or {}).get("max_spend_usd")
        if cap is not None and usd > cap + USD_TOL:
            bad.append(("D3", "%s gets $%s over its $%s cap" % (scope, _num(usd), _num(cap))))
    for cid_, name in (("D2", "D2 eligible scope and client ad"), ("D3", "D3 scope caps"),
                       ("D4", "D4 ad limits in force"),
                       ("D5", "D5 funded ads confirmed and within the secondary limit")):
        mine = [m for k, m in bad if k == cid_]
        add(name, FAIL, not mine, "; ".join(mine) if mine else "%d booking(s) checked" % len(allocs))
    if unalloc > USD_TOL:
        add("D6 says what would change the plan", WARN,
            CHANGE_WORDS.search(row.get("rationale") or ""),
            "$%s unallocated" % _num(unalloc))

    # ---- reasoning -----------------------------------------------------------------
    diffs, checked = [], 0
    for m in metrics_rows:
        ad, scope = _key(m)
        p = raw_pair(c, ad, scope)
        prim, sec = m.get("primary") or {}, m.get("secondary") or {}
        if sec.get("status") == "confirmed" and p["secondary"] == "final" and p["den"]:
            checked += 1
            rate = round(100.0 * p["num"] / p["den"], 2)
            if abs((sec.get("value") or 0) - rate) > VALUE_TOL or sec.get("meets_limit") is not \
                    _meets(p["num"], p["den"], op, lim):
                diffs.append("%s %s secondary %s vs raw %s" % (ad, scope, sec.get("value"), rate))
        elif sec.get("status") == "confirmed" and p["secondary"] != "final":
            diffs.append("%s %s secondary confirmed but raw is %s" % (ad, scope, p["secondary"]))
        if prim.get("status") == "confirmed" and p["primary"] == "final" and p["count"]:
            want = None
            if request["objective"] == "cost_per_outcome":
                want = round(p["spend"] / p["count"], 2)
            elif request["objective"] == "max_confirmed_outcomes":
                want = p["count"]
            elif request.get("outcome_value_usd") and not request.get("incentive_cost_usd"):
                want = round(p["count"] * float(request["outcome_value_usd"]) - p["spend"], 2)
            if want is not None:
                checked += 1
                if abs((prim.get("value") or 0) - want) > VALUE_TOL:
                    diffs.append("%s %s primary %s vs raw %s" % (ad, scope, prim.get("value"), want))
    add("R1 metrics match the raw reports", WARN, not diffs,
        "; ".join(diffs[:3]) if diffs else "%d values recomputed from the raw rows" % checked)
    facts = (trace or {}).get("question_facts") or []
    rule_bad = []
    proposed = [x for x in parsed["comparisons_json"] if x.get("status") == "proposed"]
    for cmp_ in proposed:
        if _num(float(lim)) not in (cmp_.get("decision_rule") or ""):
            rule_bad.append("decision_rule does not name the %s%% limit" % _num(float(lim)))
        if "available_for_test_usd" in cmp_ and \
                not _num_eq(cmp_["available_for_test_usd"], unalloc, USD_TOL):
            rule_bad.append("available_for_test_usd is not the unallocated budget")
    if proposed:
        add("R2 proposed test answers the question", WARN, not rule_bad,
            "; ".join(rule_bad) if rule_bad else "decision rule names the limit")

    # ---- D20 soft re-checks (WARN only) --------------------------------------------------
    creative = parsed["creative_recommendations_json"]
    # R3: a quoted copy line is in that ad's copy or CTA (or an ad the reference names)
    bad3, n3 = [], 0
    row_ads = set()  # ads the row cites, directly or through a delivery: a line may be borrowed
    for i in cited:
        row_ads.add(i if i in c["ads"] else (c["deliveries"].get(i) or {}).get("ad_id"))
    for rec in creative:
        lines = copy_lines(rec)
        if not lines:
            continue
        ad_ids = [rec.get("ad_variant_id")] + sorted(a for a in row_ads if a)
        pool = " | ".join(_norm((c["ads"].get(a) or {}).get("ad_copy")) + " | " +
                          _norm((c["ads"].get(a) or {}).get("cta")) for a in ad_ids if a)
        for line in lines:
            n3 += 1
            if _norm(line) not in pool:
                bad3.append("%s: '%s' is not in the copy or CTA of it or any ad the row cites" % (rec.get("ad_variant_id"), line[:60]))
    if n3:
        add("R3 quoted copy is the ad's copy", WARN, not bad3,
            "; ".join(bad3[:2]) if bad3 else "%d quoted line(s) found in the ad copy or CTA" % n3)
    # R4: a cited timestamp is within 50 ms of a visible segment bound of that ad
    bad4, n4 = [], 0
    for rec in creative:
        ad = rec.get("ad_variant_id")
        dids = {d for d, r in c["deliveries"].items() if r["ad_id"] == ad}
        bounds = {b for s in c["segments"] if s["delivery_id"] in dids
                  for b in (s["segment_start_ms"], s["segment_end_ms"])}
        if not bounds:
            continue  # no segment report for this ad: nothing to check a time against
        ends = [t for rng in RANGE.findall(rec.get("reference") or "") for t in cited_ms(rng)]
        for ms in ends:  # window bounds only: a frame still or a clock time is not a bound
            n4 += 1
            near = min(bounds, key=lambda b: abs(b - ms))
            if abs(near - ms) > TOL_MS:
                bad4.append("%s: %d ms is %d ms from the nearest segment bound %d ms" % (
                    ad, ms, abs(near - ms), near))
    if n4:
        add("R4 timestamps on segment bounds", WARN, not bad4,
            "; ".join(bad4[:2]) if bad4 else "%d cited time(s) within %d ms of a segment bound"
            % (n4, TOL_MS))
    # R5: an analyzed finding matches each arm recomputed from the raw rows
    bad5, n5 = [], 0
    for cmp_ in parsed["comparisons_json"]:
        if cmp_.get("status") != "analyzed" or not cmp_.get("comparison_id"):
            continue
        rows, arm_c = raw.arms(cmp_["comparison_id"], request["as_of"])
        text = (cmp_.get("finding") or "").lower()
        numbers = [float(x.replace(",", "")) for x in NUMBER.findall(text)]
        by_arm = {}
        for r in rows:
            by_arm.setdefault(r["arm_id"], []).append(r["delivery_id"])
        # the cohort is the scope of the first assigned delivery; a refill delivery in another
        # scope may be left out (N8), so the finding may match either pool
        first = arm_c["deliveries"].get(rows[0]["delivery_id"]) if rows else None
        cohort = first["scope_id"] if first else None
        for arm_id in sorted(by_arm):
            n5 += 1
            pools = [by_arm[arm_id]]
            inside = [d for d in by_arm[arm_id]
                      if (arm_c["deliveries"].get(d) or {}).get("scope_id") == cohort]
            if inside and inside != by_arm[arm_id]:
                pools.append(inside)
            misses = [finding_misses(arm_id, arm_result(arm_c, request, p), numbers, text) for p in pools]
            bad5 += min(misses, key=len)
    if n5:
        add("R5 analyzed finding matches the raw arms", WARN, not bad5,
            "; ".join(bad5[:2]) if bad5 else "%d arm(s) recomputed from the raw rows" % n5)
    # R6: a priced test carries its cost fields, and fits_deadline when there is a result date
    if proposed:
        source = priced_by(c, request, facts)
        dated = any(f.get("kind") == "test_deadline" for f in facts) or \
            RESULT_DATE_Q.search(request.get("question") or "")
        bad6 = []
        for cmp_ in proposed:
            if source and not all(k in cmp_ for k in ("estimated_cost_usd", "available_for_test_usd",
                                                     "fits_budget")):
                bad6.append("prices in %s but estimated_cost_usd, available_for_test_usd or "
                            "fits_budget missing" % source)
            if dated and not isinstance(cmp_.get("fits_deadline"), bool):
                bad6.append("a result date is given but fits_deadline is %s"
                            % ("missing" if "fits_deadline" not in cmp_ else "null"))
        if source or dated:
            add("R6 priced test has its cost and timing fields", WARN, not bad6,
                "; ".join(bad6[:2]) if bad6 else "cost%s fields present" % (" and deadline" if dated else ""))
    # R7: a playback-window question gives the window's bounds
    if c["segments"] and WINDOW_Q.search(request.get("question") or ""):
        blob = json.dumps([creative, parsed["comparisons_json"], parsed["evidence_refs_json"]],
                          ensure_ascii=False) + (row.get("rationale") or "")
        add("R7 playback window has bounds", WARN, RANGE.search(blob),
            "no start-end window in the row" if not RANGE.search(blob) else "window bounds given")

    # ---- the agent loop ----------------------------------------------------------------
    if trace is not None:
        v = trace.get("verifier") or []
        if trace.get("fallback"):
            add("V1 verifier", WARN, False, "code fallback: %s" % trace.get("fallback_reason"))
        else:
            add("V1 verifier", WARN, len(v) <= 1, "accepted on try %d" % len(v) if v else "no draft")
    return _verdict(cid, checks, seen_ids, _plan_summary(allocs, unalloc))


def _plan_summary(allocs, unalloc):
    parts = ["%s/%s $%s" % (_key(a)[0], _key(a)[1], _num(float(a["allocation_usd"]))) for a in allocs]
    return ("funds " + ", ".join(parts) if parts else "funds nothing") + \
        ("; $%s unallocated" % _num(unalloc) if unalloc > USD_TOL else "")


def _verdict(cid, checks, ids, summary):
    fails = [d for (_, level, ok, d) in checks if level == FAIL and not ok]
    warns = [(n, d) for (n, level, ok, d) in checks if level == WARN and not ok]
    verdict = "FAIL" if fails else "WARN" if warns else "PASS"
    if fails:
        reason = "hard rule broken: " + "; ".join(fails[:2])
    elif warns:
        reason = "%s; hard rules hold; %s" % (summary, "; ".join(
            "%s: %s" % (n.split()[0], d) for n, d in warns[:2]))
    else:
        reason = "%s; hard rules hold" % summary
    return {"case_id": cid, "verdict": verdict, "reason": reason,
            "evidence": sorted(set(ids), key=lambda x: (x.split("_")[0], int(x.split("_")[1]))),
            "checks": checks}


def load_trace(trace_dir, case_id):
    path = os.path.join(trace_dir, "%s.json" % case_id)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def review_file(output_path, dataset_root, trace_dir):
    # type: (str, str, str) -> List[Dict]
    """Review every scored case of an output CSV, in the order of marketing_requests.csv."""
    with open(os.path.join(dataset_root, "marketing_requests.csv"), newline="", encoding="utf-8") as fh:
        requests = list(csv.DictReader(fh))
    for r in requests:
        for k in ("budget_usd", "secondary_limit_pct", "outcome_value_usd", "incentive_cost_usd"):
            r[k] = float(r[k]) if r.get(k) not in (None, "") else None
    rows = read_csv(output_path)
    raw = Raw(dataset_root)
    try:
        return [review_case(raw, r, rows.get(r["case_id"]), load_trace(trace_dir, r["case_id"]))
                for r in requests]
    finally:
        raw.close()


# ---- hand-traced scored cases (plan.md §5 and B5; values from the S03/S08 hand traces) ----
# funded: (ad, scope) -> USD; not_funded: ads or scopes that must get nothing.
HAND_CHECKS = [
    ("case_50", "ad-limit_10 $47 applies, not ad-limit_11 $42 (after as_of)",
     {"funded": {("ad_01", "scope_287"): 47, ("ad_05", "scope_288"): 68}, "unalloc": 51}),
    ("case_88", "ad-limit_13 caps ad_01 at $81; $17 left",
     {"funded": {("ad_01", "scope_289"): 81, ("ad_05", "scope_290"): 68}, "unalloc": 17}),
    ("case_43", "outcome-report_1643 dated on as_of counts",
     {"funded": {("ad_41", "scope_333"): 160}, "unalloc": 0}),
    ("case_62", "ad-limit_138 ($0) blocks ad_135; ad-limit_139 not in force yet",
     {"funded": {("ad_136", "scope_675"): 62}, "unalloc": 63, "not_funded": ["ad_135"]}),
    ("case_59", "incentive formula D6: ad_101 46.65 beats ad_102 26.00",
     {"funded": {("ad_101", "scope_340"): 135}, "unalloc": 0}),
    ("case_642", "question bound: worst case 2% meets <= 2% (D4), so ad_191 is funded",
     {"funded": {("ad_191", "scope_1462"): 140}, "unalloc": 0}),
    ("case_643", "question bound: worst case 3% > 2%, so ad_191 gets nothing",
     {"not_funded": ["ad_191"]}),
    ("case_76", ">= limit: ad_21 fails at 83.33%, ad_23 passes",
     {"funded": {("ad_23", "scope_353"): 135}, "unalloc": 0, "not_funded": ["ad_21"]}),
    ("case_37", "same question as case_526, different data: ad_98 in Colorado",
     {"funded": {("ad_98", "scope_655"): 65}}),
    ("case_526", "same question as case_37, different data: ad_97 in Colorado",
     {"funded": {("ad_97", "scope_990"): 65}}),
    ("case_326", "required wording: preview + checklist -> ad_61",
     {"funded": {("ad_61", "scope_1240"): 135}}),
    ("case_599", "required wording: calendar, no checklist -> ad_58",
     {"funded": {("ad_58", "scope_1358"): 135}, "not_funded": ["ad_61"]}),
    ("case_36", "per-unit value from the question: ad_09 $22 per unit",
     {"funded": {("ad_09", None): 125}}),
    ("case_54", "indivisible blocks (D19): ad_41 $150 projects 11, ad_42 $71 projects 7; $10 left",
     {"funded": {("ad_41", "scope_336"): 150}, "unalloc": 10, "not_funded": ["ad_42"]}),
    ("case_38", "ineligible scope_330 gets nothing",
     {"not_funded": ["scope_330"]}),
    ("case_58", "ad_184 pending past the deadline; ad_131 funded",
     {"funded": {("ad_131", "scope_241"): 120}, "not_funded": ["ad_184"]}),
]


def hand_check(row, spec):
    # type: (Optional[Dict], Dict) -> Tuple[bool, str]
    parsed, error = _parse_row(row)
    if parsed is None:
        return False, error
    got = {}
    for a in parsed["allocations_json"]:
        got[_key(a)] = got.get(_key(a), 0.0) + float(a.get("allocation_usd") or 0)
    problems = []
    for (ad, scope), usd in spec.get("funded", {}).items():
        have = sum(v for (a, s), v in got.items() if a == ad and (scope is None or s == scope))
        if not _num_eq(have, usd, USD_TOL):
            problems.append("%s%s $%s, want $%s" % (ad, "/" + scope if scope else "", _num(have), usd))
    for x in spec.get("not_funded", []):
        if any(x in k for k in got):
            problems.append("%s is funded" % x)
    if "unalloc" in spec and not _num_eq(parsed["unallocated"], spec["unalloc"], USD_TOL):
        problems.append("unallocated $%s, want $%s" % (_num(parsed["unallocated"]), spec["unalloc"]))
    shown = ", ".join("%s/%s $%s" % (k[0], k[1], _num(v)) for k, v in sorted(got.items())) or "nothing"
    return not problems, "; ".join(problems) if problems else "funds " + shown


# ---- reports ---------------------------------------------------------------------------

def usage(ledger_path, purpose):
    # type: (str, str) -> Dict
    """Totals per model for the ledger lines of one run."""
    per = {}
    with open(ledger_path, encoding="utf-8") as fh:
        for line in fh:
            e = json.loads(line)
            if e.get("purpose") != purpose:
                continue
            m = per.setdefault(e.get("model") or e.get("model_requested"), {
                "calls": 0, "failed": 0, "input": 0, "cached": 0, "written": 0, "output": 0,
                "cost": 0.0, "openrouter_cost": 0.0, "cases": set()})
            m["calls"] += 1
            m["failed"] += 0 if e.get("ok") else 1
            m["input"] += e.get("prompt_tokens") or 0
            m["cached"] += e.get("cached_tokens") or 0
            m["written"] += e.get("cache_write_tokens") or 0
            m["output"] += e.get("completion_tokens") or 0
            m["cost"] += e.get("cost_usd") or 0.0
            m["openrouter_cost"] += e.get("openrouter_cost_usd") or 0.0
            if e.get("case_id"):
                m["cases"].add(e["case_id"])
    return per


def _prices(model):
    import llm
    p_in, p_out, p_read, p_write = llm.PRICES.get(model, (0.0, 0.0, 0.0, 0.0))
    return p_in, p_read, p_write, p_out


def usage_report_md(per_model, run_id, n_requests):
    # type: (Dict, str, int) -> str
    tot = {k: sum(m[k] for m in per_model.values())
           for k in ("calls", "failed", "input", "cached", "written", "output", "cost",
                     "openrouter_cost")}
    n = max(n_requests, 1)
    lines = [
        "# Token usage and cost",
        "",
        "Run `%s`: the full run that wrote the submitted `output.csv` (%d requests). Every line "
        "comes from the call ledger (`.cache/ledger.jsonl`, one JSON line per model call, written "
        "by `code/llm.py`). Prices per million tokens (DECISIONS.md D17): %s. OpenRouter's own "
        "reported cost is shown next to ours." % (run_id, n_requests, "; ".join(
            "`%s` input $%.2f, cache reads $%.3f, cache writes $%.3f, output $%.2f"
            % ((m,) + _prices(m)) for m in sorted(per_model))),
        "",
        "| Provider | Model | Calls | Failed calls | Input tokens | of which cache reads | of which "
        "cache writes | Output tokens | Total tokens | Cost (ours) | Cost (OpenRouter) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for model, m in sorted(per_model.items()):
        lines.append("| OpenRouter | `%s` | %d | %d | %d | %d | %d | %d | %d | $%.4f | $%.4f |" % (
            model, m["calls"], m["failed"], m["input"], m["cached"], m["written"], m["output"],
            m["input"] + m["output"], m["cost"], m["openrouter_cost"]))
    if len(per_model) > 1:
        lines.append("| **All** | | %d | %d | %d | %d | %d | %d | %d | $%.4f | $%.4f |" % (
            tot["calls"], tot["failed"], tot["input"], tot["cached"], tot["written"], tot["output"],
            tot["input"] + tot["output"], tot["cost"], tot["openrouter_cost"]))
    lines += [
        "",
        "## Per request (%d requests)" % n_requests,
        "",
        "| | Value |",
        "|---|---|",
        "| Model calls per request | %.2f |" % (tot["calls"] / float(n)),
        "| Input tokens per request | %.0f |" % (tot["input"] / float(n)),
        "| Output tokens per request | %.0f |" % (tot["output"] / float(n)),
        "| Total tokens per request | %.0f |" % ((tot["input"] + tot["output"]) / float(n)),
        "| Estimated cost per request | $%.4f |" % (tot["cost"] / float(n)),
        "| **Estimated total cost** | **$%.4f** |" % tot["cost"],
        "",
        "Total tokens: %d (%d input + %d output). Cache reads were %.1f%% of input tokens."
        % (tot["input"] + tot["output"], tot["input"], tot["output"],
           100.0 * tot["cached"] / tot["input"] if tot["input"] else 0.0),
        "",
    ]
    return "\n".join(lines)


def evaluation_md(reviews, csv_result, hand, sample_text, run_id):
    # type: (List[Dict], Tuple[int, List[str]], List[Tuple], Optional[str], str) -> str
    count = collections.Counter(r["verdict"] for r in reviews)
    failed_checks = collections.Counter(n for r in reviews for (n, lvl, ok, _) in r["checks"]
                                        if not ok)
    n_rows, errors = csv_result
    hand_ok = sum(1 for _, _, ok, _ in hand if ok)
    lines = [
        "# Evaluation",
        "",
        "Run `%s`. Written by `code/evaluation/main.py` from `output.csv`, the agent traces in "
        "`traces/` and the kickoff dataset." % run_id,
        "",
        "## How a case is judged (DECISIONS.md D15)",
        "",
        "`evaluate.review_case()` checks each scored case with its own read-only SQL on the "
        "dataset (it does not reuse the solution's metric or allocation code):",
        "",
        "- **Evidence.** E1: no cited record was reported after as_of. E2: every cited ID belongs "
        "to the case (its scopes, its campaign's ads, their deliveries and reports, or a delivery "
        "the question names). E3: the trace shows the brief, scopes, performance, limits and "
        "compute_plan tools were called.",
        "- **Reasoning.** R1: each confirmed metric value and meets_limit is recomputed from the "
        "latest report on or before as_of (pooled across one ad's deliveries in a scope). R2: a "
        "proposed test's decision rule names the secondary limit, and available_for_test_usd "
        "equals the unallocated budget. Added after the final run (DECISIONS.md D20): R3: a "
        "quoted copy line (a copy, line, caption, CTA or body element that is not an image or "
        "frame description) is in the copy or CTA of that ad or an ad the row cites. R4: each "
        "start or end of a cited time window is within 50 ms of a segment bound of that ad "
        "reported by as_of (frame stills are not checked). R5: each arm of an analyzed comparison "
        "is recomputed from the raw ab_tests, delivery, outcome and secondary rows, pooled over "
        "its deliveries (or over those in the cohort scope, N8); the finding must give its "
        "outcomes or cost per outcome and its secondary rate or counts, or say pending. R6: a "
        "proposed test priced by a recorded fact, the question or a visible ad-limit record "
        "carries estimated_cost_usd, available_for_test_usd and fits_budget, and a true or false "
        "fits_deadline when the question gives a result date. R7: when the question asks which "
        "portion played and the case has segment reports, the row gives a start-end window.",
        "- **Decision.** D1: allocations + unallocated = budget. D2: only eligible scopes of the "
        "case and client ads of the campaign. D3: scope caps. D4: the ad limit in force "
        "(reported and effective by as_of, latest effective wins; $0 or 0 capacity blocks; an "
        "indivisible block is funded exactly or not at all, D19). D5: "
        "every funded ad has a settled primary result and a settled secondary result within the "
        "limit (integer compare, operator honored), or a question-given worst case that meets it "
        "(D4). D6: unallocated money comes with what would change the plan.",
        "- **Agent loop.** V1: the verifier accepted the first draft (a retry or the code fallback "
        "is noted).",
        "",
        "**Verdict.** FAIL when a hard rule breaks: C1, E1, E2 or D1-D5. WARN when only a soft "
        "check (E3, R1-R7, D6, V1) flags. PASS otherwise.",
        "",
        "## Summary",
        "",
        "- CSV checks (`validate.py`: header, UTF-8, LF, %d records in input order, compact JSON "
        "arrays of objects, field values, budget balance): %s." % (
            n_rows, "all pass" if not errors else "%d error(s): %s" % (len(errors), "; ".join(errors[:3]))),
        "- Verdicts: %d PASS, %d WARN, %d FAIL (of %d scored cases)." % (
            count["PASS"], count["WARN"], count["FAIL"], len(reviews)),
        "- Checks that flagged: %s." % (", ".join("%s %d" % (k, v) for k, v in
                                                  sorted(failed_checks.items())) or "none"),
        "- Hand-traced scored cases (plan.md §5): %d of %d as traced." % (hand_ok, len(hand)),
        "",
    ]
    if sample_text:
        lines += ["## Worked samples (dev 28, holdout 9)", "",
                  "Scored against `dataset/sample_output.csv` by `evaluate.score_case()`. Headline: "
                  "decision exact (allocations and unallocated both right, DECISIONS.md D8).", "",
                  "```", sample_text, "```", ""]
    lines += ["## Hand-traced scored cases", "", "| Case | What it tests | Result | Detail |",
              "|---|---|---|---|"]
    for cid, what, ok, detail in hand:
        lines.append("| %s | %s | %s | %s |" % (cid, what, "as traced" if ok else "DIFFERS", detail))
    lines += ["", "## Verdict per scored case", "",
              "| Case | Verdict | Reason | Records checked | Steps |", "|---|---|---|---|---|"]
    for r in reviews:
        steps = " · ".join("%s %s" % (n.split()[0], "ok" if ok else lvl.upper())
                           for (n, lvl, ok, _) in r["checks"])
        ev = ", ".join(r["evidence"][:6]) + (" …" if len(r["evidence"]) > 6 else "")
        lines.append("| %s | %s | %s | %s | %s |" % (
            r["case_id"], r["verdict"], r["reason"].replace("|", "/"), ev or "-", steps))
    lines.append("")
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
