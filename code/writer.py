"""Write output.csv in the published contract: exact header, UTF-8, LF, compact JSON."""
import csv
import json
import os
from typing import Dict, List

HEADER = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
          "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]
JSON_COLUMNS = ("allocations_json", "decision_metrics_json", "creative_recommendations_json",
                "comparisons_json", "evidence_refs_json")


def check_header(dataset_root):
    """The header must match dataset/output.csv byte for byte, when that file is present."""
    path = os.path.join(dataset_root, "output.csv")
    if not os.path.isfile(path):
        return
    with open(path, "rb") as fh:
        first = fh.readline().rstrip(b"\r\n")
    if first != ",".join(HEADER).encode("utf-8"):
        raise ValueError("header differs from %s: %r" % (path, first))


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def write_rows(path, rows):
    # type: (str, List[Dict]) -> None
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(HEADER)
        for row in rows:
            out.writerow([compact(row[c]) if c in JSON_COLUMNS else row[c] for c in HEADER])
    os.replace(tmp, path)
