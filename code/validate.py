"""Validate an output CSV against the published contract (dataset/output_json.md).

Checks: exact header, UTF-8, LF line endings, one row per request in input order,
compact JSON arrays in every *_json cell, required fields and allowed values,
and sum(allocation_usd) + unallocated_budget_usd == budget_usd.

Usage:
    .venv/bin/python code/validate.py                       # output.csv vs marketing_requests.csv
    .venv/bin/python code/validate.py --output dataset/sample_output.csv \
        --requests dataset/sample_marketing_requests.csv
"""
import argparse
import csv
import io
import json
import os
import sys
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from writer import HEADER, JSON_COLUMNS, compact  # noqa: E402

STATUSES = ("confirmed", "pending", "unavailable", "partial_window", "projected")
OPERATORS = ("<=", ">=")
COMPARISON_STATUSES = ("analyzed", "proposed")
TOLERANCE = 0.005  # half a cent


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _scope_ok(scope):
    return isinstance(scope, dict) and isinstance(scope.get("scope_id"), str)


def _check_metric(where, metric, secondary, errors):
    if not isinstance(metric, dict):
        errors.append("%s: not an object" % where)
        return
    for key in ("name", "value", "unit", "status"):
        if key not in metric:
            errors.append("%s: missing %s" % (where, key))
    if metric.get("status") not in STATUSES:
        errors.append("%s: status %r not in %s" % (where, metric.get("status"), STATUSES))
    if metric.get("value") is not None and not _is_number(metric.get("value")):
        errors.append("%s: value must be a number or null" % where)
    if secondary:
        for key in ("operator", "limit", "meets_limit"):
            if key not in metric:
                errors.append("%s: missing %s" % (where, key))
        if metric.get("operator") not in OPERATORS:
            errors.append("%s: operator %r" % (where, metric.get("operator")))
        if metric.get("meets_limit") not in (True, False, None):
            errors.append("%s: meets_limit must be true, false or null" % where)


def _check_items(case_id, column, items, errors):
    where = "%s %s" % (case_id, column)
    for i, item in enumerate(items):
        at = "%s[%d]" % (where, i)
        if not isinstance(item, dict):
            errors.append("%s: not an object" % at)
            continue
        if column == "allocations_json":
            if not isinstance(item.get("ad_variant_id"), str):
                errors.append("%s: ad_variant_id must be a string" % at)
            if not _scope_ok(item.get("scope")):
                errors.append("%s: scope.scope_id missing" % at)
            amount = item.get("allocation_usd")
            if not _is_number(amount) or amount < 0:
                errors.append("%s: allocation_usd must be a number >= 0" % at)
        elif column == "decision_metrics_json":
            if not isinstance(item.get("ad_variant_id"), str):
                errors.append("%s: ad_variant_id must be a string" % at)
            if not _scope_ok(item.get("scope")):
                errors.append("%s: scope.scope_id missing" % at)
            _check_metric(at + ".primary", item.get("primary"), False, errors)
            _check_metric(at + ".secondary", item.get("secondary"), True, errors)
        elif column == "creative_recommendations_json":
            if "ad_variant_id" not in item or not (
                    item["ad_variant_id"] is None or isinstance(item["ad_variant_id"], str)):
                errors.append("%s: ad_variant_id must be a string or null" % at)
            for key in ("element", "proposed_change"):
                if not isinstance(item.get(key), str):
                    errors.append("%s: %s must be a string" % (at, key))
        elif column == "comparisons_json":
            status = item.get("status")
            if status not in COMPARISON_STATUSES:
                errors.append("%s: status %r not in %s" % (at, status, COMPARISON_STATUSES))
            if "comparison_id" not in item:
                errors.append("%s: missing comparison_id" % at)
            elif status == "proposed" and item["comparison_id"] is not None:
                errors.append("%s: proposed test needs a null comparison_id" % at)
            elif status == "analyzed" and not isinstance(item["comparison_id"], str):
                errors.append("%s: analyzed test needs its recorded comparison_id" % at)
            for key in ("arms", "varied", "held_fixed"):
                value = item.get(key)
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    errors.append("%s: %s must be a list of strings" % (at, key))
        elif column == "evidence_refs_json":
            for key in ("source_id", "detail"):
                if not isinstance(item.get(key), str):
                    errors.append("%s: %s must be a string" % (at, key))


def _read_requests(path):
    # type: (str) -> List[Dict]
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def validate(output_path, requests_path):
    # type: (str, str) -> Tuple[int, List[str]]
    """Return (row count, errors). An empty error list means the file is valid."""
    errors = []  # type: List[str]
    with open(output_path, "rb") as fh:
        raw = fh.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return 0, ["not UTF-8: %s" % exc]
    if b"\r" in raw:
        errors.append("file contains CR characters; use LF line endings")
    first_line = text.split("\n", 1)[0]
    if first_line != ",".join(HEADER):
        errors.append("header differs: %r" % first_line)

    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    requests = _read_requests(requests_path)
    want_ids = [r["case_id"] for r in requests]
    got_ids = [r.get("case_id") for r in rows]
    if got_ids != want_ids:
        missing = sorted(set(want_ids) - set(got_ids))
        extra = sorted(set(got_ids) - set(want_ids))
        dupes = sorted(set(c for c in got_ids if got_ids.count(c) > 1))
        errors.append("case IDs differ from %s: %d rows vs %d requests; missing %s; extra %s; "
                      "duplicates %s; order %s"
                      % (os.path.basename(requests_path), len(got_ids), len(want_ids),
                         missing[:5], extra[:5], dupes[:5],
                         "same" if sorted(got_ids) == sorted(want_ids) else "n/a"))
    budgets = {r["case_id"]: float(r["budget_usd"]) for r in requests}

    for row in rows:
        case_id = row.get("case_id")
        parsed = {}
        for column in JSON_COLUMNS:
            cell = row.get(column)
            try:
                value = json.loads(cell)
            except (TypeError, ValueError) as exc:
                errors.append("%s %s: invalid JSON (%s)" % (case_id, column, exc))
                continue
            if not isinstance(value, list):
                errors.append("%s %s: must be a JSON array" % (case_id, column))
                continue
            if compact(value) != cell:
                errors.append("%s %s: JSON is not compact" % (case_id, column))
            parsed[column] = value
            _check_items(case_id, column, value, errors)
        try:
            unallocated = float(row.get("unallocated_budget_usd"))
        except (TypeError, ValueError):
            errors.append("%s: unallocated_budget_usd is not a number" % case_id)
            continue
        if unallocated < 0:
            errors.append("%s: unallocated_budget_usd is negative" % case_id)
        allocations = parsed.get("allocations_json", [])
        spent = sum(a["allocation_usd"] for a in allocations
                    if isinstance(a, dict) and _is_number(a.get("allocation_usd")))
        if case_id in budgets and abs(spent + unallocated - budgets[case_id]) > TOLERANCE:
            errors.append("%s: allocations %.2f + unallocated %.2f != budget %.2f"
                          % (case_id, spent, unallocated, budgets[case_id]))
        if not (row.get("rationale") or "").strip():
            errors.append("%s: empty rationale" % case_id)
    return len(rows), errors


def main(argv=None):
    root = os.path.normpath(os.path.join(HERE, ".."))
    parser = argparse.ArgumentParser(description="Validate an output CSV against the contract.")
    parser.add_argument("--output", default=os.path.join(root, "output.csv"))
    parser.add_argument("--requests", default=os.path.join(root, "dataset", "marketing_requests.csv"))
    args = parser.parse_args(argv)
    for path in (args.output, args.requests):
        if not os.path.isfile(path):
            print("error: file not found: %s" % path, file=sys.stderr)
            return 2
    count, errors = validate(args.output, args.requests)
    for err in errors[:50]:
        print("ERROR " + err)
    if len(errors) > 50:
        print("... and %d more" % (len(errors) - 50))
    print("%s: %s, %d rows, %d error(s)"
          % ("VALID" if not errors else "INVALID", args.output, count, len(errors)))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
